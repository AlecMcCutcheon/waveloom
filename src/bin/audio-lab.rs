use audio_reconstruct::{
    audio, dsp, full_report, fuse, ingest, listening, null_test, open_study, profiles, refblend,
    report, study, synthetic,
};

use audio::{decode, encode_flac, probe, write_wav_f32, Audio, SAMPLE_RATE};
use dsp::{align_sources, basic_metrics, compare, BasicMetrics};
use fuse::{fuse_sources, Method};
use std::path::{Path, PathBuf};

const USAGE: &str = "\
audio-lab - research, validation and reporting tools for WaveLoom

USAGE:
  audio-lab analyze [--seconds N] <file...>
  audio-lab reconstruct [options] <file...>
  audio-lab report --reference REF --out report.html [options] <source files...>
  audio-lab ingest --url URL --reference REF [--id ID] [--out-root DIR]
  audio-lab real-study [--out-root DIR] [--out results.json]
  audio-lab mix-study [--seconds N] [--threads N] [--out mix.json] [--from-rows]
  audio-lab lowband-heldout [--seconds N] [--threads N] [--cutoffs LIST] [--out FILE]
  audio-lab open-study --audio-root DIR [--manifest FILE] [--profiles FILE] [--seconds N] [--threads N] [--out FILE]
  audio-lab profiles
  audio-lab profile-reconstruct --profiles FILE --out-dir DIR copies...
  audio-lab full-report [--out-md FILE] [--out-html FILE]
  audio-lab listening-test [--out-dir DIR] [--tracks N] [--seconds N] [--start N]
  audio-lab listening-test-real [--out-dir DIR] [--seconds N] [--start N] [--results FILE]
  audio-lab null-test [--out-dir DIR] [--seconds N] [--start N] [--results FILE]
  audio-lab refblend [--datasets LIST] [--split all|dev|test] [--seconds N] [--real-seconds N] [--real-start N] [--threads N] [--out FILE] [--real-root DIR] [--only ID] [--write-dir DIR] [--no-eval] [--no-songs]

RECONSTRUCT OPTIONS:
  --out FILE.wav       Output WAV path (default: reconstructed.wav)
  --flac               Also write a FLAC copy next to the WAV
  --method NAME        waveform-avg | spectral-avg | spectral-weighted |
                       spectral-median | spectral-fuse (default: spectral-avg)
  --seconds N          Only process the first N seconds of each input
  --reference FILE     Optional lossless reference for LSD/SNR comparison
  --holdout            Test each copy against a fusion of the other copies
  -h, --help           Show this help

REPORT OPTIONS:
  --reference FILE     Lossless reference audio (required)
  --out FILE.html      Output HTML report (default: report.html)
  --title TEXT         Report title
  --fused LABEL=FILE   Add a fused output track; repeat for more outputs
  --cols N             Spectrogram time columns (default: 480)
  --rows N             Spectrogram frequency rows (default: 120)

All inputs are decoded to 48 kHz stereo float through ffmpeg.
";

fn label_for(path: &Path) -> String {
    path.file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| path.display().to_string())
}

fn fmt1(v: f64) -> String {
    format!("{:.1}", v)
}

fn fmt2(v: f64) -> String {
    format!("{:.2}", v)
}

fn fmt_hz(v: f64) -> String {
    format!("{:.0}", v)
}

fn print_table(headers: &[&str], rows: &[Vec<String>]) {
    if rows.is_empty() {
        return;
    }
    let mut widths: Vec<usize> = headers.iter().map(|h| h.chars().count()).collect();
    for row in rows {
        for (i, cell) in row.iter().enumerate() {
            widths[i] = widths[i].max(cell.chars().count());
        }
    }
    let print_line = |cells: &[String]| {
        let mut line = String::new();
        for (i, cell) in cells.iter().enumerate() {
            if i > 0 {
                line.push_str("  ");
            }
            line.push_str(&format!("{:<width$}", cell, width = widths[i]));
        }
        println!("{}", line.trim_end());
    };
    let header_cells: Vec<String> = headers.iter().map(|s| s.to_string()).collect();
    print_line(&header_cells);
    let sep = widths
        .iter()
        .map(|w| "-".repeat(*w))
        .collect::<Vec<_>>()
        .join("  ");
    println!("{}", sep);
    for row in rows {
        print_line(row);
    }
}

fn metric_row(label: &str, m: &BasicMetrics) -> Vec<String> {
    vec![
        label.to_string(),
        fmt1(m.rms_dbfs),
        fmt1(m.peak_dbfs),
        fmt1(m.crest_db),
        fmt2(m.clipped_pct),
        fmt2(m.stereo_corr),
        fmt1(m.quiet_rms_dbfs),
        fmt_hz(m.bandwidth_95_hz),
        fmt_hz(m.bandwidth_999_hz),
        fmt_hz(m.cutoff_hz),
        fmt2(m.hf_above_16k_pct),
        fmt_hz(m.centroid_hz),
    ]
}

fn print_metrics_table(rows: Vec<Vec<String>>) {
    let headers = [
        "Signal",
        "RMS dB",
        "Peak dB",
        "Crest dB",
        "Clip %",
        "L/R corr",
        "Quiet dB",
        "BW95 Hz",
        "BW99.9 Hz",
        "Cutoff Hz",
        ">16k %",
        "Centroid Hz",
    ];
    print_table(&headers, &rows);
}

fn analyze_cmd(files: &[PathBuf], seconds: Option<f64>) -> Result<(), String> {
    if files.is_empty() {
        return Err("analyze needs at least one audio file".into());
    }
    let mut info_rows = Vec::new();
    let mut metric_rows = Vec::new();
    for path in files {
        let info = probe(path);
        let audio = decode(path, seconds)?;
        let metrics = basic_metrics(&audio);
        let label = label_for(path);
        let duration = if info.duration > 0.0 {
            info.duration
        } else {
            audio.frames() as f64 / SAMPLE_RATE as f64
        };
        let rate = if info.sample_rate == "?" && info.channels == "?" {
            "?".to_string()
        } else {
            format!("{}/{}", info.sample_rate, info.channels)
        };
        info_rows.push(vec![
            label.clone(),
            info.codec.clone(),
            rate,
            info.bitrate_kbps(),
            format!("{:.2}", duration),
        ]);
        metric_rows.push(metric_row(&label, &metrics));
    }
    print_table(
        &["File", "Codec", "Rate/Ch", "File kbps", "Duration s"],
        &info_rows,
    );
    println!();
    print_metrics_table(metric_rows);
    println!();
    println!("Blind indicators only: higher bandwidth or lower noise does not prove closer sound.");
    if seconds.is_some() {
        println!("Metrics were measured on the first {:.1} seconds only.", seconds.unwrap());
    }
    Ok(())
}

#[derive(Default)]
struct ReconstructOpts {
    out: Option<PathBuf>,
    flac: bool,
    method: Option<Method>,
    seconds: Option<f64>,
    reference: Option<PathBuf>,
    holdout: bool,
    files: Vec<PathBuf>,
}

fn parse_reconstruct(args: &[String]) -> Result<ReconstructOpts, String> {
    let mut opts = ReconstructOpts::default();
    let mut i = 0usize;
    while i < args.len() {
        let arg = &args[i];
        let mut value = |flag: &str| -> Result<String, String> {
            i += 1;
            args.get(i)
                .cloned()
                .ok_or_else(|| format!("{} needs a value", flag))
        };
        if arg == "-h" || arg == "--help" {
            println!("{}", USAGE);
            std::process::exit(0);
        } else if arg == "--out" {
            opts.out = Some(PathBuf::from(value("--out")?));
        } else if let Some(v) = arg.strip_prefix("--out=") {
            opts.out = Some(PathBuf::from(v));
        } else if arg == "--flac" {
            opts.flac = true;
        } else if arg == "--holdout" {
            opts.holdout = true;
        } else if arg == "--method" {
            let v = value("--method")?;
            opts.method = Some(
                Method::parse(&v)
                    .ok_or_else(|| format!("unknown method '{}'", v))?,
            );
        } else if let Some(v) = arg.strip_prefix("--method=") {
            opts.method = Some(
                Method::parse(v).ok_or_else(|| format!("unknown method '{}'", v))?,
            );
        } else if arg == "--seconds" {
            let v = value("--seconds")?;
            let sec: f64 = v
                .parse()
                .map_err(|_| format!("invalid --seconds value '{}'", v))?;
            if sec <= 0.0 {
                return Err("--seconds must be greater than zero".into());
            }
            opts.seconds = Some(sec);
        } else if let Some(v) = arg.strip_prefix("--seconds=") {
            let sec: f64 = v
                .parse()
                .map_err(|_| format!("invalid --seconds value '{}'", v))?;
            if sec <= 0.0 {
                return Err("--seconds must be greater than zero".into());
            }
            opts.seconds = Some(sec);
        } else if arg == "--reference" {
            opts.reference = Some(PathBuf::from(value("--reference")?));
        } else if let Some(v) = arg.strip_prefix("--reference=") {
            opts.reference = Some(PathBuf::from(v));
        } else if arg.starts_with('-') {
            return Err(format!("unknown option '{}'", arg));
        } else {
            opts.files.push(PathBuf::from(arg));
        }
        i += 1;
    }
    Ok(opts)
}

fn reconstruct_cmd(opts: ReconstructOpts) -> Result<(), String> {
    if opts.files.len() < 2 {
        return Err("reconstruct needs at least two source files".into());
    }
    let method = opts.method.unwrap_or(Method::SpectralAvg);
    let mut audios = Vec::with_capacity(opts.files.len());
    let mut labels = Vec::with_capacity(opts.files.len());
    for path in &opts.files {
        audios.push(decode(path, opts.seconds)?);
        labels.push(label_for(path));
    }

    let aligned = align_sources(&audios)?;
    for (i, label) in labels.iter().enumerate() {
        let ms = aligned.lags[i] as f64 * 1000.0 / SAMPLE_RATE as f64;
        println!(
            "  {}: alignment lag {:+.2} ms ({} samples), {} frames",
            label,
            ms,
            aligned.lags[i],
            aligned.sources[i].frames()
        );
    }
    println!(
        "Aligned overlap: {:.2} s ({} frames). Fusion method: {}.",
        aligned.sources[0].frames() as f64 / SAMPLE_RATE as f64,
        aligned.sources[0].frames(),
        method.name()
    );

    let mut output = fuse_sources(&aligned.sources, method)?;
    let peak = output
        .samples
        .iter()
        .map(|s| s.abs())
        .fold(0.0f32, f32::max);
    if peak > 0.99 {
        let gain = 0.98 / peak;
        for s in &mut output.samples {
            *s *= gain;
        }
        println!(
            "Output peak was {:+.2} dBFS; scaled by {:+.2} dB to avoid clipping.",
            20.0 * (peak as f64).log10(),
            20.0 * (gain as f64).log10()
        );
    }
    let out_path = opts
        .out
        .clone()
        .unwrap_or_else(|| PathBuf::from("reconstructed.wav"));
    if let Some(parent) = out_path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent)
                .map_err(|e| format!("could not create {}: {}", parent.display(), e))?;
        }
    }
    write_wav_f32(&out_path, &output)?;
    println!("Wrote WAV: {}", out_path.display());
    if opts.flac {
        let flac_path = out_path.with_extension("flac");
        encode_flac(&out_path, &flac_path)?;
        println!("Wrote FLAC: {}", flac_path.display());
    }

    println!();
    println!("Blind metrics on the aligned overlap:");
    let mut metric_rows = Vec::new();
    for (i, label) in labels.iter().enumerate() {
        metric_rows.push(metric_row(label, &basic_metrics(&aligned.sources[i])));
    }
    metric_rows.push(metric_row("FUSED (output)", &basic_metrics(&output)));
    print_metrics_table(metric_rows);
    println!();
    println!("These are indicators only; they do not prove the output is closer to the lost original.");

    if let Some(ref_path) = opts.reference {
        let reference = decode(&ref_path, opts.seconds)?;
        let mut rows = Vec::new();
        for (i, label) in labels.iter().enumerate() {
            let c = compare(&reference, &aligned.sources[i])?;
            rows.push(vec![
                label.clone(),
                fmt2(c.lag as f64 * 1000.0 / SAMPLE_RATE as f64),
                fmt2(c.snr_db),
                fmt2(c.snr_gain_db),
                fmt2(c.lsd_db),
            ]);
        }
        let c = compare(&reference, &output)?;
        rows.push(vec![
            "FUSED (output)".to_string(),
            fmt2(c.lag as f64 * 1000.0 / SAMPLE_RATE as f64),
            fmt2(c.snr_db),
            fmt2(c.snr_gain_db),
            fmt2(c.lsd_db),
        ]);
        println!();
        println!("Comparison against reference {} (lower LSD is better, higher SNR is better):", ref_path.display());
        print_table(
            &["Signal", "Lag ms", "SNR dB", "Gain-matched SNR dB", "LSD dB"],
            &rows,
        );
    }

    if opts.holdout {
        let k = aligned.sources.len();
        if k < 3 {
            println!();
            println!("Hold-one-out test needs at least 3 sources.");
        } else {
            println!();
            println!("Hold-one-out test: fuse the other copies and compare to the held-out copy.");
            let mut rows = Vec::new();
            let mut better = 0usize;
            for i in 0..k {
                let others: Vec<Audio> = (0..k)
                    .filter(|&j| j != i)
                    .map(|j| aligned.sources[j].clone())
                    .collect();
                let fused = fuse_sources(&others, method)?;
                let fused_cmp = compare(&aligned.sources[i], &fused)?;
                let mut lsd_sum = 0.0f64;
                let mut snr_sum = 0.0f64;
                let mut count = 0usize;
                for j in 0..k {
                    if i == j {
                        continue;
                    }
                    let c = compare(&aligned.sources[i], &aligned.sources[j])?;
                    lsd_sum += c.lsd_db;
                    snr_sum += c.snr_db;
                    count += 1;
                }
                let mean_lsd = lsd_sum / count as f64;
                let mean_snr = snr_sum / count as f64;
                let is_better = fused_cmp.lsd_db < mean_lsd && fused_cmp.snr_db > mean_snr;
                if is_better {
                    better += 1;
                }
                rows.push(vec![
                    labels[i].clone(),
                    fmt2(mean_lsd),
                    fmt2(fused_cmp.lsd_db),
                    fmt2(mean_snr),
                    fmt2(fused_cmp.snr_db),
                    if is_better { "yes".into() } else { "no".into() },
                ]);
            }
            print_table(
                &[
                    "Held-out copy",
                    "Other copies LSD mean",
                    "Fusion LSD",
                    "Other copies SNR mean",
                    "Fusion SNR",
                    "Fusion closer?",
                ],
                &rows,
            );
            println!(
                "Fusion was closer to the held-out copy on {} of {} copies. This checks consistency, not true fidelity.",
                better, k
            );
        }
    }

    Ok(())
}

fn parse_report(args: &[String]) -> Result<report::ReportOpts, String> {
    let mut reference: Option<PathBuf> = None;
    let mut out = PathBuf::from("report.html");
    let mut title = "Multi-copy audio reconstruction report".to_string();
    let mut cols = 480usize;
    let mut rows = 120usize;
    let mut sources: Vec<PathBuf> = Vec::new();
    let mut fused: Vec<(String, PathBuf)> = Vec::new();
    let mut i = 0usize;
    while i < args.len() {
        let arg = &args[i];
        if arg == "-h" || arg == "--help" {
            println!("{}", USAGE);
            std::process::exit(0);
        } else if arg == "--reference" {
            i += 1;
            let v = args.get(i).ok_or_else(|| "--reference needs a value".to_string())?;
            reference = Some(PathBuf::from(v));
        } else if let Some(v) = arg.strip_prefix("--reference=") {
            reference = Some(PathBuf::from(v));
        } else if arg == "--out" {
            i += 1;
            let v = args.get(i).ok_or_else(|| "--out needs a value".to_string())?;
            out = PathBuf::from(v);
        } else if let Some(v) = arg.strip_prefix("--out=") {
            out = PathBuf::from(v);
        } else if arg == "--title" {
            i += 1;
            title = args
                .get(i)
                .cloned()
                .ok_or_else(|| "--title needs a value".to_string())?;
        } else if let Some(v) = arg.strip_prefix("--title=") {
            title = v.to_string();
        } else if arg == "--cols" {
            i += 1;
            let v = args.get(i).ok_or_else(|| "--cols needs a value".to_string())?;
            cols = v
                .parse()
                .map_err(|_| format!("invalid --cols value '{}'", v))?;
        } else if let Some(v) = arg.strip_prefix("--cols=") {
            cols = v
                .parse()
                .map_err(|_| format!("invalid --cols value '{}'", v))?;
        } else if arg == "--rows" {
            i += 1;
            let v = args.get(i).ok_or_else(|| "--rows needs a value".to_string())?;
            rows = v
                .parse()
                .map_err(|_| format!("invalid --rows value '{}'", v))?;
        } else if let Some(v) = arg.strip_prefix("--rows=") {
            rows = v
                .parse()
                .map_err(|_| format!("invalid --rows value '{}'", v))?;
        } else if arg == "--fused" {
            i += 1;
            let v = args
                .get(i)
                .ok_or_else(|| "--fused needs LABEL=FILE".to_string())?;
            let (label, path) = v
                .split_once('=')
                .ok_or_else(|| format!("--fused value must be LABEL=FILE, got '{}'", v))?;
            if label.is_empty() || path.is_empty() {
                return Err("--fused needs a non-empty LABEL and FILE".into());
            }
            fused.push((label.to_string(), PathBuf::from(path)));
        } else if let Some(v) = arg.strip_prefix("--fused=") {
            let (label, path) = v
                .split_once('=')
                .ok_or_else(|| format!("--fused value must be LABEL=FILE, got '{}'", v))?;
            if label.is_empty() || path.is_empty() {
                return Err("--fused needs a non-empty LABEL and FILE".into());
            }
            fused.push((label.to_string(), PathBuf::from(path)));
        } else if arg.starts_with('-') {
            return Err(format!("unknown option '{}'", arg));
        } else {
            sources.push(PathBuf::from(arg));
        }
        i += 1;
    }
    let reference = reference.ok_or_else(|| "report needs --reference FILE".to_string())?;
    if sources.is_empty() && fused.is_empty() {
        return Err("report needs source files and/or --fused tracks".into());
    }
    Ok(report::ReportOpts {
        title,
        reference,
        out,
        cols,
        rows,
        sources,
        fused,
    })
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args[0] == "-h" || args[0] == "--help" {
        println!("{}", USAGE);
        return;
    }
    let result = match args[0].as_str() {
        "analyze" => {
            let mut seconds = None;
            let mut files = Vec::new();
            let mut i = 1usize;
            while i < args.len() {
                if args[i] == "--seconds" {
                    i += 1;
                    let v = args.get(i).cloned().unwrap_or_default();
                    match v.parse::<f64>() {
                        Ok(sec) if sec > 0.0 => seconds = Some(sec),
                        _ => {
                            eprintln!("error: invalid --seconds value '{}'", v);
                            std::process::exit(1);
                        }
                    }
                } else if let Some(v) = args[i].strip_prefix("--seconds=") {
                    match v.parse::<f64>() {
                        Ok(sec) if sec > 0.0 => seconds = Some(sec),
                        _ => {
                            eprintln!("error: invalid --seconds value '{}'", v);
                            std::process::exit(1);
                        }
                    }
                } else if args[i].starts_with('-') {
                    eprintln!("error: unknown option '{}'", args[i]);
                    std::process::exit(1);
                } else {
                    files.push(PathBuf::from(&args[i]));
                }
                i += 1;
            }
            analyze_cmd(&files, seconds)
        }
        "reconstruct" => match parse_reconstruct(&args[1..]) {
            Ok(opts) => reconstruct_cmd(opts),
            Err(e) => Err(e),
        },
        "report" => match parse_report(&args[1..]) {
            Ok(opts) => report::run(opts),
            Err(e) => Err(e),
        },
        "ingest" => ingest::run_ingest(&args[1..]),
        "real-study" => study::run_real_study(&args[1..]),
        "mix-study" => study::run_mix_study(&args[1..]),
        "lowband-heldout" => study::run_lowband_heldout(&args[1..]),
        "open-study" => open_study::run_open_study(&args[1..]),
        "profiles" => profiles::run_profiles(&args[1..]),
        "profile-reconstruct" => profiles::run_profile_reconstruct(&args[1..]),
        "full-report" => full_report::run_full_report(&args[1..]),
        "listening-test" => listening::run_listening_test(&args[1..]),
        "listening-test-real" => listening::run_listening_test_real(&args[1..]),
        "null-test" => null_test::run_null_test(&args[1..]),
        "refblend" => refblend::run_refblend(&args[1..]),
        "make-synthetic" => synthetic::ensure_synthetic_sample().map(|(r, m)| {
            println!("synthetic reference: {}", r.display());
            let mut keys: Vec<_> = m.keys().collect();
            keys.sort();
            for k in keys { println!("  {} -> {}", k, m[k].display()); }
        }),
        other => Err(format!("unknown command '{}'", other)),
    };
    if let Err(err) = result {
        eprintln!("error: {}", err);
        std::process::exit(1);
    }
}
