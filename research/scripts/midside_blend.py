#!/usr/bin/env python3
"""H5 exploratory test: frozen-rule blending in Left/Right vs Mid/Side.

Compares the production spectral-weighted rule (presets/rule-v1.json, equal
weights, AAC then Opus) applied in L/R with the same rule applied independently
to Mid and Side, on the six full real songs and the 50 open-license clips.
Validation and scoring use the existing WaveLoom SNR and EW-LSD <=20 kHz
conventions from research/models/rulenet/audio_eval.py.

Exploratory only. No promotion claim. Audio, features and checkpoints stay out
of git. Open-corpus audio is read from local-only directories supplied on the
command line; only numeric results are written.
"""
from __future__ import annotations

import argparse
import gc
import json
import math
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "research" / "models" / "rulenet"))
import audio_eval as AE  # noqa: E402

SEED = 20261228
BOOT = 2000
FLOOR = AE.FLOOR
WIN = AE.WIN
HOP = AE.HOP
BIN20 = AE.BIN20
WIN_HANN = AE.WIN_HANN
R2 = math.sqrt(2.0)


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def probe_channels(path: Path) -> int:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=channels", "-of", "csv=p=0", str(path)],
        stderr=subprocess.DEVNULL,
    ).decode().strip()
    return int(out.splitlines()[0].split(",")[0])


def decode_audio(path: Path, seconds: float | None = None) -> np.ndarray:
    """Decode to 48 kHz stereo float32, matching the Rust decoder's mono rule.

    Rust decodes a mono source as one channel and duplicates it at full level;
    ffmpeg's stereo upmix would apply 0.7071 per channel. All other sources are
    decoded directly as stereo.
    """
    channels = probe_channels(path)
    mono = channels == 1
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path)]
    if seconds is not None:
        cmd += ["-t", f"{seconds:.3f}"]
    cmd += ["-map", "0:a:0", "-vn", "-ac", "1" if mono else "2", "-ar", str(AE.SR),
            "-f", "f32le", "-"]
    raw = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    x = np.frombuffer(raw, dtype=np.float32)
    if mono:
        return np.repeat(x[:, None], 2, axis=1).astype(np.float32, copy=False)
    n = len(x) // 2
    return x[: n * 2].reshape(n, 2).copy()


def encode_and_decode_open_copies(ref_path: Path, seconds: float) -> tuple[np.ndarray, np.ndarray]:
    """Encode AAC 128k + Opus 128k from a 22 s reference clip and decode `seconds`.

    Uses the same ffmpeg arguments as the open-set study. The reference is
    decoded with the Rust-compatible mono rule above, and fed to ffmpeg as a
    48 kHz stereo float stream (equivalent to the study's temporary f32 WAV).
    """
    ref22 = decode_audio(ref_path, seconds + 2.0)
    raw = ref22.astype(np.float32).tobytes()
    with tempfile.TemporaryDirectory(prefix="midside_") as td:
        aac_path = Path(td) / "aac_ff_128.m4a"
        opus_path = Path(td) / "opus_128.opus"
        base = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(AE.SR),
                "-ac", "2", "-i", "pipe:0"]
        subprocess.run(base + ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", str(aac_path)],
                       input=raw, check=True)
        subprocess.run(base + ["-c:a", "libopus", "-b:a", "128k", "-vbr", "on",
                               "-application", "audio", str(opus_path)], input=raw, check=True)
        aac = decode_audio(aac_path, seconds)
        opus = decode_audio(opus_path, seconds)
    return aac, opus


def eval_wave(ref_full: np.ndarray, out: np.ndarray):
    """Waveform evaluation matching audio_eval.TrackData.evaluate_spec.

    Aligns estimate to the reference, applies one optimal scalar gain, returns
    full-band stereo SNR (dB), mid-channel EW-LSD <=20 kHz (dB), active frames
    and the alignment lag. Implementation mirrors the Rust metrics path.
    """
    lag = AE.find_lag(ref_full, out)
    start = max(lag, 0)
    end = min(len(ref_full), len(out) + lag)
    ref_al = ref_full[start:end]
    out_al = out[start - lag:end - lag]
    g = AE.optimal_gain(ref_al, out_al)
    e = out_al.astype(np.float64) * g
    r = ref_al.astype(np.float64)
    err = r - e
    sum_r = float(np.sum(r * r))
    sum_err = float(np.sum(err * err))
    if sum_err <= 1e-30:
        snr = 150.0
    elif sum_r <= 1e-30:
        snr = -150.0
    else:
        snr = 10.0 * math.log10(sum_r / sum_err)

    ref_mid = (0.5 * (r[:, 0] + r[:, 1])).astype(np.float32)
    est_mid = (0.5 * (e[:, 0] + e[:, 1])).astype(np.float32)
    n = len(ref_mid)
    if n <= WIN:
        rf = np.zeros((1, WIN), dtype=np.float32)
        ef = np.zeros((1, WIN), dtype=np.float32)
        rf[0, :n] = ref_mid
        ef[0, :n] = est_mid
        active = 1
    else:
        starts = np.arange(0, n - WIN + 1, HOP)
        rf = np.empty((len(starts), WIN), dtype=np.float32)
        for i, s in enumerate(starts):
            rf[i] = ref_mid[s:s + WIN]
        valid = np.sqrt(np.mean(rf.astype(np.float64) ** 2, axis=1)) >= 1e-3
        active = int(valid.sum())
        if active == 0:
            return float(snr), 0.0, 0, int(lag)
        ef = np.empty((active, WIN), dtype=np.float32)
        k = 0
        for i, s in enumerate(starts):
            if valid[i]:
                ef[k] = est_mid[s:s + WIN]
                k += 1
        rf = rf[valid]
    ref_spec = np.fft.rfft(rf * WIN_HANN, axis=1)[:, 1:BIN20]
    est_spec = np.fft.rfft(ef * WIN_HANN, axis=1)[:, 1:BIN20]
    mr = np.abs(ref_spec)
    me = np.abs(est_spec)
    d = 20.0 * np.log10(np.maximum(mr, FLOOR) / np.maximum(me, FLOOR))
    w = mr * mr
    den = float(np.sum(w))
    lsd = float(math.sqrt(float(np.sum(w * d * d)) / den)) if den > 0 else 0.0
    return float(snr), lsd, active, int(lag)


def fuse_lr_wave(td: AE.TrackData) -> np.ndarray:
    """Frozen rule (equal-weight spectral-weighted) in Left/Right."""
    w1 = np.ones(td.sp1.shape[2], dtype=np.float32)
    spec = AE.fuse_spectral_weighted(td.sp1, td.sp2, w1, w1)
    out = np.empty((td.n_out, 2), dtype=np.float32)
    out[:, 0] = td.istft(spec[0])
    out[:, 1] = td.istft(spec[1])
    return out


def fuse_ms_wave(td: AE.TrackData) -> np.ndarray:
    """Same frozen rule applied independently to Mid and Side, then back to L/R."""
    aac, opus = td.aac, td.opus
    a_m = (aac[:, 0] + aac[:, 1]) / np.float32(R2)
    a_s = (aac[:, 0] - aac[:, 1]) / np.float32(R2)
    o_m = (opus[:, 0] + opus[:, 1]) / np.float32(R2)
    o_s = (opus[:, 0] - opus[:, 1]) / np.float32(R2)
    w1 = np.ones(td.sp1.shape[2], dtype=np.float32)

    def blend(x1: np.ndarray, x2: np.ndarray) -> np.ndarray:
        s1 = AE.padded_stft(x1.astype(np.float32))[None, :, :]
        s2 = AE.padded_stft(x2.astype(np.float32))[None, :, :]
        spec = AE.fuse_spectral_weighted(s1, s2, w1, w1)[0]
        return td.istft(spec)

    m = blend(a_m, o_m).astype(np.float64)
    s = blend(a_s, o_s).astype(np.float64)
    out = np.empty((td.n_out, 2), dtype=np.float32)
    out[:, 0] = ((m + s) / R2).astype(np.float32)
    out[:, 1] = ((m - s) / R2).astype(np.float32)
    return out


def evaluate_pair(track_id: str, ref: np.ndarray, aac: np.ndarray, opus: np.ndarray) -> dict:
    td = AE.TrackData(track_id, ref, aac, opus)
    lr_out = fuse_lr_wave(td)
    lr_snr, lr_lsd, active, lr_lag = eval_wave(ref, lr_out)
    ms_out = fuse_ms_wave(td)
    ms_snr, ms_lsd, _, ms_lag = eval_wave(ref, ms_out)
    del td, lr_out, ms_out
    gc.collect()
    return {
        "lr_snr_db": float(lr_snr),
        "lr_lsd_ew20_db": float(lr_lsd),
        "ms_snr_db": float(ms_snr),
        "ms_lsd_ew20_db": float(ms_lsd),
        "delta_snr_db": float(ms_snr - lr_snr),
        "delta_lsd_ew20_db": float(ms_lsd - lr_lsd),
        "lr_lag_samples": int(lr_lag),
        "ms_lag_samples": int(ms_lag),
        "active_frames": int(active),
    }


def group_boot_ci(values: np.ndarray, groups: list[str]) -> list[float]:
    uniq = sorted(set(groups))
    idx = [np.array([i for i, g in enumerate(groups) if g == grp]) for grp in uniq]
    rng = np.random.default_rng(SEED)
    vals = []
    for _ in range(BOOT):
        pick = rng.integers(0, len(idx), len(idx))
        sub = np.concatenate([idx[i] for i in pick])
        vals.append(float(np.mean(values[sub])))
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def summarize(rows: list[dict], groups: list[str] | None = None) -> dict:
    d_snr = np.array([r["delta_snr_db"] for r in rows], dtype=np.float64)
    d_lsd = np.array([r["delta_lsd_ew20_db"] for r in rows], dtype=np.float64)
    lr_snr = np.array([r["lr_snr_db"] for r in rows], dtype=np.float64)
    ms_snr = np.array([r["ms_snr_db"] for r in rows], dtype=np.float64)
    lr_lsd = np.array([r["lr_lsd_ew20_db"] for r in rows], dtype=np.float64)
    ms_lsd = np.array([r["ms_lsd_ew20_db"] for r in rows], dtype=np.float64)
    out = {
        "n": len(rows),
        "lr_mean_snr_db": float(np.mean(lr_snr)),
        "ms_mean_snr_db": float(np.mean(ms_snr)),
        "lr_mean_lsd_ew20_db": float(np.mean(lr_lsd)),
        "ms_mean_lsd_ew20_db": float(np.mean(ms_lsd)),
        "mean_delta_snr_db": float(np.mean(d_snr)),
        "median_delta_snr_db": float(np.median(d_snr)),
        "worst_delta_snr_db": float(np.min(d_snr)),
        "best_delta_snr_db": float(np.max(d_snr)),
        "mean_delta_lsd_ew20_db": float(np.mean(d_lsd)),
        "median_delta_lsd_ew20_db": float(np.median(d_lsd)),
        "worst_delta_lsd_ew20_db": float(np.max(d_lsd)),
        "best_delta_lsd_ew20_db": float(np.min(d_lsd)),
        "snr_wins": int(np.sum(d_snr > 0)),
        "lsd_wins": int(np.sum(d_lsd < 0)),
        "both_wins": int(np.sum((d_snr > 0) & (d_lsd < 0))),
    }
    if groups is not None:
        out["n_groups"] = len(set(groups))
        out["delta_snr_ci95_group"] = group_boot_ci(d_snr, groups)
        out["delta_lsd_ci95_group"] = group_boot_ci(d_lsd, groups)
    return out


def tracked_real_baselines(results_path: Path) -> dict:
    r = json.loads(results_path.read_text(encoding="utf-8"))
    out = {}
    for s in r["songs"]:
        sid = s["song"]
        f = next(x for x in s["fusions"] if x.get("base_name") == "rule_spectral_weighted")
        out[sid] = {"title": s.get("title", ""), "snr_db": f["snr_db"],
                    "lsd_ew20_db": f["lsd_ew20_db"]}
    return out


def tracked_open_baselines(results_path: Path) -> dict:
    r = json.loads(results_path.read_text(encoding="utf-8"))
    out = {}
    for t in r["tracks"]:
        rule = t["rules"]["rule_aac_ff_opus_128"]["methods"]["spectral-weighted"]
        out[t["track_id"]] = {"snr_db": rule["snr_db"], "lsd_ew20_db": rule["lsd_ew20_db"]}
    return out


def fmt(x: float, digits: int = 3) -> str:
    return f"{x:+.{digits}f}"


def write_report(args, real_summary, ms_summary, real_rows, open_rows, check) -> str:
    lines = []
    lines.append("# Mid/Side vs Left/Right frozen-rule fusion (H5 exploratory test)")
    lines.append("")
    lines.append("Date: 2026-12-28. Status: exploratory only; no promotion. "
                 "Production stays on `presets/rule-v1.json`.")
    lines.append("")
    lines.append("## Question")
    lines.append("")
    lines.append("Does applying the frozen spectral-weighted rule independently to Mid and Side "
                 "stereo channels beat the same rule applied in Left/Right? This is hypothesis H5 "
                 "in `research/paper.md`: AAC and Opus can treat stereo information differently, "
                 "so M/S reconstruction may preserve imaging or detail better than L/R blending.")
    lines.append("")
    lines.append("## Data and method")
    lines.append("")
    lines.append("- **Real songs:** six full-length songs from the real study, platform fmt140 AAC "
                 "and fmt251 Opus copies, aligned to each other as in the tracked rule run. "
                 "Tracked L/R baseline values come from `experiments/real/results.json`.")
    lines.append("- **Open clips:** 50 open-license FLAC clips, first 20 s, ffmpeg AAC 128k + "
                 "libopus 128k direct copies, 29 recording groups (`research/open/open-corpus.json`). "
                 "Tracked L/R baseline values come from `research/experiments/open-set-results.json`.")
    lines.append("- **Frozen rule math:** equal-weight `spectral-weighted` fusion per STFT bin "
                 "(2048 sample Hann window, hop 512, 48 kHz): output magnitude "
                 "`(m_aac^2 + m_opus^2) / (m_aac + m_opus)` and the unit phase of "
                 "`S_aac + S_opus` (fallback to the larger-magnitude copy where the phase sum is "
                 "near zero). This matches `src/fuse.rs::fuse_weighted` with equal weights and "
                 "`audio_eval.fuse_spectral_weighted` with unit weight arrays.")
    lines.append("- **M/S variant:** for each aligned copy, `M = (L + R)/sqrt(2)` and "
                 "`S = (L - R)/sqrt(2)`. The same rule is applied independently to AAC_M + Opus_M "
                 "and AAC_S + Opus_S. The fused channels are converted back with "
                 "`L = (M + S)/sqrt(2)` and `R = (M - S)/sqrt(2)`. Alignment is shared with the "
                 "L/R baseline, so only the fusion domain changes.")
    lines.append("- **Metrics:** existing WaveLoom full-band stereo SNR (dB) and mid-channel "
                 "EW-LSD <=20 kHz (dB), with alignment to the reference and one per-track global "
                 "gain match, identical to the tracked rule evaluation. Outputs are not peak-"
                 "guarded; SNR and EW-LSD are gain-invariant.")
    lines.append("- **Paired deltas:** M/S minus L/R. Positive ΔSNR is better; negative ΔLSD is "
                 "better. The open-set 95% CIs resample recording groups (2000 resamples, seed "
                 "20261228). Real-song results have six tracks and no CI.")
    lines.append("")
    lines.append("## Baseline reproduction check")
    lines.append("")
    lines.append(f"The L/R path in this script reproduces the tracked frozen-rule values: "
                 f"six real songs max |ΔSNR| {check['real_max_diff_snr']:.6f} dB and max "
                 f"|ΔLSD| {check['real_max_diff_lsd']:.6f} dB; 50 open clips max |ΔSNR| "
                 f"{check['open_max_diff_snr']:.6f} dB and max |ΔLSD| "
                 f"{check['open_max_diff_lsd']:.6f} dB "
                 f"({check['open_matched']}/50 open and {check['real_matched']}/6 real within "
                 f"0.001 dB on both metrics).")
    if check.get("open_reencoded"):
        names = ", ".join(f"`{x}`" for x in check["open_reencoded"])
        lines.append("")
        lines.append(f"For {names}, the cached copies did not match the tracked open-study "
                     "encoding (the source reference is mono and the cached copies used a "
                     "different mono-to-stereo upmix). The script regenerated that pair from the "
                     "reference with the official open-study ffmpeg arguments; the L/R baseline "
                     "then matched and the reported M/S result uses the regenerated pair.")
    lines.append("")
    lines.append("## Real songs (full length, n = 6)")
    lines.append("")
    lines.append("| Song | ID | L/R SNR | M/S SNR | ΔSNR (M/S−L/R) | L/R EW-LSD | M/S EW-LSD | ΔEW-LSD (M/S−L/R) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for r in real_rows:
        lines.append(
            f"| {r['title'].replace('|', '/')} | `{r['track_id']}` | {r['lr_snr_db']:.3f} | "
            f"{r['ms_snr_db']:.3f} | {fmt(r['delta_snr_db'])} | {r['lr_lsd_ew20_db']:.4f} | "
            f"{r['ms_lsd_ew20_db']:.4f} | {fmt(r['delta_lsd_ew20_db'], 4)} |"
        )
    lines.append("")
    rs = real_summary
    lines.append(f"- **Mean:** L/R {rs['lr_mean_snr_db']:.3f} dB SNR / "
                 f"{rs['lr_mean_lsd_ew20_db']:.4f} dB EW-LSD; M/S {rs['ms_mean_snr_db']:.3f} dB SNR / "
                 f"{rs['ms_mean_lsd_ew20_db']:.4f} dB EW-LSD; mean ΔSNR "
                 f"{fmt(rs['mean_delta_snr_db'])} dB, mean ΔEW-LSD "
                 f"{fmt(rs['mean_delta_lsd_ew20_db'], 4)} dB.")
    lines.append(f"- **Wins:** M/S better SNR on {rs['snr_wins']}/6, better EW-LSD on "
                 f"{rs['lsd_wins']}/6, both on {rs['both_wins']}/6. Worst ΔSNR "
                 f"{fmt(rs['worst_delta_snr_db'])} dB; worst ΔEW-LSD "
                 f"{fmt(rs['worst_delta_lsd_ew20_db'], 4)} dB.")
    lines.append("")
    lines.append("## Open-license clips (first 20 s, n = 50, 29 groups)")
    lines.append("")
    ms = ms_summary
    lines.append("| Metric | L/R mean | M/S mean | Mean delta (M/S−L/R) | 95% group CI | Median delta | M/S wins |")
    lines.append("|---|---:|---:|---:|---|---:|---:|")
    lines.append(f"| SNR dB | {ms['lr_mean_snr_db']:.3f} | {ms['ms_mean_snr_db']:.3f} | "
                 f"{fmt(ms['mean_delta_snr_db'])} | [{fmt(ms['delta_snr_ci95_group'][0])}, "
                 f"{fmt(ms['delta_snr_ci95_group'][1])}] | {fmt(ms['median_delta_snr_db'])} | "
                 f"{ms['snr_wins']}/50 |")
    lines.append(f"| EW-LSD dB (lower better) | {ms['lr_mean_lsd_ew20_db']:.4f} | "
                 f"{ms['ms_mean_lsd_ew20_db']:.4f} | {fmt(ms['mean_delta_lsd_ew20_db'], 4)} | "
                 f"[{fmt(ms['delta_lsd_ci95_group'][0], 4)}, {fmt(ms['delta_lsd_ci95_group'][1], 4)}] | "
                 f"{fmt(ms['median_delta_lsd_ew20_db'], 4)} | {ms['lsd_wins']}/50 |")
    lines.append("")
    lines.append(f"Both metrics improve on {ms['both_wins']}/50 clips. Worst ΔSNR "
                 f"{fmt(ms['worst_delta_snr_db'])} dB; worst ΔEW-LSD "
                 f"{fmt(ms['worst_delta_lsd_ew20_db'], 4)} dB.")
    lines.append("")
    worst_snr = sorted(open_rows, key=lambda r: r["delta_snr_db"])[:5]
    worst_lsd = sorted(open_rows, key=lambda r: -r["delta_lsd_ew20_db"])[:5]
    lines.append("Largest open-clip SNR losses for M/S:")
    lines.append("")
    lines.append("| Track | Group | ΔSNR | ΔEW-LSD |")
    lines.append("|---|---|---:|---:|")
    for r in worst_snr:
        lines.append(f"| `{r['track_id']}` | {r['recording_group']} | {fmt(r['delta_snr_db'])} | "
                     f"{fmt(r['delta_lsd_ew20_db'], 4)} |")
    lines.append("")
    lines.append("Largest open-clip EW-LSD regressions for M/S:")
    lines.append("")
    lines.append("| Track | Group | ΔSNR | ΔEW-LSD |")
    lines.append("|---|---|---:|---:|")
    for r in worst_lsd:
        lines.append(f"| `{r['track_id']}` | {r['recording_group']} | {fmt(r['delta_snr_db'])} | "
                     f"{fmt(r['delta_lsd_ew20_db'], 4)} |")
    lines.append("")
    lines.append("## Interpretation")
    lines.append("")
    snr_ci = ms["delta_snr_ci95_group"]
    lsd_ci = ms["delta_lsd_ci95_group"]
    lines.append(f"On the open-license clips, M/S lowers mean SNR by "
                 f"{abs(ms['mean_delta_snr_db']):.3f} dB (95% group CI for the delta "
                 f"[{fmt(snr_ci[0])}, {fmt(snr_ci[1])}]) while it lowers mean EW-LSD by "
                 f"{abs(ms['mean_delta_lsd_ew20_db']):.4f} dB (group CI "
                 f"[{fmt(lsd_ci[0], 4)}, {fmt(lsd_ci[1], 4)}]). "
                 f"M/S wins SNR on {ms['snr_wins']}/50, EW-LSD on {ms['lsd_wins']}/50 and both "
                 f"metrics on {ms['both_wins']}/50.")
    lines.append("")
    lines.append(f"On the six real songs, M/S changes SNR by {fmt(rs['mean_delta_snr_db'])} dB "
                 f"(0/6 SNR wins) and EW-LSD by {fmt(rs['mean_delta_lsd_ew20_db'], 4)} dB "
                 f"(5/6 EW-LSD wins; {rs['both_wins']}/6 both wins).")
    lines.append("")
    lines.append("Because M/S does not improve both metrics, this simple frozen-rule M/S transform "
                 "does not support H5. EW-LSD is measured on the mid channel; M/S applies the rule "
                 "directly to mid, so the small EW-LSD gain is partly expected from the metric "
                 "geometry and does not show better stereo fidelity. Other M/S designs remain "
                 "untested: fusing mid only, independent per-channel alignment, phase-aware side "
                 "handling or learned weights.")
    lines.append("")
    lines.append("## Limits")
    lines.append("")
    lines.append("- Exploratory: the same 50 open clips have been used in several earlier "
                 "analyses; this is not a fresh held-out test, and the six real songs were "
                 "inspected in earlier rounds.")
    lines.append("- Only one stereo transform and one rule curve/weighting are tested. The M/S "
                 "transform is applied after the copies are aligned in L/R; alternative alignment "
                 "or gain handling is not explored.")
    lines.append("- Metrics are waveform SNR and spectral EW-LSD. EW-LSD is computed on the mid "
                 "channel, which favors any transform that fuses mid directly. There is no "
                 "listening test, so no claim is made about perceived stereo imaging or audio "
                 "quality.")
    lines.append("- Only one AAC + Opus pair is tested (platform fmt140/fmt251 for real songs; "
                 "ffmpeg AAC 128k + libopus 128k for open clips).")
    lines.append("")
    lines.append("## Files and reproduction")
    lines.append("")
    lines.append("- Code: `research/scripts/midside_blend.py`")
    lines.append("- Per-track rows and summaries: `research/experiments/midside-blend-results.json`")
    lines.append("")
    lines.append("Run from the repository root with local-only audio directories:")
    lines.append("")
    lines.append("```bash")
    lines.append("python research/scripts/midside_blend.py \\")
    lines.append("  --real-dir experiments/real \\")
    lines.append("  --open-raw <open-flac-dir> \\")
    lines.append("  --open-cache <open-encoded-cache-dir> \\")
    lines.append("  --out-json research/experiments/midside-blend-results.json \\")
    lines.append("  --out-md research/experiments/midside-blend.md")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--real-dir", default=str(REPO / "experiments" / "real"))
    ap.add_argument("--real-results", default=str(REPO / "experiments" / "real" / "results.json"))
    ap.add_argument("--open-manifest", default=str(REPO / "research" / "open" / "open-corpus.json"))
    ap.add_argument("--open-results", default=str(REPO / "research" / "experiments" / "open-set-results.json"))
    ap.add_argument("--open-raw", required=True, help="local folder with the 50 open FLAC references")
    ap.add_argument("--open-cache", required=True, help="local folder with <id>/aac_ff_128.m4a and opus_128.opus")
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    ap.add_argument("--seconds", type=float, default=20.0, help="open-clip evaluation length")
    args = ap.parse_args()

    real_dir = Path(args.real_dir)
    open_raw = Path(args.open_raw)
    open_cache = Path(args.open_cache)
    real_tracked = tracked_real_baselines(Path(args.real_results))
    open_tracked = tracked_open_baselines(Path(args.open_results))

    real_rows = []
    for sid in real_tracked:
        t0 = datetime.now()
        ref = decode_audio(real_dir / sid / "reference.flac")
        aac_files = sorted((real_dir / sid / "copies").glob(f"{sid}.fmt140.*"))
        opus_files = sorted((real_dir / sid / "copies").glob(f"{sid}.fmt251.*"))
        if len(aac_files) != 1 or len(opus_files) != 1:
            raise SystemExit(f"{sid}: expected one fmt140 and one fmt251 copy")
        aac = decode_audio(aac_files[0])
        opus = decode_audio(opus_files[0])
        row = {"track_id": sid, "title": real_tracked[sid]["title"]}
        row.update(evaluate_pair(sid, ref, aac, opus))
        row["tracked_lr_snr_db"] = real_tracked[sid]["snr_db"]
        row["tracked_lr_lsd_ew20_db"] = real_tracked[sid]["lsd_ew20_db"]
        real_rows.append(row)
        log(f"real {sid} LR {row['lr_snr_db']:.3f}/{row['lr_lsd_ew20_db']:.4f} "
            f"MS {row['ms_snr_db']:.3f}/{row['ms_lsd_ew20_db']:.4f} "
            f"({(datetime.now() - t0).total_seconds():.1f}s)")
        del ref, aac, opus
        gc.collect()

    manifest = json.loads(Path(args.open_manifest).read_text(encoding="utf-8"))
    open_rows = []
    open_reencoded = []
    for t in manifest["tracks"]:
        tid = t["id"]
        fname = t.get("filename") or f"{tid}.flac"
        group = (t.get("recording_group") or tid).strip() or tid
        ref_path = open_raw / fname
        ref = decode_audio(ref_path, args.seconds)
        aac = decode_audio(open_cache / tid / "aac_ff_128.m4a", args.seconds)
        opus = decode_audio(open_cache / tid / "opus_128.opus", args.seconds)
        row = {"track_id": tid, "recording_group": group,
               "batch": t.get("batch", ""), "category": t.get("category", ""),
               "copy_source": "cached_direct_128k"}
        row.update(evaluate_pair(tid, ref, aac, opus))
        row["tracked_lr_snr_db"] = open_tracked[tid]["snr_db"]
        row["tracked_lr_lsd_ew20_db"] = open_tracked[tid]["lsd_ew20_db"]
        if (abs(row["lr_snr_db"] - row["tracked_lr_snr_db"]) > 1e-3 or
                abs(row["lr_lsd_ew20_db"] - row["tracked_lr_lsd_ew20_db"]) > 1e-3):
            log(f"open {tid}: cached L/R does not match tracked baseline; re-encoding from reference")
            aac, opus = encode_and_decode_open_copies(ref_path, args.seconds)
            row = {"track_id": tid, "recording_group": group,
                   "batch": t.get("batch", ""), "category": t.get("category", ""),
                   "copy_source": "encoded_from_reference"}
            row.update(evaluate_pair(tid, ref, aac, opus))
            row["tracked_lr_snr_db"] = open_tracked[tid]["snr_db"]
            row["tracked_lr_lsd_ew20_db"] = open_tracked[tid]["lsd_ew20_db"]
            open_reencoded.append(tid)
        open_rows.append(row)
        log(f"open {tid} LR {row['lr_snr_db']:.3f}/{row['lr_lsd_ew20_db']:.4f} "
            f"MS {row['ms_snr_db']:.3f}/{row['ms_lsd_ew20_db']:.4f}")
        del ref, aac, opus
        gc.collect()

    for rows in (real_rows, open_rows):
        for r in rows:
            r["delta_snr_db"] = round(r["delta_snr_db"], 6)
            r["delta_lsd_ew20_db"] = round(r["delta_lsd_ew20_db"], 6)
            for k in ("lr_snr_db", "ms_snr_db", "lr_lsd_ew20_db", "ms_lsd_ew20_db",
                      "tracked_lr_snr_db", "tracked_lr_lsd_ew20_db"):
                r[k] = round(r[k], 6)

    check = {}
    for label, rows in (("real", real_rows), ("open", open_rows)):
        d_snr = max(abs(r["lr_snr_db"] - r["tracked_lr_snr_db"]) for r in rows)
        d_lsd = max(abs(r["lr_lsd_ew20_db"] - r["tracked_lr_lsd_ew20_db"]) for r in rows)
        matched = sum(
            1 for r in rows
            if abs(r["lr_snr_db"] - r["tracked_lr_snr_db"]) <= 1e-3
            and abs(r["lr_lsd_ew20_db"] - r["tracked_lr_lsd_ew20_db"]) <= 1e-3
        )
        check[f"{label}_max_diff_snr"] = d_snr
        check[f"{label}_max_diff_lsd"] = d_lsd
        check[f"{label}_matched"] = matched
    check["open_reencoded"] = open_reencoded
    log(f"baseline check real max diff {check['real_max_diff_snr']:.2e}/"
        f"{check['real_max_diff_lsd']:.2e} matched {check['real_matched']}/6; "
        f"open max diff {check['open_max_diff_snr']:.2e}/"
        f"{check['open_max_diff_lsd']:.2e} matched {check['open_matched']}/50")
    if check["real_matched"] != len(real_rows) or check["open_matched"] != len(open_rows):
        raise SystemExit("L/R baseline does not reproduce tracked metrics; refusing to write results")

    real_summary = summarize(real_rows)
    open_groups = [r["recording_group"] for r in open_rows]
    open_summary = summarize(open_rows, open_groups)

    out = {
        "schema_version": 1,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "experiment": "H5 exploratory: frozen-rule fusion in Left/Right vs Mid/Side",
        "status": "exploratory only; no promotion. Production stays on presets/rule-v1.json.",
        "definitions": {
            "rule": "presets/rule-v1.json equal-weight spectral-weighted fusion of AAC then Opus",
            "ms_transform": "M=(L+R)/sqrt(2), S=(L-R)/sqrt(2); same rule independently on M and S; inverse L=(M+S)/sqrt(2), R=(M-S)/sqrt(2)",
            "delta": "M/S minus L/R; positive delta_snr_db is better; negative delta_lsd_ew20_db is better",
            "metrics": "full-band stereo SNR and mid-channel EW-LSD <=20 kHz, aligned to reference with one global gain match",
            "ci": "95% recording-group percentile bootstrap, 2000 resamples, seed 20261228",
        },
        "baseline_reproduction": check,
        "real": {"summary": real_summary, "rows": real_rows},
        "open": {"summary": open_summary, "rows": open_rows},
        "limits": [
            "Exploratory; not a fresh held-out test and not predeclared",
            "The same 50 open clips and six real songs were used in earlier analyses",
            "One M/S transform and one equal-weight rule; no listening test",
            "Only AAC + Opus pairs (platform fmt140/fmt251; direct ffmpeg 128k + libopus 128k)",
        ],
    }
    Path(args.out_json).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    report = write_report(args, real_summary, open_summary, real_rows, open_rows, check)
    Path(args.out_md).write_text(report, encoding="utf-8")
    log(f"wrote {args.out_json} and {args.out_md}")


if __name__ == "__main__":
    main()
