use crate::audio::{decode, SAMPLE_RATE};
use crate::dsp::{
    aligned_pair, band_names, basic_metrics, detailed_compare, spectrogram_power, BasicMetrics,
    DetailedComparison,
};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

const TEMPLATE: &str = include_str!("../webui/report_template.html");
const FREQ_MIN: f64 = 30.0;
const FREQ_MAX: f64 = 20_000.0;

pub struct ReportOpts {
    pub title: String,
    pub reference: PathBuf,
    pub out: PathBuf,
    pub cols: usize,
    pub rows: usize,
    pub sources: Vec<PathBuf>,
    pub fused: Vec<(String, PathBuf)>,
}

struct TrackData {
    id: String,
    label: String,
    role: String,
    audio_url: String,
    blind: BasicMetrics,
    dc: DetailedComparison,
    spec_db: Vec<Vec<i16>>,
}

fn html_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            _ => out.push(c),
        }
    }
    out
}

fn json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '<' => out.push_str("\\u003c"),
            '>' => out.push_str("\\u003e"),
            '&' => out.push_str("\\u0026"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            _ => out.push(c),
        }
    }
    out.push('"');
    out
}

fn number(v: f64, decimals: usize) -> String {
    if !v.is_finite() {
        return "0".to_string();
    }
    let s = format!("{:.*}", decimals, v);
    if s.starts_with('-') && s.chars().all(|c| c == '-' || c == '0' || c == '.') {
        s[1..].to_string()
    } else {
        s
    }
}

fn spec_to_db(power: &[Vec<f64>], ref_peak: f64) -> Vec<Vec<i16>> {
    power
        .iter()
        .map(|row| {
            row.iter()
                .map(|&p| {
                    let db = if p > 0.0 {
                        10.0 * (p / ref_peak.max(1e-20)).log10()
                    } else {
                        -100.0
                    };
                    db.clamp(-90.0, 15.0).round() as i16
                })
                .collect()
        })
        .collect()
}

fn write_spec_json(out: &mut String, spec: &[Vec<i16>]) {
    out.push('[');
    for (ri, row) in spec.iter().enumerate() {
        if ri > 0 {
            out.push(',');
        }
        out.push('[');
        for (ci, v) in row.iter().enumerate() {
            if ci > 0 {
                out.push(',');
            }
            let _ = write!(out, "{}", v);
        }
        out.push(']');
    }
    out.push(']');
}

fn blind_json(b: &BasicMetrics) -> String {
    format!(
        "{{\"rms_dbfs\":{},\"peak_dbfs\":{},\"crest_db\":{},\"clipped_pct\":{},\"stereo_corr\":{},\"quiet_rms_dbfs\":{},\"bandwidth_95_hz\":{},\"bandwidth_999_hz\":{},\"cutoff_hz\":{},\"centroid_hz\":{},\"hf_above_16k_pct\":{}}}",
        number(b.rms_dbfs, 2),
        number(b.peak_dbfs, 2),
        number(b.crest_db, 2),
        number(b.clipped_pct, 3),
        number(b.stereo_corr, 3),
        number(b.quiet_rms_dbfs, 2),
        number(b.bandwidth_95_hz, 0),
        number(b.bandwidth_999_hz, 0),
        number(b.cutoff_hz, 0),
        number(b.centroid_hz, 0),
        number(b.hf_above_16k_pct, 3),
    )
}

fn absolute_norm(p: &Path) -> PathBuf {
    let joined = if p.is_absolute() {
        p.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| PathBuf::from("."))
            .join(p)
    };
    let mut out = PathBuf::new();
    for comp in joined.components() {
        match comp {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                out.pop();
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

fn url_encode_path(s: &str) -> String {
    let mut out = String::new();
    for b in s.bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'/' | b'-' | b'_' | b'.' | b'~') {
            out.push(b as char);
        } else {
            let _ = write!(out, "%{:02X}", b);
        }
    }
    out
}

fn relative_url(from_dir: &Path, target: &Path) -> String {
    let from_abs = absolute_norm(from_dir);
    let target_abs = absolute_norm(target);
    let from_parts: Vec<String> = from_abs
        .components()
        .map(|c| c.as_os_str().to_string_lossy().to_string())
        .collect();
    let target_parts: Vec<String> = target_abs
        .components()
        .map(|c| c.as_os_str().to_string_lossy().to_string())
        .collect();
    let mut common = 0usize;
    while common < from_parts.len()
        && common < target_parts.len()
        && from_parts[common] == target_parts[common]
    {
        common += 1;
    }
    let mut parts: Vec<String> = Vec::new();
    for _ in common..from_parts.len() {
        parts.push("..".to_string());
    }
    for p in &target_parts[common..] {
        parts.push(p.clone());
    }
    if parts.is_empty() {
        return url_encode_path(
            &target_abs
                .file_name()
                .map(|s| s.to_string_lossy().to_string())
                .unwrap_or_else(|| "audio".to_string()),
        );
    }
    url_encode_path(&parts.join("/"))
}

fn label_for(path: &Path) -> String {
    path.file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| path.display().to_string())
}

pub fn run(opts: ReportOpts) -> Result<(), String> {
    if !opts.reference.is_file() {
        return Err(format!(
            "reference file not found: {}",
            opts.reference.display()
        ));
    }
    if opts.sources.is_empty() && opts.fused.is_empty() {
        return Err("report needs at least one source copy".into());
    }
    if opts.cols < 20 || opts.cols > 1200 || opts.rows < 10 || opts.rows > 240 {
        return Err("--cols must be 20..1200 and --rows must be 10..240".into());
    }

    println!("Decoding reference: {}", opts.reference.display());
    let ref_audio = decode(&opts.reference, None)?;
    let ref_blind = basic_metrics(&ref_audio);
    let duration_s = ref_audio.frames() as f64 / SAMPLE_RATE as f64;
    let ref_mono = ref_audio.mono();
    let ref_spec = spectrogram_power(
        &ref_mono,
        duration_s,
        opts.cols,
        opts.rows,
        FREQ_MIN,
        FREQ_MAX,
    );
    let ref_peak = ref_spec
        .power
        .iter()
        .flat_map(|row| row.iter())
        .fold(0.0f64, |a, &b| a.max(b))
        .max(1e-20);
    let ref_spec_db = spec_to_db(&ref_spec.power, ref_peak);

    let out_abs = absolute_norm(&opts.out);
    let out_dir = out_abs
        .parent()
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| PathBuf::from("."));
    if let Some(parent) = out_abs.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("could not create {}: {}", parent.display(), e))?;
    }
    let ref_url = relative_url(&out_dir, &opts.reference);

    let mut entries: Vec<(String, String, PathBuf)> = Vec::new();
    for p in &opts.sources {
        entries.push((label_for(p), "source".to_string(), p.clone()));
    }
    for (label, path) in &opts.fused {
        entries.push((label.clone(), "fused".to_string(), path.clone()));
    }

    let mut tracks: Vec<TrackData> = Vec::new();
    for (idx, (label, role, path)) in entries.into_iter().enumerate() {
        println!("Analyzing {}: {}", role, path.display());
        let audio = decode(&path, None)?;
        let blind = basic_metrics(&audio);
        let dc = detailed_compare(&ref_audio, &audio)?;
        let (_, est_al, _) = aligned_pair(&ref_audio, &audio)?;
        let est_mono: Vec<f32> = est_al
            .mono()
            .iter()
            .map(|&x| (x as f64 * dc.gain) as f32)
            .collect();
        let spec = spectrogram_power(
            &est_mono,
            duration_s,
            opts.cols,
            opts.rows,
            FREQ_MIN,
            FREQ_MAX,
        );
        let spec_db = spec_to_db(&spec.power, ref_peak);
        let audio_url = relative_url(&out_dir, &path);
        tracks.push(TrackData {
            id: format!("t{}", idx),
            label,
            role,
            audio_url,
            blind,
            dc,
            spec_db,
        });
    }

    // Build JSON data.
    let bands = band_names();
    let mut json = String::new();
    json.push('{');
    let _ = write!(json, "\"title\":{},", json_str(&opts.title));
    let _ = write!(json, "\"duration_s\":{},", number(duration_s, 3));
    let _ = write!(
        json,
        "\"rows\":{},\"cols\":{},\"freq_min\":{},\"freq_max\":{},",
        opts.rows,
        opts.cols,
        number(FREQ_MIN, 0),
        number(FREQ_MAX, 0)
    );
    json.push_str("\"bands\":[");
    for (i, &(name, lo, hi)) in bands.iter().enumerate() {
        if i > 0 {
            json.push(',');
        }
        let _ = write!(
            json,
            "{{\"name\":{},\"low_hz\":{},\"high_hz\":{}}}",
            json_str(name),
            number(lo, 0),
            number(hi, 0)
        );
    }
    json.push_str("],");
    let _ = write!(
        json,
        "\"reference\":{{\"label\":{},\"audio\":{},\"blind\":{},\"spec\":",
        json_str(&format!("Reference: {}", label_for(&opts.reference))),
        json_str(&ref_url),
        blind_json(&ref_blind)
    );
    write_spec_json(&mut json, &ref_spec_db);
    json.push_str("},");

    json.push_str("\"tracks\":[");
    for (ti, t) in tracks.iter().enumerate() {
        if ti > 0 {
            json.push(',');
        }
        json.push('{');
        let _ = write!(
            json,
            "\"id\":{},\"label\":{},\"role\":{},\"audio\":{},",
            json_str(&t.id),
            json_str(&t.label),
            json_str(&t.role),
            json_str(&t.audio_url)
        );
        let _ = write!(
            json,
            "\"lag_ms\":{},\"gain_db\":{},\"raw_snr_db\":{},\"snr_db\":{},\"lsd_db\":{},",
            number(t.dc.lag as f64 * 1000.0 / SAMPLE_RATE as f64, 2),
            number(20.0 * t.dc.gain.log10(), 2),
            number(t.dc.snr_db, 2),
            number(t.dc.snr_gain_db, 2),
            number(t.dc.lsd_db, 2)
        );
        let _ = write!(json, "\"blind\":{},", blind_json(&t.blind));
        json.push_str("\"bands\":[");
        for (bi, b) in t.dc.bands.iter().enumerate() {
            if bi > 0 {
                json.push(',');
            }
            let _ = write!(
                json,
                "{{\"snr_db\":{},\"lsd_db\":{}}}",
                number(b.snr_db, 2),
                number(b.lsd_db, 2)
            );
        }
        json.push_str("],\"band_segments\":[");
        for (bi, row) in t.dc.band_segments.iter().enumerate() {
            if bi > 0 {
                json.push(',');
            }
            json.push('[');
            for (si, bs) in row.iter().enumerate() {
                if si > 0 {
                    json.push(',');
                }
                let _ = write!(
                    json,
                    "{{\"snr_db\":{},\"lsd_db\":{}}}",
                    number(bs.snr_db, 2),
                    number(bs.lsd_db, 2)
                );
            }
            json.push(']');
        }
        json.push_str("],\"segments\":[");
        for (si, s) in t.dc.segments.iter().enumerate() {
            if si > 0 {
                json.push(',');
            }
            let _ = write!(
                json,
                "{{\"start_s\":{},\"end_s\":{},\"snr_db\":{},\"lsd_db\":{}}}",
                number(s.start_s, 2),
                number(s.end_s, 2),
                number(s.snr_db, 2),
                number(s.lsd_db, 2)
            );
        }
        json.push_str("],\"spec\":");
        write_spec_json(&mut json, &t.spec_db);
        json.push('}');
    }
    json.push_str("]}");

    let html = TEMPLATE
        .replace("__REPORT_DATA__", &json)
        .replace("__TITLE__", &html_escape(&opts.title));
    std::fs::write(&out_abs, html)
        .map_err(|e| format!("could not write {}: {}", out_abs.display(), e))?;

    println!("Wrote report: {}", out_abs.display());
    for t in &tracks {
        println!(
            "  [{}] {}: gain SNR {:.2} dB, LSD {:.2} dB, lag {:.2} ms",
            t.role,
            t.label,
            t.dc.snr_gain_db,
            t.dc.lsd_db,
            t.dc.lag as f64 * 1000.0 / SAMPLE_RATE as f64
        );
    }
    Ok(())
}
