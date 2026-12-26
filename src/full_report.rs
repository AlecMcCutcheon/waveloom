use crate::ingest::{now_iso, sha256_file_pub};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

const METRICS_PATH: &str = "experiments/validation/results/metrics.jsonl";
const PROFILES_PATH: &str = "experiments/profiles/profiles.json";
const REAL_RESULTS_PATH: &str = "experiments/real/results.json";
const MIX_PATH: &str = "experiments/studies/mix_study.json";
const VISQOL_FUSION_PATH: &str = "experiments/validation/results/visqol_fusion.json";
const REPORT_MD: &str = "experiments/validation/VALIDATION_REPORT.md";
const REPORT_HTML: &str = "experiments/validation/report.html";
const PROFILE_HTML: &str = "experiments/profiles/report-profiles.html";
const MANIFEST_PATH: &str = "experiments/validation/report_manifest.json";
/// Reference FLAC for this song has a known decode glitch around 71.9 s (MB-06).
const ORH_SONG_ID: &str = "OrhLn2XjMa8";

#[derive(Clone, Debug, PartialEq)]
struct ReportOutputs {
    out_md: PathBuf,
    out_html: PathBuf,
    /// True only when both outputs use the tracked report paths. Custom
    /// outputs never touch the profile HTML copy or the report manifest.
    repo_artifacts: bool,
}

fn parse_report_outputs(args: &[String]) -> Result<ReportOutputs, String> {
    let mut out_md: Option<PathBuf> = None;
    let mut out_html: Option<PathBuf> = None;
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let next = |i: &mut usize, flag: &str| -> Result<String, String> {
            *i += 1;
            args.get(*i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "-h" || a == "--help" {
            return Err("usage: audio-lab full-report [--out-md FILE] [--out-html FILE]".into());
        } else if a == "--out-md" {
            out_md = Some(PathBuf::from(next(&mut i, "--out-md")?));
        } else if let Some(v) = a.strip_prefix("--out-md=") {
            if v.is_empty() { return Err("--out-md needs a value".into()); }
            out_md = Some(PathBuf::from(v));
        } else if a == "--out-html" {
            out_html = Some(PathBuf::from(next(&mut i, "--out-html")?));
        } else if let Some(v) = a.strip_prefix("--out-html=") {
            if v.is_empty() { return Err("--out-html needs a value".into()); }
            out_html = Some(PathBuf::from(v));
        } else {
            return Err(format!("unknown full-report option '{}'", a));
        }
        i += 1;
    }
    let md = out_md.unwrap_or_else(|| PathBuf::from(REPORT_MD));
    let html = out_html.unwrap_or_else(|| PathBuf::from(REPORT_HTML));
    let repo_artifacts = md == Path::new(REPORT_MD) && html == Path::new(REPORT_HTML);
    Ok(ReportOutputs { out_md: md, out_html: html, repo_artifacts })
}

fn read_required_json(path: &str) -> Result<Value, String> {
    let text = fs::read_to_string(path)
        .map_err(|e| format!("required input {} could not be read: {}", path, e))?;
    serde_json::from_str(&text)
        .map_err(|e| format!("required input {} is not valid JSON: {}", path, e))
}

fn validate_required_inputs(
    metrics_rows: &[Value],
    profiles: &Value,
    real: &Value,
    mix: &Value,
    visqol: &Value,
) -> Result<(), String> {
    let mut problems = Vec::new();
    if metrics_rows.is_empty() {
        problems.push(format!("{}: no metric rows (run audio-lab profiles)", METRICS_PATH));
    }
    let entries = profiles.get("all_entries").and_then(Value::as_array).map(|a| a.len()).unwrap_or(0);
    if entries == 0 {
        problems.push(format!("{}: missing or empty all_entries (run audio-lab profiles)", PROFILES_PATH));
    }
    let valid_songs = real
        .get("songs")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter(|s| s.get("status").and_then(Value::as_str) != Some("rejected_bad_reference")).count())
        .unwrap_or(0);
    if valid_songs == 0 {
        problems.push(format!("{}: no valid real songs (run audio-lab real-study)", REAL_RESULTS_PATH));
    }
    let sets = mix.get("sets").and_then(Value::as_array).map(|a| a.len()).unwrap_or(0);
    let paired = mix.pointer("/paired_spectral_minus_waveform/overall").is_some();
    if sets == 0 || !paired {
        problems.push(format!("{}: missing sets or paired overall results (run audio-lab mix-study)", MIX_PATH));
    }
    let vq = visqol.get("entries").and_then(Value::as_array).map(|a| a.len()).unwrap_or(0);
    if vq == 0 {
        problems.push(format!("{}: missing or empty entries (ViSQOL fusion output)", VISQOL_FUSION_PATH));
    }
    if problems.is_empty() {
        Ok(())
    } else {
        Err(format!("full-report cannot run; required inputs are missing or invalid:\n  - {}", problems.join("\n  - ")))
    }
}

/// Write through a temp file in the target directory, then rename into place.
/// A failed run never leaves a half-written report at the destination.
fn write_atomic(path: &Path, content: &[u8]) -> Result<(), String> {
    let parent = path.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent).map_err(|e| format!("create {}: {}", parent.display(), e))?;
    let name = path.file_name().and_then(|s| s.to_str()).ok_or_else(|| format!("invalid output path {}", path.display()))?;
    let tmp = parent.join(format!(".{}.tmp-{}", name, std::process::id()));
    let res = (|| -> Result<(), String> {
        fs::write(&tmp, content).map_err(|e| format!("write {}: {}", tmp.display(), e))?;
        fs::rename(&tmp, path).map_err(|e| format!("rename {} to {}: {}", tmp.display(), path.display(), e))
    })();
    if res.is_err() {
        let _ = fs::remove_file(&tmp);
    }
    res
}

#[derive(Default, Clone)]
struct Agg {
    n: u64,
    bitrate: Vec<f64>,
    snr: Vec<f64>,
    lsd20: Vec<f64>,
    lsd16: Vec<f64>,
    cutoff: Vec<f64>,
    side: Vec<f64>,
    onset: Vec<f64>,
}

fn vf(v: &Value, ptr: &str) -> Option<f64> {
    v.pointer(ptr).and_then(Value::as_f64)
}

fn mean(v: &[f64]) -> Option<f64> {
    if v.is_empty() { None } else { Some(v.iter().sum::<f64>() / v.len() as f64) }
}

fn f2(v: Option<f64>) -> String {
    v.map(|x| format!("{:.2}", x)).unwrap_or_else(|| "–".into())
}
fn f1(v: Option<f64>) -> String {
    v.map(|x| format!("{:.1}", x)).unwrap_or_else(|| "–".into())
}
fn f0(v: Option<f64>) -> String {
    v.map(|x| format!("{:.0}", x)).unwrap_or_else(|| "–".into())
}
fn signed2(v: Option<f64>) -> String {
    v.map(|x| format!("{:+.2}", x)).unwrap_or_else(|| "–".into())
}
fn vnum(v: &Value, ptr: &str) -> Option<f64> { v.pointer(ptr).and_then(Value::as_f64) }

fn md_table(headers: &[&str], rows: &[Vec<String>]) -> String {
    let mut s = String::new();
    s.push_str("| ");
    s.push_str(&headers.join(" | "));
    s.push_str(" |\n|");
    for _ in headers { s.push_str("---|"); }
    s.push('\n');
    for row in rows {
        s.push_str("| ");
        s.push_str(&row.join(" | "));
        s.push_str(" |\n");
    }
    s
}

fn parse_metrics() -> Result<Vec<Value>, String> {
    let text = fs::read_to_string(METRICS_PATH)
        .map_err(|e| format!("required input {} could not be read: {}", METRICS_PATH, e))?;
    let mut out = Vec::new();
    for line in text.lines() {
        let l = line.trim();
        if l.is_empty() { continue; }
        let v: Value = serde_json::from_str(l)
            .map_err(|e| format!("required input {} is not valid JSONL: {}", METRICS_PATH, e))?;
        out.push(v);
    }
    Ok(out)
}

fn aggregate_variants(rows: &[Value], anchors: bool) -> BTreeMap<String, Agg> {
    let mut out: BTreeMap<String, Agg> = BTreeMap::new();
    for r in rows {
        if r.get("anchor").and_then(Value::as_bool).unwrap_or(false) != anchors { continue; }
        let eid = r.get("encode_id").and_then(Value::as_str).unwrap_or("").to_string();
        let a = out.entry(eid).or_default();
        a.n += 1;
        if let Some(x) = vf(r, "/file_bitrate_kbps") { a.bitrate.push(x); }
        if let Some(x) = vf(r, "/waveform/snr_gain_db") { a.snr.push(x); }
        if let Some(x) = vf(r, "/waveform/snr_side_db") { a.side.push(x); }
        if let Some(x) = vf(r, "/spectral/lsd_ew_20k_db") { a.lsd20.push(x); }
        if let Some(x) = vf(r, "/spectral/lsd_ew_16k_db") { a.lsd16.push(x); }
        if let Some(x) = vf(r, "/spectral/cutoff_hz_est") { a.cutoff.push(x); }
        if let Some(x) = vf(r, "/transient/transient_snr_db") { a.onset.push(x); }
    }
    out
}

fn variant_row(id: &str, a: &Agg) -> Vec<String> {
    vec![
        id.to_string(),
        f1(mean(&a.bitrate)),
        f2(mean(&a.snr)),
        f2(mean(&a.lsd20)),
        f2(mean(&a.lsd16)),
        f0(mean(&a.cutoff)),
        f2(mean(&a.side)),
        f2(mean(&a.onset)),
    ]
}

fn spread_row(label: &str, ids: &[String], aggs: &BTreeMap<String, Agg>) -> Vec<String> {
    let get = |f: fn(&Agg) -> Option<f64>| -> Option<(f64, f64, f64)> {
        let vals: Vec<f64> = ids.iter().filter_map(|id| aggs.get(id).and_then(|a| f(a))).collect();
        if vals.is_empty() { None } else {
            let mn = vals.iter().copied().fold(f64::INFINITY, f64::min);
            let mx = vals.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            Some((mn, mx, mx - mn))
        }
    };
    let s = get(|a| mean(&a.snr));
    let l = get(|a| mean(&a.lsd20));
    let c = get(|a| mean(&a.cutoff));
    vec![
        label.to_string(),
        f2(s.map(|x| x.0)), f2(s.map(|x| x.1)), f2(s.map(|x| x.2)),
        f2(l.map(|x| x.0)), f2(l.map(|x| x.1)), f2(l.map(|x| x.2)),
        f0(c.map(|x| x.0)), f0(c.map(|x| x.1)), f0(c.map(|x| x.2)),
    ]
}

fn esc(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c { '&' => out.push_str("&amp;"), '<' => out.push_str("&lt;"), '>' => out.push_str("&gt;"), '"' => out.push_str("&quot;"), _ => out.push(c) }
    }
    out
}

fn inline(s: &str) -> String {
    let escaped = esc(s);
    let mut parts = escaped.split('`');
    let mut out = String::new();
    let mut code = false;
    for p in parts.by_ref() {
        if code { out.push_str("<code>"); }
        let mut bold = false;
        for (i, seg) in p.split("**").enumerate() {
            if i > 0 {
                bold = !bold;
                out.push_str(if bold { "<strong>" } else { "</strong>" });
            }
            out.push_str(seg);
        }
        if bold { out.push_str("</strong>"); }
        if code { out.push_str("</code>"); }
        code = !code;
    }
    out
}

fn md_to_html(md: &str) -> String {
    let lines: Vec<&str> = md.lines().collect();
    let mut out = String::new();
    let mut i = 0usize;
    while i < lines.len() {
        let line = lines[i];
        if line.trim().is_empty() { i += 1; continue; }
        if line.starts_with("```") {
            i += 1;
            let mut code = Vec::new();
            while i < lines.len() && !lines[i].starts_with("```") { code.push(lines[i]); i += 1; }
            i += 1;
            out.push_str("<pre><code>"); out.push_str(&esc(&code.join("\n"))); out.push_str("</code></pre>\n");
            continue;
        }
        let hashes = line.chars().take_while(|&c| c == '#').count();
        if hashes >= 1 && hashes <= 6 && line.chars().nth(hashes) == Some(' ') {
            let title = &line[hashes + 1..];
            out.push_str(&format!("<h{}>{}</h{}>\n", hashes, inline(title), hashes));
            i += 1;
            continue;
        }
        if line.trim() == "---" {
            out.push_str("<hr>\n"); i += 1; continue;
        }
        if line.starts_with('|') && i + 1 < lines.len() && lines[i + 1].starts_with('|') && lines[i + 1].contains("---") {
            let headers: Vec<&str> = line.trim().trim_matches('|').split('|').map(|s| s.trim()).collect();
            i += 2;
            out.push_str("<div class=\"table-wrap\"><table><thead><tr>");
            for h in &headers { out.push_str(&format!("<th>{}</th>", inline(h))); }
            out.push_str("</tr></thead><tbody>\n");
            while i < lines.len() && lines[i].starts_with('|') {
                let cells: Vec<&str> = lines[i].trim().trim_matches('|').split('|').map(|s| s.trim()).collect();
                out.push_str("<tr>");
                for c in cells { out.push_str(&format!("<td>{}</td>", inline(c))); }
                out.push_str("</tr>\n");
                i += 1;
            }
            out.push_str("</tbody></table></div>\n");
            continue;
        }
        if line.starts_with("- ") {
            out.push_str("<ul>\n");
            while i < lines.len() && lines[i].starts_with("- ") {
                out.push_str(&format!("<li>{}</li>\n", inline(&lines[i][2..]))); i += 1;
            }
            out.push_str("</ul>\n");
            continue;
        }
        if line.chars().next().map(|c| c.is_ascii_digit()).unwrap_or(false) && line.contains(". ") {
            out.push_str("<ol>\n");
            while i < lines.len() {
                let l = lines[i];
                if let Some(pos) = l.find(". ") {
                    if l[..pos].chars().all(|c| c.is_ascii_digit()) && !l[..pos].is_empty() {
                        out.push_str(&format!("<li>{}</li>\n", inline(&l[pos + 2..]))); i += 1; continue;
                    }
                }
                break;
            }
            out.push_str("</ol>\n");
            continue;
        }
        let mut para = vec![line.trim().to_string()];
        i += 1;
        while i < lines.len() && !lines[i].trim().is_empty() && !lines[i].starts_with(|c: char| c == '#' || c == '|' || c == '-' || c == '`') {
            para.push(lines[i].trim().to_string()); i += 1;
        }
        out.push_str(&format!("<p>{}</p>\n", inline(&para.join(" "))));
    }
    out
}

const CSS: &str = r#"
:root{color-scheme:dark}
body{margin:0;background:#0f172a;color:#e2e8f0;font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 36px 80px}
h1{font-size:1.9rem;line-height:1.2;border-bottom:2px solid #334155;padding-bottom:.45rem}
h2{font-size:1.35rem;margin-top:2.2rem;border-bottom:1px solid #334155;padding-bottom:.25rem}
h3{font-size:1.08rem;margin-top:1.5rem}
p,li{max-width:100ch}
code{background:#1e293b;color:#bae6fd;padding:.1em .35em;border-radius:4px;font-size:.92em}
pre{background:#1e293b;border:1px solid #334155;border-radius:8px;padding:12px;overflow:auto}
pre code{background:transparent;padding:0}
.table-wrap{overflow-x:auto;margin:12px 0 18px}
table{border-collapse:collapse;width:100%;font-size:.86rem}
th,td{border:1px solid #334155;padding:5px 8px;text-align:left;vertical-align:top}
th{background:#1e293b;color:#f8fafc}
tr:nth-child(even) td{background:rgba(30,41,59,.45)}
hr{border:0;border-top:1px solid #334155;margin:28px 0}
"#;

fn html_page(title: &str, body: &str) -> String {
    format!("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{}</title><style>{}</style></head><body><main>{}</main></body></html>\n", esc(title), CSS, body)
}

fn get_fusion<'a>(song: &'a Value, base: &str) -> Option<&'a Value> {
    song.get("fusions").and_then(Value::as_array).and_then(|a| a.iter().find(|f| f.get("base_name").and_then(Value::as_str) == Some(base)))
}

fn find_by_name<'a>(fusions: &'a [Value], name: &str) -> Option<&'a Value> {
    fusions.iter().find(|f| f.get("base_name").and_then(Value::as_str) == Some(name))
}

fn run(args: &[String]) -> Result<(), String> {
    let outputs = parse_report_outputs(args)?;
    let rows = parse_metrics()?;
    let lossy = aggregate_variants(&rows, false);
    let anchors = aggregate_variants(&rows, true);
    let profiles = read_required_json(PROFILES_PATH)?;
    let real = read_required_json(REAL_RESULTS_PATH)?;
    let mix = read_required_json(MIX_PATH)?;
    let visqol = read_required_json(VISQOL_FUSION_PATH)?;
    validate_required_inputs(&rows, &profiles, &real, &mix, &visqol)?;
    let hybrid: Value = fs::read_to_string("experiments/validation/results/hybrid_summary.json").ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    let neural: Value = fs::read_to_string("experiments/validation/results/neural_summary.json").ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    let neural_visqol: Value = fs::read_to_string("experiments/validation/results/neural_visqol_summary.json").ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    let listening: Value = fs::read_to_string("experiments/listening/manifest.json").ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);

    let mut md = String::new();
    let now = now_iso();
    md.push_str("# Audio reconstruction validation and real-copy report\n\n");
    md.push_str(&format!("Generated: {} (Rust pipeline, `audio-reconstruct full-report`)\n\n", now));
    let real_songs = real.get("songs").and_then(Value::as_array).cloned().unwrap_or_default();
    let real_rejected = real.get("rejected").and_then(Value::as_array).cloned().unwrap_or_default();
    md.push_str(&format!("This report is generated in Rust from the controlled 30-track matrix, the Rust codec profiles, {} valid real platform songs ({} rejected reference(s)), and the mixed-encoding studies. AudioSR is removed from the active pipeline.\n\n", real_songs.len(), real_rejected.len()));

    // Executive summary.
    md.push_str("## Executive summary\n\n");
    let rule_sets = mix.get("sets").and_then(Value::as_array).cloned().unwrap_or_default();
    let rule_summary = |id: &str| -> Option<(String, Option<f64>, Option<f64>, Option<f64>, Option<f64>, String)> {
        let set = rule_sets.iter().find(|s| s.get("id").and_then(Value::as_str) == Some(id))?;
        let sw = set.pointer("/methods/spectral-weighted")?;
        let chosen = sw.get("chosen_counts").and_then(Value::as_object).map(|o| {
            o.iter().map(|(k, v)| format!("{} x{}", k, v.as_u64().unwrap_or(0))).collect::<Vec<_>>().join(", ")
        }).unwrap_or_default();
        Some((chosen, vnum(sw, "/snr_db_mean"), vnum(sw, "/delta_snr_vs_best_mean"), vnum(sw, "/lsd_ew20_db_mean"), vnum(sw, "/delta_lsd_vs_best_mean"),
              format!("{}/{}", sw.get("snr_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), sw.get("n").and_then(Value::as_u64).unwrap_or(0))))
    };
    if !mix.is_null() {
        if let Some(a) = mix.get("rule_loto_audit") {
            md.push_str(&format!("- **Rule choices replayed with leave-one-track-out profiles.** Stored rule rows match replayed `select_copies` choices on {}/{} rows ({} folds, all matched: {}). Each track is excluded from its own matched-128 family statistics (MB-01).\n",
                a.get("rule_rows_matched").and_then(Value::as_u64).unwrap_or(0),
                a.get("rule_rows_checked").and_then(Value::as_u64).unwrap_or(0),
                a.get("folds").and_then(Value::as_u64).unwrap_or(0),
                a.get("all_matched").and_then(Value::as_bool).unwrap_or(false)));
            if let Some(d) = a.get("dev_only_profile_test_replay") {
                if d.get("test_rule_rows_checked").and_then(Value::as_u64).unwrap_or(0) > 0 {
                    md.push_str(&format!("- **Dev-only profiles pick the same test-track choices.** With matched-128 family stats built from the {} dev tracks only ({} entries, no test-track data), the rule replay matches {}/{} locked test-track rule rows. Dev-only family order: low band `{}`; tone `{}` (MB-01 follow-up).\n",
                        d.get("dev_tracks").and_then(Value::as_u64).unwrap_or(0),
                        d.get("dev_profile_entries").and_then(Value::as_u64).unwrap_or(0),
                        d.get("test_rule_rows_matched").and_then(Value::as_u64).unwrap_or(0),
                        d.get("test_rule_rows_checked").and_then(Value::as_u64).unwrap_or(0),
                        d.get("low_band_order").and_then(Value::as_str).unwrap_or("-"),
                        d.get("tone_order").and_then(Value::as_str).unwrap_or("-")));
                }
            }
        }
        md.push_str(&format!("- **Rule picks from the encodings that are available.** With all five 128k family copies available, it chose **{}**; with only AAC + Opus, it chose **{}**. The highest low-band-SNR family gets the low role. A different family with the lowest EW-LSD ≤20k (tone error) gets the high role.\n",
            rule_summary("rule_all_128").map(|x| x.0).unwrap_or_else(|| "–".into()),
            rule_summary("rule_aac_ff_opus_128").map(|x| x.0).unwrap_or_else(|| "–".into())));
        if let Some((_, snr, dsnr, lsd, dlsd, wins)) = rule_summary("rule_all_128") {
            md.push_str(&format!("- **Controlled MP3 + Opus test (30 tracks, {} s clips):** spectral-weighted SNR {} dB (Δ {} dB vs best single), EW-LSD {} dB (Δ {} dB), SNR beats best single on {} tracks.\n", mix.get("seconds_per_track").and_then(Value::as_f64).unwrap_or(0.0), f2(snr), signed2(dsnr), f2(lsd), signed2(dlsd), wins));
        }
        if let Some((_, snr, dsnr, lsd, dlsd, wins)) = rule_summary("rule_aac_ff_opus_128") {
            md.push_str(&format!("- **Controlled YouTube-like pool (AAC ffmpeg + Opus):** SNR {} dB (Δ {} dB), EW-LSD {} dB (Δ {} dB), SNR wins {}. This explains the old report: AAC + Opus was the only pair supplied to that test, not a failure of the rule.\n", f2(snr), signed2(dsnr), f2(lsd), signed2(dlsd), wins));
        }
        if let Some(ov) = mix.pointer("/paired_spectral_minus_waveform/overall") {
            let ds = ov.pointer("/delta_snr_spectral_minus_avg/mean").and_then(Value::as_f64);
            let ds_ci = ov.pointer("/delta_snr_spectral_minus_avg/ci95_track_clustered").and_then(Value::as_array).map(|a| format!("[{}, {}]", f2(a.first().and_then(Value::as_f64)), f2(a.get(1).and_then(Value::as_f64)))).unwrap_or_default();
            let dl = ov.pointer("/delta_lsd_spectral_minus_avg/mean").and_then(Value::as_f64);
            let dl_ci = ov.pointer("/delta_lsd_spectral_minus_avg/ci95_track_clustered").and_then(Value::as_array).map(|a| format!("[{}, {}]", f2(a.first().and_then(Value::as_f64)), f2(a.get(1).and_then(Value::as_f64)))).unwrap_or_default();
            let n_tr = ov.get("n_tracks").and_then(Value::as_u64).unwrap_or(30);
            md.push_str(&format!("- **Spectral-weighted is not a clear win over a simple average.** Across {} paired set/track tests ({} tracks), spectral-weighted minus waveform-average is ΔSNR {} dB (track-clustered 95% CI {}) and ΔEW-LSD {} dB (track-clustered 95% CI {}; negative is better). Row-level CIs are kept in the JSON; use the track-clustered CIs for inference. Use the tradeoff, not a single “better” label.\n", ov.get("n_pairs").and_then(Value::as_u64).unwrap_or(0), n_tr, signed2(ds), ds_ci, signed2(dl), dl_ci));
        }
    }
    if !visqol.is_null() {
        let comp = |group: &str, contrast: &str| -> Option<(Option<f64>, String)> {
            visqol.get("comparisons").and_then(Value::as_array).and_then(|a| a.iter().find(|c| c.get("group").and_then(Value::as_str) == Some(group) && c.get("contrast").and_then(Value::as_str) == Some(contrast)))
                .map(|c| (vnum(c, "/mean_delta"), c.get("wins").and_then(Value::as_str).unwrap_or("").to_string()))
        };
        let ctrl = comp("controlled_test_rule_mp3_opus", "spectral_weighted − waveform_avg");
        let reals = comp("real_songs_aac_opus", "spectral_weighted − waveform_avg");
        let vig_real_n = visqol.get("entries").and_then(Value::as_array).and_then(|a| a.iter().find(|e| e.get("group").and_then(Value::as_str) == Some("real_songs_aac_opus") && e.get("label").and_then(Value::as_str) == Some("spectral_weighted"))).and_then(|e| e.get("n").and_then(Value::as_u64)).unwrap_or(0);
        if ctrl.is_some() || reals.is_some() {
            md.push_str(&format!("- **ViSQOL (30 s window, external measurement):** spectral-weighted minus simple average is {} MOS on 15 controlled test tracks (MP3+Opus rule pair; wins {}) and {} MOS on {} valid real songs in the ViSQOL subset (AAC+Opus; wins {}). Positive means spectral-weighted scored higher.\n", signed2(ctrl.as_ref().and_then(|x| x.0)), ctrl.as_ref().map(|x| x.1.clone()).unwrap_or_else(|| "–".into()), signed2(reals.as_ref().and_then(|x| x.0)), vig_real_n, reals.as_ref().map(|x| x.1.clone()).unwrap_or_else(|| "–".into())));
        }
    }
    if !listening.is_null() {
        md.push_str(&format!("- **Blind listening test is ready, but no one has taken it yet.** `experiments/listening/index.html` has {} tracks × {} s A/B blind clips plus reference and a separate answer key.\n", listening.get("n_tracks").and_then(Value::as_u64).unwrap_or(0), listening.get("clip_seconds").and_then(Value::as_f64).unwrap_or(0.0)));
    }
    if !real.is_null() {
        let songs = real.get("songs").and_then(Value::as_array).cloned().unwrap_or_default();
        let mut spec_snr_wins = 0; let mut spec_lsd_wins = 0; let mut n = 0usize;
        let mut avg_snr_wins = 0; let mut avg_lsd_wins = 0;
        for s in &songs {
            n += 1;
            if let Some(f) = find_by_name(s.get("fusions").and_then(Value::as_array).map(|a| a.as_slice()).unwrap_or(&[]), "rule_spectral_weighted") {
                if f.get("beats_best_single_snr").and_then(Value::as_bool).unwrap_or(false) { spec_snr_wins += 1; }
                if f.get("beats_best_single_lsd").and_then(Value::as_bool).unwrap_or(false) { spec_lsd_wins += 1; }
            }
            if let Some(f) = find_by_name(s.get("fusions").and_then(Value::as_array).map(|a| a.as_slice()).unwrap_or(&[]), "rule_waveform_avg") {
                if f.get("beats_best_single_snr").and_then(Value::as_bool).unwrap_or(false) { avg_snr_wins += 1; }
                if f.get("beats_best_single_lsd").and_then(Value::as_bool).unwrap_or(false) { avg_lsd_wins += 1; }
            }
        }
        md.push_str(&format!("- **Real platform copies ({} songs):** the rule pair (AAC + Opus, highest bitrate in each family) beats the best single copy on SNR for {}/{} songs and EW-LSD for {}/{} songs. Simple average beats the best single on SNR for {}/{} and EW-LSD for {}/{}.\n", n, spec_snr_wins, n, spec_lsd_wins, n, avg_snr_wins, n, avg_lsd_wins, n));
        let mut over_peak = 0usize;
        let mut worst_true_peak = f64::NEG_INFINITY;
        let mut worst_clip = 0.0f64;
        for s in &songs {
            if let Some(m) = get_fusion(s, "rule_spectral_weighted").and_then(|f| f.get("metrics")) {
                if vnum(m, "/peak_dbfs").unwrap_or(f64::NEG_INFINITY) > 0.0 { over_peak += 1; }
                worst_true_peak = worst_true_peak.max(vnum(m, "/true_peak_dbfs").unwrap_or(f64::NEG_INFINITY));
                worst_clip = worst_clip.max(vnum(m, "/clipped_share_gt_099").unwrap_or(0.0));
            }
        }
        if n > 0 {
            md.push_str(&format!("- **Raw rule-blend outputs exceed full scale on {}/{} real songs.** Worst raw true peak {:.2} dBFS; highest share of samples above 0.99 is {:.4}%. Production `audio-reconstruct` scales peaks above 0.99 to 0.98 before writing; SNR and EW-LSD are gain-invariant, so the table is unchanged by that scalar guard.\n", over_peak, n, worst_true_peak, worst_clip * 100.0));
        }
        if !real_rejected.is_empty() {
            let notes: Vec<String> = real_rejected.iter().map(|r| format!("`{}` ({}): {}", r.get("song").and_then(Value::as_str).unwrap_or(""), r.get("title").and_then(Value::as_str).unwrap_or(""), r.pointer("/reference_check/reason").and_then(Value::as_str).unwrap_or("bad reference").trim_end_matches('.'))).collect();
            md.push_str(&format!("- **Rejected bad reference(s), not used:** {}. These folders are moved to `experiments/real_rejected/` and are excluded from real-song counts, profiles, and fusions.\n", notes.join("; ")));
        }
    }
    md.push_str("- **Caveats kept visible:** the controlled test is a best-case direct-encode setup. Real streams from the same YouTube video may be re-encodes of one master, and one valid song differs in start offset and length. A FLAC that matches a stream too closely is rejected as a leaked/bad reference. Cutoff is a bandwidth indicator, not a quality score. No listener responses have been collected yet; a blind A/B page is generated and ready.\n\n");

    // Controlled matrix.
    md.push_str("## 1. Controlled validation matrix (recomputed in Rust)\n\n");
    let n_tracks: BTreeSet<String> = rows.iter().filter_map(|r| r.get("track_id").and_then(Value::as_str).map(str::to_string)).collect();
    let n_lossy = rows.iter().filter(|r| !r.get("anchor").and_then(Value::as_bool).unwrap_or(false)).count();
    let n_anchor = rows.len() - n_lossy;
    md.push_str(&format!("- {} tracks, {} lossy rows, {} FLAC-anchor rows. Matrix: 19 lossy variants and 10 downsampled FLAC anchors per track.\n", n_tracks.len(), n_lossy, n_anchor));
    md.push_str("- Each codec is compared at its measured file bitrate. AAC ffmpeg and AAC FDK are kept separate. At 128k, the family values below are matched by nominal bitrate, not averaged over different bitrate mixes.\n\n");
    for kb in [128u32, 160u32] {
        md.push_str(&format!("### Matched nominal {} kbps\n\n", kb));
        let mut tbl = Vec::new();
        for base in ["aac_ff", "aac_fdk", "opus", "mp3", "vorbis"] {
            let id = format!("{}_{}", base, kb);
            if let Some(a) = lossy.get(&id) { tbl.push(variant_row(&id, a)); }
        }
        md.push_str(&md_table(&["variant", "actual kbps", "SNR dB", "EW-LSD ≤20k", "EW-LSD ≤16k", "cutoff Hz", "side SNR", "onset SNR"], &tbl));
        md.push('\n');
        let ids: Vec<String> = ["aac_ff", "aac_fdk", "opus", "mp3", "vorbis"].iter().map(|b| format!("{}_{}", b, kb)).collect();
        let srow = spread_row(&format!("{}k spread", kb), &ids, &lossy);
        md.push_str(&md_table(&["group", "SNR min", "SNR max", "SNR spread", "EW-LSD min", "EW-LSD max", "EW-LSD spread", "cutoff min", "cutoff max", "cutoff spread"], &[srow]));
        md.push('\n');
    }
    md.push_str("### Lossless FLAC anchors (downsampled only)\n\n");
    let mut anchor_rows = Vec::new();
    for sr in [44100, 22050, 16000, 11025, 8000, 7000, 6000, 5000, 4000, 3000] {
        let id = format!("flac_{}", sr);
        if let Some(a) = anchors.get(&id) { anchor_rows.push(variant_row(&id, a)); }
    }
    md.push_str(&md_table(&["anchor", "file kbps", "SNR dB", "EW-LSD ≤20k", "EW-LSD ≤16k", "cutoff Hz", "side SNR", "onset SNR"], &anchor_rows));
    md.push_str("\nFLAC anchors separate bandwidth loss from codec noise. A downsample-only file can have much worse SNR and EW-LSD at a similar file size than a lossy codec at the same bitrate.\n\n");

    // Profiles.
    md.push_str("## 2. Codec profiles and selection rule\n\n");
    if !profiles.is_null() {
        md.push_str(&format!("- Active profile: `{}` ({} entries, {} tracks, sha `{}`).\n", PROFILES_PATH, profiles.get("n_entries").and_then(Value::as_u64).unwrap_or(0), profiles.get("n_tracks").and_then(Value::as_u64).unwrap_or(0), profiles.get("entries_sha256").and_then(Value::as_str).unwrap_or("").chars().take(12).collect::<String>()));
        md.push_str("- Matched-128 controlled family profiles are used for selection so bitrate mix cannot bias the ranking. AAC ffmpeg and AAC FDK are reported separately below.\n\n");
        let order: Vec<String> = profiles.pointer("/selection_guidance/low_band_family_order").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
        let tone_order: Vec<String> = profiles.pointer("/selection_guidance/tone_error_family_order").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
        md.push_str(&format!("- Low-band family order (matched 128k): {}.\n", order.join(" > ")));
        md.push_str(&format!("- Tone-error family order (EW-LSD ≤20k, lowest first; matched 128k): {}.\n", tone_order.join(" > ")));
        if let Some(obj) = profiles.get("family_profiles_128").and_then(Value::as_object) {
            let mut tbl = Vec::new();
            for f in order.iter().chain(obj.keys().filter(|k| !order.contains(k))) {
                if let Some(v) = obj.get(f) {
                    tbl.push(vec![f.clone(), format!("{}", v.get("n_entries").and_then(Value::as_u64).unwrap_or(0)), f1(vnum(v, "/low_band_snr_db")), f2(vnum(v, "/lsd_ew20_db_mean")), f0(vnum(v, "/cutoff_hz_mean")), f2(vnum(v, "/snr_db_mean")), f1(vnum(v, "/bitrate_kbps_mean"))]);
                }
            }
            md.push_str("### Family profiles at matched 128k\n\n");
            md.push_str(&md_table(&["family", "entries", "low-band SNR dB", "EW-LSD ≤20k", "cutoff Hz", "SNR dB", "kbps"], &tbl));
            md.push('\n');
        }
        if let Some(obj) = profiles.get("encoder_profiles_128").and_then(Value::as_object) {
            let mut tbl = Vec::new();
            for (name, v) in obj {
                tbl.push(vec![name.clone(), format!("{}", v.get("n_entries").and_then(Value::as_u64).unwrap_or(0)), f1(vnum(v, "/low_band_snr_db")), f2(vnum(v, "/lsd_ew20_db_mean")), f0(vnum(v, "/cutoff_hz_mean")), f2(vnum(v, "/snr_db_mean"))]);
            }
            md.push_str("### Encoder profiles at matched 128k\n\n");
            md.push_str(&md_table(&["encoder", "entries", "low-band SNR dB", "EW-LSD ≤20k", "cutoff Hz", "SNR dB"], &tbl));
            md.push('\n');
        }
        if let Some(obj) = profiles.get("real_family_profiles").and_then(Value::as_object) {
            let mut tbl = Vec::new();
            for (name, v) in obj {
                tbl.push(vec![name.clone(), format!("{}", v.get("n_entries").and_then(Value::as_u64).unwrap_or(0)), f1(vnum(v, "/low_band_snr_db")), f2(vnum(v, "/lsd_ew20_db_mean")), f0(vnum(v, "/cutoff_hz_mean")), f2(vnum(v, "/snr_db_mean")), f1(vnum(v, "/bitrate_kbps_mean"))]);
            }
            md.push_str("### Real platform copy profiles (included in the production profile)\n\n");
            md.push_str(&md_table(&["family", "entries", "low-band SNR dB", "EW-LSD ≤20k", "cutoff Hz", "SNR dB", "kbps"], &tbl));
            md.push('\n');
        }
        md.push_str("**Rule:** among the encodings that are available, pick the family with the highest matched-128 low-band SNR for the low role. Then pick a different available family with the lowest matched-128 EW-LSD ≤20k for the high role. Use the highest-bitrate copy from each family and fuse with `spectral-weighted`. Turn off the rule cleanly when only one family is available (no fusion). The old rule used widest cutoff; cutoff is still listed as a bandwidth check only, because cutoff does not measure sound quality and can be higher at low Opus bitrates.\n\n");
    }

    // Mix study.
    md.push_str("## 3. Exact-rule and mixed-encoding tests\n\n");
    if !mix.is_null() {
        md.push_str(&format!("Controlled matrix test: {} tracks, first {} s per track, {} sets × 2 fusion methods. Each set is a different mix of encodings that are present or missing. Wins compare fusion to the best single encoding inside the same set.\n\n", mix.get("n_tracks").and_then(Value::as_u64).unwrap_or(0), mix.get("seconds_per_track").and_then(Value::as_f64).unwrap_or(0.0), rule_sets.len()));
        md.push_str("### Exact rule tested on different availability pools\n\n");
        let mut rtbl = Vec::new();
        for s in &rule_sets {
            if !s.get("rule").and_then(Value::as_bool).unwrap_or(false) { continue; }
            let sw = match s.get("methods").and_then(|m| m.get("spectral-weighted")) { Some(x) => x, None => continue };
            let chosen = sw.get("chosen_counts").and_then(Value::as_object).map(|o| o.iter().map(|(k, v)| format!("{} ×{}", k, v.as_u64().unwrap_or(0))).collect::<Vec<_>>().join("; ")).unwrap_or_default();
            rtbl.push(vec![s.get("id").and_then(Value::as_str).unwrap_or("").to_string(), s.get("description").and_then(Value::as_str).unwrap_or("").to_string(), chosen, f2(vnum(sw, "/snr_db_mean")), signed2(vnum(sw, "/delta_snr_vs_best_mean")), format!("{}/{}", sw.get("snr_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), sw.get("n").and_then(Value::as_u64).unwrap_or(0)), f2(vnum(sw, "/lsd_ew20_db_mean")), signed2(vnum(sw, "/delta_lsd_vs_best_mean")), format!("{}/{}", sw.get("lsd_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), sw.get("n").and_then(Value::as_u64).unwrap_or(0))]);
        }
        md.push_str(&md_table(&["set", "availability", "chosen pair ×tracks", "SNR", "ΔSNR vs best", "SNR wins", "EW-LSD", "ΔLSD vs best", "LSD wins"], &rtbl));
        md.push_str("\nThis verifies the end-to-end selection. The old report's `aac: 30` came from a test that supplied only AAC and Opus copies, so the rule could not choose MP3. When FDK AAC is one of the two available families, the rule still improves tone (28/30) but not SNR (9/30): FDK's single-copy waveform SNR is already high, so the rule is a tone/band split, not a promise to win every metric.\n\n");

        if let Some(by_split) = mix.get("rule_by_split").and_then(Value::as_object) {
            let mut tbl = Vec::new();
            for s in rule_sets.iter().filter(|s| s.get("rule").and_then(Value::as_bool).unwrap_or(false)) {
                let sid = s.get("id").and_then(Value::as_str).unwrap_or("");
                let Some(per) = by_split.get(sid).and_then(Value::as_object) else { continue };
                for split in ["dev", "test"] {
                    let Some(v) = per.get(split) else { continue };
                    let n = v.get("n").and_then(Value::as_u64).unwrap_or(0);
                    tbl.push(vec![sid.to_string(), split.to_string(), format!("{}", n), f2(vnum(v, "/snr_db_mean")), signed2(vnum(v, "/delta_snr_vs_best_mean")), format!("{}/{}", v.get("snr_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), n), f2(vnum(v, "/lsd_ew20_db_mean")), signed2(vnum(v, "/delta_lsd_vs_best_mean")), format!("{}/{}", v.get("lsd_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), n)]);
                }
            }
            if !tbl.is_empty() {
                md.push_str("### Rule sets by locked split (spectral-weighted)\n\n");
                md.push_str(&md_table(&["set", "split", "tracks", "SNR", "ΔSNR vs best", "SNR wins", "EW-LSD", "ΔLSD vs best", "LSD wins"], &tbl));
                md.push_str("\nDev and test splits each hold 15 tracks. Test rows are the locked test split; family profiles never use the target track, and the dev-only replay above checks that dev-track profiles alone select the same test-track pairs. The split is internal to the same 30-track corpus, so it is not external confirmation.\n\n");
            }
        }

        md.push_str("### When mixing helps: all controlled sets (spectral-weighted)\n\n");
        let mut atbl = Vec::new();
        for s in &rule_sets {
            let id = s.get("id").and_then(Value::as_str).unwrap_or("");
            let sw = match s.get("methods").and_then(|m| m.get("spectral-weighted")) { Some(x) => x, None => continue };
            let members: Vec<String> = s.get("members").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
            atbl.push(vec![id.to_string(), s.get("kind").and_then(Value::as_str).unwrap_or("").to_string(), members.join("+"), f2(vnum(sw, "/snr_db_mean")), signed2(vnum(sw, "/delta_snr_vs_best_mean")), format!("{}/{}", sw.get("snr_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), sw.get("n").and_then(Value::as_u64).unwrap_or(0)), f2(vnum(sw, "/lsd_ew20_db_mean")), signed2(vnum(sw, "/delta_lsd_vs_best_mean")), format!("{}/{}", sw.get("lsd_wins_vs_best").and_then(Value::as_u64).unwrap_or(0), sw.get("n").and_then(Value::as_u64).unwrap_or(0)), f0(vnum(sw, "/cutoff_hz_mean"))]);
        }
        md.push_str(&md_table(&["set", "kind", "members", "SNR", "ΔSNR vs best", "SNR wins", "EW-LSD", "ΔLSD vs best", "LSD wins", "cutoff Hz"], &atbl));
        md.push_str("\nA negative ΔSNR or ΔLSD means fusion is worse than the best single copy in that set. Compare cross-family sets with same-family and low-bitrate mixed sets: mixing helps most when the copies carry different codec errors and all members are reasonably strong; it can lose when one member is weak or when a member already matches the reference closely.\n\n");

        md.push_str("### Spectral-weighted versus simple average\n\n");
        if let Some(ov) = mix.pointer("/paired_spectral_minus_waveform/overall") {
            let mut tbl = Vec::new();
            for (name, ptr) in [("SNR dB (positive = spectral better)", "/delta_snr_spectral_minus_avg"), ("EW-LSD ≤20k (negative = spectral better)", "/delta_lsd_spectral_minus_avg")] {
                let ci = ov.pointer(&format!("{}/ci95", ptr)).and_then(Value::as_array).map(|a| format!("[{}, {}]", f2(a.first().and_then(Value::as_f64)), f2(a.get(1).and_then(Value::as_f64)))).unwrap_or_default();
                let tr_ci = ov.pointer(&format!("{}/ci95_track_clustered", ptr)).and_then(Value::as_array).map(|a| format!("[{}, {}]", f2(a.first().and_then(Value::as_f64)), f2(a.get(1).and_then(Value::as_f64)))).unwrap_or_default();
                tbl.push(vec![name.to_string(), signed2(vnum(ov, &format!("{}/mean", ptr))), ci, tr_ci, format!("{}", ov.pointer(&format!("{}/spectral_wins", ptr)).and_then(Value::as_u64).unwrap_or(0)), format!("{}", ov.pointer(&format!("{}/avg_wins", ptr)).and_then(Value::as_u64).unwrap_or(0)), format!("{}", ov.get("n_pairs").and_then(Value::as_u64).unwrap_or(0))]);
            }
            md.push_str(&md_table(&["metric", "mean spectral − avg", "row-level 95% CI", "track-clustered 95% CI", "spectral wins", "avg wins", "pairs"], &tbl));
            md.push_str("\nRow-level CIs treat the correlated set/track rows as independent; the track-clustered CI resamples the 30 tracks and is the one to trust (MB-03).\n\n");
        }
        if let Some(by) = mix.pointer("/paired_spectral_minus_waveform/by_set").and_then(Value::as_object) {
            let mut tbl = Vec::new();
            for (sid, v) in by {
                let ds = vnum(v, "/delta_snr_spectral_minus_avg/mean");
                let dl = vnum(v, "/delta_lsd_spectral_minus_avg/mean");
                let sci = v.pointer("/delta_lsd_spectral_minus_avg/ci95").and_then(Value::as_array).map(|a| format!("[{}, {}]", f2(a.first().and_then(Value::as_f64)), f2(a.get(1).and_then(Value::as_f64)))).unwrap_or_default();
                tbl.push(vec![sid.clone(), format!("{}", v.get("n_pairs").and_then(Value::as_u64).unwrap_or(0)), signed2(ds), format!("{}/{}", v.pointer("/delta_snr_spectral_minus_avg/spectral_wins").and_then(Value::as_u64).unwrap_or(0), v.pointer("/delta_snr_spectral_minus_avg/avg_wins").and_then(Value::as_u64).unwrap_or(0)), signed2(dl), sci, format!("{}/{}", v.pointer("/delta_lsd_spectral_minus_avg/spectral_wins").and_then(Value::as_u64).unwrap_or(0), v.pointer("/delta_lsd_spectral_minus_avg/avg_wins").and_then(Value::as_u64).unwrap_or(0))]);
            }
            md.push_str(&md_table(&["set", "pairs", "ΔSNR spectral−avg", "SNR wins spec/avg", "ΔLSD spectral−avg", "LSD row-level 95% CI", "LSD wins spec/avg"], &tbl));
            md.push('\n');
        }
        if let Some(syn) = mix.get("synthetic") {
            if !syn.is_null() {
                md.push_str("### Synthetic sample (non-real, 12 s)\n\n");
                let mut tbl = Vec::new();
                for s in syn.get("sets").and_then(Value::as_array).into_iter().flatten() {
                    if !s.get("rule").and_then(Value::as_bool).unwrap_or(false) { continue; }
                    let sw = match s.get("methods").and_then(|m| m.get("spectral-weighted")) { Some(x) => x, None => continue };
                    let chosen = sw.get("chosen_counts").and_then(Value::as_object).map(|o| o.iter().map(|(k, v)| format!("{} ×{}", k, v.as_u64().unwrap_or(0))).collect::<Vec<_>>().join("; ")).unwrap_or_default();
                    tbl.push(vec![s.get("id").and_then(Value::as_str).unwrap_or("").to_string(), chosen, f2(vnum(sw, "/snr_db_mean")), signed2(vnum(sw, "/delta_snr_vs_best_mean")), f2(vnum(sw, "/lsd_ew20_db_mean")), signed2(vnum(sw, "/delta_lsd_vs_best_mean"))]);
                }
                md.push_str(&md_table(&["set", "chosen pair", "SNR", "ΔSNR vs best", "EW-LSD", "ΔLSD vs best"], &tbl));
                md.push('\n');
                if let Some(ov) = syn.pointer("/paired_spectral_minus_waveform/overall") {
                    md.push_str(&format!("Synthetic paired spectral − average: ΔSNR {} dB, ΔEW-LSD {} dB.\n\n", signed2(vnum(ov, "/delta_snr_spectral_minus_avg/mean")), signed2(vnum(ov, "/delta_lsd_spectral_minus_avg/mean"))));
                }
            }
        }
    } else {
        md.push_str("Mix study results are missing. Run `audio-reconstruct mix-study`.\n\n");
    }

    // Real songs.
    md.push_str(&format!("## 4. Real platform songs ({} valid, {} rejected reference(s))\n\n", real_songs.len(), real_rejected.len()));
    if !real.is_null() {
        let songs = real.get("songs").and_then(Value::as_array).cloned().unwrap_or_default();
        md.push_str("Each song is in its own folder under `experiments/real/<id>/` with a copied `reference.flac` and unmodified yt-dlp streams in `copies/`. Every reference is checked against the copies before fusion. A reference that matches a compressed copy too closely is treated as a bad reference: the song is moved to `experiments/real_rejected/` and excluded from all counts and profiles.\n\n");
        if !real_rejected.is_empty() {
            md.push_str("### Rejected references (not used)\n\n");
            let mut rt = Vec::new();
            for r in &real_rejected {
                rt.push(vec![
                    r.get("song").and_then(Value::as_str).unwrap_or("").to_string(),
                    r.get("title").and_then(Value::as_str).unwrap_or("").to_string(),
                    format!("{}", r.get("n_copies").and_then(Value::as_u64).unwrap_or(0)),
                    r.pointer("/reference_check/best_format_id").and_then(Value::as_str).map(|f| format!("fmt{}", f)).unwrap_or_default(),
                    f2(vnum(r, "/reference_check/best_snr_db")),
                    f2(vnum(r, "/reference_check/best_lsd_db")),
                    r.pointer("/reference_check/reason").and_then(Value::as_str).unwrap_or("").to_string(),
                ]);
            }
            md.push_str(&md_table(&["song", "title", "copies", "closest stream", "SNR dB", "EW-LSD ≤20k", "why rejected"], &rt));
            md.push('\n');
        }
        md.push_str("### Downloaded copies\n\n");
        let mut ctbl = Vec::new();
        for s in &songs {
            let sid = s.get("song").and_then(Value::as_str).unwrap_or("");
            for c in s.get("copies").and_then(Value::as_array).into_iter().flatten() {
                let m = c.get("metrics").cloned().unwrap_or(Value::Null);
                ctbl.push(vec![sid.to_string(), c.get("format_id").and_then(Value::as_str).unwrap_or("").to_string(), c.get("family").and_then(Value::as_str).unwrap_or("").to_string(), c.get("profile").and_then(Value::as_str).unwrap_or("").to_string(), f1(vnum(c, "/file_bitrate_kbps")), f2(vnum(&m, "/snr_gain_db")), f2(vnum(&m, "/lsd_ew20_db")), f0(vnum(&m, "/cutoff_hz")), f2(vnum(&m, "/side_snr_db"))]);
            }
        }
        md.push_str(&md_table(&["song", "fmt", "family", "profile", "kbps", "SNR dB", "EW-LSD ≤20k", "cutoff Hz", "side SNR"], &ctbl));
        md.push('\n');

        md.push_str("### Rule and fusion results\n\n");
        let mut ftbl = Vec::new();
        let mut sum_ds = Vec::new(); let mut sum_dl = Vec::new(); let mut avg_ds = Vec::new(); let mut avg_dl = Vec::new();
        for s in &songs {
            let sid = s.get("song").and_then(Value::as_str).unwrap_or("");
            let chosen = s.get("rule_chosen_files").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str()).collect::<Vec<_>>().join(" + ")).unwrap_or_default();
            let best_snr = vnum(s, "/best_single_snr/snr_db");
            let best_lsd = vnum(s, "/best_single_lsd/lsd_ew20_db");
            let best_snr_fmt = s.pointer("/best_single_snr/format_id").and_then(Value::as_str).unwrap_or("");
            let best_lsd_fmt = s.pointer("/best_single_lsd/format_id").and_then(Value::as_str).unwrap_or("");
            let rs = get_fusion(s, "rule_spectral_weighted");
            let ra = get_fusion(s, "rule_waveform_avg");
            let all = get_fusion(s, "all_spectral_weighted");
            if let Some(f) = rs {
                sum_ds.push(vnum(f, "/delta_snr_vs_best_single").unwrap_or(0.0));
                sum_dl.push(vnum(f, "/delta_lsd_vs_best_single").unwrap_or(0.0));
            }
            if let Some(f) = ra {
                avg_ds.push(vnum(f, "/delta_snr_vs_best_single").unwrap_or(0.0));
                avg_dl.push(vnum(f, "/delta_lsd_vs_best_single").unwrap_or(0.0));
            }
            let sid_cell = if sid == ORH_SONG_ID { format!("{} †", sid) } else { sid.to_string() };
            ftbl.push(vec![
                sid_cell,
                chosen,
                format!("fmt{} {}", best_snr_fmt, f2(best_snr)),
                format!("fmt{} {}", best_lsd_fmt, f2(best_lsd)),
                format!("{} ({})", f2(rs.and_then(|f| vnum(f, "/snr_db"))), signed2(rs.and_then(|f| vnum(f, "/delta_snr_vs_best_single")))),
                format!("{} ({})", f2(rs.and_then(|f| vnum(f, "/lsd_ew20_db"))), signed2(rs.and_then(|f| vnum(f, "/delta_lsd_vs_best_single")))),
                format!("{} ({})", f2(ra.and_then(|f| vnum(f, "/snr_db"))), signed2(ra.and_then(|f| vnum(f, "/delta_snr_vs_best_single")))),
                format!("{} ({})", f2(ra.and_then(|f| vnum(f, "/lsd_ew20_db"))), signed2(ra.and_then(|f| vnum(f, "/delta_lsd_vs_best_single")))),
                format!("{} / {}", f2(all.and_then(|f| vnum(f, "/snr_db"))), signed2(all.and_then(|f| vnum(f, "/delta_snr_vs_best_single")))),
            ]);
        }
        md.push_str(&md_table(&["song", "rule-selected copies", "best single SNR (fmt)", "best single EW-LSD (fmt)", "rule spectral SNR (Δbest)", "rule spectral EW-LSD (Δbest)", "rule avg SNR (Δbest)", "rule avg EW-LSD (Δbest)", "all-5 spectral SNR (Δbest)"], &ftbl));
        md.push_str("\n† `OrhLn2XjMa8` (Bully): the reference FLAC has a known decode glitch around 71.9 s. The row covers the aligned overlap and is reported with that caveat (MB-06).\n\n");
        md.push_str("### Rule-fusion output headroom and ≤20 kHz SNR (MB-06)\n\n");
        let mut stbl = Vec::new();
        for s in &songs {
            let sid = s.get("song").and_then(Value::as_str).unwrap_or("");
            let m = get_fusion(s, "rule_spectral_weighted").and_then(|f| f.get("metrics"));
            let flag = if sid == ORH_SONG_ID { "reference decode glitch †".to_string() } else { String::new() };
            let pct = vnum(m.unwrap_or(&Value::Null), "/clipped_share_gt_099").map(|v| format!("{:.4}%", v * 100.0));
            stbl.push(vec![
                sid.to_string(),
                f2(m.and_then(|x| vnum(x, "/snr_gain_db"))),
                f2(m.and_then(|x| vnum(x, "/snr_20k_db"))),
                f2(m.and_then(|x| vnum(x, "/lsd_ew20_db"))),
                f2(m.and_then(|x| vnum(x, "/peak_dbfs"))),
                f2(m.and_then(|x| vnum(x, "/true_peak_dbfs"))),
                pct.unwrap_or_else(|| "–".into()),
                flag,
            ]);
        }
        md.push_str(&md_table(&["song", "full-band SNR dB", "SNR ≤20 kHz dB", "EW-LSD ≤20 kHz", "sample peak dBFS", "true peak dBFS", "samples >0.99", "flag"], &stbl));
        md.push_str("\nPeak values describe the raw fusion output before the production peak guard. SNR and EW-LSD are computed after optimal gain matching. `SNR ≤20 kHz` uses the same 2048-bin f32 STFT as EW-LSD, so it shares the EW-LSD band limit and f32 roundoff floor; the 20–24 kHz band is listed separately in each song's JSON bands.\n\n");
        md.push_str(&format!("Mean rule-spectral delta vs best single: ΔSNR {} dB, ΔEW-LSD {} dB. Mean rule-average delta: ΔSNR {} dB, ΔEW-LSD {} dB. Positive SNR is better; negative EW-LSD is better. All songs in this table passed the reference-leak check. Real streams from one platform video can still share one master, so this is not an estimate of independent internet copies.\n\n", signed2(mean(&sum_ds)), signed2(mean(&sum_dl)), signed2(mean(&avg_ds)), signed2(mean(&avg_dl))));
        let mut special = Vec::new();
        for s in &songs {
            let sid = s.get("song").and_then(Value::as_str).unwrap_or("");
            for f in s.get("fusions").and_then(Value::as_array).into_iter().flatten() {
                if f.get("base_name").and_then(Value::as_str) == Some("rule_spectral_weighted") && vnum(f, "/delta_snr_vs_best_single").unwrap_or(0.0) < -5.0 {
                    special.push(format!("`{}` ({}): rule fusion ΔSNR {} dB, ΔEW-LSD {} dB versus best single", sid, s.get("title").and_then(Value::as_str).unwrap_or(""), signed2(vnum(f, "/delta_snr_vs_best_single")), signed2(vnum(f, "/delta_lsd_vs_best_single"))));
                }
            }
        }
        if !special.is_empty() {
            md.push_str("Strong negative cases: ");
            md.push_str(&special.join("; "));
            md.push_str(". Check whether one stream already matches the reference before blending.\n\n");
        }
    } else {
        md.push_str("Real results are missing. Run `audio-reconstruct real-study`.\n\n");
    }

    // ViSQOL fusion results (optional external measurement).
    md.push_str("## 5. ViSQOL on blending\n\n");
    if !visqol.is_null() {
        if let Some(entries) = visqol.get("entries").and_then(Value::as_array) {
            let mut tbl = Vec::new();
            for e in entries {
                tbl.push(vec![
                    e.get("group").and_then(Value::as_str).unwrap_or("").to_string(),
                    e.get("label").and_then(Value::as_str).unwrap_or("").to_string(),
                    format!("{}", e.get("n").and_then(Value::as_u64).unwrap_or(0)),
                    f2(vnum(e, "/mos_mean")),
                    e.get("notes").and_then(Value::as_str).unwrap_or("").to_string(),
                ]);
            }
            md.push_str(&md_table(&["group", "method", "n", "ViSQOL MOS", "notes"], &tbl));
            md.push('\n');
        }
        if let Some(comps) = visqol.get("comparisons").and_then(Value::as_array) {
            let mut tbl = Vec::new();
            for c in comps {
                tbl.push(vec![
                    c.get("group").and_then(Value::as_str).unwrap_or("").to_string(),
                    c.get("contrast").and_then(Value::as_str).unwrap_or("").to_string(),
                    signed2(vnum(c, "/mean_delta")),
                    signed2(vnum(c, "/median_delta")),
                    c.get("wins").and_then(Value::as_str).unwrap_or("").to_string(),
                ]);
            }
            md.push_str(&md_table(&["group", "contrast", "mean MOS delta", "median MOS delta", "wins"], &tbl));
            md.push('\n');
        }
        md.push_str("ViSQOL is a perceptual estimate, not a listening test. A positive delta means the first method in the contrast scored higher.\n\n");
    } else {
        md.push_str("ViSQOL scores for the blend comparison are not present in this run. The old ViSQOL run covered only the neural/AudioSR subset. Run the optional ViSQOL check and store `experiments/validation/results/visqol_fusion.json` before regenerating this report.\n\n");
    }
    md.push_str("### Blind listening test\n\n");
    if !listening.is_null() {
        md.push_str(&format!("`experiments/listening/index.html` is a self-contained blind page with {} controlled test tracks, {} s clips from {} s, and hidden A/B order. Each track has a reference clip plus the spectral-weighted and simple-average blends (exact-rule MP3+Opus pair). `experiments/listening/answer_key.json` reveals the A/B mapping and must stay unopened until listeners finish. The page downloads answers as JSON; responses are not collected yet.\n\n", listening.get("n_tracks").and_then(Value::as_u64).unwrap_or(0), listening.get("clip_seconds").and_then(Value::as_f64).unwrap_or(0.0), listening.get("clip_start_s").and_then(Value::as_f64).unwrap_or(0.0)));
    } else {
        md.push_str("No blind listening page has been generated yet. Run `audio-reconstruct listening-test`.\n\n");
    }

    // Old hybrid + neural.
    md.push_str("## 6. Earlier low-blend and neural tests (historical)\n\n");
    if !hybrid.is_null() {
        if let Some(t) = hybrid.pointer("/splits/test") {
            md.push_str(&format!("- Old raw-copy low blend (test split, n={}): spectral-weighted SNR {} dB / EW-LSD {} dB; old hybrid SNR {} dB / EW-LSD {} dB. Hybrid minus spectral: ΔSNR {} dB (95% CI [{}, {}]), ΔEW-LSD {} dB (95% CI [{}, {}]). The raw low blend hurt, so it stays removed.\n\n",
                t.pointer("/spectral_weighted/n").and_then(Value::as_u64).unwrap_or(0),
                f2(vnum(t, "/spectral_weighted/snr")), f2(vnum(t, "/spectral_weighted/lsd_ew20")),
                f2(vnum(t, "/hybrid/snr")), f2(vnum(t, "/hybrid/lsd_ew20")),
                signed2(vnum(t, "/hybrid_minus_spectral_snr_delta/mean")),
                f2(t.pointer("/hybrid_minus_spectral_snr_delta/ci95/0").and_then(Value::as_f64)), f2(t.pointer("/hybrid_minus_spectral_snr_delta/ci95/1").and_then(Value::as_f64)),
                signed2(vnum(t, "/hybrid_minus_spectral_lsd_ew20_delta/mean")),
                f2(t.pointer("/hybrid_minus_spectral_lsd_ew20_delta/ci95/0").and_then(Value::as_f64)), f2(t.pointer("/hybrid_minus_spectral_lsd_ew20_delta/ci95/1").and_then(Value::as_f64))));
        }
    }
    if !neural.is_null() {
        let vrows = neural_visqol.get("rows").and_then(Value::as_array).cloned().unwrap_or_default();
        let mut tbl = Vec::new();
        if let Some(obj) = neural.as_object() {
            for (key, v) in obj {
                let parts: Vec<&str> = key.splitn(2, '|').collect();
                if parts.len() != 2 { continue; }
                let codec = parts[0];
                let method = parts[1];
                let vig = vrows.iter().find(|r| r.get("codec").and_then(Value::as_str) == Some(codec) && r.get("method").and_then(Value::as_str) == Some(method));
                tbl.push(vec![codec.to_string(), method.to_string(), format!("{}", v.get("n").and_then(Value::as_u64).unwrap_or(0)), f2(vnum(v, "/snr")), f2(vnum(v, "/lsd_ew20")), f2(vnum(v, "/side_snr")), f2(vig.and_then(|r| vnum(r, "/visqol_mos_mean"))), vig.and_then(|r| r.get("wins_vs_codec_input")).and_then(Value::as_u64).map(|x| format!("{}/{}", x, v.get("n").and_then(Value::as_u64).unwrap_or(0))).unwrap_or_default()]);
            }
        }
        md.push_str("AudioSR was removed after the neural test: it lost to the codec input on ViSQOL for every tested clip and collapsed stereo to mono. Overtone stays separate/experimental.\n\n");
        md.push_str(&md_table(&["codec", "method", "n", "SNR dB", "EW-LSD ≤20k", "side SNR", "ViSQOL MOS", "wins vs input"], &tbl));
        md.push_str("\nThese neural results are historical; they are not part of the active pipeline.\n\n");
    }

    // Caveats and next steps.
    md.push_str("## 7. Limits and next steps\n\n");
    md.push_str("- **Real streams are not independent masters.** Streams from one YouTube video are often encoded from the same platform master, so real gains can be smaller than the controlled test. A reference that matches a copy too closely is rejected automatically and excluded; see the rejected-reference table above.\n");
    md.push_str("- **One real song has an edit/offset mismatch.** `RJzS9DuzalA` (Kaancepts 2) reference is 12.8 s longer and starts 2.34 s after the streams (reference has trailing silence and a different start edit). The Rust aligner searches ±6 s and crops to the overlap; its metrics are valid for that overlap but the edit difference remains a real-world caveat.\n");
    md.push_str("- **Cutoff is not a quality measure.** Opus at low bitrate can show a wider measured cutoff than at high bitrate. Selection uses EW-LSD for the high role; cutoff is shown only as a bandwidth check.\n");
    md.push_str("- **Format ranks are matched.** Controlled tables compare at 128k and 160k separately, with AAC ffmpeg and AAC FDK split out.\n");
    md.push_str("- **Metric scope (MB-06).** Full-band SNR is now reported beside SNR ≤20 kHz and EW-LSD ≤20 kHz in the JSON; sample peak, 4x true peak and share of samples above 0.99 are recorded for every evaluated output. Raw real-song rule blends exceed full scale and rely on the production peak guard. The Orh row carries a reference-glitch flag.\n");
    md.push_str("- **No listening responses yet.** A 6-track blind A/B page is ready at `experiments/listening/index.html`; collect responses before trusting small ViSQOL or LSD differences. A simple average is a strong baseline, so compare against it in every new test.\n");
    md.push_str("- **Next data to collect:** blind listening responses, independent copies (different uploads, CD rips, remasters), and more genres. Rerun `audio-reconstruct full-report` after each study.\n\n");

    // Artifacts/commands.
    md.push_str("## 8. Artifacts and Rust commands\n\n");
    let mut atbl = Vec::new();
    for (name, path) in [
        ("Controlled metrics", METRICS_PATH),
        ("Active profiles", PROFILES_PATH),
        ("Real results", REAL_RESULTS_PATH),
        ("Mix study", MIX_PATH),
        ("Low-band held-out test", "research/experiments/lowband-heldout-results.json"),
        ("Real song folders", "experiments/real/"),
        ("Rejected reference folders", "experiments/real_rejected/"),
        ("Synthetic sample", "experiments/studies/synthetic/"),
        ("ViSQOL fusion (external)", VISQOL_FUSION_PATH),
        ("Blind listening page", "experiments/listening/index.html"),
        ("Blind listening manifest", "experiments/listening/manifest.json"),
    ] {
        let (bytes, hash) = if path.ends_with('/') {
            ("–".to_string(), "–".to_string())
        } else if Path::new(path).is_file() {
            let b = fs::metadata(path).map(|m| m.len()).unwrap_or(0).to_string();
            let h = sha256_file_pub(Path::new(path)).map(|x| x.chars().take(16).collect::<String>()).unwrap_or_default();
            (b, h)
        } else { ("missing".to_string(), "–".to_string()) };
        atbl.push(vec![name.to_string(), format!("`{}`", path), bytes, hash]);
    }
    md.push_str(&md_table(&["artifact", "path", "bytes", "sha256 prefix"], &atbl));
    md.push_str("\nReproduce with the research binary (`audio-lab`):\n\n```bash\naudio-lab ingest --id SONG_ID --url URL --reference FILE.flac\naudio-lab real-study\naudio-lab mix-study --seconds 20 --threads 8\naudio-lab mix-study --from-rows\naudio-lab lowband-heldout\naudio-lab profiles\naudio-lab full-report\n```\n\n");

    write_atomic(&outputs.out_md, md.as_bytes())?;
    let html = html_page("Audio reconstruction validation and real-copy report", &md_to_html(&md));
    write_atomic(&outputs.out_html, html.as_bytes())?;
    if outputs.repo_artifacts {
        write_atomic(Path::new(PROFILE_HTML), html.as_bytes())?;
        let manifest = serde_json::json!({
            "generated_at": now,
            "tool": "audio-lab full-report (Rust)",
            "reports": {"markdown": REPORT_MD, "html": REPORT_HTML, "profiles_html": PROFILE_HTML},
            "inputs": {
                "metrics_sha256": sha256_file_pub(Path::new(METRICS_PATH)).ok(),
                "profiles_sha256": sha256_file_pub(Path::new(PROFILES_PATH)).ok(),
                "real_results_sha256": sha256_file_pub(Path::new(REAL_RESULTS_PATH)).ok(),
                "mix_study_sha256": sha256_file_pub(Path::new(MIX_PATH)).ok(),
                "visqol_fusion_sha256": sha256_file_pub(Path::new(VISQOL_FUSION_PATH)).ok(),
            },
            "markdown_bytes": md.len(),
            "html_bytes": html.len(),
        });
        write_atomic(Path::new(MANIFEST_PATH), (serde_json::to_string_pretty(&manifest).unwrap() + "\n").as_bytes())?;
        println!("wrote {} ({} bytes), {} ({} bytes), {}", outputs.out_md.display(), md.len(), outputs.out_html.display(), html.len(), PROFILE_HTML);
    } else {
        println!("wrote {} ({} bytes), {} ({} bytes); custom outputs only (profile HTML and manifest not touched)", outputs.out_md.display(), md.len(), outputs.out_html.display(), html.len());
    }
    Ok(())
}

pub fn run_full_report(args: &[String]) -> Result<(), String> {
    run(args)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sargs(items: &[&str]) -> Vec<String> {
        items.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn parse_outputs_defaults_to_repo_artifacts() {
        let o = parse_report_outputs(&[]).unwrap();
        assert_eq!(o.out_md, Path::new(REPORT_MD));
        assert_eq!(o.out_html, Path::new(REPORT_HTML));
        assert!(o.repo_artifacts);
    }

    #[test]
    fn parse_outputs_honors_custom_flags() {
        let o = parse_report_outputs(&sargs(&["--out-md", "/tmp/a.md", "--out-html=/tmp/a.html"])).unwrap();
        assert_eq!(o.out_md, Path::new("/tmp/a.md"));
        assert_eq!(o.out_html, Path::new("/tmp/a.html"));
        assert!(!o.repo_artifacts);
        let one = parse_report_outputs(&sargs(&["--out-md=/tmp/only.md"])).unwrap();
        assert_eq!(one.out_html, Path::new(REPORT_HTML));
        assert!(!one.repo_artifacts);
        assert!(parse_report_outputs(&sargs(&["--bogus"])).is_err());
        assert!(parse_report_outputs(&sargs(&["--out-md"])).is_err());
    }

    #[test]
    fn guard_rejects_missing_or_empty_inputs() {
        let err = validate_required_inputs(&[], &Value::Null, &Value::Null, &Value::Null, &Value::Null).unwrap_err();
        for needle in [METRICS_PATH, PROFILES_PATH, REAL_RESULTS_PATH, MIX_PATH, VISQOL_FUSION_PATH] {
            assert!(err.contains(needle), "missing {} in error: {}", needle, err);
        }
        let ok_metrics = vec![json!({})];
        let ok_profiles = json!({"all_entries": [{"category": "codec"}]});
        let ok_real = json!({"songs": [{"song": "x"}]});
        let ok_mix = json!({"sets": [{"id": "rule_all_128"}], "paired_spectral_minus_waveform": {"overall": {}}});
        let ok_vq = json!({"entries": [{"group": "g"}]});
        assert!(validate_required_inputs(&ok_metrics, &ok_profiles, &ok_real, &ok_mix, &ok_vq).is_ok());
        let bad_real = json!({"songs": [{"song": "x", "status": "rejected_bad_reference"}]});
        assert!(validate_required_inputs(&ok_metrics, &ok_profiles, &bad_real, &ok_mix, &ok_vq).is_err());
    }

    #[test]
    fn atomic_write_replaces_file_without_leftover_tmp() {
        let dir = std::env::temp_dir().join(format!("waveloom-fullreport-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let target = dir.join("nested").join("out.md");
        write_atomic(&target, b"first").unwrap();
        assert_eq!(fs::read_to_string(&target).unwrap(), "first");
        write_atomic(&target, b"second").unwrap();
        assert_eq!(fs::read_to_string(&target).unwrap(), "second");
        let leftovers: Vec<String> = fs::read_dir(target.parent().unwrap()).unwrap()
            .filter_map(|e| e.ok().map(|e| e.file_name().to_string_lossy().to_string()))
            .filter(|n| n != "out.md")
            .collect();
        assert!(leftovers.is_empty(), "leftover files: {:?}", leftovers);
        let _ = fs::remove_dir_all(&dir);
    }
}
