# Extra objective metrics: SI-SDR, transient SNR, stereo preservation, peaks and clipping

Date: 2026-12-28. Status: exploratory measurement study. Production stays on
`presets/rule-v1.json`. No model is promoted and this is not a listening test.

This study adds objective dimensions requested by the 2026-12-28 research
direction review (R8) beyond SNR and EW-LSD. It compares the frozen rule blend
against raw AAC and raw Opus on the six full real songs and the 50 open-license
clips. Code: [`research/scripts/extra_metrics.py`](../scripts/extra_metrics.py).
Data: [`extra-metrics-results.json`](extra-metrics-results.json).

## Question

Do the frozen-rule conclusions hold when quality is measured with other
objective dimensions: scale-invariant reconstruction (SI-SDR), transient versus
steady frames, stereo preservation, and peak/clipping risk? Which conclusions
change?

## Data and validation

- **Real songs:** six full platform songs, AAC fmt140 + Opus fmt251, 48 kHz
  stereo, with the tracked FLAC references. Full length, not clips.
- **Open set:** 50 open-license clips, first 20 s, direct ffmpeg 128k AAC and
  libopus 128k VBR copies, 29 recording groups. Recording groups follow
  `research/experiments/open-set-results.json`.
- **Alignment and gain:** the existing Python helpers in
  `research/models/rulenet/audio_eval.py` and `train_rulenet.py` were used:
  copies aligned to each other, output aligned to the full reference with
  `find_lag`, one scalar least-squares gain per method for error-based metrics.
  SNR and EW-LSD match the existing project metrics.
- **Baseline validation:**
  - Six real songs, frozen rule: mean SNR **20.2953 dB** and mean EW-LSD
    **0.564510 dB**, matching tracked values; max per-track difference
    **2.6e-7 dB** and **5.1e-7 dB**.
  - Six real songs, raw copies: SNR matches tracked values exactly at display
    precision; max EW-LSD difference **0.00073 dB** (tracked rounding).
  - 50 open clips, frozen rule: mean SNR **26.9545 dB** and mean EW-LSD
    **0.26783 dB** versus tracked **26.9555 / 0.2678**. 49 of 50 tracks agree
    within **0.001 dB**. One track, `commons_redwing_dobro`, differs slightly
    (rule +0.047 dB SNR and +0.0011 dB EW-LSD; raw AAC +0.402 dB and
    +0.0036 dB; raw Opus +0.041 dB and +0.0022 dB). The likely cause is a
    Python-versus-Rust alignment/decoder edge difference on this clip. The
    track stays in the results and the difference is disclosed.
  - Peaks: the sample-peak, 4x true-peak and clipped-share fields mirror
    `src/metrics.rs`, including the 4x Lanczos-8 true-peak estimate. On the
    real songs they match the tracked values to **<1e-6 dB** and **<1e-6**
    clipped share.

## Metric definitions

- **SNR and EW-LSD:** existing project metrics. SNR is full-band waveform SNR
  after the global optimal gain. EW-LSD is weighted log-spectral distance up to
  20 kHz.
- **SI-SDR:** zero-mean reference `s` and estimate `e`; projection
  `target = (<e,s>/<s,s>) s`; `10*log10(||target||^2 / ||e-target||^2)`. It is
  scale-invariant. `si_sdr_lr_db` is the mean of left and right channel dB
  values; `si_sdr_mid_db` uses mid = (L+R)/2.
- **Transient preservation:** complete reference mid-channel Hann frames
  (2048 samples, hop 512). Frame energy `E_t`; energy-rise flux
  `flux_t = max(0, log E_t - log E_{t-1})`. Transient frames are the top 20% of
  flux; steady frames are the bottom 50%, disjoint by sorted order.
  `transient_snr_db` and `steady_snr_db` sum reference power and error power
  over STFT bins 1 through 20 kHz minus one for those frames, after the global
  optimal gain. This measures frame-local error, not perceived pre-echo or
  attack sharpness.
- **Stereo preservation:** Pearson left/right correlation for the aligned
  reference and gain-matched output (`lr_corr_ref`, `lr_corr_out`), and
  `lr_corr_abs_err = |out - ref|`. Side/mid energy ratio is
  `10*log10(E_side/E_mid)` with `mid = (L+R)/2`, `side = (L-R)/2`;
  `sm_ratio_abs_err_db = |out_ratio - ref_ratio|`. The ratio error is unstable
  when side energy is near zero, so medians are reported beside means.
- **Peaks and clipping:** computed on the aligned estimate before optimal gain
  and before any guard. `sample_peak_dbfs = 20*log10(max|sample|)`.
  `true_peak_dbfs` is the 4x oversampled estimate. `clipped_share_gt_099` is
  the share of samples with `|x| > 0.99`. `guarded_*` applies the production
  guard: if sample peak > 0.99, multiply by `0.98 / peak`.
  `guard_applied` is the share of tracks where this guard triggers.

## Results: six real songs (full, n = 6)

Method means:

| Method | SNR dB | EW-LSD dB | SI-SDR L/R dB | SI-SDR mid dB | Transient SNR dB | Steady SNR dB | L/R corr abs err | Side/mid ratio abs err dB | True peak dBFS | Clipped share |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen rule | **20.295** | **0.5645** | **20.235** | **21.782** | **22.526** | **21.762** | 0.0034 | 0.0768 | 1.665 | 0.0011 |
| Raw AAC fmt140 | 19.235 | 2.9628 | 19.160 | 20.736 | 21.138 | 20.816 | 0.0015 | 0.0424 | 2.081 | 0.0011 |
| Raw Opus fmt251 | 17.765 | 0.7117 | 17.675 | 19.291 | 20.161 | 19.237 | 0.0029 | 0.0669 | 2.068 | 0.0013 |

Rule minus raw copy (positive is better for SNR, SI-SDR and SNR fields; negative
is better for EW-LSD and absolute-error fields):

| Metric | Rule vs raw AAC mean Δ | Wins | Worst | Rule vs raw Opus mean Δ | Wins | Worst |
|---|---:|---:|---:|---:|---:|---:|
| SNR dB | +1.060 | 6/6 | +0.395 | +2.530 | 6/6 | +0.747 |
| EW-LSD dB | −2.398 | 6/6 | −0.241 | −0.147 | 6/6 | −0.058 |
| SI-SDR L/R dB | +1.075 | 6/6 | +0.412 | +2.560 | 6/6 | +0.761 |
| SI-SDR mid dB | +1.046 | 6/6 | +0.284 | +2.491 | 6/6 | +0.469 |
| Transient SNR dB | +1.388 | 6/6 | +0.639 | +2.365 | 6/6 | +0.477 |
| Steady SNR dB | +0.946 | 5/6 | −0.001 | +2.525 | 6/6 | +0.491 |
| L/R corr abs err | +0.00185 (worse) | 1/6 | +0.0088 | +0.00049 (worse) | 2/6 | +0.0012 |
| Side/mid ratio abs err dB | +0.0344 (worse) | 1/6 | +0.2029 | +0.0099 (worse) | 2/6 | +0.0288 |

Rule wins both SNR and EW-LSD on **6/6** tracks against either raw copy, and
both SI-SDR (L/R) and EW-LSD on **6/6** against either raw copy.

### Stereo differences on real songs

The absolute stereo errors are small (L/R correlation error ≤0.015; side/mid
ratio error median 0.028 dB for the rule). The raw AAC copy has smaller stereo
errors than the rule on 5/6 tracks for both stereo measures, and raw Opus has
smaller errors than the rule on 4/6 tracks for both measures. The rule blend
therefore slightly worsens stereo preservation relative to the best raw copy
while gaining about +1 dB SNR and −2.4 dB EW-LSD versus AAC. The largest case is `U0jcdVHbgcM` (rule L/R corr
error 0.0151 vs AAC 0.0062; ratio error 0.341 vs 0.138 dB).

### Peaks and clipping on real songs

Raw rule output exceeds full scale on **6/6** songs: mean sample peak
**+1.541 dBFS**, max **+2.921 dBFS** (`U0jcdVHbgcM`), mean true peak
**+1.665 dBFS**, worst clipped share **0.29%** (mean 0.11%). Raw copies also
exceed full scale on all six tracks. The production 0.98 guard triggers on
**6/6** rule outputs and sets guarded peak to **−0.176 dBFS** with **0**
clipped samples. The guard leaves SNR and EW-LSD unchanged (scalar gain).
Raw rule true peaks are lower than raw-copy true peaks on average (2.08 / 2.07
dBFS for raw AAC / raw Opus means).

## Results: 50 open-license clips (20 s, 29 groups)

Method means:

| Method | SNR dB | EW-LSD dB | SI-SDR L/R dB | SI-SDR mid dB | Transient SNR dB | Steady SNR dB | L/R corr abs err | Side/mid ratio abs err dB | True peak dBFS | Clipped share |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen rule | **26.955** | **0.2678** | **26.946** | **28.244** | **28.277** | **28.323** | 0.0016 | 3.6808 | −4.535 | 0.0000 |
| Raw AAC | 25.699 | 0.6466 | 25.691 | 26.952 | 26.398 | 27.086 | 0.0021 | 3.7446 | −4.464 | 0.0000 |
| Raw Opus | 23.860 | 0.4407 | 23.825 | 25.112 | 25.771 | 25.257 | 0.0009 | 3.4070 | −4.475 | 0.0001 |

Side/mid ratio error means are dominated by near-mono tracks; medians are rule
**0.027 dB**, raw AAC **0.032 dB**, raw Opus **0.009 dB**. L/R correlation error
medians are 0.0011, 0.0014 and 0.0004.

Rule minus raw copy, with 95% recording-group percentile bootstrap CIs (29
groups, 2000 resamples, seed 20261228):

| Metric | Rule vs raw AAC mean Δ [95% group CI] | Wins | Worst | Rule vs raw Opus mean Δ [95% group CI] | Wins | Worst |
|---|---:|---:|---:|---:|---:|---:|
| SNR dB | +1.255 [−0.353, +2.261] | 43/50 | −17.623 | +3.095 [+2.394, +3.932] | 48/50 | −2.334 |
| EW-LSD dB | −0.379 [−0.674, −0.212] | 46/50 | +0.521 | −0.173 [−0.369, −0.069] | 48/50 | +0.050 |
| SI-SDR L/R dB | +1.255 [−0.347, +2.264] | 43/50 | −17.475 | +3.122 [+2.415, +3.951] | 48/50 | −2.330 |
| SI-SDR mid dB | +1.292 [−0.372, +2.332] | 44/50 | −17.689 | +3.132 [+2.388, +4.015] | 48/50 | −2.653 |
| Transient SNR dB | +1.879 [+0.502, +2.838] | 44/50 | −15.973 | +2.506 [+1.644, +3.272] | 47/50 | −6.402 |
| Steady SNR dB | +1.237 [−0.481, +2.304] | 42/50 | −18.377 | +3.066 [+2.398, +3.807] | 48/50 | −0.998 |
| L/R corr abs err | −0.00047 [−0.00099, −0.00004] | 34/50 | +0.0026 | +0.00070 [+0.00010, +0.00108] | 9/50 | +0.0035 |
| Side/mid ratio abs err dB | −0.064 [−0.316, +0.104] | 33/50 | +1.963 | +0.274 [−0.297, +1.228] | 9/50 | +18.212 |

Rule wins both SNR and EW-LSD on **43/50** tracks against raw AAC and **48/50**
against raw Opus; both SI-SDR (L/R) and EW-LSD wins are the same (43/50 and
48/50). Group CIs for the metric means themselves are in the JSON
(for example, rule SI-SDR L/R **26.946 [24.981, 28.482] dB**, transient SNR
**28.277 [26.410, 29.701] dB**, L/R correlation error **0.0016 [0.0011, 0.0020]**).

The mean SNR/SI-SDR gains vs raw AAC have wide CIs that include zero because
of known outlier tracks (worst: `ia_circulatory_system_0707`, −17.6 dB SNR),
while transient SNR and EW-LSD gains exclude zero at group level. Against raw
Opus both metrics are strongly positive. The pattern matches the earlier
open-set study.

### Stereo differences on open clips

The rule slightly improves stereo error versus raw AAC (L/R correlation error
difference −0.00047, CI excludes zero; 34/50 wins) but slightly worsens it
versus raw Opus (correlation error +0.00070, CI excludes zero; 9/50 wins, 41/50
worse). Side/mid ratio errors are noisy and their mean difference vs raw Opus
has a CI that includes zero; medians favor raw Opus (0.009 vs 0.027 dB). The
largest ratio outlier is `commons_redwing_dobro` (+18.2 dB) where side energy
is near zero. Overall the rule preserves stereo imaging closely in absolute
terms, but it is not the stereo-best output; Opus has the best stereo metrics
on this set.

### Peaks and clipping on open clips

Rule raw sample peak mean **−4.57 dBFS**, max **+2.098 dBFS**; true peak mean
**−4.535 dBFS**, max **+2.098 dBFS**. The guard triggers on **14/50 (28%)** open
tracks; after the guard, the worst peak is **−0.088 dBFS** and clipped share is
**0** on all 50. Raw AAC has the highest worst peak (**+4.513 dBFS** true peak)
and raw Opus **+2.516 dBFS**. Raw rule clipped share is ≤0.17% on any track.

## Interpretation and limits

1. **SI-SDR agrees with SNR.** On both sets it gives nearly the same values and
   the same win counts as SNR (6/6 real vs either raw copy; 43/50 and 48/50
   open). The SNR result is not an artifact of waveform scale.
2. **Transients are not worse than steady frames.** Rule transient SNR is
   22.53 vs 21.76 dB steady on real songs and 28.28 vs 28.32 dB on open clips,
   and the rule's gain over raw copies is larger on transient frames than on
   steady frames (real +1.39 vs +0.95 dB vs AAC; open +1.88 vs +1.24 dB). This
   is objective frame-local error; it does not test audible pre-echo or
   perceptual attack quality.
3. **Stereo is the one dimension where the rule is not the best copy.** It
   keeps stereo error small in absolute terms, but raw Opus has better stereo
   correlation and side/mid ratio on most open clips (41/50 worse for the rule),
   and raw AAC has better stereo errors on 5/6 real songs. The SNR and tone
   gains are much larger than the small stereo difference, but this tradeoff
   should be checked by listening and by a Mid/Side experiment.
4. **Peak/clipping risk needs the production guard.** Rule raw output exceeds
   full scale on all 6 real songs and 14/50 open clips (worst true peak +2.92
   and +2.10 dBFS). The 0.98 guard removes clipping without changing SNR or
   EW-LSD. It is essential for real use.
5. **No listening claim.** None of these metrics is a listening test. ViSQOL
   and blind listening remain separate requirements.

Limits: two copies per track; six real songs from one platform; open clips are
direct 128k encodes, first 20 s; one global scalar gain and one alignment per
method; SI-SDR is measured in time domain after alignment; transient frames
use a fixed reference energy-rise definition; stereo errors are global
correlation/energy-ratio measures; peak fields use the aligned estimate before
gain; the one open-track baseline difference (`commons_redwing_dobro`) is
disclosed above. Per-track rows and group CIs are in the JSON.

## Reproduce

```bash
python research/scripts/extra_metrics.py \
  --open-raw /path/to/open-flac-dir \
  --open-cache /path/to/open-encoded-cache \
  --out research/experiments/extra-metrics-results.json
```

No audio, weights or local paths are tracked. Runtime in the documented run was
about 4.5 minutes on CPU. Files:
[`research/scripts/extra_metrics.py`](../scripts/extra_metrics.py),
[`extra-metrics-results.json`](extra-metrics-results.json).
