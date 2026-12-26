#!/usr/bin/env python3
"""RuleNet: reference-free per-track rule-set predictor trained with SNR + EW-LSD-style loss.

Input: copy-only features from AAC and Opus STFTs/time-domain audio.
Output: 32 band weights (AAC/Opus ratio) used in spectral-weighted fusion.
Every output sample is a weighted combination of the two input copies.
"""
import os, sys, json, math, time, random, argparse, subprocess, hashlib
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SR = 48000
WIN = 2048
HOP = 512
N_BANDS = 32
FLOOR = 1e-7
BIN20 = int(np.floor(20000.0 * WIN / SR)) + 1
WIN_T = None
FREQS = np.arange(WIN // 2 + 1, dtype=np.float64) * SR / WIN
EDGES = np.geomspace(20.0, 20000.0, N_BANDS + 1)
BAND_OF_BIN = np.searchsorted(EDGES[1:-1], FREQS, side='right').astype(np.int64)  # 0..31
BAND_MASK = np.stack([BAND_OF_BIN == b for b in range(N_BANDS)], axis=1).astype(np.float32)  # [F, B]

REPO = str(Path(__file__).resolve().parents[3])
CONTROL = os.path.join(REPO, 'experiments/validation/dataset/musdb_cc30')
MANIFEST = os.path.join(REPO, 'research/open/open-corpus.json')
REAL = os.path.join(REPO, 'experiments/real')
OPEN_RAW = None
OPEN_CACHE = None

def configure_paths(open_raw, open_cache=None, work_dir=None):
    """Set local-only open-corpus directories. Audio is never stored in the repo."""
    global OPEN_RAW, OPEN_CACHE
    OPEN_RAW = open_raw
    if open_cache is None:
        if work_dir is None:
            raise ValueError('Pass --open-cache or --work-dir for encoded open clips')
        open_cache = os.path.join(work_dir, 'open-cache')
    OPEN_CACHE = open_cache
    os.makedirs(OPEN_CACHE, exist_ok=True)

_t0 = time.time()
def log(*a):
    print(f'[{time.time()-_t0:6.1f}s]', *a, flush=True)

def decode(path, seconds=None):
    cmd = ['ffmpeg', '-v', 'error', '-vn', '-i', path]
    if seconds is not None:
        cmd += ['-t', f'{seconds:.6f}']
    cmd += ['-ar', str(SR), '-ac', '2', '-f', 'f32le', '-']
    raw = subprocess.check_output(cmd)
    a = np.frombuffer(raw, dtype=np.float32)
    n = len(a) // 2
    return a[:n * 2].reshape(n, 2).copy()

def stft_t(x):
    """x: numpy/torch [N,2] -> complex [2,F,T]"""
    if isinstance(x, np.ndarray):
        x = torch.from_numpy(x)
    return torch.stft(x.T.float(), WIN, HOP, window=WIN_T, center=True, return_complex=True)

def load_manifest():
    return json.load(open(MANIFEST))

def controlled_track(tid, seconds=20.0):
    ref = decode(os.path.join(CONTROL, 'refs', tid, 'mixture.wav'), seconds)
    aac = decode(os.path.join(CONTROL, 'encoded', tid, 'aac_ff_128.m4a'), seconds)
    opus = decode(os.path.join(CONTROL, 'encoded', tid, 'opus_128.opus'), seconds)
    return ref, aac, opus

def ensure_open_encoded(t):
    """Use cached 128k open clips, or encode them locally with ffmpeg."""
    d = os.path.join(OPEN_CACHE, t['id'])
    aac = os.path.join(d, 'aac_ff_128.m4a')
    opus = os.path.join(d, 'opus_128.opus')
    if os.path.exists(aac) and os.path.exists(opus):
        return aac, opus
    os.makedirs(d, exist_ok=True)
    src = os.path.join(OPEN_RAW, t['filename'])
    tmp = os.path.join(d, 'ref20.wav')
    subprocess.check_call(['ffmpeg', '-y', '-v', 'error', '-i', src, '-t', '20',
                           '-ar', str(SR), '-ac', '2', '-c:a', 'pcm_f32le', tmp])
    subprocess.check_call(['ffmpeg', '-y', '-v', 'error', '-i', tmp,
                           '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', aac])
    subprocess.check_call(['ffmpeg', '-y', '-v', 'error', '-i', tmp,
                           '-c:a', 'libopus', '-b:a', '128k', '-vbr', 'on', '-application', 'audio', opus])
    os.remove(tmp)
    return aac, opus

def open_track(t, seconds=20.0):
    ref = decode(os.path.join(OPEN_RAW, t['filename']), seconds)
    aac_path, opus_path = ensure_open_encoded(t)
    aac = decode(aac_path, seconds)
    opus = decode(opus_path, seconds)
    return ref, aac, opus

def real_track(tid):
    ref = decode(os.path.join(REAL, tid, 'reference.flac'))
    aac = decode(os.path.join(REAL, tid, 'copies', f'{tid}.fmt140.m4a'))
    opus = decode(os.path.join(REAL, tid, 'copies', f'{tid}.fmt251.webm'))
    return ref, aac, opus

# ---------------- features ----------------
def audio_features_torch(sa, so, a_wav, o_wav):
    """sa, so: complex [2,F,T]; a_wav/o_wav: tensor [N,2]. Returns [B, D] features."""
    B = sa.shape[0]
    ma = sa.abs() + 1e-10
    mo = so.abs() + 1e-10
    pa = ma * ma
    po = mo * mo
    mask = torch.from_numpy(BAND_MASK).to(sa.device)  # [F, Nb]
    # band sums [B, Nb, C, T]
    ea = torch.einsum('ncft,fb->nbct', pa, mask) + 1e-10
    eo = torch.einsum('ncft,fb->nbct', po, mask) + 1e-10
    cc = sa * torch.conj(so)
    cross = torch.complex(torch.einsum('ncft,fb->nbct', cc.real, mask), torch.einsum('ncft,fb->nbct', cc.imag, mask))
    magcross = torch.einsum('ncft,fb->nbct', ma * mo, mask)
    # aggregate time/channel stats
    ea_m = ea.mean(dim=(2, 3))  # [B,Nb]
    eo_m = eo.mean(dim=(2, 3))
    logea = torch.log(ea_m)
    logeo = torch.log(eo_m)
    logratio = torch.log(ea_m / eo_m)
    c_coh = (cross.abs().mean(dim=(2, 3))) / torch.sqrt(ea_m * eo_m).clamp_min(1e-12)
    m_coh = (magcross.mean(dim=(2, 3))) / torch.sqrt(ea_m * eo_m).clamp_min(1e-12)
    phase_cos = (cross.real.mean(dim=(2, 3))) / torch.sqrt(ea_m * eo_m).clamp_min(1e-12)
    lr_t = torch.log(ea / eo)  # [B,Nb,C,T]
    lr_std = lr_t.std(dim=3, unbiased=False).mean(dim=2)
    # global waveform features
    eps = 1e-10
    rms_a = a_wav.pow(2).mean(dim=(1, 2)).clamp_min(eps).sqrt()
    rms_o = o_wav.pow(2).mean(dim=(1, 2)).clamp_min(eps).sqrt()
    peak_a = a_wav.abs().amax(dim=(1, 2)).clamp_min(eps)
    peak_o = o_wav.abs().amax(dim=(1, 2)).clamp_min(eps)
    crest_a = peak_a / rms_a
    crest_o = peak_o / rms_o
    clip_a = (a_wav.abs() > 0.99).float().mean(dim=(1, 2))
    clip_o = (o_wav.abs() > 0.99).float().mean(dim=(1, 2))
    # gain-matched copy correlation and difference
    g = (a_wav * o_wav).sum(dim=(1, 2)) / o_wav.pow(2).sum(dim=(1, 2)).clamp_min(eps)
    og = o_wav * g[:, None, None]
    corr_ao = (a_wav * og).sum(dim=(1, 2)) / (a_wav.pow(2).sum(dim=(1, 2)).clamp_min(eps).sqrt() * og.pow(2).sum(dim=(1, 2)).clamp_min(eps).sqrt())
    diff_rms = (a_wav - og).pow(2).mean(dim=(1, 2)).clamp_min(eps).sqrt()
    rel_diff = diff_rms / (a_wav.pow(2).mean(dim=(1, 2)).clamp_min(eps).sqrt())
    # LR correlation for each copy
    lr_corr_a = (a_wav[:, 0] * a_wav[:, 1]).sum(dim=1) / (a_wav[:, 0].pow(2).sum(dim=1).clamp_min(eps).sqrt() * a_wav[:, 1].pow(2).sum(dim=1).clamp_min(eps).sqrt())
    lr_corr_o = (o_wav[:, 0] * o_wav[:, 1]).sum(dim=1) / (o_wav[:, 0].pow(2).sum(dim=1).clamp_min(eps).sqrt() * o_wav[:, 1].pow(2).sum(dim=1).clamp_min(eps).sqrt())
    mid_a = 0.5 * (a_wav[:, 0] + a_wav[:, 1]); side_a = 0.5 * (a_wav[:, 0] - a_wav[:, 1])
    mid_o = 0.5 * (o_wav[:, 0] + o_wav[:, 1]); side_o = 0.5 * (o_wav[:, 0] - o_wav[:, 1])
    ms_a = side_a.pow(2).mean(dim=1) / mid_a.pow(2).mean(dim=1).clamp_min(eps)
    ms_o = side_o.pow(2).mean(dim=1) / mid_o.pow(2).mean(dim=1).clamp_min(eps)
    # spectral globals from band energies
    pa_b = torch.einsum('ncft,fb->nb', pa, mask) + 1e-10
    po_b = torch.einsum('ncft,fb->nb', po, mask) + 1e-10
    bands_hz = torch.from_numpy(0.5 * (EDGES[:-1] + EDGES[1:])).float().to(sa.device)
    cent_a = (pa_b * bands_hz).sum(1) / pa_b.sum(1).clamp_min(eps)
    cent_o = (po_b * bands_hz).sum(1) / po_b.sum(1).clamp_min(eps)
    # flatness on magnitude (geometric/arith mean)
    ga = torch.exp(torch.log(ma).mean(dim=(1, 2, 3)))
    go = torch.exp(torch.log(mo).mean(dim=(1, 2, 3)))
    flat_a = ga / ma.mean(dim=(1, 2, 3)).clamp_min(eps)
    flat_o = go / mo.mean(dim=(1, 2, 3)).clamp_min(eps)
    # spectral log distance between copies (mid-ish mean abs)
    log_mag_diff = (torch.log(ma).mean(dim=(1, 2, 3)) - torch.log(mo).mean(dim=(1, 2, 3)))
    # bandwidth: 95% energy percentile approximated over bins
    bins_hz = torch.from_numpy(FREQS).float().to(sa.device)
    wa = pa.mean(dim=(1, 3))  # [N,F]
    wo = po.mean(dim=(1, 3))
    cwa = wa.cumsum(1) / wa.sum(1, keepdim=True).clamp_min(eps)
    cwo = wo.cumsum(1) / wo.sum(1, keepdim=True).clamp_min(eps)
    bw95_a = bins_hz[(cwa >= 0.95).float().argmax(dim=1)]
    bw95_o = bins_hz[(cwo >= 0.95).float().argmax(dim=1)]
    # entropy of band energy distribution
    sha = pa_b / pa_b.sum(1, keepdim=True).clamp_min(eps)
    sho = po_b / po_b.sum(1, keepdim=True).clamp_min(eps)
    ent_a = -(sha * torch.log(sha.clamp_min(eps))).sum(1)
    ent_o = -(sho * torch.log(sho.clamp_min(eps))).sum(1)
    glob = torch.stack([
        torch.log(rms_a), torch.log(rms_o), torch.log(rms_a / rms_o),
        torch.log(crest_a), torch.log(crest_o), clip_a, clip_o,
        corr_ao, torch.log(rel_diff + 1e-6), lr_corr_a, lr_corr_o,
        torch.log(ms_a + 1e-6), torch.log(ms_o + 1e-6),
        torch.log(cent_a / 1000.0), torch.log(cent_o / 1000.0),
        torch.log(flat_a + 1e-6), torch.log(flat_o + 1e-6),
        log_mag_diff, bw95_a / 20000.0, bw95_o / 20000.0, ent_a, ent_o,
        torch.log((rms_a / rms_o).clamp(1e-4, 1e4)),
    ], dim=1)  # [B, 23]
    per_band = torch.cat([logea, logeo, logratio, c_coh, m_coh, phase_cos, lr_std], dim=1)  # [B, 7*Nb]
    return torch.cat([per_band, glob], dim=1)

def fuse_torch(sa, so, r):
    """r: [B,Nb] log AAC/Opus weight ratio. Returns complex [B,2,F,T]."""
    w1 = torch.exp(r.clamp(-2.5, 2.5))  # [B,Nb]
    w2 = torch.ones_like(w1)
    w1_bins = w1[:, BAND_OF_BIN_T]  # [B,F]
    w2_bins = w2[:, BAND_OF_BIN_T]
    m1 = sa.abs() + 1e-12
    m2 = so.abs() + 1e-12
    W1 = w1_bins[:, None, :, None]
    W2 = w2_bins[:, None, :, None]
    denom = W1 * m1 + W2 * m2
    out_mag = (W1 * m1 * m1 + W2 * m2 * m2) / denom.clamp_min(1e-12)
    phase_vec = W1 * sa + W2 * so
    pm = phase_vec.abs()
    fallback = torch.where(m1 >= m2, sa, so)
    fb_unit = fallback / fallback.abs().clamp_min(1e-12)
    unit = torch.where(pm > 1e-6, phase_vec / pm.clamp_min(1e-12), fb_unit)
    return unit * out_mag

def metric_loss(sa, so, sr, r, alpha=25.0):
    sf = fuse_torch(sa, so, r)
    num = (sr.real * sf.real + sr.imag * sf.imag).sum(dim=(1, 2, 3))
    den = (sf.real ** 2 + sf.imag ** 2).sum(dim=(1, 2, 3)).clamp_min(1e-12)
    g = (num / den)[:, None, None, None]
    err = sr - g * sf
    e_ref = (sr.real ** 2 + sr.imag ** 2).sum(dim=(1, 2, 3)).clamp_min(1e-12)
    e_err = (err.real ** 2 + err.imag ** 2).sum(dim=(1, 2, 3)).clamp_min(1e-12)
    snr = 10.0 * torch.log10(e_ref / e_err)
    rm = 0.5 * (sr[:, 0] + sr[:, 1])
    fm = 0.5 * g[:, 0] * (sf[:, 0] + sf[:, 1])
    Mr = rm.abs()[:, :BIN20] + 1e-12
    Mf = fm.abs()[:, :BIN20] + 1e-12
    d = 20.0 * torch.log10(Mr.clamp_min(FLOOR) / Mf.clamp_min(FLOOR))
    w = Mr ** 2
    lsd = torch.sqrt((w * d * d).sum(dim=(1, 2)) / w.sum(dim=(1, 2)).clamp_min(1e-12))
    loss = (-snr + alpha * lsd).mean()
    return loss, snr.detach(), lsd.detach()

class RuleNet(nn.Module):
    def __init__(self, in_dim, n_bands=N_BANDS, hidden=128, dropout=0.15):
        super().__init__()
        self.body = nn.Sequential(
            nn.Linear(in_dim, hidden), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden, hidden), nn.GELU(), nn.Dropout(dropout),
        )
        self.head = nn.Linear(hidden, n_bands)
        nn.init.zeros_(self.head.weight)
        nn.init.zeros_(self.head.bias)
    def forward(self, x):
        return 3.0 * torch.tanh(self.head(self.body(x)) / 3.0)

def build_data(seed=20261226):
    rng = random.Random(seed)
    splits = json.load(open(os.path.join(CONTROL, 'splits.json')))
    man = load_manifest()
    # val: 5 controlled dev tracks + 4 open initial tracks (deterministic, before tests)
    dev = sorted(splits['dev'])
    val_ctrl = set(dev[::3])  # 5 tracks
    train_ctrl = [t for t in dev if t not in val_ctrl]
    initial = [t for t in man['tracks'] if t.get('batch', 'initial') == 'initial']
    initial_sorted = sorted(initial, key=lambda t: t['id'])
    # deterministic 4 tracks with distinct groups
    seen = set(); val_open_ids = []
    for t in initial_sorted:
        g = t.get('recording_group', t['id'])
        if g in seen: continue
        seen.add(g); val_open_ids.append(t['id'])
        if len(val_open_ids) == 4: break
    val_open = set(val_open_ids)
    train_open = [t for t in initial if t['id'] not in val_open]
    log('split: train ctrl', len(train_ctrl), 'open', len(train_open), '| val ctrl', sorted(val_ctrl), 'open', sorted(val_open))

    pairs = [('aac_ff_128.m4a', 'opus_128.opus', '128/128'), ('aac_ff_96.m4a', 'opus_128.opus', '96/128'),
             ('aac_ff_128.m4a', 'opus_96.opus', '128/96'), ('aac_ff_160.m4a', 'opus_160.opus', '160/160')]
    train_entries = []
    for tid in train_ctrl:
        ref = decode(os.path.join(CONTROL, 'refs', tid, 'mixture.wav'), 20.0)
        apaths = {p[0]: decode(os.path.join(CONTROL, 'encoded', tid, p[0]), 20.0) for p in pairs}
        opaths = {p[1]: decode(os.path.join(CONTROL, 'encoded', tid, p[1]), 20.0) for p in pairs}
        for ap, op, tag in pairs:
            train_entries.append({'name': f'{tid}|{tag}', 'group': tid, 'ref': ref, 'aac': apaths[ap], 'opus': opaths[op], 'source': 'controlled', 'tag': tag})
    for t in train_open:
        ref, aac, opus = open_track(t, 20.0)
        train_entries.append({'name': f"{t['id']}|128/128", 'group': t.get('recording_group', t['id']), 'ref': ref, 'aac': aac, 'opus': opus, 'source': 'open', 'tag': '128/128'})
    val_entries = []
    for tid in sorted(val_ctrl):
        ref, aac, opus = controlled_track(tid, 20.0)
        val_entries.append({'name': f'{tid}|128/128', 'group': tid, 'ref': ref, 'aac': aac, 'opus': opus, 'source': 'controlled', 'tag': '128/128'})
    for tid in sorted(val_open):
        t = next(x for x in initial if x['id'] == tid)
        ref, aac, opus = open_track(t, 20.0)
        val_entries.append({'name': f"{tid}|128/128", 'group': t.get('recording_group', tid), 'ref': ref, 'aac': aac, 'opus': opus, 'source': 'open', 'tag': '128/128'})
    return train_entries, val_entries, splits, man, val_open

def entry_features(entry, crop_s=None, start=None):
    ref, aac, opus = entry['ref'], entry['aac'], entry['opus']
    n = len(ref)
    if crop_s is not None:
        L = min(n, int(crop_s * SR))
        maxs = max(0, n - L)
        st = random.randint(0, maxs) if start is None else min(max(0, start), maxs)
        ref, aac, opus = ref[st:st+L], aac[st:st+L], opus[st:st+L]
    sa, so, sr = stft_t(aac), stft_t(opus), stft_t(ref)
    feats = audio_features_torch(sa[None], so[None], torch.from_numpy(aac)[None].float(), torch.from_numpy(opus)[None].float())
    return sa[None], so[None], sr[None], feats

def fit_scaler(train_entries):
    feats = []
    with torch.no_grad():
        for e in train_entries:
            sa, so, sr, f = entry_features(e, crop_s=6.0, start=max(0, (len(e['ref']) - 6 * SR) // 2))
            feats.append(f)
    X = torch.cat(feats, 0)
    mean = X.mean(0); std = X.std(0).clamp_min(1e-6)
    return mean, std

def make_batch(entries, mean, std, crop_s=6.0):
    sas, sos, srs, fs = [], [], [], []
    for e in entries:
        sa, so, sr, f = entry_features(e, crop_s=crop_s)
        sas.append(sa); sos.append(so); srs.append(sr); fs.append((f - mean) / std)
    return torch.cat(sas), torch.cat(sos), torch.cat(srs), torch.cat(fs)

def train_model(train_entries, val_entries, mean, std, out_path, alpha=25.0, max_epochs=24, batch_size=8, seed=20261226, tag='joint'):
    torch.manual_seed(seed); np.random.seed(seed); random.seed(seed)
    in_dim = train_entries[0]['ref'].shape[0]  # placeholder
    # get feature dim
    with torch.no_grad():
        _, _, _, f0 = entry_features(train_entries[0], crop_s=2.0, start=0)
    in_dim = f0.shape[1]
    model = RuleNet(in_dim, n_bands=N_BANDS, hidden=128, dropout=0.2)
    opt = torch.optim.AdamW(model.parameters(), lr=1.2e-3, weight_decay=2e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max_epochs)
    best = {'val': 1e9, 'epoch': -1, 'state': None}
    hist = []
    for ep in range(1, max_epochs + 1):
        model.train()
        order = list(range(len(train_entries))); random.shuffle(order)
        tr_losses = []
        for i in range(0, len(order), batch_size):
            batch = [train_entries[j] for j in order[i:i+batch_size]]
            sa, so, sr, f = make_batch(batch, mean, std, crop_s=6.0)
            r = model(f)
            loss, snr, lsd = metric_loss(sa, so, sr, r, alpha=alpha)
            reg = 0.0015 * (r ** 2).mean() + 0.02 * ((r[:, 1:] - r[:, :-1]) ** 2).mean()
            total = loss + reg
            opt.zero_grad(); total.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            tr_losses.append(float(loss.detach()))
        sched.step()
        model.eval()
        with torch.no_grad():
            sa, so, sr, f = make_batch(val_entries, mean, std, crop_s=8.0)
            r = model(f)
            vloss, vsnr, vlsd = metric_loss(sa, so, sr, r, alpha=alpha)
            vscore = float(vloss)
        hist.append({'epoch': ep, 'train_loss': float(np.mean(tr_losses)), 'val_loss': vscore, 'val_snr': float(vsnr.mean()), 'val_lsd': float(vlsd.mean())})
        log(tag, 'epoch', ep, 'train', round(float(np.mean(tr_losses)), 4), 'val', round(vscore, 4), 'val_snr', round(float(vsnr.mean()), 3), 'val_lsd', round(float(vlsd.mean()), 5))
        if vscore < best['val']:
            best = {'val': vscore, 'epoch': ep, 'state': {k: v.detach().clone() for k, v in model.state_dict().items()}}
    model.load_state_dict(best['state'])
    torch.save({'state_dict': best['state'], 'mean': mean, 'std': std, 'in_dim': in_dim, 'n_bands': N_BANDS, 'alpha': alpha,
                'best_epoch': best['epoch'], 'val_loss': best['val'], 'history': hist, 'tag': tag}, out_path)
    log(tag, 'best epoch', best['epoch'], 'val', round(best['val'], 4), 'saved', out_path)
    return model

def features_for_audio(aac, opus, win_s=20.0):
    """Chunked reference-free features for one track; returns averaged [1,D] numpy."""
    n = min(len(aac), len(opus))
    L = int(win_s * SR)
    feats = []
    with torch.no_grad():
        for st in range(0, max(1, n), L):
            en = min(n, st + L)
            if en - st < min(L, int(2 * SR)):
                break
            a = aac[st:en]; o = opus[st:en]
            sa, so = stft_t(a), stft_t(o)
            f = audio_features_torch(sa[None], so[None], torch.from_numpy(a)[None].float(), torch.from_numpy(o)[None].float())
            feats.append(f)
    if not feats:
        a, o = aac, opus
        sa, so = stft_t(a), stft_t(o)
        feats = [audio_features_torch(sa[None], so[None], torch.from_numpy(a)[None].float(), torch.from_numpy(o)[None].float())]
    return torch.cat(feats, 0).mean(0, keepdim=True)

def predict_r(model, mean, std, aac, opus):
    f = features_for_audio(aac, opus)
    model.eval()
    with torch.no_grad():
        r = model((f - mean) / std)
    return r[0].numpy().astype(np.float64)

def weights_from_r(r):
    w1 = np.exp(np.clip(r, -2.5, 2.5)).astype(np.float32)
    w2 = np.ones_like(w1, dtype=np.float32)
    return w1, w2

def bin_weights(r):
    w1 = np.exp(np.clip(r, -2.5, 2.5))[BAND_OF_BIN].astype(np.float32)
    w2 = np.ones_like(w1, dtype=np.float32)
    return w1, w2

if __name__ == '__main__':
    WIN_T = torch.hann_window(WIN)
    BAND_OF_BIN_T = torch.from_numpy(BAND_OF_BIN)
    ap = argparse.ArgumentParser(description='Train RuleNet on copy-only features and SNR + EW-LSD-style loss.')
    ap.add_argument('--out', required=True, help='Directory for local checkpoints (weights are not tracked)')
    ap.add_argument('--epochs', type=int, default=20)
    ap.add_argument('--alpha', type=float, default=25.0, help='Tone-loss weight in the training objective')
    ap.add_argument('--tag', default='joint')
    ap.add_argument('--open-raw', required=True, help='Local directory with the 50 open-corpus FLAC files')
    ap.add_argument('--open-cache', default=None, help='Directory for encoded open clips (optional)')
    ap.add_argument('--work-dir', default=None, help='Directory under which open-cache is created if --open-cache is omitted')
    ap.add_argument('--seed', type=int, default=20261226)
    args = ap.parse_args()
    configure_paths(args.open_raw, args.open_cache, args.work_dir)
    os.makedirs(args.out, exist_ok=True)
    train_entries, val_entries, splits, man, val_open = build_data()
    mean, std = fit_scaler(train_entries)
    log('scaler done; feature dim', len(mean))
    model = train_model(train_entries, val_entries, mean, std, os.path.join(args.out, f'rulenet_{args.tag}.pt'), alpha=args.alpha, max_epochs=args.epochs, seed=args.seed, tag=args.tag)
