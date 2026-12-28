#!/usr/bin/env python3
"""Build sanitized data files for the WaveLoom GitHub Pages site.

Reads tracked result files only. Writes docs/data/*.json and
docs/audio/manifest.json. No audio except the cleared synthetic files under
docs/audio/synthetic/ is read or copied.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
AUDIO = ROOT / "docs" / "audio"


def load(rel: str):
    with open(ROOT / rel, "r", encoding="utf-8") as fh:
        return json.load(fh)


def jloadl(rel: str):
    rows = []
    with open(ROOT / rel, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write(rel: str, obj) -> None:
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=1, ensure_ascii=False) + "\n"
    # Final guard: never publish local filesystem paths in site data.
    text = re.sub(r"/(?:var/)?home/[A-Za-z0-9_.-]+", "a local folder", text)
    text = re.sub(r"/Users/[A-Za-z0-9_.-]+", "a local folder", text)
    for old, new in [
        ("a local folder/... and a local disk/...", "absolute local paths"),
        ("a local folder/...", "absolute local paths"), ("a local disk/...", "absolute local paths"),
        ("/var/mnt/NVME", "a local disk"), ("/var/mnt", "a local disk"),
        ("<local-downloads>", "a local folder"), ("<local-home>", "a local folder"),
        ("file://", ""), ("/tmp/", "a temporary folder "),
    ]:
        text = text.replace(old, new)
    text = text.replace("a local folder/... and a local disk/...", "absolute local paths")
    text = text.replace("a local folder/...", "absolute local paths").replace("a local disk/...", "absolute local paths")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def r(x, n=3):
    if x is None:
        return None
    return round(float(x), n)


def mean(xs):
    xs = [float(x) for x in xs]
    return sum(xs) / len(xs) if xs else None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe(path: Path) -> dict:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration:stream=codec_name,sample_rate,channels",
            "-of", "json", str(path),
        ],
        check=True, capture_output=True, text=True,
    ).stdout
    info = json.loads(out)
    stream = (info.get("streams") or [{}])[0]
    return {
        "duration_s": round(float(info["format"]["duration"]), 3),
        "codec": stream.get("codec_name"),
        "sample_rate_hz": int(stream.get("sample_rate", 0)),
        "channels": int(stream.get("channels", 0)),
    }


def main() -> None:
    real = load("experiments/real/results.json")
    profiles = load("experiments/profiles/profiles.json")
    refblend = load("experiments/studies/refblend.json")
    uncodec = load("experiments/studies/uncodec.json")
    filtered = load("experiments/studies/uncodec_filtered.json")
    mix = load("experiments/studies/mix_study.json")
    lowband = load("research/experiments/low-band-results.json")
    lowband_heldout = load("research/experiments/lowband-heldout-results.json")
    open_set_results = load("research/experiments/open-set-results.json")
    open_corpus = load("research/open/open-corpus.json")
    yt_dlp = load("research/experiments/yt-dlp-formats.json")
    null = load("experiments/listening_real/null/manifest.json")
    visqol = load("experiments/validation/results/visqol_fusion.json")
    syn_rows = jloadl("experiments/studies/synthetic_rows.jsonl")

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # ---------------------------------------------------------------- real
    RULE = "rule_spectral_weighted"
    song_order = [s["song"] for s in real["songs"]]
    real_songs = []
    for s in real["songs"]:
        copies = []
        for c in s["copies"]:
            m = c["metrics"]
            copies.append({
                "format_id": c["format_id"],
                "family": c["family"],
                "codec": c["codec"],
                "sample_rate_hz": c["sample_rate_hz"],
                "file_bitrate_kbps": r(c["file_bitrate_kbps"], 2),
                "snr_db": r(m["snr_gain_db"]),
                "lsd_ew20_db": r(m["lsd_ew20_db"], 4),
                "cutoff_hz": r(m.get("cutoff_hz"), 1),
                "lag_samples": m.get("lag_samples"),
                "low_band_snr_db": r(m.get("low_band_snr_db")),
                "high_band_snr_db": r(m.get("high_band_snr_db")),
            })
        fusions = {}
        for f in s["fusions"]:
            fm = f["metrics"]
            fusions[f["base_name"]] = {
                "method": f["method"],
                "members": f.get("members"),
                "snr_db": r(f["snr_db"], 4),
                "lsd_ew20_db": r(f["lsd_ew20_db"], 4),
                "lag_samples": fm.get("lag_samples"),
                "cutoff_hz": r(fm.get("cutoff_hz"), 1),
                "delta_snr_vs_best_single": r(f.get("delta_snr_vs_best_single"), 4),
                "delta_lsd_vs_best_single": r(f.get("delta_lsd_vs_best_single"), 4),
                "beats_best_single_snr": bool(f.get("beats_best_single_snr")),
                "beats_best_single_lsd": bool(f.get("beats_best_single_lsd")),
                "bands": [
                    {"name": b["name"], "low_hz": b["low_hz"], "high_hz": b["high_hz"],
                     "snr_db": r(b["snr_db"]), "lsd_ew_db": r(b["lsd_ew_db"], 3)}
                    for b in fm.get("bands", [])
                ],
            }
        real_songs.append({
            "id": s["song"],
            "title": s["title"],
            "uploader": s["uploader"],
            "duration_s": r(s["reference"]["duration_s"], 1),
            "reference_sample_rate_hz": s["reference"]["sample_rate_hz"],
            "reference_channels": s["reference"]["channels"],
            "n_copies": s["n_copies"],
            "rule_pair_formats": [f.split()[-1] for f in (s.get("rule_chosen_files") or [])] or None,
            "best_single_snr": {
                "format_id": s["best_single_snr"]["format_id"],
                "snr_db": r(s["best_single_snr"]["snr_db"], 4),
            },
            "best_single_lsd": {
                "format_id": s["best_single_lsd"]["format_id"],
                "lsd_ew20_db": r(s["best_single_lsd"]["lsd_ew20_db"], 4),
            },
            "copies": copies,
            "fusions": fusions,
        })

    def fusion_mean(name):
        vals = [s["fusions"][name] for s in real_songs if name in s["fusions"]]
        return (
            r(mean([v["snr_db"] for v in vals]), 4) if vals else None,
            r(mean([v["lsd_ew20_db"] for v in vals]), 4) if vals else None,
            len(vals),
        )

    rule_snr, rule_lsd, _ = fusion_mean(RULE)
    real_summary = {
        "schema_version": 1,
        "generated": generated,
        "source": "experiments/real/results.json",
        "note": "Six full real songs from one platform. Metrics are full-song after alignment and one least-squares gain. Real audio is not hosted.",
        "rule": real.get("rule"),
        "reference_check": real.get("reference_check"),
        "mean_over_six_songs": {
            "rule_blend": {"snr_db": rule_snr, "lsd_ew20_db": rule_lsd},
            "raw_aac_fmt140": {"snr_db": 19.2352, "lsd_ew20_db": 2.9630},
            "raw_opus_fmt251": {"snr_db": 17.7653, "lsd_ew20_db": 0.7117},
            "rule_pair_waveform_avg": {"snr_db": fusion_mean("rule_waveform_avg")[0], "lsd_ew20_db": fusion_mean("rule_waveform_avg")[1]},
            "all5_spectral": {"snr_db": fusion_mean("all_spectral_weighted")[0], "lsd_ew20_db": fusion_mean("all_spectral_weighted")[1]},
            "all5_waveform_avg": {"snr_db": fusion_mean("all_waveform_avg")[0], "lsd_ew20_db": fusion_mean("all_waveform_avg")[1]},
            "rule_blend_vs_best_single": {"delta_snr_db": 1.0602, "delta_lsd_db": -0.1500},
        },
        "songs": real_songs,
        "rejected": [
            {
                "id": x["song"],
                "title": x.get("title"),
                "uploader": x.get("uploader"),
                "status": x.get("status"),
                "reason": x["reference_check"].get("reason"),
                "best_format_id": x["reference_check"].get("best_format_id"),
                "best_snr_db": r(x["reference_check"].get("best_snr_db"), 2),
                "best_lsd_db": r(x["reference_check"].get("best_lsd_db"), 3),
            }
            for x in real.get("rejected", [])
        ],
        "caveats": {
            "OrhLn2XjMa8": "The reference FLAC has a decode error near 71.9 s; full-song numbers need this warning.",
            "RJzS9DuzalA": "Streams start about 2.34 s before the reference (lag -112,114 samples); the aligner uses the overlap.",
            "U0jcdVHbgcM": "Several mixing variants, especially model air-band injection and simple average, hurt tone error here.",
            "Y9CSY2Yu94Q": "Older pair restored into the same layout; not in the earlier ViSQOL subset.",
            "9f0iRfOBb6A": "Older pair restored into the same layout; not in the earlier ViSQOL subset.",
        },
    }
    write("docs/data/real.json", real_summary)

    # ----------------------------------------------------------- low-band
    lb_variants = []
    for vid, v in lowband["variants"].items():
        per_song = {}
        for sid, sv in v.get("songs", {}).items():
            per_song[sid] = {
                "snr_gain_db": r(sv["snr_gain_db"], 4),
                "lsd_ew20_db": r(sv["lsd_ew20_db"], 4),
                "delta_snr_db": r(sv["delta_snr_db"], 4),
                "delta_lsd_db": r(sv["delta_lsd_db"], 4),
                "both_win": bool(sv.get("both_win")),
                "lag_samples": sv.get("lag_samples"),
                "peak": r(sv.get("peak"), 4),
                "clip_gt_099_share": sv.get("clip_gt_099_share"),
                "bands": [
                    {"name": b["name"], "low_hz": b["low_hz"], "high_hz": b["high_hz"],
                     "snr_db": r(b["snr_db"]), "lsd_ew_db": r(b["lsd_ew_db"], 3)}
                    for b in sv.get("bands", [])
                ],
            }
        lb_variants.append({
            "id": vid,
            "description": v.get("description"),
            "mean_snr_gain_db": r(v["mean_snr_gain_db"], 4),
            "mean_lsd_ew20_db": r(v["mean_lsd_ew20_db"], 4),
            "delta_snr_db": r(v["delta_snr_db"], 4),
            "delta_lsd_db": r(v["delta_lsd_db"], 4),
            "median_delta_snr_db": r(v.get("median_delta_snr_db"), 4),
            "median_delta_lsd_db": r(v.get("median_delta_lsd_db"), 4),
            "both_metric_wins": v.get("both_metric_wins"),
            "max_abs_lag_samples": v.get("max_abs_lag_samples"),
            "per_song": per_song,
        })
    lb_best = next(v for v in lb_variants if v["id"] == "rawlow_1000")

    def rnd(obj, nd=5):
        if isinstance(obj, bool) or obj is None or isinstance(obj, str):
            return obj
        if isinstance(obj, (int, float)):
            return round(obj, nd)
        if isinstance(obj, list):
            return [rnd(x, nd) for x in obj]
        if isinstance(obj, dict):
            return {k: rnd(v, nd) for k, v in obj.items()}
        return obj

    AG_KEYS = [
        "n_tracks", "base_snr_db_mean", "base_lsd_ew20_db_mean", "base_snr_20k_db_mean",
        "base_max_true_peak_dbfs", "base_max_clipped_share_gt_099",
        "snr_db_mean", "lsd_ew20_db_mean", "snr_20k_db_mean",
        "delta_snr_db_mean", "delta_snr_ci95_track_clustered",
        "delta_lsd_db_mean", "delta_lsd_ci95_track_clustered",
        "snr_wins_vs_base", "lsd_wins_vs_base", "both_beats_base",
        "max_peak_dbfs", "max_true_peak_dbfs", "tracks_with_clipped_samples_gt_099",
        "max_clipped_share_gt_099",
    ]

    def heldout_agg(a):
        return {k: rnd(a.get(k)) for k in AG_KEYS if k in a}

    heldout_results = []
    for _, v in sorted(lowband_heldout["results"].items(), key=lambda kv: kv[1]["cutoff_hz"]):
        heldout_results.append({
            "cutoff_hz": v["cutoff_hz"],
            "all": heldout_agg(v["all"]),
            "dev": heldout_agg(v["dev"]),
            "test": heldout_agg(v["test"]),
            "delta_snr_sign_agrees_dev_test": v.get("delta_snr_sign_agrees_dev_test"),
            "delta_lsd_sign_agrees_dev_test": v.get("delta_lsd_sign_agrees_dev_test"),
        })
    heldout_primary = next(v for v in heldout_results if v["cutoff_hz"] == 1000)
    heldout_max_tp = max(
        [t["base"]["true_peak_dbfs"] for t in lowband_heldout["tracks"]]
        + [v["true_peak_dbfs"] for t in lowband_heldout["tracks"] for v in t["variants"]]
    )
    heldout_data = {
        "source": "research/experiments/lowband-heldout-results.json",
        "status": "negative - not promoted",
        "dataset": lowband_heldout.get("dataset"),
        "n_tracks": lowband_heldout.get("n_tracks"),
        "n_dev": lowband_heldout.get("n_dev"),
        "n_test": lowband_heldout.get("n_test"),
        "seconds_per_track": lowband_heldout.get("seconds_per_track"),
        "copies": lowband_heldout.get("copies"),
        "baseline": lowband_heldout.get("baseline"),
        "variant": lowband_heldout.get("variant"),
        "predeclared_primary_cutoff_hz": lowband_heldout.get("predeclared_primary_cutoff_hz"),
        "predeclared_note": lowband_heldout.get("predeclared_note"),
        "aggregation": lowband_heldout.get("aggregation"),
        "primary": heldout_primary,
        "results": heldout_results,
        "max_true_peak_dbfs": r(heldout_max_tp, 4),
        "tracks_with_clipped_samples_gt_099": sum(1 for t in lowband_heldout["tracks"] if t["base"]["clipped_share_gt_099"] > 0),
    }
    lowband_data = {
        "schema_version": 1,
        "generated": generated,
        "source": "research/experiments/low-band-results.json",
        "report": "research/reviews/low-band-experiments.md",
        "status": lowband.get("status"),
        "hypothesis": lowband.get("hypothesis"),
        "method": {
            "baseline": "preset rule blend from fmt140 AAC + fmt251 Opus (gain-matched inputs)",
            "low_source": "raw fmt140 AAC, aligned and gain-matched to the baseline before band mixing",
            "scoring": "full song, project aligner, one least-squares gain, SNR gain dB, EW-LSD <= 20 kHz, peak and clipped-sample share",
            "cutoff_sweep_hz": lowband["method"].get("cutoff_sweep_hz"),
            "partial_weights_at_500_hz": lowband["method"].get("partial_weights_at_500_hz"),
            "crossover_hz": lowband["method"].get("crossover_hz"),
        },
        "base_check_all_six_match_results_json": lowband.get("base_check", {}).get("all_six_match_experiments_real_results_json"),
        "gain_match_note": "The sweep used a gain-match workaround: raw AAC was aligned and pre-scaled to the baseline with one least-squares gain before band mixing. At the time, the production band-weighted CLI did not gain-match inputs; blending the baseline directly with raw AAC gave 23.752 dB SNR / 0.477 EW-LSD on 9f0iRfOBb6A versus 26.039 / 0.225 for the rule. src/blend.rs now applies dsp::optimal_gain to every input against source 0, with a unit test. Archived filtered rows predate the sweep and agree with it within 0.01 dB (raw AAC <1000 Hz: 20.836 vs 20.832 dB SNR).",
        "variants": lb_variants,
        "highlight": {
            "variant": "rawlow_1000",
            "mean_snr_gain_db": lb_best["mean_snr_gain_db"],
            "mean_lsd_ew20_db": lb_best["mean_lsd_ew20_db"],
            "delta_snr_db": lb_best["delta_snr_db"],
            "delta_lsd_db": lb_best["delta_lsd_db"],
            "median_delta_snr_db": lb_best["median_delta_snr_db"],
            "median_delta_lsd_db": lb_best["median_delta_lsd_db"],
            "both_metric_wins": lb_best["both_metric_wins"],
        },
        "leave_one_song_out": lowband.get("leave_one_song_out"),
        "findings": lowband.get("findings"),
        "heldout": heldout_data,
    }
    write("docs/data/lowband.json", lowband_data)

    # ------------------------------------------ open-license external test
    osr = open_set_results["summary"]
    osr_tracks = sorted(open_set_results["tracks"], key=lambda t: t["track_id"])

    def _orule(sid, summary=None):
        rset = (summary or osr)["rules"][sid]
        m = rset["methods"]["spectral-weighted"]
        w = rset["methods"]["waveform-avg"]
        return {
            "chosen_counts": rset["chosen_counts"],
            "n": m["n"],
            "n_groups": m.get("n_groups"),
            "snr_db_mean": r(m["snr_db_mean"], 3),
            "lsd_ew20_db_mean": r(m["lsd_ew20_db_mean"], 4),
            "delta_snr_vs_best_mean": r(m["delta_snr_vs_best_mean"], 3),
            "delta_snr_vs_best_median": r(m.get("delta_snr_vs_best_median"), 3),
            "delta_snr_ci95": [r(x, 3) for x in m["delta_snr_ci95_track_clustered"]],
            "delta_snr_ci95_group": [r(x, 3) for x in m.get("delta_snr_ci95_group_clustered", [])] or None,
            "delta_lsd_vs_best_mean": r(m["delta_lsd_vs_best_mean"], 4),
            "delta_lsd_vs_best_median": r(m.get("delta_lsd_vs_best_median"), 4),
            "delta_lsd_ci95": [r(x, 4) for x in m["delta_lsd_ci95_track_clustered"]],
            "delta_lsd_ci95_group": [r(x, 4) for x in m.get("delta_lsd_ci95_group_clustered", [])] or None,
            "snr_wins_vs_best": m["snr_wins_vs_best"],
            "lsd_wins_vs_best": m["lsd_wins_vs_best"],
            "both_metrics_win_vs_best": m["both_metrics_win_vs_best"],
            "max_true_peak_dbfs": r(m["max_true_peak_dbfs"], 3),
            "waveform_avg": {
                "snr_db_mean": r(w["snr_db_mean"], 3),
                "lsd_ew20_db_mean": r(w["lsd_ew20_db_mean"], 4),
                "delta_snr_vs_best_mean": r(w["delta_snr_vs_best_mean"], 3),
                "delta_lsd_vs_best_mean": r(w["delta_lsd_vs_best_mean"], 4),
                "snr_wins_vs_best": w["snr_wins_vs_best"],
                "lsd_wins_vs_best": w["lsd_wins_vs_best"],
                "both_metrics_win_vs_best": w["both_metrics_win_vs_best"],
            },
        }

    def _olb_rows(summary):
        rows = []
        for row in summary["lowband"]["results"]:
            rows.append({
                "cutoff_hz": row["cutoff_hz"], "n": row["n_tracks"],
                "n_groups": row.get("n_groups"),
                "delta_snr_db_mean": r(row["delta_snr_db_mean"], 3),
                "delta_snr_ci95": [r(x, 3) for x in row["delta_snr_ci95_track_clustered"]],
                "delta_snr_ci95_group": [r(x, 3) for x in row.get("delta_snr_ci95_group_clustered", [])] or None,
                "delta_lsd_db_mean": r(row["delta_lsd_db_mean"], 4),
                "delta_lsd_ci95": [r(x, 4) for x in row["delta_lsd_ci95_track_clustered"]],
                "delta_lsd_ci95_group": [r(x, 4) for x in row.get("delta_lsd_ci95_group_clustered", [])] or None,
                "snr_wins": row["snr_wins_vs_base"], "lsd_wins": row["lsd_wins_vs_base"],
                "both_wins": row["both_beat_base"],
                "max_true_peak_dbfs": r(row["max_true_peak_dbfs"], 3),
                "tracks_clipped": row["tracks_with_clipped_samples_gt_099"],
            })
        return rows

    orules = {sid: _orule(sid) for sid in osr["rules"]}
    olb_rows = _olb_rows(osr)
    olb_primary = next(x for x in olb_rows if x["cutoff_hz"] == 1000)
    olb_base = osr["lowband"]["baseline"]
    _cats = {}
    _otracks = []
    for t in osr_tracks:
        m = t["rules"]["rule_all_128"]["methods"]["spectral-weighted"]
        lv = next(x for x in t["lowband"]["variants"] if x["cutoff_hz"] == 1000.0)
        c = _cats.setdefault(t["category"], {"n": 0, "snr": [], "lsd": [], "both": 0, "lb_snr": [], "lb_lsd": [], "lb_both": 0})
        c["n"] += 1
        c["snr"].append(m["delta_snr_vs_best"])
        c["lsd"].append(m["delta_lsd_vs_best"])
        c["both"] += 1 if (m["beats_best_single_snr"] and m["beats_best_single_lsd"]) else 0
        c["lb_snr"].append(lv["delta_snr_db"])
        c["lb_lsd"].append(lv["delta_lsd_db"])
        c["lb_both"] += 1 if lv["both_beat_base"] else 0
        _otracks.append({
            "id": t["track_id"], "category": t["category"],
            "rule_all_128": {
                "delta_snr_vs_best": r(m["delta_snr_vs_best"], 3),
                "delta_lsd_vs_best": r(m["delta_lsd_vs_best"], 4),
                "both_metrics_win_vs_best": bool(m["beats_best_single_snr"] and m["beats_best_single_lsd"]),
            },
            "lowband_1000": {
                "delta_snr_db": r(lv["delta_snr_db"], 3),
                "delta_lsd_db": r(lv["delta_lsd_db"], 4),
                "both_beat_base": bool(lv["both_beat_base"]),
            },
        })
    ocats = [
        {"category": cat, "n": c["n"],
         "delta_snr_vs_best_mean": r(mean(c["snr"]), 3),
         "delta_lsd_vs_best_mean": r(mean(c["lsd"]), 4),
         "both_wins": c["both"],
         "lowband_1000_delta_snr_mean": r(mean(c["lb_snr"]), 3),
         "lowband_1000_delta_lsd_mean": r(mean(c["lb_lsd"]), 4),
         "lowband_1000_both_wins": c["lb_both"]}
        for cat, c in sorted(_cats.items())
    ]
    open_batches = {}
    for bname, bsum in (osr.get("batches") or {}).items():
        brules = {sid: _orule(sid, bsum) for sid in bsum["rules"]}
        b_lb_rows = _olb_rows(bsum)
        b_lb = next((x for x in b_lb_rows if x["cutoff_hz"] == 1000), None)
        open_batches[bname] = {
            "n_tracks": bsum["n_tracks"], "n_groups": bsum.get("n_groups"),
            "rules": brules,
            "rule_all_128": brules["rule_all_128"],
            "rule_aac_ff_opus_128": brules["rule_aac_ff_opus_128"],
            "variants": {k: {"snr_db_mean": r(v["snr_db_mean"], 3), "lsd_ew20_db_mean": r(v["lsd_ew20_db_mean"], 4), "n": v["n"]} for k, v in bsum["variants"].items()},
            "lowband_primary": b_lb,
            "lowband_baseline": {
                "label": bsum["lowband"]["baseline"].get("label"),
                "n_tracks": bsum["lowband"]["baseline"].get("n_tracks"),
                "snr_db_mean": r(bsum["lowband"]["baseline"].get("snr_db_mean"), 3),
                "lsd_ew20_db_mean": r(bsum["lowband"]["baseline"].get("lsd_ew20_db_mean"), 4),
            },
        }
    lic_counts = {}
    for t in open_corpus["tracks"]:
        lic_counts[t["license"]] = lic_counts.get(t["license"], 0) + 1
    open_set_data = {
        "source": "research/experiments/open-set-results.json",
        "corpus_source": "research/open/open-corpus.json",
        "corpus": open_set_results.get("corpus"),
        "audio_tracked": open_set_results.get("audio_tracked", False),
        "n_tracks": osr["n_tracks"],
        "n_groups": osr.get("n_groups"),
        "recording_groups": open_corpus["corpus"].get("recording_groups", {}),
        "seconds_per_track": open_set_results.get("seconds_per_track"),
        "licenses": lic_counts,
        "sources": open_corpus["corpus"].get("sources", []),
        "total_bytes": open_corpus["corpus"].get("total_bytes"),
        "rule_all_128": orules["rule_all_128"],
        "rules": orules,
        "variants": {k: {"snr_db_mean": r(v["snr_db_mean"], 3), "lsd_ew20_db_mean": r(v["lsd_ew20_db_mean"], 4), "n": v["n"]} for k, v in osr["variants"].items()},
        "lowband_baseline": {
            "label": olb_base.get("label"), "n_tracks": olb_base.get("n_tracks"),
            "snr_db_mean": r(olb_base.get("snr_db_mean"), 3),
            "lsd_ew20_db_mean": r(olb_base.get("lsd_ew20_db_mean"), 4),
            "max_true_peak_dbfs": r(olb_base.get("max_true_peak_dbfs"), 3),
        },
        "lowband_primary": olb_primary,
        "lowband_results": olb_rows,
        "categories": ocats,
        "tracks": _otracks,
        "batches": open_batches,
        "batch_policy": open_corpus["corpus"].get("batch_policy"),
        "ci_method": open_set_results.get("ci_method"),
        "note": f"Independent open-license FLAC tracks ({osr['n_tracks']} tracks, {osr.get('n_groups', 0)} recording groups; initial 24 plus expansion 26). Audio is not tracked; download from the manifest URLs and verify SHA-256. Track-clustered, recording-group-clustered and per-batch CIs are reported.",
    }

    # -------------------------------------------------------- progression
    def lb(vid):
        return next(v for v in lb_variants if v["id"] == vid)

    def filt(vid):
        return filtered["variants"][vid]

    def unc(vid):
        return next(v for v in uncodec["variants"] if v["id"] == vid)

    progression = [
        {
            "id": "raw-opus", "label": "Raw fmt251 Opus", "short": "Raw Opus",
            "snr_db": 17.765, "lsd_ew20_db": 0.712, "delta_snr_db": -2.530, "delta_lsd_db": 0.147,
            "status": "raw copy", "window": "full song", "source": "experiments/real/results.json",
            "note": "Best tone error among raw copies, but weak waveform SNR.",
        },
        {
            "id": "raw-aac", "label": "Raw fmt140 AAC", "short": "Raw AAC",
            "snr_db": 19.235, "lsd_ew20_db": 2.963, "delta_snr_db": -1.060, "delta_lsd_db": 2.399,
            "status": "raw copy", "window": "full song", "source": "experiments/real/results.json",
            "note": "Higher waveform SNR than raw Opus, much worse tone error; strong low band.",
        },
        {
            "id": "avg-rule-pair", "label": "Plain average (fmt140 + fmt251)", "short": "Simple average",
            "snr_db": fusion_mean("rule_waveform_avg")[0], "lsd_ew20_db": fusion_mean("rule_waveform_avg")[1],
            "delta_snr_db": r(fusion_mean("rule_waveform_avg")[0] - rule_snr, 3),
            "delta_lsd_db": r(fusion_mean("rule_waveform_avg")[1] - rule_lsd, 3),
            "status": "baseline method", "window": "full song", "source": "experiments/real/results.json",
            "note": "Higher SNR than the rule on these six songs, but worse tone error.",
        },
        {
            "id": "all5-spectral", "label": "All five copies, spectral blend", "short": "All-5 spectral",
            "snr_db": fusion_mean("all_spectral_weighted")[0], "lsd_ew20_db": fusion_mean("all_spectral_weighted")[1],
            "delta_snr_db": r(fusion_mean("all_spectral_weighted")[0] - rule_snr, 3),
            "delta_lsd_db": r(fusion_mean("all_spectral_weighted")[1] - rule_lsd, 3),
            "status": "negative", "window": "full song", "source": "experiments/real/results.json",
            "note": "Adding weaker copies (fmt139, fmt249, fmt250) pulls both metrics down on real songs.",
        },
        {
            "id": "rule-blend", "label": "Frozen rule blend (fmt140 + fmt251)", "short": "Rule blend (baseline)",
            "snr_db": rule_snr, "lsd_ew20_db": rule_lsd, "delta_snr_db": 0.0, "delta_lsd_db": 0.0,
            "status": "kept baseline", "window": "full song", "source": "experiments/real/results.json",
            "note": "Production baseline. Beats the best single copy on both metrics on 6/6 songs (+1.06 dB SNR, -0.15 dB EW-LSD).",
        },
        {
            "id": "uncodec-rule-aac", "label": "Rule blend, then UnCodec (AAC checkpoint)", "short": "Rule -> UnCodec",
            "snr_db": r(unc("uncodec_rule_aac")["mean_snr_gain_db"], 3), "lsd_ew20_db": r(unc("uncodec_rule_aac")["mean_lsd_ew20_db"], 3),
            "delta_snr_db": r(unc("uncodec_rule_aac")["mean_delta_snr_db_vs_rule"], 3),
            "delta_lsd_db": r(unc("uncodec_rule_aac")["mean_delta_lsd_ew20_db_vs_rule"], 3),
            "status": "shelved", "window": "full song", "source": "experiments/studies/uncodec.json",
            "note": "Running the model after the blend loses SNR and adds tone error; 0/6 both-metric wins.",
        },
        {
            "id": "uncodec-model-opus-raw-aac", "label": "UnCodec fmt251 + raw fmt140, then blend", "short": "UnCodec (best SNR)",
            "snr_db": r(unc("blend_uncodec251_raw140")["mean_snr_gain_db"], 3),
            "lsd_ew20_db": r(unc("blend_uncodec251_raw140")["mean_lsd_ew20_db"], 3),
            "delta_snr_db": r(unc("blend_uncodec251_raw140")["mean_delta_snr_db_vs_rule"], 3),
            "delta_lsd_db": r(unc("blend_uncodec251_raw140")["mean_delta_lsd_ew20_db_vs_rule"], 3),
            "status": "shelved", "window": "full song", "source": "experiments/studies/uncodec.json",
            "note": "Best mean-SNR UnCodec variant (4/6 both-metric wins) but still worse mean tone error than the rule. Model work is shelved.",
        },
        {
            "id": "model-air", "label": "Model Opus in 16-20 kHz only", "short": "Model air band",
            "snr_db": r(filt("air")["mean_snr_gain_db"], 3), "lsd_ew20_db": r(filt("air")["mean_lsd_ew20_db"], 3),
            "delta_snr_db": r(filt("air")["delta_snr_db"], 3), "delta_lsd_db": r(filt("air")["delta_lsd_db"], 3),
            "status": "exploratory", "window": "full song", "source": "experiments/studies/uncodec_filtered.json",
            "note": "Small SNR gain, worse mean tone error; useful only as a 16-20 kHz add-on, and it hurts U0jcdVHbgcM.",
        },
        {
            "id": "model-low500", "label": "Model AAC below 500 Hz", "short": "Model low band",
            "snr_db": r(filt("low500_model")["mean_snr_gain_db"], 3),
            "lsd_ew20_db": r(filt("low500_model")["mean_lsd_ew20_db"], 3),
            "delta_snr_db": r(filt("low500_model")["delta_snr_db"], 3),
            "delta_lsd_db": r(filt("low500_model")["delta_lsd_db"], 3),
            "status": "exploratory", "window": "full song", "source": "experiments/studies/uncodec_filtered.json",
            "note": "The model makes the low band worse on tone error; 1/6 both-metric wins.",
        },
        {
            "id": "raw-aac-low500", "label": "Raw AAC below 500 Hz", "short": "Raw AAC <500 Hz",
            "snr_db": lb("rawlow_500")["mean_snr_gain_db"], "lsd_ew20_db": lb("rawlow_500")["mean_lsd_ew20_db"],
            "delta_snr_db": lb("rawlow_500")["delta_snr_db"], "delta_lsd_db": lb("rawlow_500")["delta_lsd_db"],
            "status": "exploratory", "window": "full song", "source": "research/experiments/low-band-results.json",
            "note": "First sign that the raw AAC copy, not the model, carries the low-band gain; 5/6 both-metric wins.",
        },
        {
            "id": "raw-aac-low1000", "label": "Raw AAC below 1000 Hz", "short": "Raw AAC <1000 Hz",
            "snr_db": lb("rawlow_1000")["mean_snr_gain_db"], "lsd_ew20_db": lb("rawlow_1000")["mean_lsd_ew20_db"],
            "delta_snr_db": lb("rawlow_1000")["delta_snr_db"], "delta_lsd_db": lb("rawlow_1000")["delta_lsd_db"],
            "status": "exploratory", "window": "full song", "source": "research/experiments/low-band-results.json",
            "note": "Best cutoff in the sweep: +0.537 dB SNR, -0.0140 dB EW-LSD, median +0.440 / -0.0158, 5/6 both-metric wins. Tuned on the same six songs; not promoted.",
        },
        {
            "id": "raw-aac-low1000-air", "label": "Raw AAC <1000 Hz + model Opus air", "short": "Raw AAC <1k + model air",
            "snr_db": r(filt("rawlow1000_air")["mean_snr_gain_db"], 3),
            "lsd_ew20_db": r(filt("rawlow1000_air")["mean_lsd_ew20_db"], 3),
            "delta_snr_db": r(filt("rawlow1000_air")["delta_snr_db"], 3),
            "delta_lsd_db": r(filt("rawlow1000_air")["delta_lsd_db"], 3),
            "status": "exploratory", "window": "full song", "source": "experiments/studies/uncodec_filtered.json",
            "note": "Highest mean SNR (20.877) but the model air band erases most of the tone gain (U0 loses 0.060 dB).",
        },
        {
            "id": "refblend-real", "label": "refblend selector (30 s real clips)", "short": "refblend (30 s clips)",
            "snr_db": 21.017, "lsd_ew20_db": 0.460, "delta_snr_db": 0.032, "delta_lsd_db": -0.005,
            "status": "study tool", "window": "30 s clip (30-60 s)",
            "source": "experiments/studies/refblend.json",
            "note": "Reference-free selection: rule 20.986 / 0.465 -> selected 21.017 / 0.460, 3/6 both-metric wins. Different clip window; not comparable with full-song rows.",
        },
    ]

    # ---------------------------------------------------- plain-language digest
    def waveform_pct(delta_snr_db: float) -> dict:
        if abs(delta_snr_db) < 1e-12:
            return {"pct": 0.0, "direction": "same", "ratio": 1.0}
        ratio = 10.0 ** (-delta_snr_db / 10.0)
        if ratio > 1.0:
            return {"pct": round((ratio - 1.0) * 100.0, 1), "direction": "more", "ratio": round(ratio, 3)}
        return {"pct": round((1.0 - ratio) * 100.0, 1), "direction": "less", "ratio": round(ratio, 3)}

    def tone_pct(delta_lsd_db: float) -> dict:
        if abs(delta_lsd_db) < 1e-12:
            return {"pct": 0.0, "direction": "same", "ratio": 1.0}
        ratio = 10.0 ** (delta_lsd_db / 20.0)
        if ratio > 1.0:
            return {"pct": round((ratio - 1.0) * 100.0, 2), "direction": "more", "ratio": round(ratio, 3)}
        return {"pct": round((1.0 - ratio) * 100.0, 2), "direction": "less", "ratio": round(ratio, 3)}

    def win_rate(wins: int, n: int) -> dict:
        if not n:
            return {"wins": wins, "n": n, "pct": None, "text": "—"}
        pct = int(100.0 * wins / n + 0.5)
        return {"wins": wins, "n": n, "pct": pct, "text": f"{wins}/{n} ({pct}%)"}

    def comparison_row(dataset: str, comparison: str, delta_snr_db: float, delta_lsd_db: float, wins: int, n: int) -> dict:
        return {
            "dataset": dataset, "comparison": comparison,
            "waveform": waveform_pct(delta_snr_db), "tone": tone_pct(delta_lsd_db),
            "wins_both": win_rate(wins, n),
        }

    real_rule_fusions = [s["fusions"]["rule_spectral_weighted"] for s in real_songs]
    real_rule_dsnr = mean([f["delta_snr_vs_best_single"] for f in real_rule_fusions])
    real_rule_dlsd = mean([f["delta_lsd_vs_best_single"] for f in real_rule_fusions])
    real_rule_both = sum(1 for f in real_rule_fusions if f["beats_best_single_snr"] and f["beats_best_single_lsd"])

    mix_sets = {x["id"]: x for x in mix["sets"]}
    m_all = mix_sets["rule_all_128"]["methods"]["spectral-weighted"]
    m_aac = mix_sets["rule_aac_ff_opus_128"]["methods"]["spectral-weighted"]
    mix_both = {}
    for line in jloadl("experiments/studies/mix_rows.jsonl"):
        if line.get("method") != "spectral-weighted" or not line.get("rule"):
            continue
        sid = line.get("set_id")
        if sid in ("rule_all_128", "rule_aac_ff_opus_128"):
            mix_both.setdefault(sid, 0)
            if line.get("beats_best_snr") and line.get("beats_best_lsd"):
                mix_both[sid] += 1
    n_ctrl = mix.get("n_tracks", 30)
    open_pair = osr["rules"]["rule_aac_ff_opus_128"]["methods"]["spectral-weighted"]
    open_all = osr["rules"]["rule_all_128"]["methods"]["spectral-weighted"]

    open_label = f"{osr['n_tracks']} open-license tracks"
    digest_comparisons = [
        comparison_row("Six real songs", "Frozen rule (AAC + Opus) vs best single copy", real_rule_dsnr, real_rule_dlsd, real_rule_both, len(real_songs)),
        comparison_row("30 controlled tracks", "Fixed-profile rule (MP3 + Opus, 128k) vs best member", m_all["delta_snr_vs_best_mean"], m_all["delta_lsd_vs_best_mean"], mix_both.get("rule_all_128", 0), n_ctrl),
        comparison_row("30 controlled tracks", "AAC (ffmpeg) + Opus pair vs best member", m_aac["delta_snr_vs_best_mean"], m_aac["delta_lsd_vs_best_mean"], mix_both.get("rule_aac_ff_opus_128", 0), n_ctrl),
        comparison_row(open_label, "AAC (ffmpeg) + Opus pair vs best member", open_pair["delta_snr_vs_best_mean"], open_pair["delta_lsd_vs_best_mean"], open_pair["both_metrics_win_vs_best"], osr["n_tracks"]),
        comparison_row(open_label, "Generic rule (MP3 + Opus, fixed profile) vs best member", open_all["delta_snr_vs_best_mean"], open_all["delta_lsd_vs_best_mean"], open_all["both_metrics_win_vs_best"], osr["n_tracks"]),
        comparison_row("30 controlled tracks", "Raw-AAC low band (<1000 Hz) vs frozen rule", heldout_primary["all"]["delta_snr_db_mean"], heldout_primary["all"]["delta_lsd_db_mean"], heldout_primary["all"]["both_beats_base"], n_ctrl),
        comparison_row(open_label, "Raw-AAC low band (<1000 Hz) vs AAC + Opus rule", olb_primary["delta_snr_db_mean"], olb_primary["delta_lsd_db_mean"], olb_primary["both_wins"], osr["n_tracks"]),
    ]

    def codec_summary(means: dict, labels: dict) -> dict:
        best_wf = max(means, key=lambda k: means[k][0])
        best_tone = min(means, key=lambda k: means[k][1])
        rows_out = []
        for k in sorted(means, key=lambda k: -means[k][0]):
            snr_v, lsd_v = means[k]
            rows_out.append({
                "key": k, "label": labels.get(k, k),
                "snr_db": r(snr_v, 3), "lsd_ew20_db": r(lsd_v, 4),
                "waveform_vs_best": waveform_pct(snr_v - means[best_wf][0]),
                "tone_vs_best": tone_pct(lsd_v - means[best_tone][1]),
                "best_waveform": k == best_wf, "best_tone": k == best_tone,
            })
        return {"best_waveform": labels.get(best_wf, best_wf), "best_tone": labels.get(best_tone, best_tone), "rows": rows_out}

    codec_labels = {
        "aac_fdk_128": "AAC (FDK encoder)", "mp3_128": "MP3",
        "aac_ff_128": "AAC (ffmpeg encoder)", "vorbis_128": "Vorbis", "opus_128": "Opus",
    }
    open_codec_means = {k: (v["snr_db_mean"], v["lsd_ew20_db_mean"]) for k, v in osr["variants"].items()}
    ctrl_acc = {}
    for e in profiles["all_entries"]:
        if e.get("source") == "controlled_validation_lossy" and e.get("target_kbps") == 128:
            key = str(e.get("label", "")).split()[-1]
            a = ctrl_acc.setdefault(key, {"n": 0, "snr": 0.0, "lsd": 0.0})
            a["n"] += 1
            a["snr"] += e["snr_db"]
            a["lsd"] += e["lsd_ew20_db"]
    ctrl_codec_means = {k: (v["snr"] / v["n"], v["lsd"] / v["n"]) for k, v in ctrl_acc.items() if k in codec_labels}
    real_codec_means = {
        "AAC (fmt140)": (real_summary["mean_over_six_songs"]["raw_aac_fmt140"]["snr_db"], real_summary["mean_over_six_songs"]["raw_aac_fmt140"]["lsd_ew20_db"]),
        "Opus (fmt251)": (real_summary["mean_over_six_songs"]["raw_opus_fmt251"]["snr_db"], real_summary["mean_over_six_songs"]["raw_opus_fmt251"]["lsd_ew20_db"]),
    }
    all5_prog = next(p for p in progression if p["id"] == "all5-spectral")
    avg_prog = next(p for p in progression if p["id"] == "avg-rule-pair")
    unc_prog = next(p for p in progression if p["id"] == "uncodec-model-opus-raw-aac")
    digest_extras = {
        "all_five_vs_rule": {"waveform": waveform_pct(all5_prog["snr_db"] - rule_snr), "tone": tone_pct(all5_prog["lsd_ew20_db"] - rule_lsd)},
        "plain_average_vs_rule": {"waveform": waveform_pct(avg_prog["snr_db"] - rule_snr), "tone": tone_pct(avg_prog["lsd_ew20_db"] - rule_lsd)},
        "uncodec_best_vs_rule": {"waveform": waveform_pct(unc_prog["snr_db"] - rule_snr), "tone": tone_pct(unc_prog["lsd_ew20_db"] - rule_lsd)},
    }
    digest_open_batches = []
    for bname, blabel in [("initial", "Initial 24 tracks"), ("expansion", "Expansion 26 tracks")]:
        b = open_batches.get(bname)
        if not b:
            continue
        bp = b["rule_aac_ff_opus_128"]
        bg = b["rule_all_128"]
        digest_open_batches.append({
            "batch": bname, "label": blabel, "n_tracks": b["n_tracks"], "n_groups": b["n_groups"],
            "pair": {
                "snr_db": bp["delta_snr_vs_best_mean"], "lsd_db": bp["delta_lsd_vs_best_mean"],
                "waveform": waveform_pct(bp["delta_snr_vs_best_mean"]),
                "tone": tone_pct(bp["delta_lsd_vs_best_mean"]),
                "wins_both": win_rate(bp["both_metrics_win_vs_best"], b["n_tracks"]),
                "group_snr_ci": bp.get("delta_snr_ci95_group"),
                "group_lsd_ci": bp.get("delta_lsd_ci95_group"),
            },
            "generic": {
                "snr_db": bg["delta_snr_vs_best_mean"], "lsd_db": bg["delta_lsd_vs_best_mean"],
                "waveform": waveform_pct(bg["delta_snr_vs_best_mean"]),
                "tone": tone_pct(bg["delta_lsd_vs_best_mean"]),
                "wins_both": win_rate(bg["both_metrics_win_vs_best"], b["n_tracks"]),
            },
        })

    real_means = real_summary["mean_over_six_songs"]

    def yt_exp(situation: str, dataset: str, dsnr: float, dlsd: float, wins: int, n: int, note: str = "") -> dict:
        return {
            "situation": situation, "dataset": dataset,
            "snr_db": r(dsnr, 3), "lsd_db": r(dlsd, 4),
            "waveform": waveform_pct(dsnr), "tone": tone_pct(dlsd),
            "wins_both": win_rate(wins, n), "note": note,
        }

    yt_expected = [
        yt_exp("One yt-dlp copy only", "No second copy", 0.0, 0.0, 0, 0,
                "WaveLoom needs two copies from different codec families. One file gives no gain."),
        yt_exp("Frozen rule: 140 + 251", "6 real YouTube songs", real_rule_dsnr, real_rule_dlsd, real_rule_both, len(real_songs)),
        yt_exp("AAC (ffmpeg) + Opus pair", "30 controlled tracks", m_aac["delta_snr_vs_best_mean"], m_aac["delta_lsd_vs_best_mean"], mix_both.get("rule_aac_ff_opus_128", 0), n_ctrl),
        yt_exp("AAC (ffmpeg) + Opus pair", open_label, open_pair["delta_snr_vs_best_mean"], open_pair["delta_lsd_vs_best_mean"], open_pair["both_metrics_win_vs_best"], osr["n_tracks"]),
    ]
    yt_raw = []
    for key, label in [("raw_aac_fmt140", "Raw 140 AAC"), ("raw_opus_fmt251", "Raw 251 Opus")]:
        v = real_means[key]
        yt_raw.append({
            "label": label, "snr_db": r(v["snr_db"], 3), "lsd_ew20_db": r(v["lsd_ew20_db"], 4),
            "waveform_vs_rule": waveform_pct(v["snr_db"] - rule_snr),
            "tone_vs_rule": tone_pct(v["lsd_ew20_db"] - rule_lsd),
        })
    yt_raw.append({
        "label": "Frozen rule (140 + 251)", "snr_db": r(rule_snr, 3), "lsd_ew20_db": r(rule_lsd, 4),
        "waveform_vs_rule": waveform_pct(0.0), "tone_vs_rule": tone_pct(0.0),
    })

    digest = {
        "comparisons": digest_comparisons,
        "codecs": {
            "real": codec_summary(real_codec_means, {}),
            "controlled": codec_summary(ctrl_codec_means, codec_labels),
            "open": codec_summary(open_codec_means, codec_labels),
        },
        "extras": digest_extras,
        "open_batches": digest_open_batches,
        "yt_dlp": {
            "checked_on": yt_dlp.get("checked_on"),
            "version": yt_dlp.get("yt_dlp_version"),
            "js_runtime": yt_dlp.get("js_runtime"),
            "js_runtime_note": yt_dlp.get("js_runtime_note"),
            "formats": yt_dlp.get("formats", []),
            "conversion_note": yt_dlp.get("conversion_note"),
            "raw_single": yt_raw,
            "expected": yt_expected,
        },
    }

    summary = {
        "schema_version": 1,
        "generated": generated,
        "project": "WaveLoom",
        "tagline": "A research atlas of algorithmic audio reconstruction.",
        "repo": "https://github.com/AlecMcCutcheon/waveloom",
        "baseline": {
            "label": "Frozen rule blend (fmt140 AAC + fmt251 Opus, spectral-weighted)",
            "n_songs": 6,
            "snr_db": rule_snr,
            "lsd_ew20_db": rule_lsd,
        },
        "cards": [
            {
                "kicker": "Production baseline", "value": f"{rule_snr:.2f} dB",
                "unit": "mean SNR over six real songs",
                "detail": f"EW-LSD {rule_lsd:.3f} dB. Beats the best single copy on both metrics on 6/6 songs (+1.06 dB SNR, -0.15 dB EW-LSD).",
                "href": "paper.html#real-songs",
            },
            {
                "kicker": "Open-set low-band test", "value": f"{olb_primary['delta_snr_db_mean']:+.2f} dB",
                "unit": f"Δ SNR at 1000 Hz, {osr['n_tracks']} open-license tracks",
                "detail": f"Raw AAC below 1000 Hz failed on tone error: Δ EW-LSD {olb_primary['delta_lsd_db_mean']:+.3f} dB (CI {olb_primary['delta_lsd_ci95'][0]:+.3f} to {olb_primary['delta_lsd_ci95'][1]:+.3f}; group CI {olb_primary['delta_lsd_ci95_group'][0]:+.3f} to {olb_primary['delta_lsd_ci95_group'][1]:+.3f}), while mean Δ SNR was near zero ({olb_primary['delta_snr_db_mean']:+.2f} dB, CI {olb_primary['delta_snr_ci95'][0]:+.2f} to {olb_primary['delta_snr_ci95'][1]:+.2f}), {olb_primary['both_wins']}/{osr['n_tracks']} both-metric wins. Controlled 30-track test also failed (Δ SNR {heldout_primary['all']['delta_snr_db_mean']:+.2f} dB, {heldout_primary['all']['both_beats_base']}/30 both). Not promoted.",
                "href": "experiments.html#open-set",
            },
            {
                "kicker": "Neural model (shelved)", "value": "+0.149 dB",
                "unit": "best UnCodec variant, mean SNR",
                "detail": "No UnCodec variant beats the rule blend on both mean metrics. Best mean-SNR variant wins both metrics on 4/6 songs but has worse mean EW-LSD (+0.013 dB). Results are archived; no model code or weights are in the product.",
                "href": "experiments.html#uncodec",
            },
            {
                "kicker": "Evidence base", "value": f"6 + 30 + {osr['n_tracks']}",
                "unit": "real songs | controlled | open tracks",
                "detail": f"Plus one 12 s synthetic sample. {osr['n_tracks']} open-license FLAC tracks in {osr.get('n_groups', 0)} recording groups ({', '.join(f'{v} {k}' for k, v in sorted(lic_counts.items(), key=lambda kv: (-kv[1], kv[0])))}), tested on 20 s clips; audio is not tracked. 0 real-song audio files published.",
                "href": "data.html",
            },
        ],
        "progression": progression,
        "digest": digest,
        "findings": [
            {
                "title": "More copies are not automatically better",
                "text": "Averaging helps when the copies are strong and carry different errors. On the real songs, blending all five copies was worse than blending the rule pair (all-5 spectral 17.54 dB SNR / 0.690 EW-LSD vs rule 20.30 / 0.565). Adding weak copies pulls the result down.",
                "href": "experiments.html#stage-simple-average",
            },
            {
                "title": "Codec strengths are band-dependent and repeat",
                "text": "AAC is strong below 500 Hz; Opus has wider bandwidth and much lower high-band tone error. The same ordering appears across 30 controlled tracks and six real platform copies, so mixing has a physical basis.",
                "href": "experiments.html#bands",
            },
            {
                "title": "Neural restoration did not beat the rule",
                "text": "UnCodec cut raw AAC tone error from 2.96 to 1.06 dB but lowered waveform SNR and stayed below the rule. Running it after the blend lost SNR. The one useful piece was a small 16-20 kHz air add-on. Model work is shelved.",
                "href": "experiments.html#uncodec",
            },
            {
                "title": "Raw AAC lows failed the held-out test",
                "text": f"The six-song sweep looked positive at 1000 Hz (+0.537 dB SNR), but on 30 controlled tracks the same variant lost on both metrics: ΔSNR {heldout_primary['all']['delta_snr_db_mean']:+.3f} dB (95% CI [{heldout_primary['all']['delta_snr_ci95_track_clustered'][0]:+.3f}, {heldout_primary['all']['delta_snr_ci95_track_clustered'][1]:+.3f}]), ΔEW-LSD {heldout_primary['all']['delta_lsd_db_mean']:+.4f} dB, {heldout_primary['all']['both_beats_base']}/30 both-metric wins. Frozen rule stays in production.",
                "href": "experiments.html#low-band-heldout",
            },
            {
                "title": f"Open-license test on {osr['n_tracks']} tracks in {osr.get('n_groups', 0)} recording groups",
                "text": f"On {osr['n_tracks']} independent open-license tracks ({osr.get('n_groups', 0)} recording groups; 24 initial plus 26 expansion from 22 new groups), fixed profiles picked MP3+Opus on {osr['n_tracks']}/{osr['n_tracks']}. The rule beat the best member per metric on {orules['rule_all_128']['both_metrics_win_vs_best']}/{osr['n_tracks']} tracks and lowered mean tone error (ΔEW-LSD {orules['rule_all_128']['delta_lsd_vs_best_mean']:+.3f} dB; track CI {orules['rule_all_128']['delta_lsd_ci95'][0]:+.3f} to {orules['rule_all_128']['delta_lsd_ci95'][1]:+.3f}, recording-group CI {orules['rule_all_128']['delta_lsd_ci95_group'][0]:+.3f} to {orules['rule_all_128']['delta_lsd_ci95_group'][1]:+.3f}, includes zero), but mean ΔSNR was {orules['rule_all_128']['delta_snr_vs_best_mean']:+.2f} dB (CI {orules['rule_all_128']['delta_snr_ci95'][0]:+.2f} to {orules['rule_all_128']['delta_snr_ci95'][1]:+.2f}; group CI {orules['rule_all_128']['delta_snr_ci95_group'][0]:+.2f} to {orules['rule_all_128']['delta_snr_ci95_group'][1]:+.2f}; median {orules['rule_all_128']['delta_snr_vs_best_median']:+.2f} dB). The AAC ffmpeg + Opus pair (same pairing as rule-v1, on 128k proxies) won both metrics on {orules['rule_aac_ff_opus_128']['both_metrics_win_vs_best']}/{osr['n_tracks']} tracks (ΔSNR {orules['rule_aac_ff_opus_128']['delta_snr_vs_best_mean']:+.2f} dB, group CI {orules['rule_aac_ff_opus_128']['delta_snr_ci95_group'][0]:+.2f} to {orules['rule_aac_ff_opus_128']['delta_snr_ci95_group'][1]:+.2f}; ΔEW-LSD {orules['rule_aac_ff_opus_128']['delta_lsd_vs_best_mean']:+.3f} dB, group CI {orules['rule_aac_ff_opus_128']['delta_lsd_ci95_group'][0]:+.3f} to {orules['rule_aac_ff_opus_128']['delta_lsd_ci95_group'][1]:+.3f}, tone gain confirmed at group level). Raw AAC below 1000 Hz failed on tone error (ΔEW-LSD {olb_primary['delta_lsd_db_mean']:+.3f} dB, group CI {olb_primary['delta_lsd_ci95_group'][0]:+.3f} to {olb_primary['delta_lsd_ci95_group'][1]:+.3f}); mean ΔSNR was near zero ({olb_primary['delta_snr_db_mean']:+.2f} dB, group CI {olb_primary['delta_snr_ci95_group'][0]:+.2f} to {olb_primary['delta_snr_ci95_group'][1]:+.2f}), {olb_primary['both_wins']}/{osr['n_tracks']} both wins.",
                "href": "experiments.html#open-set",
            },
            {
                "title": "Learned weights raised proxies but not real platform songs",
                "text": "RuleNet and its larger, bounded and multi-level variants improved held-out clips but did not beat the frozen rule on real songs. The predeclared TVLocal-38 time-varying model passed the locked U_direct mean thresholds (+0.98 dB SNR / -0.028 dB EW-LSD, 24/30 both) but failed the automatic failure margin on one group (Jared Sagar: delta EW-LSD +0.01088 dB > +0.010 dB). The locked test loop also had a block-count bug. Validation-only diagnostics passed D1-D7 checks: spectral and block/packet feature removal met the predeclared loss rule, local removal did not; no block duration or smoothing setting met its rule (BF=47 stays); the safe-ladder primary gate was not supported (+0.0201 dB SNR, 2/25 both, selected the rule 23/25). rule-v1 stays in production; the corrected loop is not validated on locked or fresh data, and no listener responses exist.",
                "href": "experiments.html#validation-diagnostics",
            },
            {
                "title": "Codec-damage map: local headroom is large, blind gain is small",
                "text": "On the 50 open clips, a reference-informed per-cell oracle reached +2.15 dB SNR / -0.060 dB EW-LSD (50/50 both), while the best blind predicted damage map captured +0.21 dB / -0.011 dB (43/50 both). The same 50 clips chose features and scored it. An exploratory check on 30 already-open U_direct tracks (diagnostic STFT metric) gained +0.45 dB / -0.031 dB (29/30 both); it is not a clean held-out test and is not promoted.",
                "href": "paper.html#codec-damage",
            },
            {
                "title": "Residuals are weakly correlated overall, more aligned at the top",
                "text": "On 50 open clips the complex AAC-Opus residual correlation is +0.023 overall and +0.042 per band, but +0.377 in 16-20 kHz. That lowers the equal-power bound from +3 dB to +2.90 dB and is the reverse of the predicted low-band pattern. Transient-minus-steady correlation includes zero, and simple Mid/Side blending lost to L/R on both metrics.",
                "href": "open-questions.html#hypotheses",
            },
        ],
        "datasets": {
            "real_songs": 6, "real_rejected": 1, "controlled_tracks": 30,
            "open_tracks": osr["n_tracks"], "open_bytes": open_corpus["corpus"].get("total_bytes"),
            "open_licenses": lic_counts,
            "controlled_lossy_rows": sum(1 for e in profiles["all_entries"] if e["source"] == "controlled_validation_lossy"),
            "controlled_lossy_rows_reported": 570, "controlled_anchor_rows": 300,
            "profile_tracks": profiles.get("n_tracks"), "profile_entries": profiles.get("n_entries"),
            "refblend_cases": 66, "refblend_unique_tracks": 36,
            "synthetic_tracks": 1, "synthetic_seconds": 12.0,
            "listening_responses": 0,
        },
        "low_band": {
            "cutoff_hz": 1000, "delta_snr_db": lb_best["delta_snr_db"], "delta_lsd_db": lb_best["delta_lsd_db"],
            "median_delta_snr_db": lb_best["median_delta_snr_db"], "median_delta_lsd_db": lb_best["median_delta_lsd_db"],
            "wins_both": lb_best["both_metric_wins"], "n": 6,
            "loso_cutoff_every_fold_hz": 1000,
        },
        "low_band_heldout": {
            "cutoff_hz": 1000,
            "n_tracks": lowband_heldout.get("n_tracks"),
            "n_dev": lowband_heldout.get("n_dev"),
            "n_test": lowband_heldout.get("n_test"),
            "delta_snr_db": heldout_primary["all"]["delta_snr_db_mean"],
            "delta_snr_ci95": heldout_primary["all"]["delta_snr_ci95_track_clustered"],
            "delta_lsd_db": heldout_primary["all"]["delta_lsd_db_mean"],
            "delta_lsd_ci95": heldout_primary["all"]["delta_lsd_ci95_track_clustered"],
            "wins_both": heldout_primary["all"]["both_beats_base"],
            "snr_wins": heldout_primary["all"]["snr_wins_vs_base"],
            "lsd_wins": heldout_primary["all"]["lsd_wins_vs_base"],
            "test_delta_snr_db": heldout_primary["test"]["delta_snr_db_mean"],
            "test_delta_snr_ci95": heldout_primary["test"]["delta_snr_ci95_track_clustered"],
            "test_delta_lsd_db": heldout_primary["test"]["delta_lsd_db_mean"],
            "test_both_wins": heldout_primary["test"]["both_beats_base"],
            "max_true_peak_dbfs": heldout_data["max_true_peak_dbfs"],
            "split_source": "MUSDB18-CC30 controlled tracks, 15 dev / 15 test",
        },
        "open_set": open_set_data,
        "sources": {
            "real": "docs/data/real.json",
            "lowband": "docs/data/lowband.json",
            "methods": "docs/data/methods.json",
            "bands": "docs/data/bands.json",
            "codec_profiles": "docs/data/codec-profiles.json",
            "studies": "docs/data/studies.json",
            "reviews": "docs/data/reviews.json",
            "audio_tests": "docs/data/audio-tests.json",
        },
    }
    write("docs/data/summary.json", summary)

    # ---------------------------------------------------------------- bands
    def band_mean_from_real(select_copy):
        acc = {}
        n = 0
        for s in real["songs"]:
            for c in s["copies"]:
                if not select_copy(c):
                    continue
                n += 1
                for b in c["metrics"]["bands"]:
                    a = acc.setdefault(b["name"], {"snr": [], "lsd": [], "low_hz": b["low_hz"], "high_hz": b["high_hz"]})
                    a["snr"].append(b["snr_db"])
                    a["lsd"].append(b["lsd_ew_db"])
        return [
            {"name": k, "low_hz": v["low_hz"], "high_hz": v["high_hz"],
             "snr_db": r(mean(v["snr"])), "lsd_ew_db": r(mean(v["lsd"]), 3)}
            for k, v in acc.items()
        ], n

    def band_mean_from_fusion(name):
        acc = {}
        n = 0
        for s in real["songs"]:
            for f in s["fusions"]:
                if f["base_name"] != name:
                    continue
                n += 1
                for b in f["metrics"]["bands"]:
                    a = acc.setdefault(b["name"], {"snr": [], "lsd": [], "low_hz": b["low_hz"], "high_hz": b["high_hz"]})
                    a["snr"].append(b["snr_db"])
                    a["lsd"].append(b["lsd_ew_db"])
        return [
            {"name": k, "low_hz": v["low_hz"], "high_hz": v["high_hz"],
             "snr_db": r(mean(v["snr"])), "lsd_ew_db": r(mean(v["lsd"]), 3)}
            for k, v in acc.items()
        ], n

    def band_mean_from_lowband(vid):
        acc = {}
        n = 0
        for s, sv in lowband["variants"][vid]["songs"].items():
            n += 1
            for b in sv["bands"]:
                a = acc.setdefault(b["name"], {"snr": [], "lsd": [], "low_hz": b["low_hz"], "high_hz": b["high_hz"]})
                a["snr"].append(b["snr_db"])
                a["lsd"].append(b["lsd_ew_db"])
        return [
            {"name": k, "low_hz": v["low_hz"], "high_hz": v["high_hz"],
             "snr_db": r(mean(v["snr"])), "lsd_ew_db": r(mean(v["lsd"]), 3)}
            for k, v in acc.items()
        ], n

    real_bands = {}
    for key, sel in [
        ("raw_aac_fmt140", lambda c: c["format_id"] == "140"),
        ("raw_opus_fmt251", lambda c: c["format_id"] == "251"),
    ]:
        bands, n = band_mean_from_real(sel)
        real_bands[key] = {"n_copies": n, "bands": bands}
    for key, fn in [("rule_blend", RULE), ("rule_average", "rule_waveform_avg")]:
        bands, n = band_mean_from_fusion(fn)
        real_bands[key] = {"n_songs": n, "bands": bands}
    bands, n = band_mean_from_lowband("rawlow_1000")
    real_bands["raw_aac_low1000"] = {"n_songs": n, "bands": bands}

    # controlled 128 codec band profiles from profiles.json
    ctrl_variants = ["aac_ff_128", "aac_fdk_128", "opus_128", "mp3_128", "vorbis_128"]
    ctrl_bands = {}
    for vid in ctrl_variants:
        entries = [e for e in profiles["all_entries"] if e["source"] == "controlled_validation_lossy" and e["label"].endswith(" " + vid)]
        acc = {}
        for e in entries:
            for b in e["bands"]:
                a = acc.setdefault(b["name"], {"snr": [], "lsd": [], "low_hz": b["low_hz"], "high_hz": b["high_hz"]})
                a["snr"].append(b["snr_db"])
                a["lsd"].append(b["lsd_ew_db"])
        ctrl_bands[vid] = {
            "n_tracks": len(entries),
            "bands": [
                {"name": k, "low_hz": v["low_hz"], "high_hz": v["high_hz"],
                 "snr_db": r(mean(v["snr"])), "lsd_ew_db": r(mean(v["lsd"]), 3)}
                for k, v in acc.items()
            ],
        }
    write("docs/data/bands.json", {
        "schema_version": 1,
        "generated": generated,
        "note": "Mean per-band SNR and EW-LSD. Real rows are full-song means over six songs; controlled rows are 20 s clips over 30 tracks. Band energy weighting differs by song, so compare rows within a group.",
        "real": real_bands,
        "controlled_128": ctrl_bands,
        "controlled_128_note": "Rule rows use leave-one-track-out family profiles (150/150 replayed); dev-only profiles reproduce 75/75 locked test-track choices. The 30 controlled tracks are still one corpus; see MB-01.",
    })

    # -------------------------------------------------------- codec profiles
    with open(ROOT / "experiments/validation/results/variant_summary.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    controlled = []
    for row in rows:
        def f(k):
            v = row.get(k, "")
            return None if v in ("", None) else float(v)
        controlled.append({
            "encode_id": row["encode_id"], "codec": row["codec"], "encoder": row["encoder"],
            "target_kbps": int(float(row["target_kbps"])) if row.get("target_kbps") else None,
            "anchor": row["anchor"].strip().lower() == "true",
            "sample_rate_hz": int(float(row["sample_rate_hz"])) if row.get("sample_rate_hz") else None,
            "file_bitrate_kbps": r(f("file_bitrate_kbps_mean"), 1),
            "snr_db": r(f("snr_mean")),
            "lsd_ew20_db": r(f("lsd_ew20_mean")),
            "lsd_ew16_db": r(f("lsd_ew16_mean")),
            "cutoff_hz": r(f("cutoff_mean"), 0),
            "side_snr_db": r(f("side_snr_mean")),
            "transient_snr_db": r(f("transient_snr_mean")),
            "true_peak_dbfs": r(f("true_peak_mean")),
            "stereo_corr": r(f("stereo_corr_est_mean")),
        })

    def spread(target):
        grp = [c for c in controlled if not c["anchor"] and c["target_kbps"] == target]
        out = {}
        for key in ("snr_db", "lsd_ew20_db", "cutoff_hz"):
            vals = [c[key] for c in grp if c[key] is not None]
            out[key] = {"min": min(vals), "max": max(vals), "spread": r(max(vals) - min(vals), 2)}
        out["n"] = len(grp)
        return out

    fam128 = profiles.get("family_profiles_128", {})
    write("docs/data/codec-profiles.json", {
        "schema_version": 1,
        "generated": generated,
        "note": "Controlled matrix: 30 MUSDB18-HQ tracks, first 20 s, direct encodes from the FLAC reference. Academic/non-commercial source audio is not hosted. These absolute values are not comparable to the six real platform songs.",
        "controlled": controlled,
        "spread_by_target_kbps": {"128": spread(128), "160": spread(160)},
        "family_profiles_128": fam128,
        "real_family_profiles": profiles.get("real_family_profiles"),
        "profile_counts": {"tracks": profiles.get("n_tracks"), "entries": profiles.get("n_entries"),
                           "controlled_entries": 570, "real_entries": 30},
        "real_copy_note": "Real family profiles pool all available platform copies of the six songs: AAC fmt139/140, Opus fmt249/250/251.",
    })

    # ------------------------------------------------------------- studies
    unc_variants = []
    for v in uncodec["variants"]:
        unc_variants.append({
            "id": v["id"], "group": v.get("group"), "description": v.get("description"),
            "n": v.get("n"), "mean_snr_gain_db": r(v["mean_snr_gain_db"], 4),
            "mean_lsd_ew20_db": r(v["mean_lsd_ew20_db"], 4),
            "delta_snr_db": r(v["mean_delta_snr_db_vs_rule"], 4),
            "delta_lsd_db": r(v["mean_delta_lsd_ew20_db_vs_rule"], 4),
            "wins_snr": v.get("wins_snr_vs_rule"), "wins_lsd": v.get("wins_lsd_vs_rule"),
            "wins_both": v.get("wins_both_vs_rule"),
            "mean_cutoff_hz": r(v.get("mean_cutoff_hz"), 0),
            "min_cutoff_hz": r(v.get("min_cutoff_hz"), 0), "max_cutoff_hz": r(v.get("max_cutoff_hz"), 0),
            "mean_low_band_snr_db": r(v.get("mean_low_band_snr_db")),
            "mean_high_band_snr_db": r(v.get("mean_high_band_snr_db")),
        })

    filt_variants = []
    filt_base = {}
    for srow in filtered.get("songs", []):
        for frow in srow.get("files", []):
            if frow.get("label") == "base":
                filt_base[srow.get("id")] = frow
    for k, v in filtered["variants"].items():
        per_song = {}
        for srow in filtered.get("songs", []):
            sid = srow.get("id")
            for frow in srow.get("files", []):
                if frow.get("label") == k:
                    b = filt_base.get(sid, {})
                    per_song[sid] = {
                        "snr_gain_db": r(frow.get("snr_gain_db"), 4),
                        "lsd_ew20_db": r(frow.get("lsd_ew20_db"), 4),
                        "delta_snr_db": r(frow["snr_gain_db"] - b["snr_gain_db"], 4) if b else None,
                        "delta_lsd_db": r(frow["lsd_ew20_db"] - b["lsd_ew20_db"], 4) if b else None,
                    }
        filt_variants.append({
            "id": k, "description": v.get("description"),
            "mean_snr_gain_db": r(v["mean_snr_gain_db"], 4), "mean_lsd_ew20_db": r(v["mean_lsd_ew20_db"], 4),
            "delta_snr_db": r(v["delta_snr_db"], 4), "delta_lsd_db": r(v["delta_lsd_db"], 4),
            "both_metric_wins": v.get("both_metric_wins"),
            "per_song": per_song,
        })

    rb_groups = []
    for key, label, src in [
        ("controlled128_test", "Controlled 128 test", "refblend"),
        ("controlled_mixed_test", "Controlled mixed test", "refblend"),
        ("real", "Real songs (30 s clips)", "refblend"),
    ]:
        g = refblend["chosen_summary"].get(key)
        if not g:
            continue
        b = g["baselines"]
        rb_groups.append({
            "key": key, "label": label, "n": g["n"],
            "rule": {"snr_db": r(b["rule_spec"]["snr_db"], 3), "lsd_ew20_db": r(b["rule_spec"]["lsd_ew20_db"], 3)},
            "selected": {"snr_db": r(g["selected"]["snr_db"], 3), "lsd_ew20_db": r(g["selected"]["lsd_ew20_db"], 3)},
            "delta": {"snr_db": r(g["delta_vs_rule_spec"]["snr_db"], 3), "lsd_ew20_db": r(g["delta_vs_rule_spec"]["lsd_ew20_db"], 3)},
            "wins": {"snr": g["selected"]["wins_snr_vs_rule"], "lsd": g["selected"]["wins_lsd_vs_rule"], "both": g["selected"]["wins_both_vs_rule"]},
            "baselines": {
                "all_avg": {"snr_db": r(b["all_avg"]["snr_db"], 3), "lsd_ew20_db": r(b["all_avg"]["lsd_ew20_db"], 3)},
                "all_spec": {"snr_db": r(b["all_spec"]["snr_db"], 3), "lsd_ew20_db": r(b["all_spec"]["lsd_ew20_db"], 3)},
                "oracle_q": {"snr_db": r(b["oracle_q"]["snr_db"], 3), "lsd_ew20_db": r(b["oracle_q"]["lsd_ew20_db"], 3)},
            },
            "selected_counts": g.get("selected_counts"),
        })

    rb_real_songs = [
        {"id": "9f0iRfOBb6A", "title": "Solo Dolo (Nightmare)", "selected_blend": "hybrid-50 weighted all-5, alpha=4",
         "selected_snr_db": 24.99, "selected_lsd_db": 0.262, "rule_snr_db": 25.42, "rule_lsd_db": 0.253},
        {"id": "OrhLn2XjMa8", "title": "Bully", "selected_blend": "hybrid-75 weighted all-5, alpha=4",
         "selected_snr_db": 19.79, "selected_lsd_db": 0.537, "rule_snr_db": 19.47, "rule_lsd_db": 0.558},
        {"id": "RJzS9DuzalA", "title": "Kaancepts 2", "selected_blend": "waveform-avg pair fmt140 + fmt251",
         "selected_snr_db": 19.71, "selected_lsd_db": 0.501, "rule_snr_db": 19.67, "rule_lsd_db": 0.474},
        {"id": "U0jcdVHbgcM", "title": "American Kids", "selected_blend": "hybrid-75 weighted all-5, alpha=4",
         "selected_snr_db": 14.26, "selected_lsd_db": 0.842, "rule_snr_db": 14.04, "rule_lsd_db": 0.885},
        {"id": "V2uscv1zIds", "title": "Water (feat. ZOHARA)", "selected_blend": "hybrid-50 weighted all-5, alpha=4",
         "selected_snr_db": 23.29, "selected_lsd_db": 0.321, "rule_snr_db": 23.11, "rule_lsd_db": 0.321},
        {"id": "Y9CSY2Yu94Q", "title": "Emergence", "selected_blend": "spectral-weighted weighted all-5, alpha=4",
         "selected_snr_db": 24.06, "selected_lsd_db": 0.295, "rule_snr_db": 24.21, "rule_lsd_db": 0.298},
    ]

    mix_sets = []
    for s in mix["sets"]:
        entry = {
            "id": s["id"], "description": s.get("description"), "kind": s.get("kind"),
            "rule": bool(s.get("rule")), "members": s.get("members"),
        }
        for mname in ("spectral-weighted", "waveform-avg"):
            mm = s["methods"].get(mname)
            if not mm:
                continue
            entry[mname] = {
                "snr_db_mean": r(mm["snr_db_mean"], 3), "lsd_ew20_db_mean": r(mm["lsd_ew20_db_mean"], 3),
                "delta_snr_vs_best": r(mm["delta_snr_vs_best_mean"], 3),
                "delta_lsd_vs_best": r(mm["delta_lsd_vs_best_mean"], 3),
                "snr_wins": mm["snr_wins_vs_best"], "lsd_wins": mm["lsd_wins_vs_best"],
                "chosen_counts": mm.get("chosen_counts"),
            }
        mix_sets.append(entry)

    paired_all = mix.get("paired_spectral_minus_waveform", {}).get("overall", {})
    paired = {}
    for key, val in paired_all.items():
        if isinstance(val, dict):
            entry = {}
            for k, v in val.items():
                if isinstance(v, list):
                    entry[k] = [r(x, 4) if isinstance(x, float) else x for x in v]
                elif isinstance(v, float):
                    entry[k] = r(v, 4)
                else:
                    entry[k] = v
            paired[key] = entry
        elif isinstance(val, float):
            paired[key] = r(val, 4)
        else:
            paired[key] = val

    null_rows = []
    for t in null.get("tracks", []):
        m = t.get("metrics", {})
        null_rows.append({
            "id": t.get("id"), "title": t.get("title"),
            "opus_snr_db": r(m.get("opus_snr_db")), "blend_snr_db": r(m.get("blend_snr_db")),
            "avg_snr_db": r(m.get("avg_snr_db")),
            "blend_gain_db": r(m.get("snr_gain_db")), "avg_gain_db": r(m.get("avg_snr_gain_db")),
            "blend_corr": r(m.get("blend_correlation"), 4), "avg_corr": r(m.get("avg_correlation"), 4),
            "spec_blend_improve_pct": r(m.get("spec_blend_improve_pct"), 2),
            "spec_avg_improve_pct": r(m.get("spec_avg_improve_pct"), 2),
            "spec_blend_outside_recovered_pct": r(m.get("spec_blend_outside_recovered_pct"), 2),
            "spec_avg_outside_recovered_pct": r(m.get("spec_avg_outside_recovered_pct"), 2),
            "spec_blend_remaining_mean_pct": r(m.get("spec_blend_remaining_mean_pct"), 2),
            "spec_avg_remaining_mean_pct": r(m.get("spec_avg_remaining_mean_pct"), 2),
        })

    visqol_rows = [
        {"group": e["group"], "label": e["label"], "n": e["n"], "mos_mean": e["mos_mean"], "notes": e.get("notes")}
        for e in visqol.get("entries", [])
    ]

    write("docs/data/studies.json", {
        "schema_version": 1,
        "generated": generated,
        "uncodec": {
            "status": "shelved / archived evidence",
            "model": "UnCodec (external PyTorch restoration model)",
            "repo": uncodec.get("uncodec", {}).get("repo"),
            "commit": uncodec.get("uncodec", {}).get("commit"),
            "seed": 1234, "precision": "FP16", "device": "NVIDIA RTX 3080",
            "chunking": "4 s chunks, 50% overlap", "mean_inference_s_per_song": 4.78,
            "note": "Archived results only. No model code, checkpoints or runtime are part of the product. These results cannot be regenerated from this repo.",
            "variants": unc_variants,
            "findings": uncodec.get("findings"),
        },
        "filtered": {
            "status": "exploratory",
            "idea": filtered.get("filter_hybrid", {}).get("idea"),
            "note": "Starts from the frozen rule blend and replaces selected bands with model or raw-copy pieces. Cutoffs were chosen on the same six songs. Archived raw-copy low-band rows predate the full sweep and agree with it within 0.01 dB; production now gain-matches all inputs after the R3 fix.",
            "variants": filt_variants,
            "findings": filtered.get("findings"),
        },
        "refblend": {
            "status": "study tool",
            "chosen_config": refblend.get("chosen_config"),
            "candidate_counts": {"controlled128": 48, "controlled_mixed": 57, "real": 57, "total_evaluated": refblend.get("n_candidates_total")},
            "cases": {"dataset_song_cases": refblend.get("n_songs"), "unique_tracks": 36, "note": "30 controlled tracks appear in both controlled pools, plus 6 real songs."},
            "clip": refblend.get("clip"),
            "tuning": {
                "grid_size": refblend["tuning"].get("grid_size"),
                "objective": refblend["tuning"].get("objective"),
                "note": refblend["tuning"].get("note"),
                "chosen": refblend["tuning"].get("chosen"),
            },
            "groups": rb_groups,
            "real_per_song": rb_real_songs,
            "real_per_song_source": "README.md, refblend real songs table (30 s clips from 30 s)",
            "decision": "Keep the simple rule for real songs; keep refblend as a reference-free study tool.",
        },
        "mix": {
            "note": "Controlled 30 tracks, 20 s clips, 25 encoding-availability sets x 2 fusion methods. Rule rows use leave-one-track-out family profiles (150/150 replayed; family order stable in 30/30 folds); dev-only profiles reproduce 75/75 locked test-track choices.",
            "n_tracks": mix.get("n_tracks"), "seconds_per_track": mix.get("seconds_per_track"),
            "sets": mix_sets,
            "paired_spectral_minus_waveform": paired,
            "rule_loto_audit": {
                "rule_rows_checked": mix.get("rule_loto_audit", {}).get("rule_rows_checked"),
                "rule_rows_matched": mix.get("rule_loto_audit", {}).get("rule_rows_matched"),
                "folds": mix.get("rule_loto_audit", {}).get("folds"),
                "all_matched": mix.get("rule_loto_audit", {}).get("all_matched"),
                "low_band_order_counts": mix.get("rule_loto_audit", {}).get("low_band_order_counts"),
                "tone_order_counts": mix.get("rule_loto_audit", {}).get("tone_order_counts"),
                "method": mix.get("rule_loto_audit", {}).get("method"),
                "dev_only_profile_test_replay": mix.get("rule_loto_audit", {}).get("dev_only_profile_test_replay"),
            },
            "rule_by_split": mix.get("rule_by_split"),
            "synthetic_paired": mix.get("synthetic", {}).get("paired_spectral_minus_waveform", {}).get("overall"),
        },
        "open_set": open_set_data,
        "visqol": {
            "note": visqol.get("note"),
            "entries": visqol_rows,
        },
        "null_tests": {
            "clip_seconds": null.get("clip_seconds"), "clip_start_s": null.get("clip_start_s"),
            "n_tracks": null.get("n_tracks"),
            "control": null.get("control"),
            "note": "Spectral magnitude only; no listening responses. Percent recovered is relative to the raw Opus error baseline, not a percent of sound quality.",
            "tracks": null_rows,
        },
    })

    # -------------------------------------------------------- audio tests
    syn_out = []
    for row in syn_rows:
        syn_out.append({
            "set_id": row.get("set_id"), "kind": row.get("kind"), "rule": row.get("rule"),
            "method": row.get("method"), "chosen_members": row.get("chosen_members"),
            "snr_db": r(row.get("snr_db"), 3), "lsd_ew20_db": r(row.get("lsd_ew20_db"), 3),
            "delta_snr_vs_best": r(row.get("delta_snr_vs_best"), 3),
            "delta_lsd_vs_best": r(row.get("delta_lsd_vs_best"), 3),
            "beats_best_snr": row.get("beats_best_snr"),
            "beats_best_lsd": row.get("beats_best_lsd"),
            "cutoff_hz": r(row.get("cutoff_hz"), 0),
            "low_band_snr_db": r(row.get("low_band_snr_db"), 3),
            "high_band_snr_db": r(row.get("high_band_snr_db"), 3),
        })
    write("docs/data/audio-tests.json", {
        "schema_version": 1,
        "generated": generated,
        "source": "experiments/studies/synthetic_rows.jsonl",
        "note": "One project-generated 12 s synthetic track. These rows test the code path and give a playable demo. They are not population evidence and are not pooled with real-song results.",
        "rows": syn_out,
        "audio_manifest": "audio/manifest.json",
    })

    # ------------------------------------------------------------- reviews
    def issues_of(rel):
        d = load(rel)
        items = d.get("issues", d) if isinstance(d, dict) else d
        return items

    di = issues_of("research/reviews/data-integrity-issues.json")
    mb = issues_of("research/reviews/methods-bias-issues.json")
    arch = issues_of("research/reviews/architecture-issues.json")
    r6 = issues_of("research/reviews/reproducibility-issues.json")
    r7 = issues_of("research/reviews/tvlocal-review-issues.json")
    r8 = issues_of("research/reviews/research-direction-review-issues.json")
    inv = load("research/reviews/audio-inventory.json")

    di_status = {
        "DI-01": ("Addressed", "Result JSON, manifests and provenance are tracked; audio stays ignored."),
        "DI-02": ("Addressed", "Doc-referenced JSON results and profile metadata are tracked or marked local-only."),
        "DI-03": ("Addressed", "Listening pages are labelled local-only. Their audio never enters git."),
        "DI-04": ("Addressed", "UnCodec is labelled shelved in README, paper and site."),
        "DI-05": ("Noted", "Both study field names are kept; site data uses one normalized schema."),
        "DI-06": ("Addressed", "Profiles are described as 36 tracks / 600 entries; refblend as 66 cases / 36 unique tracks."),
    }
    mb_status = {
        "MB-01": ("Addressed - mixed external result", "Rule choices replayed with leave-one-track-out profiles (150/150 rows; family order stable in 30/30 folds) and dev-only profiles (75/75 locked test-track choices). External check on 50 independent open-license tracks (29 recording groups; 24 initial plus 26 expansion): fixed profiles picked MP3+Opus on 50/50, but the rule's mean SNR gain is not confirmed (ΔSNR -1.17 dB, track CI -2.86 to +0.21, group CI -3.40 to +0.37; median +0.44 dB; both-metric wins 30/50) and tone was lower on average only at track level (ΔEW-LSD -0.038 dB, track CI -0.070 to -0.001; recording-group CI -0.078 to +0.005 includes zero). The AAC ffmpeg + Opus pair (same pairing as rule-v1, on 128k proxies) won both metrics on 41/50 (ΔSNR +0.51 dB, track CI -0.58 to +1.39, group CI -1.01 to +1.43; ΔEW-LSD -0.050 dB, track CI -0.077 to -0.019, group CI -0.081 to -0.014, tone gain confirmed at group level). Fixed family ordering from the 30 controlled tracks did not fully transfer; open corpus is skewed (20/50 from three groups) and tracks where the Opus copy is much weaker than the best copy pull down the mean SNR."),
        "MB-02": ("Addressed - controlled held-out and open tests negative", "Predeclared 1000 Hz raw-AAC low band failed on 30 controlled tracks (15 dev / 15 test): ΔSNR -0.95 dB (CI -1.26 to -0.65), ΔEW-LSD +0.059 dB (CI 0.048 to 0.072), 0/30 both-metric wins. It also failed on 50 independent open-license tracks: mean ΔSNR was near zero at -0.13 dB (track CI -0.97 to +0.97, group CI -1.02 to +1.35), mean ΔEW-LSD was worse at +0.039 dB (track CI 0.012 to 0.059, group CI 0.005 to 0.062), 6/50 both-metric wins (SNR 8/50, tone 6/50); mean tone error was worse at every cutoff. Not promoted."),
        "MB-03": ("Addressed", "Track-clustered bootstrap added and used as the primary CI: ΔSNR -0.31 dB (CI -0.35 to -0.27), ΔEW-LSD -0.040 dB (CI -0.056 to -0.026), with 750 pairs from 30 tracks. Row-level CIs stay in JSON, labelled."),
        "MB-04": ("Addressed in wording", "Refblend counts 66 dataset-song cases across 36 unique tracks."),
        "MB-05": ("Acknowledged", "Every claim states six single-platform real songs and 20 s controlled clips."),
        "MB-06": ("Mostly addressed", "Rerunnable JSON now records SNR <=20 kHz, sample peak, 4x true peak and clipped share >0.99; report adds headroom table and flags Orh. Raw real rule blends exceed full scale and rely on the production 0.98 guard. Archived model rows cannot be rerun and still lack these fields."),
        "MB-07": ("Addressed", "The old Python-era audit plan is marked historical."),
        "MB-08": ("Addressed in wording", "Full report now says 'Rule choices replayed with leave-one-track-out profiles'; site keeps 'beats the best single copy on the tested songs'."),
        "MB-09": ("Addressed", "Real results and null-test manifests are tracked."),
        "MB-10": ("Addressed", "Full-song and 30 s clip baselines are labelled separately."),
    }
    arch_status = {
        "ARCH-001": ("Addressed (PR #2)", "Added src/lib.rs and separate audio-reconstruct and audio-lab binaries."),
        "ARCH-002": ("Addressed (PR #2)", "Production and profile paths share the pipeline; inputs are gain-matched."),
        "ARCH-003": ("Addressed (PR #2)", "Added band-weighted config v1 and presets/rule-v1.json."),
        "ARCH-004": ("Addressed", "One production parser returns help instead of exiting the process, supports --flag=value and --, and has 3 unit tests for help, both flag forms, separator, missing and invalid values."),
        "ARCH-005": ("Partly addressed (documented)", "presets/README.md states the policy: band-weighted inputs are gain-matched to source 0, while whole-file fusion (including rule-v1) is fused as decoded and has no gain_match option yet."),
        "ARCH-008": ("Partly addressed", "The WAV writer rejects audio above the 4 GB RIFF limit. ffmpeg/ffprobe/yt-dlp/node and 48 kHz stereo assumptions remain."),
        "ARCH-009": ("Partly addressed", "Product WAV and FLAC writes go through temp files renamed on success; the CLI parses options before use without expect(); default output is documented in --help. Some research writers are unchanged."),
        "ARCH-010": ("Addressed", "38 tests pass with no compiler warnings: 28 library unit tests (fusion methods, weights, short/silent inputs, metrics, config, LOTO selection, atomic WAV writing, open-set manifest/profile checks), 3 production CLI parser tests and 7 CLI/audio integration tests under tests/cli.rs (WAV/FLAC I/O, peak guard, CLI errors, full-report guard and flags, open-study guard)."),
        "ARCH-011": ("Partly addressed", "Compiler warnings are cleared (8 cleared). CI runs cargo test --locked, release build and site checks. No rustfmt or clippy gate yet."),
        "ARCH-012": ("Addressed in docs", "presets/rule-v1.json and presets/README.md document the frozen preset, weight semantics and the gain-matching policy."),
    }
    r6_status = {
        "R6-001": ("Addressed", "Result JSON and manifests are tracked; audio remains ignored."),
        "R6-002": ("Addressed", "full-report validates required inputs, exits non-zero with a clear message when they are missing, honours --out-md/--out-html, writes temp+rename, and skips profile HTML/manifest for custom outputs. Covered by unit and CLI tests."),
        "R6-003": ("Addressed in docs", "README 'Local data setup' lists clean-clone commands (tests, mix-study --from-rows, profiles, full-report, site build) and the local-only audio, datasets and ingest tools needed by decoding commands; report commands use audio-lab."),
        "R6-004": ("Addressed", "Local paths and stale localhost URLs removed from docs."),
        "R6-005": ("Addressed", "Zip snapshots are ignored and not released."),
        "R6-006": ("Addressed", "Corrected to +0.302 dB raw Opus gain and 19.94-21.63 kHz mean cutoff range."),
        "R6-007": ("Addressed", "README, paper and site state that model results are archive-only."),
        "R6-008": ("Addressed", "Artifact list updated and includes uncodec_filtered.json."),
    }
    r7_status = {
        "R7-01": ("Addressed in wording", "The report and TVLocal site section already state that most gain is not specific to full time-varying 38-feature inference and show the control table."),
        "R7-02": ("Open", "Recorded as a follow-up question: pre_base is larger (70,119 vs 26,353 parameters), uses 247 features and was not affected by the bug. No new run started."),
        "R7-03": ("Partly addressed", "Test-loop K fix is in main; the locked test stays closed. Validation-only diagnostics ran once at code commit e751cf9 with all D1-D7 checks passing (K from frames, every block applied and aligned, band alignment, feature parity, C7/C8, archived-reference reproduction). The corrected loop is still not validated on locked or fresh data."),
        "R7-04": ("Open", "U_platform is still empty; no promotion run can start without a locked, untouched platform-copy stratum."),
        "R7-05": ("Open - protocol predeclared", "A blind listening protocol is predeclared at research/experiments/listening-blind-predeclared-20261228.md (loudness-matched, randomized, frozen rule vs higher-SNR single copy, six seen real songs; generator self-check passes). No listener responses exist."),
        "R7-06": ("Addressed in docs - study run", "Predeclared validation-only diagnostics ran once at code commit e751cf9 (report research/experiments/rulenet-timevarying-diagnostics.md). Spectral and block/packet feature removal meet the loss rule, local removal does not; no block duration or smoothing setting meets its rule (BF=47 stays); no arm promotes production."),
    }
    r8_status = {
        "R8-01": ("Addressed in docs", "Paper adds numbered TVLocal-38, diagnostics and validation-diagnostics sections; timeline adds RuleNet, codec-damage, diagnostics and validation-diagnostics stages; home findings and open questions include the newer research. Pages still repeat text rather than generate from one source."),
        "R8-02": ("Addressed in docs - study added", "Exploratory extra-metrics study added (SI-SDR, transient vs steady SNR, stereo preservation, peaks and clipping). It is in the paper and open questions; it is not a listening test and enters no promotion decision."),
        "R8-03": ("Partly addressed", "18 residual magnitude panels added to the real-song gallery (AAC, Opus and rule minus reference, fixed 0 to -100 dBFS scale). Signed difference, source-contribution maps and interactive selectors are not built."),
        "R8-04": ("Open - protocol predeclared", "A blind listening study is predeclared in research/experiments/listening-blind-predeclared-20261228.md with generator research/scripts/listening_study.py (six seen real songs, FFmpeg ebur128 loudness match to -23 LUFS, frozen rule vs higher-SNR single copy, AAC fmt140 for all six, blind A/B and ABX, 24-listener target). Synthetic self-check passes; no listener responses exist and no listening test has run."),
        "R8-05": ("Addressed", "Reviews page, paper, README and data note now state that all review passes R1-R8 are agent reviews (AI sub-agents), not human peer review."),
        "R8-06": ("Partly addressed", "Exploratory external check on the 30 already-open U_direct tracks (STFT diagnostic metric, not clean held-out) gave +0.4487 dB SNR / -0.0306 dB EW-LSD, 29/30 both; fresh independent corpus and real platform encodes are still needed."),
        "R8-07": ("Partly addressed", "Locked TVLocal results stay closed and unchanged. Validation-only diagnostics ran once at code commit e751cf9 with all D1-D7 checks passing: spectral and block/packet feature removal meet the loss rule, local removal does not; no block duration or smoothing setting meets its rule; no arm promotes production. The corrected loop is still unvalidated on locked or fresh data and U_platform is empty."),
        "R8-08": ("Partly addressed", "Predeclared validation-only safe-ladder study ran on 25 validation entries/19 groups. Primary L0_gate_three is not supported: mean delta SNR +0.0201 dB (CI [+0.0000, +0.0681]), mean delta EW-LSD -0.00042 dB (CI [-0.00125, +0.00000]), 2/25 both-metric wins, selected rule 23/25, fixed fc4000 2/25, meta5 0/25; selection adds value beyond fixed rungs is not established. Fixed fc4000 is descriptive only (+0.1124 dB / -0.00548 dB, 22/25 both). rule-v1 stays frozen; fresh test/platform data and listening remain open."),
    }
    pa_status = {
        "PA-01": ("Addressed", "Local paths were sanitized in tracked files; git grep finds none."),
        "PA-02": ("Addressed", "Profile HTML reports with audio controls were removed from the index and ignored."),
        "PA-03": ("Addressed", "Model weight extensions and model folders are ignored."),
        "PA-04": ("Addressed", "Only synthetic cleared audio is hosted; CI audio gate checks docs/audio against a manifest."),
        "PA-05": ("Noted", "Shipped license files are LICENSE (MIT), LICENSE-CONTENT (CC BY 4.0), LICENSE-AUDIO (CC0)."),
        "PA-06": ("Noted", "Synthetic audio is CC0; the site still credits WaveLoom."),
        "PA-07": ("Noted", "MUSDB18 audio is local-only, academic/non-commercial, and never hosted."),
        "PA-08": ("Addressed", "Manifests/answer keys are tracked; listening pages stay local-only."),
    }

    def norm_issues(items, status_map):
        out = []
        for i in items:
            sid = i.get("id")
            st, note = status_map.get(sid, (i.get("status", "Open"), i.get("recommended_action") or i.get("suggested_fix") or i.get("action") or ""))
            out.append({
                "id": sid, "severity": i.get("severity"), "title": i.get("title"),
                "status": st, "note": note,
                "detail": i.get("detail") or i.get("impact") or i.get("evidence") or "",
            })
        return out

    pa_issues = [
        {"id": x.get("id"), "severity": x.get("severity"), "title": x.get("issue", "")[:150],
         "status": pa_status.get(x.get("id"), ("Open", ""))[0],
         "note": pa_status.get(x.get("id"), ("Open", ""))[1], "detail": x.get("issue", "")}
        for x in inv.get("risks", [])
    ]

    reviewers = [
        {
            "id": "R1", "name": "Data integrity", "report": "research/reviews/data-integrity.md",
            "summary": "Recomputed means, deltas, win counts, labels, lags and row counts from saved JSON. The six-song rule baseline matches results.json to six decimals and the UnCodec/filtered tables recompute exactly. Main gaps: files hidden by .gitignore, local-only listening pages, shelved wording.",
            "issues": norm_issues(di, di_status),
        },
        {
            "id": "R2", "name": "Methods and bias", "report": "research/reviews/methods-bias.md",
            "summary": "Audited leakage, tuning bias, uncertainty and claim wording. Follow-ups: rule replay with leave-one-track-out profiles matches 150/150 rows and dev-only profiles reproduce 75/75 locked test-track choices; CIs now cluster by track (and by recording group for the open set); the predeclared 1000 Hz low-band test lost on 30 controlled held-out tracks and failed on tone error on 50 independent open-license tracks. On the 50-track open set (29 groups) fixed-profile MP3+Opus wins both metrics on 30/50 with no confirmed mean SNR gain and only a track-level tone gain (group CI includes zero); the AAC+Opus pair wins both on 41/50 with a group-confirmed tone gain and mixed SNR; listening responses and independent real copies remain open.",
            "issues": norm_issues(mb, mb_status),
        },
        {
            "id": "R3", "name": "Low-band experiment", "report": "research/reviews/low-band-experiments.md",
            "summary": "Ran the raw-AAC low-band cutoff sweep, partial-weight check and leave-one-song-out selection on the six songs. Found a band-weighted gain bug in the production pipeline; after the fix, raw AAC below 1000 Hz gave +0.537 dB SNR / -0.0140 dB EW-LSD (5/6 both). The cutoff did not transfer: on 30 held-out controlled tracks the predeclared 1000 Hz variant lost on both metrics (ΔSNR -0.95 dB; 0/30 both wins), and on 50 independent open-license tracks it also failed on tone error (ΔEW-LSD +0.039 dB; 6/50 both wins; mean ΔSNR near zero). The branch is closed; the frozen rule stays in production.",
            "issues": [
                {"id": "R3-1", "severity": "high", "title": "Band-weighted mix did not gain-match inputs",
                 "status": "Addressed", "note": "src/blend.rs now applies dsp::optimal_gain to every input against source 0; unit test added.",
                 "detail": "Before the fix, raw AAC below 500 Hz scored 23.752 dB SNR on 9f0iRfOBb6A instead of 27.108 dB."},
                {"id": "R3-2", "severity": "high", "title": "Low-band gain was tuned on the same six songs; held-out and open tests failed",
                 "status": "Closed - rejected; not promoted", "note": "Predeclared 1000 Hz lost on both metrics on 30 controlled tracks (ΔSNR -0.95 dB, 0/30 both wins) and failed on tone error on 50 open-license tracks (ΔEW-LSD +0.039 dB, 6/50 both wins). Keep the frozen rule as production.",
                 "detail": "All cutoffs 100-1500 Hz improve both mean metrics on the six songs, but selection and scoring share songs; the held-out tests do not confirm the gain."},
                {"id": "R3-3", "severity": "medium", "title": "RJzS9DuzalA regresses in SNR at every cutoff",
                 "status": "Open - documented", "note": "Reported on the site and in the paper; not hidden by the mean.",
                 "detail": "SNR delta is about -0.27 to -0.32 dB across cutoffs; EW-LSD is roughly flat."},
            ],
        },
        {
            "id": "R4", "name": "Architecture and tests", "report": "research/reviews/architecture.md",
            "summary": "Reviewed the single 10.8k-line binary and test coverage. Recommended a library boundary and two binaries. PR #2 delivered src/lib.rs, production audio-reconstruct (average, blend --config), research audio-lab and presets/rule-v1.json. Integration tests now cover audio I/O, CLI errors, config and fusion edges, the full-report guard and the open-study guard (38 tests: 28 lib unit, 3 CLI parser, 7 integration); compiler warnings are cleared and CI runs tests, release build and site checks.",
            "issues": norm_issues(arch, arch_status),
        },
        {
            "id": "R5", "name": "Publication, audio and licenses", "report": "research/reviews/publication-audio.md",
            "summary": "Inventoried tracked and local-only media. No audio bytes or model weights were tracked. Risks: local paths in tracked files, HTML reports with audio controls, no audio gate. The site hosts only synthetic CC0 audio, shows spectrograms for real songs, and publishes this manifest plus a CI audio check.",
            "issues": pa_issues,
        },
        {
            "id": "R6", "name": "Reproducibility and claims", "report": "research/reviews/reproducibility.md",
            "summary": "Clean-checkout build and tests passed; key numbers trace to JSON. Flagged untracked source JSON, full-report overwriting results on incomplete checkouts, local-data rebuild commands, stale docs and small claim drift (+0.302 dB, cutoff range). Follow-up: full-report now guards inputs, honours output flags and writes atomically; report commands use audio-lab. Local audio is still required for data regeneration.",
            "issues": norm_issues(r6, r6_status),
        },
        {
            "id": "R7", "name": "TVLocal-38 follow-up", "report": "research/reviews/tvlocal-review.md",
            "summary": "Agent follow-up review of the TVLocal-38 experiment. It calls the result encouraging but not promotion-ready: the controls show that the 38 features are not proven responsible for the gain, pre_base is stronger but different, the block-count bug leaves the corrected loop unvalidated, and platform-copy and listening evidence are missing. It recommends feature ablation, block-duration and weight-smoothness studies instead of more model complexity; rule-v1 stays frozen.",
            "issues": norm_issues(r7, r7_status),
        },
        {
            "id": "R8", "name": "Research direction and public atlas", "report": "research/reviews/research-direction-review.md",
            "summary": "Agent review of the full public atlas: home, paper, experiments, spectrograms, data, audio, reviews and open questions. It calls the research methodology and negative-result record the strongest contribution, says codec complementarity is real but local reliability is the open question, and warns that metric gains are not perceptual gains. It recommends proper TVLocal validation, independent codec-damage checks, residual correlation, Mid/Side, a conservative candidate ladder, a blind listening study and synchronized docs.",
            "issues": norm_issues(r8, r8_status),
        },
    ]
    write("docs/data/reviews.json", {
        "schema_version": 1,
        "generated": generated,
        "note": "Eight agent review passes (R1-R8): six initial reviews on the public snapshot, an R7 follow-up on TVLocal-38 and an R8 research-direction review of the full atlas. All are agent reviews (AI sub-agents), not human peer review. Status notes say what was changed for the public site and what is still open. Full reports live under research/reviews/.",
        "reviewers": reviewers,
    })

    # ------------------------------------------------------------- methods
    timeline = [
        {
            "id": "single-copy", "stage": "Stage 1", "title": "Single-copy baselines",
            "status": "measured", "when": "Start",
            "question": "How far is each raw lossy copy from the lossless reference?",
            "change": "Defined SNR gain, EW-LSD <=20 kHz, cutoff, alignment and per-band metrics; measured 19 codec variants and 10 FLAC anchors over 30 controlled tracks.",
            "result": "At 128 kbps the codec means span 4.98 dB SNR, 0.77 dB EW-LSD and 3,999 Hz cutoff. No codec wins every band or both metrics.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "128 kbps codec means span 4.98 dB SNR / 0.77 dB EW-LSD"},
            "links": [{"label": "Controlled results", "href": "../experiments/validation/results/RESULTS_CODEC_BITRATE.md"},
                      {"label": "Paper section", "href": "paper.html#controlled-matrix"}],
            "source": "experiments/validation/results/variant_summary.csv",
        },
        {
            "id": "simple-average", "stage": "Stage 2", "title": "Plain waveform average",
            "status": "baseline method", "when": "Early study",
            "question": "Can averaging independent errors cancel distortion?",
            "change": "Averaged copies sample by sample and compared with spectral-weighted fusion.",
            "result": "Average wins waveform SNR on 734/750 controlled pairs (-0.31 dB for spectral) but loses tone error (spectral wins 713/750). On the six real songs, the rule-pair average has higher mean SNR than the rule (20.58 vs 20.30) and worse EW-LSD (0.661 vs 0.565).",
            "metrics": {"snr_db": fusion_mean("rule_waveform_avg")[0], "lsd_ew20_db": fusion_mean("rule_waveform_avg")[1], "note": "rule-pair average, six real songs"},
            "links": [{"label": "Paper section", "href": "paper.html#simple-average"}],
            "source": "experiments/studies/mix_study.json; experiments/real/results.json",
        },
        {
            "id": "spectral-blends", "stage": "Stage 3", "title": "Spectral-weighted hybrid chosen",
            "status": "study", "when": "Early tuning",
            "question": "Which fusion method gives the best tone error without giving up too much SNR?",
            "change": "Kept spectral-weighted fusion as the production method and dropped all-copy blending after real-song results.",
            "result": "All five real copies blend worse (17.54 dB SNR / 0.690 EW-LSD) than the best pair. More copies are not automatically better; weak members pull the blend down.",
            "metrics": {"snr_db": fusion_mean("all_spectral_weighted")[0], "lsd_ew20_db": fusion_mean("all_spectral_weighted")[1], "note": "all-5 spectral blend, six real songs"},
            "links": [{"label": "Paper section", "href": "paper.html#controlled-matrix"}],
            "source": "experiments/real/results.json",
        },
        {
            "id": "rule", "stage": "Stage 4", "title": "Frozen rule blend becomes the baseline",
            "status": "kept baseline", "when": "Milestone",
            "question": "Can a small reference-free rule pick the low-band and high-band sources?",
            "change": "Pick the family with the best matched-128 low-band SNR for the low role, and a different family with the lowest EW-LSD <=20 kHz for the high role; take the highest-bitrate copy in each family; fuse with spectral-weighted. Shipped as presets/rule-v1.json.",
            "result": "On six real songs the rule beats raw Opus on both metrics 6/6 and beats the best single copy on both metrics 6/6 (+1.06 dB SNR, -0.15 dB EW-LSD). Controlled rule choices replay with leave-one-track-out profiles (150/150 rows; family order stable in 30/30 folds, MB-01), on the same 30-track corpus.",
            "metrics": {"snr_db": rule_snr, "lsd_ew20_db": rule_lsd, "note": "six real songs, full song"},
            "links": [{"label": "Preset", "href": "../presets/rule-v1.json"}, {"label": "Paper section", "href": "paper.html#real-songs"}],
            "source": "experiments/real/results.json; presets/rule-v1.json",
        },
        {
            "id": "refblend", "stage": "Stage 5", "title": "Reference-free selector (refblend)",
            "status": "study tool", "when": "Study",
            "question": "Can a selector choose among 48-57 candidate blends without reading the reference?",
            "change": "Tuned 765 selector configs on the controlled dev split; evaluated 66 dataset-song cases across 36 unique tracks (3,492 candidates).",
            "result": "Controlled test gains are large (+3.64 dB SNR / -0.068 EW-LSD on controlled128), but real 30 s clips gain only +0.032 dB SNR / -0.005 EW-LSD with 3/6 both-metric wins. Kept as a study tool, not the product.",
            "metrics": {"snr_db": 21.017, "lsd_ew20_db": 0.460, "note": "real 30 s clips, selected"},
            "links": [{"label": "Paper section", "href": "paper.html#refblend"}],
            "source": "experiments/studies/refblend.json",
        },
        {
            "id": "null-visqol", "stage": "Stage 6", "title": "Residual null tests and ViSQOL",
            "status": "measurement only", "when": "Validation",
            "question": "Do the blends really move closer to the reference, and does a perceptual metric agree?",
            "change": "Rendered aligned residuals and shared-scale spectrograms; ran ViSQOL v3 on controlled test tracks and four real songs.",
            "result": "Both blends beat raw Opus SNR on 6/6 30 s clips. ViSQOL differences are small (controlled: spectral 4.485, Opus 4.477, average 4.468; real subset: 4.608 / 4.599 / 4.555). ViSQOL is an estimate; no listening responses exist.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "ViSQOL MOS 4.485 (controlled test, spectral) vs 4.477 Opus / 4.468 average"},
            "links": [{"label": "Paper section", "href": "paper.html#null-tests"}, {"label": "Open questions", "href": "open-questions.html"}],
            "source": "experiments/listening_real/null/manifest.json; experiments/validation/results/visqol_fusion.json",
        },
        {
            "id": "uncodec", "stage": "Stage 7", "title": "UnCodec neural restoration (shelved)",
            "status": "shelved", "when": "Study",
            "question": "Does an external codec-specific restoration model beat the rule blend?",
            "change": "Ran UnCodec checkpoints for YouTube Opus 251 and AAC 140 on the six real songs: raw copy -> model, rule blend -> model, and model outputs -> blend.",
            "result": "No variant beats the rule on both mean metrics. Raw AAC tone error drops from 2.96 to 1.06 dB but SNR falls and stays below the rule; running the model after the blend loses SNR. Best mean-SNR variant (model Opus + raw AAC -> blend) gives +0.149 dB SNR / +0.013 EW-LSD, 4/6 both wins. Model raises cutoff above 20 kHz, which EW-LSD cannot score.",
            "metrics": {"snr_db": 20.444, "lsd_ew20_db": 0.578, "note": "best mean-SNR UnCodec variant"},
            "links": [{"label": "Paper section", "href": "paper.html#uncodec"}],
            "source": "experiments/studies/uncodec.json",
        },
        {
            "id": "filtered", "stage": "Stage 8", "title": "Filtered band hybrid: raw AAC beats the model",
            "status": "exploratory", "when": "Turn",
            "question": "Can the model help if it is mixed in only inside chosen bands?",
            "change": "Started from the rule blend, injected model output in 16-20 kHz air and/or below 500-1000 Hz, then replaced model low band with raw AAC.",
            "result": "Model air adds +0.037 dB SNR but +0.012 EW-LSD. Model AAC below 500 Hz adds +0.268 dB SNR but +0.010 EW-LSD (1/6 both). Raw AAC below 500 Hz gives +0.470 / -0.013 (5/6 both). Raw AAC below 1000 Hz + model air reaches 20.877 dB SNR but loses most of the tone gain.",
            "metrics": {"snr_db": 20.765, "lsd_ew20_db": 0.552, "note": "raw AAC <500 Hz"},
            "links": [{"label": "Paper section", "href": "paper.html#filtered-hybrid"}],
            "source": "experiments/studies/uncodec_filtered.json",
        },
        {
            "id": "low-band", "stage": "Stage 9", "title": "Raw AAC low-band sweep",
            "status": "exploratory", "when": "Earlier experiment",
            "question": "Where should the raw AAC low band stop, and does the gain survive held-out song selection?",
            "change": "Swept cutoffs 100-2000 Hz using a gain-matched raw AAC input, tested partial weights at 500 Hz, ran leave-one-song-out selection, and fixed the band-weighted CLI gain bug afterwards. Archived all 12 variants.",
            "result": f"All cutoffs 100-1500 Hz improve both mean metrics; 2000 Hz harms tone error. Best at 1000 Hz: {lb_best['mean_snr_gain_db']:.3f} dB SNR, {lb_best['mean_lsd_ew20_db']:.3f} dB EW-LSD ({lb_best['delta_snr_db']:+.3f} / {lb_best['delta_lsd_db']:+.4f}), median +0.440 / -0.0158, 5/6 both-metric wins. Leave-one-song-out picks 1000 Hz in every fold. RJzS9DuzalA loses SNR at every cutoff (-0.27 to -0.32 dB). The held-out test on 30 controlled tracks later failed on both metrics (Stage 10).",
            "metrics": {"snr_db": lb_best["mean_snr_gain_db"], "lsd_ew20_db": lb_best["mean_lsd_ew20_db"], "note": "raw AAC <1000 Hz"},
            "links": [{"label": "Low-band report", "href": "../research/reviews/low-band-experiments.md"},
                      {"label": "Paper section", "href": "paper.html#low-band"}],
            "source": "research/experiments/low-band-results.json",
        },
        {
            "id": "gain-fix", "stage": "Fix", "title": "Band-weighted gain matching fix",
            "status": "shipped", "when": "After R3",
            "question": "Why did direct band-weighted mixes score below the rule?",
            "change": "The band-weighted pipeline fused inputs without matching their gains. src/blend.rs now applies dsp::optimal_gain to each input against source 0, and a unit test covers the case.",
            "result": "On 9f0iRfOBb6A, raw AAC below 500 Hz moved from 23.752 dB SNR / 0.477 EW-LSD to 27.108 / 0.211, above the 26.039 / 0.225 rule baseline. The sweep above used the same gain-match workaround; production now applies that matching to every band-weighted blend.",
            "metrics": {"snr_db": 27.108, "lsd_ew20_db": 0.211, "note": "9f0iRfOBb6A raw AAC <500 Hz after fix"},
            "links": [{"label": "Paper section", "href": "paper.html#low-band"}],
            "source": "src/blend.rs",
        },
        {
            "id": "low-band-heldout", "stage": "Stage 10", "title": "Held-out low-band test: no transfer",
            "status": "negative", "when": "Follow-up test",
            "question": "Does the six-song raw-AAC low-band gain hold on other tracks at the predeclared 1000 Hz cutoff?",
            "change": "Ran the rule baseline and raw-AAC low-band variants (250-2000 Hz; predeclared primary 1000 Hz; 60 Hz crossover) on 30 controlled tracks, 15 dev / 15 test, first 20 s, AAC ffmpeg 128k + Opus 128k. Added SNR <=20 kHz, sample/4x true peak and clipped-share fields.",
            "result": f"At 1000 Hz both metrics got worse than the rule: ΔSNR {heldout_primary['all']['delta_snr_db_mean']:+.3f} dB (track-clustered 95% CI [{heldout_primary['all']['delta_snr_ci95_track_clustered'][0]:+.3f}, {heldout_primary['all']['delta_snr_ci95_track_clustered'][1]:+.3f}]), ΔEW-LSD {heldout_primary['all']['delta_lsd_db_mean']:+.4f} dB (CI [{heldout_primary['all']['delta_lsd_ci95_track_clustered'][0]:+.4f}, {heldout_primary['all']['delta_lsd_ci95_track_clustered'][1]:+.4f}]), {heldout_primary['all']['both_beats_base']}/30 both-metric wins; test split ΔSNR {heldout_primary['test']['delta_snr_db_mean']:+.3f} dB. Every cutoff hurt EW-LSD; 250 Hz was near-neutral on SNR but still worse on EW-LSD. Raw outputs stayed below full scale (max true peak {heldout_max_tp:+.2f} dBFS; no samples above 0.99).",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": f"held-out delta at 1000 Hz: SNR {heldout_primary['all']['delta_snr_db_mean']:+.2f} dB, EW-LSD {heldout_primary['all']['delta_lsd_db_mean']:+.3f} dB"},
            "links": [{"label": "Paper section", "href": "paper.html#low-band-heldout"}, {"label": "Open questions", "href": "open-questions.html"}],
            "source": "research/experiments/lowband-heldout-results.json",
        },
        {
            "id": "review-fixes", "stage": "Fix", "title": "Clustered CIs, rule replay, metrics and report guard",
            "status": "shipped", "when": "Review follow-up",
            "question": "How wide are the uncertainty intervals once tracks are the resampling unit, and can the report silently use bad inputs?",
            "change": "Added a track-clustered bootstrap and used it as the primary CI; added mix-study --from-rows, a leave-one-track-out rule replay and a dev-only profile replay on locked test rows; added SNR <=20 kHz, sample/4x true peak and clipped-share metrics; full-report now validates inputs, honors --out-md/--out-html and writes temp+rename; WAV/FLAC product writes use temp+rename and the WAV writer guards the 4 GB limit; unified the CLI parser; cleared compiler warnings; added CLI/audio integration tests.",
            "result": f"Overall paired CIs widened to ΔSNR {mix['paired_spectral_minus_waveform']['overall']['delta_snr_spectral_minus_avg']['mean']:+.2f} dB (95% CI [{mix['paired_spectral_minus_waveform']['overall']['delta_snr_spectral_minus_avg']['ci95_track_clustered'][0]:+.2f}, {mix['paired_spectral_minus_waveform']['overall']['delta_snr_spectral_minus_avg']['ci95_track_clustered'][1]:+.2f}]) and ΔEW-LSD {mix['paired_spectral_minus_waveform']['overall']['delta_lsd_spectral_minus_avg']['mean']:+.3f} dB (CI [{mix['paired_spectral_minus_waveform']['overall']['delta_lsd_spectral_minus_avg']['ci95_track_clustered'][0]:+.3f}, {mix['paired_spectral_minus_waveform']['overall']['delta_lsd_spectral_minus_avg']['ci95_track_clustered'][1]:+.3f}]). Rule replay matches 150/150 rows, and dev-only profiles reproduce 75/75 locked test-track choices. Raw real-song rule blends exceed full scale (worst true peak 2.92 dBFS) and rely on the production 0.98 peak guard; Orh is flagged in the report.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "38 tests pass (28 lib unit + 3 CLI parser + 7 CLI/audio integration); no compiler warnings"},
            "links": [{"label": "Paper review fixes", "href": "paper.html#reviews"}, {"label": "Review status", "href": "reviews.html"}],
            "source": "src/study.rs; src/metrics.rs; src/full_report.rs; src/open_study.rs; tests/cli.rs",
        },
        {
            "id": "open-set", "stage": "Stage 11", "title": "Open-license external test: mixed SNR, small AAC+Opus tone gain, low-band tone loss",
            "status": "shipped", "when": "Open-set follow-up",
            "question": "Do the frozen rule and the rejected low-band candidate hold on independent, openly licensed music?",
            "change": "Added audio-lab open-study and a tracked corpus manifest (research/open/open-corpus.json: 50 FLAC tracks in 29 recording groups; 24 initial plus 26 expansion tracks from 22 new groups; 19 CC BY 4.0, 15 public domain, 5 CC BY 3.0, 4 CC0, 6 CC BY-SA 4.0, 1 CC BY-SA 3.0; audio not tracked). Fixed 30-track profiles pick the rule pair; 20 s clips are encoded to 128k AAC (ffmpeg and FDK), Opus, MP3 and Vorbis in a temp folder and scored. Track-, recording-group-clustered and per-batch CIs are computed.",
            "result": f"Rule selection chooses MP3+Opus on {osr['n_tracks']}/{osr['n_tracks']} tracks. Against the best member per metric, the rule wins both metrics on {orules['rule_all_128']['both_metrics_win_vs_best']}/{osr['n_tracks']}: mean ΔSNR {orules['rule_all_128']['delta_snr_vs_best_mean']:+.2f} dB (track CI {orules['rule_all_128']['delta_snr_ci95'][0]:+.2f} to {orules['rule_all_128']['delta_snr_ci95'][1]:+.2f}; group CI {orules['rule_all_128']['delta_snr_ci95_group'][0]:+.2f} to {orules['rule_all_128']['delta_snr_ci95_group'][1]:+.2f}; median {orules['rule_all_128']['delta_snr_vs_best_median']:+.2f} dB), mean ΔEW-LSD {orules['rule_all_128']['delta_lsd_vs_best_mean']:+.3f} dB (track CI {orules['rule_all_128']['delta_lsd_ci95'][0]:+.3f} to {orules['rule_all_128']['delta_lsd_ci95'][1]:+.3f}; group CI {orules['rule_all_128']['delta_lsd_ci95_group'][0]:+.3f} to {orules['rule_all_128']['delta_lsd_ci95_group'][1]:+.3f}, includes zero). The AAC ffmpeg + Opus pair (same pairing as rule-v1, 128k proxies) wins both on {orules['rule_aac_ff_opus_128']['both_metrics_win_vs_best']}/{osr['n_tracks']} (ΔSNR {orules['rule_aac_ff_opus_128']['delta_snr_vs_best_mean']:+.2f} dB, track CI {orules['rule_aac_ff_opus_128']['delta_snr_ci95'][0]:+.2f} to {orules['rule_aac_ff_opus_128']['delta_snr_ci95'][1]:+.2f}, group CI {orules['rule_aac_ff_opus_128']['delta_snr_ci95_group'][0]:+.2f} to {orules['rule_aac_ff_opus_128']['delta_snr_ci95_group'][1]:+.2f}; ΔEW-LSD {orules['rule_aac_ff_opus_128']['delta_lsd_vs_best_mean']:+.3f} dB, group CI {orules['rule_aac_ff_opus_128']['delta_lsd_ci95_group'][0]:+.3f} to {orules['rule_aac_ff_opus_128']['delta_lsd_ci95_group'][1]:+.3f}, tone gain confirmed at group level). Raw AAC below 1000 Hz failed on tone error: ΔSNR {olb_primary['delta_snr_db_mean']:+.2f} dB (track CI {olb_primary['delta_snr_ci95'][0]:+.2f} to {olb_primary['delta_snr_ci95'][1]:+.2f}; group CI {olb_primary['delta_snr_ci95_group'][0]:+.2f} to {olb_primary['delta_snr_ci95_group'][1]:+.2f}), ΔEW-LSD {olb_primary['delta_lsd_db_mean']:+.3f} dB, {olb_primary['both_wins']}/{osr['n_tracks']} both wins.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": f"{osr['n_tracks']} open-license tracks, {osr.get('n_groups')} recording groups; MP3+Opus rule both {orules['rule_all_128']['both_metrics_win_vs_best']}/{osr['n_tracks']}, AAC+Opus both {orules['rule_aac_ff_opus_128']['both_metrics_win_vs_best']}/{osr['n_tracks']}; low-band 1000 Hz both {olb_primary['both_wins']}/{osr['n_tracks']}"},
            "links": [{"label": "Paper open-set section", "href": "paper.html#open-set"}, {"label": "Experiments", "href": "experiments.html#open-set"}],
            "source": "src/open_study.rs; research/open/open-corpus.json; research/experiments/open-set-results.json",
        },
        {
            "id": "product-split", "stage": "Fix", "title": "Product and research split",
            "status": "shipped", "when": "PR #2",
            "question": "Can the production tool stay small and free of model code?",
            "change": "Added src/lib.rs, production audio-reconstruct (average, blend --config), research audio-lab and the frozen preset. Removed tracked HTML reports from the index. Sanitized local paths.",
            "result": "The production path has no model dependency. The products are two binaries built from one package; unit and integration tests cover metrics, blending, config parsing, gain matching, audio I/O and CLI guards.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "cargo test --offline passing (38 tests)"},
            "links": [{"label": "Code", "href": "../src/bin/audio-reconstruct.rs"}],
            "source": "src/blend.rs; src/bin/audio-reconstruct.rs; src/bin/audio-lab.rs",
        },
        {
            "id": "rulenet-family", "stage": "Stage 12", "title": "RuleNet family and TVLocal-38: learned weights win proxies, fail real platform songs",
            "status": "study tool", "when": "2026-12-28",
            "question": "Can copy-only features predict better frequency-band or time-varying weights than the frozen rule?",
            "change": "Trained RuleNet, RuleNet-Large, RuleNet-Basis, RuleNetMulti, corrected-split predeclared variants and TVLocal-38 (local time-varying 38-feature weights, mode and trust gates) under predeclared protocols. Locked TVLocal U_direct test ran once; locked results stay fixed.",
            "result": "RuleNet variants improved held-out 128k clips (final clean baseline +1.065 dB SNR / -0.0259 dB EW-LSD, 35/41 both) but lost real-song tone (+0.0035 dB EW-LSD, 1/6 both). TVLocal-38 passed validation (+0.7637 dB / -0.01671 dB, 24/25 both) and passed all locked U_direct mean thresholds (+0.9813 dB SNR, group CI +0.598 to +1.398; -0.02757 dB EW-LSD, CI -0.0508 to -0.0124; 24/30 both), but failed the automatic group failure margin (Jared Sagar: delta EW-LSD +0.01088 dB > +0.010 dB). A post-test audit found a block-count bug truncated inferred weights to 22 of 40 blocks; it is fixed in main, the locked test is not re-run, and U_platform is empty. Shuffled-feature controls retain much of the gain.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "TVLocal U_direct mean: +0.9813 dB SNR / -0.02757 dB EW-LSD, 24/30 both; failed one group margin; not promoted"},
            "links": [{"label": "Paper RuleNet", "href": "paper.html#rulenet"}, {"label": "Paper TVLocal-38", "href": "paper.html#tvlocal"}, {"label": "Experiments TVLocal", "href": "experiments.html#tvlocal"}, {"label": "TVLocal report", "href": "https://github.com/AlecMcCutcheon/waveloom/blob/main/research/experiments/rulenet-timevarying.md"}],
            "source": "research/experiments/rulenet-timevarying-results.json",
        },
        {
            "id": "codec-damage", "stage": "Stage 13", "title": "Codec-damage map: large local oracle headroom, small blind gain",
            "status": "exploratory", "when": "2026-12-28",
            "question": "Can copy-only features predict where AAC or Opus damage is lower and set local time-band weights?",
            "change": "Trained a ridge codec-damage map on 50 open clips with 38 features and scored a fixed weight map against the frozen rule; added an external check on 30 already-open U_direct tracks with a STFT-domain diagnostic metric.",
            "result": "On the 50 open clips the best balanced blind map gave +0.211 dB SNR / -0.0109 dB EW-LSD (43/50 both; worst -0.880 dB SNR) and the reference-informed per-cell oracle gave +2.146 dB / -0.0603 dB (50/50 both). The same 50 clips used feature choices and scoring. The exploratory external check on 30 U_direct tracks (not clean held-out; diagnostic STFT metric, not the production metric) gave +0.4487 dB / -0.0306 dB (29/30 both) at k=0.5; k=1.0 gave +0.6711 / -0.0431. Not promoted.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "Blind map +0.211 dB SNR / -0.0109 dB EW-LSD, 43/50 both (exploratory); oracle +2.146 / -0.0603 dB"},
            "links": [{"label": "Paper codec-damage", "href": "paper.html#codec-damage"}, {"label": "External check paper", "href": "paper.html#diagnostics"}, {"label": "Open questions", "href": "open-questions.html"}],
            "source": "research/experiments/codec-damage-map-results.json; research/experiments/codec-damage-external-results.json",
        },
        {
            "id": "diagnostics", "stage": "Stage 14", "title": "Residual, Mid/Side and extra-metric diagnostics",
            "status": "exploratory", "when": "2026-12-28",
            "question": "Why does blending help, and do other quality dimensions change the conclusion?",
            "change": "Measured complex AAC-Opus residual correlation per band and split by transient/steady frames (H2-H4), compared frozen-rule fusion in Mid/Side vs Left/Right (H5), and added SI-SDR, transient vs steady SNR, stereo preservation, peaks and clipping.",
            "result": "Open set (50 clips): residual correlation +0.0229 overall and +0.0417 per band; low <500 Hz +0.015, high >4 kHz +0.085, 16-20 kHz +0.377 (reverse of H3 as stated). H2 equal-power bound +2.90 dB, constrained scalar optimum +1.88 dB; H4 transient-minus-steady difference -0.0016 (CI -0.0073 to +0.0033, includes zero). Simple Mid/Side lost to L/R: open delta SNR -0.084 dB (CI -0.155 to -0.044), 13/50 both; real delta SNR -0.057 dB, 0/6 both. Extra metrics: SI-SDR agrees with SNR; rule gains are larger on transient frames than steady; raw rule output exceeds full scale on 6/6 real (worst true peak +2.92 dBFS), and the production 0.98 guard removes clipping. Exploratory only; no promotion.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "Residual correlation +0.0229; M/S worse than L/R; 18 residual spectrograms added; no listening test"},
            "links": [{"label": "Open questions and hypotheses", "href": "open-questions.html#hypotheses"}, {"label": "Residual spectrograms", "href": "spectrograms.html"}, {"label": "Paper diagnostics", "href": "paper.html#diagnostics"}],
            "source": "research/experiments/residual-correlation-results.json; research/experiments/midside-blend-results.json; research/experiments/extra-metrics-results.json",
        },
        {
            "id": "validation-diagnostics", "stage": "Stage 15", "title": "TVLocal validation-only diagnostics and safe ladder: no promotion",
            "status": "exploratory", "when": "2026-12-28",
            "question": "Which feature groups, block duration and weight smoothness matter, and can a conservative fallback ladder add value on validation?",
            "change": "Ran the predeclared validation-only diagnostics once (11 trained arms at CPU PyTorch, 2 inference arms; checks D1-D7 passed at code commit e751cf9) and the predeclared safe-ladder study once; predeclared a blind listening protocol and stimulus generator.",
            "result": "Feature ablation (BF=47): removing spectral features lowers mean SNR by 0.1136 dB (group CI +0.0556 to +0.2050) and block/packet features by 0.1232 dB (CI +0.0496 to +0.2259), both meeting the loss rule; removing local features lowers it by 0.0821 dB, below the 0.10 dB / 0.005 dB thresholds (not established). No block duration is supported (BF=12 best descriptively +0.8359 dB / -0.01865 dB, 25/25 both, but gain over BF=47 +0.0722 dB is below 0.10 dB); BF=47 stays. No smoothing setting is supported (inference kernels lower roughness from 0.1066 to 0.0552 mean without metric gain). Safe ladder primary L0_gate_three is not supported: +0.0201 dB SNR (CI +0.0000 to +0.0681), -0.00042 dB EW-LSD (CI -0.00125 to +0.00000), 2/25 both, selected the rule 23/25; selection adds value not established; fixed fc4000 descriptive +0.1124 dB / -0.00548 dB (22/25 both). Listening protocol is predeclared, not run, no responses. No arm promotes production.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "Validation-only: ablation spectral/block contributing, local not established; no block/smoothing gain; safe-ladder primary not supported (+0.0201 dB SNR, 2/25 both)"},
            "links": [{"label": "Diagnostics report", "href": "https://github.com/AlecMcCutcheon/waveloom/blob/main/research/experiments/rulenet-timevarying-diagnostics.md"}, {"label": "Safe-ladder report", "href": "https://github.com/AlecMcCutcheon/waveloom/blob/main/research/experiments/safe-ladder.md"}, {"label": "Listening protocol", "href": "https://github.com/AlecMcCutcheon/waveloom/blob/main/research/experiments/listening-blind-predeclared-20261228.md"}, {"label": "Paper section", "href": "paper.html#validation-diagnostics"}],
            "source": "research/experiments/rulenet-timevarying-diagnostics-results.json; research/experiments/safe-ladder-results.json",
        },
        {
            "id": "open-retest", "stage": "Next", "title": "Blind listening, fresh platform copies and fresh TVLocal validation",
            "status": "planned", "when": "Planned",
            "question": "Does any candidate improve perceived quality on genuinely independent real recordings?",
            "change": "Run the predeclared loudness-matched blind listening study; build fresh untouched platform copies with independent masters; re-check the corrected TVLocal loop on fresh data.",
            "result": "Open-license expansion, exploratory diagnostics, TVLocal validation-only diagnostics and the safe-ladder study have run (Stages 11-15); none promotes a model. The blind listening protocol is predeclared, not run; no listener responses exist; the corrected test loop is unvalidated on locked or fresh data; U_platform is empty. Production stays on rule-v1.",
            "metrics": {"snr_db": None, "lsd_ew20_db": None, "note": "Listening, fresh platform copies and fresh TVLocal validation pending"},
            "links": [{"label": "Open questions", "href": "open-questions.html"}, {"label": "Listening protocol", "href": "https://github.com/AlecMcCutcheon/waveloom/blob/main/research/experiments/listening-blind-predeclared-20261228.md"}],
            "source": "PLAN.md",
        },
    ]
    write("docs/data/methods.json", {
        "schema_version": 1,
        "generated": generated,
        "note": "Stages, failed variants and fixes, in order. Statuses: kept baseline, study tool, shelved, exploratory, shipped, planned.",
        "timeline": timeline,
    })

    # ---------------------------------------------------------- audio manifest
    audio_files = [
        ("reference.flac", "Synthetic reference (clean mix)", "Project-generated 12 s stereo test signal: chords, noise and drums. No third-party recording is used.",
         "Clean reference for the synthetic comparison. Audio can be played because this project made it.", "reference"),
        ("copy-aac.m4a", "Synthetic copy: AAC 128 kbps", "AAC-LC lossy copy of the synthetic reference (48 kHz stereo, 12 s).",
         "Shows AAC bandwidth limits (measured cutoff about 18.1 kHz) and high-frequency loss.", "lossy copy"),
        ("copy-opus.ogg", "Synthetic copy: Opus", "Opus lossy copy of the synthetic reference (48 kHz stereo, 12 s).",
         "Shows Opus bandwidth and tone behavior; compare with the AAC copy.", "lossy copy"),
        ("copy-mp3.mp3", "Synthetic copy: MP3 192 kbps", "MP3 lossy copy of the synthetic reference (48 kHz stereo, 12 s).",
         "A higher-bitrate MP3 copy for the comparison.", "lossy copy"),
        ("copy-vorbis.ogg", "Synthetic copy: Vorbis q3", "Vorbis lossy copy of the synthetic reference (48 kHz stereo, 12 s).",
         "Vorbis copy; different high-frequency stereo coupling from AAC and Opus.", "lossy copy"),
        ("blend-spectral-weighted.flac", "Synthetic blend: spectral-weighted", "Spectral-weighted fusion of the synthetic lossy copies, written by the WaveLoom blender.",
         "Compare with the reference and the raw copies; a closer-sounding result is not proof of recovery.", "blend"),
        ("blend-waveform-avg.flac", "Synthetic blend: plain average", "Plain waveform average of the synthetic lossy copies.",
         "Waveform average often has higher SNR but worse tone error than spectral fusion.", "blend"),
    ]
    manifest_files = []
    for fname, title, desc, demo, role in audio_files:
        path = AUDIO / "synthetic" / fname
        info = probe(path)
        manifest_files.append({
            "file": f"synthetic/{fname}",
            "url": f"audio/synthetic/{fname}",
            "title": title,
            "role": role,
            "description": desc,
            "demonstrates": demo,
            "source_type": "synthetic_project_generated",
            "author": "WaveLoom project (Alec McCutcheon)",
            "source_url": "https://github.com/AlecMcCutcheon/waveloom",
            "license": "CC0-1.0",
            "license_name": "CC0 1.0 Universal (public domain dedication)",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "sha256": sha256(path),
            "bytes": path.stat().st_size,
            "duration_s": info["duration_s"],
            "codec": info["codec"],
            "sample_rate_hz": info["sample_rate_hz"],
            "channels": info["channels"],
            "date": "2026-12-25",
        })
    write("docs/audio/manifest.json", {
        "schema_version": 1,
        "generated": generated,
        "project": "WaveLoom",
        "policy": "Playable audio on this site is limited to project-generated synthetic audio (CC0 1.0). No real-song audio, clips or residuals are hosted.",
        "allowed_extensions": [".flac", ".wav", ".m4a", ".mp3", ".ogg"],
        "cleared_third_party": [],
        "files": manifest_files,
    })

    print("Wrote docs/data/*.json and docs/audio/manifest.json")


if __name__ == "__main__":
    main()
