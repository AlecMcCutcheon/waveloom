use crate::audio::{decode, write_wav_f32, Audio, SAMPLE_RATE};
use crate::dsp::{align_sources, find_lag, hann, optimal_gain};
use crate::fuse::{fuse_sources, Method};
use crate::ingest::now_iso;
use rustfft::{num_complex::Complex as FftComplex, FftPlanner};
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const DEFAULT_NULL_OUT: &str = "experiments/listening_real/null";
// One spectrogram cell per canvas plot pixel (plot area is 688 x 324).
const SPEC_COLS: usize = 688;
const SPEC_ROWS: usize = 324;
// STFT settings for the null-test spectrograms.
const STFT_WIN: usize = 4096;
const STFT_HOP: usize = 512;
const SPEC_DB_FLOOR: f64 = -100.0;
const FREQ_MIN: f64 = 20.0;
const FREQ_MAX: f64 = 20000.0;

fn b64_encode(data: &[u8]) -> String {
    const T: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(data.len().div_ceil(3) * 4);
    for chunk in data.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = chunk.get(1).copied().unwrap_or(0) as u32;
        let b2 = chunk.get(2).copied().unwrap_or(0) as u32;
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(T[((n >> 18) & 63) as usize] as char);
        out.push(T[((n >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 { T[((n >> 6) & 63) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { T[(n & 63) as usize] as char } else { '=' });
    }
    out
}

fn write_residual_flac(audio: &Audio, out_flac: &Path) -> Result<(), String> {
    if let Some(parent) = out_flac.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {}", parent.display(), e))?;
    }
    let tmp = std::env::temp_dir().join(format!(
        "audio-reconstruct-null-{}-{}.wav",
        std::process::id(),
        out_flac.file_stem().and_then(|s| s.to_str()).unwrap_or("residual")
    ));
    write_wav_f32(&tmp, audio)?;
    let out = Command::new("ffmpeg")
        .args(["-v", "error", "-y", "-i"])
        .arg(&tmp)
        .args([
            "-c:a",
            "flac",
            "-sample_fmt",
            "s32",
            "-bits_per_raw_sample",
            "24",
        ])
        .arg(out_flac)
        .output()
        .map_err(|e| format!("could not run ffmpeg for {}: {}", out_flac.display(), e))?;
    let _ = fs::remove_file(&tmp);
    if !out.status.success() {
        return Err(format!(
            "ffmpeg could not make residual FLAC {}: {}",
            out_flac.display(),
            String::from_utf8_lossy(&out.stderr).trim()
        ));
    }
    Ok(())
}

fn residual_for(reference: &Audio, clip: &Audio) -> (Audio, f64) {
    let gain = optimal_gain(reference, clip);
    let mut samples = Vec::with_capacity(reference.samples.len());
    for (r, c) in reference.samples.iter().zip(clip.samples.iter()) {
        samples.push((*c as f64 * gain - *r as f64) as f32);
    }
    (Audio { samples }, gain)
}

fn raw_residual_for(reference: &Audio, clip: &Audio) -> Audio {
    let samples = reference
        .samples
        .iter()
        .zip(clip.samples.iter())
        .map(|(&r, &c)| c - r)
        .collect();
    Audio { samples }
}

fn correlation(reference: &Audio, clip: &Audio) -> f64 {
    let mut dot = 0.0f64;
    let mut rr = 0.0f64;
    let mut cc = 0.0f64;
    for (&r, &c) in reference.samples.iter().zip(clip.samples.iter()) {
        let r = r as f64;
        let c = c as f64;
        dot += r * c;
        rr += r * r;
        cc += c * c;
    }
    if rr <= 1e-20 || cc <= 1e-20 {
        return 0.0;
    }
    dot / (rr * cc).sqrt()
}

fn null_control(reference: &Audio, song: &str) -> Value {
    let copy = reference.clone();
    let lag = find_lag(reference, &copy);
    let mut nonzero = 0usize;
    let mut peak = 0.0f64;
    for (&a, &b) in reference.samples.iter().zip(copy.samples.iter()) {
        let d = a as f64 - b as f64;
        if d != 0.0 {
            nonzero += 1;
        }
        peak = peak.max(d.abs());
    }
    json!({
        "description": "identical decoded FLAC excerpt minus itself with gain 1",
        "song": song,
        "lag_samples": lag,
        "nonzero_samples": nonzero,
        "peak_abs": peak,
        "passed": lag == 0 && nonzero == 0,
    })
}

fn rms_dbfs(audio: &Audio) -> f64 {
    if audio.samples.is_empty() {
        return -200.0;
    }
    let sum_sq: f64 = audio.samples.iter().map(|&s| (s as f64) * (s as f64)).sum();
    10.0 * (sum_sq / audio.samples.len() as f64).max(1e-20).log10()
}

fn snr_db(reference: &Audio, residual: &Audio) -> f64 {
    let ref_energy: f64 = reference.samples.iter().map(|&s| (s as f64) * (s as f64)).sum();
    let res_energy: f64 = residual.samples.iter().map(|&s| (s as f64) * (s as f64)).sum();
    10.0 * (ref_energy / res_energy.max(1e-20)).log10()
}

type SpecMatrix = Vec<Vec<f64>>;

/// Dense STFT spectrogram with log-frequency rows. Each row averages the FFT
/// bins that fall in its log-frequency band. Frames are averaged into columns
/// so every displayed cell contains real data and no column is left empty.
fn spectrogram_power_hi(mono: &[f32], duration_s: f64, cols: usize, rows: usize) -> SpecMatrix {
    let bins = STFT_WIN / 2 + 1;
    let mut row_bins = Vec::with_capacity(rows);
    for r in 0..rows {
        let f0 = FREQ_MIN * (FREQ_MAX / FREQ_MIN).powf(r as f64 / rows as f64);
        let f1 = FREQ_MIN * (FREQ_MAX / FREQ_MIN).powf((r + 1) as f64 / rows as f64);
        let b0 = (f0 * STFT_WIN as f64 / SAMPLE_RATE as f64)
            .floor()
            .clamp(1.0, (bins - 1) as f64) as usize;
        let b1 = (f1 * STFT_WIN as f64 / SAMPLE_RATE as f64)
            .ceil()
            .clamp((b0 + 1) as f64, bins as f64) as usize;
        row_bins.push((b0, b1));
    }
    let window = hann(STFT_WIN);
    let total_frames = if mono.len() <= STFT_WIN {
        1
    } else {
        (mono.len() - STFT_WIN).div_ceil(STFT_HOP) + 1
    };
    let mut acc = vec![vec![0.0f64; rows]; cols];
    let mut counts = vec![0.0f64; cols];
    let mut planner = FftPlanner::<f32>::new();
    let fft = planner.plan_fft_forward(STFT_WIN);
    let mut buf = vec![FftComplex::new(0.0, 0.0); STFT_WIN];
    let mut prefix = vec![0.0f64; bins + 1];
    let duration_s = duration_s.max(1e-6);
    for frame in 0..total_frames {
        let start = frame * STFT_HOP;
        for i in 0..STFT_WIN {
            let s = mono.get(start + i).copied().unwrap_or(0.0);
            buf[i] = FftComplex::new(s * window[i], 0.0);
        }
        fft.process(&mut buf);
        prefix[0] = 0.0;
        for b in 0..bins {
            prefix[b + 1] = prefix[b] + buf[b].norm_sqr() as f64;
        }
        let center_t = (start as f64 + STFT_WIN as f64 / 2.0) / SAMPLE_RATE as f64;
        let col = ((center_t / duration_s) * cols as f64)
            .floor()
            .clamp(0.0, cols as f64 - 1.0) as usize;
        for (r, &(b0, b1)) in row_bins.iter().enumerate() {
            let p = (prefix[b1] - prefix[b0]) / (b1 - b0) as f64;
            acc[col][r] += p;
        }
        counts[col] += 1.0;
    }
    let mut power = vec![vec![0.0f64; cols]; rows];
    for c in 0..cols {
        let n = counts[c];
        if n > 0.0 {
            for r in 0..rows {
                power[r][c] = acc[c][r] / n;
            }
        }
    }
    power
}

fn spec_peak(power: &SpecMatrix) -> f64 {
    power
        .iter()
        .flat_map(|row| row.iter())
        .fold(0.0f64, |a, &b| a.max(b))
        .max(1e-20)
}

fn spec_level_db(power: f64, ref_peak: f64) -> f64 {
    (10.0 * (power.max(1e-20) / ref_peak).log10()).max(SPEC_DB_FLOOR)
}

fn spec_to_b64(power: &SpecMatrix, ref_peak: f64, rows: usize, cols: usize) -> String {
    let mut bytes = Vec::with_capacity(rows * cols);
    for r in 0..rows {
        for c in 0..cols {
            let db = spec_level_db(power[r][c], ref_peak);
            let t = ((db - SPEC_DB_FLOOR) / (0.0 - SPEC_DB_FLOOR)).clamp(0.0, 1.0);
            bytes.push((t * 255.0).round() as u8);
        }
    }
    b64_encode(&bytes)
}

/// Whole-grid cell-by-cell spectral magnitude difference from the FLAC spectrogram.
/// Returns (mean absolute dB difference, RMS dB difference, % cells within 3 dB).
fn spec_diff_stats(
    reference: &SpecMatrix,
    other: &SpecMatrix,
    ref_peak: f64,
    rows: usize,
    cols: usize,
) -> (f64, f64, f64) {
    let mut sum_abs = 0.0f64;
    let mut sum_sq = 0.0f64;
    let mut within_3 = 0usize;
    for r in 0..rows {
        for c in 0..cols {
            let dr = spec_level_db(reference[r][c], ref_peak);
            let dout = spec_level_db(other[r][c], ref_peak);
            let d = (dout - dr).abs();
            sum_abs += d;
            sum_sq += d * d;
            if d <= 3.0 {
                within_3 += 1;
            }
        }
    }
    let n = (rows * cols).max(1) as f64;
    (sum_abs / n, (sum_sq / n).sqrt(), 100.0 * within_3 as f64 / n)
}

const NULL_PAGE_TEMPLATE: &str = r##"<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Null test: leftovers against the FLAC reference</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0f172a;color:#e2e8f0;font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1240px;margin:0 auto;padding:28px 24px 80px}
a{color:#7dd3fc}
h1{font-size:1.7rem;line-height:1.2;margin:0 0 10px}
h2{font-size:1.12rem;margin:0}
h3{font-size:.98rem;margin:0}
p{max-width:85ch}
.hint{color:#94a3b8;font-size:.9rem}
.song{background:#111c33;border:1px solid #334155;border-radius:12px;padding:16px 18px;margin:18px 0}
.meta{color:#94a3b8;font-size:.88rem;margin:3px 0 8px}
.stats{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 12px}
.stat{background:#0b1322;border:1px solid #334155;border-radius:8px;padding:5px 9px;font-size:.86rem}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:900px){.grid2{grid-template-columns:1fr}}
.panel{background:#0b1322;border:1px solid #334155;border-radius:10px;padding:12px}
audio{width:100%;margin:8px 0 6px}
canvas{display:block;width:100%;height:auto;background:#070b10;border-radius:8px;image-rendering:pixelated}
.legend{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:10px 0 4px;color:#94a3b8;font-size:.88rem}
.bar{width:240px;height:12px;border:1px solid #475569;border-radius:3px;background:linear-gradient(90deg,#070b10 0%,#28185a 20%,#235aa0 40%,#1ea596 60%,#8cd74b 80%,#fff5a0 100%)}
.note{background:#111c33;border:1px solid #334155;border-radius:10px;padding:12px 16px;margin:16px 0}
.diffbox{margin-top:14px;background:#0b1322;border:1px solid #334155;border-radius:10px;padding:12px}
.diffbox h3{margin:12px 0 4px}
.diffbox h3:first-child{margin-top:0}
.tablewrap{overflow-x:auto;margin-top:8px}
.diffbox table{border-collapse:collapse;width:100%;font-size:.86rem}
.diffbox th,.diffbox td{text-align:right;padding:5px 8px;border-bottom:1px solid #1e293b;white-space:nowrap}
.diffbox th:first-child,.diffbox td:first-child{text-align:left;white-space:normal}
.diffbox th{color:#94a3b8;font-weight:600;white-space:normal;vertical-align:bottom}
</style></head>
<body><main>
<header>
<h1>Null test: leftovers against the FLAC reference</h1>
<p><a href="../index.html">Back to the blind test</a></p>
<p>Each clip is a 30-second excerpt from a real song. I aligned the clips to the FLAC reference, applied one overall gain, and subtracted: <strong>leftover = clip − FLAC</strong>. There are three leftovers: raw YouTube Opus − FLAC, spectral-weighted blend − FLAC, and simple waveform average − FLAC. All three use the FLAC reference. The leftover files are quiet, so turn up the volume.</p>
<div class="note">
<p><strong>Gain:</strong> the audio files use the level-matched leftover (one overall gain applied to the clip). The stats show the gain in dB, the level-matched SNR, and the raw SNR with equal gain (no gain change). The raw value keeps any level error.</p>
<p><strong>Alignment:</strong> a valid null test needs the right timing and polarity. Each panel shows the lag found for the clip and the correlation after alignment. Correlation near +1 means the same material with the same polarity; a negative value means flipped polarity.</p>
<p><strong>Control check:</strong> <span id="control">identical FLAC excerpt minus itself must give exact silence.</span></p>
<p><strong>What a leftover shows:</strong> a leftover shows the difference from the FLAC reference. It does not prove which version sounds closer. Use the blind test for a listening comparison. The fourth panel compares the two blends with each other (simple average − spectral blend). It shows where the blends differ, not error against the FLAC reference. It has no audio file.</p>
<p><strong>Spectrogram resolution:</strong> each spectrogram is computed from the 30-second clip with a 4096-sample Hann window (about 85 ms), a 512-sample step (about 10.7 ms), and 11.7 Hz FFT bins. It is drawn as 688 × 324 cells, one cell per canvas plot pixel. The page embeds raw 8-bit cell values; there is no image interpolation or compression, and browser zoom uses nearest-neighbour scaling.</p>
<p><strong>Spectrogram scale:</strong> frequency is log-scaled from 20 Hz to 20 kHz. For each song, all four panels use one shared colour scale relative to that song's FLAC spectral peak: 0 dB is the reference peak and −100 dB is the floor. A darker area means less leftover energy there.</p>
<div class="legend"><span>0 dB (FLAC peak)</span><div class="bar"></div><span>−100 dB</span></div>
<p><strong>Spectrogram difference tables:</strong> under the panels, each version's spectrogram is compared with the FLAC spectrogram cell by cell over the whole 688 × 324 grid (both spectra floored at −100 dB). The first table shows absolute closeness: mean |ΔdB|, RMS ΔdB, share of cells within ±3 dB, and share outside ±3 dB. FLAC is the zero-error reference; raw Opus is the starting loss. The second table gives percentages relative to the raw Opus error baseline: 100% = raw Opus error, 0% = FLAC. “Recovered” = (raw Opus error − version error) ÷ raw Opus error × 100% on that same metric. A negative value means worse than raw Opus. These percentages are relative to the Opus baseline, not a percent of sound quality. Values use full-precision spectra, not the 8-bit pixels. Spectral magnitude only; phase is ignored.</p>
</div>
</header>
<section id="songs"></section>
<script>
const DATA = __DATA__;
const ROWS = DATA.rows, COLS = DATA.cols, DUR = DATA.clip_seconds;
const STOPS = [[7,11,16],[40,24,90],[35,90,160],[30,165,150],[140,215,75],[255,245,160]];
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
function fmt(v) { return typeof v === "number" ? v.toFixed(2) : "–"; }
function signed(v) { return typeof v === "number" ? (v >= 0 ? "+" : "") + v.toFixed(2) : "–"; }
function fmtCorr(v) { return typeof v === "number" ? v.toFixed(4) : "–"; }
function colorAt(t) {
  t = Math.max(0, Math.min(1, t));
  const x = t * (STOPS.length - 1);
  const i = Math.min(STOPS.length - 2, Math.floor(x));
  const f = x - i;
  const a = STOPS[i], b = STOPS[i + 1];
  return [Math.round(a[0] + (b[0] - a[0]) * f), Math.round(a[1] + (b[1] - a[1]) * f), Math.round(a[2] + (b[2] - a[2]) * f)];
}
const colorLUT = new Uint8Array(256 * 3);
for (let i = 0; i < 256; i++) {
  const rgb = colorAt(i / 255);
  colorLUT[i * 3] = rgb[0]; colorLUT[i * 3 + 1] = rgb[1]; colorLUT[i * 3 + 2] = rgb[2];
}
const off = document.createElement("canvas"); off.width = COLS; off.height = ROWS;
const offCtx = off.getContext("2d");
function drawSpectrogram(canvas, b64) {
  const raw = atob(b64);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  const img = offCtx.createImageData(COLS, ROWS);
  const data = img.data;
  for (let r = 0; r < ROWS; r++) {
    const srcBase = r * COLS;
    const dstBase = (ROWS - 1 - r) * COLS * 4;
    for (let c = 0; c < COLS; c++) {
      const li = bytes[srcBase + c] * 3;
      const di = dstBase + c * 4;
      data[di] = colorLUT[li]; data[di + 1] = colorLUT[li + 1]; data[di + 2] = colorLUT[li + 2]; data[di + 3] = 255;
    }
  }
  offCtx.putImageData(img, 0, 0);
  const W = 760, H = 380, left = 58, top = 14, plotW = 688, plotH = 324;
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#070b10"; ctx.fillRect(0, 0, W, H);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(off, left, top, plotW, plotH);
  ctx.font = "11px system-ui, sans-serif";
  ctx.strokeStyle = "rgba(148,163,184,0.28)"; ctx.fillStyle = "#94a3b8"; ctx.lineWidth = 1;
  const fmin = 20, fmax = 20000;
  for (const f of [20, 100, 1000, 5000, 20000]) {
    const frac = Math.log(f / fmin) / Math.log(fmax / fmin);
    const y = top + plotH * (1 - frac);
    ctx.beginPath(); ctx.moveTo(left, y + 0.5); ctx.lineTo(left + plotW, y + 0.5); ctx.stroke();
    ctx.textAlign = "right"; ctx.textBaseline = "middle";
    ctx.fillText(f >= 1000 ? (f / 1000) + "k" : String(f), left - 6, y);
  }
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  const step = DUR > 20 ? 5 : 2.5;
  for (let s = 0; s <= DUR + 0.001; s += step) {
    const x = left + plotW * (s / DUR);
    ctx.beginPath(); ctx.moveTo(x + 0.5, top); ctx.lineTo(x + 0.5, top + plotH); ctx.stroke();
    ctx.fillText((Math.round(s * 10) / 10) + (s >= DUR - 0.001 ? " s" : ""), Math.min(W - 16, Math.max(left, x)), top + plotH + 6);
  }
  ctx.fillStyle = "#94a3b8"; ctx.textAlign = "left"; ctx.textBaseline = "top";
  ctx.fillText("Hz", 8, top - 1);
  ctx.textAlign = "center"; ctx.fillText("Time", left + plotW / 2, H - 15);
  ctx.strokeStyle = "#334155"; ctx.strokeRect(left + 0.5, top + 0.5, plotW - 1, plotH - 1);
}
const root = document.getElementById("songs");
const ctrl = DATA.control || {};
document.getElementById("control").textContent = ctrl.passed
  ? `FLAC excerpt (${ctrl.song}) minus itself = exact silence. Lag ${ctrl.lag_samples} samples, ${ctrl.nonzero_samples} nonzero samples. Pass.`
  : `FAILED: identical FLAC excerpt did not subtract to exact silence (lag ${ctrl.lag_samples}, nonzero samples ${ctrl.nonzero_samples}).`;
for (const t of DATA.tracks) {
  const sec = el("section", "song");
  sec.appendChild(el("h2", null, `Track ${t.index + 1}: ${t.title}`));
  sec.appendChild(el("div", "meta", `${t.uploader} · YouTube ID ${t.id}`));
  const m = t.metrics || {};
  const stats = el("div", "stats");
  stats.appendChild(el("span", "stat", `Opus residual: RMS ${fmt(m.opus_rms_dbfs)} dBFS · SNR (matched) ${fmt(m.opus_snr_db)} dB · raw SNR ${fmt(m.opus_raw_snr_db)} dB · gain ${signed(m.opus_gain_db)} dB`));
  stats.appendChild(el("span", "stat", `Spectral blend residual: RMS ${fmt(m.blend_rms_dbfs)} dBFS · SNR (matched) ${fmt(m.blend_snr_db)} dB · raw SNR ${fmt(m.blend_raw_snr_db)} dB · gain ${signed(m.blend_gain_db)} dB · vs Opus ${signed(m.snr_gain_db)} dB`));
  stats.appendChild(el("span", "stat", `Simple average residual: RMS ${fmt(m.avg_rms_dbfs)} dBFS · SNR (matched) ${fmt(m.avg_snr_db)} dB · raw SNR ${fmt(m.avg_raw_snr_db)} dB · gain ${signed(m.avg_gain_db)} dB · vs Opus ${signed(m.avg_snr_gain_db)} dB`));
  sec.appendChild(stats);
  const grid = el("div", "grid2");
  for (const [key, title, note, lagKey, corrKey] of [
    ["opus", "Opus residual", "Opus clip − FLAC", "opus_lag_ms", "opus_correlation"],
    ["blend", "Spectral blend residual", "Spectral blend − FLAC", "blend_lag_ms", "blend_correlation"],
    ["avg", "Simple average residual", "Simple average − FLAC", "avg_lag_ms", "avg_correlation"]
  ]) {
    const panel = el("div", "panel");
    panel.appendChild(el("h3", null, title));
    panel.appendChild(el("div", "hint", `${note} · lag ${fmt(m[lagKey])} ms · correlation ${fmtCorr(m[corrKey])}`));
    const audio = document.createElement("audio");
    audio.controls = true; audio.preload = "metadata"; audio.src = `audio/${t[key]}`;
    panel.appendChild(audio);
    const canvas = document.createElement("canvas");
    panel.appendChild(canvas);
    grid.appendChild(panel);
    drawSpectrogram(canvas, t.spectro[key]);
  }
  {
    const panel = el("div", "panel");
    panel.appendChild(el("h3", null, "Blend difference spectrogram"));
    panel.appendChild(el("div", "hint", `Simple average − spectral blend · RMS ${fmt(m.avg_minus_blend_rms_dbfs)} dBFS · difference between blends, not error against FLAC`));
    const canvas = document.createElement("canvas");
    panel.appendChild(canvas);
    grid.appendChild(panel);
    drawSpectrogram(canvas, t.spectro.blend_diff);
  }
  sec.appendChild(grid);
  const diffBox = el("div", "diffbox");
  const makeTable = (headers, rows) => {
    const wrap = el("div", "tablewrap");
    const table = document.createElement("table");
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    for (const h of headers) hr.appendChild(el("th", null, h));
    thead.appendChild(hr); table.appendChild(thead);
    const tbody = document.createElement("tbody");
    for (const row of rows) {
      const tr = document.createElement("tr");
      for (const cell of row) tr.appendChild(el("td", null, cell));
      tbody.appendChild(tr);
    }
    table.appendChild(tbody); wrap.appendChild(table); return wrap;
  };
  diffBox.appendChild(el("h3", null, "Spectrogram difference vs FLAC"));
  diffBox.appendChild(el("p", "hint", "Pixel-by-pixel comparison over the whole 688 × 324 grid. Lower is closer. FLAC is the zero-error reference. Spectral magnitude only."));
  diffBox.appendChild(makeTable(
    ["Version", "Mean |Δ| (dB)", "RMS Δ (dB)", "Within ±3 dB (%)", "Outside ±3 dB (%)"],
    [
      ["FLAC (reference)", "0.00", "0.00", "100.00", "0.00"],
      ["Raw YouTube Opus (baseline)", fmt(m.spec_opus_mean_abs_db), fmt(m.spec_opus_rms_db), fmt(m.spec_opus_within_3db_pct), fmt(m.spec_opus_outside_3db_pct)],
      ["Spectral-weighted blend", fmt(m.spec_blend_mean_abs_db), fmt(m.spec_blend_rms_db), fmt(m.spec_blend_within_3db_pct), fmt(m.spec_blend_outside_3db_pct)],
      ["Simple average", fmt(m.spec_avg_mean_abs_db), fmt(m.spec_avg_rms_db), fmt(m.spec_avg_within_3db_pct), fmt(m.spec_avg_outside_3db_pct)]
    ]
  ));
  diffBox.appendChild(el("h3", null, "Percent of raw Opus error (reference points)"));
  diffBox.appendChild(el("p", "hint", "FLAC = 0% error. Raw Opus = 100% error baseline. Recovered = drop from raw Opus error divided by raw Opus error on the same metric. Positive = closer than raw Opus; negative = worse. This is not a percent of sound quality."));
  diffBox.appendChild(makeTable(
    ["Version", "Mean |Δ| error left (%)", "Mean |Δ| error recovered (%)", "Outside-±3 dB cells left (%)", "Outside-±3 dB cells recovered (%)"],
    [
      ["FLAC (reference)", "0.0", "100.0", "0.0", "100.0"],
      ["Raw YouTube Opus (baseline)", "100.0", "0.0", "100.0", "0.0"],
      ["Spectral-weighted blend", fmt(m.spec_blend_remaining_mean_pct), signed(m.spec_blend_improve_pct), fmt(m.spec_blend_remaining_outside_pct), signed(m.spec_blend_outside_recovered_pct)],
      ["Simple average", fmt(m.spec_avg_remaining_mean_pct), signed(m.spec_avg_improve_pct), fmt(m.spec_avg_remaining_outside_pct), signed(m.spec_avg_outside_recovered_pct)]
    ]
  ));
  sec.appendChild(diffBox);
  root.appendChild(sec);
}
</script>
</main></body></html>
"##;

fn null_page_html(data: &Value) -> String {
    let data_json = serde_json::to_string(data).unwrap_or_else(|_| "{}".into());
    NULL_PAGE_TEMPLATE.replace("__DATA__", &data_json)
}

pub fn run_null_test(args: &[String]) -> Result<(), String> {
    let mut out_dir = PathBuf::from(DEFAULT_NULL_OUT);
    let mut results_path = PathBuf::from("experiments/real/results.json");
    let mut start_s = 30.0f64;
    let mut clip_s = 30.0f64;
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let mut val = |flag: &str| -> Result<String, String> {
            i += 1;
            args.get(i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--out-dir" { out_dir = PathBuf::from(val("--out-dir")?); }
        else if a == "--results" { results_path = PathBuf::from(val("--results")?); }
        else if a == "--start" { start_s = val("--start")?.parse().map_err(|_| "bad --start".to_string())?; }
        else if a == "--seconds" { clip_s = val("--seconds")?.parse().map_err(|_| "bad --seconds".to_string())?; }
        else { return Err(format!("unknown null-test option '{}'", a)); }
        i += 1;
    }
    if start_s < 0.0 || clip_s <= 0.0 { return Err("start must be non-negative and seconds must be positive".into()); }

    let results: Value = serde_json::from_str(&fs::read_to_string(&results_path).map_err(|e| format!("read {}: {}", results_path.display(), e))?)
        .map_err(|e| format!("results json: {}", e))?;
    let real_root = results_path.parent().unwrap_or_else(|| Path::new(".")).to_path_buf();
    let mut songs: Vec<Value> = results.get("songs").and_then(Value::as_array).cloned().unwrap_or_default();
    if songs.is_empty() { return Err(format!("{} has no valid songs", results_path.display())); }
    songs.sort_by(|a, b| a.get("song").and_then(Value::as_str).unwrap_or("").cmp(b.get("song").and_then(Value::as_str).unwrap_or("")));

    let audio_dir = out_dir.join("audio");
    fs::create_dir_all(&audio_dir).map_err(|e| format!("mkdir {}: {}", audio_dir.display(), e))?;
    let start_frame = (start_s * SAMPLE_RATE as f64).round() as usize;
    let clip_frames = (clip_s * SAMPLE_RATE as f64).round() as usize;
    let decode_limit = Some(start_s + clip_s + 24.0);
    let round6 = |x: f64| (x * 1_000_000.0).round() / 1_000_000.0;
    let mut tracks = Vec::new();
    let mut manifest_tracks = Vec::new();
    let mut control: Option<Value> = None;

    for s in &songs {
        let sid = s.get("song").and_then(Value::as_str).unwrap_or("").to_string();
        let title = s.get("title").and_then(Value::as_str).unwrap_or("").to_string();
        let uploader = s.get("uploader").and_then(Value::as_str).unwrap_or("").to_string();
        let chosen_files: Vec<String> = s.get("rule_chosen_files").and_then(Value::as_array).into_iter().flatten()
            .filter_map(|v| v.as_str().map(str::to_string)).collect();
        let copies: Vec<Value> = s.get("copies").and_then(Value::as_array).cloned().unwrap_or_default();
        if chosen_files.len() != 2 {
            eprintln!("skipping {}: rule did not select two copies", sid);
            continue;
        }
        let find_copy = |rel: &str| copies.iter().find(|c| c.get("file").and_then(Value::as_str) == Some(rel));
        let is_family = |rel: &str, fam: &str| find_copy(rel).and_then(|c| c.get("family")).and_then(Value::as_str) == Some(fam);
        let aac_pos = chosen_files.iter().position(|rel| is_family(rel, "aac")).unwrap_or(0);
        let opus_pos = chosen_files.iter().position(|rel| is_family(rel, "opus")).unwrap_or(if aac_pos == 0 { 1 } else { 0 });
        let song_dir = real_root.join(&sid);
        let ref_rel = s.pointer("/reference/file").and_then(Value::as_str).unwrap_or("reference.flac");
        let mut audios = Vec::with_capacity(3);
        audios.push(decode(&song_dir.join(ref_rel), decode_limit).map_err(|e| format!("{} reference: {}", sid, e))?);
        let mut src_ok = true;
        for rel in &chosen_files {
            match decode(&song_dir.join(rel), decode_limit) {
                Ok(a) => audios.push(a),
                Err(e) => { eprintln!("skipping {}: {}: {}", sid, rel, e); src_ok = false; break; }
            }
        }
        if !src_ok || audios.len() != 3 { continue; }
        let aligned = align_sources(&audios).map_err(|e| format!("{} align: {}", sid, e))?;
        if aligned.sources[0].frames() <= start_frame + clip_frames {
            eprintln!("skipping {}: too short after alignment", sid);
            continue;
        }
        let blend = fuse_sources(&aligned.sources[1..], Method::SpectralWeighted)?;
        let avg = fuse_sources(&aligned.sources[1..], Method::WaveformAvg)?;
        let end_frame = start_frame + clip_frames;
        let ref_clip = aligned.sources[0].slice_frames(start_frame, end_frame);
        let opus_clip = aligned.sources[1 + opus_pos].slice_frames(start_frame, end_frame);
        let blend_clip = blend.slice_frames(start_frame, end_frame);
        let avg_clip = avg.slice_frames(start_frame, end_frame);
        let (opus_res, opus_gain) = residual_for(&ref_clip, &opus_clip);
        let (blend_res, blend_gain) = residual_for(&ref_clip, &blend_clip);
        let (avg_res, avg_gain) = residual_for(&ref_clip, &avg_clip);
        let opus_raw_res = raw_residual_for(&ref_clip, &opus_clip);
        let blend_raw_res = raw_residual_for(&ref_clip, &blend_clip);
        let avg_raw_res = raw_residual_for(&ref_clip, &avg_clip);
        let blend_diff = raw_residual_for(&blend_clip, &avg_clip);

        let opus_snr = snr_db(&ref_clip, &opus_res);
        let blend_snr = snr_db(&ref_clip, &blend_res);
        let avg_snr = snr_db(&ref_clip, &avg_res);
        let opus_raw_snr = snr_db(&ref_clip, &opus_raw_res);
        let blend_raw_snr = snr_db(&ref_clip, &blend_raw_res);
        let avg_raw_snr = snr_db(&ref_clip, &avg_raw_res);
        let opus_rms = rms_dbfs(&opus_res);
        let blend_rms = rms_dbfs(&blend_res);
        let avg_rms = rms_dbfs(&avg_res);
        let avg_minus_blend_rms = rms_dbfs(&blend_diff);
        let opus_gain_db = 20.0 * opus_gain.max(1e-12).log10();
        let blend_gain_db = 20.0 * blend_gain.max(1e-12).log10();
        let avg_gain_db = 20.0 * avg_gain.max(1e-12).log10();
        let opus_lag_ms = aligned.lags[1 + opus_pos] as f64 * 1000.0 / SAMPLE_RATE as f64;
        let blend_lag_ms = 0.0f64;
        let avg_lag_ms = 0.0f64;
        let opus_corr = correlation(&ref_clip, &opus_clip);
        let blend_corr = correlation(&ref_clip, &blend_clip);
        let avg_corr = correlation(&ref_clip, &avg_clip);
        let snr_gain = blend_snr - opus_snr;
        let avg_snr_gain = avg_snr - opus_snr;
        if control.is_none() {
            control = Some(null_control(&ref_clip, &sid));
        }

        let duration_s = ref_clip.frames() as f64 / SAMPLE_RATE as f64;
        let ref_spec = spectrogram_power_hi(&ref_clip.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let ref_peak = spec_peak(&ref_spec);
        let opus_res_power = spectrogram_power_hi(&opus_res.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let blend_res_power = spectrogram_power_hi(&blend_res.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let avg_res_power = spectrogram_power_hi(&avg_res.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let blend_diff_power = spectrogram_power_hi(&blend_diff.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let opus_clip_power = spectrogram_power_hi(&opus_clip.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let blend_clip_power = spectrogram_power_hi(&blend_clip.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let avg_clip_power = spectrogram_power_hi(&avg_clip.mono(), duration_s, SPEC_COLS, SPEC_ROWS);
        let opus_spec = spec_to_b64(&opus_res_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let blend_spec = spec_to_b64(&blend_res_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let avg_spec = spec_to_b64(&avg_res_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let blend_diff_spec = spec_to_b64(&blend_diff_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let (spec_opus_mean, spec_opus_rms, spec_opus_within3) = spec_diff_stats(&ref_spec, &opus_clip_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let (spec_blend_mean, spec_blend_rms, spec_blend_within3) = spec_diff_stats(&ref_spec, &blend_clip_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let (spec_avg_mean, spec_avg_rms, spec_avg_within3) = spec_diff_stats(&ref_spec, &avg_clip_power, ref_peak, SPEC_ROWS, SPEC_COLS);
        let spec_opus_outside3 = 100.0 - spec_opus_within3;
        let spec_blend_outside3 = 100.0 - spec_blend_within3;
        let spec_avg_outside3 = 100.0 - spec_avg_within3;
        let spec_blend_improve_db = spec_opus_mean - spec_blend_mean;
        let spec_blend_improve_pct = 100.0 * spec_blend_improve_db / spec_opus_mean.max(1e-12);
        let spec_avg_improve_db = spec_opus_mean - spec_avg_mean;
        let spec_avg_improve_pct = 100.0 * spec_avg_improve_db / spec_opus_mean.max(1e-12);
        let spec_blend_remaining_mean_pct = 100.0 * spec_blend_mean / spec_opus_mean.max(1e-12);
        let spec_avg_remaining_mean_pct = 100.0 * spec_avg_mean / spec_opus_mean.max(1e-12);
        let spec_blend_remaining_outside_pct = 100.0 * spec_blend_outside3 / spec_opus_outside3.max(1e-12);
        let spec_avg_remaining_outside_pct = 100.0 * spec_avg_outside3 / spec_opus_outside3.max(1e-12);
        let spec_blend_outside_recovered_pct = 100.0 * (spec_opus_outside3 - spec_blend_outside3) / spec_opus_outside3.max(1e-12);
        let spec_avg_outside_recovered_pct = 100.0 * (spec_opus_outside3 - spec_avg_outside3) / spec_opus_outside3.max(1e-12);
        let opus_name = format!("{}_opus_residual.flac", sid);
        let blend_name = format!("{}_blend_residual.flac", sid);
        let avg_name = format!("{}_avg_residual.flac", sid);
        write_residual_flac(&opus_res, &audio_dir.join(&opus_name))?;
        write_residual_flac(&blend_res, &audio_dir.join(&blend_name))?;
        write_residual_flac(&avg_res, &audio_dir.join(&avg_name))?;

        let mut metrics = json!({
            "opus_snr_db": round6(opus_snr),
            "blend_snr_db": round6(blend_snr),
            "avg_snr_db": round6(avg_snr),
            "opus_raw_snr_db": round6(opus_raw_snr),
            "blend_raw_snr_db": round6(blend_raw_snr),
            "avg_raw_snr_db": round6(avg_raw_snr),
            "opus_rms_dbfs": round6(opus_rms),
            "blend_rms_dbfs": round6(blend_rms),
            "avg_rms_dbfs": round6(avg_rms),
            "avg_minus_blend_rms_dbfs": round6(avg_minus_blend_rms),
            "opus_gain_db": round6(opus_gain_db),
            "blend_gain_db": round6(blend_gain_db),
            "avg_gain_db": round6(avg_gain_db),
            "opus_lag_ms": round6(opus_lag_ms),
            "blend_lag_ms": round6(blend_lag_ms),
            "avg_lag_ms": round6(avg_lag_ms),
            "opus_correlation": round6(opus_corr),
            "blend_correlation": round6(blend_corr),
            "avg_correlation": round6(avg_corr),
            "snr_gain_db": round6(snr_gain),
            "avg_snr_gain_db": round6(avg_snr_gain),
        });
        let spec_metrics = json!({
            "spec_opus_mean_abs_db": round6(spec_opus_mean),
            "spec_opus_rms_db": round6(spec_opus_rms),
            "spec_opus_within_3db_pct": round6(spec_opus_within3),
            "spec_opus_outside_3db_pct": round6(spec_opus_outside3),
            "spec_blend_mean_abs_db": round6(spec_blend_mean),
            "spec_blend_rms_db": round6(spec_blend_rms),
            "spec_blend_within_3db_pct": round6(spec_blend_within3),
            "spec_blend_outside_3db_pct": round6(spec_blend_outside3),
            "spec_blend_improve_db": round6(spec_blend_improve_db),
            "spec_blend_improve_pct": round6(spec_blend_improve_pct),
            "spec_blend_remaining_mean_pct": round6(spec_blend_remaining_mean_pct),
            "spec_blend_remaining_outside_pct": round6(spec_blend_remaining_outside_pct),
            "spec_blend_outside_recovered_pct": round6(spec_blend_outside_recovered_pct),
            "spec_avg_mean_abs_db": round6(spec_avg_mean),
            "spec_avg_rms_db": round6(spec_avg_rms),
            "spec_avg_within_3db_pct": round6(spec_avg_within3),
            "spec_avg_outside_3db_pct": round6(spec_avg_outside3),
            "spec_avg_improve_db": round6(spec_avg_improve_db),
            "spec_avg_improve_pct": round6(spec_avg_improve_pct),
            "spec_avg_remaining_mean_pct": round6(spec_avg_remaining_mean_pct),
            "spec_avg_remaining_outside_pct": round6(spec_avg_remaining_outside_pct),
            "spec_avg_outside_recovered_pct": round6(spec_avg_outside_recovered_pct),
        });
        if let (Some(base), Some(spec)) = (metrics.as_object_mut(), spec_metrics.as_object()) {
            for (k, v) in spec {
                base.insert(k.clone(), v.clone());
            }
        }
        let index = tracks.len();
        tracks.push(json!({
            "index": index,
            "id": sid,
            "title": title,
            "uploader": uploader,
            "opus": opus_name,
            "blend": blend_name,
            "avg": avg_name,
            "metrics": metrics,
            "spectro": {
                "opus": opus_spec,
                "blend": blend_spec,
                "avg": avg_spec,
                "blend_diff": blend_diff_spec,
            },
        }));
        manifest_tracks.push(json!({
            "index": index,
            "id": sid,
            "title": title,
            "uploader": uploader,
            "opus_residual": opus_name,
            "blend_residual": blend_name,
            "avg_residual": avg_name,
            "metrics": metrics,
        }));
    }
    if tracks.is_empty() { return Err("no null-test tracks could be prepared".into()); }

    let control = control.unwrap_or_else(|| json!({
        "description": "identical FLAC excerpt minus itself with gain 1",
        "passed": false,
        "lag_samples": null,
        "nonzero_samples": null,
    }));
    let data = json!({
        "rows": SPEC_ROWS,
        "cols": SPEC_COLS,
        "db_floor": SPEC_DB_FLOOR,
        "clip_seconds": clip_s,
        "clip_start_s": start_s,
        "control": control.clone(),
        "tracks": tracks,
    });
    let html = null_page_html(&data);
    fs::write(out_dir.join("index.html"), html).map_err(|e| format!("write null page: {}", e))?;
    let manifest = json!({
        "tool": "audio-reconstruct null-test (Rust)",
        "generated_at": now_iso(),
        "page": format!("{}/index.html", out_dir.display()),
        "clip_start_s": start_s,
        "clip_seconds": clip_s,
        "n_tracks": manifest_tracks.len(),
        "spec_grid": {
            "cols": SPEC_COLS,
            "rows": SPEC_ROWS,
            "stft_window": STFT_WIN,
            "stft_hop": STFT_HOP,
            "db_floor": SPEC_DB_FLOOR,
            "display_cell_quantization": "8-bit for the canvas only; tables use full precision",
        },
        "method": "align to FLAC reference; audio uses least-squares level-matched residual = clip - FLAC; raw equal-gain SNR, gain dB, source lag, correlation and identical-file control reported; 3 audio residuals plus a fourth spectrogram of simple average - spectral blend per song (not error against FLAC, no audio); 24-bit FLAC; spectrograms dense 4096-sample Hann STFT (hop 512) at 688x324 cells, one cell per canvas plot pixel, raw 8-bit cells with no image interpolation or compression; shared colour scale relative to FLAC spectral peak; whole-grid spectral difference tables vs FLAC with reference rows (FLAC = 0 error, raw Opus = 100% error baseline) and baseline-normalized remaining/recovered percentages for mean abs dB and outside-3dB cells",
        "control": control,
        "tracks": manifest_tracks,
    });
    fs::write(out_dir.join("manifest.json"), serde_json::to_string_pretty(&manifest).unwrap() + "\n")
        .map_err(|e| format!("write null manifest: {}", e))?;
    println!("wrote {} ({} songs, {} s null-test clips from {} s)", out_dir.join("index.html").display(), manifest_tracks.len(), clip_s, start_s);
    Ok(())
}
