use audio_reconstruct::audio::{decode, encode_flac, write_wav_f32, SAMPLE_RATE};
use audio_reconstruct::blend::{blend_sources, BlendConfig};
use audio_reconstruct::dsp::align_sources;
use audio_reconstruct::fuse::{fuse_sources, Method};
use std::path::{Path, PathBuf};

const USAGE: &str = "\
audio-reconstruct - WaveLoom production blender

USAGE:
  audio-reconstruct average [options] <file...>
  audio-reconstruct blend --config FILE [options] <file...>

COMMANDS:
  average              Align the inputs and make an equal waveform average.
  blend                Align the inputs and blend them with a JSON config.

OPTIONS:
  --config FILE        Blend config (required for blend). Use presets/rule-v1.json
                       for the frozen simple rule blend.
  --out FILE           Output WAV path (default: reconstructed.wav)
  --flac               Also write a FLAC copy next to the WAV
  --seconds N          Only process the first N seconds of each input
  --                    Treat every later argument as an input file
  -h, --help           Show this help

Inputs are decoded to 48 kHz stereo through ffmpeg. For blend configs, the input
order is the weight order. Output peaks above 0.99 are scaled to 0.98.
";

struct Opts {
    out: PathBuf,
    flac: bool,
    seconds: Option<f64>,
    config: Option<PathBuf>,
    files: Vec<PathBuf>,
}

/// Result of parsing command options. Help is returned, not printed or exited,
/// so parsing can be tested and callers decide what to do.
enum Parsed {
    Help,
    Opts(Opts),
}

fn parse_seconds(v: &str) -> Result<f64, String> {
    let sec: f64 = v
        .parse()
        .map_err(|_| format!("invalid --seconds value '{v}'"))?;
    if !sec.is_finite() || sec <= 0.0 {
        return Err("--seconds must be greater than zero".into());
    }
    Ok(sec)
}

fn parse_opts(args: &[String], needs_config: bool) -> Result<Parsed, String> {
    let mut opts = Opts {
        out: PathBuf::from("reconstructed.wav"),
        flac: false,
        seconds: None,
        config: None,
        files: Vec::new(),
    };
    let mut i = 0usize;
    let mut positional_only = false;
    while i < args.len() {
        let arg = &args[i];
        if positional_only {
            opts.files.push(PathBuf::from(arg));
            i += 1;
            continue;
        }
        if arg == "--" {
            positional_only = true;
            i += 1;
            continue;
        }
        if arg == "-h" || arg == "--help" {
            return Ok(Parsed::Help);
        }
        let mut value = |flag: &str| -> Result<String, String> {
            i += 1;
            args.get(i)
                .cloned()
                .ok_or_else(|| format!("{flag} needs a value"))
        };
        if arg == "--out" {
            opts.out = PathBuf::from(value("--out")?);
        } else if let Some(v) = arg.strip_prefix("--out=") {
            opts.out = PathBuf::from(v);
        } else if arg == "--flac" {
            opts.flac = true;
        } else if arg == "--config" {
            opts.config = Some(PathBuf::from(value("--config")?));
        } else if let Some(v) = arg.strip_prefix("--config=") {
            opts.config = Some(PathBuf::from(v));
        } else if arg == "--seconds" {
            let v = value("--seconds")?;
            opts.seconds = Some(parse_seconds(&v)?);
        } else if let Some(v) = arg.strip_prefix("--seconds=") {
            opts.seconds = Some(parse_seconds(v)?);
        } else if arg.starts_with('-') {
            return Err(format!("unknown option '{arg}'"));
        } else {
            opts.files.push(PathBuf::from(arg));
        }
        i += 1;
    }
    if needs_config && opts.config.is_none() {
        return Err("blend needs --config FILE (try presets/rule-v1.json)".into());
    }
    if opts.files.len() < 2 {
        return Err("at least two input files are needed".into());
    }
    Ok(Parsed::Opts(opts))
}

fn write_output(opts: &Opts, output: &audio_reconstruct::audio::Audio) -> Result<(), String> {
    if let Some(parent) = opts.out.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent)
                .map_err(|e| format!("could not create {}: {e}", parent.display()))?;
        }
    }
    write_wav_f32(&opts.out, output)?;
    println!("Wrote WAV: {}", opts.out.display());
    if opts.flac {
        let flac_path = opts.out.with_extension("flac");
        encode_flac(&opts.out, &flac_path)?;
        println!("Wrote FLAC: {}", flac_path.display());
    }
    Ok(())
}

fn scale_peak(output: &mut audio_reconstruct::audio::Audio) {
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
}

fn label_for(path: &Path) -> String {
    path.file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| path.display().to_string())
}

fn run_average(args: &[String]) -> Result<(), String> {
    let opts = match parse_opts(args, false)? {
        Parsed::Help => {
            println!("{USAGE}");
            return Ok(());
        }
        Parsed::Opts(o) => o,
    };
    if opts.config.is_some() {
        return Err("average does not take --config".into());
    }
    let mut audios = Vec::with_capacity(opts.files.len());
    for path in &opts.files {
        audios.push(decode(path, opts.seconds)?);
    }
    let aligned = align_sources(&audios)?;
    for (i, path) in opts.files.iter().enumerate() {
        println!(
            "  {}: alignment lag {:+.2} ms ({} samples), {} frames",
            label_for(path),
            aligned.lags[i] as f64 * 1000.0 / SAMPLE_RATE as f64,
            aligned.lags[i],
            aligned.sources[i].frames()
        );
    }
    println!(
        "Aligned overlap: {:.2} s ({} frames). Mode: average.",
        aligned.sources[0].frames() as f64 / SAMPLE_RATE as f64,
        aligned.sources[0].frames()
    );
    let mut output = fuse_sources(&aligned.sources, Method::WaveformAvg)?;
    scale_peak(&mut output);
    write_output(&opts, &output)
}

fn run_blend(args: &[String]) -> Result<(), String> {
    let opts = match parse_opts(args, true)? {
        Parsed::Help => {
            println!("{USAGE}");
            return Ok(());
        }
        Parsed::Opts(o) => o,
    };
    let config_path = opts
        .config
        .as_ref()
        .ok_or("blend needs --config FILE (try presets/rule-v1.json)")?;
    let config = BlendConfig::load(config_path)?;
    let mut audios = Vec::with_capacity(opts.files.len());
    for path in &opts.files {
        audios.push(decode(path, opts.seconds)?);
    }
    let aligned = align_sources(&audios)?;
    for (i, path) in opts.files.iter().enumerate() {
        println!(
            "  {}: alignment lag {:+.2} ms ({} samples), {} frames",
            label_for(path),
            aligned.lags[i] as f64 * 1000.0 / SAMPLE_RATE as f64,
            aligned.lags[i],
            aligned.sources[i].frames()
        );
    }
    println!(
        "Aligned overlap: {:.2} s ({} frames). Mode: blend ({}{}).",
        aligned.sources[0].frames() as f64 / SAMPLE_RATE as f64,
        aligned.sources[0].frames(),
        config.method,
        if config.name.is_empty() {
            String::new()
        } else {
            format!(", {}", config.name)
        }
    );
    let mut output = blend_sources(&aligned.sources, &config)?;
    scale_peak(&mut output);
    write_output(&opts, &output)
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args[0] == "-h" || args[0] == "--help" {
        println!("{USAGE}");
        return;
    }
    let result = match args[0].as_str() {
        "average" => run_average(&args[1..]),
        "blend" => run_blend(&args[1..]),
        other => Err(format!("unknown command '{other}'")),
    };
    if let Err(err) = result {
        eprintln!("error: {err}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn parse_opts_returns_help_instead_of_exiting() {
        assert!(matches!(parse_opts(&args(&["--help"]), false), Ok(Parsed::Help)));
        assert!(matches!(parse_opts(&args(&["a.wav", "-h"]), true), Ok(Parsed::Help)));
    }

    #[test]
    fn parse_opts_accepts_both_flag_forms_and_separator() {
        let opts = match parse_opts(
            &args(&[
                "--out=out.wav",
                "--seconds=1.5",
                "--config=rule.json",
                "--flac",
                "a.wav",
                "b.wav",
            ]),
            true,
        )
        .unwrap()
        {
            Parsed::Opts(o) => o,
            Parsed::Help => panic!("expected options"),
        };
        assert_eq!(opts.out, PathBuf::from("out.wav"));
        assert_eq!(opts.seconds, Some(1.5));
        assert_eq!(opts.config, Some(PathBuf::from("rule.json")));
        assert!(opts.flac);
        assert_eq!(
            opts.files,
            vec![PathBuf::from("a.wav"), PathBuf::from("b.wav")]
        );

        let opts = match parse_opts(&args(&["--", "--odd-name.wav", "b.wav"]), false).unwrap() {
            Parsed::Opts(o) => o,
            Parsed::Help => panic!("expected options"),
        };
        assert_eq!(
            opts.files,
            vec![PathBuf::from("--odd-name.wav"), PathBuf::from("b.wav")]
        );
        assert_eq!(opts.out, PathBuf::from("reconstructed.wav"));
    }

    #[test]
    fn parse_opts_reports_missing_and_invalid_values() {
        assert!(parse_opts(&args(&["--seconds"]), false).is_err());
        let err = match parse_opts(&args(&["--seconds", ""]), false) {
            Err(e) => e,
            _ => panic!("expected error"),
        };
        assert!(err.contains("invalid --seconds"));
        assert!(match parse_opts(&args(&["--seconds", "nope", "a.wav", "b.wav"]), false) {
            Err(e) => e.contains("invalid --seconds"),
            _ => false,
        });
        assert!(parse_opts(&args(&["--seconds", "0", "a.wav", "b.wav"]), false).is_err());
        assert!(parse_opts(&args(&["--flac", "a.wav"]), false).is_err());
        assert!(parse_opts(&args(&["a.wav", "b.wav"]), true).is_err());
        assert!(parse_opts(&args(&["--bogus", "a.wav", "b.wav"]), false).is_err());
    }
}
