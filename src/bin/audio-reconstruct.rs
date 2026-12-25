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

fn parse_opts(args: &[String], needs_config: bool) -> Result<Opts, String> {
    let mut opts = Opts {
        out: PathBuf::from("reconstructed.wav"),
        flac: false,
        seconds: None,
        config: None,
        files: Vec::new(),
    };
    let mut i = 0usize;
    while i < args.len() {
        let arg = &args[i];
        let mut value = |flag: &str| -> Result<String, String> {
            i += 1;
            args.get(i)
                .cloned()
                .ok_or_else(|| format!("{flag} needs a value"))
        };
        if arg == "-h" || arg == "--help" {
            println!("{USAGE}");
            std::process::exit(0);
        } else if arg == "--out" {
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
            let sec: f64 = v
                .parse()
                .map_err(|_| format!("invalid --seconds value '{v}'"))?;
            if !sec.is_finite() || sec <= 0.0 {
                return Err("--seconds must be greater than zero".into());
            }
            opts.seconds = Some(sec);
        } else if let Some(v) = arg.strip_prefix("--seconds=") {
            let sec: f64 = v
                .parse()
                .map_err(|_| format!("invalid --seconds value '{v}'"))?;
            if !sec.is_finite() || sec <= 0.0 {
                return Err("--seconds must be greater than zero".into());
            }
            opts.seconds = Some(sec);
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
    Ok(opts)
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
    let opts = parse_opts(args, false)?;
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
    let opts = parse_opts(args, true)?;
    let config_path = opts.config.as_ref().expect("checked by parser");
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
