//! Independent evaluation on an external open-license FLAC corpus.
//!
//! Audio files are read from a local directory that is not tracked. Only
//! provenance metadata (source, license, URL, SHA-256) and numeric results are
//! written to the tracked result JSON. Encoded copies are created in the system
//! temp directory and removed after each track.

use crate::audio::{decode, write_wav_f32, Audio};
use crate::blend::{blend_sources, BandConfig, BlendConfig};
use crate::dsp::align_sources;
use crate::fuse::{fuse_sources, Method};
use crate::ingest::{now_iso, sha256_file_pub};
use crate::metrics::{evaluate, EvalMetrics};
use crate::profiles::{select_copies, CopyOption};
use rayon::prelude::*;
use serde_json::{json, Map, Value};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

pub const OPEN_MANIFEST: &str = "research/open/open-corpus.json";
pub const OPEN_OUT: &str = "research/experiments/open-set-results.json";
const OPEN_PROFILES: &str = "experiments/profiles/profiles.json";
const OPEN_RULE_PRESET: &str = "presets/rule-v1.json";
const OPEN_LOWBAND_CUTOFFS: [f64; 6] = [250.0, 500.0, 750.0, 1000.0, 1500.0, 2000.0];
pub const OPEN_LOWBAND_PRIMARY_HZ: f64 = 1000.0;
const OPEN_VARIANTS: [&str; 5] = [
    "aac_ff_128",
    "aac_fdk_128",
    "opus_128",
    "mp3_128",
    "vorbis_128",
];

struct VariantSpec {
    id: &'static str,
    ext: &'static str,
    args: &'static [&'static str],
}

// Same encoder arguments as the controlled 128k matrix variants.
const VARIANT_SPECS: [VariantSpec; 5] = [
    VariantSpec {
        id: "aac_ff_128",
        ext: "m4a",
        args: &["-c:a", "aac", "-b:a", "128k", "-ar", "44100"],
    },
    VariantSpec {
        id: "aac_fdk_128",
        ext: "m4a",
        args: &["-c:a", "libfdk_aac", "-b:a", "128k", "-ar", "44100"],
    },
    VariantSpec {
        id: "opus_128",
        ext: "opus",
        args: &["-c:a", "libopus", "-b:a", "128k", "-vbr", "on", "-application", "audio"],
    },
    VariantSpec {
        id: "mp3_128",
        ext: "mp3",
        args: &["-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100"],
    },
    VariantSpec {
        id: "vorbis_128",
        ext: "ogg",
        args: &["-c:a", "libvorbis", "-b:a", "128k", "-ar", "44100"],
    },
];

struct RuleSet {
    id: &'static str,
    members: &'static [&'static str],
}

const RULE_SETS: [RuleSet; 5] = [
    RuleSet {
        id: "rule_all_128",
        members: &["aac_ff_128", "aac_fdk_128", "opus_128", "mp3_128", "vorbis_128"],
    },
    RuleSet {
        id: "rule_aac_ff_opus_128",
        members: &["aac_ff_128", "opus_128"],
    },
    RuleSet {
        id: "rule_aac_fdk_opus_128",
        members: &["aac_fdk_128", "opus_128"],
    },
    RuleSet {
        id: "rule_no_opus",
        members: &["mp3_128", "vorbis_128"],
    },
    RuleSet {
        id: "rule_mp3_opus",
        members: &["mp3_128", "opus_128"],
    },
];

fn variant_meta(id: &str) -> Option<(&'static str, &'static str, u32)> {
    match id {
        "aac_ff_128" => Some(("aac", "ffmpeg_aac", 128)),
        "aac_fdk_128" => Some(("aac", "libfdk_aac", 128)),
        "opus_128" => Some(("opus", "libopus", 128)),
        "mp3_128" => Some(("mp3", "libmp3lame", 128)),
        "vorbis_128" => Some(("vorbis", "libvorbis", 128)),
        _ => None,
    }
}

fn rule_options(set: &RuleSet) -> Vec<CopyOption> {
    set.members
        .iter()
        .enumerate()
        .filter_map(|(i, &id)| {
            let (family, encoder_id, kbps) = variant_meta(id)?;
            Some(CopyOption {
                index: i,
                label: id.to_string(),
                family: family.to_string(),
                encoder_id: encoder_id.to_string(),
                bitrate_kbps: kbps as f64,
                target_kbps: Some(kbps),
            })
        })
        .collect()
}

fn json_f64(v: Option<f64>) -> Value {
    match v {
        Some(x) if x.is_finite() => json!(x),
        _ => Value::Null,
    }
}

fn mean_opt(vals: &[f64]) -> Option<f64> {
    let xs: Vec<f64> = vals.iter().copied().filter(|v| v.is_finite()).collect();
    if xs.is_empty() {
        None
    } else {
        Some(xs.iter().sum::<f64>() / xs.len() as f64)
    }
}

struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> f64 {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        ((self.0 >> 11) as f64) / ((1u64 << 53) as f64)
    }
}

/// Percentile bootstrap over tracks. Each value is one track observation.
fn bootstrap_ci_tracks(vals: &[f64], iters: usize) -> (f64, f64, f64) {
    if vals.is_empty() {
        return (0.0, 0.0, 0.0);
    }
    let mean = vals.iter().sum::<f64>() / vals.len() as f64;
    if iters == 0 {
        return (mean, mean, mean);
    }
    let mut rng = Lcg(20261226);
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

/// Percentile bootstrap over recording groups. Clusters are resampled with
/// replacement; every track in a selected cluster enters the mean, so the
/// estimate stays a track-level mean while respecting within-group dependence.
fn bootstrap_ci_clusters(vals: &[f64], clusters: &[String], iters: usize) -> (f64, f64, f64) {
    if vals.is_empty() || vals.len() != clusters.len() {
        return (0.0, 0.0, 0.0);
    }
    let mean = vals.iter().sum::<f64>() / vals.len() as f64;
    if iters == 0 {
        return (mean, mean, mean);
    }
    let mut grouped: BTreeMap<&str, (f64, usize)> = BTreeMap::new();
    for (v, c) in vals.iter().zip(clusters) {
        let e = grouped.entry(c.as_str()).or_insert((0.0, 0));
        e.0 += *v;
        e.1 += 1;
    }
    let groups: Vec<(f64, usize)> = grouped.values().cloned().collect();
    let mut rng = Lcg(20261226);
    let mut means = Vec::with_capacity(iters);
    for _ in 0..iters {
        let mut sum = 0.0;
        let mut cnt = 0usize;
        for _ in 0..groups.len() {
            let idx = (rng.next() * groups.len() as f64) as usize % groups.len();
            sum += groups[idx].0;
            cnt += groups[idx].1;
        }
        means.push(sum / cnt as f64);
    }
    means.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let lo = means[(iters as f64 * 0.025) as usize];
    let hi = means[(iters as f64 * 0.975).min(iters as f64 - 1.0) as usize];
    (mean, lo, hi)
}

fn median_opt(vals: &[f64]) -> Option<f64> {
    if vals.is_empty() {
        return None;
    }
    let mut v = vals.to_vec();
    v.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let m = v.len() / 2;
    if v.len() % 2 == 1 {
        Some(v[m])
    } else {
        Some((v[m - 1] + v[m]) / 2.0)
    }
}

fn metric_map(m: &EvalMetrics) -> Map<String, Value> {
    let mut o = Map::new();
    o.insert("snr_db".into(), json_f64(Some(m.snr_gain_db)));
    o.insert("lsd_ew20_db".into(), json_f64(Some(m.lsd_ew20_db)));
    o.insert("snr_20k_db".into(), json_f64(Some(m.snr_20k_db)));
    o.insert("cutoff_hz".into(), json_f64(Some(m.cutoff_hz)));
    o.insert("peak_dbfs".into(), json_f64(Some(m.peak_dbfs)));
    o.insert("true_peak_dbfs".into(), json_f64(Some(m.true_peak_dbfs)));
    o.insert(
        "clipped_share_gt_099".into(),
        json_f64(Some(m.clipped_share_gt_099)),
    );
    o
}

fn lowband_config(cutoff_hz: f64) -> BlendConfig {
    BlendConfig {
        version: 1,
        name: format!("rawlow_{}", cutoff_hz as u32),
        method: "band-weighted".into(),
        weights: Vec::new(),
        bands: vec![
            BandConfig {
                low_hz: 0.0,
                high_hz: cutoff_hz,
                weights: vec![0.0, 1.0],
            },
            BandConfig {
                low_hz: cutoff_hz,
                high_hz: 24000.0,
                weights: vec![1.0, 0.0],
            },
        ],
        crossover_hz: 60.0,
        sources: vec!["rule blend".into(), "raw AAC ffmpeg 128k".into()],
        notes: "Low band from raw AAC ffmpeg 128k, rest from the frozen rule blend.".into(),
    }
}

fn encode_variant(reference_wav: &Path, spec: &VariantSpec, dest: &Path) -> Result<(), String> {
    let out = Command::new("ffmpeg")
        .args(["-v", "error", "-nostdin", "-y", "-i"])
        .arg(reference_wav)
        .args(spec.args)
        .arg(dest)
        .output()
        .map_err(|e| format!("could not run ffmpeg to encode {}: {}", spec.id, e))?;
    if !out.status.success() {
        return Err(format!(
            "ffmpeg could not encode {}: {}",
            spec.id,
            String::from_utf8_lossy(&out.stderr).trim()
        ));
    }
    Ok(())
}

#[derive(Debug)]
struct OpenTrack {
    id: String,
    filename: String,
    category: String,
    group: String,
    batch: String,
}

fn parsed_tracks(manifest: &Value, audio_root: &Path) -> Result<Vec<OpenTrack>, String> {
    let arr = manifest
        .get("tracks")
        .and_then(Value::as_array)
        .ok_or("open corpus manifest needs a 'tracks' array")?;
    if arr.is_empty() {
        return Err("open corpus manifest has no tracks".into());
    }
    let mut seen = std::collections::BTreeSet::new();
    let mut out = Vec::new();
    for t in arr {
        let id = t
            .get("id")
            .and_then(Value::as_str)
            .ok_or("open corpus track needs a string id")?
            .to_string();
        if !seen.insert(id.clone()) {
            return Err(format!("duplicate open corpus track id '{}'", id));
        }
        if id.is_empty()
            || !id
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
        {
            return Err(format!(
                "open corpus track id '{}' must be a plain id (letters, digits, '_' or '-')",
                id
            ));
        }
        let filename = t
            .get("filename")
            .and_then(Value::as_str)
            .ok_or_else(|| format!("open corpus track '{}' needs a filename", id))?
            .to_string();
        if filename.contains('/') || filename.contains('\\') || filename.contains("..") {
            return Err(format!(
                "open corpus track '{}' filename must be a plain file name",
                id
            ));
        }
        if !filename.ends_with(".flac") {
            return Err(format!(
                "open corpus track '{}' must name a .flac file",
                id
            ));
        }
        let sha256 = t
            .get("sha256")
            .and_then(Value::as_str)
            .ok_or_else(|| format!("open corpus track '{}' needs a sha256", id))?
            .to_string();
        let path = audio_root.join(&filename);
        if !path.is_file() {
            return Err(format!(
                "local audio missing for track '{}' (expected {} under --audio-root)",
                id, filename
            ));
        }
        let actual = sha256_file_pub(&path)
            .map_err(|e| format!("could not hash track '{}': {}", id, e))?;
        if !actual.eq_ignore_ascii_case(&sha256) {
            return Err(format!(
                "sha256 mismatch for track '{}': manifest has {}, file has {}",
                id, sha256, actual
            ));
        }
        let category = t
            .get("category")
            .and_then(Value::as_str)
            .unwrap_or("music")
            .to_string();
        let group = t
            .get("recording_group")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_string)
            .unwrap_or_else(|| id.clone());
        let batch = t
            .get("batch")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_string)
            .unwrap_or_else(|| "initial".to_string());
        out.push(OpenTrack {
            id,
            filename,
            category,
            group,
            batch,
        });
    }
    Ok(out)
}

fn run_track(
    track: &OpenTrack,
    ref_path: &Path,
    temp_root: &Path,
    seconds: f64,
    profiles: &Value,
    rule_cfg: &BlendConfig,
) -> Result<Value, String> {
    let tdir = temp_root.join(&track.id);
    fs::create_dir_all(&tdir).map_err(|e| format!("track '{}': temp dir: {}", track.id, e))?;
    // Encode two extra seconds so trimming the decoded copies at `seconds`
    // does not cut off encoder flush frames.
    let ref_clip = decode(ref_path, Some(seconds + 2.0))
        .map_err(|e| format!("track '{}': decode reference: {}", track.id, e))?;
    let wav_path = tdir.join("reference.wav");
    write_wav_f32(&wav_path, &ref_clip)
        .map_err(|e| format!("track '{}': write reference clip: {}", track.id, e))?;
    let reference = decode(ref_path, Some(seconds))
        .map_err(|e| format!("track '{}': decode evaluation reference: {}", track.id, e))?;

    let mut audios: BTreeMap<String, Audio> = BTreeMap::new();
    let mut variant_metrics: BTreeMap<String, EvalMetrics> = BTreeMap::new();
    for spec in &VARIANT_SPECS {
        let dest = tdir.join(format!("{}.{}", spec.id, spec.ext));
        encode_variant(&wav_path, spec, &dest)
            .map_err(|e| format!("track '{}': {}", track.id, e))?;
        let audio = decode(&dest, Some(seconds))
            .map_err(|e| format!("track '{}' variant {}: decode: {}", track.id, spec.id, e))?;
        let m = evaluate(&reference, &audio, None)
            .map_err(|e| format!("track '{}' variant {}: evaluate: {}", track.id, spec.id, e))?;
        audios.insert(spec.id.to_string(), audio);
        variant_metrics.insert(spec.id.to_string(), m);
    }
    let _ = fs::remove_dir_all(&tdir);

    let mut variant_out = Map::new();
    for id in OPEN_VARIANTS {
        let m = variant_metrics
            .get(id)
            .ok_or_else(|| format!("track '{}': missing metrics for {}", track.id, id))?;
        variant_out.insert(id.to_string(), Value::Object(metric_map(m)));
    }

    let mut rules_out = Map::new();
    for set in &RULE_SETS {
        let options = rule_options(set);
        let sel = select_copies(profiles, &options, None, None, "tone");
        let mut chosen: Vec<&'static str> = Vec::new();
        if let Some(i) = sel.low_index {
            if let Some(id) = set.members.get(i) {
                chosen.push(id);
            }
        }
        if let Some(i) = sel.high_index {
            if Some(i) != sel.low_index {
                if let Some(id) = set.members.get(i) {
                    chosen.push(id);
                }
            }
        }
        if chosen.len() < 2 {
            return Err(format!(
                "track '{}': rule set {} selected fewer than two copies",
                track.id, set.id
            ));
        }
        let chosen_audio: Vec<Audio> = chosen
            .iter()
            .map(|id| {
                audios
                    .get(*id)
                    .cloned()
                    .ok_or_else(|| format!("track '{}': missing audio for {}", track.id, id))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let aligned = align_sources(&chosen_audio)
            .map_err(|e| format!("track '{}' set {}: align: {}", track.id, set.id, e))?;
        let best_snr = chosen
            .iter()
            .filter_map(|id| variant_metrics.get(*id).map(|m| m.snr_gain_db))
            .fold(f64::NEG_INFINITY, f64::max);
        let best_lsd = chosen
            .iter()
            .filter_map(|id| variant_metrics.get(*id).map(|m| m.lsd_ew20_db))
            .fold(f64::INFINITY, f64::min);
        let mut methods = Map::new();
        for (name, method) in [
            ("spectral-weighted", Method::SpectralWeighted),
            ("waveform-avg", Method::WaveformAvg),
        ] {
            let fused = fuse_sources(&aligned.sources, method)
                .map_err(|e| format!("track '{}' set {} {}: {}", track.id, set.id, name, e))?;
            let m = evaluate(&reference, &fused, None)
                .map_err(|e| format!("track '{}' set {} {}: evaluate: {}", track.id, set.id, name, e))?;
            let d_snr = m.snr_gain_db - best_snr;
            let d_lsd = m.lsd_ew20_db - best_lsd;
            let mut obj = metric_map(&m);
            obj.insert("delta_snr_vs_best".into(), json_f64(Some(d_snr)));
            obj.insert("delta_lsd_vs_best".into(), json_f64(Some(d_lsd)));
            obj.insert("beats_best_single_snr".into(), json!(d_snr > 1e-9));
            obj.insert("beats_best_single_lsd".into(), json!(d_lsd < -1e-9));
            methods.insert(name.to_string(), Value::Object(obj));
        }
        rules_out.insert(
            set.id.to_string(),
            json!({
                "chosen_members": chosen,
                "best_member_snr_db": json_f64(Some(best_snr)),
                "best_member_lsd_ew20_db": json_f64(Some(best_lsd)),
                "methods": methods,
            }),
        );
    }

    let aac = audios
        .get("aac_ff_128")
        .cloned()
        .ok_or_else(|| format!("track '{}': missing AAC ffmpeg audio", track.id))?;
    let opus = audios
        .get("opus_128")
        .cloned()
        .ok_or_else(|| format!("track '{}': missing Opus audio", track.id))?;
    let aligned_rule = align_sources(&[aac.clone(), opus])
        .map_err(|e| format!("track '{}' lowband baseline align: {}", track.id, e))?;
    let base_out = blend_sources(&aligned_rule.sources, rule_cfg)
        .map_err(|e| format!("track '{}' lowband baseline blend: {}", track.id, e))?;
    let base_m = evaluate(&reference, &base_out, None)
        .map_err(|e| format!("track '{}' lowband baseline evaluate: {}", track.id, e))?;
    let aligned_low = align_sources(&[base_out, aac])
        .map_err(|e| format!("track '{}' lowband align: {}", track.id, e))?;
    let mut low_variants = Vec::new();
    for &cut in &OPEN_LOWBAND_CUTOFFS {
        let cfg = lowband_config(cut);
        let out = blend_sources(&aligned_low.sources, &cfg)
            .map_err(|e| format!("track '{}' lowband {}: {}", track.id, cut, e))?;
        let m = evaluate(&reference, &out, None)
            .map_err(|e| format!("track '{}' lowband {} evaluate: {}", track.id, cut, e))?;
        let d_snr = m.snr_gain_db - base_m.snr_gain_db;
        let d_lsd = m.lsd_ew20_db - base_m.lsd_ew20_db;
        low_variants.push(json!({
            "cutoff_hz": cut,
            "snr_db": json_f64(Some(m.snr_gain_db)),
            "lsd_ew20_db": json_f64(Some(m.lsd_ew20_db)),
            "snr_20k_db": json_f64(Some(m.snr_20k_db)),
            "delta_snr_db": json_f64(Some(d_snr)),
            "delta_lsd_db": json_f64(Some(d_lsd)),
            "beats_base_snr": d_snr > 1e-9,
            "beats_base_lsd": d_lsd < -1e-9,
            "both_beat_base": d_snr > 1e-9 && d_lsd < -1e-9,
            "peak_dbfs": json_f64(Some(m.peak_dbfs)),
            "true_peak_dbfs": json_f64(Some(m.true_peak_dbfs)),
            "clipped_share_gt_099": json_f64(Some(m.clipped_share_gt_099)),
        }));
    }

    Ok(json!({
        "track_id": track.id,
        "category": track.category,
        "recording_group": track.group,
        "batch": track.batch,
        "variants": Value::Object(variant_out),
        "rules": Value::Object(rules_out),
        "lowband": {
            "baseline": Value::Object(metric_map(&base_m)),
            "variants": low_variants,
        },
    }))
}

fn aggregate_rows(rows: &[Value]) -> Value {
    let n = rows.len();
    let n_groups = rows
        .iter()
        .filter_map(|r| r.get("recording_group").and_then(Value::as_str))
        .collect::<std::collections::BTreeSet<_>>()
        .len();
    let mut variants = Map::new();
    for id in OPEN_VARIANTS {
        let snr: Vec<f64> = rows
            .iter()
            .filter_map(|r| r.pointer(&format!("/variants/{}/snr_db", id)).and_then(Value::as_f64))
            .collect();
        let lsd: Vec<f64> = rows
            .iter()
            .filter_map(|r| r.pointer(&format!("/variants/{}/lsd_ew20_db", id)).and_then(Value::as_f64))
            .collect();
        let s20: Vec<f64> = rows
            .iter()
            .filter_map(|r| r.pointer(&format!("/variants/{}/snr_20k_db", id)).and_then(Value::as_f64))
            .collect();
        variants.insert(
            id.to_string(),
            json!({
                "n": snr.len(),
                "snr_db_mean": json_f64(mean_opt(&snr)),
                "lsd_ew20_db_mean": json_f64(mean_opt(&lsd)),
                "snr_20k_db_mean": json_f64(mean_opt(&s20)),
            }),
        );
    }

    let mut rules = Map::new();
    for set in &RULE_SETS {
        let mut chosen_counts: BTreeMap<String, usize> = BTreeMap::new();
        let mut methods_out = Map::new();
        for method in ["spectral-weighted", "waveform-avg"] {
            let mut snr = Vec::new();
            let mut lsd = Vec::new();
            let mut d_snr = Vec::new();
            let mut d_lsd = Vec::new();
            let mut groups: Vec<String> = Vec::new();
            let mut best_snr = Vec::new();
            let mut best_lsd = Vec::new();
            let mut snr_wins = 0usize;
            let mut lsd_wins = 0usize;
            let mut both_wins = 0usize;
            let mut max_tp = f64::NEG_INFINITY;
            let mut max_clip = 0.0f64;
            for r in rows {
                if method == "spectral-weighted" {
                    if let Some(chosen) = r
                        .pointer(&format!("/rules/{}/chosen_members", set.id))
                        .and_then(Value::as_array)
                    {
                        let key = chosen
                            .iter()
                            .filter_map(Value::as_str)
                            .collect::<Vec<_>>()
                            .join("+");
                        *chosen_counts.entry(key).or_insert(0) += 1;
                    }
                }
                let base = format!("/rules/{}/methods/{}", set.id, method);
                let Some(m) = r.pointer(&base) else { continue };
                if let (Some(v), Some(w)) = (
                    m.get("snr_db").and_then(Value::as_f64),
                    m.get("lsd_ew20_db").and_then(Value::as_f64),
                ) {
                    snr.push(v);
                    lsd.push(w);
                }
                if let (Some(v), Some(w)) = (
                    m.get("delta_snr_vs_best").and_then(Value::as_f64),
                    m.get("delta_lsd_vs_best").and_then(Value::as_f64),
                ) {
                    d_snr.push(v);
                    d_lsd.push(w);
                    groups.push(
                        r.get("recording_group")
                            .and_then(Value::as_str)
                            .unwrap_or("unknown")
                            .to_string(),
                    );
                    let ws = v > 1e-9;
                    let wl = w < -1e-9;
                    if ws {
                        snr_wins += 1;
                    }
                    if wl {
                        lsd_wins += 1;
                    }
                    if ws && wl {
                        both_wins += 1;
                    }
                }
                if let Some(v) = r
                    .pointer(&format!("/rules/{}/best_member_snr_db", set.id))
                    .and_then(Value::as_f64)
                {
                    best_snr.push(v);
                }
                if let Some(v) = r
                    .pointer(&format!("/rules/{}/best_member_lsd_ew20_db", set.id))
                    .and_then(Value::as_f64)
                {
                    best_lsd.push(v);
                }
                if let Some(v) = m.get("true_peak_dbfs").and_then(Value::as_f64) {
                    max_tp = max_tp.max(v);
                }
                if let Some(v) = m.get("clipped_share_gt_099").and_then(Value::as_f64) {
                    max_clip = max_clip.max(v);
                }
            }
            let (ds_mean, ds_lo, ds_hi) = bootstrap_ci_tracks(&d_snr, 2000);
            let (dl_mean, dl_lo, dl_hi) = bootstrap_ci_tracks(&d_lsd, 2000);
            let (_, ds_g_lo, ds_g_hi) = bootstrap_ci_clusters(&d_snr, &groups, 2000);
            let (_, dl_g_lo, dl_g_hi) = bootstrap_ci_clusters(&d_lsd, &groups, 2000);
            let grp_count = groups
                .iter()
                .collect::<std::collections::BTreeSet<_>>()
                .len();
            methods_out.insert(
                method.to_string(),
                json!({
                    "n": snr.len(),
                    "n_groups": grp_count,
                    "snr_db_mean": json_f64(mean_opt(&snr)),
                    "lsd_ew20_db_mean": json_f64(mean_opt(&lsd)),
                    "best_member_snr_db_mean": json_f64(mean_opt(&best_snr)),
                    "best_member_lsd_ew20_db_mean": json_f64(mean_opt(&best_lsd)),
                    "delta_snr_vs_best_mean": json_f64(if d_snr.is_empty() { None } else { Some(ds_mean) }),
                    "delta_snr_vs_best_median": json_f64(median_opt(&d_snr)),
                    "delta_snr_ci95_track_clustered": if d_snr.is_empty() { Value::Null } else { json!([json_f64(Some(ds_lo)), json_f64(Some(ds_hi))]) },
                    "delta_snr_ci95_group_clustered": if d_snr.is_empty() { Value::Null } else { json!([json_f64(Some(ds_g_lo)), json_f64(Some(ds_g_hi))]) },
                    "delta_lsd_vs_best_mean": json_f64(if d_lsd.is_empty() { None } else { Some(dl_mean) }),
                    "delta_lsd_vs_best_median": json_f64(median_opt(&d_lsd)),
                    "delta_lsd_ci95_track_clustered": if d_lsd.is_empty() { Value::Null } else { json!([json_f64(Some(dl_lo)), json_f64(Some(dl_hi))]) },
                    "delta_lsd_ci95_group_clustered": if d_lsd.is_empty() { Value::Null } else { json!([json_f64(Some(dl_g_lo)), json_f64(Some(dl_g_hi))]) },
                    "snr_wins_vs_best": snr_wins,
                    "lsd_wins_vs_best": lsd_wins,
                    "both_metrics_win_vs_best": both_wins,
                    "max_true_peak_dbfs": if max_tp.is_finite() { json_f64(Some(max_tp)) } else { Value::Null },
                    "max_clipped_share_gt_099": json_f64(Some(max_clip)),
                }),
            );
        }
        rules.insert(
            set.id.to_string(),
            json!({
                "n_tracks": n,
                "chosen_counts": chosen_counts,
                "methods": Value::Object(methods_out),
            }),
        );
    }

    // Low-band candidate aggregates against the AAC ffmpeg + Opus rule baseline.
    let base_snr: Vec<f64> = rows
        .iter()
        .filter_map(|r| r.pointer("/lowband/baseline/snr_db").and_then(Value::as_f64))
        .collect();
    let base_lsd: Vec<f64> = rows
        .iter()
        .filter_map(|r| r.pointer("/lowband/baseline/lsd_ew20_db").and_then(Value::as_f64))
        .collect();
    let base_s20: Vec<f64> = rows
        .iter()
        .filter_map(|r| r.pointer("/lowband/baseline/snr_20k_db").and_then(Value::as_f64))
        .collect();
    let base_max_tp = rows
        .iter()
        .filter_map(|r| r.pointer("/lowband/baseline/true_peak_dbfs").and_then(Value::as_f64))
        .fold(f64::NEG_INFINITY, f64::max);
    let base_max_clip = rows
        .iter()
        .filter_map(|r| {
            r.pointer("/lowband/baseline/clipped_share_gt_099")
                .and_then(Value::as_f64)
        })
        .fold(0.0f64, f64::max);
    let mut low_results = Vec::new();
    for (idx, &cut) in OPEN_LOWBAND_CUTOFFS.iter().enumerate() {
        let mut d_snr = Vec::new();
        let mut d_lsd = Vec::new();
        let mut groups: Vec<String> = Vec::new();
        let mut snr_wins = 0usize;
        let mut lsd_wins = 0usize;
        let mut both = 0usize;
        let mut max_tp = f64::NEG_INFINITY;
        let mut max_clip = 0.0f64;
        let mut clipped_tracks = 0usize;
        for r in rows {
            let Some(v) = r.pointer(&format!("/lowband/variants/{}", idx)) else { continue };
            if let (Some(a), Some(b)) = (
                v.get("delta_snr_db").and_then(Value::as_f64),
                v.get("delta_lsd_db").and_then(Value::as_f64),
            ) {
                d_snr.push(a);
                d_lsd.push(b);
                groups.push(
                    r.get("recording_group")
                        .and_then(Value::as_str)
                        .unwrap_or("unknown")
                        .to_string(),
                );
                let ws = a > 1e-9;
                let wl = b < -1e-9;
                if ws {
                    snr_wins += 1;
                }
                if wl {
                    lsd_wins += 1;
                }
                if ws && wl {
                    both += 1;
                }
            }
            if let Some(v) = v.get("true_peak_dbfs").and_then(Value::as_f64) {
                max_tp = max_tp.max(v);
            }
            if let Some(v) = v.get("clipped_share_gt_099").and_then(Value::as_f64) {
                max_clip = max_clip.max(v);
                if v > 0.0 {
                    clipped_tracks += 1;
                }
            }
        }
        let (ds_mean, ds_lo, ds_hi) = bootstrap_ci_tracks(&d_snr, 2000);
        let (dl_mean, dl_lo, dl_hi) = bootstrap_ci_tracks(&d_lsd, 2000);
        let (_, ds_g_lo, ds_g_hi) = bootstrap_ci_clusters(&d_snr, &groups, 2000);
        let (_, dl_g_lo, dl_g_hi) = bootstrap_ci_clusters(&d_lsd, &groups, 2000);
        let grp_count = groups
            .iter()
            .collect::<std::collections::BTreeSet<_>>()
            .len();
        low_results.push(json!({
            "cutoff_hz": cut,
            "n_tracks": d_snr.len(),
            "n_groups": grp_count,
            "delta_snr_db_mean": json_f64(if d_snr.is_empty() { None } else { Some(ds_mean) }),
            "delta_snr_ci95_track_clustered": if d_snr.is_empty() { Value::Null } else { json!([json_f64(Some(ds_lo)), json_f64(Some(ds_hi))]) },
            "delta_snr_ci95_group_clustered": if d_snr.is_empty() { Value::Null } else { json!([json_f64(Some(ds_g_lo)), json_f64(Some(ds_g_hi))]) },
            "delta_lsd_db_mean": json_f64(if d_lsd.is_empty() { None } else { Some(dl_mean) }),
            "delta_lsd_ci95_track_clustered": if d_lsd.is_empty() { Value::Null } else { json!([json_f64(Some(dl_lo)), json_f64(Some(dl_hi))]) },
            "delta_lsd_ci95_group_clustered": if d_lsd.is_empty() { Value::Null } else { json!([json_f64(Some(dl_g_lo)), json_f64(Some(dl_g_hi))]) },
            "snr_wins_vs_base": snr_wins,
            "lsd_wins_vs_base": lsd_wins,
            "both_beat_base": both,
            "max_true_peak_dbfs": if max_tp.is_finite() { json_f64(Some(max_tp)) } else { Value::Null },
            "tracks_with_clipped_samples_gt_099": clipped_tracks,
            "max_clipped_share_gt_099": json_f64(Some(max_clip)),
        }));
    }
    json!({
        "n_tracks": n,
        "n_groups": n_groups,
        "variants": Value::Object(variants),
        "rules": Value::Object(rules),
        "lowband": {
            "primary_cutoff_hz": OPEN_LOWBAND_PRIMARY_HZ,
            "baseline": {
                "label": "raw AAC ffmpeg 128k + Opus 128k blended with presets/rule-v1.json",
                "n_tracks": base_snr.len(),
                "snr_db_mean": json_f64(mean_opt(&base_snr)),
                "lsd_ew20_db_mean": json_f64(mean_opt(&base_lsd)),
                "snr_20k_db_mean": json_f64(mean_opt(&base_s20)),
                "max_true_peak_dbfs": if base_max_tp.is_finite() { json_f64(Some(base_max_tp)) } else { Value::Null },
                "max_clipped_share_gt_099": json_f64(Some(base_max_clip)),
            },
            "results": low_results,
        },
    })
}

fn aggregate(rows: &[Value]) -> Value {
    let mut out = aggregate_rows(rows);
    let mut grouped: BTreeMap<String, Vec<Value>> = BTreeMap::new();
    for row in rows {
        let batch = row
            .get("batch")
            .and_then(Value::as_str)
            .unwrap_or("initial")
            .to_string();
        grouped.entry(batch).or_default().push(row.clone());
    }
    let mut batches = Map::new();
    for (name, subset) in grouped {
        batches.insert(name, aggregate_rows(&subset));
    }
    if let Some(obj) = out.as_object_mut() {
        obj.insert("batches".into(), Value::Object(batches));
    }
    out
}

fn write_atomic(path: &Path, text: &str) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| format!("could not create output folder: {}", e))?;
        }
    }
    let name = path
        .file_name()
        .and_then(|s| s.to_str())
        .ok_or("invalid output path")?;
    let tmp = path.with_file_name(format!(".{}.tmp-{}", name, std::process::id()));
    if let Err(e) = fs::write(&tmp, text) {
        let _ = fs::remove_file(&tmp);
        return Err(format!("could not write temporary output: {}", e));
    }
    if let Err(e) = fs::rename(&tmp, path) {
        let _ = fs::remove_file(&tmp);
        return Err(format!("could not replace output {}: {}", path.display(), e));
    }
    Ok(())
}

struct TempGuard(PathBuf);
impl Drop for TempGuard {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn value_arg(args: &[String], i: &mut usize, flag: &str) -> Result<String, String> {
    *i += 1;
    args.get(*i).cloned().ok_or_else(|| format!("{} needs a value", flag))
}

fn print_summary(doc: &Value, seconds: f64) {
    println!(
        "Open corpus: {} tracks, first {} s",
        doc["n_tracks"].as_u64().unwrap_or(0),
        seconds
    );
    if let Some(rules) = doc["rules"].as_object() {
        for set in &RULE_SETS {
            if let Some(v) = rules.get(set.id) {
                let sw = &v["methods"]["spectral-weighted"];
                println!(
                    "  {}: chosen={} SNR={} dSNR={} LSD={} dLSD={} wins SNR {}/{} LSD {}/{}",
                    set.id,
                    v["chosen_counts"],
                    sw["snr_db_mean"],
                    sw["delta_snr_vs_best_mean"],
                    sw["lsd_ew20_db_mean"],
                    sw["delta_lsd_vs_best_mean"],
                    sw["snr_wins_vs_best"],
                    sw["n"],
                    sw["lsd_wins_vs_best"],
                    sw["n"]
                );
            }
        }
    }
    let lb = &doc["lowband"];
    println!(
        "  low-band baseline: SNR={} LSD={}",
        lb["baseline"]["snr_db_mean"], lb["baseline"]["lsd_ew20_db_mean"]
    );
    if let Some(rs) = lb["results"].as_array() {
        for r in rs {
            println!(
                "  lowband {} Hz: dSNR={} CI={} dLSD={} CI={} both={}/{}",
                r["cutoff_hz"],
                r["delta_snr_db_mean"],
                r["delta_snr_ci95_track_clustered"],
                r["delta_lsd_db_mean"],
                r["delta_lsd_ci95_track_clustered"],
                r["both_beat_base"],
                r["n_tracks"]
            );
        }
    }
}

pub fn run_open_study(args: &[String]) -> Result<(), String> {
    if args.iter().any(|a| a == "-h" || a == "--help") {
        println!("usage: audio-lab open-study --audio-root DIR [--manifest FILE] [--profiles FILE] [--seconds N] [--threads N] [--out FILE]");
        return Ok(());
    }
    let mut manifest_path = PathBuf::from(OPEN_MANIFEST);
    let mut out = PathBuf::from(OPEN_OUT);
    let mut audio_root: Option<PathBuf> = None;
    let mut profiles_path = PathBuf::from(OPEN_PROFILES);
    let mut seconds = 20.0f64;
    let mut threads = 8usize;
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        if a == "--manifest" {
            manifest_path = PathBuf::from(value_arg(args, &mut i, "--manifest")?);
        } else if let Some(v) = a.strip_prefix("--manifest=") {
            manifest_path = PathBuf::from(v);
        } else if a == "--audio-root" {
            audio_root = Some(PathBuf::from(value_arg(args, &mut i, "--audio-root")?));
        } else if let Some(v) = a.strip_prefix("--audio-root=") {
            audio_root = Some(PathBuf::from(v));
        } else if a == "--out" {
            out = PathBuf::from(value_arg(args, &mut i, "--out")?);
        } else if let Some(v) = a.strip_prefix("--out=") {
            out = PathBuf::from(v);
        } else if a == "--profiles" {
            profiles_path = PathBuf::from(value_arg(args, &mut i, "--profiles")?);
        } else if let Some(v) = a.strip_prefix("--profiles=") {
            profiles_path = PathBuf::from(v);
        } else if a == "--seconds" {
            seconds = value_arg(args, &mut i, "--seconds")?
                .parse()
                .map_err(|_| "bad --seconds".to_string())?;
        } else if let Some(v) = a.strip_prefix("--seconds=") {
            seconds = v.parse().map_err(|_| "bad --seconds".to_string())?;
        } else if a == "--threads" {
            threads = value_arg(args, &mut i, "--threads")?
                .parse()
                .map_err(|_| "bad --threads".to_string())?;
        } else if let Some(v) = a.strip_prefix("--threads=") {
            threads = v.parse().map_err(|_| "bad --threads".to_string())?;
        } else {
            return Err(format!("unknown open-study option '{}'", a));
        }
        i += 1;
    }
    if !(seconds > 0.0) || !seconds.is_finite() {
        return Err("--seconds must be greater than zero".into());
    }
    let audio_root = audio_root
        .ok_or("open-study needs --audio-root DIR with the downloaded FLAC files")?;
    if !audio_root.is_dir() {
        return Err("--audio-root is not a folder".into());
    }
    let manifest: Value = serde_json::from_str(
        &fs::read_to_string(&manifest_path)
            .map_err(|e| format!("could not read manifest {}: {}", manifest_path.display(), e))?,
    )
    .map_err(|e| format!("manifest json: {}", e))?;
    let tracks = parsed_tracks(&manifest, &audio_root)?;
    let manifest_sha256 = sha256_file_pub(&manifest_path).map_err(|e| e.to_string())?;

    let profiles: Value = serde_json::from_str(
        &fs::read_to_string(&profiles_path)
            .map_err(|e| format!("could not read profiles {}: {}", profiles_path.display(), e))?,
    )
    .map_err(|e| format!("profiles json: {}", e))?;
    let profiles_sha256 = sha256_file_pub(&profiles_path).map_err(|e| e.to_string())?;
    let mut fixed_stats = Map::new();
    for (fam, st) in crate::profiles::family_stats_for_target(&profiles, None, None) {
        fixed_stats.insert(
            fam,
            json!({
                "n_entries": st.n,
                "low_band_snr_db": json_f64(Some(st.low_band_snr_db)),
                "lsd_ew20_db": json_f64(Some(st.lsd_ew20_db)),
            }),
        );
    }
    let rule_cfg = BlendConfig::load(Path::new(OPEN_RULE_PRESET))?;
    let rule_preset_sha256 = sha256_file_pub(Path::new(OPEN_RULE_PRESET)).map_err(|e| e.to_string())?;

    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let temp_root = std::env::temp_dir().join(format!(
        "waveloom-open-{}-{}",
        std::process::id(),
        nanos
    ));
    fs::create_dir_all(&temp_root).map_err(|e| format!("could not create temp folder: {}", e))?;
    let _guard = TempGuard(temp_root.clone());

    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads.max(1))
        .build()
        .map_err(|e| e.to_string())?;
    println!(
        "open study: {} tracks, first {} s, {} threads",
        tracks.len(),
        seconds,
        threads
    );
    let results: Vec<Result<Value, String>> = pool.install(|| {
        tracks
            .par_iter()
            .map(|track| {
                let ref_path = audio_root.join(&track.filename);
                let r = run_track(track, &ref_path, &temp_root, seconds, &profiles, &rule_cfg);
                match &r {
                    Ok(_) => println!("  done {}", track.id),
                    Err(e) => eprintln!("  ERROR {}", e),
                }
                r
            })
            .collect()
    });
    let mut rows = Vec::new();
    let mut errors = Vec::new();
    for (track, r) in tracks.iter().zip(results.into_iter()) {
        match r {
            Ok(v) => rows.push(v),
            Err(e) => errors.push(format!("{}: {}", track.id, e)),
        }
    }
    if !errors.is_empty() {
        return Err(format!(
            "{} open-study track(s) failed: {}",
            errors.len(),
            errors.join(" | ")
        ));
    }
    rows.sort_by(|a, b| a["track_id"].as_str().cmp(&b["track_id"].as_str()));

    let summary = aggregate(&rows);
    let corpus_name = manifest
        .pointer("/corpus/name")
        .and_then(Value::as_str)
        .unwrap_or("open corpus");
    let mut encoding = Map::new();
    for spec in &VARIANT_SPECS {
        encoding.insert(
            spec.id.to_string(),
            json!({
                "extension": spec.ext,
                "ffmpeg_args": spec.args,
            }),
        );
    }
    let doc = json!({
        "tool": "audio-reconstruct open-study (Rust)",
        "generated_at": now_iso(),
        "corpus": corpus_name,
        "corpus_manifest_sha256": manifest_sha256,
        "audio_tracked": false,
        "seconds_per_track": seconds,
        "verification": {
            "checked_tracks": tracks.len(),
            "sha256_verified": true,
            "integrity_note": "Every local FLAC is hashed against the tracked corpus manifest before use; encoded copies are temporary and not saved."
        },
        "encoding": {
            "note": "Each FLAC is decoded to a temporary 48 kHz stereo WAV of (seconds + 2) s, encoded with the ffmpeg args below, then decoded and trimmed to the first seconds for evaluation.",
            "variants": Value::Object(encoding),
            "temp_audio_deleted": true,
        },
        "profiles": {
            "source": "experiments/profiles/profiles.json",
            "sha256": profiles_sha256,
            "note": "Fixed matched-128 family profiles built only from the 30 controlled tracks. No open-set audio or metrics enter rule selection.",
            "fixed_family_stats": Value::Object(fixed_stats),
        },
        "rule_preset": {
            "source": "presets/rule-v1.json",
            "sha256": rule_preset_sha256,
            "note": "Frozen rule blend used as the baseline for the low-band test."
        },
        "selection_note": "Open tracks are not in the profiles, so family selection uses target_song=None. rule_all_128 is the primary confirmation of the frozen rule when all five matched-128 families are available.",
        "ci_method": "percentile bootstrap, 2000 resamples; track-clustered CIs resample tracks (one observation per track), group-clustered CIs resample recording_group clusters and keep every track in a selected group.",
        "summary": summary,
        "tracks": rows,
        "errors": [],
    });
    let text = serde_json::to_string_pretty(&doc).map_err(|e| e.to_string())? + "\n";
    write_atomic(&out, &text)?;
    println!(
        "wrote {} ({} tracks, {} bytes)",
        out.display(),
        rows.len(),
        text.len()
    );
    print_summary(&doc["summary"], seconds);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sha256_text(path: &Path) -> String {
        sha256_file_pub(path).unwrap()
    }

    #[test]
    fn fixed_profiles_pick_mp3_and_opus_for_all_five_families() {
        let profiles: Value = serde_json::from_str(
            &fs::read_to_string(crate::profiles::PROFILES_PATH).expect("tracked profiles.json"),
        )
        .unwrap();
        let set = RULE_SETS
            .iter()
            .find(|s| s.id == "rule_all_128")
            .unwrap();
        let options = rule_options(set);
        let sel = select_copies(&profiles, &options, None, None, "tone");
        let mut chosen = Vec::new();
        if let Some(i) = sel.low_index {
            chosen.push(set.members[i]);
        }
        if let Some(i) = sel.high_index {
            if Some(i) != sel.low_index {
                chosen.push(set.members[i]);
            }
        }
        assert_eq!(chosen, vec!["mp3_128", "opus_128"]);
    }

    #[test]
    fn bootstrap_reports_mean_and_constant_interval() {
        let (m, lo, hi) = bootstrap_ci_tracks(&[1.0, 1.0, 1.0, 1.0], 200);
        assert!((m - 1.0).abs() < 1e-12 && (lo - 1.0).abs() < 1e-12 && (hi - 1.0).abs() < 1e-12);
        let (m, lo, hi) = bootstrap_ci_tracks(&[1.0, 2.0, 3.0, 4.0], 500);
        assert!((m - 2.5).abs() < 1e-12);
        assert!(lo <= m && m <= hi, "interval {}..{} around {}", lo, hi, m);
        let groups: Vec<String> = ["a", "a", "b", "b"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        let (m, lo, hi) = bootstrap_ci_clusters(&[1.0, 1.0, 3.0, 3.0], &groups, 300);
        assert!((m - 2.0).abs() < 1e-12);
        assert!(lo <= m && m <= hi, "group interval {}..{} around {}", lo, hi, m);
        // With two constant groups, every resample mean stays inside the group means.
        assert!(lo >= 1.0 - 1e-12 && hi <= 3.0 + 1e-12);
        assert!(median_opt(&[4.0, 1.0, 3.0, 2.0]) == Some(2.5));
        assert!(median_opt(&[5.0, 1.0, 3.0]) == Some(3.0));
    }

    #[test]
    fn manifest_validation_checks_hash_and_safe_names() {
        let dir = std::env::temp_dir().join(format!(
            "waveloom-open-manifest-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0)
        ));
        fs::create_dir_all(&dir).unwrap();
        let flac = dir.join("t.flac");
        fs::write(&flac, b"not really audio").unwrap();
        let good = sha256_text(&flac);
        let manifest = json!({"tracks": [{"id": "t1", "filename": "t.flac", "sha256": good, "category": "test"}]});
        let tracks = parsed_tracks(&manifest, &dir).unwrap();
        assert_eq!(tracks.len(), 1);
        assert_eq!(tracks[0].id, "t1");

        let bad_hash = json!({"tracks": [{"id": "t1", "filename": "t.flac", "sha256": "0".repeat(64), "category": "test"}]});
        assert!(parsed_tracks(&bad_hash, &dir).unwrap_err().contains("sha256 mismatch"));
        let bad_name = json!({"tracks": [{"id": "t1", "filename": "../t.flac", "sha256": good}]});
        assert!(parsed_tracks(&bad_name, &dir).is_err());
        let bad_id = json!({"tracks": [{"id": "../t1", "filename": "t.flac", "sha256": good}]});
        assert!(parsed_tracks(&bad_id, &dir).is_err());
        let grouped = json!({"tracks": [{"id": "t1", "filename": "t.flac", "sha256": good, "recording_group": "performer a", "batch": "expansion"}]});
        let parsed = parsed_tracks(&grouped, &dir).unwrap();
        assert_eq!(parsed[0].group, "performer a");
        assert_eq!(parsed[0].batch, "expansion");
        assert_eq!(tracks[0].batch, "initial");
        let missing = json!({"tracks": [{"id": "t1", "filename": "missing.flac", "sha256": good}]});
        assert!(parsed_tracks(&missing, &dir).unwrap_err().contains("local audio missing"));
        let _ = fs::remove_dir_all(&dir);
    }
}
