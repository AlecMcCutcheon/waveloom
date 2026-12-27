#!/usr/bin/env python3
"""Evaluation helpers for RuleNet, following WaveLoom's Rust metrics.

Decode is 48 kHz stereo float. Alignment and gain match follow src/dsp.rs and
src/metrics.rs. Spectral-weighted fusion follows src/fuse.rs; multi fusion adds
time-varying weights and a spectral-weighted/spectral-average mode gate.
"""
import math
import subprocess
import numpy as np

SR = 48000
WIN = 2048
HOP = 512
FLOOR = 1e-7
BIN20 = int(math.floor(20000.0 * WIN / SR)) + 1
FREQS = np.arange(WIN // 2 + 1, dtype=np.float64) * SR / WIN
N_BANDS = 32
EDGES = np.geomspace(20.0, 20000.0, N_BANDS + 1)
BAND_OF_BIN = np.searchsorted(EDGES[1:-1], FREQS, side='right').astype(np.int64)
WIN_HANN = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(WIN) / WIN)).astype(np.float32)


def decode(path, seconds=None):
    cmd = ['ffmpeg', '-v', 'error', '-vn', '-i', path]
    if seconds is not None:
        cmd += ['-t', f'{seconds:.6f}']
    cmd += ['-ar', str(SR), '-ac', '2', '-f', 'f32le', '-']
    raw = subprocess.check_output(cmd)
    a = np.frombuffer(raw, dtype=np.float32)
    n = len(a) // 2
    return a[:n * 2].reshape(n, 2).copy()


def next_pow2(n):
    return 1 << (int(n - 1).bit_length())


def find_lag(ref, cand):
    r = ref.mean(axis=1) if ref.ndim == 2 else ref
    c = cand.mean(axis=1) if cand.ndim == 2 else cand
    seg = min(SR * 12, len(r), len(c))
    if seg < SR // 10:
        return 0
    step = max(SR // 2, 1)
    ref_span = max(0, len(r) - seg)
    starts = list(range(0, ref_span + 1, step))
    if starts[-1] != ref_span:
        starts.append(ref_span)
    best_e = -1.0
    r_start = 0
    for s in starts:
        x = r[s:s + seg:8].astype(np.float64)
        e = float(np.dot(x, x))
        if e > best_e:
            best_e = e
            r_start = s
    if best_e < 1e-9:
        return 0
    c_span = max(0, len(c) - seg)
    c_start = min(r_start, c_span)
    a = r[r_start:r_start + seg].astype(np.float64)
    b = c[c_start:c_start + seg].astype(np.float64)
    nfft = next_pow2(seg * 2)
    xc = np.fft.irfft(np.fft.rfft(a, nfft) * np.conj(np.fft.rfft(b, nfft)), nfft)
    max_lag = max(1, min(SR * 8, seg // 2, nfft // 2 - 1))
    lags = np.arange(-max_lag, max_lag + 1)
    vals = xc[lags % nfft]
    local = int(lags[int(np.argmax(vals))])
    return local + r_start - c_start


def align_pair(ref, cand):
    lag = find_lag(ref, cand)
    start = max(lag, 0)
    end = min(len(ref), len(cand) + lag)
    if end <= start:
        return ref, cand, lag
    return ref[start:end], cand[start - lag:end - lag], lag


def optimal_gain(ref, est):
    dot = float(np.sum(ref.astype(np.float64) * est.astype(np.float64)))
    ee = float(np.sum(est.astype(np.float64) ** 2))
    if ee > 1e-20:
        g = dot / ee
        if np.isfinite(g) and g > 0:
            return g
    return 1.0


def padded_stft(x):
    n = x.shape[0]
    n_frames = -(-(n + WIN) // HOP) + 1
    out_len = (n_frames - 1) * HOP + WIN
    padded = np.zeros(max(n + 2 * WIN, out_len), dtype=np.float32)
    padded[WIN:WIN + n] = x
    starts = np.arange(n_frames) * HOP
    frames = np.empty((n_frames, WIN), dtype=np.float32)
    for i, s in enumerate(starts):
        frames[i] = padded[s:s + WIN]
    spec = np.fft.rfft(frames * WIN_HANN, axis=1).astype(np.complex64)
    return spec


def fuse_spectral_weighted(spec1, spec2, w1_bins, w2_bins):
    m1 = np.abs(spec1)
    m2 = np.abs(spec2)
    W1 = w1_bins[None, None, :].astype(np.float32)
    W2 = w2_bins[None, None, :].astype(np.float32)
    denom = W1 * m1 + W2 * m2
    num = W1 * m1 * m1 + W2 * m2 * m2
    out_mag = np.where(denom > 1e-12, num / np.maximum(denom, 1e-12), 0.0).astype(np.float32)
    phase_vec = W1 * spec1 + W2 * spec2
    pm = np.abs(phase_vec)
    fallback = np.where(m1 >= m2, spec1, spec2)
    fb_unit = fallback / np.maximum(np.abs(fallback), 1e-12)
    unit = np.where(pm > 1e-6, phase_vec / np.maximum(pm, 1e-12), fb_unit)
    return (unit * out_mag).astype(np.complex64)

def _fuse_mode_tile(s1, s2, W1, beta):
    """One time tile. s1/s2: [2,tile,F]; W1/beta: [tile,F] float32."""
    m1 = np.abs(s1)
    m2 = np.abs(s2)
    W1b = W1[None, :, :]
    denom = W1b * m1 + m2
    mag_sw = np.where(denom > 1e-12, (W1b * m1 * m1 + m2 * m2) / np.maximum(denom, 1e-12), 0.0)
    mag_avg = (W1b * m1 + m2) / (W1b + 1.0)
    Bt = beta[None, :, :]
    out_mag = ((1.0 - Bt) * mag_sw + Bt * mag_avg).astype(np.float32)
    phase_vec = W1b * s1 + s2
    pm = np.abs(phase_vec)
    fallback = np.where(m1 >= m2, s1, s2)
    fb_unit = fallback / np.maximum(np.abs(fallback), 1e-12)
    unit = np.where(pm > 1e-6, phase_vec / np.maximum(pm, 1e-12), fb_unit)
    return (unit * out_mag).astype(np.complex64)

def fuse_spectral_mode(r_blocks, beta_blocks, sp1, sp2, block_frames):
    """Time-varying spectral-weighted/spectral-average fusion.
    r_blocks/beta_blocks: [Nb,K]; sp1/sp2: [2,T,F]. Memory stays bounded by tiles.
    """
    nf = sp1.shape[1]
    Fq = sp1.shape[2]
    K = r_blocks.shape[1]
    bidx = BAND_OF_BIN[:Fq]
    w1_band = np.exp(np.clip(r_blocks, -2.5, 2.5)).astype(np.float32)  # [Nb,K]
    beta_band = np.clip(beta_blocks, 0.0, 1.0).astype(np.float32)
    out = np.empty((2, nf, Fq), dtype=np.complex64)
    tile = 256
    for st in range(0, nf, tile):
        en = min(nf, st + tile)
        blocks = np.minimum(np.arange(st, en) // block_frames, K - 1)
        W1 = w1_band[:, blocks].T[:, bidx]  # [tile,F]
        Bt = beta_band[:, blocks].T[:, bidx]
        out[:, st:en, :] = _fuse_mode_tile(sp1[:, st:en, :], sp2[:, st:en, :], W1, Bt)
    return out


class TrackData:
    def __init__(self, tid, ref, aac, opus, meta=None):
        self.tid = tid
        self.ref_full = ref
        self.ref = ref
        aa, oo, _lag = align_pair(aac, opus)
        self.aac, self.opus = aa, oo
        self.n_out = len(aa)
        self.g = optimal_gain(aa, oo)
        self.sp1 = np.stack([padded_stft(aa[:, ch]) for ch in range(2)])
        self.sp2 = np.stack([padded_stft(oo[:, ch]) for ch in range(2)])
        nf = self.sp1.shape[1]
        out_len = (nf - 1) * HOP + WIN
        self.starts_istft = np.arange(nf) * HOP
        norm = np.zeros(out_len, dtype=np.float64)
        w2 = WIN_HANN.astype(np.float64) ** 2
        for s in self.starts_istft:
            norm[s:s + WIN] += w2
        idx = np.arange(WIN, WIN + self.n_out)
        self.norm_istft = norm[idx]
        self.rec_cache = {}
        if meta:
            for k, v in meta.items():
                setattr(self, k, v)

    def istft(self, spec):
        nf = spec.shape[0]
        out_len = (nf - 1) * HOP + WIN
        frames = np.fft.irfft(spec.astype(np.complex128), n=WIN, axis=1).astype(np.float32)
        frames *= WIN_HANN
        acc = np.zeros(out_len, dtype=np.float32)
        for i, s in enumerate(self.starts_istft):
            acc[s:s + WIN] += frames[i]
        idx = np.arange(WIN, WIN + self.n_out)
        y = np.zeros(self.n_out, dtype=np.float32)
        ok = self.norm_istft > 1e-8
        y[ok] = (acc[idx[ok]] / self.norm_istft[ok]).astype(np.float32)
        return y

    def _ref_metric_precomp(self, ref_al, key):
        if key in self.rec_cache:
            return self.rec_cache[key]
        ref_mid = 0.5 * (ref_al[:, 0].astype(np.float32) + ref_al[:, 1].astype(np.float32))
        n = len(ref_mid)
        if n <= WIN:
            starts = np.array([0])
            valid = np.array([True])
            arr = np.zeros(WIN, dtype=np.float32)
            arr[:n] = ref_mid
            ref_spec = np.fft.rfft(arr[None, :] * WIN_HANN, axis=1)[:, 1:BIN20].astype(np.complex128)
        else:
            starts = np.arange(0, n - WIN + 1, HOP)
            frames = np.empty((len(starts), WIN), dtype=np.float32)
            for i, s in enumerate(starts):
                frames[i] = ref_mid[s:s + WIN]
            valid = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)) >= 1e-3
            ref_spec = np.fft.rfft(frames[valid] * WIN_HANN, axis=1)[:, 1:BIN20].astype(np.complex128)
        self.rec_cache[key] = (starts, valid, ref_spec)
        return self.rec_cache[key]

    def evaluate_spec(self, out_spec):
        out = np.empty((self.n_out, 2), dtype=np.float32)
        out[:, 0] = self.istft(out_spec[0])
        out[:, 1] = self.istft(out_spec[1])
        lag = find_lag(self.ref_full, out)
        start = max(lag, 0)
        end = min(len(self.ref_full), len(out) + lag)
        ref_al = self.ref_full[start:end]
        out_al = out[start - lag:end - lag]
        g = optimal_gain(ref_al, out_al)
        e = out_al.astype(np.float64) * g
        r = ref_al.astype(np.float64)
        err = r - e
        sum_r = float(np.sum(r * r))
        sum_err = float(np.sum(err * err))
        snr = 150.0 if sum_err <= 1e-30 else (-150.0 if sum_r <= 1e-30 else 10.0 * math.log10(sum_r / sum_err))
        starts, valid, ref_spec = self._ref_metric_precomp(ref_al, (start, end))
        est_mid = 0.5 * (e[:, 0] + e[:, 1]).astype(np.float32)
        n = len(est_mid)
        if n <= WIN:
            arr = np.zeros(WIN, dtype=np.float32)
            arr[:n] = est_mid
            est_spec = np.fft.rfft(arr[None, :] * WIN_HANN, axis=1)[:, 1:BIN20]
        else:
            est_frames = np.empty((int(valid.sum()), WIN), dtype=np.float32)
            k = 0
            for i, s in enumerate(starts):
                if valid[i]:
                    est_frames[k] = est_mid[s:s + WIN]
                    k += 1
            est_spec = np.fft.rfft(est_frames * WIN_HANN, axis=1)[:, 1:BIN20]
        if len(est_spec) == 0 or len(ref_spec) == 0:
            lsd = 0.0
        else:
            mr = np.abs(ref_spec)
            me = np.abs(est_spec)
            d = 20.0 * np.log10(np.maximum(mr, FLOOR) / np.maximum(me, FLOOR))
            w = mr * mr
            lsd = float(math.sqrt(float(np.sum(w * d * d)) / float(np.sum(w))))
        return float(snr), lsd

    def blend_spectral(self, w1, w2):
        spec = fuse_spectral_weighted(self.sp1, self.sp2, w1, w2)
        return self.evaluate_spec(spec)

    def blend_spectral_multi(self, r_blocks, beta_blocks, block_frames):
        spec = fuse_spectral_mode(r_blocks, beta_blocks, self.sp1, self.sp2, block_frames)
        return self.evaluate_spec(spec)
