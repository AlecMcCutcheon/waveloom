use crate::ingest::{now_iso, probe_audio, sha256_file_pub, format_family};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::Path;

pub const PROFILES_PATH: &str = "experiments/profiles/profiles.json";
pub const DEV_PROFILES_PATH: &str = "experiments/validation/profiles_dev.json";
const METRICS_PATH: &str = "experiments/validation/results/metrics.jsonl";
const SPLITS_PATH: &str = "experiments/validation/dataset/musdb_cc30/splits.json";
const MANIFEST_PATH: &str = "experiments/validation/dataset/musdb_cc30/manifest.json";
const REAL_RESULTS_PATH: &str = "experiments/real/results.json";

#[derive(Clone, Debug, Default)]
pub struct FamilyStat {
    pub n: usize,
    pub low_band_snr_db: f64,
    pub lsd_ew20_db: f64,
    pub cutoff_hz: f64,
    pub snr_db: f64,
    pub bitrate_kbps: f64,
}

#[derive(Clone, Debug)]
pub struct CopyOption {
    pub index: usize,
    pub label: String,
    pub family: String,
    pub encoder_id: String,
    pub bitrate_kbps: f64,
    pub target_kbps: Option<u32>,
}

#[derive(Clone, Debug)]
pub struct Selection {
    pub low_index: Option<usize>,
    pub high_index: Option<usize>,
    pub low_family: Option<String>,
    pub high_family: Option<String>,
    pub rule: String,
    pub stats: BTreeMap<String, FamilyStat>,
    pub families: Vec<String>,
}

fn round4(v: f64) -> f64 {
    if v.is_finite() { (v * 10_000.0).round() / 10_000.0 } else { 0.0 }
}

fn mean(vals: &[f64]) -> Option<f64> {
    let xs: Vec<f64> = vals.iter().copied().filter(|v| v.is_finite()).collect();
    if xs.is_empty() {
        None
    } else {
        Some(xs.iter().sum::<f64>() / xs.len() as f64)
    }
}

fn entry_family_stats(entries: &[Value], target_song: Option<&str>, target_lineage: Option<&str>, matched_128: bool) -> BTreeMap<String, FamilyStat> {
    let mut groups: HashMap<String, Vec<&Value>> = HashMap::new();
    for e in entries {
        if e.get("category").and_then(Value::as_str).unwrap_or("") != "codec" {
            continue;
        }
        let source = e.get("source").and_then(Value::as_str).unwrap_or("");
        if !source.starts_with("controlled") && !source.starts_with("real") {
            continue;
        }
        if matched_128 && e.get("target_kbps").and_then(Value::as_u64) != Some(128) {
            continue;
        }
        let song = e.get("song").and_then(Value::as_str).unwrap_or("");
        let lineage = e.get("lineage").and_then(Value::as_str).unwrap_or("");
        if let Some(t) = target_song {
            if !t.is_empty() && (song == t || lineage == t) {
                continue;
            }
        }
        if let Some(t) = target_lineage {
            if !t.is_empty() && (song == t || lineage == t) {
                continue;
            }
        }
        if let Some(fam) = e.get("family").and_then(Value::as_str) {
            groups.entry(fam.to_string()).or_default().push(e);
        }
    }
    let mut out = BTreeMap::new();
    for (fam, es) in groups {
        let mut low = Vec::new();
        let mut lsd = Vec::new();
        let mut cut = Vec::new();
        let mut snr = Vec::new();
        let mut br = Vec::new();
        for e in &es {
            if let Some(bands) = e.get("bands").and_then(Value::as_array) {
                if bands.len() >= 3 {
                    let vals: Vec<f64> = bands[..3]
                        .iter()
                        .filter_map(|b| b.get("snr_db").and_then(Value::as_f64))
                        .collect();
                    if vals.len() == 3 {
                        low.push(vals.iter().sum::<f64>() / 3.0);
                    }
                }
            }
            if let Some(v) = e.get("lsd_ew20_db").and_then(Value::as_f64) { lsd.push(v); }
            if let Some(v) = e.get("cutoff_hz").and_then(Value::as_f64) { cut.push(v); }
            if let Some(v) = e.get("snr_db").and_then(Value::as_f64) { snr.push(v); }
            if let Some(v) = e.get("bitrate_kbps").and_then(Value::as_f64) { br.push(v); }
        }
        if let (Some(l), Some(ls)) = (mean(&low), mean(&lsd)) {
            out.insert(fam, FamilyStat {
                n: es.len(),
                low_band_snr_db: round4(l),
                lsd_ew20_db: round4(ls),
                cutoff_hz: round4(mean(&cut).unwrap_or(0.0)),
                snr_db: round4(mean(&snr).unwrap_or(0.0)),
                bitrate_kbps: round4(mean(&br).unwrap_or(0.0)),
            });
        }
    }
    out
}

pub fn family_stats_for_target(profiles: &Value, target_song: Option<&str>, target_lineage: Option<&str>) -> BTreeMap<String, FamilyStat> {
    let entries = profiles
        .get("all_entries")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let matched = entry_family_stats(&entries, target_song, target_lineage, true);
    if !matched.is_empty() {
        return matched;
    }
    // Fallback to aggregate map for older profile files without entries.
    let mut out = BTreeMap::new();
    if let Some(fp) = profiles.get("family_profiles_128").or_else(|| profiles.get("family_profiles")) {
        if let Some(obj) = fp.as_object() {
            for (fam, v) in obj {
                let low = v.get("low_band_snr_db").and_then(Value::as_f64).unwrap_or(0.0);
                let lsd = v.get("lsd_ew20_db_mean").and_then(Value::as_f64).unwrap_or(0.0);
                out.insert(fam.clone(), FamilyStat {
                    n: v.get("n_entries").and_then(Value::as_u64).unwrap_or(0) as usize,
                    low_band_snr_db: low,
                    lsd_ew20_db: lsd,
                    cutoff_hz: v.get("cutoff_hz_mean").and_then(Value::as_f64).unwrap_or(0.0),
                    snr_db: v.get("snr_db_mean").and_then(Value::as_f64).unwrap_or(0.0),
                    bitrate_kbps: v.get("bitrate_kbps_mean").and_then(Value::as_f64).unwrap_or(0.0),
                });
            }
        }
    }
    out
}

/// Select a low-band copy and a different high-band copy from the available
/// copies. Primary mode uses lowest EW-LSD <=20k for the high role; "cutoff"
/// mode uses the old widest-cutoff rule for comparison.
pub fn select_copies(
    profiles: &Value,
    copies: &[CopyOption],
    target_song: Option<&str>,
    target_lineage: Option<&str>,
    high_mode: &str,
) -> Selection {
    let stats = family_stats_for_target(profiles, target_song, target_lineage);
    let families: Vec<String> = {
        let mut seen = HashSet::new();
        let mut v = Vec::new();
        for c in copies {
            if seen.insert(c.family.clone()) {
                v.push(c.family.clone());
            }
        }
        v
    };
    let profiled: Vec<String> = families.iter().filter(|f| stats.contains_key(*f)).cloned().collect();
    let mut rule = String::new();
    let mut low_family = None;
    let mut high_family = None;
    if !profiled.is_empty() {
        let lf = profiled
            .iter()
            .max_by(|a, b| {
                stats[*a]
                    .low_band_snr_db
                    .partial_cmp(&stats[*b].low_band_snr_db)
                    .unwrap_or(std::cmp::Ordering::Equal)
            })
            .cloned();
        low_family = lf.clone();
        if let Some(ref lf) = lf {
            let remaining: Vec<String> = profiled.iter().filter(|f| *f != lf).cloned().collect();
            if !remaining.is_empty() {
                high_family = if high_mode == "cutoff" {
                    remaining
                        .iter()
                        .max_by(|a, b| {
                            stats[*a]
                                .cutoff_hz
                                .partial_cmp(&stats[*b].cutoff_hz)
                                .unwrap_or(std::cmp::Ordering::Equal)
                        })
                        .cloned()
                } else {
                    remaining
                        .iter()
                        .min_by(|a, b| {
                            stats[*a]
                                .lsd_ew20_db
                                .partial_cmp(&stats[*b].lsd_ew20_db)
                                .unwrap_or(std::cmp::Ordering::Equal)
                        })
                        .cloned()
                };
            }
            rule = if high_mode == "cutoff" {
                "available family with highest matched-128 low-band SNR + different available family with widest cutoff (legacy test)"
            } else {
                "available family with highest matched-128 low-band SNR + different available family with lowest matched-128 EW-LSD <=20k (tone error)"
            }
            .to_string();
        }
    }
    let pick_best = |fam: &Option<String>| -> Option<usize> {
        let fam = fam.as_ref()?;
        let mut cands: Vec<&CopyOption> = copies.iter().filter(|c| &c.family == fam).collect();
        cands.sort_by(|a, b| {
            b.bitrate_kbps
                .partial_cmp(&a.bitrate_kbps)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.index.cmp(&b.index))
        });
        cands.first().map(|c| c.index)
    };
    let low_index = pick_best(&low_family).or_else(|| copies.first().map(|c| c.index));
    let high_index = pick_best(&high_family).filter(|hi| Some(*hi) != low_index);
    Selection {
        low_index,
        high_index,
        low_family,
        high_family,
        rule: if rule.is_empty() { "single available profile family; no second family to fuse".into() } else { rule },
        stats,
        families,
    }
}

pub fn selection_json(sel: &Selection, copies: &[CopyOption]) -> Value {
    let mut fam_stats = Map::new();
    for (fam, st) in &sel.stats {
        if sel.families.contains(fam) {
            fam_stats.insert(
                fam.clone(),
                json!({
                    "n": st.n,
                    "low_band_snr_db": st.low_band_snr_db,
                    "lsd_ew20_db": st.lsd_ew20_db,
                    "cutoff_hz": st.cutoff_hz,
                    "snr_db": st.snr_db,
                    "bitrate_kbps": st.bitrate_kbps,
                }),
            );
        }
    }
    let copy_json = |idx: Option<usize>| -> Value {
        idx.and_then(|i| copies.iter().find(|c| c.index == i))
            .map(|c| json!({
                "index": c.index, "label": c.label, "family": c.family,
                "encoder_id": c.encoder_id, "bitrate_kbps": c.bitrate_kbps,
            }))
            .unwrap_or(Value::Null)
    };
    json!({
        "rule": sel.rule,
        "available_families": sel.families,
        "family_stats": fam_stats,
        "low_family": sel.low_family,
        "high_family": sel.high_family,
        "low_copy": copy_json(sel.low_index),
        "high_copy": copy_json(sel.high_index),
    })
}

fn aggregate(entries: &[Value], key: &str) -> Value {
    let mut groups: BTreeMap<String, Vec<&Value>> = BTreeMap::new();
    for e in entries {
        if let Some(k) = e.get(key).and_then(Value::as_str) {
            groups.entry(k.to_string()).or_default().push(e);
        }
    }
    let mut out = Map::new();
    for (name, es) in groups {
        let mut br = Vec::new();
        let mut snr = Vec::new();
        let mut lsd = Vec::new();
        let mut cut = Vec::new();
        let mut low = Vec::new();
        let mut mid = Vec::new();
        let mut upper = Vec::new();
        let mut presence = Vec::new();
        let mut brilliance = Vec::new();
        let mut air = Vec::new();
        let mut high = Vec::new();
        let mut songs = HashSet::new();
        for e in &es {
            if let Some(s) = e.get("song").and_then(Value::as_str) { songs.insert(s.to_string()); }
            if let Some(v) = e.get("bitrate_kbps").and_then(Value::as_f64) { br.push(v); }
            if let Some(v) = e.get("snr_db").and_then(Value::as_f64) { snr.push(v); }
            if let Some(v) = e.get("lsd_ew20_db").and_then(Value::as_f64) { lsd.push(v); }
            if let Some(v) = e.get("cutoff_hz").and_then(Value::as_f64) { cut.push(v); }
            if let Some(bands) = e.get("bands").and_then(Value::as_array) {
                let bv: Vec<f64> = bands.iter().filter_map(|b| b.get("snr_db").and_then(Value::as_f64)).collect();
                if bv.len() >= 8 {
                    low.push((bv[0] + bv[1] + bv[2]) / 3.0);
                    mid.push(bv[3]);
                    upper.push(bv[4]);
                    presence.push(bv[5]);
                    brilliance.push(bv[6]);
                    air.push(bv[7]);
                    high.push((bv[5] + bv[6] + bv[7]) / 3.0);
                }
            }
        }
        let mean_or_null = |v: Vec<f64>| mean(&v).map(round4).map(Value::from).unwrap_or(Value::Null);
        out.insert(name, json!({
            "n_entries": es.len(),
            "n_songs": songs.len(),
            "bitrate_kbps_mean": mean_or_null(br),
            "snr_db_mean": mean_or_null(snr),
            "lsd_ew20_db_mean": mean_or_null(lsd),
            "cutoff_hz_mean": mean_or_null(cut),
            "low_band_snr_db": mean_or_null(low),
            "mid_snr_db": mean_or_null(mid),
            "upper_mid_snr_db": mean_or_null(upper),
            "presence_snr_db": mean_or_null(presence),
            "brilliance_snr_db": mean_or_null(brilliance),
            "air_snr_db": mean_or_null(air),
            "high_band_snr_db": mean_or_null(high),
        }));
    }
    Value::Object(out)
}

fn controlled_entries_from_metrics(scope_tracks: Option<&HashSet<String>>) -> Result<Vec<Value>, String> {
    let text = fs::read_to_string(METRICS_PATH).map_err(|e| format!("read {}: {}", METRICS_PATH, e))?;
    let mut entries = Vec::new();
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() { continue; }
        let r: Value = serde_json::from_str(line).map_err(|e| format!("metrics json: {}", e))?;
        if r.get("anchor").and_then(Value::as_bool).unwrap_or(false) {
            continue;
        }
        let tid = r.get("track_id").and_then(Value::as_str).unwrap_or("");
        if let Some(allowed) = scope_tracks {
            if !allowed.contains(tid) { continue; }
        }
        let eid = r.get("encode_id").and_then(Value::as_str).unwrap_or("");
        let codec = r.get("codec").and_then(Value::as_str).unwrap_or("");
        let encoder = r.get("encoder").and_then(Value::as_str).unwrap_or("unknown");
        let wf = r.get("waveform").cloned().unwrap_or(Value::Null);
        let sp = r.get("spectral").cloned().unwrap_or(Value::Null);
        let bands: Vec<Value> = sp.get("bands").and_then(Value::as_array).map(|arr| {
            arr.iter().map(|b| json!({
                "name": b.get("name").cloned().unwrap_or(Value::Null),
                "low_hz": b.get("low_hz").cloned().unwrap_or(Value::Null),
                "high_hz": b.get("high_hz").cloned().unwrap_or(Value::Null),
                "snr_db": b.get("snr_db").cloned().unwrap_or(Value::Null),
                "lsd_db": b.get("lsd_db").cloned().unwrap_or(Value::Null),
                "lsd_ew_db": b.get("lsd_ew_db").cloned().unwrap_or(Value::Null),
                "bias_db": b.get("bias_db").cloned().unwrap_or(Value::Null),
            })).collect()
        }).unwrap_or_default();
        let path_rel = r.get("encoded_path").and_then(Value::as_str).unwrap_or("");
        entries.push(json!({
            "category": "codec",
            "song": tid,
            "lineage": tid,
            "label": format!("{} {}", tid, eid),
            "path": path_rel,
            "path_rel": path_rel,
            "family": codec,
            "encoder": encoder,
            "bitrate_kbps": r.get("file_bitrate_kbps").cloned().unwrap_or(Value::Null),
            "target_kbps": r.get("target_kbps").cloned().unwrap_or(Value::Null),
            "encoder_id": format!("{}|{}", codec, encoder),
            "source": "controlled_validation_lossy",
            "snr_db": wf.get("snr_gain_db").cloned().unwrap_or(Value::Null),
            "lsd_db": sp.get("lsd_legacy_allbin_db").cloned().unwrap_or(Value::Null),
            "lsd_ew20_db": sp.get("lsd_ew_20k_db").cloned().unwrap_or(Value::Null),
            "cutoff_hz": sp.get("cutoff_hz_est").cloned().unwrap_or(Value::Null),
            "bands": bands,
        }));
    }
    entries.sort_by(|a, b| {
        let key = |e: &Value| (
            e["song"].as_str().unwrap_or("").to_string(),
            e["family"].as_str().unwrap_or("").to_string(),
            e["target_kbps"].as_u64().unwrap_or(0),
            e["encoder"].as_str().unwrap_or("").to_string(),
        );
        key(a).cmp(&key(b))
    });
    Ok(entries)
}

fn real_entries_from_results() -> Vec<Value> {
    let mut entries = Vec::new();
    let text = match fs::read_to_string(REAL_RESULTS_PATH) {
        Ok(t) => t,
        Err(_) => return entries,
    };
    let doc: Value = match serde_json::from_str(&text) { Ok(v) => v, Err(_) => return entries };
    let Some(songs) = doc.get("songs").and_then(Value::as_array) else { return entries };
    for song in songs {
        let sid = song.get("song").and_then(Value::as_str).unwrap_or("");
        let Some(copies) = song.get("copies").and_then(Value::as_array) else { continue };
        for c in copies {
            let fid = c.get("format_id").and_then(Value::as_str).unwrap_or("");
            let family = c.get("family").and_then(Value::as_str).unwrap_or("");
            let codec = c.get("codec").and_then(Value::as_str).unwrap_or(family);
            let profile = c.get("profile").and_then(Value::as_str).unwrap_or("");
            let encoder = if profile.is_empty() { codec } else { profile };
            let m = c.get("metrics").cloned().unwrap_or(Value::Null);
            let path_rel = c.get("file").and_then(Value::as_str).unwrap_or("");
            entries.push(json!({
                "category": "codec",
                "song": sid,
                "lineage": sid,
                "label": format!("{} fmt{}", sid, fid),
                "path": format!("experiments/real/{}/{}", sid, path_rel),
                "path_rel": format!("experiments/real/{}/{}", sid, path_rel),
                "family": family,
                "encoder": encoder,
                "bitrate_kbps": c.get("file_bitrate_kbps").cloned().unwrap_or(Value::Null),
                "target_kbps": Value::Null,
                "encoder_id": format!("{}|{}", family, codec),
                "source": "real_platform_copy",
                "format_id": fid,
                "snr_db": m.get("snr_gain_db").cloned().unwrap_or(Value::Null),
                "lsd_db": m.get("lsd_legacy_db").cloned().unwrap_or(Value::Null),
                "lsd_ew20_db": m.get("lsd_ew20_db").cloned().unwrap_or(Value::Null),
                "cutoff_hz": m.get("cutoff_hz").cloned().unwrap_or(Value::Null),
                "bands": m.get("bands").cloned().unwrap_or(Value::Array(Vec::new())),
            }));
        }
    }
    entries.sort_by(|a, b| {
        let key = |e: &Value| (
            e["song"].as_str().unwrap_or("").to_string(),
            e["family"].as_str().unwrap_or("").to_string(),
            e["format_id"].as_str().unwrap_or("").to_string(),
        );
        key(a).cmp(&key(b))
    });
    entries
}

fn build_doc(entries: Vec<Value>, dev_entries: Option<Vec<Value>>, scope: &str, splits_dev: &[String], dev_tracks: &[String], test_tracks: &[String], lossy_variants: Vec<String>, anchor_variants: Vec<String>) -> Value {
    let entries_str = serde_json::to_string(&entries).unwrap_or_default();
    let hash = sha256_bytes(entries_str.as_bytes());
    let family_profiles = aggregate(&entries, "family");
    let encoder_profiles = aggregate(&entries, "encoder_id");
    let matched: Vec<Value> = entries
        .iter()
        .filter(|e| e.get("source").and_then(Value::as_str) == Some("controlled_validation_lossy"))
        .filter(|e| e.get("target_kbps").and_then(Value::as_u64) == Some(128))
        .cloned()
        .collect();
    let real: Vec<Value> = entries
        .iter()
        .filter(|e| e.get("source").and_then(Value::as_str) == Some("real_platform_copy"))
        .cloned()
        .collect();
    let family_profiles_128 = aggregate(&matched, "family");
    let encoder_profiles_128 = aggregate(&matched, "encoder_id");
    let real_family_profiles = aggregate(&real, "family");
    let real_songs: HashSet<String> = real
        .iter()
        .filter_map(|e| e.get("song").and_then(Value::as_str).map(str::to_string))
        .collect();

    let sort_order = |map: &Value, key: &str, desc: bool| -> Vec<String> {
        let mut items: Vec<(String, f64)> = map
            .as_object()
            .map(|o| {
                o.iter()
                    .map(|(k, v)| (k.clone(), v.get(key).and_then(Value::as_f64).unwrap_or(0.0)))
                    .collect()
            })
            .unwrap_or_default();
        items.sort_by(|a, b| {
            if desc { b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal) }
            else { a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal) }
            .then_with(|| a.0.cmp(&b.0))
        });
        items.into_iter().map(|x| x.0).collect()
    };
    let low_order = sort_order(&family_profiles_128, "low_band_snr_db", true);
    let tone_order = sort_order(&family_profiles_128, "lsd_ew20_db_mean", false);
    let bandwidth_order = sort_order(&family_profiles_128, "cutoff_hz_mean", true);
    let dev_list = if dev_entries.is_some() { dev_tracks.to_vec() } else { Vec::new() };
    json!({
        "model_version": 3,
        "schema_version": 3,
        "generated_at": now_iso(),
        "source": format!("Rust profile builder: controlled 30-track matrix + {} valid real platform songs", real_songs.len()),
        "scope": scope,
        "description": "Codec-only profiles from the controlled validation matrix plus real platform copies. AudioSR is not included.",
        "n_entries": entries.len(),
        "n_tracks": entries.iter().filter_map(|e| e.get("song").and_then(Value::as_str)).collect::<HashSet<_>>().len(),
        "entries_sha256": hash,
        "all_entries": entries,
        "family_profiles": family_profiles,
        "encoder_profiles": encoder_profiles,
        "family_profiles_128": family_profiles_128,
        "encoder_profiles_128": encoder_profiles_128,
        "real_family_profiles": real_family_profiles,
        "selection_guidance": {
            "low_band_family_order": low_order,
            "tone_error_family_order": tone_order,
            "bandwidth_family_order": bandwidth_order,
            "note": "Primary rule uses matched-128 controlled profiles: pick the available family with the highest low-band SNR, then a different available family with the lowest EW-LSD <=20k (tone error). Widest cutoff is kept for comparison only because cutoff is not a sound-quality measure.",
        },
        "dataset": {
            "manifest_sha256": sha256_file_pub(Path::new(MANIFEST_PATH)).ok(),
            "splits_sha256": sha256_file_pub(Path::new(SPLITS_PATH)).ok(),
            "dev_tracks": dev_tracks,
            "test_tracks": test_tracks,
            "dev_split_count": splits_dev.len(),
            "lossy_variants": lossy_variants,
            "anchor_variants_excluded": anchor_variants,
            "real_entries": real.len(),
            "real_songs": real_songs.len(),
        },
        "dev_tracks": dev_list,
    })
}

fn sha256_bytes(data: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    let mut h = Sha256::new();
    h.update(data);
    format!("{:x}", h.finalize())
}

pub fn run_profiles(_args: &[String]) -> Result<(), String> {
    let splits: Value = serde_json::from_str(&fs::read_to_string(SPLITS_PATH).map_err(|e| format!("read {}: {}", SPLITS_PATH, e))?)
        .map_err(|e| format!("splits json: {}", e))?;
    let dev: Vec<String> = splits.get("dev").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
    let test: Vec<String> = splits.get("test").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
    let dev_set: HashSet<String> = dev.iter().cloned().collect();
    let controlled_all = controlled_entries_from_metrics(None)?;
    let controlled_dev = controlled_entries_from_metrics(Some(&dev_set))?;
    let real_entries = real_entries_from_results();
    let mut all_entries = controlled_all.clone();
    all_entries.extend(real_entries.clone());
    let lossy_variants: Vec<String> = {
        let mut v: Vec<String> = controlled_all.iter().filter_map(|e| e.get("path_rel").and_then(Value::as_str).and_then(|p| Path::new(p).file_stem().and_then(|s| s.to_str()).map(str::to_string))).collect();
        v.sort(); v.dedup(); v
    };
    let anchor_variants: Vec<String> = {
        let text = fs::read_to_string(METRICS_PATH).map_err(|e| e.to_string())?;
        let mut set = HashSet::new();
        for line in text.lines() {
            if let Ok(r) = serde_json::from_str::<Value>(line) {
                if r.get("anchor").and_then(Value::as_bool).unwrap_or(false) {
                    if let Some(id) = r.get("encode_id").and_then(Value::as_str) { set.insert(id.to_string()); }
                }
            }
        }
        let mut v: Vec<String> = set.into_iter().collect(); v.sort(); v
    };
    let prod = build_doc(all_entries.clone(), None, "all", &dev, &dev, &test, lossy_variants, anchor_variants);
    let dev_doc = build_doc(controlled_dev, Some(Vec::new()), "dev", &dev, &dev, &test, Vec::new(), Vec::new());
    fs::write(PROFILES_PATH, serde_json::to_string_pretty(&prod).unwrap() + "\n")
        .map_err(|e| format!("write {}: {}", PROFILES_PATH, e))?;
    fs::write(DEV_PROFILES_PATH, serde_json::to_string_pretty(&dev_doc).unwrap() + "\n")
        .map_err(|e| format!("write {}: {}", DEV_PROFILES_PATH, e))?;
    let mut readme = String::new();
    readme.push_str("Codec profiles for audio-reconstruct (Rust pipeline)\n");
    readme.push_str("====================================================\n\n");
    readme.push_str(&format!("Generated: {}\n", prod["generated_at"].as_str().unwrap_or("")));
    readme.push_str(&format!("Active profile: {} ({} entries, {} tracks)\n", PROFILES_PATH, prod["n_entries"], prod["n_tracks"]));
    readme.push_str(&format!("Entries sha256: {}\n", prod["entries_sha256"].as_str().unwrap_or("")));
    readme.push_str(&format!("Sources: controlled 30-track validation matrix + real platform copies ({} valid songs; bad references excluded).\n", prod["dataset"]["real_songs"].as_u64().unwrap_or(0)));
    readme.push_str("AudioSR is removed from profiles and the active pipeline.\n\n");
    readme.push_str("Selection rule (Rust `profile-reconstruct` / `real-study`):\n");
    readme.push_str("  Pick the available family with the highest matched-128 low-band SNR (Sub/Bass/Low-mid).\n");
    readme.push_str("  Then pick a different available family with the lowest matched-128 EW-LSD <=20k (tone error).\n");
    readme.push_str("  Take the highest-bitrate copy from each selected family and fuse with spectral-weighted.\n");
    readme.push_str("  Cutoff is reported as a bandwidth check only, not as a sound-quality ranking.\n\n");
    readme.push_str("Matched-128 family profiles (controlled, all encoders mixed within family):\n");
    if let Some(obj) = prod["family_profiles_128"].as_object() {
        for f in prod["selection_guidance"]["low_band_family_order"].as_array().into_iter().flatten().filter_map(Value::as_str) {
            if let Some(v) = obj.get(f) {
                readme.push_str(&format!("  {:7} n={:3} low-band SNR={:6.2} dB EW-LSD<=20k={:5.2} dB cutoff={:6.0} Hz\n",
                    f, v["n_entries"], v["low_band_snr_db"].as_f64().unwrap_or(0.0), v["lsd_ew20_db_mean"].as_f64().unwrap_or(0.0), v["cutoff_hz_mean"].as_f64().unwrap_or(0.0)));
            }
        }
    }
    readme.push_str("\nEncoder profiles at matched 128k (AAC ffmpeg and FDK kept separate):\n");
    if let Some(obj) = prod["encoder_profiles_128"].as_object() {
        for (name, v) in obj {
            readme.push_str(&format!("  {:20} n={:3} low-band SNR={:6.2} dB EW-LSD<=20k={:5.2} dB cutoff={:6.0} Hz\n",
                name, v["n_entries"], v["low_band_snr_db"].as_f64().unwrap_or(0.0), v["lsd_ew20_db_mean"].as_f64().unwrap_or(0.0), v["cutoff_hz_mean"].as_f64().unwrap_or(0.0)));
        }
    }
    if let Some(rfp) = prod["real_family_profiles"].as_object() {
        readme.push_str(&format!("\nReal platform copy profiles ({} valid songs):\n", prod["dataset"]["real_songs"].as_u64().unwrap_or(0)));
        for (name, v) in rfp {
            readme.push_str(&format!("  {:7} n={:3} low-band SNR={:6.2} dB EW-LSD<=20k={:5.2} dB cutoff={:6.0} Hz\n",
                name, v["n_entries"], v["low_band_snr_db"].as_f64().unwrap_or(0.0), v["lsd_ew20_db_mean"].as_f64().unwrap_or(0.0), v["cutoff_hz_mean"].as_f64().unwrap_or(0.0)));
        }
    }
    readme.push_str("\nFull report: experiments/validation/VALIDATION_REPORT.md and report.html\n");
    fs::write("experiments/profiles/README.txt", readme).map_err(|e| e.to_string())?;
    println!("wrote {} ({} entries, {} tracks, sha {})", PROFILES_PATH, prod["n_entries"], prod["n_tracks"], &prod["entries_sha256"].as_str().unwrap_or("")[..12.min(prod["entries_sha256"].as_str().unwrap_or("").len())]);
    println!("wrote {} ({} entries, sha {})", DEV_PROFILES_PATH, dev_doc["n_entries"], &dev_doc["entries_sha256"].as_str().unwrap_or("")[..12.min(dev_doc["entries_sha256"].as_str().unwrap_or("").len())]);
    println!("real entries added: {}", real_entries.len());
    if let Some(order) = prod["selection_guidance"]["low_band_family_order"].as_array() {
        println!("low-band order (matched 128): {}", order.iter().filter_map(Value::as_str).collect::<Vec<_>>().join(", "));
    }
    if let Some(order) = prod["selection_guidance"]["tone_error_family_order"].as_array() {
        println!("tone-error order (matched 128): {}", order.iter().filter_map(Value::as_str).collect::<Vec<_>>().join(", "));
    }
    Ok(())
}

pub fn real_copy_options(manifest: &Value) -> Vec<CopyOption> {
    let mut out = Vec::new();
    if let Some(copies) = manifest.get("copies").and_then(Value::as_array) {
        for (i, c) in copies.iter().enumerate() {
            let family = c.get("family").and_then(Value::as_str).unwrap_or("").to_string();
            let codec = c.get("codec").and_then(Value::as_str).unwrap_or(&family);
            let profile = c.get("profile").and_then(Value::as_str).unwrap_or("");
            out.push(CopyOption {
                index: i,
                label: format!("fmt{} {}", c.get("format_id").and_then(Value::as_str).unwrap_or(""), family),
                family: family.clone(),
                encoder_id: format!("{}|{}", family, codec),
                bitrate_kbps: c.get("file_bitrate_kbps").and_then(Value::as_f64).unwrap_or(0.0),
                target_kbps: None,
            });
            let _ = profile;
        }
    }
    out
}

pub fn run_profile_reconstruct(args: &[String]) -> Result<(), String> {
    // profile-reconstruct --profiles FILE --target-song ID --out-dir DIR [--method NAME] copies...
    let mut profiles_path = PROFILES_PATH.to_string();
    let mut target_song = String::new();
    let mut out_dir = "experiments/out".to_string();
    let mut out_name = "fused-profile".to_string();
    let mut high_mode = "tone".to_string();
    let mut method = crate::fuse::Method::SpectralWeighted;
    let mut files: Vec<String> = Vec::new();
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let next = |i: &mut usize, flag: &str| -> Result<String, String> {
            *i += 1;
            args.get(*i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--profiles" { profiles_path = next(&mut i, "--profiles")?; }
        else if a == "--target-song" { target_song = next(&mut i, "--target-song")?; }
        else if a == "--out-dir" { out_dir = next(&mut i, "--out-dir")?; }
        else if a == "--out-name" { out_name = next(&mut i, "--out-name")?; }
        else if a == "--high-mode" { high_mode = next(&mut i, "--high-mode")?; }
        else if a == "--method" {
            let v = next(&mut i, "--method")?;
            method = crate::fuse::Method::parse(&v).ok_or_else(|| format!("unknown method '{}'", v))?;
        } else if a.starts_with('-') { return Err(format!("unknown profile-reconstruct option '{}'", a)); }
        else { files.push(a.clone()); }
        i += 1;
    }
    if files.is_empty() { return Err("profile-reconstruct needs at least one input copy".into()); }
    let profiles: Value = serde_json::from_str(&fs::read_to_string(&profiles_path).map_err(|e| e.to_string())?)
        .map_err(|e| format!("profiles json: {}", e))?;
    let mut options = Vec::new();
    for (idx, f) in files.iter().enumerate() {
        let path = Path::new(f);
        let pr = probe_audio(path)?;
        let codec = if pr.codec.is_empty() { "unknown".to_string() } else { pr.codec.clone() };
        let family = format_family(&codec);
        let profile = pr.profile.clone();
        let encoder = if profile.is_empty() { codec.clone() } else { profile };
        options.push(CopyOption {
            index: idx,
            label: path.file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_default(),
            family,
            encoder_id: format!("{}|{}", codec, encoder),
            bitrate_kbps: pr.bit_rate_kbps,
            target_kbps: None,
        });
    }
    let sel = select_copies(&profiles, &options, if target_song.is_empty() { None } else { Some(&target_song) }, None, &high_mode);
    let low = sel.low_index.ok_or_else(|| "no selectable copy".to_string())?;
    let mut chosen = vec![low];
    if let Some(hi) = sel.high_index { if hi != low { chosen.push(hi); } }
    let mut audios = Vec::new();
    for &idx in &chosen {
        audios.push(crate::audio::decode(Path::new(&files[idx]), None)?);
    }
    let aligned = crate::dsp::align_sources(&audios)?;
    let fused = crate::fuse::fuse_sources(&aligned.sources, method)?;
    let dir = Path::new(&out_dir);
    fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let wav = dir.join(format!("{}.wav", out_name));
    let flac = dir.join(format!("{}.flac", out_name));
    crate::audio::write_wav_f32(&wav, &fused)?;
    crate::audio::encode_flac(&wav, &flac)?;
    let doc = json!({
        "tool": "audio-reconstruct profile-reconstruct (Rust, reference-free)",
        "generated_at": now_iso(),
        "method": method.name(),
        "profiles": profiles_path,
        "target_song": target_song,
        "selection": selection_json(&sel, &options),
        "chosen_files": chosen.iter().map(|&idx| files[idx].clone()).collect::<Vec<_>>(),
        "out_flac": flac.display().to_string(),
        "out_wav": wav.display().to_string(),
        "audio_super_resolution": "removed",
    });
    fs::write(dir.join(format!("{}.json", out_name)), serde_json::to_string_pretty(&doc).unwrap() + "\n").map_err(|e| e.to_string())?;
    fs::write(dir.join("pipeline.json"), serde_json::to_string_pretty(&doc).unwrap() + "\n").map_err(|e| e.to_string())?;
    println!("selected: {:?} -> {:?} (rule: {})", sel.low_family, sel.high_family, sel.rule);
    println!("wrote {} and {}", flac.display(), dir.join(format!("{}.json", out_name)).display());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn entry(song: &str, family: &str, low: f64, lsd: f64) -> Value {
        json!({
            "category": "codec",
            "source": "controlled_validation_lossy",
            "song": song,
            "lineage": song,
            "family": family,
            "target_kbps": 128,
            "lsd_ew20_db": lsd,
            "cutoff_hz": 18000.0,
            "snr_db": 30.0,
            "bitrate_kbps": 128.0,
            "bands": [{"snr_db": low}, {"snr_db": low}, {"snr_db": low}],
        })
    }

    fn option(index: usize, family: &str) -> CopyOption {
        CopyOption {
            index,
            label: format!("{}_128", family),
            family: family.to_string(),
            encoder_id: format!("{}|test", family),
            bitrate_kbps: 128.0,
            target_kbps: Some(128),
        }
    }

    #[test]
    fn select_copies_excludes_target_track_from_family_stats() {
        // Track t1 has an unusually high mp3 low-band score. With t1 included,
        // mp3 wins the low role; with t1 excluded (as for the target itself),
        // mp3 drops below opus and opus takes the low role.
        let profiles = json!({"all_entries": [
            entry("t1", "mp3", 100.0, 2.0),
            entry("t1", "opus", 20.0, 0.5),
            entry("t2", "mp3", 10.0, 2.0),
            entry("t2", "opus", 20.0, 0.5),
            entry("t3", "mp3", 10.0, 2.0),
            entry("t3", "opus", 20.0, 0.5),
        ]});
        let copies = vec![option(0, "mp3"), option(1, "opus")];

        let global = select_copies(&profiles, &copies, None, None, "tone");
        assert_eq!(global.low_family.as_deref(), Some("mp3"));
        assert_eq!(global.high_family.as_deref(), Some("opus"));
        assert_eq!(global.stats["mp3"].n, 3);

        let loto = select_copies(&profiles, &copies, Some("t1"), Some("t1"), "tone");
        assert_eq!(loto.low_family.as_deref(), Some("opus"));
        assert_eq!(loto.high_family.as_deref(), Some("mp3"));
        assert_eq!(loto.stats["mp3"].n, 2, "target track must not contribute to its own family stats");
        assert_eq!(loto.stats["opus"].n, 2);
        assert!((loto.stats["mp3"].low_band_snr_db - 10.0).abs() < 1e-9);
        assert_eq!(loto.low_index, Some(1));
        assert_eq!(loto.high_index, Some(0));
    }
}
