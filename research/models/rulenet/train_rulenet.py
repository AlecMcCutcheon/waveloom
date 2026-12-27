#!/usr/bin/env python3
"""RuleNet: reference-free per-track rule-set predictor trained with SNR + EW-LSD-style loss.

Input: copy-only features from AAC and Opus STFTs/time-domain audio.
Output: 32 track-level band weights (AAC/Opus ratio) used in spectral-weighted fusion;
the multi architecture adds local 0.5 s band residuals, a spectral-weighted/spectral-average
mode gate, a trust gate and a reference-guided local fusion teacher during training only.
Every output sample is a weighted combination of the two input copies.
"""
import os, sys, json, math, time, random, argparse, subprocess, hashlib, re, glob
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SR = 48000
WIN = 2048
HOP = 512
N_BANDS = 32
BLOCK_FRAMES = 47  # about 0.5 s per local fusion block
LOCAL_FEATS = 7
FLOOR = 1e-7
BIN20 = int(np.floor(20000.0 * WIN / SR)) + 1
WIN_T = None
BAND_OF_BIN_T = None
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
EXTRA_RAW = None
EXTRA_CACHE = None
_EXTRA_META = None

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

def configure_extra(extra_raw=None, extra_cache=None):
    """Optional extra lossless clip directory for larger training runs."""
    global EXTRA_RAW, EXTRA_CACHE
    EXTRA_RAW = extra_raw
    EXTRA_CACHE = extra_cache
    if EXTRA_RAW:
        if EXTRA_CACHE is None:
            raise ValueError('Pass --extra-cache with --extra-lossless-dir')
        os.makedirs(EXTRA_CACHE, exist_ok=True)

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

EXTRA_SPECS = {
    'aac_ff_96.m4a': ['-c:a', 'aac', '-b:a', '96k', '-ar', '44100'],
    'aac_ff_128.m4a': ['-c:a', 'aac', '-b:a', '128k', '-ar', '44100'],
    'opus_128.opus': ['-c:a', 'libopus', '-b:a', '128k', '-vbr', 'on', '-application', 'audio'],
    'opus_160.opus': ['-c:a', 'libopus', '-b:a', '160k', '-vbr', 'on', '-application', 'audio'],
}

# Encoder/platform augmentation recipes. These are used only for open-license training
# entries; validation and test pairs stay fixed. Copy gains emulate small level offsets
# between independently encoded platform streams.
AUG_RECIPES = [
    {'aac': ['-c:a', 'aac', '-b:a', '128k', '-ar', '44100'],
     'opus': ['-c:a', 'libopus', '-b:a', '128k', '-vbr', 'on', '-application', 'audio'], 'aac_gain': 1.0, 'opus_gain': 1.0},
    {'aac': ['-c:a', 'libfdk_aac', '-b:a', '96k', '-ar', '44100'],
     'opus': ['-c:a', 'libopus', '-b:a', '96k', '-vbr', 'constrained', '-application', 'audio'], 'aac_gain': 1.0, 'opus_gain': 0.93},
    {'aac': ['-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-cutoff', '16000'],
     'opus': ['-c:a', 'libopus', '-b:a', '160k', '-vbr', 'on', '-application', 'audio'], 'aac_gain': 1.07, 'opus_gain': 1.0},
    {'aac': ['-c:a', 'libfdk_aac', '-b:a', '128k', '-ar', '44100'],
     'opus': ['-c:a', 'libopus', '-b:a', '128k', '-vbr', 'on', '-application', 'voip'], 'aac_gain': 1.0, 'opus_gain': 1.06},
    {'aac': ['-c:a', 'aac', '-b:a', '96k', '-ar', '44100', '-cutoff', '15000'],
     'opus': ['-c:a', 'libopus', '-b:a', '128k', '-vbr', 'constrained', '-application', 'audio'], 'aac_gain': 0.94, 'opus_gain': 1.0},
    {'aac': ['-c:a', 'libfdk_aac', '-b:a', '160k', '-ar', '48000'],
     'opus': ['-c:a', 'libopus', '-b:a', '160k', '-vbr', 'off', '-application', 'audio'], 'aac_gain': 1.0, 'opus_gain': 1.0},
]

def ensure_aug_encoded(src, cache_dir, rid, max_seconds=None):
    """Encode one augmentation recipe lazily into the local cache."""
    recipe = AUG_RECIPES[rid]
    os.makedirs(cache_dir, exist_ok=True)
    outs = []
    for label, opts, ext in (('aac', recipe['aac'], '.m4a'), ('opus', recipe['opus'], '.opus')):
        out = os.path.join(cache_dir, f'aug{rid}_{label}{ext}')
        if not (os.path.exists(out) and os.path.getsize(out) > 1000):
            tmp = out + '.part' + ext
            cmd = ['ffmpeg', '-y', '-v', 'error']
            if max_seconds is not None:
                cmd += ['-t', f'{max_seconds:.6f}']
            cmd += ['-i', src, '-vn'] + opts + [tmp]
            subprocess.check_call(cmd)
            os.replace(tmp, out)
        outs.append(out)
    return outs[0], outs[1]

def load_extra_metadata():
    """Map extra clip filename to recording group and source manifest id."""
    global _EXTRA_META
    if _EXTRA_META is not None:
        return _EXTRA_META
    meta = {}
    mu = json.load(open(os.path.join(REPO, 'research/open/musopen-training-manifest.json')))
    for t in mu['tracks']:
        g = t.get('group')
        if not g:
            d = t['source_file'].split('/')[0]
            g = 'Kimiko Ishizaka' if d == 'Bach_GoldbergVariations' else d
        meta[t['clip_file']] = {'group': g, 'source': 'musopen', 'id': t['id']}
    nl = json.load(open(os.path.join(REPO, 'research/open/netlabels-extra-manifest.json')))
    for t in nl['tracks']:
        meta[t['clip_file']] = {'group': t['group'], 'source': 'netlabel', 'id': t['id']}
    _EXTRA_META = meta
    return meta

def extra_cache_key(src):
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', Path(src).stem)

def ensure_extra_encoded(src, key):
    d = os.path.join(EXTRA_CACHE, key)
    os.makedirs(d, exist_ok=True)
    paths = {}
    for name, opts in EXTRA_SPECS.items():
        out = os.path.join(d, name)
        if not (os.path.exists(out) and os.path.getsize(out) > 1000):
            tmp = out + '.part' + os.path.splitext(out)[1]
            subprocess.check_call(['ffmpeg', '-y', '-v', 'error', '-i', src, '-vn'] + opts + [tmp])
            os.replace(tmp, out)
        paths[name] = out
    return paths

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

def extra_direct_track(src, key, seconds=None):
    enc = ensure_extra_encoded(src, key)
    ref = decode(src, seconds)
    aac = decode(enc['aac_ff_128.m4a'], seconds)
    opus = decode(enc['opus_128.opus'], seconds)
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

def _snr_lsd(sr, sf):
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
    return snr, lsd

def metric_loss(sa, so, sr, r, alpha=25.0):
    sf = fuse_torch(sa, so, r)
    snr, lsd = _snr_lsd(sr, sf)
    loss = (-snr + alpha * lsd).mean()
    return loss, snr.detach(), lsd.detach()

def _band_idx_t(device):
    global BAND_OF_BIN_T
    if BAND_OF_BIN_T is None or BAND_OF_BIN_T.device != device:
        BAND_OF_BIN_T = torch.from_numpy(BAND_OF_BIN).to(device)
    return BAND_OF_BIN_T

def local_features_torch(sa, so, block_frames=BLOCK_FRAMES):
    """Per-band copy features in time blocks. sa/so: complex [B,2,F,T] -> [B,7,Nb,K], K."""
    B, C, Fq, T = sa.shape
    K = (T + block_frames - 1) // block_frames
    pad = K * block_frames - T
    bidx = _band_idx_t(sa.device)
    ma = sa.abs() + 1e-10
    mo = so.abs() + 1e-10
    pa = ma * ma
    po = mo * mo
    def bsum(x):  # [B,C,F,T] -> [B,C,Nb,T]
        out = x.new_zeros((B, C, N_BANDS, T))
        out.index_add_(2, bidx, x)
        return out
    ea = bsum(pa) + 1e-10
    eo = bsum(po) + 1e-10
    cc = sa * torch.conj(so)
    cross = torch.complex(bsum(cc.real), bsum(cc.imag))
    magcross = bsum(ma * mo)
    def blockmean(x):  # [B,C,Nb,T] -> [B,C,Nb,K]
        if pad:
            x = F.pad(x, (0, pad))
        return x.reshape(B, C, N_BANDS, K, block_frames).mean(dim=-1)
    def blockmean_complex(z):
        return torch.complex(blockmean(z.real), blockmean(z.imag))
    ea_b = blockmean(ea)
    eo_b = blockmean(eo)
    cross_b = blockmean_complex(cross)
    magcross_b = blockmean(magcross)
    ea_m = ea_b.mean(dim=1)  # [B,Nb,K]
    eo_m = eo_b.mean(dim=1)
    logea = torch.log(ea_m)
    logeo = torch.log(eo_m)
    logratio = logea - logeo
    denom = torch.sqrt(ea_m * eo_m).clamp_min(1e-12)
    c_coh = cross_b.abs().mean(dim=1) / denom
    m_coh = magcross_b.mean(dim=1) / denom
    phase_cos = cross_b.real.mean(dim=1) / denom
    lr_t = torch.log(ea / eo)  # [B,C,Nb,T]
    if pad:
        lr_t = F.pad(lr_t, (0, pad))
    lr_std = lr_t.reshape(B, C, N_BANDS, K, block_frames).std(dim=-1, unbiased=False).mean(dim=1)
    feats = torch.stack([logea, logeo, logratio, c_coh, m_coh, phase_cos, lr_std], dim=1)
    return feats, K

def standardize_local(x_loc, mean, std):
    pm = mean[:LOCAL_FEATS * N_BANDS].reshape(LOCAL_FEATS, N_BANDS)
    ps = std[:LOCAL_FEATS * N_BANDS].reshape(LOCAL_FEATS, N_BANDS)
    return (x_loc - pm[None, :, :, None]) / ps[None, :, :, None]

def _expand_band_time(x, T, block_frames=None, frame_block=None):
    """x: [B,Nb] or [B,Nb,K] -> [B,Nb,T]."""
    if x.dim() == 2:
        x = x[:, :, None]
    K = x.shape[-1]
    if frame_block is None:
        if K == 1:
            idx = torch.zeros(T, dtype=torch.long, device=x.device)
        else:
            idx = torch.arange(T, device=x.device) // block_frames
            idx = idx.clamp_max(K - 1)
    else:
        idx = frame_block.to(x.device)
    return x[:, :, idx]

def fuse_torch_multi(sa, so, r, beta=None, block_frames=BLOCK_FRAMES, frame_block=None):
    """Blend of spectral-weighted and spectral-average magnitudes, with local weights.
    r: [B,Nb] or [B,Nb,K] log AAC/Opus weight ratio; beta: same shape in [0,1].
    """
    B, C, Fq, T = sa.shape
    bidx = _band_idx_t(sa.device)
    r_t = _expand_band_time(r, T, block_frames, frame_block)
    w1 = torch.exp(r_t.clamp(-2.5, 2.5))  # [B,Nb,T]
    W1 = w1[:, bidx, :][:, None, :, :]  # [B,1,F,T]
    m1 = sa.abs() + 1e-12
    m2 = so.abs() + 1e-12
    denom = W1 * m1 + m2
    mag_sw = (W1 * m1 * m1 + m2 * m2) / denom.clamp_min(1e-12)
    if beta is None:
        out_mag = mag_sw
    else:
        bt = _expand_band_time(beta, T, block_frames, frame_block)  # [B,Nb,T]
        Bt = bt[:, bidx, :][:, None, :, :]
        mag_avg = (W1 * m1 + m2) / (W1 + 1.0)
        out_mag = (1.0 - Bt) * mag_sw + Bt * mag_avg
    phase_vec = W1 * sa + so
    pm = phase_vec.abs()
    fallback = torch.where(m1 >= m2, sa, so)
    fb_unit = fallback / fallback.abs().clamp_min(1e-12)
    unit = torch.where(pm > 1e-6, phase_vec / pm.clamp_min(1e-12), fb_unit)
    return unit * out_mag

def metric_loss_multi(sa, so, sr, r, beta, alpha=25.0, block_frames=BLOCK_FRAMES):
    sf = fuse_torch_multi(sa, so, r, beta, block_frames=block_frames)
    snr, lsd = _snr_lsd(sr, sf)
    loss = (-snr + alpha * lsd).mean()
    return loss, snr.detach(), lsd.detach()

def fusion_ladder(include_lowband=True):
    """Fixed fusion levels learned in earlier WaveLoom experiments, used as a local teacher."""
    centers = np.sqrt(EDGES[:-1] * EDGES[1:])
    f = np.maximum(centers, 1e-9)
    t = np.clip((np.log2(f) - (np.log2(4000.0) - 0.5)) / 1.0, 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)
    r_fc = np.log(1.0 - 0.5 * t)
    meta_p = np.array([0.737, 0.473, 0.452, 0.268, 0.357], dtype=np.float64)
    edges5 = np.array([0.0, 250.0, 1000.0, 4000.0, 10000.0, 20000.0])
    r_meta = np.zeros(N_BANDS, dtype=np.float64)
    for i in range(5):
        m = (centers >= edges5[i]) & (centers < edges5[i + 1])
        p = meta_p[i]
        r_meta[m] = np.log(p / (1.0 - p))
    r_meta[centers < 20.0] = 0.0
    tlow = np.clip((centers - 940.0) / 120.0, 0.0, 1.0)
    tlow = tlow * tlow * (3.0 - 2.0 * tlow)
    r_low = 2.5 * (1.0 - tlow)
    # Audit note: aac_only/opus_only use r=+/-2.5, which reaches about 92%/8% weight
    # (not a true single-copy selection). low_aac_rule reuses the 1 kHz cutoff from
    # the earlier six-real-song sweep, so it is a design-level influence from them.
    ladder = [
        ('rule', np.zeros(N_BANDS), 0.0),
        ('meta5', r_meta, 0.0),
        ('fc4000', r_fc, 0.0),
        ('spectral_avg', np.zeros(N_BANDS), 1.0),
        ('aac_only', np.full(N_BANDS, 2.5), 0.0),
        ('opus_only', np.full(N_BANDS, -2.5), 0.0),
    ]
    if include_lowband:
        ladder.append(('low_aac_rule', r_low, 0.0))
    return ladder

def fusion_teacher(sa, so, sr, block_frames=BLOCK_FRAMES, stride=4, tone_weight=0.04, include_lowband=True):
    """Reference-guided local fusion teacher. Training only; returns (target_r, target_beta)."""
    B, C, Fq, T = sa.shape
    device = sa.device
    idx = torch.arange(0, T, stride, device=device)
    sa_s = sa.index_select(-1, idx)
    so_s = so.index_select(-1, idx)
    sr_s = sr.index_select(-1, idx)
    T_s = len(idx)
    K = (T + block_frames - 1) // block_frames
    frame_block = (idx // block_frames).clamp_max(K - 1)
    oh = torch.zeros(T_s, K, device=device, dtype=sa.real.dtype)
    oh[torch.arange(T_s, device=device), frame_block] = 1.0
    mb = _band_idx_t(device)
    sr_mid = 0.5 * (sr_s[:, 0] + sr_s[:, 1])
    mr = sr_mid.abs() + 1e-12
    m2r = mr * mr
    bin_mask = torch.zeros(Fq, device=device, dtype=sa.real.dtype)
    bin_mask[1:min(BIN20, Fq)] = 1.0
    log_mr = torch.log(mr.clamp_min(FLOOR))
    log10 = math.log(10.0)
    best_score = None
    best_r = None
    best_b = None
    for _name, r_np, beta_val in fusion_ladder(include_lowband=include_lowband):
        r = torch.tensor(r_np, device=device, dtype=sa.real.dtype)[None, :, None]
        beta = torch.full((1, N_BANDS, 1), float(beta_val), device=device, dtype=sa.real.dtype)
        zero_fb = torch.zeros(T_s, dtype=torch.long, device=device)
        sf_s = fuse_torch_multi(sa_s, so_s, r, beta, frame_block=zero_fb)
        err = (sr_s - sf_s).abs().pow(2).sum(dim=1)  # [B,F,T_s]
        sf_mid = 0.5 * (sf_s[:, 0] + sf_s[:, 1])
        ms = sf_mid.abs() + 1e-12
        ld = (20.0 / log10) * (log_mr - torch.log(ms.clamp_min(FLOOR)))
        tone = m2r * ld * ld * bin_mask[None, :, None]
        cell = err + tone_weight * tone
        be = cell.new_zeros((B, N_BANDS, T_s))
        be.index_add_(1, mb, cell)
        score = torch.einsum('bnt,tk->bnk', be, oh)  # [B,Nb,K]
        if best_score is None:
            best_score = score
            best_r = torch.tensor(r_np, device=device, dtype=sa.real.dtype)[None, :, None].expand(B, N_BANDS, K).clone()
            best_b = torch.full((B, N_BANDS, K), float(beta_val), device=device, dtype=sa.real.dtype)
        else:
            win = score < best_score
            best_score = torch.where(win, score, best_score)
            rr = torch.tensor(r_np, device=device, dtype=sa.real.dtype)[None, :, None].expand_as(best_r)
            best_r = torch.where(win, rr, best_r)
            bb = torch.full_like(best_b, float(beta_val))
            best_b = torch.where(win, bb, best_b)
    return best_r.detach(), best_b.detach()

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

def _q16(x):
    return np.clip(np.rint(x * 32767.0), -32768, 32767).astype(np.int16)

def make_entry(name, group, source, tag, ref, aac, opus, context_s, window_seed, start=None):
    """Cut a context window, compute reference-free features once, and keep int16 audio."""
    n = min(len(ref), len(aac), len(opus))
    L = min(n, int(context_s * SR))
    if n <= L:
        st = 0
    elif start is not None:
        st = min(max(0, int(start)), n - L)
    else:
        st = random.Random(window_seed).randint(0, n - L)
    ref = ref[st:st + L]; aac = aac[st:st + L]; opus = opus[st:st + L]
    sa, so = stft_t(aac), stft_t(opus)
    feat = audio_features_torch(sa[None], so[None], torch.from_numpy(aac)[None].float(), torch.from_numpy(opus)[None].float())[0]
    return {'name': name, 'group': group, 'source': source, 'tag': tag,
            'ref': _q16(ref), 'aac': _q16(aac), 'opus': _q16(opus), 'feat_raw': feat}

class RuleNetBasis(nn.Module):
    """Low-capacity smooth rule-basis model: bounds and smooths the weights."""
    def __init__(self, in_dim, n_bands=N_BANDS, hidden=96, dropout=0.2, amplitude=1.5):
        super().__init__()
        x = np.linspace(0.0, 1.0, n_bands)
        curves = [np.ones(n_bands), x - 0.5, x * x - 1/3]
        for c, width in ((0.18, 0.18), (0.5, 0.2), (0.82, 0.18)):
            curves.append(np.exp(-0.5 * ((x - c) / width) ** 2))
        basis = []
        for c in curves:
            c = c - np.mean(c)
            n = np.max(np.abs(c)) + 1e-9
            c = c / n
            basis.append(c); basis.append(-c)
        self.register_buffer('basis', torch.tensor(np.stack(basis, 0), dtype=torch.float32))  # [K, B]
        self.k = self.basis.shape[0]
        self.amplitude = amplitude
        self.body = nn.Sequential(
            nn.Linear(in_dim, hidden), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden, hidden // 2), nn.GELU(), nn.Dropout(dropout),
        )
        self.head = nn.Linear(hidden // 2, self.k)
        nn.init.zeros_(self.head.weight); nn.init.zeros_(self.head.bias)
    def forward(self, x):
        logits = self.head(self.body(x))
        mix = torch.softmax(logits, dim=1)
        return self.amplitude * (mix @ self.basis)

class RuleConvNet(nn.Module):
    """Frequency-convolution model: shares weights across neighbouring bands."""
    def __init__(self, in_dim, n_bands=N_BANDS, channels=48, dropout=0.2):
        super().__init__()
        self.n_bands = n_bands
        self.perband_dim = 7 * n_bands
        self.glob_dim = in_dim - self.perband_dim
        self.conv = nn.Sequential(
            nn.Conv1d(7, channels, kernel_size=3, padding=1), nn.GELU(), nn.Dropout(dropout),
            nn.Conv1d(channels, channels, kernel_size=3, padding=1), nn.GELU(), nn.Dropout(dropout),
            nn.Conv1d(channels, 1, kernel_size=1),
        )
        self.gproj = nn.Linear(self.glob_dim, channels) if self.glob_dim > 0 else None
        self.head = nn.Conv1d(1, 1, kernel_size=1)
        nn.init.zeros_(self.head.weight); nn.init.zeros_(self.head.bias)
    def forward(self, x):
        pb = x[:, :self.perband_dim].reshape(x.shape[0], 7, self.n_bands)
        h = self.conv[:2](pb)
        if self.gproj is not None:
            g = self.gproj(x[:, self.perband_dim:])[:, :, None]
            h = h + g
        h = self.conv[3:5](h)
        h = self.conv[6](h)
        out = self.head(h)[:, 0, :]
        return 3.0 * torch.tanh(out / 3.0)

class RuleNetMulti(nn.Module):
    """Multi-level fusion: track-level band curve, local band weights, mode gate, trust gate."""
    def __init__(self, in_dim, n_bands=N_BANDS, hidden=96, dropout=0.2, amplitude=1.5,
                 residual_amp=0.75, mode_bias=-6.0):
        residual_amp = float(residual_amp)
        if residual_amp < 0:
            raise ValueError('residual_amp must be >= 0')
        super().__init__()
        x = np.linspace(0.0, 1.0, n_bands)
        curves = [np.ones(n_bands), x - 0.5, x * x - 1 / 3]
        for c, width in ((0.18, 0.18), (0.5, 0.2), (0.82, 0.18)):
            curves.append(np.exp(-0.5 * ((x - c) / width) ** 2))
        basis = []
        for c in curves:
            c = c - np.mean(c)
            n = np.max(np.abs(c)) + 1e-9
            c = c / n
            basis.append(c); basis.append(-c)
        self.register_buffer('basis', torch.tensor(np.stack(basis, 0), dtype=torch.float32))
        self.amplitude = amplitude
        self.residual_amp = residual_amp
        self.body = nn.Sequential(
            nn.Linear(in_dim, hidden), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden, hidden // 2), nn.GELU(), nn.Dropout(dropout),
        )
        self.head = nn.Linear(hidden // 2, len(basis))
        nn.init.zeros_(self.head.weight); nn.init.zeros_(self.head.bias)
        self.gate_head = nn.Linear(hidden // 2, 1)
        nn.init.zeros_(self.gate_head.weight); nn.init.constant_(self.gate_head.bias, 2.0)
        self.local = nn.Sequential(
            nn.Conv2d(LOCAL_FEATS, 24, kernel_size=(1, 3), padding=(0, 1)), nn.GELU(), nn.Dropout(dropout),
            nn.Conv2d(24, 24, kernel_size=(3, 1), padding=(1, 0)), nn.GELU(), nn.Dropout(dropout),
            nn.Conv2d(24, 2, kernel_size=1),
        )
        nn.init.zeros_(self.local[-1].weight)
        with torch.no_grad():
            self.local[-1].bias.zero_()
            self.local[-1].bias[1] = mode_bias
    def forward(self, x, x_loc):
        z = self.body(x)
        logits = self.head(z)
        mix = torch.softmax(logits, dim=1)
        r_global = self.amplitude * (mix @ self.basis)  # [B,Nb]
        gate = torch.sigmoid(self.gate_head(z))[:, 0]  # [B]
        out = self.local(x_loc)  # [B,2,Nb,K]
        if self.residual_amp > 0:
            r_local = self.residual_amp * torch.tanh(out[:, 0] / self.residual_amp)
        else:
            r_local = torch.zeros_like(out[:, 0])
        beta_local = torch.sigmoid(out[:, 1])
        r = gate[:, None, None] * (r_global[:, :, None] + r_local)
        beta = gate[:, None, None] * beta_local
        return r, beta, gate

def make_arch(arch, in_dim, n_bands=N_BANDS, hidden=192, dropout=0.2, **kw):
    if arch == 'mlp':
        return RuleNet(in_dim, n_bands=n_bands, hidden=hidden, dropout=dropout)
    if arch == 'basis':
        return RuleNetBasis(in_dim, n_bands=n_bands, hidden=max(96, hidden // 2), dropout=dropout)
    if arch == 'conv':
        return RuleConvNet(in_dim, n_bands=n_bands, channels=max(32, hidden // 4), dropout=dropout)
    if arch == 'multi':
        return RuleNetMulti(in_dim, n_bands=n_bands, hidden=max(96, hidden // 2), dropout=dropout, **kw)
    raise ValueError(arch)

def split_spec(man=None, extra_meta=None):
    """Deterministic group-clean train/validation split shared by training and eval."""
    splits = json.load(open(os.path.join(CONTROL, 'splits.json')))
    if man is None:
        man = load_manifest()
    dev = sorted(splits['dev'])
    val_ctrl = set(dev[::3])  # 5 tracks
    train_ctrl = [t for t in dev if t not in val_ctrl]
    initial = [t for t in man['tracks'] if t.get('batch', 'initial') == 'initial']
    initial_sorted = sorted(initial, key=lambda t: t['id'])
    seen = set(); val_open_ids = []; val_open_groups = set()
    for t in initial_sorted:
        g = t.get('recording_group', t['id'])
        if g in seen:
            continue
        seen.add(g); val_open_ids.append(t['id']); val_open_groups.add(g)
        if len(val_open_ids) == 4:
            break
    val_open = set(val_open_ids)
    train_open = [t for t in initial if t.get('recording_group', t['id']) not in val_open_groups]
    extra_val_groups = set(); extra_val_files = []; extra_val_eval = []
    if extra_meta:
        mus_groups = sorted({v['group'] for v in extra_meta.values()
                             if v['source'] == 'musopen' and v['group'] not in val_open_groups})
        net_groups = sorted({v['group'] for v in extra_meta.values()
                             if v['source'] == 'netlabel' and v['group'] not in val_open_groups})
        mus_val = {mus_groups[2], mus_groups[len(mus_groups) // 2]}
        net_val = {net_groups[round(k * (len(net_groups) - 1) / 8)] for k in range(8)}
        extra_val_groups = mus_val | net_val
        for g in sorted(extra_val_groups):
            fs = sorted(fn for fn, v in extra_meta.items() if v['group'] == g)
            extra_val_files.extend(fs)
            extra_val_eval.extend(fs[:1] if g in net_val else fs)
    extra_val_files = sorted(extra_val_files)
    extra_val_eval = sorted(extra_val_eval)
    return {'splits': splits, 'man': man, 'val_ctrl': val_ctrl, 'train_ctrl': train_ctrl,
            'initial': initial, 'train_open': train_open, 'val_open': val_open,
            'val_open_groups': val_open_groups, 'extra_val_groups': extra_val_groups,
            'extra_val_files': extra_val_files, 'extra_val_eval': extra_val_eval}

def build_data(seed=20261226, context_s=20.0, extra_windows=1, augment=False):
    rng = random.Random(seed)
    extra_meta = load_extra_metadata() if EXTRA_RAW else None
    sp = split_spec(extra_meta=extra_meta)
    splits, man = sp['splits'], sp['man']
    val_ctrl, train_ctrl = sp['val_ctrl'], sp['train_ctrl']
    initial, train_open, val_open = sp['initial'], sp['train_open'], sp['val_open']
    log('split: train ctrl', len(train_ctrl), 'open', len(train_open),
        '| val ctrl', sorted(val_ctrl), 'open', sorted(val_open))
    if extra_meta:
        log('extra val groups:', sorted(sp['extra_val_groups']),
            'files held out', len(sp['extra_val_files']), 'eval', len(sp['extra_val_eval']))

    pairs = [('aac_ff_128.m4a', 'opus_128.opus', '128/128'), ('aac_ff_96.m4a', 'opus_128.opus', '96/128'),
             ('aac_ff_128.m4a', 'opus_96.opus', '128/96'), ('aac_ff_160.m4a', 'opus_160.opus', '160/160')]
    train_entries = []
    ws = seed
    for tid in train_ctrl:
        ref = decode(os.path.join(CONTROL, 'refs', tid, 'mixture.wav'), context_s)
        apaths = {p[0]: decode(os.path.join(CONTROL, 'encoded', tid, p[0]), context_s) for p in pairs}
        opaths = {p[1]: decode(os.path.join(CONTROL, 'encoded', tid, p[1]), context_s) for p in pairs}
        for ap, op, tag in pairs:
            ws += 1
            train_entries.append(make_entry(f'{tid}|{tag}', tid, 'controlled', tag, ref, apaths[ap], opaths[op], context_s, ws))
    R = len(AUG_RECIPES)
    for oi, t in enumerate(sorted(train_open, key=lambda t: t['id'])):
        g = t.get('recording_group', t['id'])
        if augment:
            ref = decode(os.path.join(OPEN_RAW, t['filename']), context_s)
            for rid in ((2 * oi) % R, (2 * oi + 1) % R):
                rec = AUG_RECIPES[rid]
                ap, op = ensure_aug_encoded(os.path.join(OPEN_RAW, t['filename']),
                                            os.path.join(OPEN_CACHE, t['id']), rid, max_seconds=context_s)
                aac = decode(ap, context_s) * rec['aac_gain']
                opus = decode(op, context_s) * rec['opus_gain']
                ws += 1
                train_entries.append(make_entry(f"{t['id']}|aug{rid}", g, 'open', f'aug{rid}', ref, aac, opus, context_s, ws))
        else:
            ref, aac, opus = open_track(t, context_s)
            ws += 1
            train_entries.append(make_entry(f"{t['id']}|128/128", g, 'open', '128/128', ref, aac, opus, context_s, ws))
    extra_files = []
    if EXTRA_RAW:
        for ext in ('*.flac', '*.wav'):
            extra_files.extend(glob.glob(os.path.join(EXTRA_RAW, ext)))
        extra_files = sorted(extra_files)
        log('extra lossless clips', len(extra_files), 'from', EXTRA_RAW, 'augment', augment)
        skipped = 0
        for i, src in enumerate(extra_files):
            base = os.path.basename(src)
            if base not in extra_meta:
                raise ValueError(f'extra clip has no manifest provenance: {base}')
            meta = extra_meta[base]; group = meta['group']
            if group in sp['val_open_groups'] or group in sp['extra_val_groups']:
                skipped += 1
                continue
            key = extra_cache_key(src)
            ref = decode(src)
            L = int(context_s * SR)
            nw = max(1, min(extra_windows, len(ref) // L)) if extra_windows > 1 else 1
            starts = [w * L for w in range(nw)] if nw > 1 else [None]
            if augment:
                rids_by_w = [((2 * i + w) % R, (2 * i + w + 1) % R) for w in range(nw)]
                needed = sorted({r for pair in rids_by_w for r in pair})
                aud = {}
                for rid in needed:
                    rec = AUG_RECIPES[rid]
                    ap, op = ensure_aug_encoded(src, os.path.join(EXTRA_CACHE, key), rid)
                    aud[rid] = (decode(ap) * rec['aac_gain'], decode(op) * rec['opus_gain'])
                for w, st in enumerate(starts):
                    wtag = f'|w{w}' if nw > 1 else ''
                    for rid in rids_by_w[w]:
                        aac, opus = aud[rid]
                        ws += 1
                        tag = f'aug{rid}'
                        train_entries.append(make_entry(f'{key}{wtag}|{tag}', group, 'extra', tag, ref, aac, opus, context_s, ws, start=st))
            else:
                enc = ensure_extra_encoded(src, key)
                aac128 = decode(enc['aac_ff_128.m4a'])
                opus128 = decode(enc['opus_128.opus'])
                if i % 2 == 0:
                    aac2 = decode(enc['aac_ff_96.m4a']); opus2 = opus128; tag = '96/128'
                else:
                    aac2 = aac128; opus2 = decode(enc['opus_160.opus']); tag = '128/160'
                for w, st in enumerate(starts):
                    wtag = f'|w{w}' if nw > 1 else ''
                    ws += 1
                    train_entries.append(make_entry(f'{key}{wtag}|128/128', group, 'extra', '128/128', ref, aac128, opus128, context_s, ws, start=st))
                    ws += 1
                    train_entries.append(make_entry(f'{key}{wtag}|{tag}', group, 'extra', tag, ref, aac2, opus2, context_s, ws, start=st))
            if (i + 1) % 20 == 0:
                log('  extra built', i + 1, '/', len(extra_files), 'entries', len(train_entries))
        log('extra skipped (held-out groups)', skipped, 'of', len(extra_files))
    val_entries = []
    for tid in sorted(val_ctrl):
        ref = decode(os.path.join(CONTROL, 'refs', tid, 'mixture.wav'), context_s)
        aac = decode(os.path.join(CONTROL, 'encoded', tid, 'aac_ff_128.m4a'), context_s)
        opus = decode(os.path.join(CONTROL, 'encoded', tid, 'opus_128.opus'), context_s)
        ws += 1
        val_entries.append(make_entry(f'{tid}|128/128', tid, 'controlled', '128/128', ref, aac, opus, context_s, ws))
    for tid in sorted(val_open):
        t = next(x for x in initial if x['id'] == tid)
        ref, aac, opus = open_track(t, context_s)
        ws += 1
        val_entries.append(make_entry(f"{tid}|128/128", t.get('recording_group', tid), 'open', '128/128', ref, aac, opus, context_s, ws))
    if EXTRA_RAW:
        for fname in sp['extra_val_eval']:
            src = os.path.join(EXTRA_RAW, fname)
            meta = extra_meta[fname]; key = extra_cache_key(src)
            ref, aac, opus = extra_direct_track(src, key, seconds=context_s)
            ws += 1
            val_entries.append(make_entry(f'{key}|val|128/128', meta['group'], 'extra_val', '128/128', ref, aac, opus, context_s, ws, start=0))
    leak = {e['group'] for e in train_entries if e['source'] in ('open', 'extra')} & (sp['val_open_groups'] | sp['extra_val_groups'])
    if leak:
        raise RuntimeError(f'validation group leak in training data: {sorted(leak)}')
    log('entries: train', len(train_entries), 'val', len(val_entries), 'context_s', context_s)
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
    X = torch.stack([e['feat_raw'] for e in train_entries], 0)
    mean = X.mean(0); std = X.std(0).clamp_min(1e-6)
    return mean, std

def _ctx_float(e, key, st, L):
    return e[key][st:st + L].astype(np.float32) / 32768.0

def make_batch(entries, mean, std, crop_s=6.0, full=False, with_local=False):
    sas, sos, srs, fs = [], [], [], []
    for e in entries:
        n = len(e['ref'])
        L = n if full else min(n, int(crop_s * SR))
        st = 0 if full or n <= L else random.randint(0, n - L)
        ref = _ctx_float(e, 'ref', st, L); aac = _ctx_float(e, 'aac', st, L); opus = _ctx_float(e, 'opus', st, L)
        sas.append(stft_t(aac)[None]); sos.append(stft_t(opus)[None]); srs.append(stft_t(ref)[None])
        fs.append((e['feat_raw'] - mean) / std)
    sa, so, sr, f = torch.cat(sas), torch.cat(sos), torch.cat(srs), torch.stack(fs, 0)
    if not with_local:
        return sa, so, sr, f
    with torch.no_grad():
        x_loc, K = local_features_torch(sa, so)
        x_loc = standardize_local(x_loc, mean, std)
    return sa, so, sr, f, x_loc

def _multi_reg(r, beta, r_l2=0.0015):
    reg = r_l2 * (r ** 2).mean() + 0.02 * ((r[:, 1:, :] - r[:, :-1, :]) ** 2).mean()
    reg = reg + 0.01 * ((r[:, :, 1:] - r[:, :, :-1]) ** 2).mean()
    reg = reg + 0.0015 * (beta ** 2).mean()
    reg = reg + 0.02 * ((beta[:, 1:, :] - beta[:, :-1, :]) ** 2).mean()
    reg = reg + 0.01 * ((beta[:, :, 1:] - beta[:, :, :-1]) ** 2).mean()
    return reg

def train_model(train_entries, val_entries, mean, std, out_path, alpha=25.0, max_epochs=24, batch_size=8,
                seed=20261226, tag='joint', hidden=192, noise=0.03, arch='mlp', teacher_weight=0.2,
                teacher_stride=4, block_frames=BLOCK_FRAMES, residual_amp=0.75, teacher_include_lowband=True,
                dropout=0.2, weight_decay=2e-3, r_l2=0.0015, augment=False):
    torch.manual_seed(seed); np.random.seed(seed); random.seed(seed)
    in_dim = train_entries[0]['feat_raw'].shape[0]
    arch_kw = {'residual_amp': residual_amp} if arch == 'multi' else {}
    model = make_arch(arch, in_dim, n_bands=N_BANDS, hidden=hidden, dropout=dropout, **arch_kw)
    multi = (arch == 'multi')
    opt = torch.optim.AdamW(model.parameters(), lr=1.2e-3, weight_decay=weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max_epochs)
    best = {'val': 1e9, 'epoch': -1, 'state': None}
    hist = []
    for ep in range(1, max_epochs + 1):
        model.train()
        order = list(range(len(train_entries))); random.shuffle(order)
        tr_losses = []
        tr_aux = []
        for i in range(0, len(order), batch_size):
            batch = [train_entries[j] for j in order[i:i+batch_size]]
            if multi:
                sa, so, sr, f, x_loc = make_batch(batch, mean, std, crop_s=6.0, with_local=True)
                if noise > 0:
                    f = f + noise * torch.randn_like(f)
                    x_loc = x_loc + noise * 0.5 * torch.randn_like(x_loc)
                r, beta, gate = model(f, x_loc)
                loss, snr, lsd = metric_loss_multi(sa, so, sr, r, beta, alpha=alpha, block_frames=block_frames)
                teacher_r, teacher_b = fusion_teacher(sa, so, sr, block_frames=block_frames, stride=teacher_stride,
                                                        include_lowband=teacher_include_lowband)
                aux = F.smooth_l1_loss(r, teacher_r) + 0.5 * F.binary_cross_entropy(beta.clamp(1e-4, 1 - 1e-4), teacher_b)
                reg = _multi_reg(r, beta, r_l2=r_l2)
                total = loss + reg + teacher_weight * aux
                tr_aux.append(float(aux.detach()))
            else:
                sa, so, sr, f = make_batch(batch, mean, std, crop_s=6.0)
                if noise > 0:
                    f = f + noise * torch.randn_like(f)
                r = model(f)
                loss, snr, lsd = metric_loss(sa, so, sr, r, alpha=alpha)
                reg = r_l2 * (r ** 2).mean() + 0.02 * ((r[:, 1:] - r[:, :-1]) ** 2).mean()
                total = loss + reg
            opt.zero_grad(); total.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            tr_losses.append(float(loss.detach()))
        sched.step()
        model.eval()
        with torch.no_grad():
            if multi:
                sa, so, sr, f, x_loc = make_batch(val_entries, mean, std, full=True, with_local=True)
                r, beta, gate = model(f, x_loc)
                vloss, vsnr, vlsd = metric_loss_multi(sa, so, sr, r, beta, alpha=alpha, block_frames=block_frames)
                vscore = float(vloss)
                vbeta = float(beta.mean()); vgate = float(gate.mean())
            else:
                sa, so, sr, f = make_batch(val_entries, mean, std, full=True)
                r = model(f)
                vloss, vsnr, vlsd = metric_loss(sa, so, sr, r, alpha=alpha)
                vscore = float(vloss)
                vbeta = 0.0; vgate = 1.0
        rec = {'epoch': ep, 'train_loss': float(np.mean(tr_losses)), 'val_loss': vscore,
               'val_snr': float(vsnr.mean()), 'val_lsd': float(vlsd.mean()),
               'val_beta': vbeta, 'val_gate': vgate}
        if tr_aux:
            rec['train_teacher_aux'] = float(np.mean(tr_aux))
        hist.append(rec)
        extra_log = f' aux {np.mean(tr_aux):.3f}' if tr_aux else ''
        extra_log += f' beta {vbeta:.3f} gate {vgate:.3f}' if multi else ''
        log(tag, 'epoch', ep, 'train', round(float(np.mean(tr_losses)), 4), extra_log,
            'val', round(vscore, 4), 'val_snr', round(float(vsnr.mean()), 3), 'val_lsd', round(float(vlsd.mean()), 5))
        if vscore < best['val']:
            best = {'val': vscore, 'epoch': ep, 'state': {k: v.detach().clone() for k, v in model.state_dict().items()}}
    model.load_state_dict(best['state'])
    ckpt = {'state_dict': best['state'], 'mean': mean, 'std': std, 'in_dim': in_dim, 'n_bands': N_BANDS,
            'hidden': hidden, 'arch': arch, 'alpha': alpha, 'block_frames': block_frames,
            'residual_amp': residual_amp, 'teacher_include_lowband': teacher_include_lowband,
            'dropout': dropout, 'weight_decay': weight_decay, 'r_l2': r_l2, 'augment': augment,
            'best_epoch': best['epoch'], 'val_loss': best['val'], 'history': hist, 'tag': tag}
    torch.save(ckpt, out_path)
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
    ap.add_argument('--extra-lossless-dir', default=None, help='Optional local directory of extra lossless training clips')
    ap.add_argument('--extra-cache', default=None, help='Local cache for encoded extra clips')
    ap.add_argument('--extra-windows', type=int, default=1, help='Non-overlapping context windows per extra clip (capped by clip length)')
    ap.add_argument('--hidden', type=int, default=192)
    ap.add_argument('--arch', choices=['mlp', 'basis', 'conv', 'multi'], default='mlp', help='Model design (multi adds local weights, mode gate, trust gate and teacher)')
    ap.add_argument('--noise', type=float, default=0.03, help='Gaussian feature noise during training')
    ap.add_argument('--teacher-weight', type=float, default=0.2, help='Auxiliary local fusion-teacher loss weight (multi only)')
    ap.add_argument('--teacher-stride', type=int, default=4, help='Frame stride for the local fusion teacher (multi only)')
    ap.add_argument('--teacher-no-lowband', action='store_true', help='Drop the real-song-tuned low-band candidate from the teacher (multi only)')
    ap.add_argument('--residual-amp', type=float, default=0.75, help='Max local residual weight magnitude (multi only)')
    ap.add_argument('--dropout', type=float, default=0.2, help='Dropout rate for model bodies')
    ap.add_argument('--weight-decay', type=float, default=2e-3, help='AdamW weight decay')
    ap.add_argument('--r-l2', type=float, default=0.0015, help='Mean squared predicted log-ratio penalty')
    ap.add_argument('--augment', action='store_true', help='Use encoder/platform augmentation on open-license training clips')
    ap.add_argument('--seed', type=int, default=20261226)
    args = ap.parse_args()
    configure_paths(args.open_raw, args.open_cache, args.work_dir)
    configure_extra(args.extra_lossless_dir, args.extra_cache)
    os.makedirs(args.out, exist_ok=True)
    train_entries, val_entries, splits, man, val_open = build_data(extra_windows=args.extra_windows, augment=args.augment)
    mean, std = fit_scaler(train_entries)
    log('scaler done; feature dim', len(mean))
    log('train entries', len(train_entries), 'val entries', len(val_entries))
    model = train_model(train_entries, val_entries, mean, std, os.path.join(args.out, f'rulenet_{args.tag}.pt'), alpha=args.alpha, max_epochs=args.epochs, seed=args.seed, tag=args.tag, hidden=args.hidden, noise=args.noise, arch=args.arch, teacher_weight=args.teacher_weight, teacher_stride=args.teacher_stride, residual_amp=args.residual_amp, teacher_include_lowband=not args.teacher_no_lowband, dropout=args.dropout, weight_decay=args.weight_decay, r_l2=args.r_l2, augment=args.augment)
