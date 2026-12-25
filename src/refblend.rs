use crate::audio::{decode, encode_flac, write_wav_f32, Audio, SAMPLE_RATE};
use crate::dsp::{align_sources, hann};
use crate::fuse::{fuse_refs_weighted, Method};
use crate::ingest::now_iso;
use crate::metrics::{evaluate, EvalMetrics};
use crate::profiles::{self, CopyOption};
use rayon::prelude::*;
use rustfft::{num_complex::Complex, FftPlanner};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Instant;

const REAL_ROOT: &str = "experiments/real";
const DS_ROOT: &str = "experiments/validation/dataset/musdb_cc30";
const OUT_PATH: &str = "experiments/studies/refblend.json";
const PROFILES_PATH: &str = "experiments/profiles/profiles.json";

const FP_WIN: usize = 2048;
const FP_HOP: usize = 2048;
const FP_BANDS: usize = 32;
const FP_FLOOR: f64 = 1e-14;

fn r6(v: f64) -> f64 {
    if v.is_finite() {
        (v * 1_000_000.0).round() / 1_000_000.0
    } else {
        0.0
    }
}

fn mean_std(vals: &[f64]) -> (f64, f64) {
    if vals.is_empty() {
        return (0.0, 0.0);
    }
    let mean = vals.iter().sum::<f64>() / vals.len() as f64;
    let var = vals
        .iter()
        .map(|v| {
            let d = *v - mean;
            d * d
        })
        .sum::<f64>()
        / vals.len() as f64;
    (mean, var.sqrt())
}

fn mean_opt(vals: &[f64]) -> Option<f64> {
    if vals.is_empty() {
        None
    } else {
        Some(vals.iter().sum::<f64>() / vals.len() as f64)
    }
}

// ---------------------------------------------------------------------------
// Compact spectral fingerprint used only by the reference-free selector
// ---------------------------------------------------------------------------

struct BandMap {
    band_of_bin: Vec<usize>,
    max_bin: usize,
    low_end: usize,
    high_start: usize,
}

impl BandMap {
    fn new() -> Self {
        let bins = FP_WIN / 2 + 1;
        let mut band_of_bin = vec![usize::MAX; bins];
        let lo = SAMPLE_RATE as f64 / FP_WIN as f64; // bin 1 = 23.4375 Hz
        let hi = 20_000.0f64;
        let max_bin = ((hi * FP_WIN as f64 / SAMPLE_RATE as f64).floor() as usize).min(bins - 1);
        for j in 1..=max_bin {
            let f = j as f64 * SAMPLE_RATE as f64 / FP_WIN as f64;
            let t = ((f / lo).ln() / (hi / lo).ln()).clamp(0.0, 0.999_999);
            band_of_bin[j] = (t * FP_BANDS as f64).floor() as usize;
        }
        let band_freq = |b: usize| -> f64 {
            lo * (hi / lo).powf((b as f64 + 0.5) / FP_BANDS as f64)
        };
        let low_end = (0..FP_BANDS).take_while(|&b| band_freq(b) < 500.0).count().max(1);
        let high_start = (0..FP_BANDS)
            .find(|&b| band_freq(b) >= 4000.0)
            .unwrap_or(FP_BANDS - 1);
        Self {
            band_of_bin,
            max_bin,
            low_end,
            high_start,
        }
    }
}

#[derive(Clone)]
struct Fingerprint {
    frames: usize,
    bins: usize,
    pow: Vec<f32>,
    db: Vec<f32>,
    active: Vec<bool>,
    cutoff_hz: f64,
    hf_share_db: f64,
}

fn build_fingerprint(
    audio: &Audio,
    map: &BandMap,
    window: &[f32],
    fft: &dyn rustfft::Fft<f32>,
) -> Fingerprint {
    let _ = &map.low_end;
    let len = audio.frames();
    let frames = if len <= FP_WIN {
        1
    } else {
        (len - FP_WIN) / FP_HOP + 1
    };
    let bins = FP_WIN / 2 + 1;
    let mut pow = vec![0.0f32; frames * FP_BANDS];
    let mut db = vec![0.0f32; frames * FP_BANDS];
    let mut active = vec![false; frames];
    let mut spec_sum = vec![0.0f64; bins];
    let mut buf = vec![Complex::new(0.0f32, 0.0f32); FP_WIN];

    for t in 0..frames {
        let start = t * FP_HOP;
        let mut energy = 0.0f64;
        for n in 0..FP_WIN {
            let idx = start + n;
            let s = if idx < len {
                let l = audio.samples[idx * 2] as f64;
                let r = audio.samples[idx * 2 + 1] as f64;
                0.5 * (l + r)
            } else {
                0.0
            };
            energy += s * s;
            buf[n] = Complex::new((s as f32) * window[n], 0.0);
        }
        let rms = (energy / FP_WIN as f64).sqrt();
        active[t] = rms >= 1e-3;
        fft.process(&mut buf);
        for j in 1..bins {
            spec_sum[j] += buf[j].norm_sqr() as f64;
        }
        for j in 1..=map.max_bin {
            let b = map.band_of_bin[j];
            if b < FP_BANDS {
                pow[t * FP_BANDS + b] += buf[j].norm_sqr() as f32;
            }
        }
        for b in 0..FP_BANDS {
            let p = pow[t * FP_BANDS + b] as f64;
            db[t * FP_BANDS + b] = (10.0 * (p + FP_FLOOR).log10()) as f32;
        }
    }

    let peak = spec_sum[1..].iter().cloned().fold(0.0f64, f64::max);
    let mut cutoff_hz = 0.0;
    if peak > 0.0 {
        let threshold = peak * 1e-6;
        let mut last = 0usize;
        for j in 1..bins {
            if spec_sum[j] > threshold {
                last = j;
            }
        }
        cutoff_hz = last as f64 * SAMPLE_RATE as f64 / FP_WIN as f64;
    }
    let total_pow: f64 = pow.iter().map(|&v| v as f64).sum();
    let hf_pow: f64 = (0..frames)
        .flat_map(|t| (map.high_start..FP_BANDS).map(move |b| t * FP_BANDS + b))
        .map(|idx| pow[idx] as f64)
        .sum();
    let hf_share_db = if total_pow > 0.0 && hf_pow > 0.0 {
        10.0 * ((hf_pow + FP_FLOOR) / (total_pow - hf_pow + FP_FLOOR)).log10()
    } else {
        -100.0
    };
    Fingerprint {
        frames,
        bins,
        pow,
        db,
        active,
        cutoff_hz,
        hf_share_db,
    }
}

fn coarse_lsd_range(a: &Fingerprint, b: &Fingerprint, band_start: usize, band_end: usize) -> f64 {
    let frames = a.frames.min(b.frames);
    let bins = FP_BANDS.min(a.bins).min(b.bins);
    let start = band_start.min(bins);
    let end = band_end.min(bins);
    let mut num = 0.0f64;
    let mut den = 0.0f64;
    for t in 0..frames {
        if !a.active[t] || !b.active[t] {
            continue;
        }
        for k in start..end {
            let idx = t * FP_BANDS + k;
            let p = a.pow[idx] as f64 + FP_FLOOR;
            let q = b.pow[idx] as f64 + FP_FLOOR;
            let d = a.db[idx] as f64 - b.db[idx] as f64;
            let w = 0.5 * (p + q);
            num += w * d * d;
            den += w;
        }
    }
    if den > 0.0 {
        (num / den).sqrt()
    } else {
        0.0
    }
}

fn coarse_lsd(a: &Fingerprint, b: &Fingerprint) -> f64 {
    coarse_lsd_range(a, b, 0, FP_BANDS)
}

fn gain_snr_db(reference: &Audio, estimate: &Audio) -> f64 {
    let mut rr = 0.0f64;
    let mut re = 0.0f64;
    let mut ee = 0.0f64;
    for (r, e) in reference.samples.iter().zip(estimate.samples.iter()) {
        let r = *r as f64;
        let e = *e as f64;
        rr += r * r;
        re += r * e;
        ee += e * e;
    }
    if rr <= 1e-30 || ee <= 1e-30 {
        return 0.0;
    }
    if re > 0.0 {
        let residual = (rr - re * re / ee).max(1e-20);
        10.0 * (rr / residual).log10()
    } else {
        let err = (rr + ee - 2.0 * re).max(1e-20);
        10.0 * (rr / err).log10()
    }
}

// ---------------------------------------------------------------------------
// Serializable study rows
// ---------------------------------------------------------------------------

#[derive(Clone, Serialize, Deserialize, Default)]
struct SongTimings {
    decode_s: f64,
    align_s: f64,
    source_features_s: f64,
    loo_s: f64,
    fusion_s: f64,
    candidate_features_s: f64,
    eval_s: f64,
    total_s: f64,
}

#[derive(Clone, Serialize, Deserialize, Default, Debug)]
struct ActualMetrics {
    snr_db: f64,
    lsd_ew20_db: f64,
    lsd_ew16_db: f64,
    cutoff_hz: f64,
    lag_samples: i64,
    low_band_snr_db: f64,
    high_band_snr_db: f64,
}

impl ActualMetrics {
    fn from_eval(m: &EvalMetrics) -> Self {
        Self {
            snr_db: r6(m.snr_gain_db),
            lsd_ew20_db: r6(m.lsd_ew20_db),
            lsd_ew16_db: r6(m.lsd_ew16_db),
            cutoff_hz: r6(m.cutoff_hz),
            lag_samples: m.lag_samples,
            low_band_snr_db: r6(m.low_band_snr_db),
            high_band_snr_db: r6(m.high_band_snr_db),
        }
    }
}

#[derive(Clone, Serialize, Deserialize)]
struct SourceRow {
    index: usize,
    label: String,
    family: String,
    encoder: String,
    bitrate_kbps: f64,
    cutoff_hz: f64,
    #[serde(default)]
    hf_share_db: f64,
    base_lsd_db: f64,
    lag_samples: i64,
    actual: Option<ActualMetrics>,
}

#[derive(Clone, Serialize, Deserialize)]
struct CandFeature {
    source: usize,
    coarse_lsd_db: f64,
    #[serde(default)]
    high_coarse_lsd_db: f64,
    #[serde(default)]
    low_coarse_lsd_db: f64,
    #[serde(default)]
    hf_share_db: f64,
    gain_snr_db: f64,
}

#[derive(Clone, Serialize, Deserialize)]
struct CandidateRow {
    id: String,
    subset: String,
    members: Vec<usize>,
    member_labels: Vec<String>,
    method: String,
    bitrate_alpha: Option<f64>,
    #[serde(default)]
    hybrid_lambda: Option<f64>,
    features: Vec<CandFeature>,
    #[serde(default)]
    loo_lsd_by_source: Vec<f64>,
    #[serde(default)]
    loo_snr_by_source: Vec<f64>,
    actual: Option<ActualMetrics>,
}

#[derive(Clone, Serialize, Deserialize)]
struct SongRow {
    dataset: String,
    split: String,
    id: String,
    title: String,
    clip_start_s: f64,
    clip_seconds: f64,
    sources: Vec<SourceRow>,
    source_pair_lsd: Vec<Vec<f64>>,
    #[serde(default)]
    source_pair_snr: Vec<Vec<f64>>,
    rule_pair: Vec<usize>,
    rule_note: String,
    bitrate_top2: Vec<usize>,
    candidates: Vec<CandidateRow>,
    timings: SongTimings,
}

#[derive(Clone)]
struct SourceSpec {
    index: usize,
    label: String,
    family: String,
    encoder: String,
    bitrate_kbps: f64,
    path: PathBuf,
}

#[derive(Clone)]
struct SongCase {
    dataset: String,
    split: String,
    id: String,
    title: String,
    reference_path: PathBuf,
    sources: Vec<SourceSpec>,
    clip_start_s: f64,
    clip_seconds: f64,
    rule_pair: Vec<usize>,
    rule_note: String,
}

// ---------------------------------------------------------------------------
// Dataset loading
// ---------------------------------------------------------------------------

fn load_profiles() -> Result<Value, String> {
    let text = fs::read_to_string(PROFILES_PATH)
        .map_err(|e| format!("read {}: {}", PROFILES_PATH, e))?;
    serde_json::from_str(&text).map_err(|e| format!("profiles json: {}", e))
}

fn make_copy_options(sources: &[SourceSpec]) -> Vec<CopyOption> {
    sources
        .iter()
        .map(|s| CopyOption {
            index: s.index,
            label: s.label.clone(),
            family: s.family.clone(),
            encoder_id: format!("{}|{}", s.family, s.encoder),
            bitrate_kbps: s.bitrate_kbps,
            target_kbps: None,
        })
        .collect()
}

fn select_rule_pair(
    profiles: &Value,
    sources: &[SourceSpec],
    target_song: &str,
    target_lineage: Option<&str>,
) -> (Vec<usize>, String) {
    let options = make_copy_options(sources);
    let sel = profiles::select_copies(
        profiles,
        &options,
        Some(target_song),
        target_lineage,
        "tone",
    );
    let mut pair = Vec::new();
    if let Some(i) = sel.low_index {
        if i < sources.len() {
            pair.push(i);
        }
    }
    if let Some(i) = sel.high_index {
        if i < sources.len() && Some(i) != sel.low_index {
            pair.push(i);
        }
    }
    (pair, sel.rule)
}

fn variant_meta(id: &str) -> Option<(String, String, f64)> {
    let (family, encoder) = if id.starts_with("aac_ff_") {
        ("aac", "ffmpeg_aac")
    } else if id.starts_with("aac_fdk_") {
        ("aac", "libfdk_aac")
    } else if id.starts_with("opus_") {
        ("opus", "libopus")
    } else if id.starts_with("mp3_") {
        ("mp3", "libmp3lame")
    } else if id.starts_with("vorbis_") {
        ("vorbis", "libvorbis")
    } else {
        return None;
    };
    let kbps = id.rsplit('_').next()?.parse::<f64>().ok()?;
    Some((family.to_string(), encoder.to_string(), kbps))
}

fn controlled_pool(name: &str) -> Option<Vec<&'static str>> {
    match name {
        "controlled128" => Some(vec![
            "aac_ff_128",
            "aac_fdk_128",
            "opus_128",
            "mp3_128",
            "vorbis_128",
        ]),
        "controlled_mixed" => Some(vec![
            "aac_ff_128",
            "opus_128",
            "opus_64",
            "opus_48",
            "aac_ff_64",
        ]),
        _ => None,
    }
}

fn load_controlled_cases(
    dataset: &str,
    clip_seconds: f64,
    split_filter: &str,
    only: Option<&str>,
    profiles: &Value,
) -> Result<Vec<SongCase>, String> {
    let pool = controlled_pool(dataset).ok_or_else(|| format!("unknown controlled pool {}", dataset))?;
    let manifest: Value = serde_json::from_str(
        &fs::read_to_string(format!("{}/manifest.json", DS_ROOT))
            .map_err(|e| format!("read controlled manifest: {}", e))?,
    )
    .map_err(|e| format!("controlled manifest json: {}", e))?;
    let enc_manifest: Value = serde_json::from_str(
        &fs::read_to_string(format!("{}/manifest_encodes.json", DS_ROOT))
            .map_err(|e| format!("read encode manifest: {}", e))?,
    )
    .map_err(|e| format!("encode manifest json: {}", e))?;
    let splits: Value = serde_json::from_str(
        &fs::read_to_string(format!("{}/splits.json", DS_ROOT))
            .map_err(|e| format!("read splits: {}", e))?,
    )
    .map_err(|e| format!("splits json: {}", e))?;
    let dev: HashSet<String> = splits
        .get("dev")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect())
        .unwrap_or_default();
    let mut paths: HashMap<(String, String), PathBuf> = HashMap::new();
    if let Some(encs) = enc_manifest.get("encodes").and_then(Value::as_array) {
        for e in encs {
            if e.get("error").is_some() {
                continue;
            }
            let tid = e.get("track_id").and_then(Value::as_str).unwrap_or("");
            let eid = e.get("encode_id").and_then(Value::as_str).unwrap_or("");
            if let Some(p) = e.get("path_rel").and_then(Value::as_str) {
                paths.insert((tid.to_string(), eid.to_string()), PathBuf::from(p));
            }
        }
    }
    let mut cases = Vec::new();
    if let Some(tracks) = manifest.get("tracks").and_then(Value::as_array) {
        for t in tracks {
            let tid = t.get("track_id").and_then(Value::as_str).unwrap_or("").to_string();
            if let Some(o) = only {
                if tid != o {
                    continue;
                }
            }
            let split = if dev.contains(&tid) { "dev" } else { "test" };
            if split_filter != "all" && split_filter != split {
                continue;
            }
            let ref_rel = t.get("reference_rel").and_then(Value::as_str).unwrap_or("");
            let mut sources = Vec::new();
            for (idx, &vid) in pool.iter().enumerate() {
                let Some(path) = paths.get(&(tid.clone(), vid.to_string())).cloned() else {
                    continue;
                };
                let Some((family, encoder, kbps)) = variant_meta(vid) else {
                    continue;
                };
                sources.push(SourceSpec {
                    index: sources.len(),
                    label: vid.to_string(),
                    family,
                    encoder,
                    bitrate_kbps: kbps,
                    path,
                });
                let _ = idx;
            }
            if sources.len() < 2 {
                continue;
            }
            let (rule_pair, rule_note) =
                select_rule_pair(profiles, &sources, &tid, Some(&tid));
            cases.push(SongCase {
                dataset: dataset.to_string(),
                split: split.to_string(),
                id: tid.clone(),
                title: tid,
                reference_path: PathBuf::from(ref_rel),
                sources,
                clip_start_s: 0.0,
                clip_seconds,
                rule_pair,
                rule_note,
            });
        }
    }
    Ok(cases)
}

fn load_real_cases(
    real_root: &Path,
    clip_start_s: f64,
    clip_seconds: f64,
    only: Option<&str>,
    profiles: &Value,
) -> Result<Vec<SongCase>, String> {
    let mut dirs: Vec<PathBuf> = Vec::new();
    let rd = fs::read_dir(real_root)
        .map_err(|e| format!("read {}: {}", real_root.display(), e))?;
    for e in rd.flatten() {
        let p = e.path();
        if p.is_dir() && p.join("manifest.json").is_file() {
            dirs.push(p);
        }
    }
    dirs.sort();
    let mut cases = Vec::new();
    for dir in dirs {
        let manifest: Value = serde_json::from_str(
            &fs::read_to_string(dir.join("manifest.json")).map_err(|e| e.to_string())?,
        )
        .map_err(|e| format!("manifest json: {}", e))?;
        let song_id = manifest
            .get("song")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        if let Some(o) = only {
            if song_id != o {
                continue;
            }
        }
        if manifest.get("reference_valid").and_then(Value::as_bool) == Some(false) {
            continue;
        }
        let title = manifest
            .get("title")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        let ref_rel = manifest
            .pointer("/reference/file")
            .and_then(Value::as_str)
            .unwrap_or("reference.flac");
        let mut sources = Vec::new();
        if let Some(copies) = manifest.get("copies").and_then(Value::as_array) {
            for (idx, c) in copies.iter().enumerate() {
                let rel = c.get("file").and_then(Value::as_str).unwrap_or("");
                let family = c
                    .get("family")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                let codec = c
                    .get("codec")
                    .and_then(Value::as_str)
                    .unwrap_or(&family)
                    .to_string();
                let profile = c.get("profile").and_then(Value::as_str).unwrap_or("");
                let bitrate = c
                    .get("file_bitrate_kbps")
                    .and_then(Value::as_f64)
                    .or_else(|| c.get("declared_abr_kbps").and_then(Value::as_f64))
                    .unwrap_or(1.0);
                let fid = c
                    .get("format_id")
                    .and_then(Value::as_str)
                    .map(str::to_string)
                    .unwrap_or_else(|| idx.to_string());
                let encoder = if profile.is_empty() {
                    codec.clone()
                } else {
                    format!("{}|{}", codec, profile)
                };
                sources.push(SourceSpec {
                    index: sources.len(),
                    label: format!("fmt{}", fid),
                    family,
                    encoder,
                    bitrate_kbps: bitrate.max(0.1),
                    path: dir.join(rel),
                });
            }
        }
        if sources.len() < 2 {
            continue;
        }
        let (rule_pair, rule_note) = select_rule_pair(profiles, &sources, &song_id, None);
        cases.push(SongCase {
            dataset: "real".to_string(),
            split: "real".to_string(),
            id: song_id,
            title,
            reference_path: dir.join(ref_rel),
            sources,
            clip_start_s,
            clip_seconds,
            rule_pair,
            rule_note,
        });
    }
    Ok(cases)
}

// ---------------------------------------------------------------------------
// Candidate generation and per-song run
// ---------------------------------------------------------------------------

fn build_subsets(n: usize, sources: &[SourceSpec]) -> Vec<(String, Vec<usize>)> {
    let mut out: Vec<(String, Vec<usize>)> = Vec::new();
    let mut seen: HashSet<Vec<usize>> = HashSet::new();
    let mut add = |name: &str, mut members: Vec<usize>| {
        members.sort_unstable();
        members.dedup();
        if members.len() < 2 || !seen.insert(members.clone()) {
            return;
        }
        out.push((name.to_string(), members));
    };
    for i in 0..n {
        for j in (i + 1)..n {
            add("pair", vec![i, j]);
        }
    }
    if n >= 3 {
        let mut sorted: Vec<usize> = (0..n).collect();
        sorted.sort_by(|&a, &b| {
            sources[b]
                .bitrate_kbps
                .partial_cmp(&sources[a].bitrate_kbps)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.cmp(&b))
        });
        add("top3", sorted[..3].to_vec());
    }
    add("all", (0..n).collect());
    out
}

struct CandidatePlan {
    id: String,
    subset: String,
    members: Vec<usize>,
    method: Method,
    alpha: Option<f64>,
}

fn candidate_plans(sources: &[SourceSpec]) -> Vec<CandidatePlan> {
    let mut plans = Vec::new();
    let methods = [
        (Method::WaveformAvg, "waveform-avg"),
        (Method::SpectralWeighted, "spectral-weighted"),
        (Method::SpectralFuse, "spectral-fuse"),
    ];
    for (sname, members) in build_subsets(sources.len(), sources) {
        let mstr = members
            .iter()
            .map(|i| i.to_string())
            .collect::<Vec<_>>()
            .join("+");
        for (method, mname) in methods {
            plans.push(CandidatePlan {
                id: format!("{}:{}:{}", sname, mstr, mname),
                subset: sname.clone(),
                members: members.clone(),
                method,
                alpha: None,
            });
        }
    }
    let max_br = sources
        .iter()
        .map(|s| s.bitrate_kbps)
        .fold(0.0f64, f64::max);
    let min_br = sources
        .iter()
        .map(|s| s.bitrate_kbps)
        .fold(f64::INFINITY, f64::min);
    if max_br > 0.0 && min_br > 0.0 && max_br / min_br > 1.02 {
        let all: Vec<usize> = (0..sources.len()).collect();
        for alpha in [1.0f64, 2.0, 4.0] {
            for (method, mname) in [
                (Method::WaveformAvg, "waveform-avg"),
                (Method::SpectralWeighted, "spectral-weighted"),
            ] {
                let tag = format!("{:.0}", alpha);
                plans.push(CandidatePlan {
                    id: format!("weighted_a{}:all:{}", tag, mname),
                    subset: format!("weighted_all5_a{}", tag),
                    members: all.clone(),
                    method,
                    alpha: Some(alpha),
                });
            }
        }
    }
    plans
}

fn top_bitrate_indices(sources: &[SourceSpec], k: usize) -> Vec<usize> {
    let mut v: Vec<usize> = (0..sources.len()).collect();
    v.sort_by(|&a, &b| {
        sources[b]
            .bitrate_kbps
            .partial_cmp(&sources[a].bitrate_kbps)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.cmp(&b))
    });
    v.truncate(k);
    v.sort_unstable();
    v
}

fn plan_weights(plan: &CandidatePlan, sources: &[SourceSpec]) -> Vec<f32> {
    match plan.alpha {
        None => vec![1.0f32; plan.members.len()],
        Some(alpha) => {
            let max_br = plan
                .members
                .iter()
                .map(|&i| sources[i].bitrate_kbps)
                .fold(0.0f64, f64::max)
                .max(1e-9);
            plan.members
                .iter()
                .map(|&i| {
                    let rel = (sources[i].bitrate_kbps / max_br).clamp(1e-4, 1.0);
                    rel.powf(alpha) as f32
                })
                .collect()
        }
    }
}

fn run_song(case: &SongCase, eval: bool) -> Result<SongRow, String> {
    let t_total = Instant::now();
    let mut timings = SongTimings::default();

    let extra_s = if case.dataset == "real" { 24.0 } else { 6.0 };
    let decode_limit = Some(case.clip_start_s + case.clip_seconds + extra_s);
    let t0 = Instant::now();
    let mut copies = Vec::with_capacity(case.sources.len());
    let reference_audio = if eval {
        Some(decode(&case.reference_path, decode_limit).map_err(|e| {
            format!("{} reference decode: {}", case.id, e)
        })?)
    } else {
        None
    };
    for s in &case.sources {
        let a = decode(&s.path, decode_limit)
            .map_err(|e| format!("{} {}: {}", case.id, s.label, e))?;
        copies.push(a);
    }
    timings.decode_s = t0.elapsed().as_secs_f64();

    let t_align = Instant::now();
    let aligned = if let Some(ref r) = reference_audio {
        let mut input = Vec::with_capacity(copies.len() + 1);
        input.push(r.clone());
        input.extend(copies.iter().cloned());
        align_sources(&input).map_err(|e| format!("{} align: {}", case.id, e))?
    } else {
        align_sources(&copies).map_err(|e| format!("{} align: {}", case.id, e))?
    };
    timings.align_s = t_align.elapsed().as_secs_f64();

    let offset = if eval { 1usize } else { 0usize };
    let start_frame = (case.clip_start_s * SAMPLE_RATE as f64).round() as usize;
    let requested = (case.clip_seconds * SAMPLE_RATE as f64).round() as usize;
    let available = aligned.sources[offset].frames().saturating_sub(start_frame);
    let frames = requested.min(available);
    if frames < SAMPLE_RATE * 5 {
        return Err(format!(
            "{}: aligned clip is too short ({} frames available)",
            case.id, available
        ));
    }
    let end_frame = start_frame + frames;
    let ref_clip = if eval {
        Some(aligned.sources[0].slice_frames(start_frame, end_frame))
    } else {
        None
    };
    let copy_clips: Vec<Audio> = (0..case.sources.len())
        .map(|i| aligned.sources[offset + i].slice_frames(start_frame, end_frame))
        .collect();

    let t_src = Instant::now();
    let window = hann(FP_WIN);
    let mut planner = FftPlanner::<f32>::new();
    let fft = planner.plan_fft_forward(FP_WIN);
    let band_map = BandMap::new();
    let fps: Vec<Fingerprint> = copy_clips
        .iter()
        .map(|a| build_fingerprint(a, &band_map, &window, fft.as_ref()))
        .collect();
    let n = case.sources.len();
    let mut pair_lsd = vec![vec![0.0f64; n]; n];
    let mut pair_snr = vec![vec![0.0f64; n]; n];
    for i in 0..n {
        for j in (i + 1)..n {
            let d = coarse_lsd(&fps[i], &fps[j]);
            pair_lsd[i][j] = r6(d);
            pair_lsd[j][i] = r6(d);
            pair_snr[i][j] = r6(gain_snr_db(&copy_clips[i], &copy_clips[j]));
            pair_snr[j][i] = r6(gain_snr_db(&copy_clips[j], &copy_clips[i]));
        }
    }
    let mut source_rows = Vec::with_capacity(n);
    for i in 0..n {
        let base = if n > 1 {
            (0..n).filter(|j| *j != i).map(|j| pair_lsd[i][j]).sum::<f64>()
                / (n - 1) as f64
        } else {
            0.0
        };
        source_rows.push(SourceRow {
            index: i,
            label: case.sources[i].label.clone(),
            family: case.sources[i].family.clone(),
            encoder: case.sources[i].encoder.clone(),
            bitrate_kbps: r6(case.sources[i].bitrate_kbps),
            cutoff_hz: r6(fps[i].cutoff_hz),
            hf_share_db: r6(fps[i].hf_share_db),
            base_lsd_db: r6(base),
            lag_samples: aligned.lags[offset + i],
            actual: None,
        });
    }
    if eval {
        let t_eval = Instant::now();
        if let Some(rc) = &ref_clip {
            for i in 0..n {
                let m = evaluate(rc, &copy_clips[i], None)
                    .map_err(|e| format!("{} source eval {}: {}", case.id, i, e))?;
                source_rows[i].actual = Some(ActualMetrics::from_eval(&m));
            }
        }
        timings.eval_s += t_eval.elapsed().as_secs_f64();
    }
    timings.source_features_s = t_src.elapsed().as_secs_f64();

    let plans = candidate_plans(&case.sources);
    let mut candidates = Vec::with_capacity(plans.len());
    for plan in &plans {
        let refs: Vec<&Audio> = plan.members.iter().map(|&i| &copy_clips[i]).collect();
        let weights = plan_weights(plan, &case.sources);
        let tf = Instant::now();
        let fused = fuse_refs_weighted(&refs, plan.method, &weights)
            .map_err(|e| format!("{} fusion {}: {}", case.id, plan.id, e))?;
        timings.fusion_s += tf.elapsed().as_secs_f64();
        let tfp = Instant::now();
        let fp = build_fingerprint(&fused, &band_map, &window, fft.as_ref());
        let mut features = Vec::with_capacity(n);
        for i in 0..n {
            features.push(CandFeature {
                source: i,
                coarse_lsd_db: r6(coarse_lsd(&fp, &fps[i])),
                high_coarse_lsd_db: r6(coarse_lsd_range(
                    &fp,
                    &fps[i],
                    band_map.high_start,
                    FP_BANDS,
                )),
                low_coarse_lsd_db: r6(coarse_lsd_range(&fp, &fps[i], 0, band_map.low_end)),
                hf_share_db: r6(fp.hf_share_db),
                gain_snr_db: r6(gain_snr_db(&copy_clips[i], &fused)),
            });
        }
        timings.candidate_features_s += tfp.elapsed().as_secs_f64();
        let actual = if eval {
            let te = Instant::now();
            let m = evaluate(ref_clip.as_ref().unwrap(), &fused, None)
                .map_err(|e| format!("{} candidate eval {}: {}", case.id, plan.id, e))?;
            timings.eval_s += te.elapsed().as_secs_f64();
            Some(ActualMetrics::from_eval(&m))
        } else {
            None
        };
        candidates.push(CandidateRow {
            id: plan.id.clone(),
            subset: plan.subset.clone(),
            members: plan.members.clone(),
            member_labels: plan
                .members
                .iter()
                .map(|&i| case.sources[i].label.clone())
                .collect(),
            method: plan.method.name().to_string(),
            bitrate_alpha: plan.alpha,
            hybrid_lambda: None,
            features,
            loo_lsd_by_source: Vec::new(),
            loo_snr_by_source: Vec::new(),
            actual,
        });
    }

    // Hybrid candidates mix the waveform average and the spectral-weighted
    // blend in the time domain. They interpolate between the two error
    // trade-offs without choosing a new source subset.
    let max_br = case
        .sources
        .iter()
        .map(|s| s.bitrate_kbps)
        .fold(0.0f64, f64::max);
    let min_br = case
        .sources
        .iter()
        .map(|s| s.bitrate_kbps)
        .fold(f64::INFINITY, f64::min);
    let mut hybrid_bases: Vec<(String, Vec<usize>, Option<f64>)> = Vec::new();
    let mut hybrid_seen: HashSet<(Vec<usize>, i32)> = HashSet::new();
    let mut add_hybrid_base = |label: &str, members: Vec<usize>, alpha: Option<f64>| {
        let mut m = members;
        m.sort_unstable();
        m.dedup();
        if m.len() < 2 {
            return;
        }
        let akey = alpha.map(|a| (a * 100.0).round() as i32).unwrap_or(-1);
        if hybrid_seen.insert((m.clone(), akey)) {
            hybrid_bases.push((label.to_string(), m, alpha));
        }
    };
    add_hybrid_base("all", (0..n).collect(), None);
    if max_br > 0.0 && min_br > 0.0 && max_br / min_br > 1.02 {
        add_hybrid_base("weighted_all5_a2", (0..n).collect(), Some(2.0));
        add_hybrid_base("weighted_all5_a4", (0..n).collect(), Some(4.0));
    }
    if n >= 3 {
        add_hybrid_base("top3", top_bitrate_indices(&case.sources, 3), None);
    }
    add_hybrid_base("top2", top_bitrate_indices(&case.sources, 2), None);
    if case.rule_pair.len() >= 2 {
        add_hybrid_base("rule_pair", case.rule_pair.clone(), None);
    }
    for (base_label, members, alpha) in hybrid_bases {
        let refs: Vec<&Audio> = members.iter().map(|&i| &copy_clips[i]).collect();
        let weights: Vec<f32> = match alpha {
            None => vec![1.0f32; members.len()],
            Some(a) => {
                let mx = members
                    .iter()
                    .map(|&i| case.sources[i].bitrate_kbps)
                    .fold(0.0f64, f64::max)
                    .max(1e-9);
                members
                    .iter()
                    .map(|&i| {
                        (case.sources[i].bitrate_kbps / mx)
                            .clamp(1e-4, 1.0)
                            .powf(a) as f32
                    })
                    .collect()
            }
        };
        let tf = Instant::now();
        let avg = fuse_refs_weighted(&refs, Method::WaveformAvg, &weights)
            .map_err(|e| format!("{} hybrid base avg: {}", case.id, e))?;
        let spec = fuse_refs_weighted(&refs, Method::SpectralWeighted, &weights)
            .map_err(|e| format!("{} hybrid base spec: {}", case.id, e))?;
        timings.fusion_s += tf.elapsed().as_secs_f64();
        for lam in [0.25f64, 0.5, 0.75] {
            let mut samples = vec![0.0f32; avg.samples.len()];
            let l = lam as f32;
            for i in 0..samples.len() {
                samples[i] = (1.0 - l) * avg.samples[i] + l * spec.samples[i];
            }
            let fused = Audio { samples };
            let tfp = Instant::now();
            let fp = build_fingerprint(&fused, &band_map, &window, fft.as_ref());
            let mut features = Vec::with_capacity(n);
            for i in 0..n {
                features.push(CandFeature {
                    source: i,
                    coarse_lsd_db: r6(coarse_lsd(&fp, &fps[i])),
                    high_coarse_lsd_db: r6(coarse_lsd_range(
                        &fp,
                        &fps[i],
                        band_map.high_start,
                        FP_BANDS,
                    )),
                    low_coarse_lsd_db: r6(coarse_lsd_range(
                        &fp,
                        &fps[i],
                        0,
                        band_map.low_end,
                    )),
                    hf_share_db: r6(fp.hf_share_db),
                    gain_snr_db: r6(gain_snr_db(&copy_clips[i], &fused)),
                });
            }
            timings.candidate_features_s += tfp.elapsed().as_secs_f64();
            let actual = if eval {
                let te = Instant::now();
                let m = evaluate(ref_clip.as_ref().unwrap(), &fused, None)
                    .map_err(|e| format!("{} hybrid eval: {}", case.id, e))?;
                timings.eval_s += te.elapsed().as_secs_f64();
                Some(ActualMetrics::from_eval(&m))
            } else {
                None
            };
            let mstr = members
                .iter()
                .map(|i| i.to_string())
                .collect::<Vec<_>>()
                .join("+");
            let pct = (lam * 100.0).round() as i32;
            candidates.push(CandidateRow {
                id: format!("hybrid{}:{}:avg+spec", pct, mstr),
                subset: format!("hybrid_{}", base_label),
                members: members.clone(),
                member_labels: members
                    .iter()
                    .map(|&i| case.sources[i].label.clone())
                    .collect(),
                method: format!("hybrid-{}", pct),
                bitrate_alpha: alpha,
                hybrid_lambda: Some(lam),
                features,
                loo_lsd_by_source: Vec::new(),
                loo_snr_by_source: Vec::new(),
                actual,
            });
        }
    }

    // Leave-one-source-out validation over the provided encodings. For each
    // held-out source, a candidate is scored against a blend made without that
    // source. Blends for the all-source candidates need smaller (n-1)-source
    // fusions; those are cached here by (members, base method, alpha).
    let t_loo = Instant::now();
    let key_of = |members: &[usize], method: &str, alpha: Option<f64>| -> (Vec<usize>, String, i32) {
        let mut m = members.to_vec();
        m.sort_unstable();
        m.dedup();
        (
            m,
            method.to_string(),
            alpha.map(|a| (a * 100.0).round() as i32).unwrap_or(-1),
        )
    };
    let mut base_features: HashMap<(Vec<usize>, String, i32), Vec<(f64, f64)>> = HashMap::new();
    for cand in &candidates {
        if cand.hybrid_lambda.is_some() {
            continue;
        }
        let v: Vec<(f64, f64)> = cand
            .features
            .iter()
            .map(|f| (f.coarse_lsd_db, f.gain_snr_db))
            .collect();
        base_features.insert(key_of(&cand.members, &cand.method, cand.bitrate_alpha), v);
    }
    let mut needed_quad_keys: HashSet<(Vec<usize>, String, i32)> = HashSet::new();
    for cand in &candidates {
        if cand.members.len() != n {
            continue;
        }
        for &held in &cand.members {
            let rest: Vec<usize> = cand.members.iter().copied().filter(|x| *x != held).collect();
            if cand.hybrid_lambda.is_some() {
                needed_quad_keys.insert(key_of(&rest, "waveform-avg", cand.bitrate_alpha));
                needed_quad_keys.insert(key_of(&rest, "spectral-weighted", cand.bitrate_alpha));
            } else {
                needed_quad_keys.insert(key_of(&rest, &cand.method, cand.bitrate_alpha));
            }
        }
    }
    let mut quad_keys: Vec<_> = needed_quad_keys.into_iter().collect();
    quad_keys.sort();
    for (members, method_name, akey) in quad_keys {
        if base_features.contains_key(&(members.clone(), method_name.clone(), akey)) {
            continue;
        }
        let method = Method::parse(&method_name)
            .ok_or_else(|| format!("{} LOO unknown method {}", case.id, method_name))?;
        let refs: Vec<&Audio> = members.iter().map(|&i| &copy_clips[i]).collect();
        let alpha = if akey < 0 { None } else { Some(akey as f64 / 100.0) };
        let mx = members
            .iter()
            .map(|&i| case.sources[i].bitrate_kbps)
            .fold(0.0f64, f64::max)
            .max(1e-9);
        let weights: Vec<f32> = match alpha {
            None => vec![1.0f32; members.len()],
            Some(a) => members
                .iter()
                .map(|&i| {
                    (case.sources[i].bitrate_kbps / mx)
                        .clamp(1e-4, 1.0)
                        .powf(a) as f32
                })
                .collect(),
        };
        let fused = fuse_refs_weighted(&refs, method, &weights)
            .map_err(|e| format!("{} LOO fusion {}: {}", case.id, method_name, e))?;
        let fp = build_fingerprint(&fused, &band_map, &window, fft.as_ref());
        let mut feats = Vec::with_capacity(n);
        for i in 0..n {
            feats.push((
                r6(coarse_lsd(&fp, &fps[i])),
                r6(gain_snr_db(&copy_clips[i], &fused)),
            ));
        }
        base_features.insert((members, method_name, akey), feats);
    }
    for cand in &mut candidates {
        let mut loo_lsd = Vec::with_capacity(n);
        let mut loo_snr = Vec::with_capacity(n);
        let akey = cand
            .bitrate_alpha
            .map(|a| (a * 100.0).round() as i32)
            .unwrap_or(-1);
        for i in 0..n {
            if !cand.members.contains(&i) {
                let f = &cand.features[i];
                loo_lsd.push(f.coarse_lsd_db);
                loo_snr.push(f.gain_snr_db);
                continue;
            }
            let rest: Vec<usize> = cand.members.iter().copied().filter(|x| *x != i).collect();
            if rest.len() == 1 {
                let j = rest[0];
                loo_lsd.push(pair_lsd[j][i]);
                loo_snr.push(pair_snr[i][j]);
            } else if let Some(lam) = cand.hybrid_lambda {
                let avg = base_features
                    .get(&key_of(&rest, "waveform-avg", cand.bitrate_alpha))
                    .and_then(|v| v.get(i).copied());
                let spec = base_features
                    .get(&key_of(&rest, "spectral-weighted", cand.bitrate_alpha))
                    .and_then(|v| v.get(i).copied());
                match (avg, spec) {
                    (Some((al, asn)), Some((sl, ssn))) => {
                        loo_lsd.push(((1.0 - lam) * al + lam * sl).min(20.0));
                        loo_snr.push((1.0 - lam) * asn + lam * ssn);
                    }
                    _ => {
                        let f = &cand.features[i];
                        loo_lsd.push(f.coarse_lsd_db);
                        loo_snr.push(f.gain_snr_db);
                    }
                }
            } else {
                match base_features
                    .get(&key_of(&rest, &cand.method, cand.bitrate_alpha))
                    .and_then(|v| v.get(i).copied())
                {
                    Some((l, s)) => {
                        loo_lsd.push(l);
                        loo_snr.push(s);
                    }
                    None => {
                        let f = &cand.features[i];
                        loo_lsd.push(f.coarse_lsd_db);
                        loo_snr.push(f.gain_snr_db);
                    }
                }
            }
        }
        cand.loo_lsd_by_source = loo_lsd.into_iter().map(r6).collect();
        cand.loo_snr_by_source = loo_snr.into_iter().map(r6).collect();
    }
    timings.loo_s = t_loo.elapsed().as_secs_f64();

    timings.total_s = t_total.elapsed().as_secs_f64();
    Ok(SongRow {
        dataset: case.dataset.clone(),
        split: case.split.clone(),
        id: case.id.clone(),
        title: case.title.clone(),
        clip_start_s: case.clip_start_s,
        clip_seconds: (frames as f64 / SAMPLE_RATE as f64 * 1e6).round() / 1e6,
        sources: source_rows,
        source_pair_lsd: pair_lsd,
        source_pair_snr: pair_snr,
        rule_pair: case.rule_pair.clone(),
        rule_note: case.rule_note.clone(),
        bitrate_top2: top_bitrate_indices(&case.sources, 2),
        candidates,
        timings,
    })
}

// ---------------------------------------------------------------------------
// Reference-free selector
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq)]
enum ScoreMode {
    Lsd,
    Snr,
    Margin,
    RelLsd,
    MixSnrLsd,
    MixSnrMargin,
    LooLsd,
    LooSnr,
    LooMix,
    Combined,
}

impl ScoreMode {
    fn name(self) -> &'static str {
        match self {
            ScoreMode::Lsd => "lsd",
            ScoreMode::Snr => "snr",
            ScoreMode::Margin => "margin",
            ScoreMode::RelLsd => "rel_lsd",
            ScoreMode::MixSnrLsd => "mix_snr_lsd",
            ScoreMode::MixSnrMargin => "mix_snr_margin",
            ScoreMode::LooLsd => "loo_lsd",
            ScoreMode::LooSnr => "loo_snr",
            ScoreMode::LooMix => "loo_mix",
            ScoreMode::Combined => "combined",
        }
    }
}

#[derive(Clone)]
struct Config {
    alpha: f64,
    beta: f64,
    gamma: f64,
    top2: bool,
    mode: ScoreMode,
    theta: f64,
    c_snr: f64,
    c_lsd: f64,
    c_hf: f64,
    c_high: f64,
    c_loo_snr: f64,
    c_loo_lsd: f64,
}

impl Config {
    fn id(&self) -> String {
        if self.top2 {
            format!("top2_{}", self.mode.name())
        } else if self.mode == ScoreMode::Combined {
            format!(
                "a{}b{}g{}_combined_S{}_L{}_F{}_H{}_LL{}_LS{}",
                self.alpha as i32,
                self.beta as i32,
                self.gamma as i32,
                self.c_snr,
                self.c_lsd,
                self.c_hf,
                self.c_high,
                self.c_loo_lsd,
                self.c_loo_snr
            )
        } else {
            format!(
                "a{}b{}g{}_{}_{}",
                self.alpha as i32,
                self.beta as i32,
                self.gamma as i32,
                self.mode.name(),
                self.theta
            )
        }
    }
}

fn plain_config(alpha: f64, beta: f64, gamma: f64, top2: bool, mode: ScoreMode, theta: f64) -> Config {
    Config {
        alpha,
        beta,
        gamma,
        top2,
        mode,
        theta,
        c_snr: 0.0,
        c_lsd: 0.0,
        c_hf: 0.0,
        c_high: 0.0,
        c_loo_snr: 0.0,
        c_loo_lsd: 0.0,
    }
}

fn combined_config(alpha: f64, beta: f64, gamma: f64, c: [f64; 6]) -> Config {
    Config {
        alpha,
        beta,
        gamma,
        top2: false,
        mode: ScoreMode::Combined,
        theta: 0.0,
        c_snr: c[0],
        c_lsd: c[1],
        c_hf: c[2],
        c_high: c[3],
        c_loo_snr: c[4],
        c_loo_lsd: c[5],
    }
}

fn default_config() -> Config {
    // Selected on controlled dev by the tuning objective; see config_grid().
    combined_config(1.0, 1.0, 2.0, [1.5, 0.5, 1.0, 0.0, 0.5, 0.0])
}

fn config_grid() -> Vec<Config> {
    let mut out = Vec::new();
    let modes = [
        (ScoreMode::Lsd, 0.0),
        (ScoreMode::Snr, 0.0),
        (ScoreMode::Margin, 0.0),
        (ScoreMode::RelLsd, 0.0),
        (ScoreMode::MixSnrLsd, 0.25),
        (ScoreMode::MixSnrLsd, 0.5),
        (ScoreMode::MixSnrLsd, 0.75),
        (ScoreMode::MixSnrMargin, 0.25),
        (ScoreMode::MixSnrMargin, 0.5),
        (ScoreMode::MixSnrMargin, 0.75),
        (ScoreMode::LooLsd, 0.0),
        (ScoreMode::LooSnr, 0.0),
        (ScoreMode::LooMix, 0.25),
        (ScoreMode::LooMix, 0.5),
        (ScoreMode::LooMix, 0.75),
    ];
    // Coeff order: SNR, coarse LSD, HF-share boost, high-band LSD,
    // LOO SNR, LOO LSD. Terms are z-scored inside each song.
    let combined_presets: [[f64; 6]; 10] = [
        [1.0, 1.0, 0.0, 0.0, 0.0, 0.0],
        [1.0, 1.0, 1.0, 0.0, 0.0, 0.0],
        [1.5, 0.5, 1.0, 0.0, 0.5, 0.0],
        [1.5, 0.5, 1.0, 0.0, 1.0, 0.0],
        [1.5, 0.0, 1.0, 0.0, 1.0, 0.5],
        [1.5, 0.0, 1.0, 0.0, 0.5, 1.0],
        [0.0, 1.0, 1.0, 0.5, 0.0, 1.0],
        [0.0, 0.0, 1.0, 0.0, 0.5, 0.5],
        [0.0, 1.0, 2.0, 1.0, 1.0, 0.5],
        [1.0, 0.5, 1.0, 0.0, 1.0, 0.0],
    ];
    for &alpha in &[0.0f64, 1.0, 2.0, 3.0, 4.0] {
        for &beta in &[0.0f64, 1.0] {
            for &gamma in &[0.0f64, 1.0, 2.0] {
                for &(mode, theta) in &modes {
                    out.push(plain_config(alpha, beta, gamma, false, mode, theta));
                }
                for &preset in &combined_presets {
                    out.push(combined_config(alpha, beta, gamma, preset));
                }
            }
        }
    }
    for &(mode, theta) in &modes {
        out.push(plain_config(0.0, 0.0, 0.0, true, mode, theta));
    }
    out
}

fn source_weights(song: &SongRow, cfg: &Config) -> Vec<f64> {
    let n = song.sources.len();
    if n == 0 {
        return Vec::new();
    }
    if cfg.top2 {
        let mut idx: Vec<usize> = (0..n).collect();
        idx.sort_by(|&a, &b| {
            song.sources[b]
                .bitrate_kbps
                .partial_cmp(&song.sources[a].bitrate_kbps)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.cmp(&b))
        });
        let keep: HashSet<usize> = idx.into_iter().take(2).collect();
        return (0..n).map(|i| if keep.contains(&i) { 1.0 } else { 0.0 }).collect();
    }
    let max_br = song
        .sources
        .iter()
        .map(|s| s.bitrate_kbps)
        .fold(0.0f64, f64::max)
        .max(1e-9);
    let mean_base = {
        let vals: Vec<f64> = song.sources.iter().map(|s| s.base_lsd_db).collect();
        mean_opt(&vals).unwrap_or(0.0).max(1e-6)
    };
    let mut w = Vec::with_capacity(n);
    for s in &song.sources {
        let br_rel = (s.bitrate_kbps / max_br).clamp(0.01, 1.0);
        let cut_rel = (s.cutoff_hz / 20_000.0).clamp(0.05, 1.0);
        let agree = if cfg.gamma > 0.0 {
            let ratio = (s.base_lsd_db / mean_base).clamp(0.2, 3.0);
            (-cfg.gamma * (ratio - 1.0)).exp()
        } else {
            1.0
        };
        w.push(br_rel.powf(cfg.alpha) * cut_rel.powf(cfg.beta) * agree);
    }
    let sum: f64 = w.iter().sum();
    if sum <= 1e-12 {
        vec![1.0; n]
    } else {
        w.iter().map(|x| x / sum).collect()
    }
}

struct Pred {
    lsd: f64,
    snr: f64,
    margin: f64,
    rel_lsd: f64,
    hf_delta: f64,
    high_lsd: f64,
    loo_lsd: f64,
    loo_snr: f64,
}

fn predict(cand: &CandidateRow, song: &SongRow, w: &[f64]) -> Pred {
    let mut p = Pred {
        lsd: 0.0,
        snr: 0.0,
        margin: 0.0,
        rel_lsd: 0.0,
        hf_delta: 0.0,
        high_lsd: 0.0,
        loo_lsd: 0.0,
        loo_snr: 0.0,
    };
    for f in &cand.features {
        let wi = w.get(f.source).copied().unwrap_or(0.0);
        if wi <= 0.0 {
            continue;
        }
        p.lsd += wi * f.coarse_lsd_db;
        p.snr += wi * f.gain_snr_db;
        let base = song
            .sources
            .get(f.source)
            .map(|s| s.base_lsd_db)
            .unwrap_or(0.0);
        p.margin += wi * (base - f.coarse_lsd_db);
        p.rel_lsd += wi * (f.coarse_lsd_db / base.max(0.05));
        let src_hf = song
            .sources
            .get(f.source)
            .map(|s| s.hf_share_db)
            .unwrap_or(0.0);
        p.hf_delta += wi * (f.hf_share_db - src_hf);
        p.high_lsd += wi * f.high_coarse_lsd_db;
        let loo_l = cand
            .loo_lsd_by_source
            .get(f.source)
            .copied()
            .unwrap_or(f.coarse_lsd_db);
        let loo_s = cand
            .loo_snr_by_source
            .get(f.source)
            .copied()
            .unwrap_or(f.gain_snr_db);
        p.loo_lsd += wi * loo_l;
        p.loo_snr += wi * loo_s;
    }
    p
}

fn select_index(song: &SongRow, cfg: &Config) -> Option<usize> {
    if song.candidates.is_empty() {
        return None;
    }
    let w = source_weights(song, cfg);
    let preds: Vec<Pred> = song
        .candidates
        .iter()
        .map(|c| predict(c, song, &w))
        .collect();
    let lsd: Vec<f64> = preds.iter().map(|p| p.lsd).collect();
    let snr: Vec<f64> = preds.iter().map(|p| p.snr).collect();
    let margin: Vec<f64> = preds.iter().map(|p| p.margin).collect();
    let rel: Vec<f64> = preds.iter().map(|p| p.rel_lsd).collect();
    let hf: Vec<f64> = preds.iter().map(|p| p.hf_delta).collect();
    let high: Vec<f64> = preds.iter().map(|p| p.high_lsd).collect();
    let loo_l: Vec<f64> = preds.iter().map(|p| p.loo_lsd).collect();
    let loo_s: Vec<f64> = preds.iter().map(|p| p.loo_snr).collect();
    let (lsd_m, lsd_s) = mean_std(&lsd);
    let (snr_m, snr_s) = mean_std(&snr);
    let (mar_m, mar_s) = mean_std(&margin);
    let (rel_m, rel_s) = mean_std(&rel);
    let (hf_m, hf_s) = mean_std(&hf);
    let (hi_m, hi_s) = mean_std(&high);
    let (ll_m, ll_s) = mean_std(&loo_l);
    let (ls_m, ls_s) = mean_std(&loo_s);
    let z = |v: f64, m: f64, s: f64| if s > 1e-12 { (v - m) / s } else { 0.0 };
    let mut best = 0usize;
    let mut best_score = f64::NEG_INFINITY;
    for (i, p) in preds.iter().enumerate() {
        let z_snr = z(p.snr, snr_m, snr_s);
        let z_lsd = z(p.lsd, lsd_m, lsd_s);
        let z_margin = z(p.margin, mar_m, mar_s);
        let z_rel = z(p.rel_lsd, rel_m, rel_s);
        let z_hf = z(p.hf_delta, hf_m, hf_s);
        let z_high = z(p.high_lsd, hi_m, hi_s);
        let z_loo_lsd = z(p.loo_lsd, ll_m, ll_s);
        let z_loo_snr = z(p.loo_snr, ls_m, ls_s);
        let s = match cfg.mode {
            ScoreMode::Lsd => -z_lsd,
            ScoreMode::Snr => z_snr,
            ScoreMode::Margin => z_margin,
            ScoreMode::RelLsd => -z_rel,
            ScoreMode::MixSnrLsd => cfg.theta * z_snr - (1.0 - cfg.theta) * z_lsd,
            ScoreMode::MixSnrMargin => {
                cfg.theta * z_snr + (1.0 - cfg.theta) * z_margin
            }
            ScoreMode::LooLsd => -z_loo_lsd,
            ScoreMode::LooSnr => z_loo_snr,
            ScoreMode::LooMix => {
                cfg.theta * z_loo_snr - (1.0 - cfg.theta) * z_loo_lsd
            }
            ScoreMode::Combined => {
                cfg.c_snr * z_snr - cfg.c_lsd * z_lsd
                    + cfg.c_hf * z_hf
                    - cfg.c_high * z_high
                    + cfg.c_loo_snr * z_loo_snr
                    - cfg.c_loo_lsd * z_loo_lsd
            }
        };
        if s > best_score + 1e-9 {
            best_score = s;
            best = i;
        }
    }
    Some(best)
}

fn actual_q_vec(song: &SongRow) -> Vec<Option<f64>> {
    let snrs: Vec<f64> = song
        .candidates
        .iter()
        .filter_map(|c| c.actual.as_ref().map(|a| a.snr_db))
        .collect();
    let lsds: Vec<f64> = song
        .candidates
        .iter()
        .filter_map(|c| c.actual.as_ref().map(|a| a.lsd_ew20_db))
        .collect();
    if snrs.len() < 2 {
        return vec![None; song.candidates.len()];
    }
    let (sm, ss) = mean_std(&snrs);
    let (lm, ls) = mean_std(&lsds);
    song.candidates
        .iter()
        .map(|c| {
            c.actual.as_ref().map(|a| {
                let zs = if ss > 1e-12 { (a.snr_db - sm) / ss } else { 0.0 };
                let zl = if ls > 1e-12 { (a.lsd_ew20_db - lm) / ls } else { 0.0 };
                // EW-LSD gets twice the weight of SNR. It is the main tone-error
                // target, and earlier listening tests favored spectral blends.
                zs - 2.0 * zl
            })
        })
        .collect()
}

fn group_keys(song: &SongRow) -> Vec<String> {
    if song.dataset == "real" {
        vec!["real".to_string()]
    } else {
        vec![
            song.dataset.clone(),
            song.split.clone(),
            format!("{}_{}", song.dataset, song.split),
        ]
    }
}

#[derive(Clone, Default)]
struct Agg {
    n: usize,
    snr: f64,
    lsd: f64,
    q: f64,
}

impl Agg {
    fn add(&mut self, a: &ActualMetrics, q: f64) {
        self.n += 1;
        self.snr += a.snr_db;
        self.lsd += a.lsd_ew20_db;
        self.q += q;
    }
    fn value(&self) -> Value {
        if self.n == 0 {
            return Value::Null;
        }
        json!({
            "n": self.n,
            "snr_db": r6(self.snr / self.n as f64),
            "lsd_ew20_db": r6(self.lsd / self.n as f64),
            "actual_q": r6(self.q / self.n as f64),
        })
    }
}

fn aggregate_config(
    rows: &[SongRow],
    q_vecs: &[Vec<Option<f64>>],
    cfg: &Config,
    want_groups: &[&str],
) -> BTreeMap<String, Agg> {
    let mut out: BTreeMap<String, Agg> = BTreeMap::new();
    for (si, song) in rows.iter().enumerate() {
        if want_groups.is_empty() {
            // no filter
        }
        let Some(ci) = select_index(song, cfg) else {
            continue;
        };
        let Some(a) = song.candidates[ci].actual.as_ref() else {
            continue;
        };
        let Some(Some(q)) = q_vecs.get(si).and_then(|v| v.get(ci)).copied() else {
            continue;
        };
        for k in group_keys(song) {
            if want_groups.is_empty() || want_groups.iter().any(|w| *w == k) {
                out.entry(k).or_default().add(a, q);
            }
        }
    }
    out
}

fn sort_members(v: &[usize]) -> Vec<usize> {
    let mut x = v.to_vec();
    x.sort_unstable();
    x.dedup();
    x
}

fn find_candidate<'a>(
    song: &'a SongRow,
    members: &[usize],
    method: &str,
) -> Option<&'a CandidateRow> {
    let target = sort_members(members);
    song.candidates
        .iter()
        .find(|c| c.method == method && sort_members(&c.members) == target)
}

fn summary_for_group(
    rows: &[&SongRow],
    cfg: &Config,
    group_name: &str,
) -> Value {
    let mut n = 0usize;
    let mut sel_snr = 0.0;
    let mut sel_lsd = 0.0;
    let mut sel_q = 0.0;
    let mut sel_counts: BTreeMap<String, usize> = BTreeMap::new();
    let base_names = [
        "rule_spec",
        "rule_avg",
        "all_spec",
        "all_avg",
        "top2_spec",
        "top2_avg",
        "oracle_snr",
        "oracle_lsd",
        "oracle_q",
        "best_single_snr",
        "best_single_lsd",
    ];
    let mut base_sums: HashMap<&str, (usize, f64, f64, f64)> = HashMap::new();
    for name in base_names.iter() {
        base_sums.insert(*name, (0, 0.0, 0.0, 0.0));
    }
    let mut wins_snr_rule = 0usize;
    let mut wins_lsd_rule = 0usize;
    let mut wins_both_rule = 0usize;
    let mut wins_snr_all = 0usize;
    let mut wins_lsd_all = 0usize;
    let mut wins_both_all = 0usize;
    let mut wins_snr_top2 = 0usize;
    let mut wins_lsd_top2 = 0usize;

    let add_base = |map: &mut HashMap<&str, (usize, f64, f64, f64)>,
                        name: &'static str,
                        a: &ActualMetrics,
                        q: f64| {
        let e = map.entry(name).or_insert((0, 0.0, 0.0, 0.0));
        e.0 += 1;
        e.1 += a.snr_db;
        e.2 += a.lsd_ew20_db;
        e.3 += q;
    };

    for song in rows {
        let Some(ci) = select_index(song, cfg) else {
            continue;
        };
        let cand = &song.candidates[ci];
        let Some(a) = cand.actual.as_ref() else {
            continue;
        };
        let qv = actual_q_vec(song);
        let sel_qi = qv.get(ci).and_then(|x| *x).unwrap_or(0.0);
        n += 1;
        sel_snr += a.snr_db;
        sel_lsd += a.lsd_ew20_db;
        sel_q += sel_qi;
        *sel_counts
            .entry(format!(
                "{} [{}] {}",
                cand.method,
                cand.member_labels.join("+"),
                cand.subset
            ))
            .or_insert(0) += 1;

        let rule_spec = find_candidate(song, &song.rule_pair, "spectral-weighted");
        let rule_avg = find_candidate(song, &song.rule_pair, "waveform-avg");
        let all_members: Vec<usize> = (0..song.sources.len()).collect();
        let all_spec = find_candidate(song, &all_members, "spectral-weighted");
        let all_avg = find_candidate(song, &all_members, "waveform-avg");
        let top2_spec = find_candidate(song, &song.bitrate_top2, "spectral-weighted");
        let top2_avg = find_candidate(song, &song.bitrate_top2, "waveform-avg");

        let named: [(&'static str, Option<&CandidateRow>); 6] = [
            ("rule_spec", rule_spec),
            ("rule_avg", rule_avg),
            ("all_spec", all_spec),
            ("all_avg", all_avg),
            ("top2_spec", top2_spec),
            ("top2_avg", top2_avg),
        ];
        for (name, oc) in named {
            if let Some(c) = oc {
                if let Some(ba) = c.actual.as_ref() {
                    let idx = song
                        .candidates
                        .iter()
                        .position(|x| std::ptr::eq(x, c))
                        .unwrap_or(0);
                    let bq = qv.get(idx).and_then(|x| *x).unwrap_or(0.0);
                    add_base(&mut base_sums, name, ba, bq);
                    if name == "rule_spec" {
                        if a.snr_db > ba.snr_db + 1e-9 {
                            wins_snr_rule += 1;
                        }
                        if a.lsd_ew20_db < ba.lsd_ew20_db - 1e-9 {
                            wins_lsd_rule += 1;
                        }
                        if a.snr_db > ba.snr_db + 1e-9 && a.lsd_ew20_db < ba.lsd_ew20_db - 1e-9 {
                            wins_both_rule += 1;
                        }
                    }
                    if name == "all_spec" {
                        if a.snr_db > ba.snr_db + 1e-9 {
                            wins_snr_all += 1;
                        }
                        if a.lsd_ew20_db < ba.lsd_ew20_db - 1e-9 {
                            wins_lsd_all += 1;
                        }
                        if a.snr_db > ba.snr_db + 1e-9 && a.lsd_ew20_db < ba.lsd_ew20_db - 1e-9 {
                            wins_both_all += 1;
                        }
                    }
                    if name == "top2_spec" {
                        if a.snr_db > ba.snr_db + 1e-9 {
                            wins_snr_top2 += 1;
                        }
                        if a.lsd_ew20_db < ba.lsd_ew20_db - 1e-9 {
                            wins_lsd_top2 += 1;
                        }
                    }
                }
            }
        }

        // Best single source baseline.
        let src_with_actual: Vec<(usize, &ActualMetrics)> = song
            .sources
            .iter()
            .filter_map(|s| s.actual.as_ref().map(|a| (s.index, a)))
            .collect();
        if let Some((_, a_best)) = src_with_actual
            .iter()
            .max_by(|x, y| x.1.snr_db.partial_cmp(&y.1.snr_db).unwrap_or(std::cmp::Ordering::Equal))
        {
            add_base(&mut base_sums, "best_single_snr", a_best, 0.0);
        }
        if let Some((_, a_best)) = src_with_actual
            .iter()
            .min_by(|x, y| x.1.lsd_ew20_db.partial_cmp(&y.1.lsd_ew20_db).unwrap_or(std::cmp::Ordering::Equal))
        {
            add_base(&mut base_sums, "best_single_lsd", a_best, 0.0);
        }

        // Candidate oracles.
        let mut best_snr: Option<&ActualMetrics> = None;
        let mut best_lsd: Option<&ActualMetrics> = None;
        let mut best_q: Option<(&ActualMetrics, f64)> = None;
        for (i, c) in song.candidates.iter().enumerate() {
            let Some(ca) = c.actual.as_ref() else { continue };
            if best_snr.map(|b| ca.snr_db > b.snr_db).unwrap_or(true) {
                best_snr = Some(ca);
            }
            if best_lsd.map(|b| ca.lsd_ew20_db < b.lsd_ew20_db).unwrap_or(true) {
                best_lsd = Some(ca);
            }
            let cq = qv.get(i).and_then(|x| *x).unwrap_or(f64::NEG_INFINITY);
            if best_q.map(|b| cq > b.1).unwrap_or(true) {
                best_q = Some((ca, cq));
            }
        }
        if let Some(b) = best_snr {
            add_base(&mut base_sums, "oracle_snr", b, 0.0);
        }
        if let Some(b) = best_lsd {
            add_base(&mut base_sums, "oracle_lsd", b, 0.0);
        }
        if let Some((b, bq)) = best_q {
            add_base(&mut base_sums, "oracle_q", b, bq);
        }
    }
    if n == 0 {
        return Value::Null;
    }
    let mut baselines = serde_json::Map::new();
    for (name, (cnt, snr, lsd, q)) in &base_sums {
        if *cnt == 0 {
            continue;
        }
        let mut obj = json!({
            "n": cnt,
            "snr_db": r6(snr / *cnt as f64),
            "lsd_ew20_db": r6(lsd / *cnt as f64),
        });
        if *name == "oracle_q" || *name == "rule_spec" {
            obj["actual_q"] = json!(r6(q / *cnt as f64));
        }
        baselines.insert((*name).to_string(), obj);
    }
    let rule_snr = base_sums
        .get("rule_spec")
        .map(|x| x.1 / x.0.max(1) as f64)
        .unwrap_or(0.0);
    let rule_lsd = base_sums
        .get("rule_spec")
        .map(|x| x.2 / x.0.max(1) as f64)
        .unwrap_or(0.0);
    let all_snr = base_sums
        .get("all_spec")
        .map(|x| x.1 / x.0.max(1) as f64)
        .unwrap_or(0.0);
    let all_lsd = base_sums
        .get("all_spec")
        .map(|x| x.2 / x.0.max(1) as f64)
        .unwrap_or(0.0);
    json!({
        "group": group_name,
        "n": n,
        "selected": {
            "snr_db": r6(sel_snr / n as f64),
            "lsd_ew20_db": r6(sel_lsd / n as f64),
            "actual_q": r6(sel_q / n as f64),
            "wins_snr_vs_rule": wins_snr_rule,
            "wins_lsd_vs_rule": wins_lsd_rule,
            "wins_both_vs_rule": wins_both_rule,
            "wins_snr_vs_all": wins_snr_all,
            "wins_lsd_vs_all": wins_lsd_all,
            "wins_both_vs_all": wins_both_all,
            "wins_snr_vs_top2": wins_snr_top2,
            "wins_lsd_vs_top2": wins_lsd_top2,
        },
        "delta_vs_rule_spec": {
            "snr_db": r6(sel_snr / n as f64 - rule_snr),
            "lsd_ew20_db": r6(sel_lsd / n as f64 - rule_lsd),
        },
        "delta_vs_all_spec": {
            "snr_db": r6(sel_snr / n as f64 - all_snr),
            "lsd_ew20_db": r6(sel_lsd / n as f64 - all_lsd),
        },
        "selected_counts": sel_counts,
        "baselines": baselines,
    })
}

// ---------------------------------------------------------------------------
// Write the selected blend as a FLAC
// ---------------------------------------------------------------------------

fn write_selected_flac(
    case: &SongCase,
    _row: &SongRow,
    cand: &CandidateRow,
    out_dir: &Path,
) -> Result<Value, String> {
    let t0 = Instant::now();
    let mut audios = Vec::with_capacity(cand.members.len());
    for &i in &cand.members {
        audios.push(
            decode(&case.sources[i].path, None)
                .map_err(|e| format!("{} {}: {}", case.id, case.sources[i].label, e))?,
        );
    }
    let decoded = t0.elapsed().as_secs_f64();
    let t_align = Instant::now();
    let aligned = align_sources(&audios).map_err(|e| format!("{} align: {}", case.id, e))?;
    let align_s = t_align.elapsed().as_secs_f64();
    let refs: Vec<&Audio> = aligned.sources.iter().collect();
    let weights: Vec<f32> = match cand.bitrate_alpha {
        None => vec![1.0; refs.len()],
        Some(alpha) => {
            let max_br = cand
                .members
                .iter()
                .map(|&i| case.sources[i].bitrate_kbps)
                .fold(0.0f64, f64::max)
                .max(1e-9);
            cand.members
                .iter()
                .map(|&i| {
                    (case.sources[i].bitrate_kbps / max_br)
                        .clamp(1e-4, 1.0)
                        .powf(alpha) as f32
                })
                .collect()
        }
    };
    let t_fuse = Instant::now();
    let fused = if let Some(lam) = cand.hybrid_lambda {
        let avg = fuse_refs_weighted(&refs, Method::WaveformAvg, &weights)
            .map_err(|e| format!("{} fusion avg: {}", case.id, e))?;
        let spec = fuse_refs_weighted(&refs, Method::SpectralWeighted, &weights)
            .map_err(|e| format!("{} fusion spec: {}", case.id, e))?;
        let mut samples = vec![0.0f32; avg.samples.len()];
        let l = lam as f32;
        for i in 0..samples.len() {
            samples[i] = (1.0 - l) * avg.samples[i] + l * spec.samples[i];
        }
        Audio { samples }
    } else {
        let method = Method::parse(&cand.method)
            .ok_or_else(|| format!("unknown method {}", cand.method))?;
        fuse_refs_weighted(&refs, method, &weights)
            .map_err(|e| format!("{} fusion: {}", case.id, e))?
    };
    let fusion_s = t_fuse.elapsed().as_secs_f64();
    let t_write = Instant::now();
    fs::create_dir_all(out_dir)
        .map_err(|e| format!("mkdir {}: {}", out_dir.display(), e))?;
    let stem = format!("{}.selected.{}", case.id, cand.method);
    let wav_path = out_dir.join(format!("{}.wav", stem));
    let flac_path = out_dir.join(format!("{}.flac", stem));
    write_wav_f32(&wav_path, &fused)?;
    encode_flac(&wav_path, &flac_path)?;
    let _ = fs::remove_file(&wav_path);
    let write_s = t_write.elapsed().as_secs_f64();
    let total_s = t0.elapsed().as_secs_f64();
    Ok(json!({
        "song": case.id,
        "selected_id": cand.id,
        "members": cand.member_labels,
        "method": cand.method,
        "output": flac_path.display().to_string(),
        "decode_s": r6(decoded),
        "align_s": r6(align_s),
        "fusion_s": r6(fusion_s),
        "flac_write_s": r6(write_s),
        "total_s": r6(total_s),
    }))
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------

pub fn run_refblend(args: &[String]) -> Result<(), String> {
    let mut real_root = PathBuf::from(REAL_ROOT);
    let mut datasets: Vec<String> = vec![
        "controlled128".to_string(),
        "controlled_mixed".to_string(),
        "real".to_string(),
    ];
    let mut split_filter = "all".to_string();
    let mut controlled_seconds = 20.0f64;
    let mut real_seconds = 30.0f64;
    let mut real_start = 30.0f64;
    let mut threads = 8usize;
    let mut out_path = PathBuf::from(OUT_PATH);
    let mut only: Option<String> = None;
    let mut write_dir: Option<PathBuf> = None;
    let mut eval = true;
    let mut include_songs = true;
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let next = |i: &mut usize, flag: &str| -> Result<String, String> {
            *i += 1;
            args.get(*i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--real-root" {
            real_root = PathBuf::from(next(&mut i, "--real-root")?);
        } else if let Some(v) = a.strip_prefix("--real-root=") {
            real_root = PathBuf::from(v);
        } else if a == "--datasets" {
            datasets = next(&mut i, "--datasets")?
                .split(',')
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .collect();
        } else if let Some(v) = a.strip_prefix("--datasets=") {
            datasets = v
                .split(',')
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .collect();
        } else if a == "--split" {
            split_filter = next(&mut i, "--split")?;
        } else if let Some(v) = a.strip_prefix("--split=") {
            split_filter = v.to_string();
        } else if a == "--seconds" {
            controlled_seconds = next(&mut i, "--seconds")?
                .parse()
                .map_err(|_| "bad --seconds".to_string())?;
        } else if let Some(v) = a.strip_prefix("--seconds=") {
            controlled_seconds = v.parse().map_err(|_| "bad --seconds".to_string())?;
        } else if a == "--real-seconds" {
            real_seconds = next(&mut i, "--real-seconds")?
                .parse()
                .map_err(|_| "bad --real-seconds".to_string())?;
        } else if a == "--real-start" {
            real_start = next(&mut i, "--real-start")?
                .parse()
                .map_err(|_| "bad --real-start".to_string())?;
        } else if a == "--threads" {
            threads = next(&mut i, "--threads")?
                .parse()
                .map_err(|_| "bad --threads".to_string())?;
        } else if a == "--out" {
            out_path = PathBuf::from(next(&mut i, "--out")?);
        } else if a == "--only" {
            only = Some(next(&mut i, "--only")?);
        } else if a == "--write-dir" {
            write_dir = Some(PathBuf::from(next(&mut i, "--write-dir")?));
        } else if a == "--no-eval" {
            eval = false;
        } else if a == "--no-songs" {
            include_songs = false;
        } else if a == "-h" || a == "--help" {
            println!("refblend [--datasets LIST] [--split all|dev|test] [--seconds N] [--real-seconds N] [--real-start N] [--threads N] [--out FILE] [--real-root DIR] [--only ID] [--write-dir DIR] [--no-eval] [--no-songs]");
            return Ok(());
        } else {
            return Err(format!("unknown refblend option '{}'", a));
        }
        i += 1;
    }
    if datasets.is_empty() {
        return Err("refblend needs at least one dataset".into());
    }
    let profiles = load_profiles()?;
    let mut cases: Vec<SongCase> = Vec::new();
    for d in &datasets {
        match d.as_str() {
            "real" => {
                let c = load_real_cases(
                    &real_root,
                    real_start,
                    real_seconds,
                    only.as_deref(),
                    &profiles,
                )?;
                cases.extend(c);
            }
            "controlled128" | "controlled_mixed" => {
                let c = load_controlled_cases(
                    d,
                    controlled_seconds,
                    &split_filter,
                    only.as_deref(),
                    &profiles,
                )?;
                cases.extend(c);
            }
            other => return Err(format!("unknown dataset '{}'", other)),
        }
    }
    if cases.is_empty() {
        return Err("refblend found no matching songs".into());
    }
    let t_all = Instant::now();
    println!(
        "refblend: {} songs, datasets={:?}, eval={}, {} threads",
        cases.len(),
        datasets,
        eval,
        threads
    );
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads.max(1))
        .build()
        .map_err(|e| e.to_string())?;
    let results: Vec<Result<SongRow, String>> = pool.install(|| {
        cases
            .par_iter()
            .map(|case| {
                let r = run_song(case, eval);
                match &r {
                    Ok(row) => println!(
                        "  done {} [{} {}] {:.2}s ({} candidates)",
                        row.id,
                        row.dataset,
                        row.split,
                        row.timings.total_s,
                        row.candidates.len()
                    ),
                    Err(e) => eprintln!("  ERROR {}: {}", case.id, e),
                }
                r
            })
            .collect()
    });
    let mut rows = Vec::new();
    let mut errors = Vec::new();
    let mut write_docs = Vec::new();
    let mut config_for_write = default_config();
    let mut chosen_config = default_config();
    let mut chosen_id = chosen_config.id();
    let mut chosen_summary = serde_json::Map::new();
    let mut selector_table: Vec<Value> = Vec::new();
    let mut top_dev: Vec<Value> = Vec::new();
    let mut tuning_meta = Value::Null;

    for (case, res) in cases.iter().zip(results.into_iter()) {
        match res {
            Ok(row) => rows.push((case.clone(), row)),
            Err(e) => errors.push(json!({"song": case.id, "dataset": case.dataset, "error": e})),
        }
    }

    if eval && !rows.is_empty() {
        let songs: Vec<SongRow> = rows.iter().map(|(_, r)| r.clone()).collect();
        let q_vecs: Vec<Vec<Option<f64>>> = songs.iter().map(actual_q_vec).collect();
        let configs = config_grid();
        let mut evals: Vec<(Config, BTreeMap<String, Agg>)> = Vec::with_capacity(configs.len());
        for cfg in configs {
            let agg = aggregate_config(&songs, &q_vecs, &cfg, &[]);
            evals.push((cfg, agg));
        }
        // Compact table for every config.
        for (cfg, agg) in &evals {
            let mut obj = serde_json::Map::new();
            obj.insert("config".into(), json!(cfg.id()));
            obj.insert(
                "alpha".into(),
                json!(if cfg.top2 { Value::Null } else { json!(cfg.alpha) }),
            );
            obj.insert("beta".into(), json!(cfg.beta));
            obj.insert("gamma".into(), json!(cfg.gamma));
            obj.insert("top2".into(), json!(cfg.top2));
            obj.insert("mode".into(), json!(cfg.mode.name()));
            obj.insert("theta".into(), json!(cfg.theta));
            if cfg.mode == ScoreMode::Combined {
                obj.insert(
                    "combined".into(),
                    json!({
                        "snr": cfg.c_snr,
                        "lsd": cfg.c_lsd,
                        "hf": cfg.c_hf,
                        "high_lsd": cfg.c_high,
                        "loo_snr": cfg.c_loo_snr,
                        "loo_lsd": cfg.c_loo_lsd,
                    }),
                );
            }
            for key in ["dev", "test", "real"] {
                if let Some(a) = agg.get(key) {
                    obj.insert(key.into(), a.value());
                }
            }
            selector_table.push(Value::Object(obj));
        }
        // Tune on dev; fall back to default when no dev rows exist.
        let mut best_dev: Option<(&Config, &BTreeMap<String, Agg>, f64)> = None;
        for (cfg, agg) in &evals {
            if let Some(a) = agg.get("dev") {
                if a.n > 0 {
                    let q = a.q / a.n as f64;
                    if best_dev.map(|b| q > b.2 + 1e-12).unwrap_or(true) {
                        best_dev = Some((cfg, agg, q));
                    }
                }
            }
        }
        let (cfg, agg): (Config, BTreeMap<String, Agg>) = if let Some((c, a, _)) = best_dev {
            (c.clone(), BTreeMap::clone(a))
        } else {
            let c = default_config();
            let a: BTreeMap<String, Agg> = evals
                .iter()
                .find(|(x, _)| x.id() == c.id())
                .map(|(_, x)| BTreeMap::clone(x))
                .unwrap_or_else(BTreeMap::new);
            (c, a)
        };
        chosen_id = cfg.id();
        chosen_config = cfg.clone();
        config_for_write = cfg.clone();
        // Top dev configs, sorted by dev actual_q then dev SNR.
        let mut dev_list: Vec<(&Config, &BTreeMap<String, Agg>)> = evals
            .iter()
            .filter(|(_, a)| a.get("dev").map(|x| x.n > 0).unwrap_or(false))
            .map(|(c, a)| (c, a))
            .collect();
        dev_list.sort_by(|a, b| {
            let qa = a.1.get("dev").map(|x| x.q / x.n as f64).unwrap_or(f64::MIN);
            let qb = b.1.get("dev").map(|x| x.q / x.n as f64).unwrap_or(f64::MIN);
            qb.partial_cmp(&qa).unwrap_or(std::cmp::Ordering::Equal)
        });
        for (c, a) in dev_list.iter().take(15) {
            let mut obj = json!({"config": c.id()});
            for key in ["dev", "test", "real"] {
                if let Some(x) = a.get(key) {
                    obj[key] = x.value();
                }
            }
            top_dev.push(obj);
        }
        // Full baseline summaries for the chosen config.
        let mut keys: Vec<String> = Vec::new();
        for (_, row) in &rows {
            for k in group_keys(row) {
                if !keys.contains(&k) {
                    keys.push(k);
                }
            }
        }
        keys.sort();
        for k in keys {
            let refs: Vec<&SongRow> = rows
                .iter()
                .filter(|(_, r)| group_keys(r).iter().any(|x| *x == k))
                .map(|(_, r)| r)
                .collect();
            if refs.is_empty() {
                continue;
            }
            let s = summary_for_group(&refs, &chosen_config, &k);
            if !s.is_null() {
                chosen_summary.insert(k, s);
            }
        }
        tuning_meta = json!({
            "objective": "maximize mean actual reference quality on dev, where candidate quality = z(SNR_dB) - 2*z(EW-LSD<=20k dB) within each song's candidate pool",
            "grid_size": evals.len(),
            "chosen_config": chosen_id,
            "chosen": config_json(&chosen_config),
            "dev_best_actual_q": best_dev.map(|b| r6(b.2)),
            "note": "Dev = 15 tracks of controlled128 + 15 tracks of controlled_mixed. Test = the other 15+15 tracks. Real = six YouTube Music songs, not used for tuning.",
        });
    } else if eval {
        chosen_summary = serde_json::Map::new();
    }

    // Optional full-song output for real cases.
    if let Some(dir) = &write_dir {
        for (case, row) in &rows {
            if case.dataset != "real" {
                continue;
            }
            let ci = match select_index(row, &config_for_write) {
                Some(i) => i,
                None => continue,
            };
            let cand = &row.candidates[ci];
            match write_selected_flac(case, row, cand, dir) {
                Ok(doc) => {
                    println!(
                        "wrote {} ({:.2}s decode/align/fuse/write)",
                        doc["output"].as_str().unwrap_or(""),
                        doc["total_s"].as_f64().unwrap_or(0.0)
                    );
                    write_docs.push(doc);
                }
                Err(e) => eprintln!("write failed for {}: {}", case.id, e),
            }
        }
    }

    let total_wall = t_all.elapsed().as_secs_f64();
    let mut sum_decode = 0.0;
    let mut sum_align = 0.0;
    let mut sum_src = 0.0;
    let mut sum_loo = 0.0;
    let mut sum_fuse = 0.0;
    let mut sum_cfeat = 0.0;
    let mut sum_eval = 0.0;
    let mut sum_total = 0.0;
    for (_, r) in &rows {
        sum_decode += r.timings.decode_s;
        sum_align += r.timings.align_s;
        sum_src += r.timings.source_features_s;
        sum_loo += r.timings.loo_s;
        sum_fuse += r.timings.fusion_s;
        sum_cfeat += r.timings.candidate_features_s;
        sum_eval += r.timings.eval_s;
        sum_total += r.timings.total_s;
    }
    let songs_out: Vec<&SongRow> = rows.iter().map(|(_, r)| r).collect();
    let per_song_json: Value = if include_songs {
        serde_json::to_value(&songs_out).unwrap_or(Value::Null)
    } else {
        Value::Null
    };
    let doc = json!({
        "tool": "audio-reconstruct refblend (Rust)",
        "generated_at": now_iso(),
        "clip": {
            "real_start_s": real_start,
            "real_seconds": real_seconds,
            "controlled_seconds": controlled_seconds,
        },
        "datasets": datasets,
        "split": split_filter,
        "n_songs": rows.len(),
        "n_candidates_total": rows.iter().map(|(_, r)| r.candidates.len()).sum::<usize>(),
        "reference_free": {
            "source_features": ["file bitrate", "measured cutoff", "pairwise coarse spectral distance", "gain-matched waveform SNR"],
            "candidate_features": ["coarse spectral distance to each provided encoding", "high-band (>4 kHz) and low-band (<500 Hz) coarse LSD", "HF-share delta versus weighted sources", "gain-matched waveform SNR to each provided encoding", "leave-one-out SNR and LSD against held-out encodings"],
            "fingerprint": "2048-sample Hann STFT, 2048 hop, 32 log bands from 23.4 Hz to 20 kHz; 10*log10(power) difference weighted by band power; no reference used in selection",
            "selection": "candidate pool = all pairs, top-3 bitrate subset, all-copy subset; methods = waveform-avg, spectral-weighted, spectral-fuse; bitrate-weighted all-copy blends (alpha 1, 2, 4) for waveform-avg and spectral-weighted; hybrid mixes (1-lambda)*waveform-avg + lambda*spectral-weighted for lambda 0.25, 0.5, 0.75; combined score = z-scored weighted SNR, coarse LSD, HF-share delta, high-band LSD, leave-one-out SNR and leave-one-out LSD",
            "tuning_objective": "dev only: z(SNR_dB) - 2*z(EW-LSD<=20k dB) within each song's candidate pool",
        },
        "tuning": tuning_meta,
        "chosen_config": chosen_id,
        "chosen_summary": chosen_summary,
        "top_dev_configs": top_dev,
        "selector_table": selector_table,
        "errors": errors,
        "timings": {
            "wall_s": r6(total_wall),
            "per_song_sum_s": r6(sum_total),
            "mean_decode_s": r6(if rows.is_empty() {0.0} else {sum_decode / rows.len() as f64}),
            "mean_align_s": r6(if rows.is_empty() {0.0} else {sum_align / rows.len() as f64}),
            "mean_source_features_s": r6(if rows.is_empty() {0.0} else {sum_src / rows.len() as f64}),
            "mean_loo_s": r6(if rows.is_empty() {0.0} else {sum_loo / rows.len() as f64}),
            "mean_fusion_s": r6(if rows.is_empty() {0.0} else {sum_fuse / rows.len() as f64}),
            "mean_candidate_features_s": r6(if rows.is_empty() {0.0} else {sum_cfeat / rows.len() as f64}),
            "mean_eval_s": r6(if rows.is_empty() {0.0} else {sum_eval / rows.len() as f64}),
            "sum_decode_s": r6(sum_decode),
            "sum_align_s": r6(sum_align),
            "sum_source_features_s": r6(sum_src),
            "sum_loo_s": r6(sum_loo),
            "sum_fusion_s": r6(sum_fuse),
            "sum_candidate_features_s": r6(sum_cfeat),
            "sum_eval_s": r6(sum_eval),
        },
        "writes": write_docs,
        "per_song": per_song_json,
    });
    if let Some(parent) = out_path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    fs::write(&out_path, serde_json::to_string_pretty(&doc).unwrap() + "\n")
        .map_err(|e| format!("write {}: {}", out_path.display(), e))?;
    println!(
        "wrote {} ({} songs, {} candidates, wall {:.2}s, errors {})",
        out_path.display(),
        rows.len(),
        rows.iter().map(|(_, r)| r.candidates.len()).sum::<usize>(),
        total_wall,
        errors.len()
    );
    if !chosen_summary.is_empty() {
        println!("chosen config: {}", chosen_id);
        for (key, val) in &chosen_summary {
            if let Some(sel) = val.get("selected") {
                let d = val.get("delta_vs_rule_spec").and_then(Value::as_object);
                println!(
                    "  {} n={} SNR={} LSD={} dRuleSNR={:?} dRuleLSD={:?}",
                    key,
                    val["n"],
                    sel["snr_db"],
                    sel["lsd_ew20_db"],
                    d.and_then(|x| x.get("snr_db")),
                    d.and_then(|x| x.get("lsd_ew20_db")),
                );
            }
        }
    }
    Ok(())
}

fn config_json(cfg: &Config) -> Value {
    json!({
        "id": cfg.id(),
        "alpha": if cfg.top2 { Value::Null } else { json!(cfg.alpha) },
        "beta": cfg.beta,
        "gamma": cfg.gamma,
        "top2": cfg.top2,
        "mode": cfg.mode.name(),
        "theta": cfg.theta,
        "combined": if cfg.mode == ScoreMode::Combined {
            json!({
                "snr": cfg.c_snr,
                "lsd": cfg.c_lsd,
                "hf": cfg.c_hf,
                "high_lsd": cfg.c_high,
                "loo_snr": cfg.c_loo_snr,
                "loo_lsd": cfg.c_loo_lsd,
            })
        } else {
            Value::Null
        },
    })
}
