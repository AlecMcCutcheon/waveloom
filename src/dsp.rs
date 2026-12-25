use crate::audio::{Audio, SAMPLE_RATE};
use rustfft::{num_complex::Complex, FftPlanner};

type C = Complex<f32>;

pub fn hann(n: usize) -> Vec<f32> {
    (0..n)
        .map(|i| 0.5 - 0.5 * (2.0 * std::f32::consts::PI * i as f32 / n as f32).cos())
        .collect()
}

/// Find the shift of `candidate` relative to `reference`.
/// If `candidate[n] == reference[n - lag]`, this returns `lag`.
pub fn find_lag(reference: &Audio, candidate: &Audio) -> i64 {
    let refm = reference.mono();
    let candm = candidate.mono();
    // Use a 12 second probe and allow up to 6 seconds of offset. Real platform
    // copies can start later or earlier than a downloaded reference (for
    // example an album intro or a shorter edit).
    let seg_len = (SAMPLE_RATE * 12).min(refm.len()).min(candm.len());
    if seg_len < SAMPLE_RATE / 10 {
        return 0;
    }

    let step = (SAMPLE_RATE / 2).max(1);
    let ref_span = refm.len().saturating_sub(seg_len);
    let mut r_start = 0usize;
    let mut best_energy = -1.0f64;
    let mut s = 0usize;
    loop {
        let mut energy = 0.0f64;
        let mut i = s;
        while i < s + seg_len {
            let x = refm[i] as f64;
            energy += x * x;
            i += 8;
        }
        if energy > best_energy {
            best_energy = energy;
            r_start = s;
        }
        if s >= ref_span {
            break;
        }
        s = (s + step).min(ref_span);
    }
    if best_energy < 1e-9 {
        return 0;
    }

    let c_span = candm.len().saturating_sub(seg_len);
    let c_start = r_start.min(c_span);
    let a = &refm[r_start..r_start + seg_len];
    let b = &candm[c_start..c_start + seg_len];

    let nfft = (seg_len * 2).next_power_of_two();
    let max_lag = (SAMPLE_RATE as i64 * 8)
        .min((seg_len / 2) as i64)
        .min((nfft / 2 - 1) as i64)
        .max(1);

    let mut fa = vec![C::new(0.0, 0.0); nfft];
    let mut fb = vec![C::new(0.0, 0.0); nfft];
    for i in 0..seg_len {
        fa[i] = C::new(a[i], 0.0);
        fb[i] = C::new(b[i], 0.0);
    }
    let mut planner = FftPlanner::<f32>::new();
    let forward = planner.plan_fft_forward(nfft);
    forward.process(&mut fa);
    forward.process(&mut fb);
    for i in 0..nfft {
        fa[i] *= fb[i].conj();
    }
    let inverse = planner.plan_fft_inverse(nfft);
    inverse.process(&mut fa);

    let mut best_k = 0usize;
    let mut best_value = f64::MIN;
    for k in 0..nfft {
        let lag = if k <= nfft / 2 {
            k as i64
        } else {
            k as i64 - nfft as i64
        };
        if lag.abs() > max_lag {
            continue;
        }
        let value = fa[k].re as f64;
        if value > best_value {
            best_value = value;
            best_k = k;
        }
    }
    let local = if best_k <= nfft / 2 {
        best_k as i64
    } else {
        best_k as i64 - nfft as i64
    };
    local + r_start as i64 - c_start as i64
}

pub struct AlignedSet {
    pub sources: Vec<Audio>,
    pub lags: Vec<i64>,
}

pub fn align_sources(input: &[Audio]) -> Result<AlignedSet, String> {
    if input.is_empty() {
        return Err("no audio sources".into());
    }
    let mut lags = vec![0i64; input.len()];
    for i in 1..input.len() {
        lags[i] = find_lag(&input[0], &input[i]);
    }
    let start = lags.iter().map(|&l| l.max(0)).max().unwrap_or(0);
    let mut end = input[0].frames() as i64;
    for i in 1..input.len() {
        end = end.min(input[i].frames() as i64 + lags[i]);
    }
    if end <= start {
        return Err(format!(
            "sources do not overlap after alignment (start={}, end={})",
            start, end
        ));
    }
    let mut sources = Vec::with_capacity(input.len());
    for (i, audio) in input.iter().enumerate() {
        let s = (start - lags[i]).max(0) as usize;
        let e = (end - lags[i]).max(0) as usize;
        sources.push(audio.slice_frames(s, e));
    }
    let _ = (start, end);
    Ok(AlignedSet { sources, lags })
}

fn db_amp(v: f64) -> f64 {
    20.0 * v.max(1e-12).log10()
}

#[derive(Clone, Debug, Default)]
pub struct BasicMetrics {
    pub rms_dbfs: f64,
    pub peak_dbfs: f64,
    pub crest_db: f64,
    pub clipped_pct: f64,
    pub stereo_corr: f64,
    pub quiet_rms_dbfs: f64,
    pub bandwidth_95_hz: f64,
    pub bandwidth_999_hz: f64,
    pub cutoff_hz: f64,
    pub centroid_hz: f64,
    pub hf_above_16k_pct: f64,
}

pub fn basic_metrics(audio: &Audio) -> BasicMetrics {
    let n = audio.samples.len();
    if n == 0 {
        return BasicMetrics::default();
    }

    let mut sum_sq = 0.0f64;
    let mut peak = 0.0f64;
    let mut clipped = 0usize;
    for &s in &audio.samples {
        let v = s as f64;
        sum_sq += v * v;
        if v.abs() > peak {
            peak = v.abs();
        }
        if v.abs() >= 0.999 {
            clipped += 1;
        }
    }
    let rms = (sum_sq / n as f64).sqrt();
    let rms_dbfs = db_amp(rms);
    let peak_dbfs = db_amp(peak);

    let mut sll = 0.0f64;
    let mut srr = 0.0f64;
    let mut slr = 0.0f64;
    for c in audio.samples.chunks_exact(2) {
        let l = c[0] as f64;
        let r = c[1] as f64;
        sll += l * l;
        srr += r * r;
        slr += l * r;
    }
    let stereo_corr = if sll * srr > 1e-20 {
        slr / (sll.sqrt() * srr.sqrt())
    } else {
        0.0
    };

    let block_frames = SAMPLE_RATE / 20; // 50 ms
    let mut quiet_blocks = Vec::new();
    let frames = audio.frames();
    let mut start = 0usize;
    while start < frames {
        let end = (start + block_frames).min(frames);
        if end - start < block_frames / 2 && !quiet_blocks.is_empty() {
            break;
        }
        let mut e = 0.0f64;
        for i in start..end {
            let l = audio.samples[i * 2] as f64;
            let r = audio.samples[i * 2 + 1] as f64;
            e += l * l + r * r;
        }
        let rms_f = (e / ((end - start) * 2) as f64).sqrt();
        quiet_blocks.push(db_amp(rms_f));
        start += block_frames;
    }
    quiet_blocks.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let quiet_rms_dbfs = if quiet_blocks.is_empty() {
        -120.0
    } else {
        let idx = ((quiet_blocks.len() - 1) as f64 * 0.1).round() as usize;
        quiet_blocks[idx.min(quiet_blocks.len() - 1)].clamp(-120.0, 0.0)
    };

    let mono = audio.mono();
    let win_n = 2048usize;
    let hop = 1024usize;
    let window = hann(win_n);
    let bins = win_n / 2 + 1;
    let mut power = vec![0.0f64; bins];
    let mut frame_count = 0usize;
    if !mono.is_empty() {
        let total_frames = if mono.len() <= win_n {
            1
        } else {
            (mono.len() - win_n).div_ceil(hop) + 1
        };
        let mut planner = FftPlanner::<f32>::new();
        let fft = planner.plan_fft_forward(win_n);
        let mut buf = vec![C::new(0.0, 0.0); win_n];
        for f in 0..total_frames {
            let start = f * hop;
            for i in 0..win_n {
                let idx = start + i;
                let s = if idx < mono.len() { mono[idx] } else { 0.0 };
                buf[i] = C::new(s * window[i], 0.0);
            }
            fft.process(&mut buf);
            for j in 0..bins {
                power[j] += buf[j].norm_sqr() as f64;
            }
            frame_count += 1;
        }
    }

    let mag: Vec<f64> = power
        .iter()
        .map(|&p| (p / frame_count.max(1) as f64).sqrt())
        .collect();
    let total_power: f64 = power.iter().sum();
    let bin_hz = SAMPLE_RATE as f64 / win_n as f64;

    let mut cumulative = 0.0f64;
    let mut bandwidth_95 = 0.0;
    let mut bandwidth_999 = 0.0;
    let mut got95 = false;
    let mut got999 = false;
    for j in 0..bins {
        cumulative += power[j];
        let frac = if total_power > 0.0 {
            cumulative / total_power
        } else {
            0.0
        };
        if !got95 && frac >= 0.95 {
            bandwidth_95 = j as f64 * bin_hz;
            got95 = true;
        }
        if !got999 && frac >= 0.999 {
            bandwidth_999 = j as f64 * bin_hz;
            got999 = true;
        }
    }

    let peak_mag = mag.iter().cloned().fold(0.0f64, f64::max);
    let cutoff_hz = if peak_mag > 0.0 {
        let threshold = peak_mag * 0.001; // -60 dB below strongest spectral bin
        mag.iter()
            .enumerate()
            .rev()
            .find(|(_, &m)| m > threshold)
            .map(|(j, _)| j as f64 * bin_hz)
            .unwrap_or(0.0)
    } else {
        0.0
    };

    let mut centroid_num = 0.0f64;
    let mut hf_power = 0.0f64;
    for j in 0..bins {
        let freq = j as f64 * bin_hz;
        centroid_num += freq * power[j];
        if freq > 16_000.0 {
            hf_power += power[j];
        }
    }
    let centroid_hz = if total_power > 0.0 {
        centroid_num / total_power
    } else {
        0.0
    };
    let hf_above_16k_pct = if total_power > 0.0 {
        hf_power / total_power * 100.0
    } else {
        0.0
    };

    BasicMetrics {
        rms_dbfs,
        peak_dbfs,
        crest_db: peak_dbfs - rms_dbfs,
        clipped_pct: clipped as f64 / n as f64 * 100.0,
        stereo_corr,
        quiet_rms_dbfs,
        bandwidth_95_hz: bandwidth_95,
        bandwidth_999_hz: bandwidth_999,
        cutoff_hz,
        centroid_hz,
        hf_above_16k_pct,
    }
}

#[derive(Clone, Debug, Default)]
pub struct CompareResult {
    pub lag: i64,
    pub snr_db: f64,
    pub snr_gain_db: f64,
    pub lsd_db: f64,
}

fn lsd_between(a: &[f32], b: &[f32]) -> f64 {
    let win_n = 2048usize;
    let hop = 512usize;
    let window = hann(win_n);
    let len = a.len().min(b.len());
    if len == 0 {
        return 0.0;
    }
    let total_frames = if len <= win_n {
        1
    } else {
        (len - win_n).div_ceil(hop) + 1
    };
    let mut planner = FftPlanner::<f32>::new();
    let fft = planner.plan_fft_forward(win_n);
    let mut ba = vec![C::new(0.0, 0.0); win_n];
    let mut bb = vec![C::new(0.0, 0.0); win_n];
    let mut sum_lsd = 0.0f64;
    let mut active = 0usize;

    for frame in 0..total_frames {
        let start = frame * hop;
        let mut energy = 0.0f64;
        for i in 0..win_n {
            let idx = start + i;
            let sa = if idx < len { a[idx] } else { 0.0 };
            let sb = if idx < len { b[idx] } else { 0.0 };
            energy += (sa as f64) * (sa as f64);
            ba[i] = C::new(sa * window[i], 0.0);
            bb[i] = C::new(sb * window[i], 0.0);
        }
        let frame_rms = (energy / win_n as f64).sqrt();
        if frame_rms < 1e-3 {
            continue; // skip near-silent frames (-60 dBFS)
        }
        fft.process(&mut ba);
        fft.process(&mut bb);
        let mut sq = 0.0f64;
        let mut count = 0usize;
        for j in 1..=win_n / 2 {
            let ma = (ba[j].norm() as f64).max(1e-7);
            let mb = (bb[j].norm() as f64).max(1e-7);
            let d = 20.0 * (ma / mb).log10();
            sq += d * d;
            count += 1;
        }
        sum_lsd += (sq / count as f64).sqrt();
        active += 1;
    }
    if active == 0 {
        0.0
    } else {
        sum_lsd / active as f64
    }
}

/// Compare `estimate` against `reference` after aligning their overlap.
/// LSD is in dB and lower is better. SNR is in dB and higher is better.
pub fn compare(reference: &Audio, estimate: &Audio) -> Result<CompareResult, String> {
    let lag = find_lag(reference, estimate);
    let start = lag.max(0);
    let end = (reference.frames() as i64).min(estimate.frames() as i64 + lag);
    if end <= start {
        return Err("signal and estimate have no overlapping audio".into());
    }
    let frames = (end - start) as usize;
    let mut refm = Vec::with_capacity(frames);
    let mut estm = Vec::with_capacity(frames);
    let mut sum_ref = 0.0f64;
    let mut sum_err = 0.0f64;
    let mut sum_ee = 0.0f64;
    let mut sum_cross = 0.0f64;

    for t in start..end {
        let ri = t as usize;
        let ei = (t - lag) as usize;
        let rl = reference.samples[ri * 2] as f64;
        let rr = reference.samples[ri * 2 + 1] as f64;
        let el = estimate.samples[ei * 2] as f64;
        let er = estimate.samples[ei * 2 + 1] as f64;
        sum_ref += rl * rl + rr * rr;
        sum_ee += el * el + er * er;
        sum_cross += rl * el + rr * er;
        let dl = rl - el;
        let dr = rr - er;
        sum_err += dl * dl + dr * dr;
        refm.push(0.5 * (rl + rr) as f32);
        estm.push(0.5 * (el + er) as f32);
    }

    let snr_db = 10.0 * (sum_ref / sum_err.max(1e-20)).log10();
    let snr_gain_db = if sum_ee > 1e-20 && sum_cross > 0.0 {
        let residual = (sum_ref - sum_cross * sum_cross / sum_ee).max(1e-20);
        10.0 * (sum_ref / residual).log10()
    } else {
        snr_db
    };
    let gain = if sum_ee > 1e-20 && sum_cross > 0.0 {
        sum_cross / sum_ee
    } else {
        1.0
    };
    let estm_g: Vec<f32> = estm
        .iter()
        .map(|&x| (x as f64 * gain) as f32)
        .collect();
    let lsd_db = lsd_between(&refm, &estm_g);

    Ok(CompareResult {
        lag,
        snr_db,
        snr_gain_db,
        lsd_db,
    })
}

/// Trim reference and estimate to their aligned overlap.
pub fn aligned_pair(reference: &Audio, estimate: &Audio) -> Result<(Audio, Audio, i64), String> {
    let lag = find_lag(reference, estimate);
    let start = lag.max(0);
    let end = (reference.frames() as i64).min(estimate.frames() as i64 + lag);
    if end <= start {
        return Err("signal and estimate have no overlapping audio".into());
    }
    let r = reference.slice_frames(start as usize, end as usize);
    let e = estimate.slice_frames((start - lag) as usize, (end - lag) as usize);
    Ok((r, e, lag))
}

/// Best single scalar gain for the estimate to match the reference level.
pub fn optimal_gain(reference: &Audio, estimate: &Audio) -> f64 {
    let mut dot = 0.0f64;
    let mut ee = 0.0f64;
    for (r, e) in reference.samples.iter().zip(estimate.samples.iter()) {
        let r = *r as f64;
        let e = *e as f64;
        dot += r * e;
        ee += e * e;
    }
    if ee > 1e-20 {
        let g = dot / ee;
        if g.is_finite() && g > 0.0 {
            return g;
        }
    }
    1.0
}

#[derive(Clone, Debug)]
pub struct BandMetric {
    pub name: String,
    pub low_hz: f64,
    pub high_hz: f64,
    pub snr_db: f64,
    pub lsd_db: f64,
}

#[derive(Clone, Debug)]
pub struct SegmentMetric {
    pub start_s: f64,
    pub end_s: f64,
    pub snr_db: f64,
    pub lsd_db: f64,
}

#[derive(Clone, Debug)]
pub struct BandSegmentMetric {
    pub snr_db: f64,
    pub lsd_db: f64,
}

#[derive(Clone, Debug)]
pub struct DetailedComparison {
    pub lag: i64,
    pub snr_db: f64,
    pub snr_gain_db: f64,
    pub lsd_db: f64,
    pub gain: f64,
    pub bands: Vec<BandMetric>,
    pub segments: Vec<SegmentMetric>,
    /// Indexed as [band][segment].
    pub band_segments: Vec<Vec<BandSegmentMetric>>,
}

const BANDS: [(&str, f64, f64); 8] = [
    ("Sub <60", 0.0, 60.0),
    ("Bass 60-250", 60.0, 250.0),
    ("Low-mid 250-500", 250.0, 500.0),
    ("Mid 500-2k", 500.0, 2000.0),
    ("Upper-mid 2k-6k", 2000.0, 6000.0),
    ("Presence 6k-10k", 6000.0, 10000.0),
    ("Brilliance 10k-16k", 10000.0, 16000.0),
    ("Air >16k", 16000.0, 24000.0),
];

/// Compare an estimate against a reference with per-band and per-segment details.
/// SNR values use gain-matched waveforms; LSD is gain-invariant.
pub fn detailed_compare(reference: &Audio, estimate: &Audio) -> Result<DetailedComparison, String> {
    let (ref_al, est_al, lag) = aligned_pair(reference, estimate)?;
    let gain = optimal_gain(&ref_al, &est_al);

    let mut sum_ref = 0.0f64;
    let mut raw_err = 0.0f64;
    let mut gain_err = 0.0f64;
    for (r, e) in ref_al.samples.iter().zip(est_al.samples.iter()) {
        let r = *r as f64;
        let e = *e as f64;
        sum_ref += r * r;
        let d = r - e;
        raw_err += d * d;
        let gd = r - e * gain;
        gain_err += gd * gd;
    }
    let snr_db = 10.0 * (sum_ref / raw_err.max(1e-20)).log10();
    let snr_gain_db = 10.0 * (sum_ref / gain_err.max(1e-20)).log10();

    let refm = ref_al.mono();
    let estm = est_al.mono();
    // Keep overall LSD consistent with band/segment LSD: compare at matched gain.
    let estm_g: Vec<f32> = estm
        .iter()
        .map(|&x| (x as f64 * gain) as f32)
        .collect();
    let lsd_db = lsd_between(&refm, &estm_g);

    let win_n = 2048usize;
    let hop = 1024usize;
    let window = hann(win_n);
    let duration = ref_al.frames() as f64 / SAMPLE_RATE as f64;
    let n_segments = ((duration / 10.0).ceil() as usize).max(1);
    let seg_dur = duration / n_segments as f64;

    let mut bin_band = vec![usize::MAX; win_n / 2 + 1];
    let bin_hz = SAMPLE_RATE as f64 / win_n as f64;
    for j in 1..=win_n / 2 {
        let f = j as f64 * bin_hz;
        for (b, &(_, lo, hi)) in BANDS.iter().enumerate() {
            if f >= lo && f < hi {
                bin_band[j] = b;
                break;
            }
        }
    }

    let nb = BANDS.len();
    let mut band_ref = vec![0.0f64; nb];
    let mut band_err = vec![0.0f64; nb];
    let mut band_lsd_sq = vec![0.0f64; nb];
    let mut band_lsd_cnt = vec![0usize; nb];
    let mut seg_ref = vec![0.0f64; n_segments];
    let mut seg_err = vec![0.0f64; n_segments];
    let mut seg_lsd_sq = vec![0.0f64; n_segments];
    let mut seg_lsd_cnt = vec![0usize; n_segments];
    let mut bs_ref = vec![vec![0.0f64; n_segments]; nb];
    let mut bs_err = vec![vec![0.0f64; n_segments]; nb];
    let mut bs_lsd_sq = vec![vec![0.0f64; n_segments]; nb];
    let mut bs_lsd_cnt = vec![vec![0usize; n_segments]; nb];

    let total_frames = if refm.len() <= win_n {
        1
    } else {
        (refm.len() - win_n).div_ceil(hop) + 1
    };
    let mut planner = FftPlanner::<f32>::new();
    let fft = planner.plan_fft_forward(win_n);
    let mut ba = vec![C::new(0.0, 0.0); win_n];
    let mut bb = vec![C::new(0.0, 0.0); win_n];

    for frame in 0..total_frames {
        let start = frame * hop;
        let t_sec = start as f64 / SAMPLE_RATE as f64;
        let seg = ((t_sec / duration.max(1e-9)) * n_segments as f64).floor() as usize;
        let seg = seg.min(n_segments - 1);
        let mut ref_energy = 0.0f64;
        for i in 0..win_n {
            let idx = start + i;
            let ra = if idx < refm.len() { refm[idx] } else { 0.0 };
            let ea = if idx < estm.len() {
                (estm[idx] as f64 * gain) as f32
            } else {
                0.0
            };
            ref_energy += (ra as f64) * (ra as f64);
            ba[i] = C::new(ra * window[i], 0.0);
            bb[i] = C::new(ea * window[i], 0.0);
        }
        fft.process(&mut ba);
        fft.process(&mut bb);
        let active = (ref_energy / win_n as f64).sqrt() >= 1e-3;
        for j in 1..=win_n / 2 {
            let a = ba[j].norm() as f64;
            let b = bb[j].norm() as f64;
            let pa = a * a;
            let pe = (ba[j] - bb[j]).norm_sqr() as f64;
            let band = bin_band[j];
            if band < nb {
                band_ref[band] += pa;
                band_err[band] += pe;
                bs_ref[band][seg] += pa;
                bs_err[band][seg] += pe;
            }
            seg_ref[seg] += pa;
            seg_err[seg] += pe;
            if active {
                let d = 20.0 * (a.max(1e-7) / b.max(1e-7)).log10();
                if band < nb {
                    band_lsd_sq[band] += d * d;
                    band_lsd_cnt[band] += 1;
                    bs_lsd_sq[band][seg] += d * d;
                    bs_lsd_cnt[band][seg] += 1;
                }
                seg_lsd_sq[seg] += d * d;
                seg_lsd_cnt[seg] += 1;
            }
        }
    }

    let bands = BANDS
        .iter()
        .enumerate()
        .map(|(b, &(name, low_hz, high_hz))| {
            let snr = 10.0 * (band_ref[b] / band_err[b].max(1e-20)).log10();
            let lsd = if band_lsd_cnt[b] > 0 {
                (band_lsd_sq[b] / band_lsd_cnt[b] as f64).sqrt()
            } else {
                0.0
            };
            BandMetric {
                name: name.to_string(),
                low_hz,
                high_hz,
                snr_db: snr,
                lsd_db: lsd,
            }
        })
        .collect();

    let segments = (0..n_segments)
        .map(|i| {
            let start_s = i as f64 * seg_dur;
            let end_s = ((i + 1) as f64 * seg_dur).min(duration);
            let snr = 10.0 * (seg_ref[i] / seg_err[i].max(1e-20)).log10();
            let lsd = if seg_lsd_cnt[i] > 0 {
                (seg_lsd_sq[i] / seg_lsd_cnt[i] as f64).sqrt()
            } else {
                0.0
            };
            SegmentMetric {
                start_s,
                end_s,
                snr_db: snr,
                lsd_db: lsd,
            }
        })
        .collect();

    let band_segments = (0..nb)
        .map(|b| {
            (0..n_segments)
                .map(|s| {
                    let snr = 10.0
                        * (bs_ref[b][s] / bs_err[b][s].max(1e-20)).log10();
                    let lsd = if bs_lsd_cnt[b][s] > 0 {
                        (bs_lsd_sq[b][s] / bs_lsd_cnt[b][s] as f64).sqrt()
                    } else {
                        0.0
                    };
                    BandSegmentMetric {
                        snr_db: snr,
                        lsd_db: lsd,
                    }
                })
                .collect()
        })
        .collect();

    Ok(DetailedComparison {
        lag,
        snr_db,
        snr_gain_db,
        lsd_db,
        gain,
        bands,
        segments,
        band_segments,
    })
}

pub struct SpectrogramMatrix {
    /// Power values indexed as [row][col], low frequency to high frequency.
    pub power: Vec<Vec<f64>>,
}

/// Build a compact log-frequency spectrogram from a mono signal.
pub fn spectrogram_power(
    mono: &[f32],
    total_seconds: f64,
    cols: usize,
    rows: usize,
    freq_min: f64,
    freq_max: f64,
) -> SpectrogramMatrix {
    let win_n = 4096usize;
    let hop = 2048usize;
    let window = hann(win_n);
    let bins = win_n / 2 + 1;
    let mut row_bin = Vec::with_capacity(rows);
    for r in 0..rows {
        let frac = if rows > 1 {
            r as f64 / (rows - 1) as f64
        } else {
            0.0
        };
        let freq = freq_min * (freq_max / freq_min).powf(frac);
        let bin = (freq * win_n as f64 / SAMPLE_RATE as f64)
            .round()
            .clamp(1.0, (bins - 1) as f64) as usize;
        row_bin.push(bin);
    }

    let mut acc = vec![vec![0.0f64; cols]; rows];
    let mut counts = vec![0.0f64; cols];
    let total_frames = if mono.len() <= win_n {
        1
    } else {
        (mono.len() - win_n).div_ceil(hop) + 1
    };
    let mut planner = FftPlanner::<f32>::new();
    let fft = planner.plan_fft_forward(win_n);
    let mut buf = vec![C::new(0.0, 0.0); win_n];
    let total_seconds = total_seconds.max(1e-6);

    for frame in 0..total_frames {
        let start = frame * hop;
        for i in 0..win_n {
            let idx = start + i;
            let s = if idx < mono.len() { mono[idx] } else { 0.0 };
            buf[i] = C::new(s * window[i], 0.0);
        }
        fft.process(&mut buf);
        let t = (start as f64 + win_n as f64 / 2.0) / SAMPLE_RATE as f64;
        let col = ((t / total_seconds) * cols as f64)
            .floor()
            .clamp(0.0, cols as f64 - 1.0) as usize;
        for r in 0..rows {
            acc[r][col] += buf[row_bin[r]].norm_sqr() as f64;
        }
        counts[col] += 1.0;
    }
    for col in 0..cols {
        let count = counts[col].max(1.0);
        for r in 0..rows {
            acc[r][col] /= count;
        }
    }
    SpectrogramMatrix { power: acc }
}

pub fn band_names() -> Vec<(&'static str, f64, f64)> {
    BANDS.to_vec()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_signal(len: usize) -> Audio {
        let mut samples = Vec::with_capacity(len * 2);
        for i in 0..len {
            let t = i as f32 / SAMPLE_RATE as f32;
            let l = (2.0 * std::f32::consts::PI * 440.0 * t).sin() * 0.4
                + (2.0 * std::f32::consts::PI * 1234.0 * t).sin() * 0.2;
            let r = (2.0 * std::f32::consts::PI * 660.0 * t).sin() * 0.4;
            samples.push(l);
            samples.push(r);
        }
        Audio { samples }
    }

    #[test]
    fn finds_delayed_candidate_lag() {
        let reference = test_signal(SAMPLE_RATE * 2);
        let mut delayed = vec![0.0f32; 1234 * 2];
        delayed.extend_from_slice(&reference.samples);
        let candidate = Audio { samples: delayed };
        assert_eq!(find_lag(&reference, &candidate), -1234);
        let aligned = align_sources(&[reference.clone(), candidate]).unwrap();
        assert_eq!(aligned.sources[0].samples.len(), aligned.sources[1].samples.len());
        let max_err = aligned.sources[0]
            .samples
            .iter()
            .zip(aligned.sources[1].samples.iter())
            .map(|(a, b)| (a - b).abs())
            .fold(0.0f32, f32::max);
        assert!(max_err < 1e-5, "max_err={max_err}");
    }
}
