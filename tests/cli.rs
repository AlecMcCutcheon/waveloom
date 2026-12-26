//! Integration tests for the production and research CLIs.
//!
//! Audio I/O tests use ffmpeg and print a skip notice when it is not installed.
//! Everything else runs with generated WAV files or JSON fixtures only.

use audio_reconstruct::audio::{decode, write_wav_f32, Audio, SAMPLE_RATE};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::time::{SystemTime, UNIX_EPOCH};

fn product_bin() -> &'static str {
    env!("CARGO_BIN_EXE_audio-reconstruct")
}

fn lab_bin() -> &'static str {
    env!("CARGO_BIN_EXE_audio-lab")
}

fn ffmpeg_available() -> bool {
    Command::new("ffmpeg")
        .arg("-version")
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false)
}

struct TempDir(PathBuf);

impl TempDir {
    fn new(tag: &str) -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "waveloom-it-{}-{}-{}",
            tag,
            std::process::id(),
            nanos
        ));
        fs::create_dir_all(&dir).expect("create temp dir");
        TempDir(dir)
    }

    fn path(&self) -> &Path {
        &self.0
    }

    fn join(&self, rel: &str) -> PathBuf {
        self.0.join(rel)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run(bin: &str, args: &[&str], cwd: &Path) -> Output {
    Command::new(bin)
        .args(args)
        .current_dir(cwd)
        .output()
        .unwrap_or_else(|e| panic!("could not run {}: {}", bin, e))
}

fn write_tone(path: &Path, freq: f64, amp: f64, seconds: f64, phase: f64) {
    let frames = (SAMPLE_RATE as f64 * seconds).round() as usize;
    let mut samples = Vec::with_capacity(frames * 2);
    for n in 0..frames {
        let v = (amp
            * (2.0 * std::f64::consts::PI * freq * n as f64 / SAMPLE_RATE as f64 + phase).sin())
            as f32;
        samples.push(v);
        samples.push(v);
    }
    write_wav_f32(path, &Audio { samples }).expect("write test wav");
}

fn peak(audio: &Audio) -> f32 {
    audio.samples.iter().fold(0.0f32, |m, s| m.max(s.abs()))
}

#[test]
fn help_lists_commands() {
    let o = run(product_bin(), &["--help"], Path::new("."));
    assert!(o.status.success());
    let out = String::from_utf8_lossy(&o.stdout);
    assert!(out.contains("average") && out.contains("blend"));

    let o = run(lab_bin(), &["--help"], Path::new("."));
    assert!(o.status.success());
    let out = String::from_utf8_lossy(&o.stdout);
    assert!(out.contains("mix-study"));
    assert!(out.contains("--from-rows"));
    assert!(out.contains("lowband-heldout"));
    assert!(out.contains("open-study"));
    assert!(out.contains("--audio-root"));
    assert!(out.contains("full-report"));

    let o = run(product_bin(), &["average", "--help"], Path::new("."));
    assert!(o.status.success());
    assert!(String::from_utf8_lossy(&o.stdout).contains("average"));

    let o = run(lab_bin(), &["definitely-not-a-command"], Path::new("."));
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("unknown command"));
}

#[test]
fn average_cli_guards_peak_and_writes_decodable_wav() {
    if !ffmpeg_available() {
        eprintln!("skipping average_cli test: ffmpeg not available");
        return;
    }
    let dir = TempDir::new("avg");
    let a = dir.join("a.wav");
    write_tone(&a, 440.0, 0.999, 1.0, 0.0);
    let out = dir.join("out.wav");
    let o = run(
        product_bin(),
        &[
            "average",
            "--flac",
            "--out",
            out.to_str().unwrap(),
            a.to_str().unwrap(),
            a.to_str().unwrap(),
        ],
        dir.path(),
    );
    assert!(o.status.success(), "stderr: {}", String::from_utf8_lossy(&o.stderr));
    assert!(out.is_file());
    let stdout = String::from_utf8_lossy(&o.stdout);
    assert!(stdout.contains("scaled"), "expected peak-guard message: {}", stdout);
    let got = decode(&out, None).expect("decode averaged wav");
    let secs = got.frames() as f64 / SAMPLE_RATE as f64;
    assert!((secs - 1.0).abs() < 0.02, "duration {} s", secs);
    let p = peak(&got);
    assert!(p > 0.97 && p < 0.985, "guarded peak should be near 0.98, got {}", p);
    let flac = dir.join("out.flac");
    assert!(flac.is_file(), "--flac must write a FLAC file");
    let flac_got = decode(&flac, None).expect("decode averaged flac");
    assert!(flac_got.frames() > 0);
    assert!(
        fs::read_dir(dir.path())
            .unwrap()
            .all(|e| !e.unwrap().file_name().to_string_lossy().contains(".tmp-")),
        "temporary output files must not remain"
    );
}

#[test]
fn average_cli_rejects_bad_invocations_without_writing_output() {
    let dir = TempDir::new("avg-bad");
    let out = dir.join("out.wav");
    let o = run(
        product_bin(),
        &[
            "average",
            "--out",
            out.to_str().unwrap(),
            "missing-one.flac",
            "missing-two.flac",
        ],
        dir.path(),
    );
    assert!(!o.status.success());
    assert!(!out.exists(), "failed run must not leave an output file");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(!err.trim().is_empty(), "expected an error message");

    let o = run(product_bin(), &["average", "only-one.wav"], dir.path());
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("at least two input files"));

    let o = run(
        product_bin(),
        &["average", "--seconds", "abc", "a.wav", "b.wav"],
        dir.path(),
    );
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("invalid --seconds"));
}

#[test]
fn blend_cli_runs_config_and_rejects_invalid_configs() {
    if !ffmpeg_available() {
        eprintln!("skipping blend_cli test: ffmpeg not available");
        return;
    }
    let dir = TempDir::new("blend");
    let a = dir.join("a.wav");
    let b = dir.join("b.wav");
    write_tone(&a, 440.0, 0.4, 1.0, 0.0);
    write_tone(&b, 880.0, 0.4, 1.0, 0.0);

    let cfg = dir.join("spectral.json");
    fs::write(
        &cfg,
        r#"{"version":1,"name":"test","method":"spectral-avg","weights":[1.0,1.0],"sources":["a","b"]}"#,
    )
    .unwrap();
    let out = dir.join("mixed.wav");
    let o = run(
        product_bin(),
        &[
            "blend",
            "--config",
            cfg.to_str().unwrap(),
            "--out",
            out.to_str().unwrap(),
            a.to_str().unwrap(),
            b.to_str().unwrap(),
        ],
        dir.path(),
    );
    assert!(o.status.success(), "stderr: {}", String::from_utf8_lossy(&o.stderr));
    let got = decode(&out, None).expect("decode blended wav");
    let secs = got.frames() as f64 / SAMPLE_RATE as f64;
    assert!(secs > 0.5 && secs <= 1.01, "blended duration {} s", secs);
    assert!(got.samples.iter().all(|s| s.is_finite()));
    assert!(peak(&got) > 0.1);

    // Band-weighted config with two bands and a smooth crossover.
    let band_cfg = dir.join("band.json");
    fs::write(
        &band_cfg,
        r#"{"version":1,"name":"band","method":"band-weighted","crossover_hz":200.0,
            "bands":[{"low_hz":0,"high_hz":1000,"weights":[0,1]},{"low_hz":1000,"high_hz":24000,"weights":[1,0]}],
            "sources":["a","b"]}"#,
    )
    .unwrap();
    let band_out = dir.join("band.wav");
    let o = run(
        product_bin(),
        &[
            "blend",
            "--config",
            band_cfg.to_str().unwrap(),
            "--out",
            band_out.to_str().unwrap(),
            a.to_str().unwrap(),
            b.to_str().unwrap(),
        ],
        dir.path(),
    );
    assert!(o.status.success(), "stderr: {}", String::from_utf8_lossy(&o.stderr));
    let band_got = decode(&band_out, None).expect("decode band blend");
    let band_secs = band_got.frames() as f64 / SAMPLE_RATE as f64;
    assert!(band_secs > 0.5 && band_secs <= 1.01, "band blend duration {} s", band_secs);
    assert!(band_got.samples.iter().all(|s| s.is_finite()));

    // Invalid config: one weight for two inputs.
    let bad_cfg = dir.join("bad.json");
    fs::write(
        &bad_cfg,
        r#"{"version":1,"method":"band-weighted","crossover_hz":200.0,
            "bands":[{"low_hz":0,"high_hz":24000,"weights":[1]}],"sources":["a","b"]}"#,
    )
    .unwrap();
    let bad_out = dir.join("bad.wav");
    let o = run(
        product_bin(),
        &[
            "blend",
            "--config",
            bad_cfg.to_str().unwrap(),
            "--out",
            bad_out.to_str().unwrap(),
            a.to_str().unwrap(),
            b.to_str().unwrap(),
        ],
        dir.path(),
    );
    assert!(!o.status.success());
    assert!(!bad_out.exists(), "invalid config must not write output");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("needs 2 values") || err.contains("error"), "stderr: {}", err);

    let o = run(
        product_bin(),
        &["blend", "--out", bad_out.to_str().unwrap(), a.to_str().unwrap(), b.to_str().unwrap()],
        dir.path(),
    );
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("--config"));
}

#[test]
fn open_study_requires_audio_root_and_writes_nothing_on_error() {
    let dir = TempDir::new("open-study");
    let out = dir.join("open.json");
    let help = run(lab_bin(), &["open-study", "--help"], dir.path());
    assert!(help.status.success());
    assert!(String::from_utf8_lossy(&help.stdout).contains("--audio-root"));
    let o = run(
        lab_bin(),
        &["open-study", "--out", out.to_str().unwrap()],
        dir.path(),
    );
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("--audio-root"));
    assert!(!out.exists(), "failed open-study must not write output");

    let bad = dir.join("empty-root");
    fs::create_dir_all(&bad).unwrap();
    let manifest = dir.join("manifest.json");
    fs::write(&manifest, r#"{"tracks": []}"#).unwrap();
    let o = run(
        lab_bin(),
        &[
            "open-study",
            "--audio-root",
            bad.to_str().unwrap(),
            "--manifest",
            manifest.to_str().unwrap(),
            "--out",
            out.to_str().unwrap(),
        ],
        dir.path(),
    );
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("no tracks"));
    assert!(!out.exists());
}

#[test]
fn audio_lab_analyze_works_and_validates_arguments() {
    if !ffmpeg_available() {
        eprintln!("skipping analyze test: ffmpeg not available");
        return;
    }
    let dir = TempDir::new("analyze");
    let a = dir.join("tone.wav");
    write_tone(&a, 1000.0, 0.5, 0.5, 0.0);

    let o = run(
        lab_bin(),
        &["analyze", "--seconds", "0.25", a.to_str().unwrap()],
        dir.path(),
    );
    assert!(o.status.success(), "stderr: {}", String::from_utf8_lossy(&o.stderr));
    let out = String::from_utf8_lossy(&o.stdout);
    assert!(out.contains("RMS") && out.contains("Blind indicators"), "stdout: {}", out);

    let o = run(lab_bin(), &["analyze", "--seconds", "nope", a.to_str().unwrap()], dir.path());
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("invalid --seconds"));

    let o = run(lab_bin(), &["analyze"], dir.path());
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("needs at least one audio file"));

    let o = run(lab_bin(), &["analyze", "missing-file.wav"], dir.path());
    assert!(!o.status.success());
}

fn write_minimal_full_report_inputs(root: &Path) {
    for rel in [
        "experiments/validation/results",
        "experiments/profiles",
        "experiments/real",
        "experiments/studies",
    ] {
        fs::create_dir_all(root.join(rel)).unwrap();
    }
    fs::write(
        root.join("experiments/validation/results/metrics.jsonl"),
        "{\"track_id\":\"t\",\"encode_id\":\"mp3_128\",\"anchor\":false,\"file_bitrate_kbps\":128.0,\"waveform\":{\"snr_gain_db\":20.0,\"snr_side_db\":15.0},\"spectral\":{\"lsd_ew_20k_db\":0.5,\"lsd_ew_16k_db\":0.4,\"cutoff_hz_est\":18000.0},\"transient\":{\"transient_snr_db\":10.0}}\n",
    )
    .unwrap();
    fs::write(
        root.join("experiments/profiles/profiles.json"),
        r#"{
  "n_entries": 1, "n_tracks": 1, "entries_sha256": "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
  "all_entries": [{"category":"codec","source":"controlled_validation_lossy","song":"t","lineage":"t","family":"mp3","target_kbps":128,"lsd_ew20_db":1.0,"cutoff_hz":18000.0,"snr_db":20.0,"bitrate_kbps":128.0,"bands":[{"snr_db":10.0},{"snr_db":10.0},{"snr_db":10.0}]}],
  "family_profiles_128": {"mp3":{"n_entries":1,"low_band_snr_db":10.0,"lsd_ew20_db_mean":1.0,"cutoff_hz_mean":18000.0,"snr_db_mean":20.0,"bitrate_kbps_mean":128.0}},
  "selection_guidance": {"low_band_family_order":["mp3"],"tone_error_family_order":["mp3"]}
}"#,
    )
    .unwrap();
    fs::write(
        root.join("experiments/real/results.json"),
        r#"{"n_songs":1,"n_rejected":0,"songs":[{"song":"s1","title":"T","copies":[],"fusions":[],"rule_chosen_files":[]}],"rejected":[]}"#,
    )
    .unwrap();
    fs::write(
        root.join("experiments/studies/mix_study.json"),
        r#"{
  "n_tracks": 30, "seconds_per_track": 20.0,
  "sets": [{"id":"rule_all_128","kind":"exact_rule","rule":true,"members":["mp3_128","opus_128"],
    "methods":{"spectral-weighted":{"chosen_counts":{"mp3_128+opus_128":30},"snr_db_mean":25.0,"delta_snr_vs_best_mean":1.0,"lsd_ew20_db_mean":0.3,"delta_lsd_vs_best_mean":-0.1,"snr_wins_vs_best":30,"lsd_wins_vs_best":30,"n":30}}}],
  "paired_spectral_minus_waveform": {"overall": {"n_pairs":750,"n_tracks":30,
    "delta_snr_spectral_minus_avg":{"mean":-0.3,"ci95":[-0.32,-0.29],"ci95_track_clustered":[-0.35,-0.27],"spectral_wins":16,"avg_wins":734},
    "delta_lsd_spectral_minus_avg":{"mean":-0.04,"ci95":[-0.043,-0.036],"ci95_track_clustered":[-0.056,-0.026],"spectral_wins":713,"avg_wins":37}}},
  "rule_loto_audit": {"rule_rows_checked":150,"rule_rows_matched":150,"folds":30,"all_matched":true},
  "synthetic": null, "errors": []
}"#,
    )
    .unwrap();
    fs::write(
        root.join("experiments/validation/results/visqol_fusion.json"),
        r#"{"entries":[{"group":"g","label":"l","n":1,"mos_mean":3.0}],"comparisons":[]}"#,
    )
    .unwrap();
}

#[test]
fn full_report_guard_fails_cleanly_and_custom_flags_honor_paths() {
    // Empty working directory: required inputs are missing. Must fail and write nothing.
    let empty = TempDir::new("report-empty");
    let o = run(
        lab_bin(),
        &["full-report", "--out-md", "report.md", "--out-html", "report.html"],
        empty.path(),
    );
    assert!(!o.status.success(), "full-report must fail without required inputs");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("required input"), "stderr: {}", err);
    assert!(!empty.join("report.md").exists());
    assert!(!empty.join("report.html").exists());
    assert!(!empty.join("experiments/validation/VALIDATION_REPORT.md").exists());
    assert!(!empty.join("experiments").exists(), "failed guard must not create repo folders");

    let o = run(lab_bin(), &["full-report", "--bogus"], empty.path());
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("unknown full-report option"));

    // Complete minimal inputs in a temp cwd. Custom flags must write only those two files.
    let root = TempDir::new("report-ok");
    write_minimal_full_report_inputs(root.path());
    let o = run(
        lab_bin(),
        &["full-report", "--out-md", "out/report.md", "--out-html=out/report.html"],
        root.path(),
    );
    assert!(o.status.success(), "stderr: {}", String::from_utf8_lossy(&o.stderr));
    let md = fs::read_to_string(root.join("out/report.md")).expect("custom markdown written");
    let html = fs::read_to_string(root.join("out/report.html")).expect("custom html written");
    assert!(html.contains("<!doctype html>"));
    assert!(md.contains("track-clustered 95% CI"), "clustered CI missing from report");
    assert!(md.contains("leave-one-track-out"), "LOTO replay line missing from report");
    assert!(!root.join("experiments/profiles/report-profiles.html").exists(), "custom mode must not write profile HTML");
    assert!(!root.join("experiments/validation/report_manifest.json").exists(), "custom mode must not write manifest");
    assert!(!root.join("experiments/validation/VALIDATION_REPORT.md").exists(), "custom mode must not write tracked paths");
    let stdout = String::from_utf8_lossy(&o.stdout);
    assert!(stdout.contains("custom outputs only"), "stdout: {}", stdout);
}
