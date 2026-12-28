#!/usr/bin/env python3
"""Blind listening study generator (R8-04).

Builds loudness-matched blind stimulus pairs from local audio, hidden answer
key, schedules and response template for the predeclared study in
research/experiments/listening-blind-predeclared-20261228.md.

No audio or human responses are written into git. Outputs go to a local-only
directory given with --out-dir. Public and private outputs are separated.

Usage:
  python3 research/scripts/listening_study.py self-check
  python3 research/scripts/listening_study.py build \
      --clips-dir experiments/listening_real/audio \
      --manifest experiments/listening_real/manifest.json \
      --answer-key experiments/listening_real/answer_key.json \
      --results experiments/real/results.json \
      --out-dir <local-output-dir> --seed 20261228 --listeners 24
"""
import argparse
import hashlib
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

DATE = "2026-12-28"
PROTOCOL = "research/experiments/listening-blind-predeclared-20261228.md"
SEED = 20261228
TARGET_LUFS = -23.0
PEAK_LIMIT_DBTP = -1.0
LOUDNESS_TOL_LU = 0.15
PEAK_TOL_DB = 0.06

GENRES = {
    "9f0iRfOBb6A": "Hip-hop",
    "OrhLn2XjMa8": "Rock",
    "RJzS9DuzalA": "Rap",
    "U0jcdVHbgcM": "Country",
    "V2uscv1zIds": "Dance/electronic",
    "Y9CSY2Yu94Q": "Metal/rock",
}

# Tokens that must not appear in public files (method identities).
FORBIDDEN_PUBLIC_RE = re.compile(
    r"(?i)\b(frozen|rule|rules|single|spectral|waveform|blend|blends|aac|opus|raw)\b"
)
LOCAL_PATH_RE = re.compile("(" + "|".join(["/" + "tmp/", "/" + "var/mnt/", "/" + "home/", "/" + "Users/", "file" + "://"]) + ")")

RATINGS = ["overall", "bass", "transients", "vocals", "stereo"]
SCHEDULE_QUESTIONS = {
    "preference": "Which clip sounds closer to the reference recording? (A, B, or TIE)",
    "confidence": "How sure are you of that choice? (1 guess to 5 very sure)",
    "ratings": "Compared with the other clip, which sounds closer to the reference for each attribute?"
               " (A much better=+2, A slightly better=+1, no difference=0,"
               " B slightly better=-1, B much better=-2, cannot judge=null)",
    "abx": "For each trial, listen to A, B and X. Does X match A or B? (A or B)",
}


def fail(msg):
    raise RuntimeError(msg)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def opaque_token(seed, *parts, n=12):
    raw = "|".join([str(seed)] + [str(p) for p in parts]).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:n]


def check_ffmpeg():
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        fail("ffmpeg and ffprobe are required for loudness matching")
    version = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, check=True).stdout
    filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, check=True).stdout
    if "ebur128" not in filters:
        fail("ffmpeg ebur128 filter is required for loudness matching")
    return ffmpeg, ffprobe, version.splitlines()[0].strip()


def measure_loudness(path):
    """Measure ITU-R BS.1770 integrated loudness and true peak with ffmpeg."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
           "-filter_complex", "ebur128=peak=true", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        fail(f"ebur128 measurement failed for {path}: {p.stderr.strip()[-500:]}")
    text = p.stderr
    idx = text.rfind("Summary:")
    summary = text[idx:] if idx >= 0 else text
    m_i = re.search(r"Integrated loudness:\s+I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS", summary)
    m_p = re.search(r"True peak:\s+Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dBFS", summary)
    if not m_i or not m_p:
        m_i = re.search(r"Integrated loudness:\s+I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS", text)
        m_p = re.search(r"True peak:\s+Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dBFS", text)
    if not m_i or not m_p:
        fail(f"could not parse ebur128 summary for {path}")
    return {"lufs": float(m_i.group(1)), "true_peak_dbtp": float(m_p.group(1))}


def check_audio_format(path, ffprobe):
    cmd = [ffprobe, "-v", "error", "-show_entries",
           "stream=codec_name,sample_rate,channels,bits_per_raw_sample,duration:format=duration",
           "-of", "json", str(path)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        fail(f"ffprobe failed for {path}: {p.stderr.strip()[-300:]}")
    info = json.loads(p.stdout)
    streams = info.get("streams", [])
    if len(streams) != 1:
        fail(f"expected one audio stream in {path}, got {len(streams)}")
    st = streams[0]
    dur = info.get("format", {}).get("duration") or st.get("duration")
    out = {
        "codec_name": st.get("codec_name"),
        "sample_rate_hz": int(st.get("sample_rate", 0)),
        "channels": int(st.get("channels", 0)),
        "bits_per_raw_sample": st.get("bits_per_raw_sample"),
        "duration_s": round(float(dur), 3) if dur is not None else None,
    }
    if out["codec_name"] != "flac" or out["sample_rate_hz"] != 48000 or out["channels"] != 2:
        fail(f"unexpected audio format for {path}: {out}")
    return out


def render_clip(src, dst, gain_db):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-i", str(src),
           "-af", f"volume={gain_db:.3f}dB",
           "-map_metadata", "-1", "-ar", "48000", "-ac", "2",
           "-c:a", "flac", "-sample_fmt", "s32", "-compression_level", "8",
           str(dst)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        fail(f"ffmpeg render failed for {src}: {p.stderr.strip()[-500:]}")


def normalize_track_clips(clip_sources, audio_dir, filenames, target_lufs, peak_limit):
    """Loudness-match rule, single and reference clips to one target."""
    names = ["rule", "single", "ref"]
    src_meas = {}
    for name in names:
        src = clip_sources[name]
        if not Path(src).is_file():
            fail(f"missing source clip: {src}")
        src_meas[name] = measure_loudness(src)
    caps = [src_meas[n]["lufs"] + (peak_limit - src_meas[n]["true_peak_dbtp"]) for n in names]
    target = min(float(target_lufs), min(caps))
    out = {}
    for name in names:
        gain = target - src_meas[name]["lufs"]
        dst = audio_dir / filenames[name]
        render_clip(clip_sources[name], dst, gain)
        meas = measure_loudness(dst)
        if abs(meas["lufs"] - target) > LOUDNESS_TOL_LU:
            fail(f"loudness mismatch for {name} ({dst.name}): target {target:.3f}, got {meas['lufs']:.3f} LUFS")
        if meas["true_peak_dbtp"] > peak_limit + PEAK_TOL_DB:
            fail(f"true peak above limit for {name} ({dst.name}): {meas['true_peak_dbtp']:.3f} dBTP")
        out[name] = {
            "source_file": Path(clip_sources[name]).name,
            "source_sha256": sha256_file(clip_sources[name]),
            "output_file": filenames[name],
            "output_sha256": sha256_file(dst),
            "source_lufs": round(src_meas[name]["lufs"], 3),
            "source_true_peak_dbtp": round(src_meas[name]["true_peak_dbtp"], 3),
            "gain_db": round(gain, 3),
            "output_lufs": round(meas["lufs"], 3),
            "output_true_peak_dbtp": round(meas["true_peak_dbtp"], 3),
        }
    pair_diff = abs(out["rule"]["output_lufs"] - out["single"]["output_lufs"])
    if pair_diff > LOUDNESS_TOL_LU:
        fail(f"pair loudness difference too large: {pair_diff:.3f} LU")
    return round(target, 3), out, pair_diff


def load_project_specs(clips_dir, manifest_path, answer_key_path, results_path):
    clips_dir = Path(clips_dir)
    manifest = json.load(open(manifest_path))
    answer = json.load(open(answer_key_path))
    results = json.load(open(results_path))
    mt = {t["id"]: t for t in manifest.get("tracks", [])}
    at = {t["id"]: t for t in answer.get("tracks", [])}
    rs = {s["song"]: s for s in results.get("songs", [])}
    if not mt or set(mt) != set(at) or set(mt) != set(rs):
        fail("track IDs do not match across manifest, answer key and results")
    specs = []
    for sid in sorted(mt):
        m, a, r = mt[sid], at[sid], rs[sid]
        if m.get("ref") is None:
            fail(f"missing reference clip for {sid}")
        ref_path = clips_dir / m["ref"]
        clips = {c["method"]: c for c in a.get("clips", [])}
        for method in ("spectral-weighted", "raw-aac", "raw-opus"):
            if method not in clips:
                fail(f"missing method {method} for {sid}")
        rule_clip = clips["spectral-weighted"]
        am = a.get("metrics", {})
        fusions = {f.get("base_name"): f for f in r.get("fusions", [])}
        if "rule_spectral_weighted" not in fusions:
            fail(f"missing rule fusion result for {sid}")
        rf = fusions["rule_spectral_weighted"]
        if abs(float(am["spectral_snr_db"]) - float(rf["snr_db"])) > 0.01 or \
           abs(float(am["spectral_lsd_db"]) - float(rf["lsd_ew20_db"])) > 0.01:
            fail(f"rule clip does not match saved rule metrics for {sid}")
        bs = r.get("best_single_snr")
        if not bs or "copy" not in bs or "format_id" not in bs:
            fail(f"missing best_single_snr for {sid}")
        copies = r.get("copies", [])
        chosen_files = r.get("rule_chosen_files", [])
        if len(chosen_files) != 2:
            fail(f"expected two rule-selected copies for {sid}")
        copy_by_file = {c.get("file"): (idx, c) for idx, c in enumerate(copies)}
        candidates = []
        for rel in chosen_files:
            if rel not in copy_by_file:
                fail(f"rule-selected copy not in copies list for {sid}: {rel}")
            cidx, c = copy_by_file[rel]
            cfamily = str(c.get("family", "")).lower()
            if cfamily == "aac":
                cmethod = "raw-aac"
            elif cfamily == "opus":
                cmethod = "raw-opus"
            else:
                fail(f"unsupported chosen copy family {cfamily} for {sid}")
            cm = c.get("metrics", {})
            if cm.get("snr_gain_db") is None or cm.get("lsd_ew20_db") is None:
                fail(f"missing metrics for chosen copy of {sid}")
            candidates.append({
                "copy_index": cidx,
                "file": rel,
                "family": cfamily,
                "format_id": str(c.get("format_id")),
                "method": cmethod,
                "snr_db": float(cm["snr_gain_db"]),
                "lsd_db": float(cm["lsd_ew20_db"]),
            })
        # Predeclared rule: higher full-track SNR; tie-break lower EW-LSD, then AAC.
        ranked = sorted(candidates, key=lambda x: (
            -x["snr_db"], x["lsd_db"], 0 if x["family"] == "aac" else 1))
        best = ranked[0]
        if (str(best["format_id"]) != str(bs["format_id"]) or
                abs(best["snr_db"] - float(bs["snr_db"])) > 1e-4 or
                best["copy_index"] != int(bs["copy"])):
            fail(f"predeclared best-single selection does not match saved result for {sid}")
        metric_key = "raw_aac_snr_db" if best["family"] == "aac" else "raw_opus_snr_db"
        if abs(float(am[metric_key]) - float(bs["snr_db"])) > 0.01:
            fail(f"best single clip does not match saved SNR for {sid}")
        best_method = best["method"]
        single_clip = clips[best_method]
        fam = best["family"]
        tone_ranked = sorted(candidates, key=lambda x: (
            x["lsd_db"], -x["snr_db"], 0 if x["family"] == "aac" else 1))
        tone_alt = tone_ranked[0]
        bsl = r.get("best_single_lsd", {})
        if bsl.get("format_id") is not None and str(tone_alt["format_id"]) != str(bsl.get("format_id")):
            fail(f"tone-metric alternative does not match saved result for {sid}")
        specs.append({
            "id": sid,
            "title": m.get("title", a.get("title", sid)),
            "uploader": m.get("uploader", a.get("uploader", "")),
            "genre": GENRES.get(sid, ""),
            "reference": ref_path,
            "rule": clips_dir / rule_clip["file"],
            "single": clips_dir / single_clip["file"],
            "source_info": {
                "rule_method": "spectral-weighted",
                "rule_file": rule_clip["file"],
                "rule_snr_db": float(am["spectral_snr_db"]),
                "rule_lsd_db": float(am["spectral_lsd_db"]),
                "best_single_metric": "higher full-track SNR; tie-break lower EW-LSD, then AAC",
                "best_single_snr_db": best["snr_db"],
                "best_single_format_id": best["format_id"],
                "best_single_family": fam,
                "best_single_copy_index": best["copy_index"],
                "best_single_file": single_clip["file"],
                "tone_metric_alternative": {
                    "format_id": tone_alt["format_id"],
                    "family": tone_alt["family"],
                    "lsd_ew20_db": tone_alt["lsd_db"],
                },
            },
        })
    return specs


def make_schedules(specs, n_listeners, seed):
    """Balanced Latin-square order, balanced A/B labels and ABX X schedule."""
    rng = random.Random(seed)
    n_tracks = len(specs)
    if n_tracks < 2 or n_tracks % 2 != 0:
        fail("balanced schedules need an even number of tracks (at least 2)")
    listeners = []
    block_idx = 0
    block_start = 0
    while block_start < n_listeners:
        base = list(range(n_tracks))
        rng.shuffle(base)
        block_size = min(n_tracks, n_listeners - block_start)
        for j in range(block_size):
            li = block_start + j
            listener_id = f"L{li + 1:02d}"
            order = [base[(p - j) % n_tracks] for p in range(n_tracks)]
            blocks = []
            for pos, ti in enumerate(order):
                rule_is_a = ((pos + block_idx) % 2 == 0)
                if rule_is_a:
                    a_role, b_role = "rule", "single"
                else:
                    a_role, b_role = "single", "rule"
                abx = [True, True, False, False]  # True means X = rule
                rng.shuffle(abx)
                trials = []
                for k, x_is_rule in enumerate(abx):
                    x_role = "rule" if x_is_rule else "single"
                    correct = "A" if x_role == a_role else "B"
                    trials.append({
                        "trial": k + 2,  # block order starts at 1
                        "x_token": f"x{k + 1}",
                        "x_role": x_role,
                        "x_clip_role": x_role,
                        "correct": correct,
                    })
                blocks.append({
                    "position": pos + 1,
                    "track_index": ti,
                    "track_id": specs[ti]["id"],
                    "rule_role": "A" if rule_is_a else "B",
                    "a_role": a_role,
                    "b_role": b_role,
                    "trials": trials,
                })
            listeners.append({"listener_id": listener_id, "blocks": blocks})
        block_start += block_size
        block_idx += 1
    return listeners


def validate_schedules(listeners, specs, n_listeners):
    n_tracks = len(specs)
    errors = []
    per_track_rule_a = {s["id"]: 0 for s in specs}
    per_track_rule_b = {s["id"]: 0 for s in specs}
    per_track_pos = {s["id"]: {p: 0 for p in range(1, n_tracks + 1)} for s in specs}
    orders = set()
    for L in listeners:
        blocks = L["blocks"]
        if len(blocks) != n_tracks:
            errors.append(f"{L['listener_id']} has {len(blocks)} blocks")
            continue
        if [b["position"] for b in blocks] != list(range(1, n_tracks + 1)):
            errors.append(f"{L['listener_id']} positions invalid")
        if sorted(b["track_id"] for b in blocks) != sorted(s["id"] for s in specs):
            errors.append(f"{L['listener_id']} track set invalid")
        orders.add(tuple(b["track_id"] for b in blocks))
        rule_a_count = sum(1 for b in blocks if b["rule_role"] == "A")
        if rule_a_count * 2 != n_tracks:
            errors.append(f"{L['listener_id']} A/B balance is {rule_a_count}/{n_tracks - rule_a_count}")
        for b in blocks:
            if b["rule_role"] == "A":
                per_track_rule_a[b["track_id"]] += 1
            else:
                per_track_rule_b[b["track_id"]] += 1
            per_track_pos[b["track_id"]][b["position"]] += 1
            if len(b["trials"]) != 4:
                errors.append(f"{L['listener_id']} {b['track_id']} has {len(b['trials'])} ABX trials")
            if sum(1 for t in b["trials"] if t["x_role"] == "rule") != 2:
                errors.append(f"{L['listener_id']} {b['track_id']} ABX X balance not 2/2")
            if sorted(t["trial"] for t in b["trials"]) != [2, 3, 4, 5]:
                errors.append(f"{L['listener_id']} {b['track_id']} ABX trial numbers invalid")
            for t in b["trials"]:
                expect = "A" if t["x_role"] == b["a_role"] else "B"
                if t["correct"] != expect:
                    errors.append(f"{L['listener_id']} {b['track_id']} trial {t['trial']} correct label invalid")
    exact = (n_listeners % n_tracks == 0)
    if exact:
        for s in specs:
            sid = s["id"]
            if per_track_rule_a[sid] != n_listeners // 2 or per_track_rule_b[sid] != n_listeners // 2:
                errors.append(f"track {sid} aggregate A/B balance not exact")
            for p, c in per_track_pos[sid].items():
                if c != n_listeners // n_tracks:
                    errors.append(f"track {sid} position {p} count {c} not {n_listeners // n_tracks}")
    if len(specs) > 1 and len(orders) == 1:
        errors.append("all listeners have the same track order")
    summary = {
        "listeners": n_listeners,
        "tracks": n_tracks,
        "exact_balance": exact,
        "distinct_track_orders": len(orders),
        "per_track_rule_a": per_track_rule_a,
        "per_track_rule_b": per_track_rule_b,
        "per_track_position_counts": {k: v for k, v in per_track_pos.items()},
        "abx_trials_per_listener": n_tracks * 4,
    }
    return errors, summary


def build_public_schedules(listeners, specs, clip_ids, ref_files, n_listeners):
    """Convert internal schedules to blind public schedule files."""
    public = []
    private = []
    for L in listeners:
        p_blocks = []
        k_blocks = []
        for b in L["blocks"]:
            ti = b["track_index"]
            spec = specs[ti]
            a_clip = clip_ids[ti][b["a_role"]]
            b_clip = clip_ids[ti][b["b_role"]]
            x_tokens = []
            k_trials = []
            for t in b["trials"]:
                x_clip = clip_ids[ti][t["x_role"]]
                k_trials.append({
                    "trial": t["trial"],
                    "x_token": t["x_token"],
                    "x_role": t["x_role"],
                    "x_clip": x_clip,
                    "correct": t["correct"],
                })
                x_tokens.append({"trial": t["trial"], "x_token": t["x_token"],
                                 "answer": None, "confidence": None})
            p_blocks.append({
                "order": b["position"],
                "track_id": spec["id"],
                "title": spec["title"],
                "genre": spec["genre"],
                "reference_clip": ref_files[ti],
                "a_clip": a_clip,
                "b_clip": b_clip,
                "preference": None,
                "confidence": None,
                "ratings": {k: None for k in RATINGS},
                "abx": x_tokens,
                "replays": {"reference": None, "A": None, "B": None},
                "comments": None,
            })
            k_blocks.append({
                "order": b["position"],
                "track_id": spec["id"],
                "rule_role": b["rule_role"],
                "a_role": b["a_role"],
                "b_role": b["b_role"],
                "a_clip": a_clip,
                "b_clip": b_clip,
                "trials": k_trials,
            })
        p_sched = {
            "listener_id": L["listener_id"],
            "session_id": f"session_{L['listener_id']}",
            "started_at": None,
            "completed_at": None,
            "adult_confirmed": None,
            "hearing_self_report": None,
            "device": None,
            "headphones": None,
            "environment": None,
            "headphone_check": {"left": None, "right": None, "passed": None},
            "practice_completed": None,
            "blocks": p_blocks,
            "comments": None,
        }
        public.append(p_sched)
        private.append({"listener_id": L["listener_id"], "blocks": k_blocks})
    return public, private


def response_template_obj():
    return {
        "study_date": DATE,
        "protocol": PROTOCOL,
        "notes": "Use each listener schedule file to present tracks in the listed order."
                 " Keep the private mapping out of the listener's view."
                 " Save completed responses as de-identified JSON outside git.",
        "questions": SCHEDULE_QUESTIONS,
        "response_fields": {
            "listener_id": "L01..L24",
            "session_id": "session_<listener_id>",
            "started_at": "ISO-8601 timestamp",
            "completed_at": "ISO-8601 timestamp",
            "adult_confirmed": "boolean",
            "hearing_self_report": "normal | other | prefer_not_to_say",
            "device": "free text",
            "headphones": "boolean",
            "environment": "free text",
            "headphone_check": {"left": "left|right|unsure", "right": "left|right|unsure", "passed": "boolean"},
            "practice_completed": "boolean",
            "blocks": {
                "order": "1..6",
                "track_id": "track ID",
                "reference_clip": "public audio filename",
                "a_clip": "opaque clip ID",
                "b_clip": "opaque clip ID",
                "preference": "A | B | TIE",
                "confidence": "1..5",
                "ratings": {k: "+2 | +1 | 0 | -1 | -2 | null" for k in RATINGS},
                "abx": [{"trial": "2..5", "x_token": "opaque token", "answer": "A | B", "confidence": "1..5 or null"}],
                "replays": "non-negative integer counts or null",
                "comments": "free text or null",
            },
            "comments": "free text or null",
        },
        "allowed_values": {
            "preference": ["A", "B", "TIE"],
            "rating": [2, 1, 0, -1, -2, None],
            "abx_answer": ["A", "B"],
            "confidence": [1, 2, 3, 4, 5],
        },
        "exclusion_criteria": "Failed left/right headphone check; incomplete blocks; technical failure unrelated to clip preference; duplicate session; acknowledged access to private mapping. No result-based exclusions.",
    }


def blindness_errors(public_dir):
    public_dir = Path(public_dir)
    errors = []
    n_scanned = 0
    forbidden_public_dir = public_dir / "private"
    if forbidden_public_dir.exists():
        errors.append("private directory found under public")
    for path in sorted(public_dir.rglob("*")):
        if not path.is_file():
            continue
        n_scanned += 1
        if FORBIDDEN_PUBLIC_RE.search(path.name):
            errors.append(f"forbidden method token in public filename {path.name}")
        if path.suffix == ".json":
            text = path.read_text(encoding="utf-8")
            for m in FORBIDDEN_PUBLIC_RE.finditer(text):
                ctx = text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")
                errors.append(f"forbidden token {m.group(0)!r} in {path.relative_to(public_dir)}: ...{ctx}...")
            for m in LOCAL_PATH_RE.finditer(text):
                errors.append(f"local path pattern {m.group(0)!r} in {path.relative_to(public_dir)}")
        elif path.suffix != ".flac":
            errors.append(f"unexpected public file type {path.relative_to(public_dir)}")
    return errors, n_scanned


def build_study(specs, out_dir, n_listeners=24, seed=SEED, target_lufs=TARGET_LUFS,
                peak_limit=PEAK_LIMIT_DBTP, force=False, ffmpeg_info=None):
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        if not force:
            fail(f"output directory is not empty: {out_dir} (use --force to replace)")
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    public_dir = out_dir / "public"
    private_dir = out_dir / "private"
    audio_dir = public_dir / "audio"
    sched_dir = public_dir / "schedules"
    for d in (public_dir, private_dir, audio_dir, sched_dir):
        d.mkdir(parents=True, exist_ok=True)
    if ffmpeg_info is None:
        ffmpeg_info = check_ffmpeg()
    ffmpeg, ffprobe, ffmpeg_version = ffmpeg_info
    if not specs:
        fail("no track specs supplied")
    if len(specs) % 2 != 0:
        fail("track count must be even for balanced hidden ordering")
    specs = sorted(specs, key=lambda s: s["id"])
    n_tracks = len(specs)

    # clip IDs and files: opaque, generated before audio rendering
    clip_ids = {}
    for ti, spec in enumerate(specs):
        clip_ids[ti] = {}
        for role in ("rule", "single"):
            cid = "clip_" + opaque_token(seed, spec["id"], role, "opaque-clip", n=12) + ".flac"
            clip_ids[ti][role] = cid
    ref_files = {ti: f"reference_{ti + 1:02d}.flac" for ti in range(n_tracks)}

    # loudness-match and render every track; validate hash and loudness
    public_tracks = []
    private_tracks = []
    max_pair_diff = 0.0
    max_target_err = 0.0
    max_peak = -999.0
    all_audio_hashes = {}
    clip_durations = []
    for ti, spec in enumerate(specs):
        clip_sources = {"rule": spec["rule"], "single": spec["single"], "ref": spec["reference"]}
        filenames = {"rule": clip_ids[ti]["rule"], "single": clip_ids[ti]["single"], "ref": ref_files[ti]}
        target, norm, pair_diff = normalize_track_clips(
            clip_sources, audio_dir, filenames, target_lufs, peak_limit)
        max_pair_diff = max(max_pair_diff, pair_diff)
        ref_duration = None
        for role in ("rule", "single", "ref"):
            m = norm[role]
            max_target_err = max(max_target_err, abs(m["output_lufs"] - target))
            max_peak = max(max_peak, m["output_true_peak_dbtp"])
            fmt = check_audio_format(audio_dir / m["output_file"], ffprobe)
            if role == "ref":
                ref_duration = fmt["duration_s"]
            if fmt["bits_per_raw_sample"] != "24":
                fail(f"expected 24-bit FLAC, got {fmt} for {m['output_file']}")
            if m["output_sha256"] != sha256_file(audio_dir / m["output_file"]):
                fail(f"output hash mismatch for {m['output_file']}")
            all_audio_hashes[m["output_file"]] = m["output_sha256"]
            clip_durations.append(fmt["duration_s"])
        # public clip records have no role labels; sort by opaque file name
        pub_clips = []
        for role in ("rule", "single"):
            m = norm[role]
            pub_clips.append({
                "clip_id": m["output_file"],
                "sha256": m["output_sha256"],
                "duration_s": fmt["duration_s"],
                "lufs": m["output_lufs"],
                "true_peak_dbtp": m["output_true_peak_dbtp"],
            })
        pub_clips.sort(key=lambda c: c["clip_id"])
        public_tracks.append({
            "track_id": spec["id"],
            "title": spec["title"],
            "uploader": spec["uploader"],
            "genre": spec["genre"],
            "reference_clip": ref_files[ti],
            "reference_sha256": norm["ref"]["output_sha256"],
            "reference_duration_s": ref_duration,
            "reference_lufs": norm["ref"]["output_lufs"],
            "reference_true_peak_dbtp": norm["ref"]["output_true_peak_dbtp"],
            "clips": pub_clips,
        })
        private_tracks.append({
            "track_id": spec["id"],
            "title": spec["title"],
            "uploader": spec["uploader"],
            "genre": spec["genre"],
            "target_lufs": target,
            "pair_loudness_diff_lu": round(pair_diff, 3),
            "clips": {
                norm["rule"]["output_file"]: {"role": "frozen_rule", **norm["rule"], "clip_role": "rule"},
                norm["single"]["output_file"]: {"role": "best_single", **norm["single"], "clip_role": "single"},
            },
            "reference": {"role": "reference", **norm["ref"]},
            "source_selection": spec.get("source_info", {}),
        })

    # schedules and randomization validation
    listeners = make_schedules(specs, n_listeners, seed)
    balance_errors, balance_summary = validate_schedules(listeners, specs, n_listeners)
    if balance_errors:
        fail("randomization validation failed: " + "; ".join(balance_errors))
    public_scheds, private_listeners = build_public_schedules(
        listeners, specs, clip_ids, ref_files, n_listeners)
    for ps in public_scheds:
        fn = sched_dir / f"{ps['listener_id']}_schedule.json"
        fn.write_text(json.dumps(ps, indent=1) + "\n", encoding="utf-8")

    template = response_template_obj()
    template_path = public_dir / "response_template.json"
    template_text = json.dumps(template, indent=1) + "\n"
    template_path.write_text(template_text, encoding="utf-8")

    public_manifest = {
        "study_date": DATE,
        "protocol": PROTOCOL,
        "note": "Blind listening study public package. Keep the private answer key separate until all responses are collected.",
        "clip_seconds": round(float(clip_durations[0]), 3) if clip_durations else None,
        "sample_rate_hz": 48000,
        "channels": 2,
        "audio_format": "FLAC 24-bit",
        "target_lufs": round(float(target_lufs), 3),
        "peak_limit_dbtp": round(float(peak_limit), 3),
        "listeners_planned": n_listeners,
        "schedules": [f"schedules/{s['listener_id']}_schedule.json" for s in public_scheds],
        "response_template": "response_template.json",
        "tracks": public_tracks,
        "loudness_validation": {
            "max_pair_difference_lu": round(max_pair_diff, 3),
            "max_target_error_lu": round(max_target_err, 3),
            "max_true_peak_dbtp": round(max_peak, 3),
            "tolerance_lu": LOUDNESS_TOL_LU,
            "peak_tolerance_db": PEAK_TOL_DB,
        },
    }
    manifest_path = public_dir / "manifest.json"
    manifest_text = json.dumps(public_manifest, indent=1) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")

    # blindness scan before writing anything private
    b_errors, n_scanned = blindness_errors(public_dir)
    if b_errors:
        fail("blindness validation failed: " + "; ".join(b_errors[:10]))

    public_files = {}
    for path in sorted(public_dir.rglob("*")):
        if path.is_file():
            rel = path.relative_to(public_dir).as_posix()
            public_files[rel] = sha256_file(path)

    answer_key = {
        "study_date": DATE,
        "protocol": PROTOCOL,
        "generated_with": "research/scripts/listening_study.py",
        "ffmpeg_version": ffmpeg_version,
        "seed": seed,
        "listeners_planned": n_listeners,
        "tracks": private_tracks,
        "randomization_validation": balance_summary,
        "blindness_validation": {"public_files_scanned": n_scanned, "errors": []},
        "public_file_hashes": public_files,
        "listeners": private_listeners,
        "note": "Private answer key. Do not show to listeners or serve in the public package before responses are locked.",
    }
    # include enough to verify X mapping per listener without leaking into public files
    answer_key_text = json.dumps(answer_key, indent=1) + "\n"
    if LOCAL_PATH_RE.search(answer_key_text):
        fail("local path pattern found in answer key")
    (private_dir / "answer_key.json").write_text(answer_key_text, encoding="utf-8")

    return {
        "out_dir": out_dir,
        "manifest": public_manifest,
        "answer_key": answer_key,
        "validation": {
            "loudness": public_manifest["loudness_validation"],
            "randomization": balance_summary,
            "blindness": {"public_files_scanned": n_scanned, "errors": []},
        },
    }


def tree_hashes(root):
    root = Path(root)
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = sha256_file(p)
    return out


def write_synthetic_wav(path, sr, duration_s, base_freq, amp, seed, extra_tones=()):
    n = int(sr * duration_s)
    rng = random.Random(seed)
    frames = bytearray()
    for i in range(n):
        t = i / sr
        env = 0.55 + 0.45 * math.sin(2.0 * math.pi * 0.7 * t) ** 2
        l = amp * env * math.sin(2.0 * math.pi * base_freq * t + 0.15)
        r = amp * env * math.sin(2.0 * math.pi * base_freq * t + 0.35)
        for f, a in extra_tones:
            l += amp * a * math.sin(2.0 * math.pi * f * t)
            r += amp * a * math.sin(2.0 * math.pi * f * t + 0.2)
        l += 0.002 * (rng.random() * 2 - 1)
        r += 0.002 * (rng.random() * 2 - 1)
        li = max(-32767, min(32767, int(round(l * 32767))))
        ri = max(-32767, min(32767, int(round(r * 32767))))
        frames += int(li).to_bytes(2, "little", signed=True)
        frames += int(ri).to_bytes(2, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(frames))


def self_check():
    ffmpeg_info = check_ffmpeg()
    ffmpeg, ffprobe, ffmpeg_version = ffmpeg_info
    errors = []
    details = {"ffmpeg_version": ffmpeg_version, "checks": {}}
    with tempfile.TemporaryDirectory(prefix="waveloom-listening-selfcheck-") as td:
        td = Path(td)
        src = td / "src"
        src.mkdir()
        specs = []
        for i, (base, lab) in enumerate(((220.0, "A"), (330.0, "B"))):
            ref = src / f"syn_{lab}_ref.wav"
            rule = src / f"syn_{lab}_mix.wav"
            single = src / f"syn_{lab}_one.wav"
            write_synthetic_wav(ref, 48000, 3.0, base, 0.45, 100 + i, ((base * 2.0, 0.25),))
            write_synthetic_wav(rule, 48000, 3.0, base, 0.40, 200 + i, ((base * 3.0, 0.30), (base * 5.0, 0.12)))
            write_synthetic_wav(single, 48000, 3.0, base, 0.12, 300 + i, ())
            specs.append({
                "id": f"syn_{lab}",
                "title": f"Synthetic track {lab}",
                "uploader": "Project synthetic audio generator",
                "genre": "test",
                "reference": ref,
                "rule": rule,
                "single": single,
                "source_info": {"synthetic": True},
            })
        out1 = td / "out1"
        out2 = td / "out2"
        try:
            res1 = build_study(specs, out1, n_listeners=4, seed=SEED, ffmpeg_info=ffmpeg_info)
            res2 = build_study(specs, out2, n_listeners=4, seed=SEED, ffmpeg_info=ffmpeg_info)
        except Exception as e:
            errors.append(f"self-check build failed: {e}")
            return {"status": "FAIL", "errors": errors, "details": details}
        # determinism
        h1 = tree_hashes(out1)
        h2 = tree_hashes(out2)
        if h1 != h2:
            errors.append("build is not deterministic for the same inputs and seed")
        details["checks"]["determinism"] = {"identical_tree": h1 == h2, "files": len(h1)}
        # loudness checks
        lv = res1["validation"]["loudness"]
        loud_ok = (lv["max_pair_difference_lu"] <= LOUDNESS_TOL_LU and
                   lv["max_target_error_lu"] <= LOUDNESS_TOL_LU and
                   lv["max_true_peak_dbtp"] <= PEAK_LIMIT_DBTP + PEAK_TOL_DB)
        if not loud_ok:
            errors.append(f"loudness validation out of tolerance: {lv}")
        details["checks"]["loudness_matching"] = {"passed": loud_ok, **lv}
        # randomization checks
        rv = res1["validation"]["randomization"]
        rand_ok = rv["exact_balance"] and rv["distinct_track_orders"] > 1
        if not rand_ok:
            errors.append(f"randomization validation failed: {rv}")
        details["checks"]["randomization"] = {
            "passed": rand_ok,
            "listeners": rv["listeners"],
            "tracks": rv["tracks"],
            "exact_balance": rv["exact_balance"],
            "distinct_track_orders": rv["distinct_track_orders"],
            "per_track_rule_a": rv["per_track_rule_a"],
            "per_track_rule_b": rv["per_track_rule_b"],
        }
        # blindness scan and negative control
        b_err, n_scanned = blindness_errors(out1 / "public")
        if b_err:
            errors.append("blindness scan failed on valid output: " + "; ".join(b_err[:3]))
        neg = td / "negative_public"
        neg.mkdir()
        (neg / "leak.json").write_text(json.dumps({"note": "this is the frozen rule clip"}), encoding="utf-8")
        neg_err, _ = blindness_errors(neg)
        neg_caught = bool(neg_err)
        if not neg_caught:
            errors.append("negative blindness test did not catch a leaked token")
        details["checks"]["blindness_scan"] = {
            "passed": not b_err and neg_caught,
            "public_files_scanned": n_scanned,
            "leaks": len(b_err),
            "negative_leak_test_caught": neg_caught,
        }
        # hashes and response template
        ak = json.load(open(out1 / "private" / "answer_key.json"))
        pub_hash_ok = True
        for rel, h in ak["public_file_hashes"].items():
            p = out1 / "public" / rel
            if not p.is_file() or sha256_file(p) != h:
                pub_hash_ok = False
        audio_hashes_ok = all(
            sha256_file(out1 / "public" / fn) == h
            for fn, h in ak["public_file_hashes"].items() if fn.startswith("audio/")
        ) if pub_hash_ok else False
        template = json.load(open(out1 / "public" / "response_template.json"))
        template_ok = ("questions" in template and "response_fields" in template and
                       "allowed_values" in template)
        if not (pub_hash_ok and audio_hashes_ok and template_ok):
            errors.append("hash or response template validation failed")
        details["checks"]["hashes_and_template"] = {
            "passed": pub_hash_ok and audio_hashes_ok and template_ok,
            "public_files": len(ak["public_file_hashes"]),
            "audio_files": sum(1 for k in ak["public_file_hashes"] if k.startswith("audio/")),
            "answer_key_tracks": len(ak["tracks"]),
            "response_template": template_ok,
        }
        # answer key contains mapping and hashes but no local paths
        key_text = (out1 / "private" / "answer_key.json").read_text(encoding="utf-8")
        key_ok = ("frozen_rule" in key_text and "best_single" in key_text and
                  "source_sha256" in key_text and not LOCAL_PATH_RE.search(key_text))
        if not key_ok:
            errors.append("private answer key mapping/hash/path validation failed")
        details["checks"]["private_answer_key"] = {"passed": key_ok}
        # schedules give exact hidden balance for 4 listeners x 2 tracks
        details["checks"]["schedule_shape"] = {
            "schedules_written": len(list((out1 / "public" / "schedules").glob("*.json"))),
            "expected": 4,
        }
        if details["checks"]["schedule_shape"]["schedules_written"] != 4:
            errors.append("wrong number of public schedule files")
    status = "PASS" if not errors else "FAIL"
    return {"status": status, "errors": errors, "details": details}


def main():
    ap = argparse.ArgumentParser(description="Blind listening study stimulus generator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("self-check", help="verify generator logic on small synthetic signals")
    sc.add_argument("--json", action="store_true")
    b = sub.add_parser("build", help="build public and private listening study package from local audio")
    b.add_argument("--clips-dir", required=True)
    b.add_argument("--manifest", required=True)
    b.add_argument("--answer-key", required=True)
    b.add_argument("--results", required=True)
    b.add_argument("--out-dir", required=True)
    b.add_argument("--seed", type=int, default=SEED)
    b.add_argument("--listeners", type=int, default=24)
    b.add_argument("--target-lufs", type=float, default=TARGET_LUFS)
    b.add_argument("--peak-limit-dbtp", type=float, default=PEAK_LIMIT_DBTP)
    b.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.cmd == "self-check":
        result = self_check()
        print(json.dumps(result, indent=1))
        sys.exit(0 if result["status"] == "PASS" else 1)
    # build
    if args.listeners < 2:
        fail("--listeners must be at least 2")
    specs = load_project_specs(args.clips_dir, args.manifest, args.answer_key, args.results)
    res = build_study(specs, args.out_dir, n_listeners=args.listeners, seed=args.seed,
                      target_lufs=args.target_lufs, peak_limit=args.peak_limit_dbtp,
                      force=args.force)
    summary = {
        "status": "built",
        "output_directory_written": True,
        "tracks": len(specs),
        "listeners": args.listeners,
        "manifest_tracks": len(res["manifest"]["tracks"]),
        "validation": res["validation"],
    }
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"status": "FAIL", "error": str(e)}, indent=1), file=sys.stderr)
        sys.exit(1)
