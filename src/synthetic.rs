use std::collections::HashMap;
use std::f64::consts::PI;
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
use std::process::Command;

pub const SYNTH_DIR: &str = "experiments/studies/synthetic";
const SR: usize = 48_000;
const DURATION: f64 = 12.0;

pub const SYNTH_VARIANTS: [(&str, &str, &[&str]); 8] = [
    ("aac_ff_64", "m4a", &["-c:a", "aac", "-b:a", "64k", "-ar", "44100"]),
    ("aac_ff_128", "m4a", &["-c:a", "aac", "-b:a", "128k", "-ar", "44100"]),
    ("aac_fdk_128", "m4a", &["-c:a", "libfdk_aac", "-b:a", "128k", "-ar", "44100"]),
    ("opus_64", "opus", &["-c:a", "libopus", "-b:a", "64k", "-vbr", "on", "-application", "audio"]),
    ("opus_128", "opus", &["-c:a", "libopus", "-b:a", "128k", "-vbr", "on", "-application", "audio"]),
    ("opus_160", "opus", &["-c:a", "libopus", "-b:a", "160k", "-vbr", "on", "-application", "audio"]),
    ("mp3_128", "mp3", &["-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100"]),
    ("vorbis_128", "ogg", &["-c:a", "libvorbis", "-b:a", "128k", "-ar", "44100"]),
];

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> f64 {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((self.0 >> 11) as f64) / (1u64 << 53) as f64
    }
}

fn write_reference_wav(path: &Path) -> Result<(), String> {
    if path.exists() && fs::metadata(path).map(|m| m.len()).unwrap_or(0) > 44 {
        return Ok(());
    }
    let frames = (SR as f64 * DURATION) as usize;
    let mut samples: Vec<i16> = Vec::with_capacity(frames * 2);
    let chords: [(f64, [f64; 3]); 8] = [
        (55.0, [220.0, 277.18, 329.63]),
        (46.25, [185.0, 220.0, 277.18]),
        (73.42, [293.66, 369.99, 440.0]),
        (61.74, [246.94, 311.13, 369.99]),
        (55.0, [220.0, 277.18, 329.63]),
        (49.0, [196.0, 246.94, 293.66]),
        (65.41, [261.63, 329.63, 392.0]),
        (55.0, [220.0, 277.18, 329.63]),
    ];
    let scale = [440.0, 493.88, 523.25, 587.33, 659.25, 783.99, 880.0, 987.77];
    let mut rng = Rng(1234);
    let mut prev_noise_l = 0.0f64;
    let mut prev_noise_r = 0.0f64;
    for i in 0..frames {
        let t = i as f64 / SR as f64;
        let chord_idx = ((t / 1.5).floor() as usize) % chords.len();
        let chord_pos = t % 1.5;
        let (bass_f, chord) = chords[chord_idx];
        let chord_env = (chord_pos / 0.03).min(1.0) * (-1.0 * (chord_pos - 0.3).max(0.0)).exp();
        let mut left = 0.0f64;
        let mut right = 0.0f64;

        // Warm detuned pad plus bass fundamental.
        for (ci, &tone) in chord.iter().enumerate() {
            let det = 1.0 + (0.0015 * if ci % 2 == 0 { 1.0 } else { -1.0 }) * i as f64 / frames as f64;
            let s = 0.12 * chord_env * (2.0 * PI * tone * t).sin();
            let s2 = 0.12 * chord_env * (2.0 * PI * tone * det * t).sin();
            left += s * 0.65 + s2 * 0.35;
            right += s * 0.35 + s2 * 0.65;
        }
        left += 0.25 * chord_env * (2.0 * PI * bass_f * t).sin();
        right += 0.25 * chord_env * (2.0 * PI * bass_f * t).sin();

        // Melody plucks.
        let step = (t / 0.25).floor() as usize;
        if step % 3 != 2 {
            let local = t - step as f64 * 0.25;
            if local < 0.22 {
                let freq = scale[(step * 3 + step / 8) % scale.len()];
                let env = (local / 0.006).min(1.0) * (-9.0 * local / 0.22).exp();
                let pan = -0.6 + 1.2 * (((step * 5) % 7) as f64 / 6.0);
                let mut s = 0.0;
                for h in 1..=6 {
                    if freq * h as f64 > 16000.0 { break; }
                    s += (1.0 / h as f64) * (2.0 * PI * freq * h as f64 * t + 0.13 * h as f64).sin();
                }
                s *= 0.09 * env;
                left += s * (0.5 - 0.5 * pan);
                right += s * (0.5 + 0.5 * pan);
            }
        }
        // High chimes 9-19 kHz.
        let cstep = (t / 0.5).floor() as usize;
        let clocal = t - cstep as f64 * 0.5 - 0.05;
        if clocal >= 0.0 && clocal < 0.35 {
            let freq = 9000.0 + ((cstep * 1370) % 10000) as f64;
            let env = (clocal / 0.004).min(1.0) * (-7.0 * clocal / 0.35).exp();
            let vib = 1.0 + 0.004 * (2.0 * PI * 6.0 * clocal).sin();
            let s = 0.022 * env * (2.0 * PI * freq * vib * t).sin();
            let pan = -0.8 + 0.2 * (cstep % 9) as f64;
            left += s * (0.5 - 0.35 * pan);
            right += s * (0.5 + 0.35 * pan);
        }
        // Hi-hat bursts (bright noise).
        let hstep = (t / 0.5).floor() as usize;
        let hlocal = t - hstep as f64 * 0.5 - 0.25;
        if hlocal >= 0.0 && hlocal < 0.045 {
            let env = (-55.0 * hlocal).exp();
            let n = rng.next() * 2.0 - 1.0;
            let hp = n - 0.85 * prev_noise_l;
            prev_noise_l = n;
            let amp = if hstep % 2 == 0 { 0.11 } else { 0.075 };
            left += amp * env * hp * 0.8;
            right += amp * env * (rng.next() * 2.0 - 1.0) * 0.7;
            prev_noise_r = n;
            let _ = prev_noise_r;
        }
        // Snare-ish noise bursts.
        let sstep = t.floor() as usize;
        let slocal = t - sstep as f64 - 0.5;
        if slocal >= 0.0 && slocal < 0.14 {
            let env = (slocal / 0.001).min(1.0) * (-22.0 * slocal).exp();
            let n = rng.next() * 2.0 - 1.0;
            let s = 0.12 * env * (0.5 * n + 0.5 * (2.0 * PI * 180.0 * slocal).sin());
            left += s * 0.9;
            right += s * 1.05;
        }
        // Kick sweeps every second.
        let klocal = t - sstep as f64;
        if klocal < 0.28 {
            let env = (-13.0 * klocal).exp();
            let phase = 2.0 * PI * (48.0 * klocal + (90.0 / 32.0) * (1.0 - (-32.0 * klocal).exp()));
            let s = 0.32 * env * phase.sin();
            left += s;
            right += s;
        }
        let fade = (t / 0.05).min(1.0).min((DURATION - t) / 0.05).max(0.0);
        left = (left * fade * 0.9).clamp(-1.0, 1.0);
        right = (right * fade * 0.9).clamp(-1.0, 1.0);
        samples.push((left * 32767.0).round() as i16);
        samples.push((right * 32767.0) as i16);
    }
    if let Some(parent) = path.parent() { fs::create_dir_all(parent).map_err(|e| e.to_string())?; }
    let mut w = BufWriter::new(File::create(path).map_err(|e| e.to_string())?);
    let data_len = (frames * 2 * 2) as u32;
    let header: Vec<u8> = {
        let mut h = Vec::with_capacity(44);
        h.extend_from_slice(b"RIFF");
        h.extend_from_slice(&(36 + data_len).to_le_bytes());
        h.extend_from_slice(b"WAVEfmt ");
        h.extend_from_slice(&16u32.to_le_bytes());
        h.extend_from_slice(&1u16.to_le_bytes());
        h.extend_from_slice(&2u16.to_le_bytes());
        h.extend_from_slice(&(SR as u32).to_le_bytes());
        h.extend_from_slice(&((SR as u32) * 4).to_le_bytes());
        h.extend_from_slice(&4u16.to_le_bytes());
        h.extend_from_slice(&16u16.to_le_bytes());
        h.extend_from_slice(b"data");
        h.extend_from_slice(&data_len.to_le_bytes());
        h
    };
    w.write_all(&header).map_err(|e| e.to_string())?;
    let mut bytes = Vec::with_capacity(samples.len() * 2);
    for s in &samples { bytes.extend_from_slice(&s.to_le_bytes()); }
    w.write_all(&bytes).map_err(|e| e.to_string())?;
    Ok(())
}

/// Create (or reuse) a deterministic non-real sample and eight controlled
/// encodes. Returns reference path and variant paths.
pub fn ensure_synthetic_sample() -> Result<(PathBuf, HashMap<String, PathBuf>), String> {
    let dir = Path::new(SYNTH_DIR);
    let ref_path = dir.join("reference.wav");
    write_reference_wav(&ref_path)?;
    let copies = dir.join("copies");
    fs::create_dir_all(&copies).map_err(|e| e.to_string())?;
    let mut out = HashMap::new();
    for (id, ext, args) in SYNTH_VARIANTS {
        let dst = copies.join(format!("{}.{}", id, ext));
        if !(dst.exists() && fs::metadata(&dst).map(|m| m.len()).unwrap_or(0) > 100) {
            let o = Command::new("ffmpeg")
                .args(["-hide_banner", "-loglevel", "error", "-y", "-i"])
                .arg(&ref_path)
                .args(args)
                .arg(&dst)
                .output()
                .map_err(|e| format!("ffmpeg {}: {}", id, e))?;
            if !o.status.success() {
                return Err(format!("ffmpeg {} failed: {}", id, String::from_utf8_lossy(&o.stderr).trim()));
            }
        }
        out.insert(id.to_string(), dst);
    }
    Ok((ref_path, out))
}
