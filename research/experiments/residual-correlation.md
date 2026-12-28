# Residual correlation between AAC and Opus errors: H2–H4 diagnostic

Date: 2026-12-28. Status: exploratory, reference-informed diagnostic. Not a
candidate test and not promotion evidence. Production stays on
[`presets/rule-v1.json`](../../presets/rule-v1.json).

Script: [`research/scripts/residual_correlation.py`](../scripts/residual_correlation.py).
Results JSON: [`residual-correlation-results.json`](residual-correlation-results.json).

## Question

Hypotheses H2–H4 from the paper and [open questions](../../docs/open-questions.html):

- **H2:** residual correlation between the AAC and Opus errors sets the SNR
  bound for blending. Uncorrelated equal-power errors give at most +3 dB.
- **H3:** residual correlation is highest where both codecs are transparent
  (low frequencies) and lower where AAC makes holes and Opus folds spectra
  (high frequencies).
- **H4:** transients are the hard case because pre-echo errors may be
  correlated.

This diagnostic measures the residual geometry directly on the reference. It
does not change any candidate, metric, model or production preset.

## Data and method

- **Open set:** 50 open-license FLAC clips, 29 recording groups, first 20 s
  (`research/open/open-corpus.json`). Copies are the cached direct 128k pairs:
  AAC ffmpeg 44.1 kHz and libopus 128k VBR 48 kHz. Audio is local-only.
- **Real songs:** six full platform songs (fmt140 AAC and fmt251 Opus copies)
  with the same reference and alignment conventions as `experiments/real/`.
  These are descriptive only; `OrhLn2XjMa8` has a known reference decode error
  near 71.9 s and `RJzS9DuzalA` copies start 2.34 s before the reference
  (alignment handles the offset).
- **Alignment and gain:** each copy is aligned to the reference with
  `audio_eval.find_lag` and trimmed to the common overlap. Each copy receives
  the usual global scalar optimal gain against the reference. Residual is
  `gain * copy - reference`, in the time domain.
- **STFT:** 48 kHz, Hann window 2048, hop 512, 32 geometric bands from 20 Hz to
  20 kHz, the same `audio_eval.padded_stft` frame grid used elsewhere. Bins are
  limited to <=20 kHz (`F20 = 854`). Bands 1, 2, 4 and 6 (all below 100 Hz)
  have no STFT bin at this resolution and are empty; the other 28 bands
  contain bins.
- **Residual correlation per band:** for each band `b`, sum over both stereo
  channels and frames in the band:

  `rho_b = Re sum(E_AAC * conj(E_Opus)) / sqrt(sum|E_AAC|^2 * sum|E_Opus|^2)`

  The track-level overall `rho` sums the same products over all <=20 kHz bins.
  `rho` is reference-informed and diagnostic only.
- **Transient split:** reference mid-channel band energy is normalised per band
  to its track maximum and converted to dB. Frame flux is the mean over 32
  bands of `max(0, logE_t - logE_(t-1))`. On valid frames (reference frame RMS
  >= 1e-3), transient frames are the top 25% by flux and steady frames are the
  bottom 50%. Frames without a valid previous frame are excluded from the flux
  split. All-frame correlations use every valid frame.
- **Uncertainty:** 95% percentile intervals resample the 29 open recording
  groups (2000 resamples, seed 20261228). The six real songs have no meaningful
  interval and are reported descriptively.
- **Blend relation (H2):** for residuals A (AAC) and O (Opus) with powers
  `Pa`, `Po` and `rho`, a scalar blend `w*A + (1-w)*O` has error power
  `P(w) = w^2*Pa + (1-w)^2*Po + 2*w*(1-w)*rho*sqrt(Pa*Po)`. The constrained
  minimiser is `w* = clip((Po - rho*sqrt(Pa*Po)) / (Pa + Po - 2*rho*sqrt(Pa*Po)), 0, 1)`.
  Predicted gain versus the better single copy is `10*log10(min(Pa,Po)/P(w*))`.
  For equal powers, `P(1/2) = P*(1+rho)/2`, so the bound is
  `3 - 10*log10(1+rho)` dB: +3 dB at `rho = 0`, below +3 dB for positive `rho`,
  above +3 dB for negative `rho`.
- **Reproduce:** `python research/scripts/residual_correlation.py --open-raw <open-flac-dir> --open-cache <open-encoded-dir> --real-dir experiments/real --out-json research/experiments/residual-correlation-results.json`.
  `<open-encoded-dir>` holds `<id>/aac_ff_128.m4a` and `<id>/opus_128.opus`.
  Runtime was 69.7 s on CPU.

## Results: 50 open-license clips

Headline values (mean over tracks, 95% group CI):

| Quantity | Mean | 95% group CI |
|---|---:|---|
| Overall `rho`, all valid frames | +0.0229 | +0.0151 to +0.0347 |
| Overall `rho`, transient frames | +0.0216 | +0.0137 to +0.0337 |
| Overall `rho`, steady frames | +0.0233 | +0.0152 to +0.0353 |
| Mean of the 32 band `rho` values | +0.0417 | +0.0379 to +0.0474 |
| Transient minus steady overall `rho` | −0.0016 | −0.0073 to +0.0033 |
| Predicted optimal scalar gain vs better single copy | +1.88 dB | +1.58 to +2.09 dB |
| Optimal AAC weight (one scalar over <=20 kHz) | 0.567 | 0.512 to 0.631 |

Per-track overall `rho` ranges from −0.011 to +0.142 (median +0.015). Six of
50 tracks have a negative overall `rho`; the mean fraction of bands with
negative `rho` within a track is 18.6%. The mean equal-power bound over tracks
is +2.90 dB, and the constrained optimum using the measured unequal powers is
+1.88 dB (median +1.99 dB, range +0.01 to +2.85 dB).

Per-band results (mean across 50 tracks; CI is the 95% group bootstrap;
`neg` is the fraction of tracks with negative band `rho`):

| Band | Center Hz | Overall rho | 95% CI | Transient rho | Steady rho | Neg |
|---:|---:|---:|---|---:|---:|---:|
| 0 | 22.3 | +0.022 | +0.011 to +0.035 | +0.007 | +0.027 | 0.24 |
| 1 | 27.6 | empty | — | — | — | — |
| 2 | 34.3 | empty | — | — | — | — |
| 3 | 42.6 | +0.014 | +0.005 to +0.027 | +0.006 | +0.013 | 0.42 |
| 4 | 52.8 | empty | — | — | — | — |
| 5 | 65.6 | +0.009 | +0.001 to +0.022 | +0.006 | +0.004 | 0.38 |
| 6 | 81.4 | empty | — | — | — | — |
| 7 | 101.0 | +0.010 | +0.002 to +0.022 | +0.006 | +0.005 | 0.40 |
| 8 | 125.3 | +0.013 | +0.004 to +0.027 | +0.009 | +0.013 | 0.42 |
| 9 | 155.5 | +0.014 | +0.007 to +0.022 | +0.018 | +0.007 | 0.28 |
| 10 | 192.9 | +0.016 | +0.011 to +0.023 | +0.018 | +0.015 | 0.28 |
| 11 | 239.4 | +0.008 | +0.001 to +0.018 | +0.004 | +0.010 | 0.36 |
| 12 | 297.1 | +0.013 | +0.006 to +0.021 | +0.010 | +0.011 | 0.36 |
| 13 | 368.7 | +0.009 | +0.001 to +0.017 | +0.006 | +0.007 | 0.34 |
| 14 | 457.5 | +0.013 | +0.008 to +0.021 | +0.017 | +0.013 | 0.20 |
| 15 | 567.7 | +0.009 | +0.003 to +0.016 | +0.010 | +0.007 | 0.30 |
| 16 | 704.5 | +0.012 | +0.006 to +0.020 | +0.014 | +0.008 | 0.24 |
| 17 | 874.3 | +0.013 | +0.007 to +0.020 | +0.011 | +0.013 | 0.28 |
| 18 | 1084.9 | +0.016 | +0.010 to +0.027 | +0.017 | +0.014 | 0.18 |
| 19 | 1346.3 | +0.022 | +0.015 to +0.033 | +0.022 | +0.024 | 0.08 |
| 20 | 1670.7 | +0.016 | +0.010 to +0.027 | +0.015 | +0.016 | 0.20 |
| 21 | 2073.3 | +0.022 | +0.017 to +0.030 | +0.019 | +0.026 | 0.10 |
| 22 | 2572.8 | +0.027 | +0.023 to +0.033 | +0.026 | +0.027 | 0.04 |
| 23 | 3192.7 | +0.029 | +0.023 to +0.036 | +0.028 | +0.029 | 0.04 |
| 24 | 3961.9 | +0.038 | +0.031 to +0.048 | +0.035 | +0.040 | 0.06 |
| 25 | 4916.5 | +0.046 | +0.040 to +0.053 | +0.046 | +0.046 | 0.00 |
| 26 | 6101.1 | +0.057 | +0.049 to +0.066 | +0.055 | +0.059 | 0.00 |
| 27 | 7571.0 | +0.066 | +0.056 to +0.075 | +0.066 | +0.065 | 0.00 |
| 28 | 9395.2 | +0.077 | +0.065 to +0.091 | +0.077 | +0.079 | 0.00 |
| 29 | 11658.8 | +0.086 | +0.072 to +0.101 | +0.085 | +0.090 | 0.02 |
| 30 | 14467.9 | +0.111 | +0.093 to +0.129 | +0.107 | +0.113 | 0.00 |
| 31 | 17953.7 | +0.377 | +0.347 to +0.404 | +0.349 | +0.392 | 0.00 |

All 28 non-empty bands have a positive mean `rho`, and every band's 95% CI is
above zero. The mean `rho` is +0.015 below 500 Hz (bands 0–5), +0.013 from
500 Hz to 4 kHz (bands 7–20), and +0.085 above 4 kHz (bands 21–31). The top
band (16–20 kHz) has `rho` +0.377, far above the rest. Means of per-track
band-optimal gains are 1.48 dB across bands; examples are 1.78 dB at band 10,
1.78 dB at band 20, 1.56 dB at band 24, 0.93 dB at band 27 and 0.87 dB at
band 31.

## Results: six real platform songs

Descriptive only (one row per song):

| Song | Overall rho | Transient rho | Steady rho | Predicted scalar gain dB | Optimal AAC weight |
|---|---:|---:|---:|---:|---:|
| `9f0iRfOBb6A` | +0.055 | +0.060 | +0.054 | +1.38 | 0.703 |
| `OrhLn2XjMa8` | +0.049 | +0.051 | +0.048 | +2.28 | 0.568 |
| `RJzS9DuzalA` | +0.719 | +0.724 | +0.715 | +0.53 | 0.556 |
| `U0jcdVHbgcM` | +0.406 | +0.419 | +0.396 | +1.29 | 0.549 |
| `V2uscv1zIds` | +0.061 | +0.065 | +0.056 | +1.57 | 0.669 |
| `Y9CSY2Yu94Q` | +0.087 | +0.093 | +0.084 | +2.28 | 0.549 |

Mean overall `rho` is +0.229, but two songs carry it: `RJzS9DuzalA` +0.719 and
`U0jcdVHbgcM` +0.406. The other four are +0.049 to +0.087, close to the open
set. The mean predicted scalar gain is +1.55 dB. Transient minus steady is
+0.0097 on average (range +0.0029 to +0.0235), but with n=6 this is descriptive.
The real-song residual correlation is much higher than on the open direct
clips; this may reflect platform-master and reference conditions or alignment,
and it is not a controlled comparison.

## Interpretation for H2–H4

- **H2 (correlation controls the SNR bound): algebra supports it, and the
  measured geometry matters.** The formula gives the exact bound for any scalar
  blend from `Pa`, `Po` and `rho`. On the open clips the energy-weighted overall
  `rho` is small (+0.023), so the mean equal-power bound (+2.90 dB) is close to
  the +3 dB uncorrelated value. Unequal copy powers lower the constrained
  optimum to +1.88 dB mean. Positive correlation is much larger in the top
  bands (up to +0.377 at 16–20 kHz), where it reduces headroom. The data support
  the mechanism; they do not say a trained model can reach the bound.
- **H3 (rho highest in low bands where both codecs are transparent): not
  supported as stated.** Low and mid bands have small positive `rho` (+0.015
  and +0.013), while `rho` rises with frequency and is largest above 4 kHz
  (+0.085) and in 16–20 kHz (+0.377). The observed sign pattern is the reverse
  of the hypothesis. A revised H3 could test shared high-band limitation or
  folding as the source of correlated high-band error.
- **H4 (transients more correlated): not confirmed.** On the open set the
  transient-minus-steady overall `rho` is −0.0016 (95% CI −0.0073 to +0.0033),
  which includes zero; only 9 of 28 bands have transient `rho` above steady
  `rho`. The six real songs show a small positive difference (+0.0097), but
  n=6 is too small to rely on. A different transient definition or time-local
  weighting could change this result.
- **Real-song contrast:** all six real songs have positive residual
  correlation, with a mean of +0.229 versus +0.023 on the open direct clips.
  That is consistent with a domain gap, but the six-song set is small, already
  inspected, and not a clean test.

## Limits

- `rho` measures second-order complex error alignment at one scalar weight per
  band (or per track). It ignores time variation, nonlinear fusion, phase
  details, perceptual quality and codec-parameter space beyond these two pairs.
- The residuals use the reference to compute the optimal gain and truth. This
  is a diagnostic; no reference is used by any production or model path here.
- Empty low bands (1, 2, 4, 6) have no bins in this STFT grid. The group
  bootstrap resamples 29 recording groups and does not capture all dependence
  within tracks.
- The six real songs use platform copies and one reference master; known
  reference/copy caveats are unchanged. No new audio, weights or local paths
  are tracked.
- No listening test exists. Results are exploratory and do not promote any
  method.
