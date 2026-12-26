use crate::audio::{Audio, SAMPLE_RATE};
use crate::dsp::{aligned_pair, hann, optimal_gain};
use rustfft::{num_complex::Complex, FftPlanner};
use serde::{Deserialize, Serialize};

type C = Complex<f32>;

const WIN_N: usize = 2048;
const HOP: usize = 512;
const FLOOR: f64 = 1e-7;

pub const BAND_DEFS: [(&str, f64, f64); 9] = [
    ("Sub <60", 0.0, 60.0),
    ("Bass 60-250", 60.0, 250.0),
    ("Low-mid 250-500", 250.0, 500.0),
    ("Mid 500-2k", 500.0, 2000.0),
    ("Upper-mid 2k-6k", 2000.0, 6000.0),
    ("Presence 6k-10k", 6000.0, 10000.0),
    ("Brilliance 10k-16k", 10000.0, 16000.0),
    ("Air 16k-20k", 16000.0, 20000.0),
    ("Air 20k-24k", 20000.0, 24000.0),
];

fn r6(v: f64) -> f64 {
    if !v.is_finite() {
        return 0.0;
    }
    (v * 1_000_000.0).round() / 1_000_000.0
}

fn snr(ref_energy: f64, err_energy: f64) -> f64 {
    if err_energy <= 1e-30 {
        return 150.0;
    }
    if ref_energy <= 1e-30 {
        return -150.0;
    }
    10.0 * (ref_energy / err_energy).log10()
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BandEval {
    pub name: String,
    pub low_hz: f64,
    pub high_hz: f64,
    pub snr_db: f64,
    pub lsd_ew_db: f64,
    pub bias_db: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct EvalMetrics {
    pub snr_gain_db: f64,
    pub snr_left_db: f64,
    pub snr_right_db: f64,
    pub snr_mid_db: f64,
    pub side_snr_db: Option<f64>,
    pub lsd_ew20_db: f64,
    pub lsd_ew16_db: f64,
    pub lsd_legacy_db: f64,
    pub cutoff_hz: f64,
    pub low_band_snr_db: f64,
    pub high_band_snr_db: f64,
    pub bands: Vec<BandEval>,
    pub lag_samples: i64,
    pub active_frames: u64,
    pub total_frames: u64,
    /// Gain-matched SNR limited to STFT bins up to 20 kHz (pairs with EW-LSD <=20 kHz).
    #[serde(default)]
    pub snr_20k_db: f64,
    /// Sample peak of the estimate before any output peak guard (dBFS).
    #[serde(default)]
    pub peak_dbfs: f64,
    /// 4x oversampled true-peak estimate of the estimate signal (dBFS).
    #[serde(default)]
    pub true_peak_dbfs: f64,
    /// Share of estimate samples whose absolute value is above 0.99.
    #[serde(default)]
    pub clipped_share_gt_099: f64,
}

/// Full evaluation of an estimate against a reference. The estimate is aligned
/// with the existing Rust aligner and gain-matched once for all metrics.
pub fn evaluate(reference: &Audio, estimate: &Audio, _cutoff_ref: Option<f64>) -> Result<EvalMetrics, String> {
    let (r, e, lag) = aligned_pair(reference, estimate)?;
    let gain = optimal_gain(&r, &e);
    let n = r.frames().min(e.frames());
    let mut sum_ref = 0.0f64;
    let mut sum_err = 0.0f64;
    let mut l_ref = 0.0f64;
    let mut l_err = 0.0f64;
    let mut r_ref = 0.0f64;
    let mut r_err = 0.0f64;
    let mut mid_ref = 0.0f64;
    let mut mid_err = 0.0f64;
    let mut side_ref = 0.0f64;
    let mut side_err = 0.0f64;
    let mut rm = Vec::with_capacity(n);
    let mut em = Vec::with_capacity(n);
    for i in 0..n {
        let rl = r.samples[i * 2] as f64;
        let rr = r.samples[i * 2 + 1] as f64;
        let el = e.samples[i * 2] as f64 * gain;
        let er = e.samples[i * 2 + 1] as f64 * gain;
        let dl = rl - el;
        let dr = rr - er;
        sum_ref += rl * rl + rr * rr;
        sum_err += dl * dl + dr * dr;
        l_ref += rl * rl;
        l_err += dl * dl;
        r_ref += rr * rr;
        r_err += dr * dr;
        let mr = 0.5 * (rl + rr);
        let me = 0.5 * (el + er);
        let sr = 0.5 * (rl - rr);
        let se = 0.5 * (el - er);
        mid_ref += mr * mr;
        mid_err += (mr - me) * (mr - me);
        side_ref += sr * sr;
        side_err += (sr - se) * (sr - se);
        rm.push((0.5 * (rl + rr)) as f32);
        em.push((0.5 * (el + er)) as f32);
    }
    let side_snr_db = if side_ref > 1e-20 {
        Some(r6(snr(side_ref, side_err)))
    } else {
        None
    };

    let win = hann(WIN_N);
    let mut starts = Vec::new();
    let len = rm.len().min(em.len());
    if len <= WIN_N {
        starts.push(0usize);
    } else {
        let mut s = 0usize;
        while s + WIN_N <= len {
            starts.push(s);
            s += HOP;
        }
    }
    let actual_len = len.max(WIN_N);
    let nb = BAND_DEFS.len();
    let bins = WIN_N / 2 + 1;

    let mut bin_band = vec![usize::MAX; bins];
    for j in 1..bins {
        let f = j as f64 * SAMPLE_RATE as f64 / WIN_N as f64;
        for (b, &(_, lo, hi)) in BAND_DEFS.iter().enumerate() {
            let inside = if b == nb - 1 {
                f >= lo && f <= hi
            } else {
                f >= lo && f < hi
            };
            if inside {
                bin_band[j] = b;
                break;
            }
        }
    }
    let mut band_w = vec![0.0f64; nb];
    let mut band_wd2 = vec![0.0f64; nb];
    let mut band_d2 = vec![0.0f64; nb];
    let mut band_r2 = vec![0.0f64; nb];
    let mut band_e2 = vec![0.0f64; nb];
    let mut band_err = vec![0.0f64; nb];
    let mut band_n = vec![0u64; nb];
    let mut pow_r = vec![0.0f64; bins];
    let mut pow_e = vec![0.0f64; bins];
    let mut legacy_sum = 0.0f64;
    let mut legacy_count = 0u64;
    let mut ew_all_num = 0.0f64;
    let mut ew_all_den = 0.0f64;
    let mut ew20_num = 0.0f64;
    let mut ew20_den = 0.0f64;
    let mut ew16_num = 0.0f64;
    let mut ew16_den = 0.0f64;
    let mut active_frames = 0u64;
    let mut spec_r2_20k = 0.0f64;
    let mut spec_err_20k = 0.0f64;

    let mut planner = FftPlanner::<f32>::new();
    let fft = planner.plan_fft_forward(WIN_N);
    let mut br = vec![C::new(0.0, 0.0); WIN_N];
    let mut be = vec![C::new(0.0, 0.0); WIN_N];

    for &start in &starts {
        let mut energy = 0.0f64;
        for i in 0..WIN_N {
            let idx = start + i;
            let rv = if idx < actual_len && idx < rm.len() { rm[idx] } else { 0.0 };
            let ev = if idx < actual_len && idx < em.len() { em[idx] } else { 0.0 };
            energy += (rv as f64) * (rv as f64);
            br[i] = C::new(rv * win[i], 0.0);
            be[i] = C::new(ev * win[i], 0.0);
        }
        fft.process(&mut br);
        fft.process(&mut be);
        for j in 0..bins {
            pow_r[j] += br[j].norm_sqr() as f64;
            pow_e[j] += be[j].norm_sqr() as f64;
        }
        let rms = (energy / WIN_N as f64).sqrt();
        if rms < 1e-3 {
            continue;
        }
        active_frames += 1;
        let mut frame_d2_sum = 0.0f64;
        let mut frame_d2_n = 0usize;
        for j in 1..bins {
            let mr = br[j].norm() as f64;
            let me = be[j].norm() as f64;
            let d = 20.0 * ((mr.max(FLOOR)) / (me.max(FLOOR))).log10();
            let d2 = d * d;
            let w = mr * mr;
            let f = j as f64 * SAMPLE_RATE as f64 / WIN_N as f64;
            frame_d2_sum += d2;
            frame_d2_n += 1;
            ew_all_num += w * d2;
            ew_all_den += w;
            if f <= 20000.0 {
                ew20_num += w * d2;
                ew20_den += w;
                spec_r2_20k += br[j].norm_sqr() as f64;
                spec_err_20k += (br[j] - be[j]).norm_sqr() as f64;
            }
            if f <= 16000.0 {
                ew16_num += w * d2;
                ew16_den += w;
            }
            let b = bin_band[j];
            if b < nb {
                band_w[b] += w;
                band_wd2[b] += w * d2;
                band_d2[b] += d2;
                let r2 = mr * mr;
                let e2 = me * me;
                band_r2[b] += r2;
                band_e2[b] += e2;
                band_err[b] += (br[j] - be[j]).norm_sqr() as f64;
                band_n[b] += 1;
            }
        }
        if frame_d2_n > 0 {
            legacy_sum += (frame_d2_sum / frame_d2_n as f64).sqrt();
            legacy_count += 1;
        }
    }
    let total_frames = starts.len() as u64;
    let mean_power = |p: &[f64]| -> f64 {
        p.iter()
            .enumerate()
            .filter(|&(j, _)| j > 0)
            .map(|(_, &v)| v)
            .fold(0.0f64, f64::max)
    };
    let cutoff_from = |p: &[f64]| -> f64 {
        let peak = mean_power(p);
        if peak <= 0.0 {
            return 0.0;
        }
        let threshold = peak * 1e-6; // (peak*0.001)^2
        let mut last = 0usize;
        for j in 1..bins {
            if p[j] > threshold {
                last = j;
            }
        }
        last as f64 * SAMPLE_RATE as f64 / WIN_N as f64
    };
    let cutoff_hz = cutoff_from(&pow_e);
    let mut bands = Vec::with_capacity(nb);
    let mut low_sum = 0.0f64;
    let mut high_sum = 0.0f64;
    for (bi, &(name, lo, hi)) in BAND_DEFS.iter().enumerate() {
        let band_snr = if band_r2[bi] > 0.0 {
            snr(band_r2[bi], band_err[bi])
        } else {
            0.0
        };
        let lsd_ew = if band_w[bi] > 0.0 {
            (band_wd2[bi] / band_w[bi]).sqrt()
        } else {
            0.0
        };
        bands.push(BandEval {
            name: name.to_string(),
            low_hz: lo,
            high_hz: hi,
            snr_db: r6(band_snr),
            lsd_ew_db: r6(lsd_ew),
            bias_db: r6(10.0 * ((band_e2[bi] + 1e-30) / (band_r2[bi] + 1e-30)).log10()),
        });
        if bi < 3 {
            low_sum += band_snr;
        }
        if (5..8).contains(&bi) {
            high_sum += band_snr;
        }
    }
    let n_out = e.frames().min(r.frames());
    let mut peak_lin = 0.0f64;
    let mut clipped = 0u64;
    for i in 0..n_out * 2 {
        let a = (e.samples[i] as f64).abs();
        if a > peak_lin {
            peak_lin = a;
        }
        if a > 0.99 {
            clipped += 1;
        }
    }
    let db_from_lin = |v: f64| -> f64 {
        if v > 1e-9 {
            20.0 * v.log10()
        } else {
            -180.0
        }
    };
    let clipped_share = if n_out > 0 {
        clipped as f64 / (n_out * 2) as f64
    } else {
        0.0
    };
    Ok(EvalMetrics {
        snr_gain_db: r6(snr(sum_ref, sum_err)),
        snr_left_db: r6(snr(l_ref, l_err)),
        snr_right_db: r6(snr(r_ref, r_err)),
        snr_mid_db: r6(snr(mid_ref, mid_err)),
        side_snr_db,
        lsd_ew20_db: if ew20_den > 0.0 { r6((ew20_num / ew20_den).sqrt()) } else { 0.0 },
        lsd_ew16_db: if ew16_den > 0.0 { r6((ew16_num / ew16_den).sqrt()) } else { 0.0 },
        lsd_legacy_db: if legacy_count > 0 { r6(legacy_sum / legacy_count as f64) } else { 0.0 },
        cutoff_hz: r6(cutoff_hz),
        low_band_snr_db: r6(low_sum / 3.0),
        high_band_snr_db: r6(high_sum / 3.0),
        bands,
        lag_samples: lag,
        active_frames,
        total_frames,
        snr_20k_db: r6(snr(spec_r2_20k, spec_err_20k)),
        peak_dbfs: r6(db_from_lin(peak_lin)),
        true_peak_dbfs: r6(true_peak_dbfs(&e)),
        clipped_share_gt_099: r6(clipped_share),
    })
}

/// Estimate true peak with 4x sinc (Lanczos-8) interpolation at offset 0.25,
/// 0.5 and 0.75 around samples that are close to the sample peak. Only samples
/// above 70% of the sample peak are scanned, which keeps long files cheap.
fn true_peak_dbfs(audio: &Audio) -> f64 {
    let frames = audio.frames();
    let mut sample_peak = 0.0f64;
    for &s in &audio.samples {
        let a = (s as f64).abs();
        if a > sample_peak {
            sample_peak = a;
        }
    }
    if sample_peak <= 1e-9 {
        return -180.0;
    }
    let threshold = 0.7 * sample_peak;
    let mut peak = sample_peak;
    for ch in 0..2 {
        let get = |i: isize| -> f64 {
            if i < 0 || i >= frames as isize {
                0.0
            } else {
                audio.samples[i as usize * 2 + ch] as f64
            }
        };
        for n in 0..frames {
            if (audio.samples[n * 2 + ch] as f64).abs() < threshold {
                continue;
            }
            for off in [0.25f64, 0.5, 0.75] {
                let mut acc = 0.0f64;
                for k in -7..=8isize {
                    let x = off - k as f64;
                    if x.abs() >= 8.0 {
                        continue;
                    }
                    let px = std::f64::consts::PI * x;
                    let sinc = if x.abs() < 1e-9 { 1.0 } else { px.sin() / px };
                    let lx = px / 8.0;
                    let window = lx.sin() / lx;
                    acc += get(n as isize + k) * sinc * window;
                }
                if acc.abs() > peak {
                    peak = acc.abs();
                }
            }
        }
    }
    20.0 * peak.log10()
}

/// Thresholds for a reference that is not independent of the platform streams.
/// A normal lossy stream sits far below these values; a FLAC made from one of
/// the streams matches that stream almost exactly.
pub const REFERENCE_LEAK_SNR_DB: f64 = 35.0;
pub const REFERENCE_LEAK_SNR_WITH_LOW_LSD_DB: f64 = 30.0;
pub const REFERENCE_LEAK_LSD_DB: f64 = 0.10;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ReferenceCheck {
    pub valid: bool,
    pub status: String,
    pub best_format_id: String,
    pub best_snr_db: f64,
    pub best_lsd_db: f64,
    pub threshold_snr_db: f64,
    pub threshold_lsd_db: f64,
    pub reason: String,
}

/// Decide whether a reference FLAC is too close to one of the compressed copies.
/// Input tuples are (format_id, snr_gain_db, lsd_ew20_db).
pub fn check_reference_leak(copies: &[(String, f64, f64)]) -> ReferenceCheck {
    let mut best: Option<&(String, f64, f64)> = None;
    for c in copies {
        if !c.1.is_finite() || !c.2.is_finite() {
            continue;
        }
        if best.map(|b| c.1 > b.1).unwrap_or(true) {
            best = Some(c);
        }
    }
    let Some((fid, snr, lsd)) = best else {
        return ReferenceCheck {
            valid: true,
            status: "unknown".into(),
            best_format_id: String::new(),
            best_snr_db: 0.0,
            best_lsd_db: 0.0,
            threshold_snr_db: REFERENCE_LEAK_SNR_DB,
            threshold_lsd_db: REFERENCE_LEAK_LSD_DB,
            reason: "No copy metrics were available; reference was not checked.".into(),
        };
    };
    let leaked = *snr >= REFERENCE_LEAK_SNR_DB
        || (*snr >= REFERENCE_LEAK_SNR_WITH_LOW_LSD_DB && *lsd <= REFERENCE_LEAK_LSD_DB);
    let reason = if leaked {
        format!(
            "Compressed copy fmt{} matches the reference at SNR {:.2} dB and EW-LSD {:.2} dB. The FLAC is likely derived from this stream, not an independent lossless master.",
            fid, snr, lsd
        )
    } else {
        format!(
            "Closest compressed copy fmt{} is SNR {:.2} dB / EW-LSD {:.2} dB away; reference looks independent of the streams.",
            fid, snr, lsd
        )
    };
    ReferenceCheck {
        valid: !leaked,
        status: if leaked { "rejected_bad_reference".into() } else { "ok".into() },
        best_format_id: fid.clone(),
        best_snr_db: r6(*snr),
        best_lsd_db: r6(*lsd),
        threshold_snr_db: REFERENCE_LEAK_SNR_DB,
        threshold_lsd_db: REFERENCE_LEAK_LSD_DB,
        reason,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_reference_leak() {
        let got = check_reference_leak(&[("140".into(), 17.86, 3.81), ("251".into(), 50.34, 0.02)]);
        assert!(!got.valid);
        assert_eq!(got.best_format_id, "251");
    }

    #[test]
    fn accepts_independent_reference() {
        let got = check_reference_leak(&[("140".into(), 23.07, 1.17), ("251".into(), 20.26, 0.42)]);
        assert!(got.valid);
    }

    fn tone(freq: f64, amp: f64, frames: usize, phase: f64) -> Audio {
        let mut samples = Vec::with_capacity(frames * 2);
        for n in 0..frames {
            let v = (amp
                * (2.0 * std::f64::consts::PI * freq * n as f64 / SAMPLE_RATE as f64 + phase).sin())
                as f32;
            samples.push(v);
            samples.push(v);
        }
        Audio { samples }
    }

    #[test]
    fn true_peak_catches_intersample_overshoot() {
        // fs/4 sine at 45 degrees: sample peak is 0.8/sqrt(2), true peak is 0.8.
        let a = tone(12000.0, 0.8, 2400, std::f64::consts::PI / 4.0);
        let sample_peak = a.samples.iter().fold(0.0f64, |m, &s| m.max((s as f64).abs()));
        let expected = 20.0 * 0.8f64.log10();
        let sample_db = 20.0 * sample_peak.log10();
        let tp = true_peak_dbfs(&a);
        assert!(sample_db < expected - 2.5, "sample peak {} dB should miss 0.8", sample_db);
        assert!((tp - expected).abs() < 0.25, "true peak {} dB vs expected {} dB", tp, expected);
    }

    #[test]
    fn metrics_report_band_limited_snr_peak_and_clipping() {
        let frames = SAMPLE_RATE;
        let base = tone(440.0, 0.4, frames, 0.0);
        let audible_hf = tone(22000.0, 0.05, frames, 0.0);
        let mut reference = base.clone();
        for (i, v) in reference.samples.iter_mut().enumerate() {
            *v += audible_hf.samples[i];
        }
        let error_hf = tone(22500.0, 0.05, frames, 0.0);
        let mut estimate = reference.clone();
        for (i, v) in estimate.samples.iter_mut().enumerate() {
            *v += error_hf.samples[i];
        }
        let m = evaluate(&reference, &estimate, None).unwrap();
        // f32 STFT roundoff from the loud >20 kHz error tone spreads a small
        // noise floor into lower bins, so the gap is large (~18 dB) but not
        // the full-band 100+ dB that f64 arithmetic would give.
        assert!(
            m.snr_20k_db > m.snr_gain_db + 15.0,
            "snr_20k {} dB should ignore the >20 kHz error that lowers full SNR {} dB",
            m.snr_20k_db, m.snr_gain_db
        );
        assert!(m.peak_dbfs < 0.0);
        assert_eq!(m.clipped_share_gt_099, 0.0);
        assert!(m.true_peak_dbfs >= m.peak_dbfs - 0.2);

        let hot = tone(440.0, 1.2, frames, 0.0);
        let hm = evaluate(&hot, &hot, None).unwrap();
        assert!(hm.peak_dbfs > 1.5, "peak {} dB", hm.peak_dbfs);
        assert!(hm.clipped_share_gt_099 > 0.3, "clip share {}", hm.clipped_share_gt_099);
        assert!(hm.snr_gain_db > 140.0);
        assert!((hm.true_peak_dbfs - hm.peak_dbfs).abs() < 0.1);
    }
}
