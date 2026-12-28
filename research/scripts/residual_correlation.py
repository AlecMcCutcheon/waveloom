#!/usr/bin/env python3
"""Residual-correlation diagnostic for H2-H4 (exploratory).

Measures complex STFT correlation between gain-matched AAC and Opus residuals
(copy - reference) per frequency band, with transient vs steady frame splits,
on the 50-track open-license set and the six real platform songs.

No audio, checkpoints or local paths are written. See
research/experiments/residual-correlation.md for the report.

Example:
  python research/scripts/residual_correlation.py \
    --open-raw <open-flac-dir> --open-cache <open-encoded-dir> \
    --real-dir experiments/real --out-json <results.json> --out-md <report.md>
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "research" / "models" / "rulenet"))
import audio_eval as AE  # noqa: E402
import train_rulenet as TR  # noqa: E402

SR, WIN, HOP = AE.SR, AE.WIN, AE.HOP
NB = AE.N_BANDS
F20 = AE.BIN20
BAND_OF_BIN = TR.BAND_OF_BIN[:F20]
BAND_CENTERS = np.sqrt(AE.EDGES[:-1] * AE.EDGES[1:])
WIN_HANN = AE.WIN_HANN.astype(np.float32)
BIN_SLICES = []
for _b in range(NB):
    _idx = np.flatnonzero(BAND_OF_BIN == _b)
    BIN_SLICES.append((int(_idx[0]), int(_idx[-1]) + 1) if len(_idx) else (0, 0))
SEED = 20261228
N_BOOT = 2000
TILE = 256
EPS = 1e-30


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def num_frames(n):
    """Frame count used by audio_eval.padded_stft."""
    return -(-(n + WIN) // HOP) + 1


def frame_block_1d(x, t0, t1):
    """Frame windows for padded_stft frame indices [t0, t1), shape [tile, WIN]."""
    tile = t1 - t0
    starts0 = t0 * HOP - WIN
    starts1 = (t1 - 1) * HOP
    span = (tile - 1) * HOP + WIN
    buf = np.zeros(span, dtype=np.float32)
    a_lo = max(0, starts0)
    a_hi = min(len(x), starts1)
    if a_hi > a_lo:
        dst = a_lo - starts0
        buf[dst:dst + (a_hi - a_lo)] = x[a_lo:a_hi]
    return np.lib.stride_tricks.sliding_window_view(buf, WIN)[::HOP]


def stft_tile_1d(x, t0, t1):
    frames = frame_block_1d(x, t0, t1)
    return np.fft.rfft(frames * WIN_HANN, axis=1)[:, :F20].astype(np.complex64)


def stft_tile_stereo(audio, t0, t1):
    return (stft_tile_1d(audio[:, 0], t0, t1),
            stft_tile_1d(audio[:, 1], t0, t1))


def band_reduce(vals):
    """Reduce a length-F20 bin vector to 32 band sums."""
    out = np.zeros(NB, dtype=np.float64)
    for b, (s, e) in enumerate(BIN_SLICES):
        if e > s:
            out[b] = float(vals[s:e].sum())
    return out


def band_energy_frames(spec):
    """spec: [tile, F20] complex -> [tile, NB] float64 energy sums."""
    p = (spec.real.astype(np.float32) ** 2 + spec.imag.astype(np.float32) ** 2)
    out = np.empty((p.shape[0], NB), dtype=np.float64)
    for b, (s, e) in enumerate(BIN_SLICES):
        if e > s:
            out[:, b] = p[:, s:e].sum(axis=1, dtype=np.float64)
        else:
            out[:, b] = 0.0
    return out


def load_audio(path, seconds=None):
    return AE.decode(path, seconds=seconds)


def trim_common(ref, aac, opus):
    """Align each copy to the reference and trim to the common overlap."""
    la = AE.find_lag(ref, aac)
    lo = AE.find_lag(ref, opus)
    start = max(0, la, lo)
    end = min(len(ref), len(aac) + la, len(opus) + lo)
    if end <= start:
        raise ValueError("no common aligned overlap")
    return (np.ascontiguousarray(ref[start:end], dtype=np.float32),
            np.ascontiguousarray(aac[start - la:end - la], dtype=np.float32),
            np.ascontiguousarray(opus[start - lo:end - lo], dtype=np.float32),
            int(la), int(lo))


def optimal_scalar_gain(pa, po, cross):
    """Constrained (0..1) weight w for w*A + (1-w)*O and its error power."""
    den = pa + po - 2.0 * cross
    w = np.divide(po - cross, den, out=np.ones_like(np.asarray(pa, dtype=np.float64)),
                  where=np.asarray(den) > EPS)
    w = np.clip(w, 0.0, 1.0)
    pstar = w * w * pa + (1.0 - w) ** 2 * po + 2.0 * w * (1.0 - w) * cross
    return w, np.maximum(pstar, EPS)


def analyze_track(ref, aac, opus):
    """Compute residual-correlation accumulators for one track."""
    ref_a, aac_a, opus_a, la, lo = trim_common(ref, aac, opus)
    n = len(ref_a)
    ga = float(AE.optimal_gain(ref_a, aac_a))
    go = float(AE.optimal_gain(ref_a, opus_a))
    T = num_frames(n)
    valid = np.zeros(T, dtype=bool)
    ref_e = np.zeros((T, NB), dtype=np.float64)

    # Pass 1: reference mid-channel band energy, valid frames and spectral flux.
    mid = 0.5 * (ref_a[:, 0] + ref_a[:, 1])
    for t0 in range(0, T, TILE):
        t1 = min(T, t0 + TILE)
        frames = frame_block_1d(mid, t0, t1)
        rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
        spec = np.fft.rfft(frames * WIN_HANN, axis=1)[:, :F20].astype(np.complex64)
        e = band_energy_frames(spec)
        ref_e[t0:t1] = e
        valid[t0:t1] = rms >= 1e-3

    mx = np.max(ref_e[valid], axis=0) if valid.any() else np.ones(NB)
    mx = np.maximum(mx, 1e-30)
    loge = 10.0 * np.log10(ref_e / mx[None, :] + 1e-10)
    flux = np.full(T, np.nan, dtype=np.float64)
    for t in range(1, T):
        if valid[t] and valid[t - 1]:
            flux[t] = float(np.mean(np.maximum(0.0, loge[t] - loge[t - 1])))
    f_valid = valid & np.isfinite(flux)
    if f_valid.any():
        q75, q50 = np.percentile(flux[f_valid], [75.0, 50.0])
    else:
        q75, q50 = 0.0, 0.0
    transient = valid & f_valid & (flux >= q75)
    steady = valid & f_valid & (flux <= q50)

    acc = {k: {"pa": np.zeros(NB), "po": np.zeros(NB), "cross": np.zeros(NB)}
           for k in ("all", "transient", "steady")}
    nframes = {"all": int(valid.sum()), "transient": int(transient.sum()),
               "steady": int(steady.sum())}
    counts = {"all": 0, "transient": 0, "steady": 0}

    # Pass 2: complex residuals and energy-weighted band correlations.
    for t0 in range(0, T, TILE):
        t1 = min(T, t0 + TILE)
        masks = {"all": valid[t0:t1], "transient": transient[t0:t1],
                 "steady": steady[t0:t1]}
        if not masks["all"].any():
            continue
        sr0, sr1 = stft_tile_stereo(ref_a, t0, t1)
        sa0, sa1 = stft_tile_stereo(aac_a, t0, t1)
        so0, so1 = stft_tile_stereo(opus_a, t0, t1)
        ea0 = (ga * sa0 - sr0).astype(np.complex64)
        ea1 = (ga * sa1 - sr1).astype(np.complex64)
        eo0 = (go * so0 - sr0).astype(np.complex64)
        eo1 = (go * so1 - sr1).astype(np.complex64)
        for key, m in masks.items():
            nsel = int(m.sum())
            if nsel == 0:
                counts[key] += 0
                continue
            counts[key] += nsel
            A = np.concatenate([ea0[m], ea1[m]], axis=0)
            B = np.concatenate([eo0[m], eo1[m]], axis=0)
            pa = (np.sum(A.real * A.real, axis=0, dtype=np.float64) +
                  np.sum(A.imag * A.imag, axis=0, dtype=np.float64))
            po = (np.sum(B.real * B.real, axis=0, dtype=np.float64) +
                  np.sum(B.imag * B.imag, axis=0, dtype=np.float64))
            cr = (np.sum(A.real * B.real, axis=0, dtype=np.float64) +
                  np.sum(A.imag * B.imag, axis=0, dtype=np.float64))
            acc[key]["pa"] += band_reduce(pa)
            acc[key]["po"] += band_reduce(po)
            acc[key]["cross"] += band_reduce(cr)

    out = {
        "lags": {"aac_samples": la, "opus_samples": lo},
        "gains": {"aac": round(ga, 6), "opus": round(go, 6)},
        "n_samples": int(n),
        "n_frames_total": int(T),
        "n_frames": nframes,
        "flux_q75": float(q75),
        "flux_q50": float(q50),
        "n_transition_frames": int(f_valid.sum()),
        "sets": {},
    }
    for key in ("all", "transient", "steady"):
        pa, po, cr = acc[key]["pa"], acc[key]["po"], acc[key]["cross"]
        den = np.sqrt(pa * po)
        rho = np.full(NB, np.nan)
        ok = den > EPS
        rho[ok] = cr[ok] / den[ok]
        pa_t, po_t, cr_t = float(pa.sum()), float(po.sum()), float(cr.sum())
        den_t = math.sqrt(pa_t * po_t)
        rho_overall = cr_t / den_t if den_t > EPS else None
        w, pstar = optimal_scalar_gain(pa_t, po_t, cr_t)
        best_single = min(pa_t, po_t)
        gain = 10.0 * math.log10(best_single / pstar) if pstar > EPS and best_single > EPS else None
        wb, psb = optimal_scalar_gain(pa, po, cr)
        gain_b = np.full(NB, np.nan)
        okb = (psb > EPS) & (np.minimum(pa, po) > EPS)
        gain_b[okb] = 10.0 * np.log10(np.minimum(pa, po)[okb] / psb[okb])
        eq_gain = None
        if rho_overall is not None and rho_overall > -1.0:
            eq_gain = 3.0 - 10.0 * math.log10(1.0 + rho_overall)
        out["sets"][key] = {
            "rho_bands": [None if not np.isfinite(v) else round(float(v), 6) for v in rho],
            "rho_overall": None if rho_overall is None else round(float(rho_overall), 6),
            "fraction_bands_negative": None if not np.isfinite(rho).any() else round(float(np.mean(rho[np.isfinite(rho)] < 0)), 4),
            "power_aac_total": float(pa_t),
            "power_opus_total": float(po_t),
            "optimal_weight_aac": round(float(w), 5),
            "predicted_gain_vs_best_single_db": None if gain is None else round(float(gain), 5),
            "equal_power_gain_bound_db": None if eq_gain is None else round(float(eq_gain), 5),
            "gate_ids": {},
            "optimal_weight_bands": [round(float(v), 5) for v in wb],
            "predicted_gain_bands_db": [None if not np.isfinite(v) else round(float(v), 5) for v in gain_b],
        }
    return out


def summarize_tracks(rows, groups, bands_centers):
    """Mean/CIs over tracks; group bootstrap resamples recording groups."""
    n = len(rows)
    rho_all = np.array([r["sets"]["all"]["rho_bands"] for r in rows], dtype=np.float64)
    rho_tr = np.array([r["sets"]["transient"]["rho_bands"] for r in rows], dtype=np.float64)
    rho_st = np.array([r["sets"]["steady"]["rho_bands"] for r in rows], dtype=np.float64)
    overall = {k: np.array([r["sets"][k]["rho_overall"] for r in rows], dtype=np.float64)
               for k in ("all", "transient", "steady")}
    gain_all = np.array([r["sets"]["all"]["predicted_gain_vs_best_single_db"] for r in rows], dtype=np.float64)
    w_all = np.array([r["sets"]["all"]["optimal_weight_aac"] for r in rows], dtype=np.float64)
    gdict = {}
    for i, g in enumerate(groups):
        gdict.setdefault(g, []).append(i)
    glist = list(gdict.values())

    def boot_scalar(arr):
        ok = np.isfinite(arr)
        mean = float(np.nanmean(arr)) if ok.any() else None
        vals = []
        rng = np.random.default_rng(SEED)
        for _ in range(N_BOOT):
            pick = rng.integers(0, len(glist), len(glist))
            idx = np.concatenate([glist[j] for j in pick])
            v = arr[idx]
            v = v[np.isfinite(v)]
            if len(v):
                vals.append(float(v.mean()))
        if not vals:
            return {"mean": mean, "ci95": None}
        return {"mean": None if mean is None else round(mean, 5),
                "ci95": [round(float(np.percentile(vals, 2.5)), 5),
                         round(float(np.percentile(vals, 97.5)), 5)]}

    def boot_matrix(mat):
        # mean over finite tracks per band; bootstrap over groups
        rng = np.random.default_rng(SEED + 1)
        means = []
        for _ in range(N_BOOT):
            pick = rng.integers(0, len(glist), len(glist))
            idx = np.concatenate([glist[j] for j in pick])
            with np.errstate(invalid="ignore"):
                means.append(np.nanmean(mat[idx], axis=0))
        M = np.array(means)
        out = []
        for b in range(mat.shape[1]):
            col = mat[:, b]
            ok = np.isfinite(col)
            if not ok.any():
                out.append({"mean": None, "ci95": None})
                continue
            vals = M[:, b]
            vals = vals[np.isfinite(vals)]
            out.append({"mean": round(float(np.nanmean(col)), 5),
                        "ci95": [round(float(np.percentile(vals, 2.5)), 5),
                                 round(float(np.percentile(vals, 97.5)), 5)]})
        return out

    diff = overall["transient"] - overall["steady"]
    neg_overall = float(np.mean(overall["all"] < 0)) if np.isfinite(overall["all"]).any() else None
    neg_bands = np.array([np.mean(rho_all[t][np.isfinite(rho_all[t])] < 0)
                          for t in range(n) if np.isfinite(rho_all[t]).any()])
    out = {
        "n_tracks": n,
        "n_groups": len(glist),
        "overall_rho": {k: boot_scalar(overall[k]) for k in ("all", "transient", "steady")},
        "transient_minus_steady_rho": boot_scalar(diff),
        "mean_band_rho_all": boot_scalar(np.nanmean(rho_all, axis=1)),
        "mean_band_rho_transient": boot_scalar(np.nanmean(rho_tr, axis=1)),
        "mean_band_rho_steady": boot_scalar(np.nanmean(rho_st, axis=1)),
        "fraction_tracks_negative_overall": None if neg_overall is None else round(neg_overall, 4),
        "mean_track_fraction_bands_negative": None if len(neg_bands) == 0 else round(float(neg_bands.mean()), 4),
        "predicted_gain_vs_best_single_db": boot_scalar(gain_all),
        "optimal_weight_aac": boot_scalar(w_all),
        "bands": [],
    }
    for b in range(NB):
        col = rho_all[:, b]
        ok = np.isfinite(col)
        row = {
            "band": b,
            "center_hz": round(float(bands_centers[b]), 1),
            "rho_all": boot_matrix(rho_all[:, b:b + 1])[0],
            "rho_transient": boot_matrix(rho_tr[:, b:b + 1])[0],
            "rho_steady": boot_matrix(rho_st[:, b:b + 1])[0],
            "fraction_tracks_negative": None if not ok.any() else round(float(np.mean(col[ok] < 0)), 4),
        }
        out["bands"].append(row)
    return out


def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        if not math.isfinite(float(obj)):
            return None
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--open-raw", required=True,
                    help="local folder with the 50 open-corpus FLACs")
    ap.add_argument("--open-cache", required=True,
                    help="local folder with aac_ff_128.m4a and opus_128.opus per open track")
    ap.add_argument("--real-dir", default=str(REPO / "experiments" / "real"))
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", default=None)
    ap.add_argument("--limit-open", type=int, default=0,
                    help="debug: limit open tracks (default: all 50)")
    ap.add_argument("--skip-real", action="store_true")
    args = ap.parse_args()
    torch_threads = int(os.environ.get("OMP_NUM_THREADS", "2"))
    try:
        import torch
        torch.set_num_threads(torch_threads)
    except Exception:
        pass
    t_start = time.time()
    manifest = json.loads((REPO / "research/open/open-corpus.json").read_text())
    open_tracks = manifest["tracks"]
    if args.limit_open:
        open_tracks = open_tracks[:args.limit_open]

    open_rows = []
    for i, t in enumerate(open_tracks):
        tid = t["id"]
        ref = load_audio(os.path.join(args.open_raw, t["filename"]), seconds=20.0)
        aac = load_audio(os.path.join(args.open_cache, tid, "aac_ff_128.m4a"), seconds=20.0)
        opus = load_audio(os.path.join(args.open_cache, tid, "opus_128.opus"), seconds=20.0)
        r = analyze_track(ref, aac, opus)
        r["id"] = tid
        r["recording_group"] = t.get("recording_group", "")
        r["batch"] = t.get("batch", "")
        open_rows.append(r)
        log("open", i + 1, "/", len(open_tracks), tid,
            "rho", r["sets"]["all"]["rho_overall"],
            "gain_pred", r["sets"]["all"]["predicted_gain_vs_best_single_db"])

    open_summary = summarize_tracks(open_rows, [r["recording_group"] for r in open_rows], BAND_CENTERS)

    real_rows = []
    real_summary = None
    if not args.skip_real:
        results = json.loads((REPO / "experiments/real/results.json").read_text())
        for i, song in enumerate(results["songs"]):
            sid = song["song"]
            rd = Path(args.real_dir) / sid
            ref = load_audio(str(rd / "reference.flac"))
            chosen = song.get("rule_chosen_files") or []
            aac_path = opus_path = None
            for rel in chosen:
                p = rd / rel
                if not p.exists():
                    p = Path(args.real_dir) / rel
                if "fmt140" in rel:
                    aac_path = str(p)
                if "fmt251" in rel:
                    opus_path = str(p)
            if aac_path is None:
                aac_path = str(rd / "copies" / f"{sid}.fmt140.m4a")
            if opus_path is None:
                opus_path = str(rd / "copies" / f"{sid}.fmt251.webm")
            aac = load_audio(aac_path)
            opus = load_audio(opus_path)
            r = analyze_track(ref, aac, opus)
            r["id"] = sid
            r["title"] = song.get("title", "")
            r["reference_caveat"] = "OrhLn2XjMa8" if sid == "OrhLn2XjMa8" else ""
            real_rows.append(r)
            log("real", i + 1, "/", len(results["songs"]), sid,
                "rho", r["sets"]["all"]["rho_overall"],
                "gain_pred", r["sets"]["all"]["predicted_gain_vs_best_single_db"])
        real_summary = summarize_tracks(real_rows, [r["id"] for r in real_rows], BAND_CENTERS)
        real_summary["note"] = "Six full platform songs; descriptive only, no confidence interval is meaningful with n=6. OrhLn2XjMa8 has a known reference decode error near 71.9 s."

    out = {
        "schema_version": 1,
        "generated": "2026-12-28",
        "scope": "Exploratory residual-correlation diagnostic for H2-H4; not a promotion test.",
        "method": {
            "residual_definition": "For each copy, align to the reference, apply the usual global scalar optimal gain, and take the STFT of (gain*copy - reference). Complex residuals are compared per bin over both stereo channels.",
            "rho_definition": "rho_b = Re sum_{ch,frames,bins in band} (E_AAC * conj(E_Opus)) / sqrt(sum |E_AAC|^2 * sum |E_Opus|^2). The track-level overall rho sums the same products over all <=20 kHz bins.",
            "stft": {"sample_rate": SR, "win": WIN, "hop": HOP, "bands": NB, "bin20": int(F20),
                     "frames": "audio_eval.padded_stft frame grid"},
            "transient_definition": "Reference mid-channel band log-energy positive flux (mean over 32 bands of max(0, logE_t - logE_{t-1}) with per-band scale set to the track maximum). Transient = top 25% of valid frames; steady = bottom 50%; frames with reference frame RMS < 1e-3 or no valid previous frame are excluded from flux splits.",
            "optimal_blend_relation": "For two residuals A (AAC) and O (Opus) with powers Pa, Po and complex correlation rho, a scalar blend w*A+(1-w)*O has error power P(w)=w^2*Pa+(1-w)^2*Po+2*w*(1-w)*rho*sqrt(Pa*Po). The constrained minimiser is w* = clip((Po-rho*sqrt(Pa*Po))/(Pa+Po-2*rho*sqrt(Pa*Po)), 0, 1). The predicted gain vs the better single copy is 10*log10(min(Pa,Po)/P(w*)). For equal powers, P(1/2)=P*(1+rho)/2 and the gain is 3 - 10*log10(1+rho) dB (3 dB at rho=0).",
            "bootstrap": f"{N_BOOT} recording-group percentile resamples, seed {SEED}, 95% interval; open set only.",
        },
        "open_set": {
            "n_tracks": len(open_rows),
            "n_groups": len(set(r["recording_group"] for r in open_rows)),
            "tracks": clean(open_rows),
            "summary": clean(open_summary),
        },
        "real_songs": {
            "n_tracks": len(real_rows),
            "tracks": clean(real_rows),
            "summary": clean(real_summary) if real_summary else None,
        },
        "runtime_seconds": round(time.time() - t_start, 1),
    }
    out = clean(out)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    log("wrote", args.out_json, "runtime", out["runtime_seconds"])


if __name__ == "__main__":
    main()
