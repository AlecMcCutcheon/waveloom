use std::fs;
use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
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

fn temp_sibling(path: &Path) -> Result<PathBuf, String> {
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let name = path
        .file_name()
        .ok_or_else(|| format!("invalid output path {}", path.display()))?;
    let mut tmp = std::ffi::OsString::from(".");
    tmp.push(name);
    tmp.push(format!(".tmp-{}", std::process::id()));
    Ok(parent.join(tmp))
}

fn wav_data_len(n_samples: usize) -> Result<u32, String> {
    let data_bytes = n_samples
        .checked_mul(4)
        .ok_or_else(|| "audio is too long for a WAV file".to_string())?;
    // RIFF stores the total size in a u32: 36 header bytes plus sample data.
    if data_bytes > (u32::MAX as usize) - 36 {
        return Err(format!(
            "audio is too long for WAV ({} data bytes; limit {}): write FLAC instead",
            data_bytes,
            (u32::MAX as usize) - 36
        ));
    }
    Ok(data_bytes as u32)
}

/// Write a 32-bit float stereo WAV through a temporary sibling file and rename
/// it on success, so a failed write never leaves a partial target file.
pub fn write_wav_f32(path: &Path, audio: &Audio) -> Result<(), String> {
    let data_len = wav_data_len(audio.samples.len())?;
    let tmp = temp_sibling(path)?;
    let write_result = (|| -> Result<(), String> {
        let mut out = BufWriter::new(
            File::create(&tmp)
                .map_err(|e| format!("could not create {}: {}", path.display(), e))?,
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
        let file = out
            .into_inner()
            .map_err(|e| format!("could not flush {}: {}", path.display(), e.error()))?;
        file.sync_all()
            .map_err(|e| format!("could not sync {}: {}", path.display(), e))?;
        Ok(())
    })();
    if let Err(e) = write_result {
        let _ = fs::remove_file(&tmp);
        return Err(e);
    }
    if let Err(e) = fs::rename(&tmp, path) {
        let _ = fs::remove_file(&tmp);
        return Err(format!("could not replace {}: {}", path.display(), e));
    }
    Ok(())
}

/// Encode FLAC through a temporary sibling file and rename it on success.
pub fn encode_flac(wav: &Path, flac: &Path) -> Result<(), String> {
    let tmp = temp_sibling(flac)?;
    let out = Command::new("ffmpeg")
        .args(["-v", "error", "-y", "-i"])
        .arg(wav)
        .args(["-c:a", "flac", "-f", "flac"])
        .arg(&tmp)
        .output()
        .map_err(|e| format!("could not run ffmpeg to make FLAC: {}", e))?;
    if !out.status.success() {
        let _ = fs::remove_file(&tmp);
        return Err(format!(
            "ffmpeg could not make FLAC {}: {}",
            flac.display(),
            String::from_utf8_lossy(&out.stderr).trim()
        ));
    }
    if let Err(e) = fs::rename(&tmp, flac) {
        let _ = fs::remove_file(&tmp);
        return Err(format!("could not replace {}: {}", flac.display(), e));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wav_writer_is_atomic_and_rejects_oversized_audio() {
        assert!(wav_data_len(4).is_ok());
        assert!(wav_data_len(u32::MAX as usize / 4 + 2).is_err());

        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "waveloom-wav-{}-{}",
            std::process::id(),
            nanos
        ));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("out.wav");
        let first = Audio {
            samples: vec![0.25; 8],
        };
        write_wav_f32(&path, &first).unwrap();
        let second = Audio {
            samples: vec![-0.5; 4],
        };
        write_wav_f32(&path, &second).unwrap();

        let bytes = fs::read(&path).unwrap();
        assert_eq!(&bytes[0..4], b"RIFF");
        assert_eq!(&bytes[8..12], b"WAVE");
        assert_eq!(u32::from_le_bytes(bytes[40..44].try_into().unwrap()), 16);
        let entries: Vec<_> = fs::read_dir(&dir)
            .unwrap()
            .map(|e| e.unwrap().file_name())
            .collect();
        assert_eq!(entries.len(), 1, "temporary files must not remain: {:?}", entries);

        let missing = dir.join("missing").join("x.wav");
        assert!(write_wav_f32(&missing, &first).is_err());
        assert!(!dir.join("missing").exists());
        let _ = fs::remove_dir_all(&dir);
    }
}
