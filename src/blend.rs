use crate::audio::{Audio, SAMPLE_RATE};
use crate::dsp::hann;
use crate::fuse::{fuse_sources_weighted, Method};
use rustfft::{num_complex::Complex, FftPlanner};
use serde::{Deserialize, Serialize};
use std::path::Path;

type C = Complex<f32>;

const MAX_HZ: f64 = SAMPLE_RATE as f64 / 2.0;

fn default_crossover_hz() -> f64 {
    100.0
}

/// One band for `method: "band-weighted"`.
///
/// Bands must start at 0 Hz, meet without gaps and cover at least 0–24 kHz.
/// Weights are relative; they are normalized across sources. The input order
/// matches the order of the weights.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BandConfig {
    pub low_hz: f64,
    pub high_hz: f64,
    pub weights: Vec<f32>,
}

/// Versioned JSON blend configuration.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BlendConfig {
    pub version: u32,
    #[serde(default)]
    pub name: String,
    /// `spectral-weighted`, `spectral-avg`, `spectral-median`, `spectral-fuse`,
    /// `waveform-avg` or `band-weighted`.
    pub method: String,
    /// One relative weight per input. Used by the whole-file methods. Empty
    /// means equal weights.
    #[serde(default)]
    pub weights: Vec<f32>,
    /// Frequency bands for `method: "band-weighted"`.
    #[serde(default)]
    pub bands: Vec<BandConfig>,
    /// Width of the smooth crossover centered on each band edge. Must be no
    /// wider than the narrowest band.
    #[serde(default = "default_crossover_hz")]
    pub crossover_hz: f64,
    /// Optional human-readable labels for the input order.
    #[serde(default)]
    pub sources: Vec<String>,
    #[serde(default)]
    pub notes: String,
}

#[derive(Clone, Debug)]
struct ValidBand {
    low_hz: f64,
    high_hz: f64,
    weights: Vec<f32>,
}

#[derive(Clone, Debug)]
struct ValidatedBlend {
    method: String,
    weights: Vec<f32>,
    bands: Vec<ValidBand>,
    crossover_hz: f64,
}

impl BlendConfig {
    pub fn from_json_str(text: &str) -> Result<Self, String> {
        serde_json::from_str(text).map_err(|e| format!("invalid blend config JSON: {e}"))
    }

    pub fn load(path: &Path) -> Result<Self, String> {
        let text = std::fs::read_to_string(path)
            .map_err(|e| format!("could not read config {}: {e}", path.display()))?;
        Self::from_json_str(&text)
    }

    fn validate_for(&self, n_sources: usize) -> Result<ValidatedBlend, String> {
        if self.version != 1 {
            return Err(format!(
                "unsupported blend config version {}; expected 1",
                self.version
            ));
        }
        if n_sources == 0 {
            return Err("at least one source is needed".into());
        }
        if !self.sources.is_empty() && self.sources.len() != n_sources {
            return Err(format!(
                "config lists {} source labels but {} inputs were given",
                self.sources.len(),
                n_sources
            ));
        }
        if self.method == "band-weighted" {
            return self.validate_bands(n_sources);
        }
        Method::parse(&self.method)
            .ok_or_else(|| format!("unknown blend method '{}'", self.method))?;
        let weights = if self.weights.is_empty() {
            vec![1.0 / n_sources as f32; n_sources]
        } else {
            normalized_weights(&self.weights, n_sources, "config weights")?
        };
        if !self.bands.is_empty() {
            return Err("bands are only allowed with method 'band-weighted'".into());
        }
        Ok(ValidatedBlend {
            method: self.method.clone(),
            weights,
            bands: Vec::new(),
            crossover_hz: 0.0,
        })
    }

    fn validate_bands(&self, n_sources: usize) -> Result<ValidatedBlend, String> {
        if self.bands.is_empty() {
            return Err("band-weighted config needs at least one band".into());
        }
        if !self.crossover_hz.is_finite() || self.crossover_hz < 0.0 {
            return Err("crossover_hz must be a finite value >= 0".into());
        }
        let mut bands = Vec::with_capacity(self.bands.len());
        let mut prev_high = 0.0f64;
        let mut min_width = f64::INFINITY;
        for (i, band) in self.bands.iter().enumerate() {
            if !band.low_hz.is_finite() || !band.high_hz.is_finite() {
                return Err(format!("band {} has a non-finite edge", i + 1));
            }
            if band.low_hz < 0.0 || band.high_hz <= band.low_hz {
                return Err(format!(
                    "band {} needs 0 <= low_hz < high_hz (got {}..{})",
                    i + 1,
                    band.low_hz,
                    band.high_hz
                ));
            }
            if i == 0 && band.low_hz.abs() > 1e-6 {
                return Err("the first band must start at 0 Hz".into());
            }
            if i > 0 && (band.low_hz - prev_high).abs() > 1e-6 {
                return Err(format!(
                    "band {} starts at {} Hz but the previous band ends at {} Hz; bands must meet",
                    i + 1,
                    band.low_hz,
                    prev_high
                ));
            }
            let weights = normalized_weights(
                &band.weights,
                n_sources,
                &format!("weights for band {}", i + 1),
            )?;
            min_width = min_width.min(band.high_hz - band.low_hz);
            prev_high = band.high_hz;
            bands.push(ValidBand {
                low_hz: band.low_hz,
                high_hz: band.high_hz,
                weights,
            });
        }
        if prev_high + 1e-6 < MAX_HZ {
            return Err(format!(
                "the last band must end at or above 24000 Hz (ends at {prev_high})"
            ));
        }
        if bands.len() > 1 && self.crossover_hz > min_width + 1e-9 {
            return Err(format!(
                "crossover_hz {} is wider than the narrowest band ({:.3} Hz)",
                self.crossover_hz, min_width
            ));
        }
        Ok(ValidatedBlend {
            method: "band-weighted".into(),
            weights: Vec::new(),
            bands,
            crossover_hz: self.crossover_hz,
        })
    }
}

fn normalized_weights(weights: &[f32], n_sources: usize, what: &str) -> Result<Vec<f32>, String> {
    if weights.len() != n_sources {
        return Err(format!(
            "{what} needs {n_sources} values (one per input), got {}",
            weights.len()
        ));
    }
    let mut sum = 0.0f64;
    for &w in weights {
        if !w.is_finite() || w < 0.0 {
            return Err(format!("{what} must be finite and >= 0"));
        }
        sum += w as f64;
    }
    if sum <= 0.0 {
        return Err(format!("{what} must contain at least one positive value"));
    }
    Ok(weights.iter().map(|&w| (w as f64 / sum) as f32).collect())
}

fn smoothstep(x: f64) -> f64 {
    let t = x.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

impl ValidatedBlend {
    fn weights_at_hz(&self, hz: f64) -> Vec<f32> {
        let n = self.bands[0].weights.len();
        if self.crossover_hz > 0.0 {
            let half = self.crossover_hz * 0.5;
            for i in 0..self.bands.len().saturating_sub(1) {
                let edge = self.bands[i].high_hz;
                if hz > edge - half && hz < edge + half {
                    let t = smoothstep((hz - (edge - half)) / self.crossover_hz) as f32;
                    let a = &self.bands[i].weights;
                    let b = &self.bands[i + 1].weights;
                    return (0..n).map(|j| a[j] * (1.0 - t) + b[j] * t).collect();
                }
            }
        }
        if let Some(band) = self
            .bands
            .iter()
            .find(|b| hz >= b.low_hz - 1e-6 && hz <= b.high_hz + 1e-6)
        {
            return band.weights.clone();
        }
        if hz < 0.0 {
            self.bands[0].weights.clone()
        } else {
            self.bands[self.bands.len() - 1].weights.clone()
        }
    }
}

/// Blend already aligned, equally long sources using a parsed config.
pub fn blend_sources(sources: &[Audio], config: &BlendConfig) -> Result<Audio, String> {
    if sources.is_empty() {
        return Err("no sources to blend".into());
    }
    let spec = config.validate_for(sources.len())?;
    if sources.len() == 1 {
        return Ok(sources[0].clone());
    }
    if spec.method == "band-weighted" {
        let matched = gain_match_sources(sources);
        return band_fuse(&matched, &spec);
    }
    let method = Method::parse(&spec.method).ok_or_else(|| "unknown method".to_string())?;
    fuse_sources_weighted(sources, method, &spec.weights)
}

/// Match every source to source 0 with one least-squares gain. This prevents a
/// louder raw copy from dominating a band merely because of level differences.
fn gain_match_sources(sources: &[Audio]) -> Vec<Audio> {
    let reference = &sources[0];
    let mut matched = Vec::with_capacity(sources.len());
    matched.push(reference.clone());
    for src in &sources[1..] {
        let gain = crate::dsp::optimal_gain(reference, src);
        let mut scaled = src.clone();
        for sample in &mut scaled.samples {
            *sample = (*sample as f64 * gain) as f32;
        }
        matched.push(scaled);
    }
    matched
}

fn band_fuse(sources: &[Audio], spec: &ValidatedBlend) -> Result<Audio, String> {
    let frames = sources[0].frames();
    if sources.iter().any(|s| s.frames() != frames) {
        return Err("band-weighted blend needs equally long aligned sources".into());
    }
    let k = sources.len();
    let win_n = 4096usize;
    let hop = 1024usize;
    let pad = win_n;
    let window = hann(win_n);
    let padded_len = frames + 2 * pad;
    let n_frames = (padded_len.saturating_sub(win_n)) / hop + 1;
    let out_len = (n_frames - 1) * hop + win_n;
    let bins = win_n / 2 + 1;

    let mut norm = vec![0.0f32; out_len];
    for t in 0..n_frames {
        let start = t * hop;
        for n in 0..win_n {
            norm[start + n] += window[n] * window[n];
        }
    }
    let bin_weights: Vec<Vec<f32>> = (0..bins)
        .map(|j| {
            let hz = j as f64 * SAMPLE_RATE as f64 / win_n as f64;
            spec.weights_at_hz(hz)
        })
        .collect();

    let mut planner = FftPlanner::<f32>::new();
    let forward = planner.plan_fft_forward(win_n);
    let inverse = planner.plan_fft_inverse(win_n);
    let mut spectra: Vec<Vec<C>> = (0..k)
        .map(|_| vec![C::new(0.0, 0.0); win_n])
        .collect();
    let mut out_buf = vec![C::new(0.0, 0.0); win_n];
    let mut output = Audio {
        samples: vec![0.0f32; frames * 2],
    };

    for ch in 0..2 {
        let mut acc = vec![0.0f32; out_len];
        for t in 0..n_frames {
            let start = t * hop;
            for si in 0..k {
                let src = &sources[si];
                let buf = &mut spectra[si];
                for n in 0..win_n {
                    let idx = start + n;
                    let sample = if idx >= pad && idx < pad + frames {
                        src.samples[(idx - pad) * 2 + ch]
                    } else {
                        0.0
                    };
                    buf[n] = C::new(sample * window[n], 0.0);
                }
                forward.process(buf);
            }
            for j in 0..bins {
                let w = &bin_weights[j];
                let mut sum = C::new(0.0, 0.0);
                for si in 0..k {
                    sum += spectra[si][j] * w[si];
                }
                out_buf[j] = sum;
            }
            out_buf[0] = C::new(out_buf[0].re, 0.0);
            out_buf[win_n / 2] = C::new(out_buf[win_n / 2].re, 0.0);
            for j in 1..win_n / 2 {
                out_buf[win_n - j] = out_buf[j].conj();
            }
            inverse.process(&mut out_buf);
            let scale = 1.0 / win_n as f32;
            for n in 0..win_n {
                acc[start + n] += out_buf[n].re * scale * window[n];
            }
        }
        for i in 0..frames {
            let idx = pad + i;
            let v = if norm[idx] > 1e-8 {
                acc[idx] / norm[idx]
            } else {
                0.0
            };
            output.samples[i * 2 + ch] = v;
        }
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tone(freq: f32, amp: f32, secs: f32) -> Audio {
        let frames = (SAMPLE_RATE as f32 * secs) as usize;
        let mut samples = Vec::with_capacity(frames * 2);
        for i in 0..frames {
            let t = i as f32 / SAMPLE_RATE as f32;
            let v = amp * (2.0 * std::f32::consts::PI * freq * t).sin();
            samples.push(v);
            samples.push(v);
        }
        Audio { samples }
    }

    fn max_diff(a: &Audio, b: &Audio) -> f32 {
        a.samples
            .iter()
            .zip(b.samples.iter())
            .map(|(x, y)| (x - y).abs())
            .fold(0.0f32, f32::max)
    }

    fn sample_band_config() -> BlendConfig {
        BlendConfig::from_json_str(
            r#"{
                "version": 1,
                "name": "test-bands",
                "method": "band-weighted",
                "crossover_hz": 100,
                "bands": [
                    {"low_hz": 0, "high_hz": 500, "weights": [1, 0]},
                    {"low_hz": 500, "high_hz": 24000, "weights": [0, 1]}
                ]
            }"#,
        )
        .unwrap()
    }

    #[test]
    fn rule_preset_parses_and_matches_existing_fusion() {
        let cfg =
            BlendConfig::from_json_str(include_str!("../presets/rule-v1.json")).unwrap();
        let a = tone(440.0, 0.3, 0.1);
        let b = tone(660.0, 0.2, 0.1);
        let got = blend_sources(&[a.clone(), b.clone()], &cfg).unwrap();
        let want = crate::fuse::fuse_sources(&[a, b], Method::SpectralWeighted).unwrap();
        assert!(max_diff(&got, &want) < 1e-6);
    }

    #[test]
    fn band_weights_follow_edges_and_crossover() {
        let cfg = sample_band_config();
        let spec = cfg.validate_for(2).unwrap();
        let low = spec.weights_at_hz(100.0);
        assert!((low[0] - 1.0).abs() < 1e-6 && low[1].abs() < 1e-6);
        let mid = spec.weights_at_hz(500.0);
        assert!((mid[0] - 0.5).abs() < 1e-4 && (mid[1] - 0.5).abs() < 1e-4);
        let high = spec.weights_at_hz(5000.0);
        assert!(high[0].abs() < 1e-6 && (high[1] - 1.0).abs() < 1e-6);
    }

    #[test]
    fn band_fusion_gain_matches_inputs_to_first_source() {
        let quiet = tone(200.0, 0.3, 0.2);
        let mut loud = quiet.clone();
        for sample in &mut loud.samples {
            *sample *= 3.0;
        }
        let cfg = sample_band_config();
        let out = blend_sources(&[quiet.clone(), loud], &cfg).unwrap();
        assert!(
            max_diff(&out, &quiet) < 5e-3,
            "gain match failed: max_err={}",
            max_diff(&out, &quiet)
        );
    }

    #[test]
    fn band_fusion_preserves_identical_sources() {
        let a = tone(440.0, 0.3, 0.2);
        let cfg = sample_band_config();
        let out = blend_sources(&[a.clone(), a.clone()], &cfg).unwrap();
        assert!(max_diff(&out, &a) < 5e-3, "max_err={}", max_diff(&out, &a));
    }

    #[test]
    fn band_fusion_selects_low_and_high_sources() {
        let low = tone(200.0, 0.3, 0.2);
        let high = tone(8000.0, 0.3, 0.2);
        let cfg = sample_band_config();
        let out = blend_sources(&[low.clone(), high.clone()], &cfg).unwrap();
        let expected = Audio {
            samples: low
                .samples
                .iter()
                .zip(high.samples.iter())
                .map(|(a, b)| a + b)
                .collect(),
        };
        let start = (SAMPLE_RATE / 10) * 2;
        let end = expected.samples.len() - start;
        let mid_err = out.samples[start..end]
            .iter()
            .zip(expected.samples[start..end].iter())
            .map(|(x, y)| (x - y).abs())
            .fold(0.0f32, f32::max);
        assert!(mid_err < 5e-3, "mid max_err={mid_err}");
    }

    #[test]
    fn average_of_identical_sources_is_identity() {
        let a = tone(440.0, 0.3, 0.05);
        let got = blend_sources(
            &[a.clone(), a.clone()],
            &BlendConfig {
                version: 1,
                name: "avg".into(),
                method: "waveform-avg".into(),
                weights: vec![1.0, 1.0],
                bands: vec![],
                crossover_hz: 0.0,
                sources: vec![],
                notes: String::new(),
            },
        )
        .unwrap();
        assert_eq!(got.samples, a.samples);
    }

    #[test]
    fn invalid_configs_are_rejected() {
        let a = tone(440.0, 0.3, 0.02);
        let b = tone(660.0, 0.2, 0.02);
        let bad_version = BlendConfig::from_json_str(
            r#"{"version": 2, "method": "waveform-avg"}"#,
        )
        .unwrap();
        assert!(blend_sources(&[a.clone(), b.clone()], &bad_version).is_err());

        let bad_count = BlendConfig::from_json_str(
            r#"{"version": 1, "method": "waveform-avg", "weights": [1, 2, 3]}"#,
        )
        .unwrap();
        assert!(blend_sources(&[a.clone(), b.clone()], &bad_count).is_err());

        let negative = BlendConfig::from_json_str(
            r#"{"version": 1, "method": "waveform-avg", "weights": [1, -1]}"#,
        )
        .unwrap();
        assert!(blend_sources(&[a.clone(), b.clone()], &negative).is_err());

        let gap = BlendConfig::from_json_str(
            r#"{"version": 1, "method": "band-weighted", "bands": [
                {"low_hz": 0, "high_hz": 500, "weights": [1, 0]},
                {"low_hz": 600, "high_hz": 24000, "weights": [0, 1]}
            ]}"#,
        )
        .unwrap();
        assert!(blend_sources(&[a.clone(), b.clone()], &gap).is_err());

        let narrow = BlendConfig::from_json_str(
            r#"{"version": 1, "method": "band-weighted", "crossover_hz": 600, "bands": [
                {"low_hz": 0, "high_hz": 500, "weights": [1, 0]},
                {"low_hz": 500, "high_hz": 1000, "weights": [0, 1]},
                {"low_hz": 1000, "high_hz": 24000, "weights": [1, 0]}
            ]}"#,
        )
        .unwrap();
        assert!(blend_sources(&[a, b], &narrow).is_err());
    }
}
