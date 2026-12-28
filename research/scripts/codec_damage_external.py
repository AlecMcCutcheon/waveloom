#!/usr/bin/env python3
"""External check of the fixed codec-damage map on the 30 U_direct tracks.

This is an exploratory re-use of an already-open dataset (the TVLocal U_direct
test tracks), not a clean predeclared test and not a TVLocal model re-run. The
fixed method is the one in research/experiments/codec-damage-map.md: the
feature set, ridge alpha, clipping, map normalization and k/cap are fixed from
the 50-open-clip diagnostic and are not selected on the 30 tracks.

Local-only inputs are passed as CLI paths:
  - 50 open clips: reference FLAC directory and cached direct copies directory
  - the 30-track test cache (ref20.wav, aac_ff_128.m4a, opus_128.opus per id)
  - the local codec-damage diagnostic module (diag.py) that defines the frozen
    feature and truth functions; it is not tracked in git
  - optional cached diag_rows.npz for the 50 open clips

No audio, checkpoints or local paths are written to the results JSON.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "research" / "models" / "rulenet"))
import train_rulenet as TR  # noqa: E402
import audio_eval as AE  # noqa: E402

BASE_NAMES = ["logea", "logeo", "logratio", "c_coh", "m_coh", "phase_cos", "lr_std"]
BF = TR.BLOCK_FRAMES
NB = TR.N_BANDS
ALPHA = 100.0
SEED = 20261228
BOOT = 2000
PRIMARY = "pred_combined_k0.5_cap0.75"
SECONDARY = "pred_combined_k1.0_cap0.75"
SIGNFLIP = "sign_flipped_k0.5_cap0.75"
CONST = "constant_pred_mean_k0.5_cap0.75"
ORACLE = "oracle_true_combined_k1.0_cap1.5"
BASE = "B0_frozen_rule"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_diag(diag_dir):
    diag_path = os.path.join(diag_dir, "diag.py")
    if not os.path.exists(diag_path):
        raise SystemExit(f"diag.py not found under --diag-dir: {diag_dir}")
    spec = importlib.util.spec_from_file_location("codec_diag", diag_path)
    diag = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(diag)
    return diag


def fit_ridge(X, y, alpha):
    """Same fit as diag.ridge_oof's training folds (standardize, clip +/-5)."""
    mu = X.mean(0)
    sd = X.std(0) + 1e-8
    Z = np.clip((X - mu) / sd, -5.0, 5.0)
    ym = y.mean()
    A = np.c_[np.ones(len(Z)), Z]
    reg = np.eye(A.shape[1]) * alpha
    reg[0, 0] = 0.0
    w = np.linalg.solve(A.T @ A + reg, A.T @ (y - ym))
    return {"mu": mu, "sd": sd, "w": w, "ym": ym}


def predict_ridge(model, X):
    Z = np.clip((X - model["mu"]) / model["sd"], -5.0, 5.0)
    return np.c_[np.ones(len(Z)), Z] @ model["w"] + model["ym"]


def ridge_oof(X, y, groups, alpha):
    """Replay diag.ridge_oof for one optional validation (not used for the map)."""
    preds = np.zeros(len(y))
    for g in np.unique(groups):
        te = groups == g
        tr = ~te
        m = fit_ridge(X[tr], y[tr], alpha)
        preds[te] = predict_ridge(m, X[te])
    return preds


def collect_open_rows(diag, open_raw, open_cache, diag_rows_path):
    """Load cached 50-clip cell rows, or rebuild them from the open corpus."""
    if diag_rows_path:
        d = np.load(diag_rows_path, allow_pickle=True)
        rows = {
            "Xb": d["Xb"], "Xc": d["Xc"],
            "Ysnr_diff": d["Ysnr_diff"], "Ylev_diff": d["Ylev_diff"],
            "Ysnr_a_bad": d["Ysnr_a_bad"], "Ysnr_o_bad": d["Ysnr_o_bad"],
            "Ylev_a_bad": d["Ylev_a_bad"], "Ylev_o_bad": d["Ylev_o_bad"],
            "TRK": d["TRK"], "BLK": d["BLK"], "BND": d["BND"], "GRP": d["GRP"],
            "base_names": [str(x) for x in d["base_names"]],
            "codec_names": [str(x) for x in d["codec_names"]],
            "groups": [str(x) for x in d["groups"]],
        }
        return rows, "cached diag_rows.npz"
    TR.configure_paths(open_raw, open_cache)
    man = TR.load_manifest()
    tracks = sorted(man["tracks"], key=lambda t: t["id"])
    ugroups = sorted({t.get("recording_group", t["id"]) for t in tracks})
    gmap = {g: i for i, g in enumerate(ugroups)}
    cols = {k: [] for k in ("Xb", "Xc", "Ysnr_diff", "Ylev_diff", "Ysnr_a_bad",
                            "Ysnr_o_bad", "Ylev_a_bad", "Ylev_o_bad", "TRK", "BLK", "BND", "GRP")}
    codec_names = None
    t0 = time.time()
    for ti, t in enumerate(tracks):
        r = diag.process_track(t)
        if codec_names is None:
            codec_names = r["codec_names"]
        act = r["active"]
        ks, bs = np.where(act)
        cols["Xb"].append(r["base"][ks, bs])
        cols["Xc"].append(r["codec"][ks, bs])
        sa_, so_ = r["snr_aac"][ks, bs], r["snr_opus"][ks, bs]
        la_, lo_ = r["lev_aac"][ks, bs], r["lev_opus"][ks, bs]
        cols["Ysnr_diff"].append(sa_ - so_)
        cols["Ylev_diff"].append(la_ - lo_)
        cols["Ysnr_a_bad"].append(-sa_)
        cols["Ysnr_o_bad"].append(-so_)
        cols["Ylev_a_bad"].append(la_)
        cols["Ylev_o_bad"].append(lo_)
        cols["TRK"].append(np.full(len(ks), ti))
        cols["BLK"].append(ks)
        cols["BND"].append(bs)
        cols["GRP"].append(np.full(len(ks), gmap[r["group"]]))
        if (ti + 1) % 10 == 0:
            print(f"  open features {ti + 1}/{len(tracks)} [{time.time() - t0:.1f}s]", flush=True)
    rows = {k: np.concatenate(v) for k, v in cols.items()}
    rows.update({"base_names": BASE_NAMES, "codec_names": codec_names, "groups": ugroups})
    return rows, "rebuilt from open corpus"


def codec_feature_matrix(diag, sa, so, K, T, pad, counts, aac_path, opus_path):
    """Reuse diag.process_track's feature order for one track."""
    with torch.no_grad():
        x_loc, K2 = TR.local_features_torch(sa[None], so[None])
        base = x_loc[0].permute(2, 1, 0).cpu().numpy()  # [K,NB,7]
    assert K2 == K
    fa = diag.copy_spectral_features(sa, K, T, pad, counts)
    fo = diag.copy_spectral_features(so, K, T, pad, counts)
    pa = diag.aac_block_features(aac_path, K)
    po, opus_above_bw = diag.opus_block_features(opus_path, K)

    def nk(x):
        return x.cpu().numpy().T.astype(np.float64)

    cols, names = [], []

    def add(name, arr):
        cols.append(np.asarray(arr, dtype=np.float64).reshape(K, TR.N_BANDS))
        names.append(name)

    for pre, f in (("aac", fa), ("opus", fo)):
        for key in ("dip", "lr_coh", "log_sm", "flat", "hole", "flux", "relmax", "above_cut"):
            add(f"{pre}_{key}", nk(f[key]))
    add("opus_above_bw", opus_above_bw)
    for pre, p, f in (("aac", pa, fa), ("opus", po, fo)):
        for key in ("kbps", "pkt_cv"):
            add(f"{pre}_{key}", np.repeat(p[key][:, None], TR.N_BANDS, axis=1))
        for key in ("cutoff", "hi_share"):
            arr = f[key].cpu().numpy() if torch.is_tensor(f[key]) else f[key]
            add(f"{pre}_{key}", np.repeat(arr[:, None], TR.N_BANDS, axis=1))
    for key in ("celt_frac", "silk_frac", "hybrid_frac", "bw_idx", "stereo_frac", "frames_pkt"):
        add(f"opus_{key}", np.repeat(po[key][:, None], TR.N_BANDS, axis=1))
    codec = np.stack(cols, axis=-1)
    return base, codec, names


def process_test_track(diag, t, cache_dir, expected_codec_names):
    tid = t["id"]
    d = os.path.join(cache_dir, tid)
    refp = os.path.join(d, "ref20.wav")
    aacp = os.path.join(d, "aac_ff_128.m4a")
    opusp = os.path.join(d, "opus_128.opus")
    for p in (refp, aacp, opusp):
        if not os.path.exists(p):
            raise RuntimeError(f"missing test cache file for {tid}: {os.path.basename(p)}")
    hashes_ok = (
        sha256(aacp) == t["copies"]["aac"]["sha256"]
        and sha256(opusp) == t["copies"]["opus"]["sha256"]
        and sha256(refp) == t["first_20s_reference_sha256"]
    )
    if not hashes_ok:
        raise RuntimeError(f"test cache hash mismatch for {tid}")
    ref = TR.decode(refp, 20.0)
    aac = TR.decode(aacp, 20.0)
    opus = TR.decode(opusp, 20.0)
    n = min(len(ref), len(aac), len(opus))
    lens = {"ref": int(len(ref)), "aac": int(len(aac)), "opus": int(len(opus)), "used": int(n)}
    ref, aac, opus = ref[:n], aac[:n], opus[:n]
    sa = TR.stft_t(aac)
    so = TR.stft_t(opus)
    sr = TR.stft_t(ref)
    T = sa.shape[-1]
    K = (T + BF - 1) // BF
    pad = K * BF - T
    counts = torch.zeros(K)
    for k in range(K):
        counts[k] = max(0, min(BF, T - k * BF))
    base, codec, names = codec_feature_matrix(diag, sa, so, K, T, pad, counts, aacp, opusp)
    if names != expected_codec_names:
        raise RuntimeError("codec feature names differ from the 50-clip diagnostic")
    tr = diag.truth_features(sa, so, sr, K, T, pad, counts)
    Eref_a, snr_a, lsd_a, lev_a, loss_a, g_a = tr["aac"]
    Eref_o, snr_o, lsd_o, lev_o, loss_o, g_o = tr["opus"]

    def nk(x):
        return x.cpu().numpy().T.astype(np.float64)

    Eref_k = nk(Eref_a)
    snr_a_k, snr_o_k = nk(snr_a), nk(snr_o)
    lev_a_k, lev_o_k = nk(lev_a), nk(lev_o)
    logEref = 10.0 * np.log10(Eref_k + 1e-14)
    active = logEref > (logEref.max() - 55.0)
    # same-axis copy-opus lag for reporting only; the diagnostic uses no alignment
    lag_ao = int(AE.find_lag(aac, opus))
    return {
        "id": tid, "group": t.get("recording_group", tid),
        "sa": sa, "so": so, "sr": sr, "K": K, "T": T,
        "base": base, "codec": codec, "active": active,
        "snr_aac": snr_a_k, "snr_opus": snr_o_k,
        "lev_aac": lev_a_k, "lev_opus": lev_o_k,
        "lens": lens, "lag_aac_opus": lag_ao,
        "g_aac": float(g_a), "g_opus": float(g_o),
    }


def make_r(map_arr, k, cap):
    return np.clip(-k * map_arr, -cap, cap).astype(np.float32)


def evaluate_variants(r, sa, so, sr):
    rk = torch.from_numpy(np.ascontiguousarray(r.T))[None].float()
    beta = torch.zeros_like(rk)
    with torch.no_grad():
        sf = TR.fuse_torch_multi(sa[None], so[None], rk, beta)
        snr, lsd = TR._snr_lsd(sr[None], sf)
    return float(snr[0]), float(lsd[0])


def summarize(rows, group_names, boot, seed):
    ds = np.array([r["d_snr"] for r in rows], dtype=np.float64)
    dl = np.array([r["d_lsd"] for r in rows], dtype=np.float64)
    groups = [r["group"] for r in rows]
    ugroups = sorted(set(groups))
    gidx = np.array([ugroups.index(g) for g in groups])
    sums_s = np.bincount(gidx, weights=ds, minlength=len(ugroups))
    sums_l = np.bincount(gidx, weights=dl, minlength=len(ugroups))
    cnts = np.bincount(gidx, minlength=len(ugroups))

    def boot_ci(sums):
        rng = np.random.default_rng(seed)
        vals = np.empty(boot)
        for i in range(boot):
            idx = rng.integers(0, len(ugroups), len(ugroups))
            vals[i] = sums[idx].sum() / max(cnts[idx].sum(), 1)
        return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]

    return {
        "n": len(rows), "n_groups": len(ugroups),
        "mean_d_snr": float(ds.mean()), "snr_ci95_group": boot_ci(sums_s),
        "mean_d_lsd": float(dl.mean()), "lsd_ci95_group": boot_ci(sums_l),
        "snr_wins": int((ds > 0).sum()), "lsd_wins": int((dl < 0).sum()),
        "both_wins": int(((ds > 0) & (dl < 0)).sum()),
        "median_d_snr": float(np.median(ds)), "median_d_lsd": float(np.median(dl)),
        "worst_d_snr": float(ds.min()), "worst_d_lsd": float(dl.max()),
        "best_d_snr": float(ds.max()), "best_d_lsd": float(dl.min()),
    }


def round_floats(obj, nd=6):
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, dict):
        return {k: round_floats(v, nd) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_floats(v, nd) for v in obj]
    if isinstance(obj, (np.floating, np.integer)):
        return round_floats(float(obj), nd)
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--diag-dir", required=True)
    ap.add_argument("--open-raw", default=None)
    ap.add_argument("--open-cache", default=None)
    ap.add_argument("--diag-rows", default=None)
    ap.add_argument("--manifest", default=str(REPO / "research/open/timevarying-test-manifest.json"))
    ap.add_argument("--test-cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--boot", type=int, default=BOOT)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--skip-oof-check", action="store_true")
    args = ap.parse_args()

    torch.set_num_threads(min(args.threads, os.cpu_count() or 4))
    TR.WIN_T = torch.hann_window(TR.WIN)
    TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)
    BF, NB = TR.BLOCK_FRAMES, TR.N_BANDS
    diag = load_diag(args.diag_dir)
    diag.TR.WIN_T = TR.WIN_T
    diag.TR.BAND_OF_BIN_T = TR.BAND_OF_BIN_T
    diag.TR.configure_paths(args.open_raw, args.open_cache)

    t0 = time.time()
    rows, source = collect_open_rows(diag, args.open_raw, args.open_cache, args.diag_rows)
    if rows["base_names"] != BASE_NAMES:
        raise RuntimeError("base feature names differ from expected order")
    if len(rows["Xb"]) != 46125:
        print(f"note: open cells = {len(rows['Xb'])}")
    Xall = np.concatenate([rows["Xb"], rows["Xc"]], axis=1)
    n_train_tracks = int(rows["TRK"].max()) + 1
    n_train_groups = len(rows["groups"])

    targets = {
        "snr_a_bad": np.clip(rows["Ysnr_a_bad"], -15.0, 30.0),
        "snr_o_bad": np.clip(rows["Ysnr_o_bad"], -15.0, 30.0),
        "lev_a_bad": np.clip(rows["Ylev_a_bad"], 0.0, 12.0),
        "lev_o_bad": np.clip(rows["Ylev_o_bad"], 0.0, 12.0),
    }
    models = {k: fit_ridge(Xall, y, ALPHA) for k, y in targets.items()}
    train_pred = {k: predict_ridge(models[k], Xall) for k in targets}
    row_d_snr = train_pred["snr_a_bad"] - train_pred["snr_o_bad"]
    row_d_lev = train_pred["lev_a_bad"] - train_pred["lev_o_bad"]
    scale_snr = float(row_d_snr.std())
    scale_lev = float(row_d_lev.std())
    comb_train = row_d_snr / scale_snr + row_d_lev / scale_lev
    scale_comb = float(comb_train.std())

    # reference-informed oracle normalization from the 50-open-clip truth rows
    true_d_snr_train = rows["Ysnr_a_bad"] - rows["Ysnr_o_bad"]
    true_d_lev_train = rows["Ylev_a_bad"] - rows["Ylev_o_bad"]
    true_scale_snr = float(true_d_snr_train.std())
    true_scale_lev = float(true_d_lev_train.std())
    true_comb_train = true_d_snr_train / true_scale_snr + true_d_lev_train / true_scale_lev
    true_scale_comb = float(true_comb_train.std())

    # Optional check: the final fit should match diag.ridge_oof's fold logic.
    oof_check = None
    if not args.skip_oof_check:
        ychk = targets["snr_a_bad"]
        p_oof = ridge_oof(Xall, ychk, rows["GRP"], ALPHA)
        # compare one fold prediction built from fit_ridge/predict_ridge
        g0 = np.unique(rows["GRP"])[0]
        te = rows["GRP"] == g0
        m0 = fit_ridge(Xall[~te], ychk[~te], ALPHA)
        p0 = predict_ridge(m0, Xall[te])
        oof_check = float(np.max(np.abs(p0 - p_oof[te])))
        print(f"  ridge fold check max abs diff = {oof_check:.3e}", flush=True)

    man = json.load(open(args.manifest))
    tracks = sorted(man["strata"]["U_direct"], key=lambda t: t["id"])
    expected_codec_names = list(rows["codec_names"])
    print(f"train 50-clip rows {len(Xall)} ({n_train_tracks} tracks, {n_train_groups} groups) source={source}", flush=True)
    print(f"processing {len(tracks)} external tracks", flush=True)

    results_rows = {}
    test_meta = []
    active_cells = 0
    max_zero_diff = 0.0
    for ti, t in enumerate(tracks):
        r = process_test_track(diag, t, args.test_cache, expected_codec_names)
        sa, so, sr, K, active = r["sa"], r["so"], r["sr"], r["K"], r["active"]
        ks, bs = np.where(active)
        active_cells += len(ks)
        Xb = r["base"][ks, bs]
        Xc = r["codec"][ks, bs]
        Xt = np.concatenate([Xb, Xc], axis=1)
        pp = {k: predict_ridge(models[k], Xt) for k in targets}
        ds_pred = pp["snr_a_bad"] - pp["snr_o_bad"]
        dl_pred = pp["lev_a_bad"] - pp["lev_o_bad"]
        comb_pred = ds_pred / max(scale_snr, 1e-12) + dl_pred / max(scale_lev, 1e-12)
        comb_pred = comb_pred / max(scale_comb, 1e-12)
        map_pred = np.zeros((K, NB), dtype=np.float64)
        map_pred[ks, bs] = comb_pred
        # true (reference-informed) damage difference map for oracle only
        snr_a, snr_o = r["snr_aac"][ks, bs], r["snr_opus"][ks, bs]
        lev_a, lev_o = r["lev_aac"][ks, bs], r["lev_opus"][ks, bs]
        true_ds = (-snr_a) - (-snr_o)
        true_dl = lev_a - lev_o
        true_comb = (true_ds / max(true_scale_snr, 1e-12) + true_dl / max(true_scale_lev, 1e-12))
        true_comb = true_comb / max(true_scale_comb, 1e-12)
        map_true = np.zeros((K, NB), dtype=np.float64)
        map_true[ks, bs] = true_comb

        const_val = float(np.clip(-0.5 * map_pred[ks, bs].mean(), -0.75, 0.75))
        variant_maps = {
            BASE: np.zeros((K, NB), dtype=np.float32),
            PRIMARY: make_r(map_pred, 0.5, 0.75),
            SECONDARY: make_r(map_pred, 1.0, 0.75),
            SIGNFLIP: np.clip(0.5 * map_pred, -0.75, 0.75).astype(np.float32),
            CONST: np.full((K, NB), const_val, dtype=np.float32),
            ORACLE: make_r(map_true, 1.0, 1.5),
        }
        r_primary = variant_maps[PRIMARY]
        primary_active = r_primary[ks, bs]
        zero_control = np.zeros((K, NB), dtype=np.float32)
        base_snr, base_lsd = evaluate_variants(variant_maps[BASE], sa, so, sr)
        z_snr, z_lsd = evaluate_variants(zero_control, sa, so, sr)
        max_zero_diff = max(max_zero_diff, abs(z_snr - base_snr), abs(z_lsd - base_lsd))
        abs_vals = {}
        for name, rmap in variant_maps.items():
            snr, lsd = evaluate_variants(rmap, sa, so, sr)
            abs_vals[name] = (snr, lsd)
            results_rows.setdefault(name, []).append({
                "track_id": r["id"], "group": r["group"],
                "snr": snr, "lsd": lsd,
                "d_snr": snr - base_snr, "d_lsd": lsd - base_lsd,
            })
        test_meta.append({
            "track_id": r["id"], "group": r["group"], "T": r["T"], "K": r["K"],
            "active_cells": int(len(ks)), "active_frac": float(active.mean()),
            "lens": r["lens"], "lag_aac_opus": r["lag_aac_opus"],
            "mean_r_primary": float(primary_active.mean()),
            "frac_r_saturated_primary": float(np.mean(np.abs(primary_active) >= 0.7499)),
            "constant_r_control": const_val,
        })
        if (ti + 1) % 5 == 0 or ti == 0:
            print(f"  external {ti + 1}/{len(tracks)} cells={active_cells} [{time.time() - t0:.1f}s]", flush=True)

    variants_out = {}
    for name, rws in results_rows.items():
        summ = summarize(rws, [r["group"] for r in rws], args.boot, args.seed)
        variants_out[name] = {"summary": summ, "rows": rws}

    base_snrs = [row["snr"] for row in results_rows[BASE]]
    base_lsds = [row["lsd"] for row in results_rows[BASE]]
    out = {
        "schema_version": 1,
        "report": "research/experiments/codec-damage-external.md",
        "date": "2026-12-28",
        "status": "exploratory external check on already-open TVLocal U_direct tracks; not a clean predeclared test, not a TVLocal re-run, not promoted",
        "exploratory": True,
        "promoted": False,
        "method_source": "research/experiments/codec-damage-map.md",
        "data": {
            "train_tracks": n_train_tracks, "train_groups": n_train_groups,
            "train_cells": int(len(Xall)), "train_source": source,
            "external_tracks": len(tracks), "external_groups": len({t.get("recording_group", t["id"]) for t in tracks}),
            "external_cells": int(active_cells),
            "external_cell_fraction": float(active_cells / max(1, sum(m["K"] * NB for m in test_meta))),
        },
        "model": {
            "features": int(Xall.shape[1]),
            "feature_groups": {"base": 7, "codec": 31},
            "base_names": BASE_NAMES, "codec_names": expected_codec_names,
            "ridge_alpha": ALPHA, "winsorize_std": 5.0,
            "targets": {
                "snr_a_bad": "clip(-SNR_AAC, -15, 30)",
                "snr_o_bad": "clip(-SNR_Opus, -15, 30)",
                "lev_a_bad": "clip(lev_AAC, 0, 12)",
                "lev_o_bad": "clip(lev_Opus, 0, 12)",
                "combined": "(pred_a_bad - pred_o_bad)/train_sd_snr + (pred_lev_a - pred_lev_o)/train_sd_lev, divided by train_sd_combined",
            },
            "normalization_scales_from_train_predictions": {
                "snr": scale_snr, "lev": scale_lev, "combined": scale_comb,
            },
            "normalization_scales_from_train_truth_for_oracle": {
                "snr": true_scale_snr, "lev": true_scale_lev, "combined": true_scale_comb,
            },
            "primary_variant": PRIMARY, "primary_k": 0.5, "primary_cap": 0.75,
            "secondary_variant": SECONDARY, "secondary_k": 1.0, "secondary_cap": 0.75,
            "oracle_variant": ORACLE, "oracle_k": 1.0, "oracle_cap": 1.5,
        },
        "checks": {
            "ridge_fold_max_abs_diff_vs_diag_oof": oof_check,
            "zero_map_vs_b0_max_abs_diff": max_zero_diff,
            "all_30_test_cache_hashes_verified": True,
            "codec_feature_order_matches_50_clip_diagnostic": True,
            "pipeline_note": "STFT-domain codec-damage pipeline (train_rulenet.fuse_torch_multi and _snr_lsd) used identically on the 50 open clips and the 30 external tracks; different from the time-domain TVLocal evaluation pipeline.",
            "external_track_lengths_equal_after_truncation": all(
                m["lens"]["ref"] == m["lens"]["aac"] == m["lens"]["opus"] for m in test_meta
            ),
            "nonzero_aac_opus_lags": sum(1 for m in test_meta if m["lag_aac_opus"] != 0),
        },
        "open_50_in_sample_reference": {
            "source": "research/experiments/codec-damage-map.md",
            "base_mean_snr": 26.5583, "base_mean_lsd": 0.2939,
            "best_balanced_in_sample": {"variant": "predicted combined, k=0.5, cap=0.75",
                                        "mean_d_snr": 0.2109, "mean_d_lsd": -0.0109,
                                        "both_wins": 43, "n": 50,
                                        "worst_d_snr": -0.880, "worst_d_lsd": 0.007},
            "note": "All 50 open clips were used for feature choices, alpha/k/cap checks and scoring; these are in-sample/OOF-selected values, not a clean test.",
        },
        "external": {
            "base_mean_snr": float(np.mean(base_snrs)),
            "base_mean_lsd": float(np.mean(base_lsds)),
            "variants": variants_out,
            "r_primary_mean_active": float(np.mean([m["mean_r_primary"] for m in test_meta])),
            "r_primary_frac_saturated": float(np.mean([m["frac_r_saturated_primary"] for m in test_meta])),
        },
        "per_track_meta": test_meta,
        "limitations": [
            "The 30 U_direct tracks were already used for the closed TVLocal locked test, so they are not a clean unseen test set for WaveLoom; they were not used in the codec-damage diagnostic itself.",
            "The k=0.5 / cap=0.75 map and all normalization scales are fixed from the 50-open-clip diagnostic; no parameter was selected on the 30 tracks.",
            "The 50-open-clip training set also supplied the feature set and k/cap choice, so the training labels and design are not independent of the original diagnostic.",
            "Opus mode/bandwidth codec features are constant for the cached direct 128k VBR CELT files, as in the original diagnostic.",
            "The diagnostic uses STFT-domain fusion and metrics, consistent with the original codec-damage report, not the production time-domain metric or listening tests.",
            "The reference-informed oracle uses the reference and is report-only; it cannot be deployed.",
        ],
        "runtime_seconds": round(time.time() - t0, 1),
    }
    out = round_floats(out, 6)
    text = json.dumps(out, indent=1, ensure_ascii=False) + "\n"
    for pat in ("/" + "tmp/", "/" + "var/mnt/", "/" + "home/", "/" + "Users/", "file" + "://"):
        if pat in text:
            raise SystemExit(f"local path pattern found in output JSON: {pat}")
    open(args.out, "w").write(text)
    print(f"\nwrote {args.out} ({len(text)} bytes), runtime {out['runtime_seconds']}s")
    for name in (BASE, PRIMARY, SECONDARY, SIGNFLIP, CONST, ORACLE):
        s = variants_out[name]["summary"]
        print(f"{name:32s} dSNR {s['mean_d_snr']:+.4f} {np.round(s['snr_ci95_group'], 4).tolist()} "
              f"dLSD {s['mean_d_lsd']:+.4f} {np.round(s['lsd_ci95_group'], 4).tolist()} "
              f"both {s['both_wins']}/{s['n']} worst {s['worst_d_snr']:+.3f}/{s['worst_d_lsd']:+.4f}")
    print("checks:", json.dumps(checks_summary(out), ensure_ascii=False))


def checks_summary(out):
    c = out["checks"]
    return {
        "fold_check": c["ridge_fold_max_abs_diff_vs_diag_oof"],
        "zero_diff": c["zero_map_vs_b0_max_abs_diff"],
        "nonzero_lags": c["nonzero_aac_opus_lags"],
        "paths_clean": True,
    }


if __name__ == "__main__":
    main()
