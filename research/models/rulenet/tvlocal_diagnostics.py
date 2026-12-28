#!/usr/bin/env python3
"""TVLocal-38 validation-only diagnostics (predeclared 2026-12-28 protocol).

Implements research/experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md.
No locked test audio is read or scored. No diagnostic arm is trained by the
`checks` command. Code, checks, checkpoints and per-arm working files stay out
of tracked output except the results/report/checks JSON.
"""
import os, sys, json, math, time, random, argparse, subprocess, traceback
# Keep the parent single-threaded until after fork: OpenMP/BLAS pools created
# before fork can deadlock child workers. Workers set their own torch threads.
for _env in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
             'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[_env] = '1'
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import train_rulenet as TR
import audio_eval as AE
import tvlocal as TV

REPO = TR.REPO
PROTOCOL = 'research/experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md'
DEFAULT_WORK_DIR = '/tmp/waveloom-tvlocal'
DEFAULT_DATA = os.path.join(DEFAULT_WORK_DIR, 'tv38_data.pt')
DEFAULT_CKPT_DIR = os.path.join(DEFAULT_WORK_DIR, 'ckpt')
DEFAULT_VAL_RESULTS = os.path.join(DEFAULT_WORK_DIR, 'val_results.json')
DEFAULT_CHECKS_OUT = os.path.join(REPO, 'research/experiments/rulenet-timevarying-diagnostics-checks.json')
DEFAULT_RESULTS_OUT = os.path.join(REPO, 'research/experiments/rulenet-timevarying-diagnostics-results.json')
DEFAULT_REPORT_OUT = os.path.join(REPO, 'research/experiments/rulenet-timevarying-diagnostics.md')
REF_BF = 47
SEED = TV.SEED
TEST_SEED = TV.TEST_SEED
SHRINK_GRID = TV.SHRINK_GRID
EPOCHS = TV.EPOCHS
BATCH_SIZE = TV.BATCH_SIZE
FEATURE_NOISE = TV.FEATURE_NOISE
CEILING = TV.CEILING
CROP_L = TV.CROP_L
SR = TR.SR
WIN = TR.WIN
HOP = TR.HOP
NB = TR.N_BANDS
F20 = TR.BIN20
NBINS = TV.NBINS
HI_MASK = TV.HI_MASK
BIDX = TV.BIDX
BAND_OF_BIN_NP = TR.BAND_OF_BIN
FEAT_IDX = list(TV.FEAT_IDX)
LOCAL_IDX = list(TV.LOCAL_IDX)
SPECTRAL_IDX = list(TV.SPECTRAL_IDX)
BLOCK_IDX = list(TV.BLOCK_IDX)


def init_runtime():
    """Initialize torch/audio globals used by the existing TVLocal code."""
    TR.WIN_T = torch.hann_window(TR.WIN)
    TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)
    TR.configure_paths('/tmp/waveloom-open-audio/raw', '/tmp/waveloom-agents/rule-refine/cache/open')
    TR.configure_extra('/tmp/waveloom-model/extra-combined', '/tmp/waveloom-musopen/cache')


def log(*a):
    print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)


# ---------------- block parameter helpers ----------------
def block_seconds(bf):
    """Seconds per block. BF=47 keeps the locked 0.5 s convention."""
    return 0.5 if int(bf) == REF_BF else float(bf) * HOP / SR


def crop_block_count(bf):
    frames = 1 + CROP_L // HOP  # 563 STFT frames for the 6 s training crop
    return int(math.ceil(frames / float(bf)))


def interval_overlaps_bf(a, b, K, bf):
    bs = block_seconds(bf)
    if b <= 0 or a >= K * bs:
        return []
    out = []
    k0 = max(0, int(a // bs))
    k1 = min(K - 1, int((b - 1e-12) // bs))
    for k in range(k0, k1 + 1):
        o = min(b, (k + 1) * bs) - max(a, k * bs)
        if o > 0:
            out.append((k, o))
    return out


def aac_block_features_bf(path, K, offset_s=0.0, block_frames=REF_BF):
    F_ = {n: np.zeros(K, np.float64) for n in ('kbps', 'pkt_cv')}
    W = np.zeros(K); B = np.zeros(K); SW = np.zeros(K)
    S1 = np.zeros(K); S2 = np.zeros(K)
    for a, b, size in TV._aac_packets_cached(path):
        a -= offset_s; b -= offset_s
        dur = b - a
        if b <= 0 or dur <= 0:
            continue
        for k, o in interval_overlaps_bf(a, b, K, block_frames):
            frac = o / dur
            W[k] += o
            B[k] += size * 8.0 * frac
            SW[k] += frac
            S1[k] += size * frac
            S2[k] += size * size * frac
    for k in range(K):
        if W[k] > 0:
            F_['kbps'][k] = B[k] / W[k] / 1000.0
            mean_b = S1[k] / max(SW[k], 1e-9)
            var = max(S2[k] / max(SW[k], 1e-9) - mean_b * mean_b, 0.0)
            F_['pkt_cv'][k] = math.sqrt(var) / (mean_b + 1e-9)
    return F_


def opus_block_features_bf(path, K, offset_s=0.0, block_frames=REF_BF):
    names = ['kbps', 'celt_frac', 'silk_frac', 'hybrid_frac', 'bw_idx', 'stereo_frac', 'pkt_cv', 'frames_pkt']
    F_ = {n: np.zeros(K, np.float64) for n in names}
    W = np.zeros(K); B = np.zeros(K); SW = np.zeros(K)
    S1 = np.zeros(K); S2 = np.zeros(K); FR = np.zeros(K)
    AB = np.zeros((K, NB), np.float64)
    for a, b, size, mode, bw, toc, nf, dur in TV._opus_packets_cached(path):
        a -= offset_s; b -= offset_s
        cap = TV.OPUS_BW_HZ[bw]
        above = TV.BAND_CENTERS > cap
        for k, o in interval_overlaps_bf(a, b, K, block_frames):
            frac = o / dur
            F_['celt_frac'][k] += o if mode == 'CELT' else 0.0
            F_['silk_frac'][k] += o if mode == 'SILK' else 0.0
            F_['hybrid_frac'][k] += o if mode == 'Hybrid' else 0.0
            F_['bw_idx'][k] += TV.OPUS_BW_IDX[bw] * o
            F_['stereo_frac'][k] += ((toc >> 2) & 1) * o
            W[k] += o
            B[k] += size * 8.0 * frac
            SW[k] += frac
            S1[k] += size * frac
            S2[k] += size * size * frac
            FR[k] += nf * frac
            AB[k] += above * o
    for k in range(K):
        if W[k] > 0:
            F_['kbps'][k] = B[k] / W[k] / 1000.0
            for n in ('celt_frac', 'silk_frac', 'hybrid_frac', 'stereo_frac'):
                F_[n][k] /= W[k]
            F_['bw_idx'][k] /= W[k]
            F_['frames_pkt'][k] = FR[k] / W[k]
            mean_b = S1[k] / max(SW[k], 1e-9)
            var = max(S2[k] / max(SW[k], 1e-9) - mean_b * mean_b, 0.0)
            F_['pkt_cv'][k] = math.sqrt(var) / (mean_b + 1e-9)
            AB[k] /= W[k]
    return F_, AB


def _bsum_time_2(x, T):
    out = x.new_zeros((NB, T))
    for c in range(2):
        out.index_add_(0, BIDX, x[c])
    return out


def _bsum_time_1(x, T):
    out = x.new_zeros((NB, T))
    out.index_add_(0, BIDX, x)
    return out


def copy_spectral_features_bf(s, K, T, pad, counts, block_frames):
    s20 = s[:, :F20, :]

    def block_sum(x):
        if pad:
            x = torch.nn.functional.pad(x, (0, pad))
        return x.reshape(NB, K, block_frames).sum(-1)

    def block_mean(x):
        return block_sum(x) / counts[None, :]

    p_bt = _bsum_time_2(s20.abs() ** 2, T)
    p_bk = block_sum(p_bt)
    logE = torch.log(p_bk + 1e-10)
    dip = logE - logE.mean(dim=1, keepdim=True)
    relmax = logE - logE.max(dim=0, keepdim=True).values
    mid = 0.5 * (s20[0] + s20[1]); side = 0.5 * (s20[0] - s20[1])
    mid_bk = block_sum(_bsum_time_1(mid.abs() ** 2, T))
    side_bk = block_sum(_bsum_time_1(side.abs() ** 2, T))
    log_sm = torch.log10((side_bk + 1e-12) / (mid_bk + 1e-12))
    pL = block_sum(_bsum_time_1(s20[0].abs() ** 2, T))
    pR = block_sum(_bsum_time_1(s20[1].abs() ** 2, T))
    cross = s20[0] * torch.conj(s20[1])
    cr = block_sum(_bsum_time_1(cross.real, T)); ci = block_sum(_bsum_time_1(cross.imag, T))
    lr_coh = torch.sqrt(cr * cr + ci * ci) / (torch.sqrt(pL * pR) + 1e-12)
    pm = mid.abs() ** 2
    sum_p = block_sum(_bsum_time_1(pm, T))
    sum_logp = block_sum(_bsum_time_1(torch.log(pm + 1e-12), T))
    npx = NBINS[:, None] * counts[None, :]
    safe_npx = npx.clamp_min(1.0)
    flat_raw = (torch.exp(sum_logp / safe_npx) / (sum_p / safe_npx + 1e-12)).clamp(1e-6, 2.0)
    flat = torch.where(npx > 0, flat_raw, torch.ones_like(flat_raw))
    level = p_bk.sum(dim=1) / counts.sum()
    low = (p_bt < (1e-4 * level)[:, None]).float()
    hole = block_mean(low)
    logp_bt = torch.log(p_bt + 1e-12)
    lp = torch.nn.functional.pad(logp_bt, (0, pad), mode='replicate') if pad else logp_bt
    flux = lp.reshape(NB, K, block_frames).std(dim=-1, unbiased=False)
    logE_db = 10.0 * torch.log10(p_bk + 1e-10)
    above_max = logE_db >= (logE_db.max(dim=0, keepdim=True).values - 50.0)
    bands = torch.arange(NB, dtype=torch.float32)[:, None]
    cutoff = (above_max.float() * bands).max(dim=0).values
    above_cut = (bands > cutoff[None, :]).float()
    hi_share = (p_bk * HI_MASK).sum(0) / (p_bk.sum(0) + 1e-12)
    return {'dip': dip, 'lr_coh': lr_coh, 'log_sm': log_sm, 'flat': flat,
            'hole': hole, 'flux': flux, 'relmax': relmax, 'above_cut': above_cut,
            'cutoff': cutoff, 'hi_share': hi_share}


def grid_cell_features_bf(aac, opus, aac_path, opus_path, offset_s=0.0, block_frames=REF_BF):
    """Reference-free [K, 32, 38] grid with all block values derived from block_frames."""
    sa = TR.stft_t(aac)
    so = TR.stft_t(opus)
    T = sa.shape[-1]
    K = (T + block_frames - 1) // block_frames
    pad = K * block_frames - T
    counts = torch.zeros(K)
    for k in range(K):
        counts[k] = max(0, min(block_frames, T - k * block_frames))
    with torch.no_grad():
        x_loc, K2 = TR.local_features_torch(sa[None], so[None], block_frames=block_frames)
        base = x_loc[0].permute(2, 1, 0).cpu().numpy().astype(np.float64)
        fa = copy_spectral_features_bf(sa, K, T, pad, counts, block_frames)
        fo = copy_spectral_features_bf(so, K, T, pad, counts, block_frames)
    assert K2 == K
    pa = aac_block_features_bf(aac_path, K, offset_s=offset_s, block_frames=block_frames)
    po, opus_above_bw = opus_block_features_bf(opus_path, K, offset_s=offset_s, block_frames=block_frames)
    cols = [base[:, :, j] for j in range(7)]

    def nk(x):
        return x.cpu().numpy().T.astype(np.float64) if torch.is_tensor(x) else np.asarray(x, np.float64).T

    for f_ in (fa, fo):
        for key in ('dip', 'lr_coh', 'log_sm', 'flat', 'hole', 'flux', 'relmax', 'above_cut'):
            cols.append(nk(f_[key]))
    cols.append(np.asarray(opus_above_bw, np.float64))
    for pre, p, f_ in (('aac', pa, fa), ('opus', po, fo)):
        for key in ('kbps', 'pkt_cv'):
            cols.append(np.repeat(p[key][:, None], NB, axis=1))
        for key in ('cutoff', 'hi_share'):
            arr = f_[key].cpu().numpy() if torch.is_tensor(f_[key]) else f_[key]
            cols.append(np.repeat(arr[:, None], NB, axis=1))
    for key in ('celt_frac', 'silk_frac', 'hybrid_frac', 'bw_idx', 'stereo_frac', 'frames_pkt'):
        cols.append(np.repeat(po[key][:, None], NB, axis=1))
    grid = np.stack(cols, axis=-1).astype(np.float32)
    assert grid.shape == (K, NB, 38), grid.shape
    if not np.isfinite(grid).all():
        raise ValueError('non-finite TVLocal features')
    return grid


# ---------------- compact local audio store ----------------
class CompactSourceStore:
    """Stores only each key's needed sample span as int16 to bound memory.

    crop(key, start, L) has the same q16/32768 values and padding semantics as
    tvlocal.SourceStore for every start/L used by the locked train/val entries.
    """
    def __init__(self, entries=None, decode_workers=4, verbose=True):
        self.spans = {}
        if entries:
            self.build(entries, decode_workers=decode_workers, verbose=verbose)

    def build(self, entries, decode_workers=4, verbose=True):
        need = {}
        for e in entries:
            s = int(e['start']); en = s + int(e['length'])
            for field in ('ref_key', 'aac_key', 'opus_key'):
                key = e[field]
                if key not in need:
                    need[key] = [s, en]
                else:
                    need[key][0] = min(need[key][0], s)
                    need[key][1] = max(need[key][1], en)
        items = sorted(need.items())

        def work(item):
            key, (a, b) = item
            path, tag = key.rsplit('|', 1)
            max_s = None if tag == 'full' else float(tag)
            arr = TV._q16(TR.decode(path, max_s))
            b2 = min(int(b), len(arr))
            a2 = min(int(a), b2)
            return key, a2, arr[a2:b2].copy()

        t0 = time.time()
        done = 0
        with ThreadPoolExecutor(max_workers=decode_workers) as ex:
            for key, a2, seg in ex.map(work, items):
                self.spans[key] = (a2, seg)
                done += 1
                if verbose and done % 150 == 0:
                    log('compact store', done, '/', len(items), 'elapsed', round(time.time() - t0, 1))
        if verbose:
            log('compact store built', len(self.spans), 'keys in', round(time.time() - t0, 1), 's')

    def path(self, key):
        return key.rsplit('|', 1)[0]

    def crop(self, key, start, L):
        a, arr = self.spans[key]
        rel = int(start) - a
        if rel < 0:
            raise KeyError('crop starts before compact span')
        L = int(L)
        seg = arr[rel:rel + L]
        if len(seg) < L:
            seg = np.pad(seg, ((0, L - len(seg)), (0, 0)))
        return seg.astype(np.float32) / 32768.0


# ---------------- data / evaluation helpers ----------------
def load_base_data(data_path=DEFAULT_DATA):
    d = torch.load(data_path, map_location='cpu', weights_only=False)
    return d['train_entries'], d['val_entries']


def split_audit(train_entries, val_entries):
    tg = {e['group'] for e in train_entries}
    vg = {e['group'] for e in val_entries}
    res = {
        'train_entries': len(train_entries), 'train_groups': len(tg),
        'val_entries': len(val_entries), 'val_groups': len(vg),
        'group_overlap': len(tg & vg),
        'expected': {'train_entries': 775, 'train_groups': 148,
                     'val_entries': 25, 'val_groups': 19, 'group_overlap': 0},
    }
    res['passed'] = (res['train_entries'] == 775 and res['train_groups'] == 148 and
                     res['val_entries'] == 25 and res['val_groups'] == 19 and
                     res['group_overlap'] == 0)
    return res


def rebuild_entries_with_bf(entries, bf, store, verbose=True):
    out = []
    t0 = time.time()
    for i, e in enumerate(entries):
        ref = store.crop(e['ref_key'], e['start'], e['length'])
        aac = store.crop(e['aac_key'], e['start'], e['length'])
        opus = store.crop(e['opus_key'], e['start'], e['length'])
        g = grid_cell_features_bf(aac, opus, store.path(e['aac_key']), store.path(e['opus_key']),
                                  offset_s=e['start'] / SR, block_frames=bf)
        ne = {k: e[k] for k in ('name', 'group', 'source', 'tag', 'ref_key', 'aac_key', 'opus_key', 'start', 'length')}
        ne['grid'] = g
        out.append(ne)
        if verbose and (i + 1) % 100 == 0:
            log('rebuilt BF', bf, 'grids', i + 1, '/', len(entries), 'elapsed', round(time.time() - t0, 1))
    return out


def compute_base_metrics(val_tds):
    return TV._val_base_metrics(val_tds)


def evaluate_r_maps(val_entries, val_tds, r_maps, base_metrics, bf):
    rows = []
    for e, td, r, (bs, bl) in zip(val_entries, val_tds, r_maps, base_metrics):
        nf = td.sp1.shape[1]
        Kexp = (nf + bf - 1) // bf
        if r.shape[0] != Kexp:
            raise ValueError(f'grid blocks {r.shape[0]} != ceil(eval frames {nf} / {bf})={Kexp} for {e["name"]}')
        rb = r.T.astype(np.float32)
        beta = np.zeros_like(rb)
        snr, lsd = td.blend_spectral_multi(rb, beta, bf)
        rows.append({'snr': float(snr), 'lsd': float(lsd),
                     'base_snr': float(bs), 'base_lsd': float(bl),
                     'd_snr': float(snr - bs), 'd_lsd': float(lsd - bl),
                     'track_id': e['name'], 'group': e['group'], 'source': e['source']})
    return rows


def summarize_rows(rows):
    st = TV._stats_from_rows(rows, [r['group'] for r in rows])
    st['score'] = float(np.mean([-r['d_snr'] + 25.0 * r['d_lsd'] for r in rows]))
    return st


def predict_maps(model, entries, mean, std, feat_idx, scale=1.0):
    return [TV.predict_grid(model, e['grid'], mean, std, feat_idx, scale=scale) for e in entries]


def score_model_on_validation(model, val_entries, val_tds, base_metrics, mean, std, feat_idx, bf):
    raw_maps = predict_maps(model, val_entries, mean, std, feat_idx, scale=1.0)
    scale_evals = {}
    scale_rows = {}
    for sc in SHRINK_GRID:
        rows = evaluate_r_maps(val_entries, val_tds, [r * sc for r in raw_maps], base_metrics, bf)
        st = summarize_rows(rows)
        scale_evals[str(float(sc))] = st
        scale_rows[float(sc)] = rows
    best_sc = min(SHRINK_GRID, key=lambda s: (scale_evals[str(float(s))]['score'], s))
    res = {
        'selected_scale': float(best_sc),
        'scale_evals': scale_evals,
        'summary': scale_evals[str(float(best_sc))],
        'summary_scale1': scale_evals['1.0'],
        'rows': scale_rows[float(best_sc)],
        'rows_scale1': scale_rows[1.0],
    }
    return res, raw_maps


def validation_loss_model(model, val_entries, val_tds, mean, std, feat_idx, base_metrics, bf):
    maps = predict_maps(model, val_entries, mean, std, feat_idx, scale=1.0)
    rows = evaluate_r_maps(val_entries, val_tds, maps, base_metrics, bf)
    return float(np.mean([-r['snr'] + 25.0 * r['lsd'] for r in rows]))


def compute_active_masks(val_entries, val_tds, bf):
    """Active validation cells: reference 20 kHz band-block energy within 55 dB of max.

    Uses the evaluation frame grid (padded STFT of the aligned reference mid).
    Returns [K, 32] boolean arrays aligned with predicted r maps.
    """
    masks = []
    bidx_t = torch.from_numpy(BAND_OF_BIN_NP[:F20]).long()
    for e, td in zip(val_entries, val_tds):
        K = e['grid'].shape[0]
        lag_ra = AE.find_lag(td.ref_full, td.aac)
        ref_shift = np.zeros((td.n_out, 2), np.float32)
        j0 = max(0, -lag_ra)
        j1 = min(td.n_out, len(td.ref_full) - lag_ra)
        if j1 > j0:
            ref_shift[j0:j1] = td.ref_full[j0 + lag_ra:j1 + lag_ra]
        ref_mid = 0.5 * (ref_shift[:, 0] + ref_shift[:, 1])
        ref_spec = AE.padded_stft(ref_mid)  # [T, F]
        T = ref_spec.shape[0]
        if (T + bf - 1) // bf != K:
            raise ValueError(f'active-mask block mismatch for {e["name"]}: {T} frames vs K={K}')
        pw = (np.abs(ref_spec[:, :F20].astype(np.complex128)) ** 2)  # [T, F20]
        if K * bf > T:
            pw = np.pad(pw, ((0, K * bf - T), (0, 0)))
        ebt = torch.from_numpy(pw.reshape(K, bf, F20).sum(axis=1))  # [K, F20]
        cell = torch.zeros((K, NB), dtype=torch.float64)
        cell.index_add_(1, bidx_t, ebt)
        logE = 10.0 * torch.log10(cell + 1e-20)
        act = (logE > (logE.max() - 55.0)).cpu().numpy()
        masks.append(act)
    return masks


def roughness_summary(r_maps, active_masks):
    vals = []
    for r, act in zip(r_maps, active_masks):
        diff = np.abs(r[1:, :] - r[:-1, :])
        mask = act[1:, :] & act[:-1, :]
        if mask.any():
            vals.append(diff[mask])
    if not vals:
        return {'mean_abs_step': 0.0, 'p95_abs_step': 0.0, 'active_adjacent_pairs': 0}
    v = np.concatenate(vals)
    return {'mean_abs_step': float(v.mean()), 'p95_abs_step': float(np.percentile(v, 95)),
            'active_adjacent_pairs': int(v.size)}


def smooth_map_time(r, kernel):
    half = len(kernel) // 2
    rp = np.pad(r, ((half, half), (0, 0)), mode='edge')
    out = np.zeros_like(r, dtype=np.float64)
    for i, w in enumerate(kernel):
        out += float(w) * rp[i:i + r.shape[0], :]
    return out


# ---------------- arms registry ----------------
ARM_ORDER = [
    'ABL-Lminus', 'ABL-Sminus', 'ABL-Bminus', 'ABL-Sonly',
    'BF-12', 'BF-23', 'BF-94', 'BF-188',
    'SMOOTH-0.00', 'SMOOTH-0.08', 'SMOOTH-0.20',
    'INF-3', 'INF-5',
]
ARM_SPECS = {
    'ABL-Lminus': {'kind': 'trained', 'group': 'ablation', 'feat_idx': SPECTRAL_IDX + BLOCK_IDX, 'bf': 47, 'lambda_time': 0.02},
    'ABL-Sminus': {'kind': 'trained', 'group': 'ablation', 'feat_idx': LOCAL_IDX + BLOCK_IDX, 'bf': 47, 'lambda_time': 0.02},
    'ABL-Bminus': {'kind': 'trained', 'group': 'ablation', 'feat_idx': LOCAL_IDX + SPECTRAL_IDX, 'bf': 47, 'lambda_time': 0.02},
    'ABL-Sonly': {'kind': 'trained', 'group': 'ablation', 'feat_idx': SPECTRAL_IDX, 'bf': 47, 'lambda_time': 0.02},
    'BF-12': {'kind': 'trained', 'group': 'block_duration', 'feat_idx': FEAT_IDX, 'bf': 12, 'lambda_time': 0.02},
    'BF-23': {'kind': 'trained', 'group': 'block_duration', 'feat_idx': FEAT_IDX, 'bf': 23, 'lambda_time': 0.02},
    'BF-94': {'kind': 'trained', 'group': 'block_duration', 'feat_idx': FEAT_IDX, 'bf': 94, 'lambda_time': 0.02},
    'BF-188': {'kind': 'trained', 'group': 'block_duration', 'feat_idx': FEAT_IDX, 'bf': 188, 'lambda_time': 0.02},
    'SMOOTH-0.00': {'kind': 'trained', 'group': 'smoothness', 'feat_idx': FEAT_IDX, 'bf': 47, 'lambda_time': 0.0},
    'SMOOTH-0.08': {'kind': 'trained', 'group': 'smoothness', 'feat_idx': FEAT_IDX, 'bf': 47, 'lambda_time': 0.08},
    'SMOOTH-0.20': {'kind': 'trained', 'group': 'smoothness', 'feat_idx': FEAT_IDX, 'bf': 47, 'lambda_time': 0.20},
    'INF-3': {'kind': 'inference', 'group': 'smoothness', 'bf': 47, 'kernel': [0.25, 0.5, 0.25]},
    'INF-5': {'kind': 'inference', 'group': 'smoothness', 'bf': 47, 'kernel': [0.1, 0.2, 0.4, 0.2, 0.1]},
}


# ---------------- training / scoring ----------------
def _sample_batch_diag(batch_entries, grids, store, feat_idx, mean, std, rng, bf, noise=True):
    crop_blocks = crop_block_count(bf)
    xs, sas, sos, srs = [], [], [], []
    for entry in batch_entries:
        g = grids[entry['_idx']]
        K = g.shape[0]
        max_start_samples = entry['length'] - CROP_L
        max_k0 = min(K - crop_blocks, max(0, max_start_samples // (bf * HOP)))
        k0 = rng.randrange(0, max_k0 + 1) if max_k0 > 0 else 0
        x = TV.standardize(g[k0:k0 + crop_blocks], mean, std, feat_idx)
        xt = torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1)))
        if noise and FEATURE_NOISE > 0:
            xt = xt + FEATURE_NOISE * torch.randn_like(xt)
        xs.append(xt)
        st_audio = entry['start'] + k0 * bf * HOP
        ref = store.crop(entry['ref_key'], st_audio, CROP_L)
        aac = store.crop(entry['aac_key'], st_audio, CROP_L)
        opus = store.crop(entry['opus_key'], st_audio, CROP_L)
        sas.append(TR.stft_t(aac)[None])
        sos.append(TR.stft_t(opus)[None])
        srs.append(TR.stft_t(ref)[None])
    f = torch.stack(xs, 0)
    sa = torch.cat(sas, 0); so = torch.cat(sos, 0); sr = torch.cat(srs, 0)
    return f, sa, so, sr


def train_arm_model(train_entries, val_entries, val_tds, base_metrics, store, arm,
                    out_ckpt, threads=4, verbose=True):
    spec = ARM_SPECS[arm]
    bf = spec['bf']; lam = spec['lambda_time']; feat_idx = list(spec['feat_idx'])
    torch.set_num_threads(min(int(threads), os.cpu_count() or 4))
    torch.manual_seed(SEED); np.random.seed(SEED); random.seed(SEED)
    rng = random.Random(SEED)
    grids = [e['grid'] for e in train_entries]
    mean, std = TV.fit_scaler(grids, feat_idx)
    model = TV.TVLocalNet(len(feat_idx))
    opt = torch.optim.AdamW(model.parameters(), lr=1.2e-3, weight_decay=2e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS)
    best = {'val_loss': 1e9, 'epoch': -1, 'state': None}
    hist = []
    for ep in range(1, EPOCHS + 1):
        model.train()
        order = list(range(len(train_entries)))
        rng.shuffle(order)
        losses = []; snrs = []; lsds = []
        for i in range(0, len(order), BATCH_SIZE):
            batch = [train_entries[j] for j in order[i:i + BATCH_SIZE]]
            f, sa, so, sr = _sample_batch_diag(batch, grids, store, feat_idx, mean, std, rng, bf, noise=True)
            r = model(f)  # [B,K,32]
            r_bt = r.permute(0, 2, 1)
            beta = torch.zeros_like(r_bt)
            loss, snr, lsd = TR.metric_loss_multi(sa, so, sr, r_bt, beta, alpha=25.0, block_frames=bf)
            reg = (0.0015 * (r ** 2).mean()
                   + lam * ((r[:, 1:, :] - r[:, :-1, :]) ** 2).mean()
                   + 0.01 * ((r[:, :, 1:] - r[:, :, :-1]) ** 2).mean())
            total = loss + reg
            opt.zero_grad(); total.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            losses.append(float(loss.detach())); snrs.append(float(snr.mean())); lsds.append(float(lsd.mean()))
        sched.step()
        model.eval()
        with torch.no_grad():
            vloss = validation_loss_model(model, val_entries, val_tds, mean, std, feat_idx, base_metrics, bf)
        rec = {'epoch': ep, 'train_loss': float(np.mean(losses)),
               'train_snr': float(np.mean(snrs)), 'train_lsd': float(np.mean(lsds)),
               'val_loss': float(vloss)}
        hist.append(rec)
        if verbose:
            log(arm, 'epoch', ep, 'train', round(rec['train_loss'], 4), 'val_loss', round(vloss, 4))
        if vloss < best['val_loss']:
            best = {'val_loss': float(vloss), 'epoch': ep,
                    'state': {k: v.detach().clone() for k, v in model.state_dict().items()}}
    model.load_state_dict(best['state'])
    ckpt = {
        'state_dict': best['state'], 'mean': mean, 'std': std,
        'in_dim': len(feat_idx), 'feat_idx': feat_idx, 'arch': 'tvlocal',
        'channels': 48, 'dropout': 0.2, 'ceiling': CEILING,
        'seed': SEED, 'epochs': EPOCHS, 'batch_size': BATCH_SIZE,
        'noise': FEATURE_NOISE, 'weight_decay': 2e-3, 'lr': 1.2e-3,
        'best_epoch': best['epoch'], 'val_loss': best['val_loss'],
        'history': hist, 'tag': f'tvlocal_diag_{arm}', 'block_frames': bf,
        'lambda_time': lam, 'arm': arm,
    }
    os.makedirs(os.path.dirname(out_ckpt), exist_ok=True)
    torch.save(ckpt, out_ckpt)
    if verbose:
        log(arm, 'best epoch', best['epoch'], 'val_loss', round(best['val_loss'], 4), 'saved', os.path.basename(out_ckpt))
    return model, ckpt


def run_single_trained_arm(arm, out_dir, threads, base_train, base_val, store,
                           val_tds, base_metrics, checks_file=None, require_ready=False):
    init_runtime()
    if require_ready:
        verify_ready(checks_file or DEFAULT_CHECKS_OUT)
    spec = ARM_SPECS[arm]
    bf = spec['bf']; lam = spec['lambda_time']; feat_idx = list(spec['feat_idx'])
    t0 = time.time()
    if bf != REF_BF:
        train_entries = rebuild_entries_with_bf(base_train, bf, store)
        val_entries = rebuild_entries_with_bf(base_val, bf, store)
    else:
        train_entries = base_train
        val_entries = base_val
    for i, e in enumerate(train_entries):
        e['_idx'] = i
    ckpt_path = os.path.join(out_dir, 'ckpt', f'tvlocal_diag_{arm}.pt')
    model, ckpt = train_arm_model(train_entries, val_entries, val_tds, base_metrics, store,
                                  arm, ckpt_path, threads=threads)
    res, raw_maps = score_model_on_validation(model, val_entries, val_tds, base_metrics,
                                              ckpt['mean'], ckpt['std'], feat_idx, bf)
    active_masks = compute_active_masks(val_entries, val_tds, bf)
    sel_scale = res['selected_scale']
    rough = roughness_summary([r * sel_scale for r in raw_maps], active_masks)
    out = {
        'arm': arm, 'kind': 'trained', 'group': spec['group'],
        'config': {
            'feat_idx': feat_idx, 'feature_count': len(feat_idx),
            'used_features': [TV.FEATURE_NAMES[i] for i in feat_idx],
            'block_frames': bf, 'block_seconds': block_seconds(bf),
            'lambda_time': lam, 'lambda_freq': 0.01,
            'crop_frames': 1 + CROP_L // HOP, 'crop_blocks': crop_block_count(bf),
        },
        'best_epoch': ckpt['best_epoch'], 'checkpoint_val_loss': ckpt['val_loss'],
        'history': ckpt['history'],
        'selected_scale': res['selected_scale'], 'scale_evals': res['scale_evals'],
        'summary': res['summary'], 'summary_scale1': res['summary_scale1'],
        'rows': res['rows'], 'rows_scale1': res['rows_scale1'],
        'roughness': rough,
        'checkpoint_file': os.path.basename(ckpt_path),
        'runtime_seconds': round(time.time() - t0, 1),
    }
    os.makedirs(out_dir, exist_ok=True)
    out_json = os.path.join(out_dir, f'arm_{arm}.json')
    with open(out_json, 'w') as fh:
        json.dump(out, fh, indent=1)
    log(arm, 'validation selected scale', sel_scale,
        'dSNR', round(res['summary']['mean_d_snr'], 4),
        'dLSD', round(res['summary']['mean_d_lsd'], 5),
        'both', res['summary']['both_wins'], 'runtime', out['runtime_seconds'])
    return out


def verify_ready(checks_file):
    checks = json.load(open(checks_file))
    if not checks.get('passed'):
        raise SystemExit('D1-D7 checks did not pass; do not train or evaluate arms')
    head = subprocess.check_output(['git', '-C', REPO, 'rev-parse', 'HEAD']).decode().strip()
    status = subprocess.check_output(['git', '-C', REPO, 'status', '--porcelain']).decode().strip()
    if status:
        raise SystemExit('working tree is not clean; commit diagnostics code and checks before running arms')
    return head, checks


# ---------------- checks D1-D7 ----------------
def run_checks(work_dir, data_path, ckpt_dir, val_results_path, out_path, threads=8):
    init_runtime()
    torch.set_num_threads(min(int(threads), os.cpu_count() or 4))
    t0 = time.time()
    train_entries, val_entries = load_base_data(data_path)
    split = split_audit(train_entries, val_entries)
    if not split['passed']:
        raise SystemExit('split audit failed: ' + json.dumps(split))
    # validation audio (25 x 20 s keys only) and cached grids
    store = TV.SourceStore()
    for e in val_entries:
        for k in ('ref_key', 'aac_key', 'opus_key'):
            store.get(e[k])
    val_tds = TV.build_val_tds(val_entries, store)
    base_metrics = compute_base_metrics(val_tds)
    log('checks: loaded train/val and built 25 validation TrackData in', round(time.time() - t0, 1), 's')

    # D1: K from STFT frames; no pad/truncate alignment
    e0, td0 = val_entries[0], val_tds[0]
    aac0 = store.crop(e0['aac_key'], e0['start'], e0['length'])
    opus0 = store.crop(e0['opus_key'], e0['start'], e0['length'])
    T_src = int(TR.stft_t(aac0).shape[-1])
    K_src = int((T_src + REF_BF - 1) // REF_BF)
    T_eval = int(td0.sp1.shape[1])
    K_eval = int((T_eval + REF_BF - 1) // REF_BF)
    all_grid_match = all(int(e['grid'].shape[0]) == int(((1 + int(e['length']) // HOP) + REF_BF - 1) // REF_BF)
                         for e in val_entries)
    all_eval_match = all(int(e['grid'].shape[0]) == int((td.sp1.shape[1] + REF_BF - 1) // REF_BF)
                         for e, td in zip(val_entries, val_tds))
    D1 = {
        'description': 'K = ceil(STFT frames / BF), not bin count; no pad/truncate block alignment',
        'source_frames_20s': T_src, 'source_blocks_bf47': K_src,
        'grid_blocks_entry0': int(e0['grid'].shape[0]),
        'eval_frames_entry0': T_eval, 'eval_blocks_bf47': K_eval,
        'protocol_check_k_is_40': (K_src == 40 and int(e0['grid'].shape[0]) == 40 and K_eval == 40),
        'all_val_grid_blocks_match_source_frames': bool(all_grid_match),
        'all_val_eval_blocks_match_grid_blocks': bool(all_eval_match),
        'eval_block_alignment': 'assert grid blocks == ceil(eval frames / BF); no truncation/repeat',
        'passed': bool(K_src == 40 and int(e0['grid'].shape[0]) == 40 and K_eval == 40 and
                       all_grid_match and all_eval_match),
    }
    log('D1', D1['passed'], T_src, K_src, int(e0['grid'].shape[0]), T_eval, K_eval)

    # D2: all blocks applied and time-aligned
    nf = 1880; K = (nf + REF_BF - 1) // REF_BF  # 40 blocks x 47 frames = 1880
    rng = np.random.default_rng(SEED)
    spec1 = (rng.standard_normal((2, nf, 1025)) + 1j * rng.standard_normal((2, nf, 1025))).astype(np.complex64)
    spec2 = (rng.standard_normal((2, nf, 1025)) + 1j * rng.standard_normal((2, nf, 1025))).astype(np.complex64)
    z = np.zeros((NB, K), np.float32); beta = np.zeros_like(z)
    base_spec = AE.fuse_spectral_mode(z, beta, spec1, spec2, REF_BF)
    blocks = np.minimum(np.arange(nf) // REF_BF, K - 1)
    block_list = [int(x) for x in np.unique(blocks)]
    counts = [int(np.sum(blocks == b)) for b in range(K)]
    middle = K // 2
    last = K - 1

    def one_block_check(k):
        r = np.zeros((NB, K), np.float32)
        r[:, k] = (0.35 + 0.15 * np.sin(np.arange(NB) * 0.4)).astype(np.float32)
        out = AE.fuse_spectral_mode(r, beta, spec1, spec2, REF_BF)
        per_frame = np.max(np.abs(out - base_spec), axis=(0, 2))
        changed = np.where(per_frame > 1e-6)[0]
        expected = np.where(blocks == k)[0]
        only = bool(np.array_equal(changed, expected))
        return {'block': int(k), 'expected_frames': int(len(expected)),
                'expected_first_last': [int(expected[0]), int(expected[-1])],
                'changed_frames': int(len(changed)),
                'only_this_block': only,
                'changed_any': bool(len(changed) > 0)}

    mid_chk = one_block_check(middle)
    last_chk = one_block_check(last)
    D2 = {
        'description': 'all blocks applied and time-aligned; no repeated earlier block',
        'frames': nf, 'block_frames': REF_BF, 'K': K,
        'block_list_is_0_to_K_minus_1': bool(block_list == list(range(K))),
        'block_frame_counts': counts,
        'middle_block': mid_chk, 'last_block': last_chk,
        'passed': bool(block_list == list(range(K)) and counts[0] == REF_BF and counts[-1] == REF_BF and
                       mid_chk['only_this_block'] and mid_chk['changed_any'] and
                       last_chk['only_this_block'] and last_chk['changed_any']),
    }
    log('D2', D2['passed'], mid_chk, last_chk)

    # D3: band alignment
    bands_tested = 0; nonempty = 0; empty = 0; changed_nonempty = 0; outside = 0
    band_summary = []
    for b in range(NB):
        bins = np.where(BAND_OF_BIN_NP[:1025] == b)[0]
        r = np.zeros((NB, K), np.float32)
        r[b, :] = (0.45 + 0.1 * np.sin(np.arange(K) * 0.3)).astype(np.float32)
        out = AE.fuse_spectral_mode(r, beta, spec1, spec2, REF_BF)
        per_bin = np.max(np.abs(out - base_spec), axis=(0, 1))
        changed_bins = np.where(per_bin > 1e-6)[0]
        if len(bins) == 0:
            empty += 1
            ok_nonempty = True
            ok_outside = (len(changed_bins) == 0)
        else:
            nonempty += 1
            ok_nonempty = (len(changed_bins) > 0)
            ok_outside = bool(np.all(np.isin(changed_bins, bins)))
            if ok_nonempty: changed_nonempty += 1
        if not ok_outside: outside += 1
        bands_tested += 1
        band_summary.append({'band': b, 'bins': int(len(bins)), 'changed_bins': int(len(changed_bins)),
                             'only_own_band': bool(ok_outside), 'nonempty_changed': bool(ok_nonempty) if len(bins) else True})
    D3 = {
        'description': 'changing r in one band changes only bins belonging to that band',
        'bands_tested': bands_tested, 'nonempty_bands': nonempty, 'empty_bands': empty,
        'nonempty_bands_with_change': changed_nonempty,
        'bands_with_changes_outside_own_band': outside,
        'per_band': band_summary,
        'passed': bool(outside == 0 and changed_nonempty == nonempty),
    }
    log('D3', D3['passed'], 'nonempty', nonempty, 'empty', empty, 'outside', outside)

    # D4: training cache vs inference grid builder parity
    tr_e = train_entries[0]
    st4 = TV.SourceStore()
    ref4 = st4.crop(tr_e['ref_key'], tr_e['start'], tr_e['length'])
    aac4 = st4.crop(tr_e['aac_key'], tr_e['start'], tr_e['length'])
    opus4 = st4.crop(tr_e['opus_key'], tr_e['start'], tr_e['length'])
    grid4 = grid_cell_features_bf(aac4, opus4, st4.path(tr_e['aac_key']), st4.path(tr_e['opus_key']),
                                  offset_s=tr_e['start'] / SR, block_frames=REF_BF)
    max_diff = float(np.max(np.abs(grid4.astype(np.float64) - tr_e['grid'].astype(np.float64))))
    D4 = {
        'description': 'training feature cache equals inference grid builder for one training entry',
        'entry': tr_e['name'], 'shape': list(grid4.shape),
        'max_abs_diff': max_diff, 'tolerance': 1e-5,
        'passed': bool(max_diff <= 1e-5 and grid4.shape == tr_e['grid'].shape),
    }
    log('D4', D4['passed'], 'max_abs_diff', max_diff)

    # D5/D6: existing C8 bounds and C7 zero baseline checks
    sc = TV.selfcheck_c7_c8()
    D5 = {'description': 'no-generation bounds (existing C8 safety check)', **sc['C8_safety_bounds']}
    D5['passed'] = bool(sc['C8_safety_bounds']['passed'])
    D6 = {'description': 'zero baseline through candidate fusion path matches B0 (existing C7)',
          **sc['C7_zero']}
    D6['passed'] = bool(sc['C7_zero']['passed'])
    log('D5', D5['passed'], 'D6', D6['passed'])

    # D7: archived candidate reproduction on 25 validation entries under corrected loop
    cand_m, cand_ck = TV.load_tv_model(os.path.join(ckpt_dir, 'tvlocal_candidate.pt'))
    raw_maps = predict_maps(cand_m, val_entries, cand_ck['mean'], cand_ck['std'], cand_ck['feat_idx'], scale=1.0)
    rows = evaluate_r_maps(val_entries, val_tds, raw_maps, base_metrics, REF_BF)
    rec = summarize_rows(rows)
    vr = json.load(open(val_results_path))
    arch = vr['candidate']['summary']
    d_snr_diff = abs(rec['mean_d_snr'] - arch['mean_d_snr'])
    d_lsd_diff = abs(rec['mean_d_lsd'] - arch['mean_d_lsd'])
    D7 = {
        'description': 'archived TVLocal-38 candidate reproduces saved validation results under corrected loop',
        'archived': {'mean_d_snr': arch['mean_d_snr'], 'mean_d_lsd': arch['mean_d_lsd'],
                     'both_wins': arch['both_wins']},
        'recomputed': {'mean_d_snr': rec['mean_d_snr'], 'mean_d_lsd': rec['mean_d_lsd'],
                       'both_wins': rec['both_wins']},
        'abs_diff_snr_db': d_snr_diff, 'abs_diff_lsd_db': d_lsd_diff,
        'tolerance_db': 1e-3,
        'passed': bool(d_snr_diff <= 1e-3 and d_lsd_diff <= 1e-3 and
                       rec['both_wins'] == arch['both_wins']),
    }
    log('D7', D7['passed'], 'recomputed', round(rec['mean_d_snr'], 5), round(rec['mean_d_lsd'], 6),
        rec['both_wins'], 'diff', d_snr_diff, d_lsd_diff)

    # Extra implementation verification: BF grid shapes on one entry
    bf_shapes = []
    bf_ok = True
    aac_e = store.crop(e0['aac_key'], e0['start'], e0['length'])
    opus_e = store.crop(e0['opus_key'], e0['start'], e0['length'])
    for bf in (12, 23, 94, 188):
        g = grid_cell_features_bf(aac_e, opus_e, store.path(e0['aac_key']), store.path(e0['opus_key']),
                                  offset_s=e0['start'] / SR, block_frames=bf)
        exp = int((T_src + bf - 1) // bf)
        ok = (g.shape[0] == exp)
        bf_ok = bf_ok and ok
        bf_shapes.append({'bf': bf, 'block_seconds': round(block_seconds(bf), 6),
                          'source_frames': T_src, 'expected_blocks': exp,
                          'grid_blocks': int(g.shape[0]),
                          'crop_frames': 1 + CROP_L // HOP,
                          'crop_blocks': crop_block_count(bf), 'passed': bool(ok)})
    extra_bf = {'description': 'non-47 BF grid block counts derive from STFT frames and BF', 'arms': bf_shapes, 'passed': bool(bf_ok)}

    checks = {
        'schema_version': 1,
        'date': '2026-12-28',
        'protocol': PROTOCOL,
        'git_commit': subprocess.check_output(['git', '-C', REPO, 'rev-parse', 'HEAD']).decode().strip(),
        'python': sys.version.split()[0],
        'torch': torch.__version__,
        'split_audit': split,
        'D1': D1, 'D2': D2, 'D3': D3, 'D4': D4, 'D5': D5, 'D6': D6, 'D7': D7,
        'extra_block_duration_shapes': extra_bf,
        'runtime_seconds': round(time.time() - t0, 1),
    }
    checks['passed'] = bool(split['passed'] and all(checks[k]['passed'] for k in ('D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7')) and bf_ok)
    s = json.dumps(checks, indent=1)
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in s, pat
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    open(out_path, 'w').write(s + '\n')
    log('checks passed' if checks['passed'] else 'CHECKS FAILED', 'wrote', out_path, 'runtime', checks['runtime_seconds'])
    return checks


# ---------------- inference smoothing / references / comparisons ----------------
def evaluate_inference_arms(val_entries, val_tds, base_metrics, ckpt_path, threads=4):
    init_runtime()
    torch.set_num_threads(min(int(threads), os.cpu_count() or 4))
    model, ck = TV.load_tv_model(ckpt_path)
    raw_maps = predict_maps(model, val_entries, ck['mean'], ck['std'], ck['feat_idx'], scale=1.0)
    active_masks = compute_active_masks(val_entries, val_tds, REF_BF)
    ref_rough = roughness_summary(raw_maps, active_masks)
    out = {}
    for arm in ('INF-3', 'INF-5'):
        kernel = ARM_SPECS[arm]['kernel']
        maps = [smooth_map_time(r, kernel) for r in raw_maps]
        rows = evaluate_r_maps(val_entries, val_tds, maps, base_metrics, REF_BF)
        summary = summarize_rows(rows)
        out[arm] = {
            'arm': arm, 'kind': 'inference', 'group': 'smoothness',
            'config': {'block_frames': REF_BF, 'kernel': kernel, 'selected_scale': 1.0},
            'selected_scale': 1.0,
            'scale_evals': {'1.0': summary},
            'summary': summary, 'summary_scale1': summary,
            'rows': rows, 'rows_scale1': rows,
            'roughness': roughness_summary(maps, active_masks),
        }
    return out, ref_rough


def load_reference_arms(val_results_path, ref_roughness=None):
    vr = json.load(open(val_results_path))

    def mk(name, d, source):
        rows = []
        for r in d['rows']:
            rows.append({k: r[k] for k in ('track_id', 'group', 'source', 'snr', 'lsd',
                                           'base_snr', 'base_lsd', 'd_snr', 'd_lsd')})
        summary = dict(d['summary'])
        summary['score'] = float(np.mean([-r['d_snr'] + 25.0 * r['d_lsd'] for r in rows]))
        entry = {
            'arm': name, 'kind': 'reference', 'group': 'reference', 'source': source,
            'selected_scale': float(d.get('selected_scale', 1.0)),
            'scale_evals': {str(k): v for k, v in d.get('scale_evals', {}).items()},
            'summary': summary, 'summary_scale1': summary,
            'rows': rows, 'rows_scale1': rows,
        }
        if name == 'REF_full38' and ref_roughness is not None:
            entry['roughness'] = ref_roughness
        return entry

    out = {
        'REF_full38': mk('REF_full38', vr['candidate'],
                         'archived TVLocal-38 candidate (BF=47, lambda_time=0.02, scale 1.0); reused unchanged except D7 reproduction check'),
        'REF_ctrl_tv7': mk('REF_ctrl_tv7', vr['models']['ctrl_tv7'],
                           'existing C1 ctrl_tv7 validation values, reused unchanged'),
        'REF_ctrl_tv14': mk('REF_ctrl_tv14', vr['models']['ctrl_tv14'],
                            'existing C2 ctrl_tv14 validation values, reused unchanged'),
    }
    return out


def _paired_compare(rows_arm, rows_ref):
    ref_by = {r['track_id']: r for r in rows_ref}
    ids = [r['track_id'] for r in rows_arm]
    if any(i not in ref_by for i in ids):
        raise ValueError('row ids mismatch between arm and reference')
    ref_aligned = [ref_by[i] for i in ids]
    groups = [r['group'] for r in rows_arm]
    uniq = sorted(set(groups))
    idx_by = [np.array([i for i, g in enumerate(groups) if g == grp]) for grp in uniq]
    gain_snr = np.array([a['d_snr'] - b['d_snr'] for a, b in zip(rows_arm, ref_aligned)], dtype=np.float64)
    gain_lsd = np.array([b['d_lsd'] - a['d_lsd'] for a, b in zip(rows_arm, ref_aligned)], dtype=np.float64)

    def boot(x):
        rng = np.random.default_rng(TEST_SEED)
        vals = []
        for _ in range(2000):
            pick = rng.integers(0, len(idx_by), len(idx_by))
            sub = np.concatenate([idx_by[i] for i in pick])
            vals.append(float(np.mean(x[sub])))
        return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]

    ci_snr = boot(gain_snr); ci_lsd = boot(gain_lsd)
    return {
        'n': len(ids), 'n_groups': len(uniq),
        'gain_d_snr_mean': float(gain_snr.mean()), 'gain_d_snr_ci95_group': ci_snr,
        'gain_d_lsd_mean': float(gain_lsd.mean()), 'gain_d_lsd_ci95_group': ci_lsd,
        'loss_d_snr_mean': float(-gain_snr.mean()), 'loss_d_snr_ci95_group': [-ci_snr[1], -ci_snr[0]],
        'loss_d_lsd_mean': float(-gain_lsd.mean()), 'loss_d_lsd_ci95_group': [-ci_lsd[1], -ci_lsd[0]],
    }


def build_comparisons(arms):
    ref = arms['REF_full38']
    comparisons = {'feature_ablation': {}, 'block_duration': {}, 'weight_smoothness': {}}
    # ablation: removing features lowers dSNR or raises dLSD vs full-38
    for arm in ('ABL-Lminus', 'ABL-Sminus', 'ABL-Bminus', 'ABL-Sonly'):
        c = _paired_compare(arms[arm]['rows'], ref['rows'])
        c['both_wins_delta'] = int(arms[arm]['summary']['both_wins'] - ref['summary']['both_wins'])
        c['loss_d_snr_threshold_met'] = bool(c['loss_d_snr_mean'] >= 0.10)
        c['loss_d_snr_ci_excludes_zero'] = bool(c['loss_d_snr_ci95_group'][0] > 0)
        c['loss_d_lsd_threshold_met'] = bool(c['loss_d_lsd_mean'] >= 0.005)
        c['loss_d_lsd_ci_excludes_zero'] = bool(c['loss_d_lsd_ci95_group'][0] > 0)
        contributing = bool((c['loss_d_snr_threshold_met'] and c['loss_d_snr_ci_excludes_zero']) or
                            (c['loss_d_lsd_threshold_met'] and c['loss_d_lsd_ci_excludes_zero']))
        c['wording'] = 'contributing' if contributing else 'not established'
        comparisons['feature_ablation'][arm] = c
    # block duration: higher dSNR and lower dLSD vs BF=47, CIs exclude zero, both wins +2
    for arm in ('BF-12', 'BF-23', 'BF-94', 'BF-188'):
        c = _paired_compare(arms[arm]['rows'], ref['rows'])
        c['both_wins_delta'] = int(arms[arm]['summary']['both_wins'] - ref['summary']['both_wins'])
        c['snr_gain_threshold_met'] = bool(c['gain_d_snr_mean'] >= 0.10)
        c['snr_ci_excludes_zero'] = bool(c['gain_d_snr_ci95_group'][0] > 0)
        c['lsd_gain_threshold_met'] = bool(c['gain_d_lsd_mean'] >= 0.005)
        c['lsd_ci_excludes_zero'] = bool(c['gain_d_lsd_ci95_group'][0] > 0)
        c['both_wins_delta_ge_2'] = bool(c['both_wins_delta'] >= 2)
        supported = bool(c['snr_gain_threshold_met'] and c['snr_ci_excludes_zero'] and
                         c['lsd_gain_threshold_met'] and c['lsd_ci_excludes_zero'] and
                         c['both_wins_delta_ge_2'])
        c['wording'] = 'supported' if supported else 'not supported'
        comparisons['block_duration'][arm] = c
    # weight smoothness: positive dSNR and lower dLSD gains, CIs exclude zero, both wins not lower
    for arm in ('SMOOTH-0.00', 'SMOOTH-0.08', 'SMOOTH-0.20', 'INF-3', 'INF-5'):
        c = _paired_compare(arms[arm]['rows'], ref['rows'])
        c['both_wins_delta'] = int(arms[arm]['summary']['both_wins'] - ref['summary']['both_wins'])
        c['snr_gain_positive'] = bool(c['gain_d_snr_mean'] > 0)
        c['snr_ci_excludes_zero'] = bool(c['gain_d_snr_ci95_group'][0] > 0)
        c['lsd_gain_positive'] = bool(c['gain_d_lsd_mean'] > 0)
        c['lsd_ci_excludes_zero'] = bool(c['gain_d_lsd_ci95_group'][0] > 0)
        c['both_wins_not_lower'] = bool(c['both_wins_delta'] >= 0)
        supported = bool(c['snr_gain_positive'] and c['snr_ci_excludes_zero'] and
                         c['lsd_gain_positive'] and c['lsd_ci_excludes_zero'] and
                         c['both_wins_not_lower'])
        c['wording'] = 'supported' if supported else 'no benefit'
        comparisons['weight_smoothness'][arm] = c
    return comparisons


# ---------------- report ----------------
def _ci(ci, nd=4):
    return f'[{ci[0]:+.{nd}f}, {ci[1]:+.{nd}f}]'


def render_report(res):
    L = []
    L.append('# TVLocal-38 validation-only diagnostics: feature ablation, block duration and weight smoothness')
    L.append('')
    L.append('Date: 2026-12-28. Protocol: [`rulenet-timevarying-diagnostics-predeclared-20261228.md`](rulenet-timevarying-diagnostics-predeclared-20261228.md).')
    L.append('Checks: [`rulenet-timevarying-diagnostics-checks.json`](rulenet-timevarying-diagnostics-checks.json). Results JSON: [`rulenet-timevarying-diagnostics-results.json`](rulenet-timevarying-diagnostics-results.json).')
    L.append('Code: [`research/models/rulenet/tvlocal_diagnostics.py`](../models/rulenet/tvlocal_diagnostics.py). Code commit: `%s`.' % res.get('git_commit', 'unknown'))
    L.append('')
    L.append('## Scope and status')
    L.append('')
    L.append('- This is a **validation-only exploratory diagnostic**. It uses the 25 validation entries (19 recording groups) and the 775 training entries (148 groups); zero group overlap. Validation was exposed during TVLocal-38 design, so these are not blind confirmation.')
    L.append('- No untouched test set was unlocked, decoded for features or scored. The closed `U_direct` test was **not** re-run. No production promotion is claimed; production stays on `presets/rule-v1.json`.')
    L.append('- All arms and checks in the predeclared protocol ran once as specified; no arm was dropped. D1-D7 checks: **%s**.' % ('passed' if res.get('checks', {}).get('passed') else 'FAILED'))
    L.append('')
    ch = res.get('checks', {})
    L.append('## Pre-run checks D1-D7 and split audit')
    L.append('')
    L.append('| Check | Result | Key numbers |')
    L.append('|---|---|---|')
    if ch:
        d1 = ch.get('D1', {}); d2 = ch.get('D2', {}); d3 = ch.get('D3', {}); d4 = ch.get('D4', {})
        d5 = ch.get('D5', {}); d6 = ch.get('D6', {}); d7 = ch.get('D7', {})
        L.append(f"| D1 frames-based K, no alignment | {'pass' if d1.get('passed') else 'fail'} | source frames {d1.get('source_frames_20s')}; grid K {d1.get('grid_blocks_entry0')}; eval blocks {d1.get('eval_blocks_bf47')} |")
        L.append(f"| D2 all blocks applied/time-aligned | {'pass' if d2.get('passed') else 'fail'} | middle block changed only own {d2.get('middle_block', {}).get('expected_frames')} frames; last block changed only own {d2.get('last_block', {}).get('expected_frames')} frames |")
        L.append(f"| D3 band alignment | {'pass' if d3.get('passed') else 'fail'} | {d3.get('nonempty_bands')} non-empty bands; {d3.get('bands_with_changes_outside_own_band')} outside-band leaks |")
        L.append(f"| D4 feature parity | {'pass' if d4.get('passed') else 'fail'} | max abs diff {d4.get('max_abs_diff', 0):.3g} (limit 1e-5) |")
        L.append(f"| D5 no-generation bounds (C8) | {'pass' if d5.get('passed') else 'fail'} | max magnitude excess {d5.get('max_magnitude_excess', 0):.3g} |")
        L.append(f"| D6 zero baseline (C7) | {'pass' if d6.get('passed') else 'fail'} | max diff {max(d6.get('abs_diff', {}).values()) if d6.get('abs_diff') else 0:.3g} dB |")
        L.append(f"| D7 archived reference reproduction | {'pass' if d7.get('passed') else 'fail'} | recomputed {d7.get('recomputed', {}).get('mean_d_snr', 0):+.4f} dB / {d7.get('recomputed', {}).get('mean_d_lsd', 0):+.5f} dB, {d7.get('recomputed', {}).get('both_wins')}/25 both |")
        sa = ch.get('split_audit', {})
        L.append('')
        L.append('Split audit: %s training entries / %s groups, %s validation entries / %s groups, group overlap %s. Extra block-duration feature shapes: %s.' % (
            sa.get('train_entries'), sa.get('train_groups'), sa.get('val_entries'), sa.get('val_groups'), sa.get('group_overlap'),
            'pass' if ch.get('extra_block_duration_shapes', {}).get('passed') else 'fail'))
    L.append('')
    L.append('Metrics are aligned 48 kHz stereo, full-band SNR and EW-LSD <=20 kHz with per-track global gain match. Delta is versus frozen rule B0 on the same validation entries; positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% recording-group percentile bootstraps (2000 resamples, seed 20261228). For trained arms the selected scale is used in comparisons; scale 1.0 values are listed below each table and full summaries (median, worst, SNR wins, EW-LSD wins, both wins, both scales) are in the results JSON. The archived full-38 candidate (BF=47, lambda_time=0.02, scale 1.0) and existing C1/C2 validation rows are reused unchanged; D7 confirms the archived candidate numbers.')
    L.append('')
    arms = res.get('arms', {})
    L.append('## Feature-group ablation (BF=47)')
    L.append('')
    L.append('| Arm | Features | Scale | Mean ΔSNR dB [CI] | Mean ΔEW-LSD dB [CI] | Both wins | Loss ΔSNR / loss ΔEW-LSD [CI] | Wording |')
    L.append('|---|---|---:|---|---|---:|---|---|')
    ref = arms.get('REF_full38', {})
    def row_line(name, feats):
        a = arms.get(name, {})
        s = a.get('summary', {})
        return f"| {name} | {feats} | {a.get('selected_scale', 1.0):g} | {s.get('mean_d_snr', 0):+.4f} {_ci(s.get('snr_ci95_group', [0, 0]))} | {s.get('mean_d_lsd', 0):+.5f} {_ci(s.get('lsd_ci95_group', [0, 0]), 5)} | {s.get('both_wins', 0)}/25 | | |"
    if ref:
        rs = ref.get('summary', {})
        L.append(f"| REF full-38 | L+S+B (38) | 1.0 | **{rs.get('mean_d_snr', 0):+.4f}** {_ci(rs.get('snr_ci95_group', [0, 0]))} | **{rs.get('mean_d_lsd', 0):+.5f}** {_ci(rs.get('lsd_ci95_group', [0, 0]), 5)} | **{rs.get('both_wins', 0)}/25** | reference | - |")
    for name, feats in (('ABL-Lminus', 'S+B (31)'), ('ABL-Sminus', 'L+B (21)'), ('ABL-Bminus', 'L+S (24)'), ('ABL-Sonly', 'S (17)')):
        a = arms.get(name, {}); s = a.get('summary', {})
        c = res.get('comparisons', {}).get('feature_ablation', {}).get(name, {})
        L.append(f"| {name} | {feats} | {a.get('selected_scale', 1.0):g} | {s.get('mean_d_snr', 0):+.4f} {_ci(s.get('snr_ci95_group', [0, 0]))} | {s.get('mean_d_lsd', 0):+.5f} {_ci(s.get('lsd_ci95_group', [0, 0]), 5)} | {s.get('both_wins', 0)}/25 | {c.get('loss_d_snr_mean', 0):+.4f} {_ci(c.get('loss_d_snr_ci95_group', [0, 0]))} / {c.get('loss_d_lsd_mean', 0):+.5f} {_ci(c.get('loss_d_lsd_ci95_group', [0, 0]), 5)} | **{c.get('wording', 'n/a')}** |")
    L.append('')
    L.append('Scale 1.0 mean ΔSNR / ΔEW-LSD: ' + '; '.join(
        f"{n} {arms.get(n, {}).get('summary_scale1', {}).get('mean_d_snr', 0):+.4f} / {arms.get(n, {}).get('summary_scale1', {}).get('mean_d_lsd', 0):+.5f}"
        for n in ('ABL-Lminus', 'ABL-Sminus', 'ABL-Bminus', 'ABL-Sonly')) + '.')
    L.append('')
    L.append('Wording rule: a feature group is **contributing** only if removing it lowers mean ΔSNR by at least 0.10 dB or raises mean ΔEW-LSD by at least 0.005 dB versus full-38 and the paired 95% group CI of that loss excludes zero. Single-group references are descriptive only: C1 `ctrl_tv7` (L only) +0.5280 dB / -0.01209 dB, 23/25 both; C2 `ctrl_tv14` (B only) +0.4206 dB / -0.01084 dB, 16/25 both (values from the archived validation results, not retrained).')
    L.append('')
    L.append('## Block duration (all 38 features, lambda_time=0.02)')
    L.append('')
    L.append('| Arm | BF (seconds) | Scale | Mean ΔSNR dB [CI] | Mean ΔEW-LSD dB [CI] | Both wins | Gain ΔSNR / gain ΔEW-LSD vs BF=47 [CI] | Wording |')
    L.append('|---|---:|---:|---|---|---:|---|---|')
    if ref:
        rs = ref.get('summary', {})
        L.append(f"| REF BF=47 | 47 (0.5) | 1.0 | **{rs.get('mean_d_snr', 0):+.4f}** {_ci(rs.get('snr_ci95_group', [0, 0]))} | **{rs.get('mean_d_lsd', 0):+.5f}** {_ci(rs.get('lsd_ci95_group', [0, 0]), 5)} | **{rs.get('both_wins', 0)}/25** | reference | - |")
    for name, bf in (('BF-12', 12), ('BF-23', 23), ('BF-94', 94), ('BF-188', 188)):
        a = arms.get(name, {}); s = a.get('summary', {})
        c = res.get('comparisons', {}).get('block_duration', {}).get(name, {})
        L.append(f"| {name} | {bf} ({block_seconds(bf):.3f}) | {a.get('selected_scale', 1.0):g} | {s.get('mean_d_snr', 0):+.4f} {_ci(s.get('snr_ci95_group', [0, 0]))} | {s.get('mean_d_lsd', 0):+.5f} {_ci(s.get('lsd_ci95_group', [0, 0]), 5)} | {s.get('both_wins', 0)}/25 | {c.get('gain_d_snr_mean', 0):+.4f} {_ci(c.get('gain_d_snr_ci95_group', [0, 0]))} / {c.get('gain_d_lsd_mean', 0):+.5f} {_ci(c.get('gain_d_lsd_ci95_group', [0, 0]), 5)} | **{c.get('wording', 'n/a')}** |")
    L.append('')
    L.append('Scale 1.0 mean ΔSNR / ΔEW-LSD: ' + '; '.join(
        f"{n} {arms.get(n, {}).get('summary_scale1', {}).get('mean_d_snr', 0):+.4f} / {arms.get(n, {}).get('summary_scale1', {}).get('mean_d_lsd', 0):+.5f}"
        for n in ('BF-12', 'BF-23', 'BF-94', 'BF-188')) + '.')
    L.append('')
    L.append('Wording rule: a duration is **supported** only if mean ΔSNR is at least 0.10 dB higher and mean ΔEW-LSD at least 0.005 dB lower than BF=47, both paired 95% group CIs exclude zero in the better direction, and both-metric wins are at least 2 entries higher. Otherwise the next candidate keeps BF=47.')
    L.append('')
    L.append('## Weight smoothness and map roughness')
    L.append('')
    L.append('| Arm | Setting | Scale | Mean ΔSNR dB [CI] | Mean ΔEW-LSD dB [CI] | Both wins | Roughness mean / p95 | Gain ΔSNR / gain ΔEW-LSD vs ref [CI] | Wording |')
    L.append('|---|---|---:|---|---|---:|---|---|---|')
    if ref:
        rs = ref.get('summary', {}); rr = ref.get('roughness', {})
        L.append(f"| REF lambda_time=0.02 | trained, BF=47 | 1.0 | **{rs.get('mean_d_snr', 0):+.4f}** {_ci(rs.get('snr_ci95_group', [0, 0]))} | **{rs.get('mean_d_lsd', 0):+.5f}** {_ci(rs.get('lsd_ci95_group', [0, 0]), 5)} | **{rs.get('both_wins', 0)}/25** | {rr.get('mean_abs_step', 0):.4f} / {rr.get('p95_abs_step', 0):.4f} | reference | - |")
    for name, setting in (('SMOOTH-0.00', 'trained lambda_time=0.00'), ('SMOOTH-0.08', 'trained lambda_time=0.08'),
                          ('SMOOTH-0.20', 'trained lambda_time=0.20'), ('INF-3', 'inference [0.25,0.5,0.25]'),
                          ('INF-5', 'inference [0.1,0.2,0.4,0.2,0.1]')):
        a = arms.get(name, {}); s = a.get('summary', {}); rr = a.get('roughness', {})
        c = res.get('comparisons', {}).get('weight_smoothness', {}).get(name, {})
        L.append(f"| {name} | {setting} | {a.get('selected_scale', 1.0):g} | {s.get('mean_d_snr', 0):+.4f} {_ci(s.get('snr_ci95_group', [0, 0]))} | {s.get('mean_d_lsd', 0):+.5f} {_ci(s.get('lsd_ci95_group', [0, 0]), 5)} | {s.get('both_wins', 0)}/25 | {rr.get('mean_abs_step', 0):.4f} / {rr.get('p95_abs_step', 0):.4f} | {c.get('gain_d_snr_mean', 0):+.4f} {_ci(c.get('gain_d_snr_ci95_group', [0, 0]))} / {c.get('gain_d_lsd_mean', 0):+.5f} {_ci(c.get('gain_d_lsd_ci95_group', [0, 0]), 5)} | **{c.get('wording', 'n/a')}** |")
    L.append('')
    L.append('Scale 1.0 mean ΔSNR / ΔEW-LSD: ' + '; '.join(
        f"{n} {arms.get(n, {}).get('summary_scale1', {}).get('mean_d_snr', 0):+.4f} / {arms.get(n, {}).get('summary_scale1', {}).get('mean_d_lsd', 0):+.5f}"
        for n in ('SMOOTH-0.00', 'SMOOTH-0.08', 'SMOOTH-0.20', 'INF-3', 'INF-5')) + '.')
    L.append('')
    L.append('Roughness is mean |r(t+1,b) - r(t,b)| (and 95th percentile) of the selected r map over adjacent validation cells active in the reference (20 kHz band-block energy within 55 dB of track max). Wording rule: a smoothing setting is **supported** only if it raises mean ΔSNR and lowers mean ΔEW-LSD versus the reference, both paired 95% group CIs exclude zero in the better direction, and both-metric wins do not decrease. Otherwise report no benefit.')
    L.append('')
    L.append('## What this does not show')
    L.append('')
    L.append('- No arm promotes production; production stays on `presets/rule-v1.json`.')
    L.append('- Validation was already exposed during TVLocal-38 design. These diagnostics do not validate the corrected loop on locked data and do not reopen the closed `U_direct` test.')
    L.append('- No new untouched test, platform-copy stratum (`U_platform`) or blind listening result exists here; all remain required before a future promotion claim.')
    L.append('- No fallback or safe candidate ladder is tested here; that is a separate predeclared item.')
    L.append('')
    return '\n'.join(L) + '\n'


# ---------------- orchestration ----------------
def cmd_checks(args):
    checks = run_checks(args.work_dir, args.data, args.ckpt_dir, args.val_results, args.out, threads=args.threads)
    print(json.dumps({'passed': checks['passed'], 'D1': checks['D1']['passed'], 'D2': checks['D2']['passed'],
                      'D3': checks['D3']['passed'], 'D4': checks['D4']['passed'],
                      'D5': checks['D5']['passed'], 'D6': checks['D6']['passed'], 'D7': checks['D7']['passed'],
                      'split_audit': checks['split_audit']['passed']}, indent=1))
    if not checks['passed']:
        raise SystemExit(1)


def cmd_train_arm(args):
    init_runtime()
    head, checks = verify_ready(args.checks_file)
    t0 = time.time()
    base_train, base_val = load_base_data(args.data)
    store = CompactSourceStore(base_train + base_val, decode_workers=args.decode_workers)
    val_tds = TV.build_val_tds(base_val, store)
    base_metrics = compute_base_metrics(val_tds)
    log('loaded data and compact audio store in', round(time.time() - t0, 1), 's; code commit', head)
    arm = args.arm
    out = run_single_trained_arm(arm, args.out_dir, args.threads, base_train, base_val, store,
                                 val_tds, base_metrics, args.checks_file, require_ready=False)
    # write the requested JSON path (same content)
    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w') as fh:
        json.dump(out, fh, indent=1)
    log('wrote', args.out, 'runtime', round(time.time() - t0, 1))


def _fork_worker(arm, out_dir, threads, base_train, base_val, store, val_tds, base_metrics, checks_file):
    logs_dir = os.path.join(out_dir, 'logs')
    os.makedirs(logs_dir, exist_ok=True)
    log_path = os.path.join(logs_dir, f'{arm}.log')
    with open(log_path, 'w') as lf:
        os.dup2(lf.fileno(), 1)
        os.dup2(lf.fileno(), 2)
        try:
            init_runtime()
            run_single_trained_arm(arm, out_dir, threads, base_train, base_val, store,
                                   val_tds, base_metrics, checks_file, require_ready=False)
        except Exception:
            traceback.print_exc()
            sys.stdout.flush(); sys.stderr.flush()
            os._exit(1)
        sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)


def cmd_run_all(args):
    import multiprocessing as mp
    init_runtime()
    torch.set_num_threads(1)  # parent does no torch training before fork
    head, checks = verify_ready(args.checks_file)
    log('run-all ready; code commit', head)
    out_dir = args.out_dir
    os.makedirs(out_dir, exist_ok=True)
    # clean stale local arm files for the declared arms
    for arm in ARM_ORDER:
        p = os.path.join(out_dir, f'arm_{arm}.json')
        if os.path.exists(p):
            os.remove(p)
    t0 = time.time()
    base_train, base_val = load_base_data(args.data)
    store = CompactSourceStore(base_train + base_val, decode_workers=args.decode_workers)
    val_tds = TV.build_val_tds(base_val, store)
    base_metrics = compute_base_metrics(val_tds)
    log('parent loaded data, compact audio and validation TrackData in', round(time.time() - t0, 1), 's')
    trained = [a for a in ARM_ORDER if ARM_SPECS[a]['kind'] == 'trained']
    ctx = mp.get_context('fork')
    pending = list(trained); running = []; failed = []
    while pending or running:
        while pending and len(running) < args.workers:
            arm = pending.pop(0)
            p = ctx.Process(target=_fork_worker,
                            args=(arm, out_dir, args.threads, base_train, base_val, store,
                                  val_tds, base_metrics, args.checks_file))
            p.start()
            running.append((arm, p, time.time()))
            log('started', arm, 'workers', len(running))
        time.sleep(3.0)
        still = []
        for arm, p, ts in running:
            if p.is_alive():
                still.append((arm, p, ts))
            else:
                p.join()
                if p.exitcode != 0:
                    failed.append((arm, p.exitcode))
                    log('FAILED', arm, 'exit', p.exitcode, 'see log', os.path.join(out_dir, 'logs', f'{arm}.log'))
                else:
                    log('finished', arm, 'wall', round(time.time() - ts, 1), 's')
        running = still
    if failed:
        raise SystemExit('arm failures: ' + ', '.join(f'{a}({c})' for a, c in failed))
    # inference smoothing arms + archived roughness (parent torch use is after all forks)
    inf_arms, ref_rough = evaluate_inference_arms(base_val, val_tds, base_metrics,
                                                  os.path.join(args.ckpt_dir, 'tvlocal_candidate.pt'),
                                                  threads=args.threads)
    refs = load_reference_arms(args.val_results, ref_roughness=ref_rough)
    arms_all = {}
    arms_all.update(refs)
    for arm in trained:
        with open(os.path.join(out_dir, f'arm_{arm}.json')) as fh:
            arms_all[arm] = json.load(fh)
    arms_all.update(inf_arms)
    comparisons = build_comparisons(arms_all)
    split = split_audit(base_train, base_val)
    result = {
        'schema_version': 1,
        'date': '2026-12-28',
        'protocol': PROTOCOL,
        'checks_file': 'research/experiments/rulenet-timevarying-diagnostics-checks.json',
        'checks': checks,
        'git_commit': head,
        'split_audit': split,
        'roughness_definition': 'mean |r(t+1,b)-r(t,b)| and 95th percentile over adjacent validation cells with reference 20 kHz band-block energy within 55 dB of track max (candidate scale/selected map)',
        'arms': arms_all,
        'comparisons': comparisons,
        'limits': [
            'validation-only exploratory study; validation was exposed during TVLocal-38 design',
            'closed U_direct test was not reopened or re-run',
            'no production promotion; production stays on presets/rule-v1.json',
            'no U_platform stratum; no human listening responses',
            'no fallback or safe candidate ladder tested',
        ],
        'runtime_seconds': round(time.time() - t0, 1),
    }
    s = json.dumps(result, indent=1)
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in s, pat
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    open(args.out, 'w').write(s + '\n')
    md = render_report(result)
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in md, pat
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    open(args.report, 'w').write(md)
    log('wrote results', args.out, 'and report', args.report, 'runtime', result['runtime_seconds'])
    return result


def cmd_render_report(args):
    res = json.load(open(args.results))
    md = render_report(res)
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in md, pat
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    open(args.out, 'w').write(md)
    log('wrote report', args.out)


def main():
    ap = argparse.ArgumentParser(description='TVLocal-38 validation-only diagnostics')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('checks')
    c.add_argument('--work-dir', default=DEFAULT_WORK_DIR)
    c.add_argument('--data', default=DEFAULT_DATA)
    c.add_argument('--ckpt-dir', default=DEFAULT_CKPT_DIR)
    c.add_argument('--val-results', default=DEFAULT_VAL_RESULTS)
    c.add_argument('--out', default=DEFAULT_CHECKS_OUT)
    c.add_argument('--threads', type=int, default=8)
    sub.add_parser('list-arms')
    t = sub.add_parser('train-arm')
    t.add_argument('--arm', required=True, choices=[a for a in ARM_ORDER if ARM_SPECS[a]['kind'] == 'trained'])
    t.add_argument('--work-dir', default=DEFAULT_WORK_DIR)
    t.add_argument('--data', default=DEFAULT_DATA)
    t.add_argument('--out-dir', required=True)
    t.add_argument('--out', required=True)
    t.add_argument('--checks-file', default=DEFAULT_CHECKS_OUT)
    t.add_argument('--threads', type=int, default=4)
    t.add_argument('--decode-workers', type=int, default=4)
    r = sub.add_parser('run-all')
    r.add_argument('--work-dir', default=DEFAULT_WORK_DIR)
    r.add_argument('--data', default=DEFAULT_DATA)
    r.add_argument('--ckpt-dir', default=DEFAULT_CKPT_DIR)
    r.add_argument('--val-results', default=DEFAULT_VAL_RESULTS)
    r.add_argument('--out-dir', default=os.path.join(DEFAULT_WORK_DIR, 'diag'))
    r.add_argument('--workers', type=int, default=3)
    r.add_argument('--threads', type=int, default=5)
    r.add_argument('--decode-workers', type=int, default=4)
    r.add_argument('--checks-file', default=DEFAULT_CHECKS_OUT)
    r.add_argument('--out', default=DEFAULT_RESULTS_OUT)
    r.add_argument('--report', default=DEFAULT_REPORT_OUT)
    rr = sub.add_parser('render-report')
    rr.add_argument('--results', default=DEFAULT_RESULTS_OUT)
    rr.add_argument('--out', default=DEFAULT_REPORT_OUT)
    args = ap.parse_args()
    if args.cmd == 'checks':
        cmd_checks(args)
    elif args.cmd == 'list-arms':
        print(json.dumps(ARM_SPECS, indent=1))
    elif args.cmd == 'train-arm':
        cmd_train_arm(args)
    elif args.cmd == 'run-all':
        cmd_run_all(args)
    elif args.cmd == 'render-report':
        cmd_render_report(args)


if __name__ == '__main__':
    main()
