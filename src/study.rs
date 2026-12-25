use crate::audio::{decode, Audio};
use crate::dsp::align_sources;
use crate::fuse::{fuse_sources, Method};
use crate::ingest::{now_iso, rejected_root_for};
use crate::metrics::{check_reference_leak, evaluate, EvalMetrics};
use crate::profiles::{self, selection_json, CopyOption, PROFILES_PATH};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::path::{Path, PathBuf};

const REAL_ROOT: &str = "experiments/real";
const REAL_RESULTS: &str = "experiments/real/results.json";
const DS_ROOT: &str = "experiments/validation/dataset/musdb_cc30";
const MIX_OUT: &str = "experiments/studies/mix_study.json";
const MIX_ROWS: &str = "experiments/studies/mix_rows.jsonl";

fn json_f64(v: Option<f64>) -> Value {
    match v {
        Some(x) if x.is_finite() => json!((x * 1_000_000.0).round() / 1_000_000.0),
        _ => Value::Null,
    }
}

fn metrics_value(m: &EvalMetrics) -> Value {
    serde_json::to_value(m).unwrap_or(Value::Null)
}

struct FusionEval {
    name: String,
    method: &'static str,
    indices: Vec<usize>,
    metrics: EvalMetrics,
}

fn eval_fusion(name: &str, method: Method, indices: &[usize], audio: &[Audio], reference: &Audio) -> Result<FusionEval, String> {
    let selected: Vec<Audio> = indices.iter().map(|&i| audio[i].clone()).collect();
    let aligned = align_sources(&selected)?;
    let fused = fuse_sources(&aligned.sources, method)?;
    let metrics = evaluate(reference, &fused, None)?;
    Ok(FusionEval {
        name: name.to_string(),
        method: method.name(),
        indices: indices.to_vec(),
        metrics,
    })
}

// ---------------------------------------------------------------------------
// Real song study
// ---------------------------------------------------------------------------

fn run_one_real_song(song_dir: &Path, profiles: &Value, profiles_path: &str) -> Result<Value, String> {
    let manifest_path = song_dir.join("manifest.json");
    let manifest: Value = serde_json::from_str(&fs::read_to_string(&manifest_path).map_err(|e| format!("read {}: {}", manifest_path.display(), e))?)
        .map_err(|e| format!("manifest json: {}", e))?;
    let song_id = manifest.get("song").and_then(Value::as_str).unwrap_or("").to_string();
    let title = manifest.get("title").and_then(Value::as_str).unwrap_or("").to_string();
    let uploader = manifest.get("uploader").and_then(Value::as_str).unwrap_or("").to_string();
    let ref_path = song_dir.join(manifest.pointer("/reference/file").and_then(Value::as_str).unwrap_or("reference.flac"));
    let reference = decode(&ref_path, None)?;
    let copies_json = manifest.get("copies").and_then(Value::as_array).cloned().unwrap_or_default();
    let mut copy_audios = Vec::with_capacity(copies_json.len());
    let mut copies_docs = Vec::new();
    for (i, c) in copies_json.iter().enumerate() {
        let rel = c.get("file").and_then(Value::as_str).unwrap_or("");
        let path = song_dir.join(rel);
        let a = decode(&path, None)?;
        let m = evaluate(&reference, &a, None)?;
        copies_docs.push(json!({
            "index": i,
            "format_id": c.get("format_id").cloned().unwrap_or(Value::Null),
            "file": rel,
            "family": c.get("family").cloned().unwrap_or(Value::Null),
            "codec": c.get("codec").cloned().unwrap_or(Value::Null),
            "profile": c.get("profile").cloned().unwrap_or(Value::Null),
            "declared_abr_kbps": c.get("declared_abr_kbps").cloned().unwrap_or(Value::Null),
            "file_bitrate_kbps": c.get("file_bitrate_kbps").cloned().unwrap_or(Value::Null),
            "sample_rate_hz": c.get("sample_rate_hz").cloned().unwrap_or(Value::Null),
            "metrics": metrics_value(&m),
        }));
        copy_audios.push(a);
    }
    if copy_audios.len() < 2 {
        return Err(format!("{}: fewer than two copies", song_id));
    }
    let checks: Vec<(String, f64, f64)> = copies_docs
        .iter()
        .map(|c| {
            (
                c["format_id"].as_str().unwrap_or("").to_string(),
                c.pointer("/metrics/snr_gain_db").and_then(Value::as_f64).unwrap_or(f64::NEG_INFINITY),
                c.pointer("/metrics/lsd_ew20_db").and_then(Value::as_f64).unwrap_or(f64::INFINITY),
            )
        })
        .collect();
    let reference_check = check_reference_leak(&checks);
    if !reference_check.valid {
        return Ok(json!({
            "status": "rejected_bad_reference",
            "song": song_id,
            "title": title,
            "uploader": uploader,
            "reference": manifest.get("reference").cloned().unwrap_or(Value::Null),
            "n_copies": copies_docs.len(),
            "reference_check": reference_check,
        }));
    }
    let options = profiles::real_copy_options(&manifest);
    let sel_tone = profiles::select_copies(profiles, &options, Some(&song_id), None, "tone");
    let sel_cut = profiles::select_copies(profiles, &options, Some(&song_id), None, "cutoff");
    let rule_indices = |sel: &profiles::Selection| -> Vec<usize> {
        let mut v = Vec::new();
        if let Some(i) = sel.low_index { v.push(i); }
        if let Some(i) = sel.high_index { if Some(i) != sel.low_index { v.push(i); } }
        v
    };

    let mut fusions = Vec::new();
    let all: Vec<usize> = (0..copy_audios.len()).collect();
    let rule_chosen = rule_indices(&sel_tone);
    if rule_chosen.len() >= 2 {
        for (label, method) in [
            ("rule_spectral_weighted", Method::SpectralWeighted),
            ("rule_waveform_avg", Method::WaveformAvg),
        ] {
            match eval_fusion(label, method, &rule_chosen, &copy_audios, &reference) {
                Ok(mut f) => {
                    f.name = format!("{} [{}]", label, rule_chosen.iter().map(|&i| options[i].label.clone()).collect::<Vec<_>>().join(" + "));
                    fusions.push(f);
                }
                Err(e) => eprintln!("{} {}: {}", song_id, label, e),
            }
        }
    }
    // Also test cutoff-selected pair if it differs.
    let cut_chosen = rule_indices(&sel_cut);
    if cut_chosen.len() >= 2 && cut_chosen != rule_chosen {
        if let Ok(mut f) = eval_fusion("rule_cutoff_spectral_weighted", Method::SpectralWeighted, &cut_chosen, &copy_audios, &reference) {
            f.name = format!("{} [{}]", f.name, cut_chosen.iter().map(|&i| options[i].label.clone()).collect::<Vec<_>>().join(" + "));
            fusions.push(f);
        }
    }
    // All copies and simple average comparisons.
    if all.len() >= 2 {
        for (label, method) in [
            ("all_spectral_weighted", Method::SpectralWeighted),
            ("all_waveform_avg", Method::WaveformAvg),
        ] {
            if let Ok(mut f) = eval_fusion(label, method, &all, &copy_audios, &reference) {
                f.name = label.to_string();
                fusions.push(f);
            }
        }
    }
    // Within-family comparisons: AAC pair and top-two Opus pair.
    for fam in ["aac", "opus"] {
        let mut idxs: Vec<usize> = options.iter().filter(|c| c.family == fam).map(|c| c.index).collect();
        idxs.sort_by(|&a, &b| options[b].bitrate_kbps.partial_cmp(&options[a].bitrate_kbps).unwrap_or(std::cmp::Ordering::Equal));
        idxs.truncate(2);
        if idxs.len() == 2 {
            if let Ok(f) = eval_fusion(&format!("{}_pair_spectral_weighted", fam), Method::SpectralWeighted, &idxs, &copy_audios, &reference) {
                fusions.push(f);
            }
        }
    }

    // Best single metrics.
    let mut best_snr = f64::NEG_INFINITY;
    let mut best_snr_idx = 0usize;
    let mut best_lsd = f64::INFINITY;
    let mut best_lsd_idx = 0usize;
    for (i, c) in copies_docs.iter().enumerate() {
        let m = &c["metrics"];
        let snr = m.get("snr_gain_db").and_then(Value::as_f64).unwrap_or(f64::NEG_INFINITY);
        let lsd = m.get("lsd_ew20_db").and_then(Value::as_f64).unwrap_or(f64::INFINITY);
        if snr > best_snr { best_snr = snr; best_snr_idx = i; }
        if lsd < best_lsd { best_lsd = lsd; best_lsd_idx = i; }
    }
    let fusion_docs: Vec<Value> = fusions
        .iter()
        .map(|f| {
            let snr = f.metrics.snr_gain_db;
            let lsd = f.metrics.lsd_ew20_db;
            let d_snr = snr - best_snr;
            let d_lsd = lsd - best_lsd;
            json!({
                "name": f.name,
                "base_name": f.name.split(" [").next().unwrap_or(""),
                "method": f.method,
                "members": f.indices.iter().map(|&i| options[i].label.clone()).collect::<Vec<_>>(),
                "snr_db": snr,
                "lsd_ew20_db": lsd,
                "delta_snr_vs_best_single": (d_snr * 1_000_000.0).round() / 1_000_000.0,
                "delta_lsd_vs_best_single": (d_lsd * 1_000_000.0).round() / 1_000_000.0,
                "beats_best_single_snr": snr > best_snr,
                "beats_best_single_lsd": lsd < best_lsd,
                "metrics": metrics_value(&f.metrics),
            })
        })
        .collect();

    Ok(json!({
        "status": "ok",
        "song": song_id,
        "title": title,
        "uploader": uploader,
        "reference": manifest.get("reference").cloned().unwrap_or(Value::Null),
        "reference_check": reference_check,
        "profiles": profiles_path,
        "n_copies": copies_docs.len(),
        "copies": copies_docs,
        "selection_tone": selection_json(&sel_tone, &options),
        "selection_cutoff": selection_json(&sel_cut, &options),
        "rule_chosen_files": rule_chosen.iter().map(|&i| copies_docs[i]["file"].clone()).collect::<Vec<_>>(),
        "best_single_snr": json!({"copy": best_snr_idx, "format_id": copies_docs[best_snr_idx]["format_id"], "snr_db": best_snr}),
        "best_single_lsd": json!({"copy": best_lsd_idx, "format_id": copies_docs[best_lsd_idx]["format_id"], "lsd_ew20_db": best_lsd}),
        "fusions": fusion_docs,
    }))
}

fn rejected_doc_from_manifest(manifest: &Value, folder: &Path) -> Value {
    json!({
        "status": "rejected_bad_reference",
        "song": manifest.get("song").cloned().unwrap_or(Value::Null),
        "title": manifest.get("title").cloned().unwrap_or(Value::Null),
        "uploader": manifest.get("uploader").cloned().unwrap_or(Value::Null),
        "reference": manifest.get("reference").cloned().unwrap_or(Value::Null),
        "n_copies": manifest.get("copies").and_then(Value::as_array).map(|a| a.len()).unwrap_or(0),
        "reference_check": manifest.get("reference_check").cloned().unwrap_or(Value::Null),
        "folder": folder.display().to_string(),
    })
}

fn load_rejected(root: &Path) -> Vec<Value> {
    let rroot = rejected_root_for(root);
    let mut out = Vec::new();
    if let Ok(rd) = fs::read_dir(&rroot) {
        for e in rd.flatten() {
            let dir = e.path();
            if !dir.is_dir() { continue; }
            let mp = dir.join("manifest.json");
            if let Ok(text) = fs::read_to_string(&mp) {
                if let Ok(m) = serde_json::from_str::<Value>(&text) {
                    if m.get("reference_valid").and_then(Value::as_bool) == Some(false) {
                        out.push(rejected_doc_from_manifest(&m, &dir));
                    }
                }
            }
        }
    }
    out.sort_by(|a, b| a["song"].as_str().unwrap_or("").cmp(b["song"].as_str().unwrap_or("")));
    out
}

pub fn run_real_study(args: &[String]) -> Result<(), String> {
    let mut root = PathBuf::from(REAL_ROOT);
    let mut out = PathBuf::from(REAL_RESULTS);
    let mut profiles_path = PROFILES_PATH.to_string();
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let next = |i: &mut usize, flag: &str| -> Result<String, String> {
            *i += 1;
            args.get(*i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--out-root" { root = PathBuf::from(next(&mut i, "--out-root")?); }
        else if a == "--out" { out = PathBuf::from(next(&mut i, "--out")?); }
        else if a == "--profiles" { profiles_path = next(&mut i, "--profiles")?; }
        else { return Err(format!("unknown real-study option '{}'", a)); }
        i += 1;
    }
    let profiles: Value = serde_json::from_str(&fs::read_to_string(&profiles_path).map_err(|e| format!("read {}: {}", profiles_path, e))?)
        .map_err(|e| format!("profiles json: {}", e))?;
    let mut dirs: Vec<PathBuf> = fs::read_dir(&root)
        .map_err(|e| format!("read {}: {}", root.display(), e))?
        .filter_map(|e| e.ok())
        .map(|e| e.path())
        .filter(|p| p.is_dir() && p.join("manifest.json").is_file())
        .collect();
    dirs.sort();
    if dirs.is_empty() {
        return Err(format!("no song folders with manifest.json in {}", root.display()));
    }
    let pre_rejected = load_rejected(&root);
    println!("real study: {} active songs, {} threads", dirs.len(), 3usize.min(dirs.len().max(1)));
    let pool = rayon::ThreadPoolBuilder::new().num_threads(3usize.min(dirs.len().max(1))).build().map_err(|e| e.to_string())?;
    let results: Vec<(PathBuf, Result<Value, String>)> = pool.install(|| {
        dirs.par_iter()
            .map(|d| {
                let r = run_one_real_song(d, &profiles, &profiles_path);
                match &r {
                    Ok(v) if v["status"].as_str() == Some("ok") => println!("  {}: {} copies, {} fusions", v["song"].as_str().unwrap_or(""), v["n_copies"], v["fusions"].as_array().map(|a| a.len()).unwrap_or(0)),
                    Ok(v) => println!("  {}: REFERENCE REJECTED ({})", v["song"].as_str().unwrap_or(""), v.pointer("/reference_check/reason").and_then(Value::as_str).unwrap_or("")),
                    Err(e) => eprintln!("  ERROR {}: {}", d.display(), e),
                }
                (d.clone(), r)
            })
            .collect()
    });
    let rejected_root = rejected_root_for(&root);
    let mut songs = Vec::new();
    let mut rejected: Vec<Value> = Vec::new();
    for (dir, r) in results {
        let val = r?;
        if val.get("status").and_then(Value::as_str) == Some("rejected_bad_reference") {
            let sid = val["song"].as_str().unwrap_or("").to_string();
            let mut dest = dir.clone();
            if !sid.is_empty() {
                fs::create_dir_all(&rejected_root).map_err(|e| format!("create {}: {}", rejected_root.display(), e))?;
                dest = rejected_root.join(&sid);
                if dest != dir {
                    if dest.exists() {
                        fs::remove_dir_all(&dest).map_err(|e| format!("replace old rejected {}: {}", dest.display(), e))?;
                    }
                    fs::rename(&dir, &dest).map_err(|e| format!("move rejected {} -> {}: {}", dir.display(), dest.display(), e))?;
                }
            }
            let mp = dest.join("manifest.json");
            if let Ok(text) = fs::read_to_string(&mp) {
                if let Ok(mut m) = serde_json::from_str::<Value>(&text) {
                    m["reference_valid"] = json!(false);
                    m["reference_check"] = val["reference_check"].clone();
                    m["rejected_at"] = json!(now_iso());
                    let _ = fs::write(&mp, serde_json::to_string_pretty(&m).unwrap() + "\n");
                }
            }
            rejected.push(json!({
                "status": "rejected_bad_reference",
                "song": val["song"],
                "title": val["title"],
                "uploader": val["uploader"],
                "reference": val["reference"],
                "n_copies": val["n_copies"],
                "reference_check": val["reference_check"],
                "folder": dest.display().to_string(),
            }));
        } else {
            let mp = dir.join("manifest.json");
            if let Ok(text) = fs::read_to_string(&mp) {
                if let Ok(mut m) = serde_json::from_str::<Value>(&text) {
                    m["reference_valid"] = json!(true);
                    m["reference_check"] = val["reference_check"].clone();
                    let _ = fs::write(&mp, serde_json::to_string_pretty(&m).unwrap() + "\n");
                }
            }
            songs.push(val);
        }
    }
    for p in pre_rejected {
        let sid = p["song"].as_str().unwrap_or("");
        if !rejected.iter().any(|r| r["song"].as_str() == Some(sid)) {
            rejected.push(p);
        }
    }
    rejected.sort_by(|a, b| a["song"].as_str().unwrap_or("").cmp(b["song"].as_str().unwrap_or("")));
    let doc = json!({
        "tool": "audio-reconstruct real-study (Rust)",
        "generated_at": now_iso(),
        "reference": "each song's FLAC file in its own folder; reference leak check excludes non-independent FLACs",
        "reference_check": {
            "reject_if_snr_db_gte": crate::metrics::REFERENCE_LEAK_SNR_DB,
            "or_snr_db_gte": crate::metrics::REFERENCE_LEAK_SNR_WITH_LOW_LSD_DB,
            "and_lsd_db_lte": crate::metrics::REFERENCE_LEAK_LSD_DB,
        },
        "profiles": profiles_path,
        "rule": "available family with highest matched-128 low-band SNR + different available family with lowest matched-128 EW-LSD <=20k; highest-bitrate copy in each family; spectral-weighted fusion",
        "n_songs": songs.len(),
        "n_rejected": rejected.len(),
        "songs": songs,
        "rejected": rejected,
    });
    if let Some(parent) = out.parent() { fs::create_dir_all(parent).map_err(|e| e.to_string())?; }
    fs::write(&out, serde_json::to_string_pretty(&doc).unwrap() + "\n").map_err(|e| format!("write {}: {}", out.display(), e))?;
    println!("wrote {} ({} valid songs, {} rejected references)", out.display(), doc["n_songs"], doc["n_rejected"]);
    Ok(())
}

// ---------------------------------------------------------------------------
// Controlled mix study
// ---------------------------------------------------------------------------

#[derive(Clone, Copy)]
struct VariantMeta {
    family: &'static str,
    encoder_id: &'static str,
    target_kbps: f64,
}

fn variant_meta(id: &str) -> Option<VariantMeta> {
    Some(match id {
        "aac_ff_64" => VariantMeta { family: "aac", encoder_id: "aac|ffmpeg_aac", target_kbps: 64.0 },
        "aac_ff_128" => VariantMeta { family: "aac", encoder_id: "aac|ffmpeg_aac", target_kbps: 128.0 },
        "aac_fdk_128" => VariantMeta { family: "aac", encoder_id: "aac|libfdk_aac", target_kbps: 128.0 },
        "opus_64" => VariantMeta { family: "opus", encoder_id: "opus|libopus", target_kbps: 64.0 },
        "opus_128" => VariantMeta { family: "opus", encoder_id: "opus|libopus", target_kbps: 128.0 },
        "opus_160" => VariantMeta { family: "opus", encoder_id: "opus|libopus", target_kbps: 160.0 },
        "mp3_128" => VariantMeta { family: "mp3", encoder_id: "mp3|libmp3lame", target_kbps: 128.0 },
        "vorbis_128" => VariantMeta { family: "vorbis", encoder_id: "vorbis|libvorbis", target_kbps: 128.0 },
        _ => return None,
    })
}

const VARIANTS: [&str; 8] = [
    "aac_ff_64", "aac_ff_128", "aac_fdk_128", "opus_64", "opus_128", "opus_160", "mp3_128", "vorbis_128",
];

struct MixSet {
    id: &'static str,
    kind: &'static str,
    members: Vec<&'static str>,
    description: &'static str,
    rule: bool,
}

fn mix_sets() -> Vec<MixSet> {
    let s = |id: &'static str, kind: &'static str, members: &[&'static str], description: &'static str, rule: bool| MixSet {
        id, kind, members: members.to_vec(), description, rule,
    };
    vec![
        // Exact selection rule tested on different availability pools.
        s("rule_all_128", "exact_rule", &["aac_ff_128", "aac_fdk_128", "opus_128", "mp3_128", "vorbis_128"], "All five 128k family copies available; rule should pick MP3 + Opus", true),
        s("rule_aac_ff_opus_128", "exact_rule", &["aac_ff_128", "opus_128"], "Only ffmpeg AAC + Opus available (YouTube-like pool)", true),
        s("rule_aac_fdk_opus_128", "exact_rule", &["aac_fdk_128", "opus_128"], "Only FDK AAC + Opus available", true),
        s("rule_no_opus", "exact_rule", &["aac_ff_128", "mp3_128", "vorbis_128"], "Opus missing; rule should pick MP3 + Vorbis", true),
        s("rule_mp3_opus", "exact_rule", &["mp3_128", "opus_128"], "MP3 + Opus available", true),
        // Other cross-family pairs.
        s("pair_aacff_mp3", "cross_pair", &["aac_ff_128", "mp3_128"], "Cross-family low/mid pair", false),
        s("pair_aacff_vorbis", "cross_pair", &["aac_ff_128", "vorbis_128"], "Cross-family pair", false),
        s("pair_aacfdk_mp3", "cross_pair", &["aac_fdk_128", "mp3_128"], "Cross-family pair", false),
        s("pair_aacfdk_vorbis", "cross_pair", &["aac_fdk_128", "vorbis_128"], "Cross-family pair", false),
        s("pair_opus_vorbis", "cross_pair", &["opus_128", "vorbis_128"], "Cross-family pair", false),
        s("pair_mp3_vorbis", "cross_pair", &["mp3_128", "vorbis_128"], "Cross-family pair", false),
        // Same-family pairs (tests whether mixing related encodings still helps).
        s("same_aac_ff_fdk", "same_family", &["aac_ff_128", "aac_fdk_128"], "Two different AAC encoders at 128k", false),
        s("same_aacff_64_128", "same_family", &["aac_ff_64", "aac_ff_128"], "Same AAC encoder, two bitrates", false),
        s("same_opus_64_128", "same_family", &["opus_64", "opus_128"], "Same Opus encoder, two bitrates", false),
        s("same_opus_128_160", "same_family", &["opus_128", "opus_160"], "Same Opus encoder, two bitrates", false),
        // Mixed quality levels.
        s("mix_aacff64_opus128", "mixed_bitrate", &["aac_ff_64", "opus_128"], "Low-bitrate AAC + 128k Opus", false),
        s("mix_aacff128_opus64", "mixed_bitrate", &["aac_ff_128", "opus_64"], "128k AAC + low-bitrate Opus", false),
        s("mix_aacfdk128_opus64", "mixed_bitrate", &["aac_fdk_128", "opus_64"], "FDK AAC + low-bitrate Opus", false),
        s("mix_aacff128_opus160", "mixed_bitrate", &["aac_ff_128", "opus_160"], "128k AAC + 160k Opus", false),
        // Three and four codec mixes.
        s("triple_aacff_opus_mp3", "multi_codec", &["aac_ff_128", "opus_128", "mp3_128"], "AAC + Opus + MP3", false),
        s("triple_aacff_opus_vorbis", "multi_codec", &["aac_ff_128", "opus_128", "vorbis_128"], "AAC + Opus + Vorbis", false),
        s("triple_aacfdk_opus_mp3", "multi_codec", &["aac_fdk_128", "opus_128", "mp3_128"], "FDK AAC + Opus + MP3", false),
        s("quad_aacff_opus_mp3_vorbis", "multi_codec", &["aac_ff_128", "opus_128", "mp3_128", "vorbis_128"], "AAC + Opus + MP3 + Vorbis", false),
        s("quad_aacfdk_opus_mp3_vorbis", "multi_codec", &["aac_fdk_128", "opus_128", "mp3_128", "vorbis_128"], "FDK AAC + Opus + MP3 + Vorbis", false),
        s("all_five_128", "multi_codec", &["aac_ff_128", "aac_fdk_128", "opus_128", "mp3_128", "vorbis_128"], "All five 128k family copies", false),
    ]
}

#[derive(Clone, Serialize, Deserialize)]
struct MixRow {
    track_id: String,
    split: String,
    set_id: String,
    kind: String,
    rule: bool,
    chosen_members: Vec<String>,
    method: String,
    snr_db: f64,
    lsd_ew20_db: f64,
    lsd_ew16_db: f64,
    cutoff_hz: f64,
    side_snr_db: Option<f64>,
    mid_snr_db: f64,
    low_band_snr_db: f64,
    high_band_snr_db: f64,
    best_snr_member: String,
    best_snr_db: f64,
    best_lsd_member: String,
    best_lsd_db: f64,
    delta_snr_vs_best: f64,
    delta_lsd_vs_best: f64,
    beats_best_snr: bool,
    beats_best_lsd: bool,
    lag_samples: i64,
}

fn mean_opt(vals: &[f64]) -> Option<f64> {
    let xs: Vec<f64> = vals.iter().copied().filter(|v| v.is_finite()).collect();
    if xs.is_empty() { None } else { Some(xs.iter().sum::<f64>() / xs.len() as f64) }
}

struct TrackTask {
    track_id: String,
    split: String,
    reference: PathBuf,
    paths: HashMap<String, PathBuf>,
}

struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> f64 {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((self.0 >> 11) as f64) / ((1u64 << 53) as f64)
    }
}

fn bootstrap_ci(vals: &[f64], iters: usize) -> (f64, f64, f64) {
    if vals.is_empty() { return (0.0, 0.0, 0.0); }
    let mean = vals.iter().sum::<f64>() / vals.len() as f64;
    let mut rng = Lcg(20261224);
    let mut means = Vec::with_capacity(iters);
    for _ in 0..iters {
        let mut s = 0.0;
        for _ in 0..vals.len() {
            let idx = (rng.next() * vals.len() as f64) as usize % vals.len();
            s += vals[idx];
        }
        means.push(s / vals.len() as f64);
    }
    means.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let lo = means[(iters as f64 * 0.025) as usize];
    let hi = means[(iters as f64 * 0.975).min(iters as f64 - 1.0) as usize];
    (mean, lo, hi)
}

fn run_mix_track(task: &TrackTask, seconds: f64, profiles: &Value, sets: &[MixSet]) -> Result<(Vec<MixRow>, Value), String> {
    let reference = decode(&task.reference, Some(seconds))?;
    let mut audios: HashMap<String, Audio> = HashMap::new();
    let mut base: HashMap<String, EvalMetrics> = HashMap::new();
    for &v in VARIANTS.iter() {
        if let Some(path) = task.paths.get(v) {
            let a = decode(path, Some(seconds))?;
            let m = evaluate(&reference, &a, None)?;
            audios.insert(v.to_string(), a);
            base.insert(v.to_string(), m);
        }
    }
    let mut rows = Vec::new();
    let mut chosen_hist: BTreeMap<String, usize> = BTreeMap::new();
    for set in sets {
        let options_all: Vec<CopyOption> = set.members.iter().enumerate().filter_map(|(i, &id)| {
            let meta = variant_meta(id)?;
            if !audios.contains_key(id) { return None; }
            Some(CopyOption {
                index: i,
                label: id.to_string(),
                family: meta.family.to_string(),
                encoder_id: meta.encoder_id.to_string(),
                bitrate_kbps: meta.target_kbps,
                target_kbps: Some(meta.target_kbps as u32),
            })
        }).collect();
        let chosen_ids: Vec<String> = if set.rule {
            let sel = profiles::select_copies(profiles, &options_all, Some(&task.track_id), Some(&task.track_id), "tone");
            let mut v = Vec::new();
            if let Some(i) = sel.low_index { v.push(set.members[i].to_string()); }
            if let Some(i) = sel.high_index { if Some(i) != sel.low_index { v.push(set.members[i].to_string()); } }
            v
        } else {
            set.members.iter().map(|s| s.to_string()).collect()
        };
        if chosen_ids.iter().any(|id| !audios.contains_key(id)) || chosen_ids.len() < 2 {
            continue;
        }
        let mut chosen_audios = Vec::new();
        for id in &chosen_ids {
            if let Some(a) = audios.get(id) { chosen_audios.push(a.clone()); }
        }
        let aligned = match align_sources(&chosen_audios) {
            Ok(a) => a,
            Err(e) => {
                eprintln!("{} {} align: {}", task.track_id, set.id, e);
                continue;
            }
        };
        // Best member baseline for this chosen set.
        let mut best_snr_member = String::new();
        let mut best_snr = f64::NEG_INFINITY;
        let mut best_lsd_member = String::new();
        let mut best_lsd = f64::INFINITY;
        for id in &chosen_ids {
            let m = &base[id];
            if m.snr_gain_db > best_snr { best_snr = m.snr_gain_db; best_snr_member = id.clone(); }
            if m.lsd_ew20_db < best_lsd { best_lsd = m.lsd_ew20_db; best_lsd_member = id.clone(); }
        }
        if set.rule {
            *chosen_hist.entry(chosen_ids.join("+")).or_insert(0) += 1;
        }
        for (method_name, method) in [("spectral-weighted", Method::SpectralWeighted), ("waveform-avg", Method::WaveformAvg)] {
            let fused = fuse_sources(&aligned.sources, method)?;
            let m = evaluate(&reference, &fused, None)?;
            rows.push(MixRow {
                track_id: task.track_id.clone(),
                split: task.split.clone(),
                set_id: set.id.to_string(),
                kind: set.kind.to_string(),
                rule: set.rule,
                chosen_members: chosen_ids.clone(),
                method: method_name.to_string(),
                snr_db: m.snr_gain_db,
                lsd_ew20_db: m.lsd_ew20_db,
                lsd_ew16_db: m.lsd_ew16_db,
                cutoff_hz: m.cutoff_hz,
                side_snr_db: m.side_snr_db,
                mid_snr_db: m.snr_mid_db,
                low_band_snr_db: m.low_band_snr_db,
                high_band_snr_db: m.high_band_snr_db,
                best_snr_member: best_snr_member.clone(),
                best_snr_db: best_snr,
                best_lsd_member: best_lsd_member.clone(),
                best_lsd_db: best_lsd,
                delta_snr_vs_best: m.snr_gain_db - best_snr,
                delta_lsd_vs_best: m.lsd_ew20_db - best_lsd,
                beats_best_snr: m.snr_gain_db > best_snr,
                beats_best_lsd: m.lsd_ew20_db < best_lsd,
                lag_samples: m.lag_samples,
            });
        }
    }
    Ok((rows, json!({"track_id": task.track_id, "chosen": chosen_hist})))
}

fn summarize_mix(rows: &[MixRow], sets: &[MixSet], seconds: f64, n_tracks: usize) -> Value {
    let mut set_summaries = Vec::new();
    for set in sets {
        let mut methods = serde_json::Map::new();
        for method in ["spectral-weighted", "waveform-avg"] {
            let rs: Vec<&MixRow> = rows.iter().filter(|r| r.set_id == set.id && r.method == method).collect();
            if rs.is_empty() { continue; }
            let mean = |f: fn(&MixRow) -> f64| mean_opt(&rs.iter().map(|r| f(r)).collect::<Vec<_>>());
            let n = rs.len();
            let snr = mean(|r| r.snr_db);
            let lsd = mean(|r| r.lsd_ew20_db);
            let ds = mean(|r| r.delta_snr_vs_best).unwrap_or(0.0);
            let dl = mean(|r| r.delta_lsd_vs_best).unwrap_or(0.0);
            let mut chosen_counts: BTreeMap<String, usize> = BTreeMap::new();
            for r in &rs {
                if r.rule { *chosen_counts.entry(r.chosen_members.join("+")).or_insert(0) += 1; }
            }
            methods.insert(method.to_string(), json!({
                "n": n,
                "snr_db_mean": json_f64(snr),
                "lsd_ew20_db_mean": json_f64(lsd),
                "lsd_ew16_db_mean": json_f64(mean(|r| r.lsd_ew16_db)),
                "cutoff_hz_mean": json_f64(mean(|r| r.cutoff_hz)),
                "side_snr_db_mean": json_f64(mean(|r| r.side_snr_db.unwrap_or(f64::NAN))),
                "low_band_snr_db_mean": json_f64(mean(|r| r.low_band_snr_db)),
                "high_band_snr_db_mean": json_f64(mean(|r| r.high_band_snr_db)),
                "best_member_snr_mean": json_f64(mean(|r| r.best_snr_db)),
                "best_member_lsd_mean": json_f64(mean(|r| r.best_lsd_db)),
                "delta_snr_vs_best_mean": json_f64(Some(ds)),
                "delta_lsd_vs_best_mean": json_f64(Some(dl)),
                "snr_wins_vs_best": rs.iter().filter(|r| r.beats_best_snr).count(),
                "lsd_wins_vs_best": rs.iter().filter(|r| r.beats_best_lsd).count(),
                "chosen_counts": chosen_counts,
            }));
        }
        set_summaries.push(json!({
            "id": set.id,
            "kind": set.kind,
            "description": set.description,
            "rule": set.rule,
            "members": set.members,
            "methods": methods,
        }));
    }

    // Paired spectral-weighted minus waveform-avg deltas, by set and overall.
    let mut by_set_ids: BTreeMap<&str, Vec<(&MixRow, &MixRow)>> = BTreeMap::new();
    let mut all_pairs: Vec<(&MixRow, &MixRow)> = Vec::new();
    for sp in rows.iter().filter(|r| r.method == "spectral-weighted") {
        if let Some(wf) = rows.iter().find(|r| r.method == "waveform-avg" && r.set_id == sp.set_id && r.track_id == sp.track_id) {
            by_set_ids.entry(sp.set_id.as_str()).or_default().push((sp, wf));
            all_pairs.push((sp, wf));
        }
    }
    let delta_summary = |pairs: &[(&MixRow, &MixRow)]| -> Value {
        let snr: Vec<f64> = pairs.iter().map(|(s, w)| s.snr_db - w.snr_db).collect();
        let lsd: Vec<f64> = pairs.iter().map(|(s, w)| s.lsd_ew20_db - w.lsd_ew20_db).collect();
        let (s_mean, s_lo, s_hi) = bootstrap_ci(&snr, 2000);
        let (l_mean, l_lo, l_hi) = bootstrap_ci(&lsd, 2000);
        json!({
            "n_pairs": pairs.len(),
            "delta_snr_spectral_minus_avg": {"mean": json_f64(Some(s_mean)), "ci95": [json_f64(Some(s_lo)), json_f64(Some(s_hi))],
                "spectral_wins": snr.iter().filter(|d| **d > 1e-9).count(), "avg_wins": snr.iter().filter(|d| **d < -1e-9).count()},
            "delta_lsd_spectral_minus_avg": {"mean": json_f64(Some(l_mean)), "ci95": [json_f64(Some(l_lo)), json_f64(Some(l_hi))],
                "spectral_wins": lsd.iter().filter(|d| **d < -1e-9).count(), "avg_wins": lsd.iter().filter(|d| **d > 1e-9).count()},
        })
    };
    let mut paired_by_set = serde_json::Map::new();
    for (sid, pairs) in &by_set_ids {
        paired_by_set.insert(sid.to_string(), delta_summary(pairs));
    }
    json!({
        "tool": "audio-reconstruct mix-study (Rust)",
        "generated_at": now_iso(),
        "seconds_per_track": seconds,
        "n_tracks": n_tracks,
        "methods": ["spectral-weighted", "waveform-avg"],
        "sets": set_summaries,
        "paired_spectral_minus_waveform": {
            "overall": delta_summary(&all_pairs),
            "by_set": paired_by_set,
        },
        "rule_explanations": {
            "selection": "Exact rule: among available families, use matched-128 controlled profiles to pick the highest low-band SNR family, then a different available family with lowest EW-LSD <=20k; take highest-bitrate copy in each family.",
            "high_role_note": "The legacy cutoff rule is kept only as a comparison. Cutoff measures bandwidth, not perceived sound quality."
        }
    })
}

fn load_controlled_tasks(seconds: f64) -> Result<Vec<TrackTask>, String> {
    let manifest: Value = serde_json::from_str(&fs::read_to_string(format!("{}/manifest.json", DS_ROOT)).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let enc_manifest: Value = serde_json::from_str(&fs::read_to_string(format!("{}/manifest_encodes.json", DS_ROOT)).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let splits: Value = serde_json::from_str(&fs::read_to_string(format!("{}/splits.json", DS_ROOT)).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let dev: std::collections::HashSet<String> = splits.get("dev").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
    let mut paths: HashMap<(String, String), PathBuf> = HashMap::new();
    if let Some(encs) = enc_manifest.get("encodes").and_then(Value::as_array) {
        for e in encs {
            if e.get("error").is_some() { continue; }
            let tid = e.get("track_id").and_then(Value::as_str).unwrap_or("");
            let eid = e.get("encode_id").and_then(Value::as_str).unwrap_or("");
            if let Some(p) = e.get("path_rel").and_then(Value::as_str) {
                paths.insert((tid.to_string(), eid.to_string()), PathBuf::from(p));
            }
        }
    }
    let mut tasks = Vec::new();
    if let Some(tracks) = manifest.get("tracks").and_then(Value::as_array) {
        for t in tracks {
            let tid = t.get("track_id").and_then(Value::as_str).unwrap_or("").to_string();
            let ref_rel = t.get("reference_rel").and_then(Value::as_str).unwrap_or("");
            let mut vp = HashMap::new();
            for &v in VARIANTS.iter() {
                if let Some(p) = paths.get(&(tid.clone(), v.to_string())) {
                    vp.insert(v.to_string(), p.clone());
                }
            }
            if vp.len() < 2 { continue; }
            tasks.push(TrackTask {
                split: if dev.contains(&tid) { "dev".into() } else { "test".into() },
                track_id: tid,
                reference: PathBuf::from(ref_rel),
                paths: vp,
            });
        }
    }
    let _ = seconds;
    Ok(tasks)
}

pub fn run_mix_study(args: &[String]) -> Result<(), String> {
    let mut seconds = 20.0f64;
    let mut out = PathBuf::from(MIX_OUT);
    let mut rows_path = PathBuf::from(MIX_ROWS);
    let mut threads = 8usize;
    let mut profiles_path = PROFILES_PATH.to_string();
    let mut skip_synthetic = false;
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let next = |i: &mut usize, flag: &str| -> Result<String, String> {
            *i += 1;
            args.get(*i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--seconds" { seconds = next(&mut i, "--seconds")?.parse().map_err(|_| "bad --seconds".to_string())?; }
        else if let Some(v) = a.strip_prefix("--seconds=") { seconds = v.parse().map_err(|_| "bad --seconds".to_string())?; }
        else if a == "--out" { out = PathBuf::from(next(&mut i, "--out")?); }
        else if a == "--rows" { rows_path = PathBuf::from(next(&mut i, "--rows")?); }
        else if a == "--threads" { threads = next(&mut i, "--threads")?.parse().map_err(|_| "bad --threads".to_string())?; }
        else if a == "--profiles" { profiles_path = next(&mut i, "--profiles")?; }
        else if a == "--skip-synthetic" { skip_synthetic = true; }
        else { return Err(format!("unknown mix-study option '{}'", a)); }
        i += 1;
    }
    let profiles: Value = serde_json::from_str(&fs::read_to_string(&profiles_path).map_err(|e| format!("read {}: {}", profiles_path, e))?)
        .map_err(|e| format!("profiles json: {}", e))?;
    let tasks = load_controlled_tasks(seconds)?;
    if tasks.is_empty() { return Err("no controlled tracks found".into()); }
    let sets = mix_sets();
    println!("mix study: {} tracks, {} sets x 2 methods, {} s clip, {} threads", tasks.len(), sets.len(), seconds, threads);
    let pool = rayon::ThreadPoolBuilder::new().num_threads(threads.max(1)).build().map_err(|e| e.to_string())?;
    let results: Vec<Result<(Vec<MixRow>, Value), String>> = pool.install(|| {
        tasks.par_iter().map(|task| {
            let r = run_mix_track(task, seconds, &profiles, &sets);
            match &r {
                Ok(_) => println!("  done {}", task.track_id),
                Err(e) => eprintln!("  ERROR {}: {}", task.track_id, e),
            }
            r
        }).collect()
    });
    let mut rows = Vec::new();
    let mut per_track = Vec::new();
    let mut errors = Vec::new();
    for (task, r) in tasks.iter().zip(results.into_iter()) {
        match r {
            Ok((rs, track_info)) => { rows.extend(rs); per_track.push(track_info); }
            Err(e) => errors.push(json!({"track_id": task.track_id, "error": e})),
        }
    }
    // Stable ordering for deterministic output.
    rows.sort_by(|a, b| (a.track_id.as_str(), a.set_id.as_str(), a.method.as_str()).cmp(&(b.track_id.as_str(), b.set_id.as_str(), b.method.as_str())));
    let summary = summarize_mix(&rows, &sets, seconds, tasks.len() - errors.len());
    let mut synthetic_value = Value::Null;
    if !skip_synthetic {
        match crate::synthetic::ensure_synthetic_sample() {
            Ok((ref_path, paths)) => {
                let task = TrackTask { track_id: "synthetic_sample".into(), split: "synthetic".into(), reference: ref_path, paths };
                match run_mix_track(&task, 12.0f64.min(seconds).max(6.0), &profiles, &sets) {
                    Ok((srows, _)) => {
                        let ssum = summarize_mix(&srows, &sets, 12.0, 1);
                        if let Some(parent) = Path::new("experiments/studies/synthetic_rows.jsonl").parent() { fs::create_dir_all(parent).map_err(|e| e.to_string())?; }
                        let mut st = String::new();
                        for r in &srows { st.push_str(&serde_json::to_string(r).map_err(|e| e.to_string())?); st.push('\n'); }
                        fs::write("experiments/studies/synthetic_rows.jsonl", st).map_err(|e| e.to_string())?;
                        synthetic_value = ssum;
                        println!("  synthetic sample: {} rows", srows.len());
                    }
                    Err(e) => eprintln!("synthetic study failed: {}", e),
                }
            }
            Err(e) => eprintln!("synthetic sample creation failed: {}", e),
        }
    }
    let doc = json!({
        "tool": summary["tool"], "generated_at": summary["generated_at"],
        "seconds_per_track": summary["seconds_per_track"], "n_tracks": summary["n_tracks"],
        "methods": summary["methods"], "sets": summary["sets"],
        "paired_spectral_minus_waveform": summary["paired_spectral_minus_waveform"],
        "rule_explanations": summary["rule_explanations"],
        "synthetic": synthetic_value,
        "errors": errors,
    });
    if let Some(parent) = out.parent() { fs::create_dir_all(parent).map_err(|e| e.to_string())?; }
    fs::write(&out, serde_json::to_string_pretty(&doc).unwrap() + "\n").map_err(|e| format!("write {}: {}", out.display(), e))?;
    if let Some(parent) = rows_path.parent() { fs::create_dir_all(parent).map_err(|e| e.to_string())?; }
    let mut row_text = String::new();
    for r in &rows {
        row_text.push_str(&serde_json::to_string(r).map_err(|e| e.to_string())?);
        row_text.push('\n');
    }
    fs::write(&rows_path, row_text).map_err(|e| format!("write {}: {}", rows_path.display(), e))?;
    println!("wrote {} ({} rows, {} errors)", out.display(), rows.len(), errors.len());
    // Print compact rule verification and method summary.
    for s in doc["sets"].as_array().into_iter().flatten() {
        if s["rule"].as_bool().unwrap_or(false) {
            if let Some(sw) = s.pointer("/methods/spectral-weighted") {
                println!("  {}: chosen={} SNR={} dSNR={} LSD={} wins={}/{}", s["id"].as_str().unwrap_or(""),
                    sw["chosen_counts"], sw["snr_db_mean"], sw["delta_snr_vs_best_mean"], sw["lsd_ew20_db_mean"],
                    sw["lsd_wins_vs_best"], sw["n"]);
            }
        }
    }
    if let Some(ov) = doc.pointer("/paired_spectral_minus_waveform/overall") {
        println!("  overall spectral - waveform-avg: dSNR={} ci={} ; dLSD={} ci={}", ov["delta_snr_spectral_minus_avg"]["mean"], ov["delta_snr_spectral_minus_avg"]["ci95"], ov["delta_lsd_spectral_minus_avg"]["mean"], ov["delta_lsd_spectral_minus_avg"]["ci95"]);
    }
    Ok(())
}
