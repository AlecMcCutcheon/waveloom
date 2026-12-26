use crate::audio::Audio;
use crate::dsp::hann;
use rustfft::{num_complex::Complex, FftPlanner};

type C = Complex<f32>;

#[derive(Clone, Copy, Debug)]
pub enum Method {
    WaveformAvg,
    SpectralAvg,
    SpectralWeighted,
    SpectralMedian,
    SpectralFuse,
}

impl Method {
    pub fn parse(name: &str) -> Option<Method> {
        match name {
            "waveform-avg" => Some(Method::WaveformAvg),
            "spectral-avg" => Some(Method::SpectralAvg),
            "spectral-weighted" => Some(Method::SpectralWeighted),
            "spectral-median" => Some(Method::SpectralMedian),
            "spectral-fuse" => Some(Method::SpectralFuse),
            _ => None,
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Method::WaveformAvg => "waveform-avg",
            Method::SpectralAvg => "spectral-avg",
            Method::SpectralWeighted => "spectral-weighted",
            Method::SpectralMedian => "spectral-median",
            Method::SpectralFuse => "spectral-fuse",
        }
    }
}

pub fn fuse_sources(sources: &[Audio], method: Method) -> Result<Audio, String> {
    let weights = vec![1.0f32; sources.len()];
    fuse_sources_weighted(sources, method, &weights)
}

/// Fuse sources with a non-negative reliability weight for each source.
/// Weights do not need to be normalized. Uniform weights match `fuse_sources`.
pub fn fuse_sources_weighted(
    sources: &[Audio],
    method: Method,
    weights: &[f32],
) -> Result<Audio, String> {
    let refs: Vec<&Audio> = sources.iter().collect();
    fuse_refs_weighted(&refs, method, weights)
}

/// Like `fuse_sources_weighted`, but borrows each source and avoids cloning.
pub fn fuse_refs_weighted(
    sources: &[&Audio],
    method: Method,
    weights: &[f32],
) -> Result<Audio, String> {
    if sources.is_empty() {
        return Err("no sources to fuse".into());
    }
    if weights.len() != sources.len() {
        return Err("fuse_sources_weighted needs one weight per source".into());
    }
    let clean: Vec<f32> = weights
        .iter()
        .map(|w| if w.is_finite() && *w > 0.0 { *w } else { 0.0 })
        .collect();
    if clean.iter().sum::<f32>() <= 0.0 {
        return Err("fuse_sources_weighted needs at least one positive weight".into());
    }
    if sources.len() == 1 {
        return Ok(sources[0].clone());
    }
    let frames = sources[0].frames();
    if sources.iter().any(|s| s.frames() != frames) {
        return Err("fuse_sources needs equally long aligned sources".into());
    }
    let wsum: f32 = clean.iter().sum();
    let norm: Vec<f32> = clean.iter().map(|w| w / wsum).collect();

    match method {
        Method::WaveformAvg => {
            let mut samples = vec![0.0f32; sources[0].samples.len()];
            for (src, w) in sources.iter().zip(norm.iter()) {
                if *w <= 0.0 {
                    continue;
                }
                for (i, &v) in src.samples.iter().enumerate() {
                    samples[i] += v * w;
                }
            }
            Ok(Audio { samples })
        }
        _ => spectral_fuse(sources, method, &clean),
    }
}

fn spectral_fuse(sources: &[&Audio], method: Method, weights: &[f32]) -> Result<Audio, String> {
    let frames = sources[0].frames();
    let k = sources.len();
    let uniform = weights.iter().all(|w| (*w - weights[0]).abs() <= 1e-9);
    let win_n = 2048usize;
    let hop = 512usize;
    let pad = win_n;
    let window = hann(win_n);
    let padded_len = frames + 2 * pad;
    let span = padded_len.saturating_sub(win_n);
    let n_frames = span.div_ceil(hop) + 1;
    let out_len = (n_frames - 1) * hop + win_n;

    let mut norm = vec![0.0f32; out_len];
    for t in 0..n_frames {
        let start = t * hop;
        for n in 0..win_n {
            norm[start + n] += window[n] * window[n];
        }
    }

    let mut planner = FftPlanner::<f32>::new();
    let forward = planner.plan_fft_forward(win_n);
    let inverse = planner.plan_fft_inverse(win_n);
    let bins = win_n / 2 + 1;

    let mut spectra: Vec<Vec<C>> = (0..k)
        .map(|_| vec![C::new(0.0, 0.0); win_n])
        .collect();
    let mut out_buf = vec![C::new(0.0, 0.0); win_n];
    let mut scratch_mags: Vec<f32> = Vec::with_capacity(k);
    let mut active: Vec<usize> = Vec::with_capacity(k);
    let mut mags = vec![0.0f32; k];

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
                for si in 0..k {
                    let z = spectra[si][j];
                    mags[si] = z.norm();
                }
                let out_z = match method {
                    Method::SpectralAvg => fuse_avg(j, k, &spectra, &mags, weights),
                    Method::SpectralWeighted => fuse_weighted(j, k, &spectra, &mags, weights),
                    Method::SpectralMedian => {
                        if uniform {
                            fuse_median(j, k, &spectra, &mags, &mut scratch_mags)
                        } else {
                            fuse_median_weighted(j, k, &spectra, &mags, weights)
                        }
                    }
                    Method::SpectralFuse => fuse_adaptive(
                        j,
                        k,
                        &spectra,
                        &mags,
                        weights,
                        &mut active,
                        &mut scratch_mags,
                    ),
                    Method::WaveformAvg => unreachable!(),
                };
                out_buf[j] = out_z;
            }
            // Keep the spectrum real-valued in the time domain.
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

fn phase_unit(z: C) -> C {
    let n = z.norm();
    if n > 1e-12 {
        z / n
    } else {
        C::new(1.0, 0.0)
    }
}

fn max_index(mags: &[f32]) -> usize {
    let mut idx = 0usize;
    let mut best = f32::MIN;
    for (i, &m) in mags.iter().enumerate() {
        if m > best {
            best = m;
            idx = i;
        }
    }
    idx
}

fn fuse_avg(j: usize, k: usize, spectra: &[Vec<C>], mags: &[f32], weights: &[f32]) -> C {
    let sum_w: f32 = weights.iter().sum();
    let mean_mag = mags
        .iter()
        .zip(weights.iter())
        .map(|(m, w)| m * w)
        .sum::<f32>()
        / sum_w;
    let mut phase_vec = C::new(0.0, 0.0);
    for si in 0..k {
        phase_vec += spectra[si][j] * weights[si];
    }
    let unit = if phase_vec.norm() > 1e-9 {
        phase_unit(phase_vec)
    } else {
        phase_unit(spectra[max_index(mags)][j])
    };
    unit * mean_mag
}

fn fuse_weighted(j: usize, k: usize, spectra: &[Vec<C>], mags: &[f32], weights: &[f32]) -> C {
    let mut sum_mag = 0.0f32;
    let mut sum_sq = 0.0f32;
    let mut phase_vec = C::new(0.0, 0.0);
    for si in 0..k {
        let m = mags[si];
        let w = weights[si];
        sum_mag += w * m;
        sum_sq += w * m * m;
        phase_vec += spectra[si][j] * w;
    }
    if sum_mag <= 1e-12 {
        return C::new(0.0, 0.0);
    }
    let out_mag = sum_sq / sum_mag;
    let unit = if phase_vec.norm() > 1e-9 {
        phase_unit(phase_vec)
    } else {
        phase_unit(spectra[max_index(mags)][j])
    };
    unit * out_mag
}

fn fuse_median_weighted(
    j: usize,
    k: usize,
    spectra: &[Vec<C>],
    mags: &[f32],
    weights: &[f32],
) -> C {
    let mut pairs: Vec<(f32, f32)> = (0..k).map(|i| (mags[i], weights[i])).collect();
    pairs.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let total: f32 = weights.iter().sum();
    let half = 0.5 * total;
    let mut acc = 0.0f32;
    let mut median = pairs.last().map(|p| p.0).unwrap_or(0.0);
    for i in 0..pairs.len() {
        acc += pairs[i].1;
        if acc > half + 1e-9 {
            median = pairs[i].0;
            break;
        }
        if (acc - half).abs() <= 1e-9 && i + 1 < pairs.len() {
            median = 0.5 * (pairs[i].0 + pairs[i + 1].0);
            break;
        }
    }
    let mut phase_vec = C::new(0.0, 0.0);
    for si in 0..k {
        phase_vec += spectra[si][j] * weights[si];
    }
    let unit = if phase_vec.norm() > 1e-9 {
        phase_unit(phase_vec)
    } else {
        phase_unit(spectra[max_index(mags)][j])
    };
    unit * median
}

fn fuse_median(
    j: usize,
    k: usize,
    spectra: &[Vec<C>],
    mags: &[f32],
    scratch: &mut Vec<f32>,
) -> C {
    scratch.clear();
    scratch.extend_from_slice(mags);
    scratch.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let median = if k % 2 == 1 {
        scratch[k / 2]
    } else {
        0.5 * (scratch[k / 2 - 1] + scratch[k / 2])
    };
    let mut phase_vec = C::new(0.0, 0.0);
    for si in 0..k {
        phase_vec += spectra[si][j];
    }
    let unit = if phase_vec.norm() > 1e-9 {
        phase_unit(phase_vec)
    } else {
        phase_unit(spectra[max_index(mags)][j])
    };
    unit * median
}

fn fuse_adaptive(
    j: usize,
    k: usize,
    spectra: &[Vec<C>],
    mags: &[f32],
    weights: &[f32],
    active: &mut Vec<usize>,
    scratch: &mut Vec<f32>,
) -> C {
    let m_max = mags
        .iter()
        .zip(weights.iter())
        .filter(|(_, w)| **w > 0.0)
        .map(|(m, _)| *m)
        .fold(0.0f32, f32::max);
    if m_max <= 1e-9 {
        return C::new(0.0, 0.0);
    }
    active.clear();
    let threshold = m_max * 0.2;
    for si in 0..k {
        if weights[si] > 0.0 && mags[si] >= threshold {
            active.push(si);
        }
    }
    if active.is_empty() {
        return C::new(0.0, 0.0);
    }
    if active.len() == 1 {
        return spectra[active[0]][j];
    }

    let mut med = 0.0f32;
    let use_reliability = active.len() >= 3;
    if use_reliability {
        scratch.clear();
        for &si in active.iter() {
            scratch.push(mags[si]);
        }
        scratch.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let n = scratch.len();
        med = if n % 2 == 1 {
            scratch[n / 2]
        } else {
            0.5 * (scratch[n / 2 - 1] + scratch[n / 2])
        };
    }

    let mut weight_sum = 0.0f32;
    let mut mag_sum = 0.0f32;
    let mut phase_vec = C::new(0.0, 0.0);
    for &si in active.iter() {
        let m = mags[si];
        let rel = if use_reliability {
            let scale = med * 0.6 + 1e-6;
            let d = (m - med) / scale;
            1.0 / (1.0 + d * d)
        } else {
            1.0
        };
        let w = rel * weights[si];
        weight_sum += w;
        mag_sum += w * m;
        phase_vec += phase_unit(spectra[si][j]) * w;
    }
    if weight_sum <= 1e-12 {
        return spectra[max_index(mags)][j];
    }
    let out_mag = mag_sum / weight_sum;
    let unit = if phase_vec.norm() > 1e-6 {
        phase_unit(phase_vec)
    } else {
        phase_unit(spectra[max_index(mags)][j])
    };
    unit * out_mag
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::audio::SAMPLE_RATE;

    fn signal(frames: usize) -> Audio {
        let mut samples = Vec::with_capacity(frames * 2);
        for i in 0..frames {
            let t = i as f32 / SAMPLE_RATE as f32;
            let l = 0.35 * (2.0 * std::f32::consts::PI * 440.0 * t).sin()
                + 0.15 * (2.0 * std::f32::consts::PI * 5000.0 * t).sin();
            let r = 0.3 * (2.0 * std::f32::consts::PI * 660.0 * t).sin();
            samples.push(l);
            samples.push(r);
        }
        Audio { samples }
    }

    #[test]
    fn spectral_fusion_preserves_identical_sources() {
        let a = signal(SAMPLE_RATE); // 1 second
        let out = fuse_sources(&[a.clone(), a.clone()], Method::SpectralFuse).unwrap();
        let max_err = out
            .samples
            .iter()
            .zip(a.samples.iter())
            .map(|(x, y)| (x - y).abs())
            .fold(0.0f32, f32::max);
        assert!(max_err < 2e-3, "max_err={max_err}");
    }

    #[test]
    fn waveform_average_of_two_identical_sources_is_identity() {
        let a = signal(4800);
        let out = fuse_sources(&[a.clone(), a.clone()], Method::WaveformAvg).unwrap();
        assert_eq!(out.samples, a.samples);
    }

    fn max_abs_diff(a: &Audio, b: &Audio) -> f32 {
        a.samples
            .iter()
            .zip(b.samples.iter())
            .map(|(x, y)| (x - y).abs())
            .fold(0.0f32, f32::max)
    }

    #[test]
    fn all_spectral_methods_preserve_identical_sources_and_length() {
        let a = signal(4800);
        for method in [Method::SpectralAvg, Method::SpectralWeighted, Method::SpectralMedian] {
            let out = fuse_sources(&[a.clone(), a.clone()], method).unwrap();
            assert_eq!(out.frames(), a.frames(), "{:?} changed length", method);
            let err = max_abs_diff(&a, &out);
            assert!(err < 5e-3, "{:?} max_err={} ", method, err);
        }
    }

    #[test]
    fn weights_select_sources_and_are_validated() {
        let a = signal(4800);
        let mut b = signal(4800);
        for s in &mut b.samples {
            *s = -*s + 0.05;
        }
        let wavg = fuse_sources_weighted(&[a.clone(), b.clone()], Method::WaveformAvg, &[1.0, 0.0]).unwrap();
        assert_eq!(wavg.samples, a.samples);
        for method in [Method::SpectralWeighted, Method::SpectralAvg] {
            let out = fuse_sources_weighted(&[a.clone(), b.clone()], method, &[1.0, 0.0]).unwrap();
            let err = max_abs_diff(&a, &out);
            assert!(err < 5e-3, "{:?} with zero weight on b: max_err={}", method, err);
        }
        assert!(fuse_sources_weighted(&[a.clone(), b.clone()], Method::WaveformAvg, &[1.0]).is_err());
        assert!(fuse_sources_weighted(&[a.clone(), b.clone()], Method::SpectralAvg, &[0.0, 0.0]).is_err());
        assert!(fuse_sources(&[], Method::WaveformAvg).is_err());
    }

    #[test]
    fn short_and_silent_inputs_finish_with_finite_output() {
        let short = signal(300);
        let silent = Audio { samples: vec![0.0; 300 * 2] };
        for method in [Method::WaveformAvg, Method::SpectralAvg, Method::SpectralWeighted, Method::SpectralMedian, Method::SpectralFuse] {
            let out = fuse_sources(&[short.clone(), short.clone()], method).unwrap();
            assert_eq!(out.frames(), 300, "{:?} changed short length", method);
            assert!(out.samples.iter().all(|s| s.is_finite()));
            let quiet = fuse_sources(&[silent.clone(), silent.clone()], method).unwrap();
            assert_eq!(quiet.frames(), 300, "{:?} changed silent length", method);
            assert!(quiet.samples.iter().all(|s| s.is_finite() && s.abs() < 1e-4), "{:?} produced {}", method, quiet.samples.iter().fold(0.0f32, |m, s| m.max(s.abs())));
        }
    }
}
