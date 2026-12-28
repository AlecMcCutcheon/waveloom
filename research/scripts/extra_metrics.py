#!/usr/bin/env python3
"""Extra objective metrics for the frozen rule and raw copies.

Evaluates SI-SDR, transient vs steady frame SNR, stereo preservation and
peak/clipping metrics on the six real songs and the 50 open-license clips.
Validation and baseline fusion use the existing audio_eval.py helpers.

Usage:
  python research/scripts/extra_metrics.py \
    --open-raw /path/to/open-flac-dir \
    --open-cache /path/to/open-encoded-cache \
    --out research/experiments/extra-metrics-results.json

This is a measurement study only; no audio, weights or local paths are written.
"""
from __future__ import annotations

import argparse
import gc
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "research" / "models" / "rulenet"))
import audio_eval as AE  # noqa: E402
import train_rulenet as TR  # noqa: E402

SEED = 20261228
BOOT = 2000
HOP = AE.HOP
WIN = AE.WIN
BIN20 = AE.BIN20
FLOOR = AE.FLOOR
METHODS = ("rule", "raw_aac", "raw_opus")

QUALITY_METRICS = {
    "snr_db": True,               # True = higher is better
    "lsd_ew20_db": False,
    "si_sdr_lr_db": True,
    "si_sdr_mid_db": True,
    "transient_snr_db": True,
    "steady_snr_db": True,
    "lr_corr_abs_err": False,
    "sm_ratio_abs_err_db": False,
}
PEAK_METRICS = (
    "sample_peak_dbfs",
    "true_peak_dbfs",
    "clipped_share_gt_099",
    "guarded_peak_dbfs",
    "guarded_clipped_share_gt_099",
)


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def si_sdr_db(ref, est):
    """Scale-invariant SDR with both signals zero-mean (dB)."""
    r = np.asarray(ref, dtype=np.float64)
    e = np.asarray(est, dtype=np.float64)
    r = r - r.mean()
    e = e - e.mean()
    rr = float(np.dot(r, r))
    if rr <= 1e-20:
        return 0.0
    alpha = float(np.dot(e, r) / rr)
    target = alpha * r
    noise = e - target
    ne = float(np.dot(noise, noise))
    te = float(np.dot(target, target))
    if ne <= 1e-30:
        return 150.0
    if te <= 1e-30:
        return -150.0
    return 10.0 * math.log10(te / ne)


def pearson(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float(np.dot(a, a)) * float(np.dot(b, b)))
    if den <= 1e-20:
        return 0.0
    return float(np.dot(a, b) / den)


def stereo_metrics(ref_al, est_al):
    rl, rr = ref_al[:, 0].astype(np.float64), ref_al[:, 1].astype(np.float64)
    el, er = est_al[:, 0].astype(np.float64), est_al[:, 1].astype(np.float64)
    corr_ref = pearson(rl, rr)
    corr_out = pearson(el, er)
    mr, sr = 0.5 * (rl + rr), 0.5 * (rl - rr)
    me, se = 0.5 * (el + er), 0.5 * (el - er)
    ratio_ref = 10.0 * math.log10((float(np.dot(sr, sr)) + 1e-20) / (float(np.dot(mr, mr)) + 1e-20))
    ratio_out = 10.0 * math.log10((float(np.dot(se, se)) + 1e-20) / (float(np.dot(me, me)) + 1e-20))
    return {
        "lr_corr_ref": corr_ref,
        "lr_corr_out": corr_out,
        "lr_corr_abs_err": abs(corr_out - corr_ref),
        "sm_ratio_ref_db": ratio_ref,
        "sm_ratio_out_db": ratio_out,
        "sm_ratio_err_db": ratio_out - ratio_ref,
        "sm_ratio_abs_err_db": abs(ratio_out - ratio_ref),
    }


def true_peak_linear(x):
    """Mirror of src/metrics.rs true_peak_dbfs: 4x Lanczos-8 at 0.25/0.5/0.75."""
    y = x.astype(np.float64)
    frames = y.shape[0]
    sample_peak = float(np.max(np.abs(y))) if y.size else 0.0
    if sample_peak <= 1e-9:
        return 0.0
    threshold = 0.7 * sample_peak
    peak = sample_peak
    for ch in range(y.shape[1]):
        idx = np.nonzero(np.abs(y[:, ch]) >= threshold)[0]
        if idx.size == 0:
            continue
        for off in (0.25, 0.5, 0.75):
            acc = np.zeros(idx.size, dtype=np.float64)
            for k in range(-7, 9):
                xx = off - float(k)
                px = math.pi * xx
                sinc = 1.0 if abs(xx) < 1e-9 else math.sin(px) / px
                lx = px / 8.0
                window = 1.0 if abs(lx) < 1e-12 else math.sin(lx) / lx
                nidx = idx + k
                valid = (nidx >= 0) & (nidx < frames)
                xk = np.zeros(idx.size, dtype=np.float64)
                xk[valid] = y[nidx[valid], ch]
                acc += xk * (sinc * window)
            if acc.size:
                m = float(np.max(np.abs(acc)))
                if m > peak:
                    peak = m
    return peak


def peak_metrics(est_al):
    """Peak fields on the aligned estimate before optimal gain."""
    peak_lin = float(np.max(np.abs(est_al))) if est_al.size else 0.0
    peak_db = 20.0 * math.log10(peak_lin) if peak_lin > 1e-9 else -180.0
    tp_lin = true_peak_linear(est_al)
    tp_db = 20.0 * math.log10(tp_lin) if tp_lin > 1e-9 else -180.0
    clip = float(np.mean(np.abs(est_al) > 0.99)) if est_al.size else 0.0
    guard = peak_lin > 0.99
    if guard:
        scaled = est_al * (0.98 / peak_lin)
        g_peak_db = 20.0 * math.log10(0.98)
        g_clip = float(np.mean(np.abs(scaled) > 0.99))
    else:
        g_peak_db = peak_db
        g_clip = clip
    return {
        "sample_peak_dbfs": peak_db,
        "true_peak_dbfs": tp_db,
        "clipped_share_gt_099": clip,
        "guard_applied": bool(guard),
        "guarded_peak_dbfs": g_peak_db,
        "guarded_clipped_share_gt_099": g_clip,
    }


def frame_energies(x, starts, chunk=512):
    w = AE.WIN_HANN.astype(np.float64)
    out = np.empty(len(starts), dtype=np.float64)
    offs = np.arange(WIN, dtype=np.int64)
    for i in range(0, len(starts), chunk):
        ss = starts[i:i + chunk]
        idx = ss[:, None] + offs[None, :]
        fr = x[idx].astype(np.float64) * w[None, :]
        out[i:i + len(ss)] = np.sum(fr * fr, axis=1)
    return out


def transient_metrics(ref_al, est_al, gain):
    """Transient vs steady frame SNR from reference mid-frame energy rise.

    Complete Hann frames at hop 512; flux_t = max(0, log E_t - log E_{t-1}).
    Transient frames are the top 20% of flux; steady frames are the bottom 50%
    (disjoint by sorted order). Frame SNR uses STFT bins 1..20 kHz-1 after the
    single global optimal gain.
    """
    n = len(ref_al)
    if n < WIN:
        return {"transient_snr_db": 0.0, "steady_snr_db": 0.0,
                "transient_frame_frac": 0.0, "steady_frame_frac": 0.0}
    ref_mid = 0.5 * (ref_al[:, 0].astype(np.float32) + ref_al[:, 1].astype(np.float32))
    est_mid = (0.5 * (est_al[:, 0].astype(np.float64) + est_al[:, 1].astype(np.float64)) * gain).astype(np.float32)
    starts = np.arange(0, n - WIN + 1, HOP, dtype=np.int64)
    eng = frame_energies(ref_mid, starts)
    n_tr = len(starts) - 1
    if n_tr < 2:
        return {"transient_snr_db": 0.0, "steady_snr_db": 0.0,
                "transient_frame_frac": 0.0, "steady_frame_frac": 0.0}
    log_e = np.log(eng + 1e-20)
    flux = np.maximum(0.0, log_e[1:] - log_e[:-1])
    n_t = max(1, int(round(0.20 * n_tr)))
    n_s = max(1, int(round(0.50 * n_tr)))
    if n_t + n_s > n_tr:
        n_s = max(1, n_tr - n_t)
    order = np.argsort(flux, kind="stable")
    # frame index t (in starts) is 1 + position in flux
    trans_starts = starts[1 + order[-n_t:]]
    steady_starts = starts[1 + order[:n_s]]

    def selected_snr(sel_starts):
        re = 0.0
        ee = 0.0
        offs = np.arange(WIN, dtype=np.int64)
        w = AE.WIN_HANN.astype(np.float32)
        for i in range(0, len(sel_starts), 512):
            ss = sel_starts[i:i + 512]
            idx = ss[:, None] + offs[None, :]
            rf = (ref_mid[idx] * w[None, :]).astype(np.float32)
            ef = (est_mid[idx] * w[None, :]).astype(np.float32)
            RS = np.fft.rfft(rf, axis=1)[:, 1:BIN20].astype(np.complex128)
            ES = np.fft.rfft(ef, axis=1)[:, 1:BIN20].astype(np.complex128)
            re += float(np.sum(np.abs(RS) ** 2))
            de = np.abs(RS - ES)
            ee += float(np.sum(de ** 2))
        if ee <= 1e-30:
            return 150.0
        if re <= 1e-30:
            return -150.0
        return 10.0 * math.log10(re / ee)

    return {
        "transient_snr_db": selected_snr(trans_starts),
        "steady_snr_db": selected_snr(steady_starts),
        "transient_frame_frac": n_t / float(n_tr),
        "steady_frame_frac": n_s / float(n_tr),
    }


def align_gain(ref_full, out):
    """Same alignment and gain policy as audio_eval.TrackData.evaluate_spec."""
    lag = AE.find_lag(ref_full, out)
    start = max(lag, 0)
    end = min(len(ref_full), len(out) + lag)
    ref_al = ref_full[start:end]
    est_al = out[start - lag:end - lag]
    g = AE.optimal_gain(ref_al, est_al)
    return ref_al, est_al, float(g), int(lag)


def extra_for_output(ref_full, out, base_snr, base_lsd):
    ref_al, est_al, g, lag = align_gain(ref_full, out)
    ref64 = ref_al.astype(np.float64)
    est64 = est_al.astype(np.float64)
    est_g = est64 * g
    row = {
        "snr_db": base_snr,
        "lsd_ew20_db": base_lsd,
        "si_sdr_lr_db": 0.5 * (si_sdr_db(ref64[:, 0], est64[:, 0]) + si_sdr_db(ref64[:, 1], est64[:, 1])),
        "si_sdr_mid_db": si_sdr_db(0.5 * (ref64[:, 0] + ref64[:, 1]), 0.5 * (est64[:, 0] + est64[:, 1])),
    }
    row.update(transient_metrics(ref_al, est_al, g))
    row.update(stereo_metrics(ref_al, est_g))
    row.update(peak_metrics(est_al))
    return row, lag


def group_bootstrap_ci(values, groups, seed=SEED, B=BOOT):
    uniq = sorted(set(groups))
    idx_by_group = [np.array([i for i, x in enumerate(groups) if x == g], dtype=np.int64) for g in uniq]
    if not idx_by_group:
        return [None, None]
    rng = np.random.default_rng(seed)
    vals = np.empty(B, dtype=np.float64)
    for b in range(B):
        pick = rng.integers(0, len(idx_by_group), len(idx_by_group))
        sub = np.concatenate([idx_by_group[i] for i in pick])
        vals[b] = float(np.mean(values[sub]))
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def summarize_set(rows, is_open):
    groups = [r["recording_group"] for r in rows] if is_open else None
    methods = {}
    for m in METHODS:
        mm = {}
        mci = {}
        for metric in list(QUALITY_METRICS.keys()) + list(PEAK_METRICS):
            arr = np.array([r["methods"][m][metric] for r in rows], dtype=np.float64)
            mm[metric] = float(np.mean(arr))
            if is_open:
                mci[metric] = group_bootstrap_ci(arr, groups)
        methods[m] = {"means": mm, "ci95_group": mci if is_open else None}

    comps = {}
    for raw in ("raw_aac", "raw_opus"):
        metrics_out = {}
        for metric, higher_better in QUALITY_METRICS.items():
            deltas = np.array([r["methods"]["rule"][metric] - r["methods"][raw][metric] for r in rows], dtype=np.float64)
            wins = int(np.sum(deltas > 0)) if higher_better else int(np.sum(deltas < 0))
            worst_idx = int(np.argmin(deltas)) if higher_better else int(np.argmax(deltas))
            d = {
                "mean_delta_rule_minus_raw": float(np.mean(deltas)),
                "median_delta_rule_minus_raw": float(np.median(deltas)),
                "wins": wins,
                "n": len(rows),
                "worst_delta": float(deltas[worst_idx]),
                "worst_track_id": rows[worst_idx]["track_id"],
                "higher_is_better": bool(higher_better),
            }
            if is_open:
                d["ci95_group"] = group_bootstrap_ci(deltas, groups)
            metrics_out[metric] = d
        snr_lsd_wins = int(sum(1 for r in rows
                               if r["methods"]["rule"]["snr_db"] > r["methods"][raw]["snr_db"]
                               and r["methods"]["rule"]["lsd_ew20_db"] < r["methods"][raw]["lsd_ew20_db"]))
        si_lsd_wins = int(sum(1 for r in rows
                              if r["methods"]["rule"]["si_sdr_lr_db"] > r["methods"][raw]["si_sdr_lr_db"]
                              and r["methods"]["rule"]["lsd_ew20_db"] < r["methods"][raw]["lsd_ew20_db"]))
        comps[f"rule_vs_{raw}"] = {
            "metrics": metrics_out,
            "both_snr_lsd_wins": snr_lsd_wins,
            "both_si_sdr_lsd_wins": si_lsd_wins,
        }
    peaks = {}
    for metric in list(PEAK_METRICS) + ["guard_applied"]:
        peaks[metric] = {}
        for m in METHODS:
            if metric == "guard_applied":
                peaks[metric][m] = float(np.mean([1.0 if r["methods"][m][metric] else 0.0 for r in rows]))
            else:
                arr = np.array([r["methods"][m][metric] for r in rows], dtype=np.float64)
                peaks[metric][m] = {"mean": float(np.mean(arr)), "max": float(np.max(arr)), "min": float(np.min(arr))}
    return {
        "n": len(rows),
        "n_groups": len(set(groups)) if is_open else None,
        "method_means": methods,
        "comparisons": comps,
        "peak_summary": peaks,
    }


def metric_mean_diff(a, b):
    return float(np.max(np.abs(np.asarray(a, np.float64) - np.asarray(b, np.float64))))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--open-raw", required=True, help="Local open-corpus FLAC directory")
    ap.add_argument("--open-cache", required=True, help="Local encoded open-clip cache")
    ap.add_argument("--out", default=str(REPO / "research" / "experiments" / "extra-metrics-results.json"))
    ap.add_argument("--limit-real", type=int, default=0, help="Debug limit (0 = all)")
    ap.add_argument("--limit-open", type=int, default=0, help="Debug limit (0 = all)")
    args = ap.parse_args()
    if hasattr(TR, "torch"):
        try:
            TR.torch.set_num_threads(min(4, os.cpu_count() or 4))
        except Exception:
            pass
    TR.configure_paths(args.open_raw, args.open_cache)

    real_res = json.load(open(REPO / "experiments" / "real" / "results.json"))
    open_res = json.load(open(REPO / "research" / "experiments" / "open-set-results.json"))
    open_manifest = json.load(open(REPO / "research" / "open" / "open-corpus.json"))["tracks"]
    tracked_real = {s["song"]: s for s in real_res["songs"]}
    tracked_open = {t["track_id"]: t for t in open_res["tracks"]}
    real_ids = [s["song"] for s in real_res["songs"]]
    if args.limit_real:
        real_ids = real_ids[:args.limit_real]
    open_tracks = open_manifest[:args.limit_open] if args.limit_open else open_manifest

    t0 = time.time()
    all_rows = {"real_songs": [], "open_50": []}
    tracked_stack = {"real": track_stack_init(), "open": track_stack_init()}

    # ---- six real songs (full)
    for i, tid in enumerate(real_ids):
        ref, aac, opus = TR.real_track(tid)
        td = AE.TrackData(tid, ref, aac, opus, {"group": tid})
        nb = td.sp1.shape[2]
        ones = np.ones(nb, np.float32)
        spec_rule = AE.fuse_spectral_weighted(td.sp1, td.sp2, ones, ones)
        base_rule = td.evaluate_spec(spec_rule)
        base_aac = td.evaluate_spec(td.sp1)
        base_opus = td.evaluate_spec(td.sp2)
        outs = {
            "rule": np.stack([td.istft(spec_rule[0]), td.istft(spec_rule[1])], axis=1),
            "raw_aac": np.stack([td.istft(td.sp1[0]), td.istft(td.sp1[1])], axis=1),
            "raw_opus": np.stack([td.istft(td.sp2[0]), td.istft(td.sp2[1])], axis=1),
        }
        bases = {"rule": base_rule, "raw_aac": base_aac, "raw_opus": base_opus}
        mrow = {}
        lags = {}
        for m in METHODS:
            mrow[m], lags[m] = extra_for_output(td.ref_full, outs[m], bases[m][0], bases[m][1])
        row = {"track_id": tid, "recording_group": tid, "methods": mrow, "lags": lags}
        all_rows["real_songs"].append(row)
        tracked_stack["real"] = track_stack_push(tracked_stack["real"], tid, tracked_real[tid], mrow)
        log("real", i + 1, "/", len(real_ids), tid, "dSNR vs aac",
            round(mrow["rule"]["snr_db"] - mrow["raw_aac"]["snr_db"], 3),
            "base check", round(mrow["rule"]["snr_db"], 6), round(mrow["rule"]["lsd_ew20_db"], 6))
        del td, ref, aac, opus, spec_rule, outs
        gc.collect()

    # ---- 50 open clips (first 20 s)
    for i, t in enumerate(open_tracks):
        tid = t["id"]
        ref, aac, opus = TR.open_track(t, 20.0)
        meta = tracked_open.get(tid, {})
        group = meta.get("recording_group", t.get("recording_group", tid))
        batch = meta.get("batch", t.get("batch"))
        td = AE.TrackData(tid, ref, aac, opus, {"group": group, "batch": batch})
        nb = td.sp1.shape[2]
        ones = np.ones(nb, np.float32)
        spec_rule = AE.fuse_spectral_weighted(td.sp1, td.sp2, ones, ones)
        base_rule = td.evaluate_spec(spec_rule)
        base_aac = td.evaluate_spec(td.sp1)
        base_opus = td.evaluate_spec(td.sp2)
        outs = {
            "rule": np.stack([td.istft(spec_rule[0]), td.istft(spec_rule[1])], axis=1),
            "raw_aac": np.stack([td.istft(td.sp1[0]), td.istft(td.sp1[1])], axis=1),
            "raw_opus": np.stack([td.istft(td.sp2[0]), td.istft(td.sp2[1])], axis=1),
        }
        bases = {"rule": base_rule, "raw_aac": base_aac, "raw_opus": base_opus}
        mrow = {}
        lags = {}
        for m in METHODS:
            mrow[m], lags[m] = extra_for_output(td.ref_full, outs[m], bases[m][0], bases[m][1])
        row = {"track_id": tid, "recording_group": group, "batch": batch, "methods": mrow, "lags": lags}
        all_rows["open_50"].append(row)
        tracked_stack["open"] = track_stack_push(tracked_stack["open"], tid, meta, mrow)
        if (i + 1) % 10 == 0:
            log("open", i + 1, "/", len(open_tracks), "elapsed", round(time.time() - t0, 1))
        del td, ref, aac, opus, spec_rule, outs
        gc.collect()

    validation = {
        "real_rule_vs_tracked": compare_block(tracked_stack["real"], metric="rule", set_name="real"),
        "real_raw_vs_tracked": compare_raw_block(tracked_stack["real"], set_name="real"),
        "open_rule_vs_tracked": compare_block(tracked_stack["open"], metric="rule", set_name="open"),
        "open_raw_vs_tracked": compare_raw_block(tracked_stack["open"], set_name="open"),
        "tracked_means": {
            "real_rule_snr_db": 20.295335,
            "real_rule_lsd_ew20_db": 0.564510,
            "open_aac_ff_opus_rule_snr_db": 26.9555,
            "open_aac_ff_opus_rule_lsd_ew20_db": 0.2678,
        },
    }
    out = {
        "schema_version": 1,
        "generated": "2026-12-28",
        "study": "extra-objective-metrics",
        "exploratory": True,
        "promoted": False,
        "note": "Extra objective metrics for the frozen rule against raw AAC and raw Opus. Measurement study only; not a listening test and not a promotion result.",
        "definitions": {
            "alignment_and_gain": "audio_eval.TrackData: copies aligned to each other, output aligned to the full reference with audio_eval.find_lag; one global scalar optimal_gain per method for error-based metrics; SNR/EW-LSD match audio_eval.evaluate_spec.",
            "si_sdr": "Scale-invariant SDR: zero-mean reference s and estimate e; target = (<e,s>/<s,s>) s; 10*log10(||target||^2 / ||e-target||^2). Primary si_sdr_lr_db is the mean of left and right channel dB values; si_sdr_mid_db uses mid=(L+R)/2. Scale-invariant, so no gain match is applied.",
            "transient": "Reference mid-channel Hann frames (2048, hop 512, complete frames). Frame energy E_t; flux_t = max(0, log E_t - log E_{t-1}). Transient frames = top 20% by flux; steady frames = bottom 50%, disjoint by sorted order. transient_snr_db / steady_snr_db sum |STFT|^2 and |error|^2 over bins 1..20 kHz-1 for those frames after the global optimal gain.",
            "stereo": "lr_corr_ref and lr_corr_out are Pearson correlations between left and right channels of aligned reference and gain-matched output; lr_corr_abs_err = |out - ref|. Side/mid ratio is 10*log10(E_side/E_mid) with mid=(L+R)/2 and side=(L-R)/2; sm_ratio_abs_err_db = |out_ratio - ref_ratio|.",
            "peaks": "Peak fields use the aligned estimate before optimal gain and before the production guard. sample_peak_dbfs = 20*log10(max|sample|); true_peak_dbfs mirrors src/metrics.rs 4x Lanczos-8 interpolation at offsets 0.25/0.5/0.75 for samples >= 70% of sample peak. clipped_share_gt_099 = share of samples with |x| > 0.99. guarded_* applies the production guard (peak > 0.99 -> scale to 0.98).",
            "comparisons": "Deltas are rule minus raw copy. For higher-is-better metrics a positive delta is better; for lower-is-better metrics (EW-LSD, correlation/ratio abs errors) a negative delta is better. Wins use that direction. Peak metrics are descriptive, not quality wins.",
        },
        "validation": validation,
        "sets": {
            "real_songs": {
                "summary": summarize_set(all_rows["real_songs"], is_open=False),
                "rows": all_rows["real_songs"],
            },
            "open_50": {
                "summary": summarize_set(all_rows["open_50"], is_open=True),
                "rows": all_rows["open_50"],
            },
        },
        "runtime_seconds": round(time.time() - t0, 1),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    log("wrote", args.out, "runtime_s", round(time.time() - t0, 1))


def track_stack_init():
    return {"ids": [], "rule": [], "aac": [], "opus": []}


def track_stack_push(stack, tid, tracked, mrow):
    stack["ids"].append(tid)
    stack["rule"].append(mrow["rule"])
    stack["aac"].append(mrow["raw_aac"])
    stack["opus"].append(mrow["raw_opus"])
    stack.setdefault("tracked", []).append(tracked)
    return stack


def _diff_pair(ours, theirs, key_ours, key_theirs):
    a = [r[key_ours] for r in ours]
    b = []
    for t in theirs:
        b.append(t[key_theirs])
    return metric_mean_diff(a, b)


def compare_block(stack, metric, set_name):
    if not stack["ids"]:
        return {"n": 0}
    ours = stack[metric]
    theirs = stack["tracked"]
    out = {"n": len(ours)}
    if set_name == "real":
        keys = {
            "snr_db": "snr_db", "lsd_ew20_db": "lsd_ew20_db",
            "sample_peak_dbfs": "peak_dbfs", "true_peak_dbfs": "true_peak_dbfs",
            "clipped_share_gt_099": "clipped_share_gt_099",
        }
        vals = {}
        for ok, tk in keys.items():
            a = [r[ok] for r in ours]
            b = []
            for t in theirs:
                if "fusions" in t and metric == "rule":
                    f = [x for x in t["fusions"] if x["base_name"] == "rule_spectral_weighted"][0]
                    b.append(f["metrics"].get(tk) if tk != "snr_db" else f["snr_db"])
                    if tk == "lsd_ew20_db":
                        b[-1] = f["lsd_ew20_db"]
                else:
                    c = [x for x in t["copies"] if x["format_id"] == "140" and metric == "raw_aac"]
                    if not c:
                        c = [x for x in t["copies"] if x["format_id"] == "251" and metric == "raw_opus"]
                    m = c[0]["metrics"]
                    if tk == "snr_db":
                        b.append(m.get("snr_gain_db"))
                    else:
                        b.append(m.get(tk))
            out[f"mean_{ok}_recomputed"] = float(np.mean(a))
            out[f"mean_{ok}_tracked"] = float(np.mean([x for x in b if x is not None]))
            out[f"max_abs_{ok}_diff"] = metric_mean_diff(a, b)
    else:
        keys = {
            "snr_db": "snr_db", "lsd_ew20_db": "lsd_ew20_db",
            "sample_peak_dbfs": "peak_dbfs", "true_peak_dbfs": "true_peak_dbfs",
            "clipped_share_gt_099": "clipped_share_gt_099",
        }
        vals = {}
        for ok, tk in keys.items():
            a = [r[ok] for r in ours]
            b = []
            for t in theirs:
                if metric == "rule":
                    m = t["rules"]["rule_aac_ff_opus_128"]["methods"]["spectral-weighted"]
                elif metric == "raw_aac":
                    m = t["variants"]["aac_ff_128"]
                else:
                    m = t["variants"]["opus_128"]
                b.append(m.get(tk))
            out[f"mean_{ok}_recomputed"] = float(np.mean(a))
            out[f"mean_{ok}_tracked"] = float(np.mean([x for x in b if x is not None]))
            out[f"max_abs_{ok}_diff"] = metric_mean_diff(a, b)
    return out


def compare_raw_block(stack, set_name):
    return {
        "raw_aac": compare_block({"ids": stack["ids"], "tracked": stack["tracked"],
                                  "raw_aac": stack["aac"]}, metric="raw_aac", set_name=set_name),
        "raw_opus": compare_block({"ids": stack["ids"], "tracked": stack["tracked"],
                                   "raw_opus": stack["opus"]}, metric="raw_opus", set_name=set_name),
    }


if __name__ == "__main__":
    main()
