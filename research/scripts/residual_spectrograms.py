#!/usr/bin/env python3
"""Render residual (difference) spectrograms for the six real songs.

Residual = gain-matched aligned copy or frozen-rule blend minus aligned
reference, on the full song. The frozen-rule blend is produced by the production
CLI with presets/rule-v1.json. Alignment, gain match, SNR and EW-LSD follow
research/models/rulenet/audio_eval.py and are checked against
experiments/real/results.json before rendering.

Each residual is rendered with ffmpeg showspectrumpic using the same filter
settings as the existing gallery images and a fixed dBFS scale (limit=0,
drange=100, no per-panel normalization). Brighter means larger residual energy
on that fixed scale; it is not a signed difference and not a listening test.

No audio is stored in the repository; temporary residuals live in a temp folder
and are deleted on exit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import numpy as np  # noqa: E402

SLUGS = (("aac", "140"), ("opus", "251"), ("rule", None))
FILTER = (
    "showspectrumpic=s=960x400:legend=1:color=magma:scale=log:fscale=lin:"
    "win_func=hann:start=0:stop=22000:drange=100:limit=0"
)


def load_audio_eval(repo: Path):
    sys.path.insert(0, str(repo / "research" / "models" / "rulenet"))
    import audio_eval as AE

    return AE


def compute_metrics(AE, ref_al: np.ndarray, est_al: np.ndarray, gain: float):
    """SNR and EW-LSD <=20 kHz using audio_eval's definitions."""
    r = ref_al.astype(np.float64)
    e = est_al.astype(np.float64) * gain
    err = r - e
    sum_r = float(np.sum(r * r))
    sum_err = float(np.sum(err * err))
    if sum_err <= 1e-30:
        snr = 150.0
    elif sum_r <= 1e-30:
        snr = -150.0
    else:
        snr = 10.0 * math.log10(sum_r / sum_err)

    ref_mid = 0.5 * (ref_al[:, 0].astype(np.float32) + ref_al[:, 1].astype(np.float32))
    est_mid = 0.5 * (e[:, 0] + e[:, 1]).astype(np.float32)
    n = len(ref_mid)
    if n <= AE.WIN:
        arr_r = np.zeros(AE.WIN, dtype=np.float32)
        arr_r[:n] = ref_mid
        arr_e = np.zeros(AE.WIN, dtype=np.float32)
        arr_e[:n] = est_mid
        rs = np.fft.rfft(arr_r[None, :] * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20].astype(np.complex128)
        es = np.fft.rfft(arr_e[None, :] * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20].astype(np.complex128)
        num = 0.0
        den = 0.0
        mr = np.abs(rs)
        me = np.abs(es)
        d = 20.0 * np.log10(np.maximum(mr, AE.FLOOR) / np.maximum(me, AE.FLOOR))
        w = mr * mr
        num = float(np.sum(w * d * d))
        den = float(np.sum(w))
    else:
        starts = np.arange(0, n - AE.WIN + 1, AE.HOP)
        num = 0.0
        den = 0.0
        chunk = 1024
        for c0 in range(0, len(starts), chunk):
            ss = starts[c0:c0 + chunk]
            fr_r = np.stack([ref_mid[s:s + AE.WIN] for s in ss])
            valid = np.sqrt(np.mean(fr_r.astype(np.float64) ** 2, axis=1)) >= 1e-3
            if not valid.any():
                continue
            ss = ss[valid]
            fr_r = fr_r[valid]
            fr_e = np.stack([est_mid[s:s + AE.WIN] for s in ss])
            rs = np.fft.rfft(fr_r * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20].astype(np.complex128)
            es = np.fft.rfft(fr_e * AE.WIN_HANN, axis=1)[:, 1:AE.BIN20].astype(np.complex128)
            mr = np.abs(rs)
            me = np.abs(es)
            d = 20.0 * np.log10(np.maximum(mr, AE.FLOOR) / np.maximum(me, AE.FLOOR))
            w = mr * mr
            num += float(np.sum(w * d * d))
            den += float(np.sum(w))
    lsd = math.sqrt(num / den) if den > 0 else 0.0
    return float(snr), float(lsd)


def residual_for(AE, ref: np.ndarray, est: np.ndarray):
    lag = AE.find_lag(ref, est)
    ref_al, est_al, lag = AE.align_pair(ref, est)
    if len(ref_al) < AE.WIN:
        raise RuntimeError("aligned audio is shorter than one STFT window")
    gain = float(AE.optimal_gain(ref_al, est_al))
    est_g = (est_al.astype(np.float64) * gain).astype(np.float32)
    residual = (est_g - ref_al).astype(np.float32)
    snr, lsd = compute_metrics(AE, ref_al, est_al, gain)
    return residual, {
        "lag_samples": int(lag),
        "gain": round(gain, 6),
        "snr_db": round(snr, 6),
        "lsd_ew20_db": round(lsd, 6),
        "aligned_samples": int(len(ref_al)),
        "residual_peak": round(float(np.max(np.abs(residual))), 6),
    }


def render_spectrogram(ffmpeg: str, residual: np.ndarray, out_webp: Path, quality: int):
    out_webp.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".f32", delete=False) as tf:
        raw_path = tf.name
    try:
        residual.astype("<f4").tofile(raw_path)
        cmd = [
            ffmpeg, "-v", "error", "-y",
            "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", raw_path,
            "-lavfi", FILTER,
            "-frames:v", "1",
            "-c:v", "libwebp", "-quality", str(quality), "-pix_fmt", "yuv420p",
            str(out_webp),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        if os.path.exists(raw_path):
            os.unlink(raw_path)


def probe_image(ffmpeg: str, path: Path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,pix_fmt,codec_name", "-of", "json", str(path),
    ])
    st = json.loads(out)["streams"][0]
    raw = subprocess.check_output([
        ffmpeg, "-v", "error", "-i", str(path), "-vf", "format=rgb24",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    arr = np.frombuffer(raw, dtype=np.uint8)
    mean = float(arr.mean())
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "width": int(st["width"]), "height": int(st["height"]),
        "pix_fmt": st.get("pix_fmt"), "codec": st.get("codec_name"),
        "bytes": path.stat().st_size, "mean_rgb": round(mean, 3),
        "sha256": h,
    }


def main():
    here = Path(__file__).resolve()
    default_repo = here.parents[2]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(default_repo))
    ap.add_argument("--results", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--binary", default=None)
    ap.add_argument("--quality", type=int, default=80)
    ap.add_argument("--tolerance-db", type=float, default=0.01)
    ap.add_argument("--summary-out", default=None)
    ap.add_argument("--only", default=None, help="comma-separated song IDs (default: all)")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    results_path = Path(args.results) if args.results else repo / "experiments" / "real" / "results.json"
    out_dir = Path(args.out_dir) if args.out_dir else repo / "docs" / "assets" / "spectrograms"
    config = Path(args.config) if args.config else repo / "presets" / "rule-v1.json"
    binary = Path(args.binary) if args.binary else repo / "target" / "release" / "audio-reconstruct"
    if not binary.is_file():
        raise SystemExit(f"missing production binary: {binary}")
    ffmpeg = "ffmpeg"
    AE = load_audio_eval(repo)

    results = json.loads(results_path.read_text(encoding="utf-8"))
    songs = results["songs"]
    if args.only:
        wanted = set(x.strip() for x in args.only.split(",") if x.strip())
        songs = [s for s in songs if s["song"] in wanted]
    summary = []
    hashes = {}
    with tempfile.TemporaryDirectory(prefix="waveloom-residual-") as tmp:
        tmpdir = Path(tmp)
        for song in songs:
            sid = song["song"]
            song_dir = repo / "experiments" / "real" / sid
            copies = {str(c["format_id"]): c for c in song["copies"]}
            if "140" not in copies or "251" not in copies:
                raise RuntimeError(f"{sid}: missing fmt140 or fmt251 copy")
            aac_path = song_dir / copies["140"]["file"]
            opus_path = song_dir / copies["251"]["file"]
            ref_path = song_dir / song["reference"]["file"]
            rule_rec = next(x for x in song["fusions"] if x["base_name"] == "rule_spectral_weighted")
            expected = {
                "aac": {
                    "snr_db": copies["140"]["metrics"]["snr_gain_db"],
                    "lsd_ew20_db": copies["140"]["metrics"]["lsd_ew20_db"],
                },
                "opus": {
                    "snr_db": copies["251"]["metrics"]["snr_gain_db"],
                    "lsd_ew20_db": copies["251"]["metrics"]["lsd_ew20_db"],
                },
                "rule": {"snr_db": rule_rec["snr_db"], "lsd_ew20_db": rule_rec["lsd_ew20_db"]},
            }
            print(f"[{sid}] decode", flush=True)
            ref = AE.decode(str(ref_path))
            aac = AE.decode(str(aac_path))
            opus = AE.decode(str(opus_path))
            ests = {"aac": aac, "opus": opus}
            rule_wav = tmpdir / f"{sid}.rule.wav"
            cmd = [
                str(binary), "blend", "--config", str(config),
                str(aac_path), str(opus_path), "--out", str(rule_wav),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(f"{sid}: rule blend failed: {proc.stderr.strip()}")
            ests["rule"] = AE.decode(str(rule_wav))
            if rule_wav.exists():
                rule_wav.unlink()
            del aac, opus  # ests keeps only references we need below

            song_record = {"song": sid, "title": song.get("title"), "methods": {}}
            for method, fmt in SLUGS:
                est = ests[method]
                residual, m = residual_for(AE, ref, est)
                exp = expected[method]
                ds = abs(m["snr_db"] - float(exp["snr_db"]))
                dl = abs(m["lsd_ew20_db"] - float(exp["lsd_ew20_db"]))
                ok = ds <= args.tolerance_db and dl <= args.tolerance_db
                m["expected_snr_db"] = round(float(exp["snr_db"]), 6)
                m["expected_lsd_ew20_db"] = round(float(exp["lsd_ew20_db"]), 6)
                m["matches_results_json"] = bool(ok)
                out_webp = out_dir / f"{sid}-residual-{method}.webp"
                render_spectrogram(ffmpeg, residual, out_webp, args.quality)
                info = probe_image(ffmpeg, out_webp)
                if info["width"] != 1244 or info["height"] != 528 or info["codec"] != "webp":
                    raise RuntimeError(f"{out_webp.name}: unexpected image properties {info}")
                if info["bytes"] < 5000 or info["mean_rgb"] <= 0.5:
                    raise RuntimeError(f"{out_webp.name}: image looks blank {info}")
                if info["sha256"] in hashes:
                    raise RuntimeError(f"{out_webp.name}: duplicate image hash of {hashes[info['sha256']]}")
                hashes[info["sha256"]] = out_webp.name
                m["file"] = out_webp.name
                m["image"] = info
                song_record["methods"][method] = m
                print(
                    f"[{sid}] {method}: lag {m['lag_samples']} gain {m['gain']:.3f} "
                    f"SNR {m['snr_db']:.4f} (exp {exp['snr_db']:.4f}) "
                    f"LSD {m['lsd_ew20_db']:.4f} (exp {exp['lsd_ew20_db']:.4f}) "
                    f"match={ok} img={info['bytes'] // 1024}KB mean={info['mean_rgb']}",
                    flush=True,
                )
                if not ok:
                    raise RuntimeError(
                        f"{sid}/{method}: metric mismatch SNR diff {ds:.5f}, LSD diff {dl:.5f}"
                    )
                del residual
            del ests, ref
            summary.append(song_record)
    if args.summary_out:
        Path(args.summary_out).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(summary) * len(SLUGS)} residual spectrograms to {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
