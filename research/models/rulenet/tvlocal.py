#!/usr/bin/env python3
"""TVLocal-38: predeclared bounded time-varying weight candidate and controls.

Implements research/experiments/rulenet-timevarying-predeclared-20261228.md.
Audio, features, checkpoints and per-track working files stay outside git.
"""
import os, sys, json, math, time, random, argparse, hashlib, re, glob
from collections import Counter
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import train_rulenet as TR
import audio_eval as AE

SR, WIN, HOP, NB, BF = TR.SR, TR.WIN, TR.HOP, TR.N_BANDS, TR.BLOCK_FRAMES
BLOCK_S = 0.5
F20 = TR.BIN20
CONTEXT_S = 20.0
SEED = 20261226
TEST_SEED = 20261228
EPOCHS = 12
BATCH_SIZE = 8
FEATURE_NOISE = 0.015
SHRINK_GRID = [0.25, 0.35, 0.5, 0.75, 1.0]
ORACLE_R_GRID = [-2.5, -1.5, -0.75, 0.0, 0.75, 1.5, 2.5]
CEILING = 0.75
CROP_S = 6.0
CROP_L = int(CROP_S * SR)
CROP_BLOCKS = int(math.ceil((1 + CROP_L // HOP) / BF))  # 12

FEATURE_NAMES = [
    'logea', 'logeo', 'logratio', 'c_coh', 'm_coh', 'phase_cos', 'lr_std',
    'aac_dip', 'aac_lr_coh', 'aac_log_sm', 'aac_flat', 'aac_hole', 'aac_flux', 'aac_relmax', 'aac_above_cut',
    'opus_dip', 'opus_lr_coh', 'opus_log_sm', 'opus_flat', 'opus_hole', 'opus_flux', 'opus_relmax', 'opus_above_cut',
    'opus_above_bw',
    'aac_kbps', 'aac_pkt_cv', 'aac_cutoff', 'aac_hi_share',
    'opus_kbps', 'opus_pkt_cv', 'opus_cutoff', 'opus_hi_share',
    'opus_celt_frac', 'opus_silk_frac', 'opus_hybrid_frac', 'opus_bw_idx', 'opus_stereo_frac', 'opus_frames_pkt',
]
assert len(FEATURE_NAMES) == 38
FEAT_IDX = list(range(38))
LOCAL_IDX = list(range(0, 7))
SPECTRAL_IDX = list(range(7, 24))
BLOCK_IDX = list(range(24, 38))
FEATURE_INDEX = {n: i for i, n in enumerate(FEATURE_NAMES)}

# C6 swap map: swap the eight matched AAC/Opus spectral pairs, the four
# matched block/packet pairs, and logea/logeo; negate logratio. Opus-only
# packet/bandwidth fields stay in their own slots.
SWAP_SOURCE = list(range(38))
SWAP_SOURCE[0], SWAP_SOURCE[1] = 1, 0
SWAP_SOURCE[2] = 2
for off in range(8):
    SWAP_SOURCE[FEATURE_INDEX['aac_' + ['dip','lr_coh','log_sm','flat','hole','flux','relmax','above_cut'][off]]] = \
        FEATURE_INDEX['opus_' + ['dip','lr_coh','log_sm','flat','hole','flux','relmax','above_cut'][off]]
    SWAP_SOURCE[FEATURE_INDEX['opus_' + ['dip','lr_coh','log_sm','flat','hole','flux','relmax','above_cut'][off]]] = \
        FEATURE_INDEX['aac_' + ['dip','lr_coh','log_sm','flat','hole','flux','relmax','above_cut'][off]]
for key in ('kbps', 'pkt_cv', 'cutoff', 'hi_share'):
    SWAP_SOURCE[FEATURE_INDEX['aac_' + key]] = FEATURE_INDEX['opus_' + key]
    SWAP_SOURCE[FEATURE_INDEX['opus_' + key]] = FEATURE_INDEX['aac_' + key]
SWAP_NEGATE = [FEATURE_INDEX['logratio']]

BIDX = torch.from_numpy(TR.BAND_OF_BIN[:F20]).long()
NBINS = torch.bincount(BIDX, minlength=NB).float()
BAND_CENTERS = np.sqrt(TR.EDGES[:-1] * TR.EDGES[1:])
BAND_CENTERS_T = torch.from_numpy(BAND_CENTERS).float()
HI_MASK = (BAND_CENTERS_T >= 12000.0).float()[:, None]

OPUS_DUR = {}
for c in range(12):
    OPUS_DUR[c] = [10.0, 20.0, 40.0, 60.0][c % 4]
for c in (12, 13):
    OPUS_DUR[c] = [10.0, 20.0][c - 12]
for c in (14, 15):
    OPUS_DUR[c] = [10.0, 20.0][c - 14]
for c in range(16, 32):
    OPUS_DUR[c] = [2.5, 5.0, 10.0, 20.0][(c - 16) % 4]
OPUS_BW_HZ = {'NB': 4000.0, 'MB': 6000.0, 'WB': 8000.0, 'SWB': 12000.0, 'FB': 20000.0}
OPUS_BW_IDX = {'NB': 0, 'MB': 1, 'WB': 2, 'SWB': 3, 'FB': 4}

_AAC_PKT_CACHE = {}
_OPUS_PKT_CACHE = {}
_LOG = lambda *a: print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)


def opus_cfg(cfg):
    if cfg < 12:
        return 'SILK', ['NB', 'MB', 'WB'][cfg // 4]
    if cfg < 16:
        return 'Hybrid', 'SWB' if cfg < 14 else 'FB'
    return 'CELT', ['NB', 'WB', 'SWB', 'FB'][(cfg - 16) // 4]


def interval_overlaps(a, b, K):
    if b <= 0 or a >= K * BLOCK_S:
        return []
    out = []
    k0 = max(0, int(a // BLOCK_S))
    k1 = min(K - 1, int((b - 1e-12) // BLOCK_S))
    for k in range(k0, k1 + 1):
        o = min(b, (k + 1) * BLOCK_S) - max(a, k * BLOCK_S)
        if o > 0:
            out.append((k, o))
    return out


def _opus_packets_cached(path):
    if path in _OPUS_PKT_CACHE:
        return _OPUS_PKT_CACHE[path]
    data = open(path, 'rb').read()
    pkts = []
    i = 0
    buf = b''
    while i < len(data) and data[i:i + 4] == b'OggS':
        nseg = data[i + 26]
        segs = data[i + 27:i + 27 + nseg]
        bs = i + 27 + nseg
        body = data[bs:bs + sum(segs)]
        j = 0
        for s in segs:
            buf += body[j:j + s]
            j += s
            if s < 255:
                pkts.append(buf)
                buf = b''
        i = bs + sum(segs)
    pkts = pkts[2:]
    out = []
    t = 0.0
    for p in pkts:
        if not p:
            continue
        toc = p[0]
        cfg = toc >> 3
        code = toc & 3
        mode, bw = opus_cfg(cfg)
        if code == 0:
            nf = 1
        elif code in (1, 2):
            nf = 2
        else:
            nf = max(1, p[1] & 0x3F)
        dur = OPUS_DUR[cfg] * nf / 1000.0
        out.append((t, t + dur, float(len(p)), mode, bw, int(toc), nf, dur))
        t += dur
    _OPUS_PKT_CACHE[path] = out
    return out


def opus_block_features(path, K, offset_s=0.0):
    names = ['kbps', 'celt_frac', 'silk_frac', 'hybrid_frac', 'bw_idx', 'stereo_frac', 'pkt_cv', 'frames_pkt']
    F = {n: np.zeros(K, np.float64) for n in names}
    W = np.zeros(K); B = np.zeros(K); SW = np.zeros(K)
    S1 = np.zeros(K); S2 = np.zeros(K); FR = np.zeros(K)
    AB = np.zeros((K, NB), np.float64)
    for a, b, size, mode, bw, toc, nf, dur in _opus_packets_cached(path):
        a -= offset_s; b -= offset_s
        cap = OPUS_BW_HZ[bw]
        above = BAND_CENTERS > cap
        for k, o in interval_overlaps(a, b, K):
            frac = o / dur
            F['celt_frac'][k] += o if mode == 'CELT' else 0.0
            F['silk_frac'][k] += o if mode == 'SILK' else 0.0
            F['hybrid_frac'][k] += o if mode == 'Hybrid' else 0.0
            F['bw_idx'][k] += OPUS_BW_IDX[bw] * o
            F['stereo_frac'][k] += ((toc >> 2) & 1) * o
            W[k] += o
            B[k] += size * 8.0 * frac
            SW[k] += frac
            S1[k] += size * frac
            S2[k] += size * size * frac
            FR[k] += nf * frac
            AB[k] += above * o
    for k in range(K):
        if W[k] > 0:
            F['kbps'][k] = B[k] / W[k] / 1000.0
            for n in ('celt_frac', 'silk_frac', 'hybrid_frac', 'stereo_frac'):
                F[n][k] /= W[k]
            F['bw_idx'][k] /= W[k]
            F['frames_pkt'][k] = FR[k] / W[k]
            mean_b = S1[k] / max(SW[k], 1e-9)
            var = max(S2[k] / max(SW[k], 1e-9) - mean_b * mean_b, 0.0)
            F['pkt_cv'][k] = math.sqrt(var) / (mean_b + 1e-9)
            AB[k] /= W[k]
    return F, AB


def _aac_packets_cached(path):
    if path in _AAC_PKT_CACHE:
        return _AAC_PKT_CACHE[path]
    import subprocess
    out = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                                   '-show_entries', 'packet=pts_time,duration_time,size', '-of', 'json', path])
    pkts = json.loads(out).get('packets', [])
    res = []
    t_fallback = 0.0
    for p in pkts:
        try:
            st = float(p['pts_time']); dur = float(p['duration_time']); size = float(p['size'])
        except Exception:
            dur = 1024.0 / 44100.0
            st = t_fallback
            size = float(p.get('size', 0))
        t_fallback = max(t_fallback, st + dur)
        if st + dur > 0:
            res.append((st, st + dur, size))
    _AAC_PKT_CACHE[path] = res
    return res


def aac_block_features(path, K, offset_s=0.0):
    names = ['kbps', 'pkt_cv']
    F = {n: np.zeros(K, np.float64) for n in names}
    W = np.zeros(K); B = np.zeros(K); SW = np.zeros(K)
    S1 = np.zeros(K); S2 = np.zeros(K)
    for a, b, size in _aac_packets_cached(path):
        a -= offset_s; b -= offset_s
        dur = b - a
        if b <= 0 or dur <= 0:
            continue
        for k, o in interval_overlaps(a, b, K):
            frac = o / dur
            W[k] += o
            B[k] += size * 8.0 * frac
            SW[k] += frac
            S1[k] += size * frac
            S2[k] += size * size * frac
    for k in range(K):
        if W[k] > 0:
            F['kbps'][k] = B[k] / W[k] / 1000.0
            mean_b = S1[k] / max(SW[k], 1e-9)
            var = max(S2[k] / max(SW[k], 1e-9) - mean_b * mean_b, 0.0)
            F['pkt_cv'][k] = math.sqrt(var) / (mean_b + 1e-9)
    return F


def bsum_time_2(x, T):
    out = x.new_zeros((NB, T))
    for c in range(2):
        out.index_add_(0, BIDX, x[c])
    return out


def bsum_time_1(x, T):
    out = x.new_zeros((NB, T))
    out.index_add_(0, BIDX, x)
    return out


def copy_spectral_features(s, K, T, pad, counts):
    s20 = s[:, :F20, :]
    def block_sum(x):
        if pad:
            x = F.pad(x, (0, pad))
        return x.reshape(NB, K, BF).sum(-1)
    def block_mean(x):
        return block_sum(x) / counts[None, :]
    p_bt = bsum_time_2(s20.abs() ** 2, T)
    p_bk = block_sum(p_bt)
    logE = torch.log(p_bk + 1e-10)
    dip = logE - logE.mean(dim=1, keepdim=True)
    relmax = logE - logE.max(dim=0, keepdim=True).values
    mid = 0.5 * (s20[0] + s20[1]); side = 0.5 * (s20[0] - s20[1])
    mid_bk = block_sum(bsum_time_1(mid.abs() ** 2, T))
    side_bk = block_sum(bsum_time_1(side.abs() ** 2, T))
    log_sm = torch.log10((side_bk + 1e-12) / (mid_bk + 1e-12))
    pL = block_sum(bsum_time_1(s20[0].abs() ** 2, T))
    pR = block_sum(bsum_time_1(s20[1].abs() ** 2, T))
    cross = s20[0] * torch.conj(s20[1])
    cr = block_sum(bsum_time_1(cross.real, T)); ci = block_sum(bsum_time_1(cross.imag, T))
    lr_coh = torch.sqrt(cr * cr + ci * ci) / (torch.sqrt(pL * pR) + 1e-12)
    pm = mid.abs() ** 2
    sum_p = block_sum(bsum_time_1(pm, T))
    sum_logp = block_sum(bsum_time_1(torch.log(pm + 1e-12), T))
    npx = NBINS[:, None] * counts[None, :]
    # A few very low geometric bands contain no STFT bin (NBINS == 0).
    # The exploratory diagnostic left those cells NaN and excluded them via its
    # active mask; TVLocal uses all 32 bands, so give empty bands the neutral
    # spectral-flatness value 1.0. Non-empty bands keep the diagnostic formula.
    safe_npx = npx.clamp_min(1.0)
    flat_raw = (torch.exp(sum_logp / safe_npx) / (sum_p / safe_npx + 1e-12)).clamp(1e-6, 2.0)
    flat = torch.where(npx > 0, flat_raw, torch.ones_like(flat_raw))
    level = p_bk.sum(dim=1) / counts.sum()
    low = (p_bt < (1e-4 * level)[:, None]).float()
    hole = block_mean(low)
    logp_bt = torch.log(p_bt + 1e-12)
    lp = F.pad(logp_bt, (0, pad), mode='replicate') if pad else logp_bt
    flux = lp.reshape(NB, K, BF).std(dim=-1, unbiased=False)
    logE_db = 10.0 * torch.log10(p_bk + 1e-10)
    above_max = logE_db >= (logE_db.max(dim=0, keepdim=True).values - 50.0)
    bands = torch.arange(NB, dtype=torch.float32)[:, None]
    cutoff = (above_max.float() * bands).max(dim=0).values
    above_cut = (bands > cutoff[None, :]).float()
    hi_share = (p_bk * HI_MASK).sum(0) / (p_bk.sum(0) + 1e-12)
    return {'dip': dip, 'lr_coh': lr_coh, 'log_sm': log_sm, 'flat': flat,
            'hole': hole, 'flux': flux, 'relmax': relmax, 'above_cut': above_cut,
            'cutoff': cutoff, 'hi_share': hi_share}


def grid_cell_features(aac, opus, aac_path, opus_path, offset_s=0.0):
    """Return [K, 32, 38] reference-free features for one 20 s context crop."""
    sa = TR.stft_t(aac)
    so = TR.stft_t(opus)
    T = sa.shape[-1]
    K = (T + BF - 1) // BF
    pad = K * BF - T
    counts = torch.zeros(K)
    for k in range(K):
        counts[k] = max(0, min(BF, T - k * BF))
    with torch.no_grad():
        x_loc, K2 = TR.local_features_torch(sa[None], so[None])
        base = x_loc[0].permute(2, 1, 0).cpu().numpy().astype(np.float64)
        fa = copy_spectral_features(sa, K, T, pad, counts)
        fo = copy_spectral_features(so, K, T, pad, counts)
    assert K2 == K
    pa = aac_block_features(aac_path, K, offset_s=offset_s)
    po, opus_above_bw = opus_block_features(opus_path, K, offset_s=offset_s)
    cols = [base[:, :, j] for j in range(7)]
    def nk(x):
        return x.cpu().numpy().T.astype(np.float64) if torch.is_tensor(x) else np.asarray(x, np.float64).T
    for f in (fa, fo):
        for key in ('dip', 'lr_coh', 'log_sm', 'flat', 'hole', 'flux', 'relmax', 'above_cut'):
            cols.append(nk(f[key]))
    cols.append(np.asarray(opus_above_bw, np.float64))
    for pre, p, f in (('aac', pa, fa), ('opus', po, fo)):
        for key in ('kbps', 'pkt_cv'):
            cols.append(np.repeat(p[key][:, None], NB, axis=1))
        for key in ('cutoff', 'hi_share'):
            arr = f[key].cpu().numpy() if torch.is_tensor(f[key]) else f[key]
            cols.append(np.repeat(arr[:, None], NB, axis=1))
    for key in ('celt_frac', 'silk_frac', 'hybrid_frac', 'bw_idx', 'stereo_frac', 'frames_pkt'):
        cols.append(np.repeat(po[key][:, None], NB, axis=1))
    grid = np.stack(cols, axis=-1).astype(np.float32)
    assert grid.shape == (K, NB, 38), grid.shape
    if not np.isfinite(grid).all():
        raise ValueError('non-finite TVLocal features')
    return grid


# ---------------- data preparation ----------------
def _q16(x):
    return np.clip(np.rint(x * 32767.0), -32768, 32767).astype(np.int16)


class SourceStore:
    def __init__(self):
        self.arrays = {}
        self.files = {}

    def key(self, path, max_s):
        tag = 'full' if max_s is None else f'{float(max_s):.1f}'
        return f'{path}|{tag}'

    def get(self, key):
        if key not in self.arrays:
            path, tag = key.rsplit('|', 1)
            max_s = None if tag == 'full' else float(tag)
            self.arrays[key] = _q16(TR.decode(path, max_s))
            self.files[key] = (path, max_s)
        return self.arrays[key]

    def path(self, key):
        return key.rsplit('|', 1)[0]

    def crop(self, key, start, L):
        arr = self.get(key)
        st = int(start)
        seg = arr[st:st + L]
        if len(seg) < L:
            seg = np.pad(seg, ((0, L - len(seg)), (0, 0)))
        return seg.astype(np.float32) / 32768.0


def _make_tv_entry(store, name, group, source, tag, ref_key, aac_key, opus_key,
                   start_req=None, ws=0):
    ref = store.get(ref_key); aac = store.get(aac_key); opus = store.get(opus_key)
    n = min(len(ref), len(aac), len(opus))
    L = min(n, int(CONTEXT_S * SR))
    if n <= L:
        st = 0
    elif start_req is not None:
        st = min(max(0, int(start_req)), n - L)
    else:
        st = random.Random(ws).randint(0, n - L)
    refc = store.crop(ref_key, st, L)
    aacc = store.crop(aac_key, st, L)
    opusc = store.crop(opus_key, st, L)
    grid = grid_cell_features(aacc, opusc, store.path(aac_key), store.path(opus_key),
                              offset_s=st / SR)
    return {'name': name, 'group': group, 'source': source, 'tag': tag,
            'ref_key': ref_key, 'aac_key': aac_key, 'opus_key': opus_key,
            'start': int(st), 'length': int(L), 'grid': grid}


def build_entries(store=None):
    if store is None:
        store = SourceStore()
    TR.configure_paths('/tmp/waveloom-open-audio/raw', '/tmp/waveloom-agents/rule-refine/cache/open')
    TR.configure_extra('/tmp/waveloom-model/extra-combined', '/tmp/waveloom-musopen/cache')
    em = TR.load_extra_metadata()
    sp = TR.split_spec(extra_meta=em)
    assert len(sp['train_ctrl']) == 10 and len(sp['val_ctrl']) == 5
    assert len(sp['train_open']) == 17 and len(sp['val_open']) == 4
    assert len(sp['extra_val_eval']) == 16 and len(sp['extra_val_groups']) == 10
    assert len(sp['train_ctrl']) * 4 + len(sp['train_open']) == 57
    train = []
    ws = SEED
    # controlled dev (10 tracks x 4 fixed direct pairs)
    pairs = [('aac_ff_128.m4a', 'opus_128.opus', '128/128'),
             ('aac_ff_96.m4a', 'opus_128.opus', '96/128'),
             ('aac_ff_128.m4a', 'opus_96.opus', '128/96'),
             ('aac_ff_160.m4a', 'opus_160.opus', '160/160')]
    for tid in sp['train_ctrl']:
        refp = os.path.join(TR.CONTROL, 'refs', tid, 'mixture.wav')
        ref_key = store.key(refp, CONTEXT_S)
        for ap, op, tag in pairs:
            aacp = os.path.join(TR.CONTROL, 'encoded', tid, ap)
            opusp = os.path.join(TR.CONTROL, 'encoded', tid, op)
            ws += 1
            train.append(_make_tv_entry(store, f'{tid}|{tag}', tid, 'controlled', tag,
                                        ref_key, store.key(aacp, CONTEXT_S), store.key(opusp, CONTEXT_S),
                                        start_req=0, ws=ws))
    _LOG('TV entries controlled', len(train))
    # open initial (17 tracks, fixed 128/128)
    for t in sorted(sp['train_open'], key=lambda x: x['id']):
        refp = os.path.join(TR.OPEN_RAW, t['filename'])
        aacp, opusp = TR.ensure_open_encoded(t)
        ws += 1
        train.append(_make_tv_entry(store, f"{t['id']}|128/128", t.get('recording_group', t['id']),
                                    'open', '128/128', store.key(refp, CONTEXT_S),
                                    store.key(aacp, CONTEXT_S), store.key(opusp, CONTEXT_S),
                                    start_req=0, ws=ws))
    _LOG('TV entries + open', len(train))
    # extra: same file order/parity/window seeds as train_rulenet.build_data(extra_windows=3, augment=False)
    extra_files = []
    for ext in ('*.flac', '*.wav'):
        extra_files.extend(glob.glob(os.path.join(TR.EXTRA_RAW, ext)))
    extra_files = sorted(extra_files)
    assert len(extra_files) == 259
    skipped = 0
    for i, src in enumerate(extra_files):
        base = os.path.basename(src)
        meta = em[base]
        group = meta['group']
        if group in sp['val_open_groups'] or group in sp['extra_val_groups']:
            skipped += 1
            continue
        key = TR.extra_cache_key(src)
        enc = TR.ensure_extra_encoded(src, key)
        ref_key = store.key(src, None)
        ref = store.get(ref_key)
        L = int(CONTEXT_S * SR)
        nw = max(1, min(3, len(ref) // L))
        starts = [w * L for w in range(nw)] if nw > 1 else [None]
        aac128_key = store.key(enc['aac_ff_128.m4a'], None)
        opus128_key = store.key(enc['opus_128.opus'], None)
        if i % 2 == 0:
            aac2_key = store.key(enc['aac_ff_96.m4a'], None)
            opus2_key = opus128_key
            tag2 = '96/128'
        else:
            aac2_key = aac128_key
            opus2_key = store.key(enc['opus_160.opus'], None)
            tag2 = '128/160'
        for w, st in enumerate(starts):
            wtag = f'|w{w}' if nw > 1 else ''
            ws += 1
            train.append(_make_tv_entry(store, f'{key}{wtag}|128/128', group, 'extra', '128/128',
                                        ref_key, aac128_key, opus128_key, start_req=st, ws=ws))
            ws += 1
            train.append(_make_tv_entry(store, f'{key}{wtag}|{tag2}', group, 'extra', tag2,
                                        ref_key, aac2_key, opus2_key, start_req=st, ws=ws))
        if (i + 1) % 20 == 0:
            _LOG('TV extra built', i + 1, '/', len(extra_files), 'entries', len(train))
    _LOG('TV extra skipped (held-out groups)', skipped)
    assert len(train) == 775, len(train)
    assert len({e['group'] for e in train}) == 148, len({e['group'] for e in train})
    # validation: 5 controlled + 4 open + 16 extra, first 20 s, start 0
    val = []
    for tid in sorted(sp['val_ctrl']):
        refp = os.path.join(TR.CONTROL, 'refs', tid, 'mixture.wav')
        aacp = os.path.join(TR.CONTROL, 'encoded', tid, 'aac_ff_128.m4a')
        opusp = os.path.join(TR.CONTROL, 'encoded', tid, 'opus_128.opus')
        val.append(_make_tv_entry(store, f'{tid}|128/128', tid, 'controlled_val', '128/128',
                                  store.key(refp, CONTEXT_S), store.key(aacp, CONTEXT_S),
                                  store.key(opusp, CONTEXT_S), start_req=0))
    initial = {t['id']: t for t in sp['initial']}
    for tid in sorted(sp['val_open']):
        t = initial[tid]
        refp = os.path.join(TR.OPEN_RAW, t['filename'])
        aacp, opusp = TR.ensure_open_encoded(t)
        val.append(_make_tv_entry(store, f'{tid}|128/128', t.get('recording_group', tid),
                                  'open_val', '128/128', store.key(refp, CONTEXT_S),
                                  store.key(aacp, CONTEXT_S), store.key(opusp, CONTEXT_S),
                                  start_req=0))
    for fname in sp['extra_val_eval']:
        src = os.path.join(TR.EXTRA_RAW, fname)
        meta = em[fname]
        key = TR.extra_cache_key(src)
        enc = TR.ensure_extra_encoded(src, key)
        val.append(_make_tv_entry(store, f'extra_{meta["id"]}|val|128/128', meta['group'],
                                  'extra_val', '128/128', store.key(src, CONTEXT_S),
                                  store.key(enc['aac_ff_128.m4a'], CONTEXT_S),
                                  store.key(enc['opus_128.opus'], CONTEXT_S), start_req=0))
    assert len(val) == 25, len(val)
    val_groups = {e['group'] for e in val}
    assert len(val_groups) == 19, len(val_groups)
    train_groups = {e['group'] for e in train}
    assert not (train_groups & val_groups)
    _LOG('built TV entries: train', len(train), 'groups', len(train_groups),
         '| val', len(val), 'groups', len(val_groups))
    return train, val, store


# ---------------- model / training ----------------
class TVLocalNet(nn.Module):
    """Bounded local cell network from the locked predeclared protocol."""
    def __init__(self, in_dim=38, channels=48, dropout=0.2):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv2d(in_dim, channels, kernel_size=(1, 3), padding=(0, 1)),
            nn.GELU(), nn.Dropout(dropout),
            nn.Conv2d(channels, channels, kernel_size=(3, 3), padding=(1, 1)),
            nn.GELU(), nn.Dropout(dropout),
            nn.Conv2d(channels, 1, kernel_size=1),
        )
        last = self.conv[-1]
        nn.init.zeros_(last.weight)
        nn.init.zeros_(last.bias)

    def forward(self, x):
        # x: [B, D, K, 32] -> [B, K, 32]
        z = self.conv(x)[:, 0, :, :]
        return CEILING * torch.tanh(z)


def fit_scaler(grids, feat_idx):
    feat_idx = list(feat_idx)
    n = 0
    s = np.zeros(len(feat_idx), np.float64)
    ss = np.zeros(len(feat_idx), np.float64)
    for g in grids:
        x = g[:, :, feat_idx].reshape(-1, len(feat_idx)).astype(np.float64)
        n += x.shape[0]
        s += x.sum(axis=0)
        ss += (x * x).sum(axis=0)
    mean = s / max(n, 1)
    var = np.maximum(ss / max(n, 1) - mean * mean, 1e-12)
    std = np.maximum(np.sqrt(var), 1e-6)
    return mean.astype(np.float32), std.astype(np.float32)


def standardize(grid, mean, std, feat_idx):
    x = grid[:, :, feat_idx].astype(np.float32)
    return np.clip((x - mean[None, None, :]) / std[None, None, :], -5.0, 5.0)


def predict_grid(model, grid, mean, std, feat_idx, scale=1.0, swap=False):
    x = standardize(grid, mean, std, feat_idx)
    if swap:
        raise ValueError('swap is handled by predict_grid_swap')
    t = torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1)))[None]
    model.eval()
    with torch.no_grad():
        r = model(t)[0].cpu().numpy().astype(np.float64)  # [K, 32]
    return r * float(scale)


def swap_raw_grid(grid):
    x = grid[:, :, SWAP_SOURCE].copy()
    for j in SWAP_NEGATE:
        x[:, :, j] = -x[:, :, j]
    return x


def predict_grid_swap(model, grid, mean, std, feat_idx, scale=1.0):
    x0 = swap_raw_grid(grid)
    x = standardize(x0, mean, std, feat_idx)
    t = torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1)))[None]
    model.eval()
    with torch.no_grad():
        r = model(t)[0].cpu().numpy().astype(np.float64)
    return (-r) * float(scale)


def _audio_from_store(store, e, start=None, L=None):
    st = e['start'] if start is None else start
    ln = e['length'] if L is None else L
    return (store.crop(e['ref_key'], st, ln),
            store.crop(e['aac_key'], st, ln),
            store.crop(e['opus_key'], st, ln))


def build_val_tds(val_entries, store):
    tds = []
    for e in val_entries:
        ref, aac, opus = _audio_from_store(store, e)
        td = AE.TrackData(e['name'], ref, aac, opus, {'group': e['group']})
        tds.append(td)
    return tds


def _val_base_metrics(val_tds):
    base = []
    for td in val_tds:
        nf = td.sp1.shape[2]
        ones = np.ones(nf, np.float32)
        base.append(td.blend_spectral(ones, ones))
    return base


def _val_loss_and_rows(model, val_entries, val_tds, mean, std, feat_idx, scales=(1.0,), base_metrics=None):
    """Project-metric validation loss and delta rows for each scale."""
    if base_metrics is None:
        base_metrics = _val_base_metrics(val_tds)
    rs = []
    for e in val_entries:
        rs.append(predict_grid(model, e['grid'], mean, std, feat_idx, scale=1.0))
    outputs = {}
    for sc in scales:
        rows = []
        for td, r, (bs, bl) in zip(val_tds, rs, base_metrics):
            r_blocks = r.T * float(sc)
            beta = np.zeros_like(r_blocks)
            snr, lsd = td.blend_spectral_multi(r_blocks, beta, BF)
            rows.append({'snr': snr, 'lsd': lsd, 'base_snr': bs, 'base_lsd': bl,
                         'd_snr': snr - bs, 'd_lsd': lsd - bl})
        outputs[float(sc)] = rows
    return outputs


def validation_loss(model, val_entries, val_tds, mean, std, feat_idx, base_metrics=None):
    outs = _val_loss_and_rows(model, val_entries, val_tds, mean, std, feat_idx, scales=(1.0,), base_metrics=base_metrics)
    rows = outs[1.0]
    return float(np.mean([-r['snr'] + 25.0 * r['lsd'] for r in rows]))


def _sample_batch(batch_entries, grids_for_entry, store, feat_idx, mean, std, rng, noise=True):
    xs, sas, sos, srs = [], [], [], []
    for entry in batch_entries:
        gi = entry['_idx']
        g = grids_for_entry[gi]
        K = g.shape[0]
        max_start_samples = entry['length'] - CROP_L
        max_k0 = min(K - CROP_BLOCKS, max(0, max_start_samples // (BF * HOP)))
        k0 = rng.randrange(0, max_k0 + 1) if max_k0 > 0 else 0
        x = standardize(g[k0:k0 + CROP_BLOCKS], mean, std, feat_idx)  # [Kc,32,D]
        xt = torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1)))
        if noise and FEATURE_NOISE > 0:
            xt = xt + FEATURE_NOISE * torch.randn_like(xt)
        xs.append(xt)
        st_audio = entry['start'] + k0 * BF * HOP
        ref = store.crop(entry['ref_key'], st_audio, CROP_L)
        aac = store.crop(entry['aac_key'], st_audio, CROP_L)
        opus = store.crop(entry['opus_key'], st_audio, CROP_L)
        sas.append(TR.stft_t(aac)[None])
        sos.append(TR.stft_t(opus)[None])
        srs.append(TR.stft_t(ref)[None])
    f = torch.stack(xs, 0)  # [B,D,K,32]
    sa = torch.cat(sas, 0); so = torch.cat(sos, 0); sr = torch.cat(srs, 0)
    return f, sa, so, sr


def train_tv_model(train_entries, val_entries, val_tds, grids_for_entry, store, feat_idx,
                   out_path, tag, seed=SEED, epochs=EPOCHS, batch_size=BATCH_SIZE):
    torch.manual_seed(seed); np.random.seed(seed); random.seed(seed)
    rng = random.Random(seed)
    feat_idx = list(feat_idx)
    mean, std = fit_scaler([grids_for_entry[e['_idx']] for e in train_entries], feat_idx)
    model = TVLocalNet(len(feat_idx))
    opt = torch.optim.AdamW(model.parameters(), lr=1.2e-3, weight_decay=2e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    best = {'val_loss': 1e9, 'epoch': -1, 'state': None}
    hist = []
    val_base = _val_base_metrics(val_tds)
    for ep in range(1, epochs + 1):
        model.train()
        order = list(range(len(train_entries)))
        rng.shuffle(order)
        losses = []; snrs = []; lsds = []
        for i in range(0, len(order), batch_size):
            batch = [train_entries[j] for j in order[i:i + batch_size]]
            f, sa, so, sr = _sample_batch(batch, grids_for_entry, store, feat_idx, mean, std, rng, noise=True)
            r = model(f)  # [B,K,32]
            r_bt = r.permute(0, 2, 1)  # [B,32,K]
            beta = torch.zeros_like(r_bt)
            loss, snr, lsd = TR.metric_loss_multi(sa, so, sr, r_bt, beta, alpha=25.0, block_frames=BF)
            reg = (0.0015 * (r ** 2).mean()
                   + 0.02 * ((r[:, 1:, :] - r[:, :-1, :]) ** 2).mean()
                   + 0.01 * ((r[:, :, 1:] - r[:, :, :-1]) ** 2).mean())
            total = loss + reg
            opt.zero_grad(); total.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            losses.append(float(loss.detach())); snrs.append(float(snr.mean())); lsds.append(float(lsd.mean()))
        sched.step()
        model.eval()
        with torch.no_grad():
            vloss = validation_loss(model, val_entries, val_tds, mean, std, feat_idx, base_metrics=val_base)
        rec = {'epoch': ep, 'train_loss': float(np.mean(losses)),
               'train_snr': float(np.mean(snrs)), 'train_lsd': float(np.mean(lsds)),
               'val_loss': float(vloss)}
        hist.append(rec)
        _LOG(tag, 'epoch', ep, 'train', round(rec['train_loss'], 4),
             'val_loss', round(vloss, 4))
        if vloss < best['val_loss']:
            best = {'val_loss': float(vloss), 'epoch': ep,
                    'state': {k: v.detach().clone() for k, v in model.state_dict().items()}}
    model.load_state_dict(best['state'])
    ckpt = {'state_dict': best['state'], 'mean': mean, 'std': std,
            'in_dim': len(feat_idx), 'feat_idx': feat_idx, 'arch': 'tvlocal',
            'channels': 48, 'dropout': 0.2, 'ceiling': CEILING,
            'seed': seed, 'epochs': epochs, 'batch_size': batch_size,
            'noise': FEATURE_NOISE, 'weight_decay': 2e-3, 'lr': 1.2e-3,
            'best_epoch': best['epoch'], 'val_loss': best['val_loss'],
            'history': hist, 'tag': tag}
    torch.save(ckpt, out_path)
    _LOG(tag, 'best epoch', best['epoch'], 'val_loss', round(best['val_loss'], 4), 'saved', out_path)
    return model, mean, std, ckpt


def load_tv_model(path):
    ck = torch.load(path, map_location='cpu', weights_only=False)
    m = TVLocalNet(ck['in_dim'])
    m.load_state_dict(ck['state_dict'])
    m.eval()
    return m, ck


def select_scale(model, val_entries, val_tds, mean, std, feat_idx, base_metrics=None):
    outs = _val_loss_and_rows(model, val_entries, val_tds, mean, std, feat_idx, scales=SHRINK_GRID,
                              base_metrics=base_metrics)
    evals = {}
    for sc in SHRINK_GRID:
        rows = outs[float(sc)]
        d_snr = np.array([r['d_snr'] for r in rows])
        d_lsd = np.array([r['d_lsd'] for r in rows])
        score = float(np.mean(-d_snr + 25.0 * d_lsd))
        both = int(np.sum((d_snr > 0) & (d_lsd < 0)))
        evals[float(sc)] = {
            'score': score, 'mean_d_snr': float(np.mean(d_snr)),
            'mean_d_lsd': float(np.mean(d_lsd)), 'median_d_snr': float(np.median(d_snr)),
            'median_d_lsd': float(np.median(d_lsd)), 'both_wins': both,
            'snr_wins': int(np.sum(d_snr > 0)), 'lsd_wins': int(np.sum(d_lsd < 0)),
            'worst_d_snr': float(np.min(d_snr)), 'worst_d_lsd': float(np.max(d_lsd)),
        }
    best_sc = min(SHRINK_GRID, key=lambda s: (evals[float(s)]['score'], s))
    return float(best_sc), evals


def _stats_from_rows(rows, groups, B=2000, seed=TEST_SEED):
    d_snr = np.array([r['d_snr'] for r in rows], dtype=np.float64)
    d_lsd = np.array([r['d_lsd'] for r in rows], dtype=np.float64)
    uniq = sorted(set(groups))
    idx_by_group = [np.array([i for i, g in enumerate(groups) if g == grp]) for grp in uniq]
    def boot(x):
        rng = np.random.default_rng(seed)
        vals = []
        for _ in range(B):
            pick = rng.integers(0, len(idx_by_group), len(idx_by_group))
            sub = np.concatenate([idx_by_group[i] for i in pick])
            vals.append(float(np.mean(x[sub])))
        return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]
    return {
        'n': len(rows), 'n_groups': len(uniq),
        'mean_d_snr': float(np.mean(d_snr)), 'median_d_snr': float(np.median(d_snr)),
        'mean_d_lsd': float(np.mean(d_lsd)), 'median_d_lsd': float(np.median(d_lsd)),
        'worst_d_snr': float(np.min(d_snr)), 'worst_d_lsd': float(np.max(d_lsd)),
        'best_d_snr': float(np.max(d_snr)), 'best_d_lsd': float(np.min(d_lsd)),
        'snr_wins': int(np.sum(d_snr > 0)), 'lsd_wins': int(np.sum(d_lsd < 0)),
        'both_wins': int(np.sum((d_snr > 0) & (d_lsd < 0))),
        'snr_ci95_group': boot(d_snr), 'lsd_ci95_group': boot(d_lsd),
    }


def _gate_decision(rows, groups):
    st = _stats_from_rows(rows, groups)
    mean_snr = st['mean_d_snr']; mean_lsd = st['mean_d_lsd']
    gate = {
        'mean_d_snr_gt_0': mean_snr > 0,
        'mean_d_lsd_lt_0': mean_lsd < 0,
        'both_wins_ge_15': st['both_wins'] >= 15,
        'worst_d_snr_ge_-0.30': st['worst_d_snr'] >= -0.30,
        'worst_d_lsd_le_0.015': st['worst_d_lsd'] <= 0.015,
    }
    gate['passed'] = all(gate.values())
    return st, gate


def _failure_margin(rows, groups):
    d_snr = np.array([r['d_snr'] for r in rows]); d_lsd = np.array([r['d_lsd'] for r in rows])
    breaches = []
    for i, r in enumerate(rows):
        if r['d_snr'] < -0.50:
            breaches.append({'type': 'track_d_snr', 'track': r['track_id'], 'value': float(r['d_snr'])})
        if r['d_lsd'] > 0.020:
            breaches.append({'type': 'track_d_lsd', 'track': r['track_id'], 'value': float(r['d_lsd'])})
    for g in sorted(set(groups)):
        ix = [i for i, x in enumerate(groups) if x == g]
        ms = float(np.mean(d_snr[ix])); ml = float(np.mean(d_lsd[ix]))
        if ms < -0.25:
            breaches.append({'type': 'group_d_snr', 'group': g, 'value': ms})
        if ml > 0.010:
            breaches.append({'type': 'group_d_lsd', 'group': g, 'value': ml})
    return breaches


def validation_gate_report(model, val_entries, val_tds, mean, std, feat_idx, scale, base_metrics=None):
    outs = _val_loss_and_rows(model, val_entries, val_tds, mean, std, feat_idx, scales=[scale],
                              base_metrics=base_metrics)
    rows = []
    for e, td, r in zip(val_entries, val_tds, outs[scale]):
        r2 = dict(r); r2.update({'track_id': e['name'], 'group': e['group'], 'source': e['source']})
        rows.append(r2)
    groups = [e['group'] for e in val_entries]
    st, gate = _gate_decision(rows, groups)
    return rows, st, gate


# ---------------- self checks C7 / C8 ----------------
def _weighted_blend_np(s1, s2, w1_bins):
    m1 = np.abs(s1); m2 = np.abs(s2)
    W1 = w1_bins[None, None, :].astype(np.float32)
    out_mag = (W1 * m1 * m1 + m2 * m2) / np.maximum(W1 * m1 + m2, 1e-12)
    phase_vec = W1 * s1 + s2
    pm = np.abs(phase_vec)
    fallback = np.where(m1 >= m2, s1, s2)
    fb_unit = fallback / np.maximum(np.abs(fallback), 1e-12)
    unit = np.where(pm > 1e-6, phase_vec / np.maximum(pm, 1e-12), fb_unit)
    return (unit * out_mag).astype(np.complex64)


def selfcheck_c7_c8():
    """C7/C8 checks on existing frozen-rule dev data (no test audio)."""
    TR.configure_paths('/tmp/waveloom-open-audio/raw', '/tmp/waveloom-agents/rule-refine/cache/open')
    spl = json.load(open(os.path.join(TR.CONTROL, 'splits.json')))
    tid = sorted(spl['dev'])[0]
    ref, aac, opus = TR.controlled_track(tid, 20.0)
    td = AE.TrackData(tid, ref, aac, opus)
    nf = td.sp1.shape[2]
    ones = np.ones(nf, np.float32)
    b0 = td.blend_spectral(ones, ones)
    K = (td.sp1.shape[1] + BF - 1) // BF
    z = np.zeros((NB, K), np.float32)
    c7 = td.blend_spectral_multi(z, z, BF)
    c7_diff = {'snr': abs(c7[0] - b0[0]), 'lsd': abs(c7[1] - b0[1])}
    c7_pass = c7_diff['snr'] <= 1e-6 and c7_diff['lsd'] <= 1e-6
    # C8 on a nontrivial deterministic r pattern inside the candidate bound
    kk = np.arange(K)[None, :]
    bb = np.arange(NB)[:, None]
    rpat = (0.6 * np.sin(0.37 * kk + 0.23 * bb)).astype(np.float32)
    beta = np.zeros_like(rpat)
    spec = AE.fuse_spectral_mode(rpat, beta, td.sp1, td.sp2, BF)
    m1 = np.abs(td.sp1); m2 = np.abs(td.sp2); mo = np.abs(spec)
    exc = np.maximum(0.0, np.maximum(mo - np.maximum(m1, m2), np.minimum(m1, m2) - mo))
    max_excess = float(np.max(exc))
    # weighted copy blend check, sampled to keep memory bounded
    rng = np.random.default_rng(SEED)
    max_blend_err = 0.0
    nf_ = td.sp1.shape[1]
    for t in rng.choice(nf_, size=min(64, nf_), replace=False):
        blk = min(int(t) // BF, K - 1)
        w1_band = np.exp(np.clip(rpat[:, blk], -2.5, 2.5)).astype(np.float32)
        w1_bins = w1_band[AE.BAND_OF_BIN[:nf]]
        exp = _weighted_blend_np(td.sp1[:, t, :], td.sp2[:, t, :], w1_bins)
        max_blend_err = max(max_blend_err, float(np.max(np.abs(exp - spec[:, t, :]))))
    c8_pass = max_excess <= 1e-6 and max_blend_err <= 1e-5
    out = {'sample_track': tid, 'C7_zero': {'snr': c7[0], 'lsd': c7[1], 'B0_snr': b0[0], 'B0_lsd': b0[1],
                                            'abs_diff': c7_diff, 'passed': bool(c7_pass)},
           'C8_safety_bounds': {'max_magnitude_excess': max_excess, 'max_blend_abs_error': max_blend_err,
                                'passed': bool(c8_pass)}}
    return out


# ---------------- test manifest / audit ----------------
def _norm(x):
    return re.sub(r'[^a-z0-9]+', ' ', str(x).lower()).strip()


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _allowed_license(url):
    u = str(url).lower()
    if any(x in u for x in ('-nc', '-nd')):
        return False
    return any(x in u for x in ('creativecommons.org/publicdomain/zero/1.0',
                                'creativecommons.org/licenses/by/4.0',
                                'creativecommons.org/licenses/by/3.0',
                                'creativecommons.org/licenses/by-sa/4.0',
                                'creativecommons.org/licenses/by-sa/3.0'))


def audit_manifest(manifest_path=os.path.join(TR.REPO, 'research/open/timevarying-test-manifest.json'),
                   local_raw_dir=None, local_cache_dir=None, verbose=True):
    man = json.load(open(manifest_path))
    strata = man.get('strata', {})
    ud = strata.get('U_direct', [])
    up = strata.get('U_platform', [])
    res = {'U_direct': len(ud), 'U_direct_groups': len({_norm(t.get('recording_group', '')) for t in ud}),
           'U_platform': len(up), 'U_platform_groups': len({_norm(t.get('recording_group', '')) for t in up}),
           'errors': []}
    def err(msg):
        res['errors'].append(msg)
    if len(ud) < 30 or res['U_direct_groups'] < 20:
        err('U_direct below protocol minimum (30 tracks / 20 groups)')
    if up and (len(up) < 12 or res['U_platform_groups'] < 10):
        err('U_platform present but below protocol minimum (12 tracks / 10 groups)')
    text = json.dumps(man)
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        if pat in text:
            err(f'manifest contains local path pattern {pat}')
    ids = [t.get('id') for t in ud]
    if len(ids) != len(set(ids)):
        err('duplicate track ids')
    req = ['id', 'title', 'creator', 'recording_group', 'license', 'license_url', 'page_url',
           'source_url', 'reference_sha256', 'duration_s', 'sample_rate', 'channels', 'stratum',
           'copies']
    for t in ud:
        for k in req:
            if k not in t:
                err(f"missing field {k} in {t.get('id')}")
        if not _allowed_license(t.get('license_url', '')):
            err(f"license not allowed {t.get('id')} {t.get('license_url')}")
        sha = t.get('reference_sha256', '')
        if not re.fullmatch(r'[0-9a-f]{64}', sha or ''):
            err(f"bad reference sha in {t.get('id')}")
        if not isinstance(t.get('copies'), dict) or not all(k in t['copies'] for k in ('aac', 'opus')):
            err(f"missing direct copies in {t.get('id')}")
            continue
        for cn in ('aac', 'opus'):
            c = t['copies'][cn]
            if not re.fullmatch(r'[0-9a-f]{64}', c.get('sha256', '') or ''):
                err(f'bad copy sha {t.get("id")} {cn}')
            if 'encode_command' not in c or 'probe' not in c:
                err(f'missing copy command/probe {t.get("id")} {cn}')
    # existing metadata / hashes
    existing_groups = set(); existing_creators = set(); existing_albums = set()
    existing_urls = set(); existing_hashes = set(); existing_titles = set()
    openm = json.load(open(os.path.join(TR.REPO, 'research/open/open-corpus.json')))
    for t in openm['tracks']:
        existing_groups.add(_norm(t.get('recording_group', '')))
        existing_creators.add(_norm(t.get('creator', '')))
        existing_albums.add(_norm(t.get('title', '')))
        existing_urls.add(str(t.get('page_url', '')).strip().lower())
        existing_urls.add(str(t.get('url', '')).strip().lower())
        existing_titles.add(_norm(t.get('title', '')))
        existing_hashes.add(t.get('sha256', ''))
    mum = json.load(open(os.path.join(TR.REPO, 'research/open/musopen-training-manifest.json')))
    for t in mum['tracks']:
        existing_groups.add(_norm(t.get('group', '')))
        existing_urls.add(str(t.get('source_url', '')).strip().lower())
        existing_hashes.add(t.get('clip_sha256', ''))
        existing_titles.add(_norm(t.get('id', '')))
    nlm = json.load(open(os.path.join(TR.REPO, 'research/open/netlabels-extra-manifest.json')))
    for t in nlm['tracks']:
        existing_groups.add(_norm(t.get('group', '')))
        existing_creators.add(_norm(t.get('creator', '')))
        existing_albums.add(_norm(t.get('album_title', '')))
        existing_albums.add(_norm(t.get('title', '')))
        existing_urls.add(str(t.get('page_url', '')).strip().lower())
        existing_urls.add(str(t.get('source_url', '')).strip().lower())
        existing_hashes.add(t.get('clip_sha256', ''))
        existing_titles.add(_norm(t.get('title', '')))
    # seen results/test sets metadata
    for fn in ('open-set-results.json', 'lowband-heldout-results.json'):
        p = os.path.join(TR.REPO, 'research/experiments', fn)
        if os.path.exists(p):
            d = json.load(open(p))
            rows = d.get('rows') or d.get('tracks') or []
            if isinstance(rows, list):
                for r in rows:
                    if isinstance(r, dict):
                        for key in ('track_id', 'id', 'recording_group', 'group'):
                            if key in r:
                                existing_titles.add(_norm(r[key]))
    # split IDs/names as seen-test/validation identifiers
    sp = TR.split_spec(extra_meta=TR.load_extra_metadata())
    for x in sp['splits'].get('test', []) + sp['splits'].get('dev', []):
        existing_titles.add(_norm(x))
    existing_titles.discard('')
    seen_groups = set()
    for t in ud:
        g = _norm(t.get('recording_group', ''))
        c = _norm(t.get('creator', ''))
        alb = _norm(t.get('item_title', t.get('album_title', '')))
        if g in existing_groups:
            err(f'group overlap {t.get("id")} {t.get("recording_group")}')
        if c in existing_creators:
            err(f'creator overlap {t.get("id")} {t.get("creator")}')
        if alb and alb in existing_albums:
            err(f'album overlap {t.get("id")}')
        if g in seen_groups:
            pass
        seen_groups.add(g)
        for u in (t.get('source_url', ''), t.get('page_url', '')):
            if str(u).strip().lower() in existing_urls:
                err(f'URL overlap {t.get("id")} {u}')
        if t.get('reference_sha256') in existing_hashes:
            err(f'reference hash overlap {t.get("id")}')
        if _norm(t.get('title', '')) in existing_titles:
            err(f'title overlap {t.get("id")}')
    # disjoint U_direct vs U_platform groups unless same recording with both copy types
    if up:
        up_groups = {_norm(t.get('recording_group', '')) for t in up}
        ud_groups = {_norm(t.get('recording_group', '')) for t in ud}
        overlap = up_groups & ud_groups
        allowed_same = {_norm(t.get('recording_group', '')) for t in up if t.get('id') in {x.get('id') for x in ud}}
        if overlap - allowed_same:
            err(f'U_platform groups overlap U_direct without same recording: {sorted(overlap - allowed_same)}')
    # local hash and copy verification if directories are supplied
    if local_cache_dir:
        for t in ud:
            d = os.path.join(local_cache_dir, t['id'])
            for cn, fn in (('aac', 'aac_ff_128.m4a'), ('opus', 'opus_128.opus')):
                p = os.path.join(d, fn)
                if not os.path.exists(p):
                    err(f'missing local copy {t["id"]} {fn}')
                elif _sha256_file(p) != t['copies'][cn]['sha256']:
                    err(f'copy hash mismatch {t["id"]} {fn}')
            rp = os.path.join(d, 'ref20.wav')
            if t.get('first_20s_reference_sha256'):
                if not os.path.exists(rp):
                    err(f'missing local ref20 {t["id"]}')
                elif _sha256_file(rp) != t['first_20s_reference_sha256']:
                    err(f'ref20 hash mismatch {t["id"]}')
    if local_raw_dir:
        for t in ud:
            p = os.path.join(local_raw_dir, t.get('local_raw_name', ''))
            if t.get('local_raw_name') and os.path.exists(p):
                if _sha256_file(p) != t['reference_sha256']:
                    err(f'raw reference hash mismatch {t["id"]}')
    res['passed'] = len(res['errors']) == 0
    if verbose:
        print(json.dumps(res, indent=1))
    return res


def load_test_tracks(manifest_path, cache_dir):
    man = json.load(open(manifest_path))
    tracks = man['strata'].get('U_direct', [])
    out = []
    for t in tracks:
        d = os.path.join(cache_dir, t['id'])
        refp = os.path.join(d, 'ref20.wav')
        aacp = os.path.join(d, 'aac_ff_128.m4a')
        opusp = os.path.join(d, 'opus_128.opus')
        if not (os.path.exists(refp) and os.path.exists(aacp) and os.path.exists(opusp)):
            raise RuntimeError(f'missing test cache for {t["id"]}')
        if _sha256_file(aacp) != t['copies']['aac']['sha256']:
            raise RuntimeError(f'test AAC copy hash mismatch {t["id"]}')
        if _sha256_file(opusp) != t['copies']['opus']['sha256']:
            raise RuntimeError(f'test Opus copy hash mismatch {t["id"]}')
        if t.get('first_20s_reference_sha256') and _sha256_file(refp) != t['first_20s_reference_sha256']:
            raise RuntimeError(f'test ref20 hash mismatch {t["id"]}')
        ref = AE.decode(refp)
        aac = AE.decode(aacp)
        opus = AE.decode(opusp)
        out.append((t, ref, aac, opus, aacp, opusp))
    return man, out


# ---------------- test metrics, oracles, peaks ----------------
def _metric_wave(ref_full, est):
    """Project metric on an estimated time-domain stereo signal."""
    lag = AE.find_lag(ref_full, est)
    start = max(lag, 0)
    end = min(len(ref_full), len(est) + lag)
    ref_al = ref_full[start:end]
    est_al = est[start - lag:end - lag]
    g = AE.optimal_gain(ref_al, est_al)
    e = est_al.astype(np.float64) * g
    r = ref_al.astype(np.float64)
    err = r - e
    sr = float(np.sum(r * r)); se = float(np.sum(err * err))
    snr = 150.0 if se <= 1e-30 else (-150.0 if sr <= 1e-30 else 10.0 * math.log10(sr / se))
    ref_mid = 0.5 * (ref_al[:, 0].astype(np.float32) + ref_al[:, 1].astype(np.float32))
    est_mid = 0.5 * (e[:, 0] + e[:, 1]).astype(np.float32)
    n = len(ref_mid)
    if n <= WIN:
        arr = np.zeros(WIN, np.float32); arr[:n] = ref_mid
        rs = np.fft.rfft(arr[None, :] * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20].astype(np.complex128)
        arr2 = np.zeros(WIN, np.float32); arr2[:n] = est_mid
        es = np.fft.rfft(arr2[None, :] * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20]
    else:
        starts = np.arange(0, n - WIN + 1, AE.HOP)
        frames = np.empty((len(starts), WIN), np.float32)
        for i, s in enumerate(starts):
            frames[i] = ref_mid[s:s + WIN]
        valid = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)) >= 1e-3
        rs = np.fft.rfft(frames[valid] * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20].astype(np.complex128)
        eframes = np.empty((int(valid.sum()), WIN), np.float32)
        k = 0
        for i, s in enumerate(starts):
            if valid[i]:
                eframes[k] = est_mid[s:s + WIN]; k += 1
        es = np.fft.rfft(eframes * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20]
    if len(es) == 0 or len(rs) == 0:
        lsd = 0.0
    else:
        mr = np.abs(rs); me = np.abs(es)
        d = 20.0 * np.log10(np.maximum(mr, AE.FLOOR) / np.maximum(me, AE.FLOOR))
        w = mr * mr
        lsd = float(math.sqrt(float(np.sum(w * d * d)) / float(np.sum(w))))
    return float(snr), lsd


def _true_peak(x):
    """4x FFT-upsampled true peak (linear) and clipped share >0.99."""
    x = np.asarray(x, dtype=np.float32)
    if x.size == 0:
        return 0.0, 0.0
    N = x.shape[0]
    peak = float(np.max(np.abs(x)))
    clipped = float(np.mean(np.abs(x) > 0.99))
    M = 4 * N
    tp = peak
    for ch in range(x.shape[1]):
        X = np.fft.rfft(x[:, ch].astype(np.float64))
        Y = np.zeros(M // 2 + 1, dtype=np.complex128)
        Y[:len(X)] = X
        y = np.fft.irfft(Y, n=M) * 4.0
        tp = max(tp, float(np.max(np.abs(y))))
    return tp, clipped


def _peak_fields(x):
    tp, clip = _true_peak(x)
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    return {'peak_dbfs': float(20.0 * math.log10(max(peak, 1e-12))),
            'true_peak_dbfs': float(20.0 * math.log10(max(tp, 1e-12))),
            'clipped_share_gt_099': clip}


def _reconstruct(td, spec):
    out = np.empty((td.n_out, 2), np.float32)
    out[:, 0] = td.istft(spec[0])
    out[:, 1] = td.istft(spec[1])
    return out


def _eval_spec(td, spec):
    snr, lsd = td.evaluate_spec(spec)
    out = _reconstruct(td, spec)
    res = {'snr': float(snr), 'lsd': float(lsd)}
    res.update(_peak_fields(out))
    return res


def _eval_wave(td, est):
    snr, lsd = _metric_wave(td.ref_full, est)
    res = {'snr': float(snr), 'lsd': float(lsd)}
    res.update(_peak_fields(est))
    return res


def _fusion_spec(td, r_blocks, beta_blocks=None, swap_inputs=False):
    if beta_blocks is None:
        beta_blocks = np.zeros_like(r_blocks)
    if swap_inputs:
        return AE.fuse_spectral_mode(r_blocks, beta_blocks, td.sp2, td.sp1, BF)
    return AE.fuse_spectral_mode(r_blocks, beta_blocks, td.sp1, td.sp2, BF)


def _const_r_blocks(r_band, nf):
    K = (nf + BF - 1) // BF
    return np.repeat(np.asarray(r_band, np.float32)[:, None], K, axis=1)


def _check_fused_spec_bounds(td, spec, r_blocks):
    """C8 on a full output STFT: magnitude bounds and blend identity."""
    m1 = np.abs(td.sp1); m2 = np.abs(td.sp2); mo = np.abs(spec)
    excess = float(np.max(np.maximum(0.0, np.maximum(mo - np.maximum(m1, m2),
                                                         np.minimum(m1, m2) - mo))))
    return {'max_magnitude_excess': excess, 'passed': excess <= 1e-6}


def oracle_r_grid(td, active_db=-55.0):
    """Two report-only 7-value per-cell oracles (local SNR and local EW-LSD)."""
    ref = td.ref_full
    # Align the reference to td.aac; td.opus is already aligned to td.aac.
    r_al, a_al, lag_ra = AE.align_pair(ref, td.aac)
    a0 = max(0, -lag_ra)
    o_al = td.opus[a0:a0 + len(a_al)]
    n = min(len(r_al), len(a_al), len(o_al))
    r_al, a_al, o_al = r_al[:n], a_al[:n], o_al[:n]
    sr = TR.stft_t(r_al)
    sa = TR.stft_t(a_al)
    so = TR.stft_t(o_al)
    T = sa.shape[-1]
    K = (T + BF - 1) // BF
    n_bins = sa.shape[1]
    bidx20 = torch.from_numpy(TR.BAND_OF_BIN[:F20]).long()
    bidx_all = torch.from_numpy(TR.BAND_OF_BIN).long()

    def cell_sum_2f(arr):
        # arr [2,Fb,T] -> [NB,K] float64
        x = arr.to(torch.float64)
        if K * BF > T:
            x = F.pad(x, (0, K * BF - T))
        x = x.reshape(x.shape[0], x.shape[1], K, BF).sum(-1)
        out = torch.zeros((x.shape[0], NB, K), dtype=torch.float64)
        out.index_add_(1, bidx_all, x)
        return out.sum(0)

    def cell_sum_1f(arr):
        # arr [Fb,T] -> [NB,K] float64
        x = arr.reshape(1, arr.shape[0], T).to(torch.float64)
        if K * BF > T:
            x = F.pad(x, (0, K * BF - T))
        x = x.reshape(1, x.shape[1], K, BF).sum(-1)
        out = torch.zeros((1, NB, K), dtype=torch.float64)
        out.index_add_(1, bidx20, x)
        return out[0]

    # Active reference cells: reference 20 kHz band-block energy within 55 dB of max.
    e_ref = cell_sum_1f((sr[:, :F20, :].real ** 2 + sr[:, :F20, :].imag ** 2).sum(0))
    logE = 10.0 * torch.log10(e_ref + 1e-14)
    active = logE > (logE.max() + float(active_db))
    m1 = sa.abs() + 1e-12
    m2 = so.abs() + 1e-12
    sr_mid = 0.5 * (sr[0] + sr[1])
    mr = sr_mid.abs() + 1e-12
    w_r = mr[:F20, :] ** 2
    lsd_den = cell_sum_1f(w_r).clamp_min(1e-12)
    best_err = torch.full((NB, K), float('inf'), dtype=torch.float64)
    best_lsd = torch.full((NB, K), float('inf'), dtype=torch.float64)
    r_snr = np.zeros((NB, K), np.float32)
    r_lsd = np.zeros((NB, K), np.float32)
    sr_re2 = sr.real ** 2 + sr.imag ** 2
    for rv in ORACLE_R_GRID:
        w1 = float(math.exp(float(np.clip(rv, -2.5, 2.5))))
        mag = (w1 * m1 * m1 + m2 * m2) / (w1 * m1 + m2)
        pv = w1 * sa + so
        pm = pv.abs()
        fb = torch.where(m1 >= m2, sa, so)
        unit = torch.where(pm > 1e-6, pv / pm.clamp_min(1e-12), fb / fb.abs().clamp_min(1e-12))
        sf = unit * mag
        dot = sr.real * sf.real + sr.imag * sf.imag
        e_sf = sf.real ** 2 + sf.imag ** 2
        e_r = sr_re2
        # local SNR error with per-cell optimal gain: ||r||^2 - <r,sf>^2 / ||sf||^2
        sr_cell = cell_sum_2f(e_r)
        sf_cell = cell_sum_2f(e_sf)
        dot_cell = cell_sum_2f(dot)
        err_cell = sr_cell - (dot_cell * dot_cell) / sf_cell.clamp_min(1e-20)
        err_cell = err_cell.clamp_min(0.0)
        # local level/LSD loss with per-track full-band optimal gain and mid <=20 kHz
        g = float(dot.sum() / e_sf.sum().clamp_min(1e-20))
        g = max(g, 0.0)
        sf_mid = 0.5 * g * (sf[0] + sf[1])
        d = 20.0 * torch.log10(mr.clamp_min(TR.FLOOR) / sf_mid.abs().clamp_min(TR.FLOOR))
        lsd_cell = cell_sum_1f(w_r * d[:F20, :] ** 2) / lsd_den
        win_e = err_cell < best_err
        best_err = torch.where(win_e, err_cell, best_err)
        r_snr[win_e.cpu().numpy()] = float(rv)
        win_l = lsd_cell < best_lsd
        best_lsd = torch.where(win_l, lsd_cell, best_lsd)
        r_lsd[win_l.cpu().numpy()] = float(rv)
    act = active.cpu().numpy()
    r_snr[~act] = 0.0
    r_lsd[~act] = 0.0
    return {'snr': r_snr, 'lsd': r_lsd, 'active_cells': int(act.sum()),
            'active_frac': float(act.mean())}


# ---------------- main workflows ----------------
def _load_eval_models(ckpt_dir, val_entries, val_tds):
    out = {}
    for name, fn, fidx in (
            ('candidate', 'tvlocal_candidate.pt', FEAT_IDX),
            ('ctrl_tv7', 'tvlocal_ctrl_tv7.pt', LOCAL_IDX),
            ('ctrl_tv14', 'tvlocal_ctrl_tv14.pt', BLOCK_IDX),
            ('ctrl_null', 'tvlocal_ctrl_null.pt', FEAT_IDX)):
        p = os.path.join(ckpt_dir, fn)
        m, ck = load_tv_model(p)
        sc, evals = select_scale(m, val_entries, val_tds, ck['mean'], ck['std'], ck['feat_idx'])
        out[name] = {'model': m, 'ckpt': ck, 'scale': sc, 'scale_evals': evals}
    return out


def _make_b9_model(path, global_only=False):
    import eval_rulenet as ER
    m, mean, std, ck = ER.load_model(path)
    if global_only:
        if isinstance(m, TR.RuleNetMulti):
            m.residual_amp = 0.0
        else:
            raise ValueError('pre_base is not RuleNetMulti')
    return m, mean, std, ck


def _predict_pre_base(td, m, mean, std):
    f = TR.features_for_audio(td.aac, td.opus)
    f = (f - mean) / std
    sa_t = torch.from_numpy(td.sp1).permute(0, 2, 1)[None]
    so_t = torch.from_numpy(td.sp2).permute(0, 2, 1)[None]
    with torch.no_grad():
        x_loc, K = TR.local_features_torch(sa_t, so_t, block_frames=BF)
        x_loc = TR.standardize_local(x_loc, mean, std)
        r_t, beta_t, gate = m(f, x_loc)
    r_blocks = r_t[0].numpy().astype(np.float64)
    beta_blocks = beta_t[0].numpy().astype(np.float32)
    spec = AE.fuse_spectral_mode(r_blocks, beta_blocks, td.sp1, td.sp2, BF)
    res = _eval_spec(td, spec)
    res['gate'] = float(gate[0])
    return res


def run_train_all(args):
    torch.set_num_threads(min(8, os.cpu_count() or 4))
    t0 = time.time()
    os.makedirs(args.out_dir, exist_ok=True)
    # load or build data + audio store
    cache_data = os.path.join(args.work_dir, 'tv38_data.pt')
    store = SourceStore()
    if os.path.exists(cache_data) and not args.rebuild_data:
        _LOG('loading cached feature data', cache_data)
        d = torch.load(cache_data, map_location='cpu', weights_only=False)
        train_entries = d['train_entries']; val_entries = d['val_entries']
        _LOG('decoding audio source cache for training/validation')
        for e in train_entries + val_entries:
            for k in ('ref_key', 'aac_key', 'opus_key'):
                store.get(e[k])
    else:
        _LOG('building features and audio source cache')
        train_entries, val_entries, store = build_entries(store)
        os.makedirs(args.work_dir, exist_ok=True)
        torch.save({'train_entries': train_entries, 'val_entries': val_entries}, cache_data)
        _LOG('saved feature data', cache_data)
    for i, e in enumerate(train_entries):
        e['_idx'] = i
    for i, e in enumerate(val_entries):
        e['_idx'] = i
    val_tds = build_val_tds(val_entries, store)
    grids = [e['grid'] for e in train_entries]
    # C3 null feature permutation: next recording group in sorted cyclic order
    groups = sorted({e['group'] for e in train_entries})
    by_group = {g: sorted([e for e in train_entries if e['group'] == g], key=lambda x: x['name']) for g in groups}
    null_grids = [None] * len(train_entries)
    for gi, g in enumerate(groups):
        ng = groups[(gi + 1) % len(groups)]
        tgt = by_group[ng]
        for rank, e in enumerate(by_group[g]):
            src_e = tgt[rank % len(tgt)]
            null_grids[e['_idx']] = src_e['grid']
    assert all(ng is not g for ng in [next(groups[(groups.index(e['group']) + 1) % len(groups)] for e in train_entries)])
    _LOG('training candidate TVLocal-38')
    cand_model, cand_mean, cand_std, cand_ck = train_tv_model(
        train_entries, val_entries, val_tds, grids, store, FEAT_IDX,
        os.path.join(args.out_dir, 'tvlocal_candidate.pt'), 'tvlocal_candidate')
    results = {'protocol': 'research/experiments/rulenet-timevarying-predeclared-20261228.md',
               'seed': SEED, 'entry_counts': {'train': len(train_entries), 'val': len(val_entries),
                                              'train_groups': len({e['group'] for e in train_entries}),
                                              'val_groups': len({e['group'] for e in val_entries})},
               'models': {}}
    # candidate validation selection and gate
    val_base = _val_base_metrics(val_tds)
    sc, evals = select_scale(cand_model, val_entries, val_tds, cand_mean, cand_std, FEAT_IDX, base_metrics=val_base)
    rows, st, gate = validation_gate_report(cand_model, val_entries, val_tds, cand_mean, cand_std, FEAT_IDX, sc, base_metrics=val_base)
    results['candidate'] = {'checkpoint': 'tvlocal_candidate.pt', 'best_epoch': cand_ck['best_epoch'],
                            'checkpoint_val_loss': cand_ck['val_loss'], 'selected_scale': sc,
                            'scale_evals': evals, 'summary': st, 'gate': gate,
                            'rows': rows, 'history': cand_ck['history']}
    _LOG('candidate validation scale', sc, 'gate', gate['passed'], 'summary',
         {k: round(v, 4) if isinstance(v, float) else v for k, v in st.items() if not isinstance(v, list)})
    if not gate['passed']:
        results['completed_training'] = True
        results['stopped_at_validation_gate'] = True
        results['runtime_seconds'] = round(time.time() - t0, 1)
        json.dump(results, open(args.out, 'w'), indent=1)
        _LOG('validation gate failed; stopping; test unopened; wrote', args.out)
        return results
    # controls C1/C2/C3 (trained once before test unlock)
    for name, fidx, gsrc in (
            ('ctrl_tv7', LOCAL_IDX, grids),
            ('ctrl_tv14', BLOCK_IDX, grids),
            ('ctrl_null', FEAT_IDX, null_grids)):
        _LOG('training', name)
        m, mean, std, ck = train_tv_model(
            train_entries, val_entries, val_tds, gsrc, store, fidx,
            os.path.join(args.out_dir, f'tvlocal_{name}.pt'), f'tvlocal_{name}')
        csc, cevals = select_scale(m, val_entries, val_tds, mean, std, fidx, base_metrics=val_base)
        crows, cst, cgate = validation_gate_report(m, val_entries, val_tds, mean, std, fidx, csc, base_metrics=val_base)
        results['models'][name] = {'checkpoint': f'tvlocal_{name}.pt', 'best_epoch': ck['best_epoch'],
                                   'checkpoint_val_loss': ck['val_loss'], 'selected_scale': csc,
                                   'scale_evals': cevals, 'summary': cst,
                                   'rows': crows, 'history': ck['history']}
        _LOG(name, 'scale', csc, 'val mean dSNR', round(cst['mean_d_snr'], 4),
             'mean dLSD', round(cst['mean_d_lsd'], 5), 'both', cst['both_wins'])
    results['completed_training'] = True
    results['runtime_seconds'] = round(time.time() - t0, 1)
    json.dump(results, open(args.out, 'w'), indent=1)
    _LOG('wrote validation results', args.out, 'runtime', results['runtime_seconds'])
    return results


def run_eval_test(args):
    torch.set_num_threads(min(8, os.cpu_count() or 4))
    t0 = time.time()
    # audit manifest / local hashes first
    aud = audit_manifest(args.manifest, local_cache_dir=args.test_cache, verbose=True)
    if not aud['passed']:
        raise SystemExit('test manifest audit failed: ' + '; '.join(aud['errors']))
    # rebuild validation entries for scales (must match training)
    store = SourceStore()
    # load features for validation from cached data if present; else rebuild? We require data cache.
    data_path = os.path.join(args.work_dir, 'tv38_data.pt')
    if not os.path.exists(data_path):
        raise SystemExit('run training first; feature data cache missing')
    d = torch.load(data_path, map_location='cpu', weights_only=False)
    val_entries = d['val_entries']
    # decode only validation audio for scale selection (small)
    for e in val_entries:
        for k in ('ref_key', 'aac_key', 'opus_key'):
            store.get(e[k])
    for i, e in enumerate(val_entries):
        e['_idx'] = i
    val_tds = build_val_tds(val_entries, store)
    models = _load_eval_models(args.ckpt_dir, val_entries, val_tds)
    cand = models['candidate']
    # require frozen candidate/control checkpoints and gate result
    val_results_path = args.val_results
    vr = json.load(open(val_results_path))
    if not vr.get('candidate', {}).get('gate', {}).get('passed'):
        raise SystemExit('validation gate did not pass; test must stay unopened')
    if vr['candidate']['selected_scale'] != cand['scale']:
        raise SystemExit('candidate scale mismatch vs saved validation result')
    for k, v in models.items():
        if k == 'candidate':
            continue
        if vr['models'][k]['selected_scale'] != v['scale']:
            raise SystemExit(f'control scale mismatch {k}')
    # pre_base checkpoints
    b9_model, b9_mean, b9_std, _ = _make_b9_model('/tmp/waveloom-model/results-predeclared/rulenet_pre_base.pt', False)
    b10_model, b10_mean, b10_std, _ = _make_b9_model('/tmp/waveloom-model/results-predeclared/rulenet_pre_base.pt', True)
    # fixed baseline curves
    ladder = {n: r for n, r, beta in TR.fusion_ladder(include_lowband=False)}
    man, tracks = load_test_tracks(args.manifest, args.test_cache)
    rng_shuffle = np.random.default_rng(TEST_SEED)
    all_rows = []
    strata_rows = {'U_direct': []}
    strata_groups = {'U_direct': []}
    oracle_summaries = []
    c7_max_diff = 0.0; c8_pass_all = True; c8_max_excess = 0.0
    for ti, (t, ref, aac, opus, aacp, opusp) in enumerate(tracks):
        tid = t['id']; group = t['recording_group']
        td = AE.TrackData(tid, ref, aac, opus, {'group': group})
        nf = td.sp1.shape[2]  # frequency bins for spectral weights
        K = (td.sp1.shape[1] + BF - 1) // BF  # time blocks (47 frames each)
        ones = np.ones(nf, np.float32)
        spec0 = AE.fuse_spectral_weighted(td.sp1, td.sp2, ones, ones)
        m0 = _eval_spec(td, spec0)
        methods = {}
        methods['B0_frozen_rule'] = m0
        methods['B1_raw_aac'] = _eval_wave(td, td.aac)
        methods['B2_raw_opus'] = _eval_wave(td, td.opus)
        methods['B3_waveform_average'] = _eval_wave(td, 0.5 * (td.aac + td.opus))
        z = np.zeros((NB, K), np.float32)
        methods['B4_spectral_average'] = _eval_spec(td, _fusion_spec(td, z, np.ones_like(z)))
        for name, key in (('B5_meta5', 'meta5'), ('B6_fc4000', 'fc4000')):
            rb = _const_r_blocks(ladder[key], nf)
            methods[name] = _eval_spec(td, _fusion_spec(td, rb, np.zeros_like(rb)))
        for name, rv in (('B7_aac_only', 2.5), ('B8_opus_only', -2.5)):
            rb = np.full((NB, K), rv, np.float32)
            methods[name] = _eval_spec(td, _fusion_spec(td, rb, np.zeros_like(rb)))
        b9 = _predict_pre_base(td, b9_model, b9_mean, b9_std)
        methods['B9_pre_base'] = b9
        b10 = _predict_pre_base(td, b10_model, b10_mean, b10_std)
        methods['B10_pre_base_global'] = b10
        # B11 lazy oracle per metric
        b11_snr = max(methods[x]['snr'] for x in ('B0_frozen_rule', 'B1_raw_aac', 'B2_raw_opus', 'B3_waveform_average'))
        b11_lsd = min(methods[x]['lsd'] for x in ('B0_frozen_rule', 'B1_raw_aac', 'B2_raw_opus', 'B3_waveform_average'))
        methods['B11_best_single_oracle'] = {'snr': float(b11_snr), 'lsd': float(b11_lsd),
                                              'diagnostic_only': True}
        # features on raw decoded copies (same as training); fusion/metrics use aligned copies
        grid = grid_cell_features(aac, opus, aacp, opusp, offset_s=0.0)
        if grid.shape[0] != K:
            # align K to evaluation frames by repeating last block if needed
            if grid.shape[0] < K:
                grid = np.concatenate([grid, np.repeat(grid[-1:], K - grid.shape[0], axis=0)], axis=0)
            else:
                grid = grid[:K]
        # candidate
        r_c = predict_grid(cand['model'], grid, cand['ckpt']['mean'], cand['ckpt']['std'],
                           cand['ckpt']['feat_idx'], scale=cand['scale'])  # [K,32]
        rb_c = r_c.T.astype(np.float32)  # [32,K]
        spec_c = _fusion_spec(td, rb_c)
        methods['candidate'] = _eval_spec(td, spec_c)
        # C8 check on candidate spec
        c8t = _check_fused_spec_bounds(td, spec_c, rb_c)
        c8_pass_all = c8_pass_all and c8t['passed']
        c8_max_excess = max(c8_max_excess, c8t['max_magnitude_excess'])
        # controls C1-C3
        for name, label in (('ctrl_tv7', 'C1_ctrl_tv7'), ('ctrl_tv14', 'C2_ctrl_tv14'),
                            ('ctrl_null', 'C3_ctrl_null')):
            md = models[name]
            r_m = predict_grid(md['model'], grid, md['ckpt']['mean'], md['ckpt']['std'],
                               md['ckpt']['feat_idx'], scale=md['scale'])
            rb_m = r_m.T.astype(np.float32)
            methods[label] = _eval_spec(td, _fusion_spec(td, rb_m))
        # C4 block shuffle: global rng seeded 20261228 in locked manifest order
        perm = rng_shuffle.permutation(rb_c.shape[1])
        rb_shuf = rb_c[:, perm]
        methods['C4_ctrl_block_shuffle'] = _eval_spec(td, _fusion_spec(td, rb_shuf))
        # C5 time mean
        rb_mean = np.repeat(rb_c.mean(axis=1, keepdims=True), rb_c.shape[1], axis=1)
        methods['C5_ctrl_time_mean'] = _eval_spec(td, _fusion_spec(td, rb_mean))
        # C6 swap
        r_swap = predict_grid_swap(cand['model'], grid, cand['ckpt']['mean'], cand['ckpt']['std'],
                                   cand['ckpt']['feat_idx'], scale=cand['scale'])
        rb_swap = r_swap.T.astype(np.float32)
        methods['C6_ctrl_swap'] = _eval_spec(td, _fusion_spec(td, rb_swap, swap_inputs=True))
        # C7 zero fusion path check
        spec_z = _fusion_spec(td, z, np.zeros_like(z))
        mz = _eval_spec(td, spec_z)
        methods['C7_ctrl_zero'] = mz
        c7_diff = max(abs(mz['snr'] - m0['snr']), abs(mz['lsd'] - m0['lsd']))
        c7_max_diff = max(c7_max_diff, c7_diff)
        # oracles (report only)
        orc = oracle_r_grid(td)
        spec_o1 = _fusion_spec(td, orc['snr'])
        spec_o2 = _fusion_spec(td, orc['lsd'])
        mo1 = _eval_spec(td, spec_o1); mo2 = _eval_spec(td, spec_o2)
        # per-track row with deltas vs B0
        base_snr = m0['snr']; base_lsd = m0['lsd']
        row = {'track_id': tid, 'group': group, 'title': t['title'], 'creator': t['creator'],
               'license': t['license'], 'stratum': t['stratum'],
               'oracle_active_cells': orc['active_cells'],
               'oracle_active_frac': orc['active_frac'],
               'methods': methods,
               'C8_safety_bounds': c8t, 'C7_zero_diff': c7_diff,
               'oracles': {'snr_oracle': mo1, 'lsd_oracle': mo2}}
        all_rows.append(row)
        strata_rows['U_direct'].append(row)
        strata_groups['U_direct'].append(group)
        _LOG('test', ti + 1, '/', len(tracks), tid, 'cand dSNR', round(methods['candidate']['snr'] - base_snr, 3),
             'dLSD', round(methods['candidate']['lsd'] - base_lsd, 4))
    def summarize_method(name, rows, groups):
        mrows = []
        for r in rows:
            if name not in r['methods']:
                return None
            m = r['methods'][name]
            mrows.append({'track_id': r['track_id'], 'group': r['group'],
                          'snr': m['snr'], 'lsd': m['lsd'],
                          'd_snr': m['snr'] - r['methods']['B0_frozen_rule']['snr'],
                          'd_lsd': m['lsd'] - r['methods']['B0_frozen_rule']['lsd'],
                          **{k: v for k, v in m.items() if k not in ('snr', 'lsd')}})
        st = _stats_from_rows(mrows, groups)
        return {'summary': st, 'rows': mrows}
    # summaries for every method present in the test rows
    method_names = list(all_rows[0]['methods'].keys())
    summaries = {'U_direct': {}, 'U_platform': {}}
    for name in method_names:
        s = summarize_method(name, strata_rows['U_direct'], strata_groups['U_direct'])
        if s:
            summaries['U_direct'][name] = s
    # oracle summaries
    oracle_out = {'U_direct': {}}
    for oname in ('snr_oracle', 'lsd_oracle'):
        orows = []
        for r in strata_rows['U_direct']:
            m = r['oracles'][oname]
            orows.append({'snr': m['snr'], 'lsd': m['lsd'],
                          'd_snr': m['snr'] - r['methods']['B0_frozen_rule']['snr'],
                          'd_lsd': m['lsd'] - r['methods']['B0_frozen_rule']['lsd']})
        oracle_out['U_direct'][oname] = {'summary': _stats_from_rows(orows, strata_groups['U_direct']), 'rows': orows}
    # success rule check on U_direct
    csum = summaries['U_direct']['candidate']['summary']
    crows = summaries['U_direct']['candidate']['rows']
    breaches = _failure_margin(crows, strata_groups['U_direct'])
    n = len(crows)
    success = {
        'mean_d_snr_ge_0.10': csum['mean_d_snr'] >= 0.10,
        'snr_ci_lower_gt_0': csum['snr_ci95_group'][0] > 0.0,
        'mean_d_lsd_le_-0.005': csum['mean_d_lsd'] <= -0.005,
        'lsd_ci_upper_lt_0': csum['lsd_ci95_group'][1] < 0.0,
        'both_wins_ge_two_thirds': csum['both_wins'] >= math.ceil(2 * n / 3),
        'no_failure_margin_breach': len(breaches) == 0,
    }
    success['passed_U_direct'] = all(success.values())
    result = {
        'protocol': 'research/experiments/rulenet-timevarying-predeclared-20261228.md',
        'date': '2026-12-28',
        'git_commit': None,
        'test_manifest': 'research/open/timevarying-test-manifest.json',
        'test_manifest_audit': aud,
        'strata': {'U_direct': {'tracks': len(all_rows), 'groups': len(set(strata_groups['U_direct']))},
                   'U_platform': {'tracks': 0, 'groups': 0,
                                  'status': 'unavailable before training; direct-only diagnostic run; not eligible for production promotion'}},
        'validation_gate': {'passed': True, 'selected_scale': cand['scale'],
                            'summary': vr['candidate']['summary'], 'gate': vr['candidate']['gate']},
        'self_checks_test': {'C7_zero_max_abs_diff_db': float(c7_max_diff),
                             'C7_passed': bool(c7_max_diff <= 1e-6),
                             'C8_max_magnitude_excess': float(c8_max_excess),
                             'C8_passed': bool(c8_pass_all)},
        'summaries': summaries,
        'failure_margin_breaches': breaches,
        'success_rule': success,
        'production_promotion': False,
        'promotion_note': 'U_platform stratum unavailable; passing U_direct is a direct-128k diagnostic only; production stays on presets/rule-v1.json.',
        'rows': all_rows,
        'oracles': oracle_out,
        'runtime_seconds': round(time.time() - t0, 1),
    }
    try:
        import subprocess
        result['git_commit'] = subprocess.check_output(['git', '-C', TR.REPO, 'rev-parse', 'HEAD']).decode().strip()
    except Exception:
        pass
    json.dump(result, open(args.out, 'w'), indent=1)
    _LOG('wrote test results', args.out, 'runtime', result['runtime_seconds'])
    _LOG('candidate U_direct', {k: round(v, 4) if isinstance(v, float) else v
                                for k, v in csum.items() if not isinstance(v, list)},
         'success', success['passed_U_direct'], 'breaches', len(breaches))
    return result


def _pre_base_spec(td, m, mean, std):
    f = TR.features_for_audio(td.aac, td.opus)
    f = (f - mean) / std
    sa_t = torch.from_numpy(td.sp1).permute(0, 2, 1)[None]
    so_t = torch.from_numpy(td.sp2).permute(0, 2, 1)[None]
    with torch.no_grad():
        x_loc, K = TR.local_features_torch(sa_t, so_t, block_frames=BF)
        x_loc = TR.standardize_local(x_loc, mean, std)
        r_t, beta_t, gate = m(f, x_loc)
    r_blocks = r_t[0].numpy().astype(np.float64)
    beta_blocks = beta_t[0].numpy().astype(np.float32)
    return AE.fuse_spectral_mode(r_blocks, beta_blocks, td.sp1, td.sp2, BF)


def _cell_surface_metrics(td, spec, ref_spec, T, K):
    """Reference-informed local cell metrics for one output spectrum.
    spec: [2, T, F] fused output; ref_spec: [T, F] padded_stft of aligned ref mid.
    Returns (local_snr_db, local_lsd_db, ref_active) arrays [32, K].
    """
    bidx = torch.from_numpy(TR.BAND_OF_BIN[:F20]).long()
    ref_t = ref_spec if torch.is_tensor(ref_spec) else torch.from_numpy(np.asarray(ref_spec))
    spec_t = spec if torch.is_tensor(spec) else torch.from_numpy(np.asarray(spec))
    sr_mid = ref_t[:T, :].permute(1, 0)  # [F, T]
    sf_mid = (0.5 * (spec_t[0, :T, :] + spec_t[1, :T, :])).permute(1, 0)  # [F, T]
    # per-track optimal gain for this output, then cell sums over <=20 kHz bins
    sr20 = sr_mid[:F20, :]
    sf20 = sf_mid[:F20, :]
    g = float((torch.conj(sf20) * sr20).real.sum() / sf20.abs().pow(2).sum().clamp_min(1e-20))
    g = max(g, 0.0)
    sf20 = sf20 * g

    def cell_sum_1f(x):
        if K * BF > T:
            x = F_pad(x, K * BF - T)
        x = x.reshape(x.shape[0], K, BF).sum(-1)
        out = torch.zeros((NB, K), dtype=torch.float64)
        out.index_add_(0, bidx, x.to(torch.float64))
        return out

    def F_pad(x, pad):
        return torch.nn.functional.pad(x, (0, pad))

    e_r = cell_sum_1f(sr20.real ** 2 + sr20.imag ** 2)
    e_f = cell_sum_1f(sf20.real ** 2 + sf20.imag ** 2)
    dot = cell_sum_1f(sr20.real * sf20.real + sr20.imag * sf20.imag)
    err = (e_r - (dot * dot) / e_f.clamp_min(1e-20)).clamp_min(e_r * 1e-12 + 1e-20)
    snr_cell = (10.0 * torch.log10((e_r + 1e-20) / err)).clamp(-60.0, 60.0)
    mr = sr20.abs().clamp_min(TR.FLOOR)
    mf = sf20.abs().clamp_min(TR.FLOOR)
    d = 20.0 * torch.log10(mr / mf)
    w = sr20.abs() ** 2
    den = cell_sum_1f(w).clamp_min(1e-20)
    lsd_cell = torch.sqrt((cell_sum_1f(w * d * d) / den).clamp_min(0.0))
    logE = 10.0 * torch.log10(e_r + 1e-20)
    active = logE > (logE.max() - 55.0)
    return snr_cell.cpu().numpy(), lsd_cell.cpu().numpy(), active.cpu().numpy()


def run_viz_data(args):
    """Build docs/data/tvlocal.json: tracked test scatter + validation local surface."""
    torch.set_num_threads(min(8, os.cpu_count() or 4))
    res = json.load(open(args.results))
    test = res['locked_test']
    # ---- track-level 3D scatter from locked U_direct test results
    method_meta = [
        ('candidate', 'TVLocal-38 candidate'),
        ('B9_pre_base', 'B9 pre_base'),
        ('C1_ctrl_tv7', 'C1 ctrl_tv7 (7 local features)'),
        ('B5_meta5', 'B5 meta5 fixed 5-band'),
        ('B10_pre_base_global', 'B10 pre_base global-only'),
        ('C3_ctrl_null', 'C3 ctrl_null shuffled features'),
    ]
    scatter_methods = {}
    for key, label in method_meta:
        s = test['summaries']['U_direct'][key]
        rows = []
        for r in s['rows']:
            base_snr = r['snr'] - r['d_snr']
            base_lsd = r['lsd'] - r['d_lsd']
            rows.append({
                'id': r['track_id'], 'group': r['group'],
                'base_snr': round(base_snr, 4), 'base_lsd': round(base_lsd, 4),
                'snr': round(r['snr'], 4), 'lsd': round(r['lsd'], 4),
                'd_snr': round(r['d_snr'], 4), 'd_lsd': round(r['d_lsd'], 4),
            })
        summary = s['summary']
        scatter_methods[key] = {
            'label': label,
            'rows': rows,
            'summary': {
                'n': summary['n'], 'n_groups': summary['n_groups'],
                'mean_d_snr': round(summary['mean_d_snr'], 4),
                'mean_d_lsd': round(summary['mean_d_lsd'], 5),
                'snr_ci': [round(v, 4) for v in summary['snr_ci95_group']],
                'lsd_ci': [round(v, 5) for v in summary['lsd_ci95_group']],
                'both_wins': summary['both_wins'],
                'worst_d_snr': round(summary['worst_d_snr'], 4),
                'worst_d_lsd': round(summary['worst_d_lsd'], 5),
            },
        }
    # ---- validation local surface (validation clips only; not the locked test)
    store = SourceStore()
    d = torch.load(os.path.join(args.work_dir, 'tv38_data.pt'), map_location='cpu', weights_only=False)
    val_entries = d['val_entries']
    for e in val_entries:
        for k in ('ref_key', 'aac_key', 'opus_key'):
            store.get(e[k])
    val_tds = build_val_tds(val_entries, store)
    cand_m, cand_ck = load_tv_model(os.path.join(args.ckpt_dir, 'tvlocal_candidate.pt'))
    cand_scale = float(res['validation_and_controls']['candidate']['selected_scale'])
    c1_m, c1_ck = load_tv_model(os.path.join(args.ckpt_dir, 'tvlocal_ctrl_tv7.pt'))
    c1_scale = float(res['validation_and_controls']['models']['ctrl_tv7']['selected_scale'])
    b9_m, b9_mean, b9_std, _ = _make_b9_model(args.pre_base_ckpt, False)
    ladder = {n: r for n, r, beta in TR.fusion_ladder(include_lowband=False)}
    method_names = ['candidate', 'pre_base', 'ctrl_tv7', 'meta5']
    sums = {m: {'snr': np.zeros((NB, 40), np.float64), 'lsd': np.zeros((NB, 40), np.float64),
                'count': np.zeros((NB, 40), np.float64)} for m in method_names}
    per_entry = []
    for ei, (e, td) in enumerate(zip(val_entries, val_tds)):
        nf_frames = td.sp1.shape[1]
        nf_bins = td.sp1.shape[2]
        ones = np.ones(nf_bins, np.float32)
        spec_rule = AE.fuse_spectral_weighted(td.sp1, td.sp2, ones, ones)
        lag_ra = AE.find_lag(td.ref_full, td.aac)
        ref_shift = np.zeros((td.n_out, 2), np.float32)
        j0 = max(0, -lag_ra); j1 = min(td.n_out, len(td.ref_full) - lag_ra)
        if j1 > j0:
            ref_shift[j0:j1] = td.ref_full[j0 + lag_ra:j1 + lag_ra]
        ref_mid_audio = 0.5 * (ref_shift[:, 0] + ref_shift[:, 1])
        ref_spec = AE.padded_stft(ref_mid_audio)  # [T_ref, F]
        T = min(nf_frames, ref_spec.shape[0])
        K = (T + BF - 1) // BF
        # method spectra
        grid = e['grid']
        r_c = predict_grid(cand_m, grid, cand_ck['mean'], cand_ck['std'], cand_ck['feat_idx'], scale=cand_scale)
        spec_c = AE.fuse_spectral_mode(r_c.T.astype(np.float32), np.zeros((NB, grid.shape[0]), np.float32),
                                      td.sp1, td.sp2, BF)
        r_1 = predict_grid(c1_m, grid, c1_ck['mean'], c1_ck['std'], c1_ck['feat_idx'], scale=c1_scale)
        spec_1 = AE.fuse_spectral_mode(r_1.T.astype(np.float32), np.zeros((NB, grid.shape[0]), np.float32),
                                      td.sp1, td.sp2, BF)
        spec_9 = _pre_base_spec(td, b9_m, b9_mean, b9_std)
        rb5 = _const_r_blocks(ladder['meta5'], nf_frames)
        spec_5 = _fusion_spec(td, rb5, np.zeros_like(rb5))
        specs = {'candidate': spec_c, 'pre_base': spec_9, 'ctrl_tv7': spec_1, 'meta5': spec_5}
        rule_snr, rule_lsd, active = _cell_surface_metrics(td, spec_rule, ref_spec, T, K)
        for mname in method_names:
            m_snr, m_lsd, _ = _cell_surface_metrics(td, specs[mname], ref_spec, T, K)
            # local SNR gain and tone error reduction vs frozen rule; active cells only
            kk = min(K, 40)
            act = active[:, :kk]
            sums[mname]['snr'][:, :kk][act] += (m_snr[:, :kk] - rule_snr[:, :kk])[act]
            sums[mname]['lsd'][:, :kk][act] += (rule_lsd[:, :kk] - m_lsd[:, :kk])[act]
            sums[mname]['count'][:, :kk][act] += 1.0
        per_entry.append((e, td))
        _LOG('viz validation', ei + 1, '/', len(val_tds), e['name'])
    # collapse 0.5 s cells to 20 one-second bins
    def collapse(arr):
        out = np.zeros((NB, 20), np.float64)
        counts = np.zeros((NB, 20), np.float64)
        for b in range(20):
            seg = arr[:, b * 2:(b + 1) * 2]
            valid = seg[1] > 0
            out[:, b] = np.where(valid, seg[0] / np.maximum(seg[1], 1e-9), 0.0)
            counts[:, b] = seg[1]
        return out, counts
    surfaces = {}
    for mname in method_names:
        snr_c = np.zeros((NB, 20)); cnt_c = np.zeros((NB, 20))
        lsd_c = np.zeros((NB, 20)); cnt_l = np.zeros((NB, 20))
        for b in range(20):
            for sl in (b * 2, b * 2 + 1):
                c = sums[mname]['count'][:, sl]
                ok = c > 0
                snr_c[:, b] += np.where(ok, sums[mname]['snr'][:, sl], 0.0)
                lsd_c[:, b] += np.where(ok, sums[mname]['lsd'][:, sl], 0.0)
                cnt_c[:, b] += c
        snr_g = np.where(cnt_c > 0, snr_c / np.maximum(cnt_c, 1), 0.0)
        lsd_g = np.where(cnt_c > 0, lsd_c / np.maximum(cnt_c, 1), 0.0)
        surfaces[mname] = {
            'snr_grid': [[round(float(snr_g[band, t]), 3) for band in range(NB)] for t in range(20)],
            'lsd_grid': [[round(float(lsd_g[band, t]), 3) for band in range(NB)] for t in range(20)],
        }
    band_centers = np.sqrt(TR.EDGES[:-1] * TR.EDGES[1:])
    out = {
        'schema_version': 1,
        'generated': '2026-12-28',
        'source': 'research/experiments/rulenet-timevarying-results.json',
        'protocol': res['protocol'],
        'status': 'TVLocal-38 failed one automatic group tone failure margin on U_direct; not promoted; U_platform unavailable',
        'test_scatter': {
            'note': 'Locked U_direct test: 30 tracks / 20 groups. Axes: x = frozen-rule SNR (dB), y = candidate ΔSNR vs rule (dB, higher better), z = ΔEW-LSD vs rule (dB, lower better). Color: both wins vs rule.',
            'methods': scatter_methods,
            'default_method': 'candidate',
            'x_label': 'Frozen-rule SNR (dB)',
            'y_label': 'ΔSNR vs rule (dB)',
            'z_label': 'ΔEW-LSD vs rule (dB)',
            'thresholds': {'mean_d_snr_ge': 0.10, 'mean_d_lsd_le': -0.005,
                           'failure_track_d_snr': -0.50, 'failure_track_d_lsd': 0.020,
                           'failure_group_d_snr': -0.25, 'failure_group_d_lsd': 0.010},
        },
        'validation_surface': {
            'note': 'Validation clips only (25 entries, 19 groups), not the locked test. Reference-informed local diagnostic per 1 s x 32 log bands; positive means closer to the reference than the frozen rule. Never used for selection or promotion.',
            'time_bins_s': [float(i) for i in range(20)],
            'band_centers_hz': [round(float(v), 1) for v in band_centers],
            'methods': surfaces,
            'labels': {'candidate': 'TVLocal-38 candidate', 'pre_base': 'B9 pre_base',
                       'ctrl_tv7': 'C1 ctrl_tv7 (7 local features)', 'meta5': 'B5 meta5 fixed 5-band'},
            'default_method': 'candidate',
            'default_metric': 'snr',
            'metric_labels': {'snr': 'Local SNR error reduction vs rule (dB)',
                              'lsd': 'Local tone error reduction vs rule (dB)'},
        },
    }
    s = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in s, pat
    open(args.out, 'w').write(s + '\n')
    _LOG('wrote viz data', args.out, 'bytes', len(s))
    return out


def main():
    ap = argparse.ArgumentParser(description='TVLocal-38 predeclared candidate')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('selfcheck')
    s.add_argument('--out', default=None)
    s = sub.add_parser('audit-test')
    s.add_argument('--manifest', default=os.path.join(TR.REPO, 'research/open/timevarying-test-manifest.json'))
    s.add_argument('--test-cache', default=None)
    s.add_argument('--out', default=None)
    s = sub.add_parser('train-all')
    s.add_argument('--out-dir', required=True)
    s.add_argument('--work-dir', required=True)
    s.add_argument('--out', required=True)
    s.add_argument('--rebuild-data', action='store_true')
    s = sub.add_parser('eval-test')
    s.add_argument('--ckpt-dir', required=True)
    s.add_argument('--work-dir', required=True)
    s.add_argument('--val-results', required=True)
    s.add_argument('--test-cache', required=True)
    s.add_argument('--manifest', default=os.path.join(TR.REPO, 'research/open/timevarying-test-manifest.json'))
    s.add_argument('--out', required=True)
    s = sub.add_parser('viz-data')
    s.add_argument('--ckpt-dir', required=True)
    s.add_argument('--work-dir', required=True)
    s.add_argument('--results', default=os.path.join(TR.REPO, 'research/experiments/rulenet-timevarying-results.json'))
    s.add_argument('--pre-base-ckpt', default='/tmp/waveloom-model/results-predeclared/rulenet_pre_base.pt')
    s.add_argument('--out', required=True)
    args = ap.parse_args()
    if args.cmd == 'selfcheck':
        TR.WIN_T = torch.hann_window(TR.WIN)
        TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)
        out = selfcheck_c7_c8()
        print(json.dumps(out, indent=1))
        if args.out:
            json.dump(out, open(args.out, 'w'), indent=1)
        if not (out['C7_zero']['passed'] and out['C8_safety_bounds']['passed']):
            raise SystemExit(1)
    elif args.cmd == 'audit-test':
        out = audit_manifest(args.manifest, local_cache_dir=args.test_cache)
        if args.out:
            json.dump(out, open(args.out, 'w'), indent=1)
        if not out['passed']:
            raise SystemExit(1)
    elif args.cmd == 'train-all':
        TR.WIN_T = torch.hann_window(TR.WIN)
        TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)
        run_train_all(args)
    elif args.cmd == 'eval-test':
        TR.WIN_T = torch.hann_window(TR.WIN)
        TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)
        run_eval_test(args)
    elif args.cmd == 'viz-data':
        TR.WIN_T = torch.hann_window(TR.WIN)
        TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)
        run_viz_data(args)


if __name__ == '__main__':
    main()
