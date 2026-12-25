use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::Path;
use std::process::Command;

pub const SAMPLE_RATE: usize = 48_000;

#[derive(Clone, Debug)]
pub struct Audio {
    /// Interleaved stereo samples at 48 kHz.
    pub samples: Vec<f32>,
}

impl Audio {
    pub fn frames(&self) -> usize {
        self.samples.len() / 2
    }

    pub fn mono(&self) -> Vec<f32> {
        self.samples
            .chunks_exact(2)
            .map(|c| 0.5 * (c[0] + c[1]))
            .collect()
    }

    pub fn slice_frames(&self, start: usize, end: usize) -> Audio {
        let start = start.min(self.frames());
        let end = end.min(self.frames()).max(start);
        Audio {
            samples: self.samples[start * 2..end * 2].to_vec(),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct ProbeInfo {
    pub codec: String,
    pub sample_rate: String,
    pub channels: String,
    pub bit_rate: String,
    pub duration: f64,
    pub size_bytes: u64,
}

impl ProbeInfo {
    pub fn bitrate_kbps(&self) -> String {
        if let Ok(b) = self.bit_rate.parse::<f64>() {
            if b > 0.0 {
                return format!("{:.0}", b / 1000.0);
            }
        }
        if self.duration > 0.0 && self.size_bytes > 0 {
            return format!(
                "{:.0}",
                self.size_bytes as f64 * 8.0 / self.duration / 1000.0
            );
        }
        "?".to_string()
    }
}

fn clean(value: &str) -> String {
    let v = value.trim();
    if v.is_empty() || v == "N/A" {
        "?".to_string()
    } else {
        v.to_string()
    }
}

pub fn probe(path: &Path) -> ProbeInfo {
    let mut info = ProbeInfo {
        codec: "?".into(),
        sample_rate: "?".into(),
        channels: "?".into(),
        bit_rate: "?".into(),
        duration: 0.0,
        size_bytes: std::fs::metadata(path).map(|m| m.len()).unwrap_or(0),
    };

    if let Ok(out) = Command::new("ffprobe")
        .args([
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name,sample_rate,channels,bit_rate",
            "-of",
            "csv=p=0",
        ])
        .arg(path)
        .output()
    {
        if out.status.success() {
            let text = String::from_utf8_lossy(&out.stdout);
            if let Some(line) = text.lines().next() {
                let parts: Vec<&str> = line.trim().split(',').collect();
                if let Some(v) = parts.first() {
                    info.codec = clean(v);
                }
                if let Some(v) = parts.get(1) {
                    info.sample_rate = clean(v);
                }
                if let Some(v) = parts.get(2) {
                    info.channels = clean(v);
                }
                if let Some(v) = parts.get(3) {
                    info.bit_rate = clean(v);
                }
            }
        }
    }

    if let Ok(out) = Command::new("ffprobe")
        .args([
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
        ])
        .arg(path)
        .output()
    {
        if out.status.success() {
            let text = String::from_utf8_lossy(&out.stdout);
            if let Ok(d) = text.trim().parse::<f64>() {
                info.duration = d;
            }
        }
    }

    info
}

pub fn decode(path: &Path, max_seconds: Option<f64>) -> Result<Audio, String> {
    // ffmpeg's stereo upmix of mono uses 0.7071 per channel (-3.01 dB). Decode
    // mono as one channel and duplicate here at full amplitude so Rust and
    // Python paths agree on level and headroom.
    let mono_source = probe(path).channels == "1";
    let mut cmd = Command::new("ffmpeg");
    cmd.args(["-v", "error", "-nostdin", "-i"]).arg(path);
    if let Some(sec) = max_seconds {
        cmd.arg("-t").arg(format!("{:.3}", sec));
    }
    cmd.args([
        "-map", "0:a:0", "-vn", "-ac", if mono_source { "1" } else { "2" },
        "-ar", "48000", "-f", "f32le", "-",
    ]);

    let out = cmd
        .output()
        .map_err(|e| format!("could not run ffmpeg for {}: {}", path.display(), e))?;
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        return Err(format!(
            "ffmpeg could not decode {}: {}",
            path.display(),
            stderr.trim()
        ));
    }
    let bytes_per_frame = if mono_source { 4 } else { 8 };
    if out.stdout.len() % bytes_per_frame != 0 {
        return Err(format!(
            "decoded output for {} is not valid 32-bit float audio",
            path.display()
        ));
    }

    let mut samples = Vec::with_capacity(out.stdout.len() / 4);
    if mono_source {
        for chunk in out.stdout.chunks_exact(4) {
            let value = f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]);
            let value = if value.is_finite() { value } else { 0.0 };
            samples.push(value);
            samples.push(value);
        }
    } else {
        for chunk in out.stdout.chunks_exact(4) {
            let value = f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]);
            samples.push(if value.is_finite() { value } else { 0.0 });
        }
    }
    if samples.is_empty() {
        return Err(format!("{} decoded to zero audio frames", path.display()));
    }

    Ok(Audio { samples })
}

pub fn write_wav_f32(path: &Path, audio: &Audio) -> Result<(), String> {
    let data_len = (audio.samples.len() * 4) as u32;
    let mut out = BufWriter::new(
        File::create(path).map_err(|e| format!("could not create {}: {}", path.display(), e))?,
    );
    let write = |out: &mut BufWriter<File>, bytes: &[u8]| -> Result<(), String> {
        out.write_all(bytes)
            .map_err(|e| format!("could not write {}: {}", path.display(), e))
    };
    write(&mut out, b"RIFF")?;
    write(&mut out, &(36u32 + data_len).to_le_bytes())?;
    write(&mut out, b"WAVE")?;
    write(&mut out, b"fmt ")?;
    write(&mut out, &16u32.to_le_bytes())?;
    write(&mut out, &3u16.to_le_bytes())?; // IEEE float
    write(&mut out, &2u16.to_le_bytes())?;
    write(&mut out, &(SAMPLE_RATE as u32).to_le_bytes())?;
    write(&mut out, &((SAMPLE_RATE * 8) as u32).to_le_bytes())?;
    write(&mut out, &8u16.to_le_bytes())?;
    write(&mut out, &32u16.to_le_bytes())?;
    write(&mut out, b"data")?;
    write(&mut out, &data_len.to_le_bytes())?;
    for sample in &audio.samples {
        write(&mut out, &sample.to_le_bytes())?;
    }
    out.flush()
        .map_err(|e| format!("could not flush {}: {}", path.display(), e))?;
    Ok(())
}

pub fn encode_flac(wav: &Path, flac: &Path) -> Result<(), String> {
    let out = Command::new("ffmpeg")
        .args(["-v", "error", "-y", "-i"])
        .arg(wav)
        .args(["-c:a", "flac"])
        .arg(flac)
        .output()
        .map_err(|e| format!("could not run ffmpeg to make FLAC: {}", e))?;
    if !out.status.success() {
        return Err(format!(
            "ffmpeg could not make FLAC {}: {}",
            flac.display(),
            String::from_utf8_lossy(&out.stderr).trim()
        ));
    }
    Ok(())
}
