# Codec-damage map diagnostic: reference-free time-band weights (exploratory)

Date: 2026-12-27. This diagnostic asks whether reference-free features from two
lossy copies can estimate a time-band codec-damage map, and whether that map
can improve the frozen rule by choosing a local AAC/Opus weight in each
0.5 s block and band. It uses only the 50-track open-license set and does not
train or promote a product model. Production stays on `presets/rule-v1.json`.

**Status: exploratory only.** All 50 open clips were used for feature choices,
diagnostics and scoring. There is no fresh platform-copy holdout, no real-song
run in this diagnostic, and no listening test. The numbers below are not a
locked test result.

## Question

The frozen rule blends AAC and Opus with one fixed frequency curve for the
whole track. Earlier RuleNet work added coarse per-track and local weights.
This diagnostic tests a more direct route:

1. Define a per-copy, per-block, per-band damage truth from the reference.
2. Predict that damage (or its AAC-minus-Opus difference) from copy-only
   features, with recording-group-held-out prediction.
3. Turn the predicted difference into a local log-weight ratio `r` and measure
   the actual SNR and EW-LSD change against the frozen rule (`r = 0`).
4. Measure a reference-informed oracle over the same local weight family.

## Data and method

- **Audio:** 50 open-license FLAC clips, 20 s each, 29 recording groups
  (`research/open/open-corpus.json`). Each clip has a direct ffmpeg AAC 128k
  encode (44.1 kHz, ffmpeg 9.0.3) and a libopus 128k encode (VBR on, audio
  mode). Cached encoded files are 22 s; all scoring uses the first 20 s.
  Reference FLACs are used only to compute truth and scores.
- **Time-band grid:** 48 kHz, STFT window 2048, hop 512, 32 geometric bands
  from 20 Hz to 20 kHz. A block is 47 frames (about 0.5 s), 40 blocks per
  20 s clip. Active cells are reference band-block cells within 55 dB of the
  track maximum: 46,125 of 64,000 possible cells.
- **Truth per copy and cell:** the codec copy gets the training-metric global
  complex gain; band-block SNR is `10 log10(E_ref / E_err)` summed over the
  2048-point bins up to 20 kHz; band level deviation is
  `|10 log10(E_copy / E_ref)|`; local loss is `-SNR + 25*LSD`.
  - `delta_snr = snr_AAC - snr_Opus` (positive: AAC has higher SNR).
  - `delta_lev = lev_AAC - lev_Opus` (positive: AAC has larger level error).
  - Per-copy damage targets are `-snr` and `lev` (higher is worse).
  - Regression targets are clipped for fitting: delta ±12, SNR damage
    [-15, 30], level damage [0, 12].
- **Copy-only features:** the current RuleNetMulti 7 local features (`logea`,
  `logeo`, `logratio`, `c_coh`, `m_coh`, `phase_cos`, `lr_std`) plus 31 new
  features:
  - decoded spectrum per copy: band-level dip and block relative maximum, L/R
    coherence, log side/mid, spectral flatness, spectral flux, spectral-hole
    fraction (bins below 1e-4 of typical band power), and an above-detected-
    cutoff flag;
  - packets per 0.5 s block: AAC and Opus audio bitrate, packet-size CV,
    decoded cutoff and high-band share; Opus TOC mode, bandwidth, stereo flag
    and frames-per-packet; Opus above-decoded-bandwidth share.
  - All 50 Opus files are constant CELT fullband, 20 ms, stereo, one frame per
    audio packet (55,050 packets; actual payload 119.3–182.3 kbps, median
    152.8 kbps). Mode and bandwidth features are therefore constant.
- **Model:** ridge regression, closed-form, features standardized per training
  fold and winsorized at ±5, alpha 100 (scanned 1–1000; alpha 100 is reported).
  Predictions are leave-one-recording-group-out (29 folds), so every track is
  scored by a model that never saw its group. Bootstrap intervals resample
  recording groups.
- **Map-to-weight:** the active-cell prediction map is expanded to
  `[block, band]`; inactive cells are 0. A map `d` (normalized by its active
  standard deviation) sets `r = clip(-k*d, -cap, cap)` with `beta = 0` in the
  existing spectral-weighted fusion. The frozen-rule baseline is `r = 0`:
  mean SNR 26.5583 dB, mean EW-LSD 0.2939 dB on these 50 clips. The combined
  score is the sum of the standardized predicted SNR-damage difference and
  level-damage difference.
- **Oracle:** for each active cell, scan `r` over
  {-2.5, -1.5, -0.75, 0, 0.75, 1.5, 2.5} and pick the value that minimizes the
  cell's local SNR error or local level/LSD loss; assemble the cell outputs and
  score the result with the usual global gain and full metrics. This oracle
  reads the reference. A second reference-informed ceiling maps the true
  per-cell damage difference to `r = clip(-k*d, ±cap)`.

## Results 1: can copy-only features predict local damage?

Group-held-out ridge R² and sign AUC on 46,125 active cells (targets clipped):

| Target | Features | R² all | R² within track | R² within track-band | Sign AUC | Sign acc. |
|---|---|---:|---:|---:|---:|---:|
| `delta_snr` | base 7 | 0.083 | 0.147 | 0.003 | 0.619 | 0.577 |
| `delta_snr` | packet/block 14 only | 0.079 | 0.036 | 0.046 | 0.609 | 0.568 |
| `delta_snr` | decoded-spectrum 17 only | 0.149 | 0.207 | 0.003 | 0.679 | 0.623 |
| `delta_snr` | all 31 codec | 0.247 | 0.239 | 0.089 | 0.738 | 0.669 |
| `delta_snr` | base 7 + all 31 codec | **0.283** | **0.296** | 0.066 | **0.744** | **0.673** |
| `delta_lev` | base 7 | 0.057 | 0.085 | -0.092 | 0.574 | 0.583 |
| `delta_lev` | packet/block 14 only | 0.003 | 0.001 | -0.002 | 0.552 | 0.575 |
| `delta_lev` | decoded-spectrum 17 only | 0.225 | 0.233 | -0.008 | 0.568 | 0.537 |
| `delta_lev` | all 31 codec | 0.222 | 0.233 | -0.009 | 0.570 | 0.535 |
| `delta_lev` | base 7 + all 31 codec | **0.267** | **0.278** | -0.015 | **0.603** | 0.576 |

Group-bootstrap R² improvement over base 7 (95% CI):
`delta_snr` base+codec +0.128 to +0.299, codec-only +0.089 to +0.266;
`delta_lev` base+codec +0.118 to +0.288, codec-only +0.053 to +0.268.

Per-copy damage R², base 7 → base 7 + codec (CI on the difference):
SNR damage AAC 0.744 → 0.804 (+0.030 to +0.106); Opus 0.767 → 0.827
(+0.039 to +0.083); level damage AAC 0.534 → 0.545 (-0.026 to +0.046,
includes zero); Opus 0.376 → 0.538 (+0.113 to +0.227).
Codec features alone are much weaker than base 7 for per-copy damage
(e.g. AAC SNR damage 0.536, Opus SNR damage 0.373); they add information on
top of base 7.

Main single-feature correlations with `delta_snr` (within track): Opus
`relmax` +0.32, AAC `relmax` +0.31, `logeo` +0.29, `logea` +0.28, AAC
`log_sm` -0.21; packet features are weak (Opus bitrate -0.14, AAC bitrate
-0.02, spectral-hole proxies near 0.00–0.02). For `delta_lev`, `lr_std` is
-0.31 and AAC above-cutoff +0.21; packet features are near zero. The strongest
added signal comes from decoded-spectrum band level/shape and stereo features,
not from packet metadata. The crude spectral-hole proxy and detected-cutoff
features add little on their own.

Raw class balance: AAC has higher SNR than Opus on 44.7% of active cells and
larger level error on 61.6%. A constant majority predictor would have sign
accuracy 55.3% and 61.6% (AUC 0.5), so the SNR sign gain is clear while the
level sign gain is small (57.6% vs 61.6% majority; AUC 0.603). The level
target is fit mostly in magnitude, not direction.

## Results 2: map-derived local weights against the frozen rule (50 open clips)

All intervals are 95% recording-group bootstrap intervals. The mean ΔSNR and
ΔEW-LSD are paired differences against the frozen rule; positive ΔSNR and
negative ΔEW-LSD are better. `k` scales the normalized damage map; `cap` is
the `r` clamp.

| Variant | ΔSNR dB [CI] | ΔEW-LSD dB [CI] | Both wins | Median ΔSNR / ΔLSD | Worst ΔSNR / ΔLSD |
|---|---|---|---:|---|---|
| Predicted SNR damage, k=1, cap=0.75 | +0.239 [-0.012, +0.518] | -0.0054 [-0.0152, +0.0049] | 35/50 | +0.178 / -0.0032 | -3.022 / +0.131 |
| Predicted level damage, k=1, cap=0.75 | +0.197 [+0.079, +0.366] | -0.0149 [-0.0397, -0.0023] | 34/50 | +0.106 / -0.0014 | -0.877 / +0.024 |
| Predicted combined, k=0.5, cap=0.75 | **+0.211 [+0.101, +0.382]** | **-0.0109 [-0.0206, -0.0053]** | **43/50** | +0.137 / -0.0030 | -0.880 / +0.007 |
| Predicted combined, k=1, cap=0.75 | +0.234 [+0.054, +0.473] | -0.0088 [-0.0173, -0.0031] | 40/50 | +0.136 / -0.0027 | -1.608 / +0.056 |
| Predicted combined, k=1, cap=1.5 | +0.289 [+0.032, +0.613] | -0.0053 [-0.0162, +0.0052] | 43/50 | +0.175 / -0.0028 | -2.655 / +0.162 |
| Reference-informed damage-difference oracle (combined, k=1, cap=1.5) | +1.464 [+0.987, +2.260] | -0.0494 [-0.1007, -0.0236] | 50/50 | +0.915 / -0.0166 | +0.228 / -0.0046 |
| Reference-informed oracle, true SNR damage difference | +1.662 [+1.175, +2.474] | -0.0532 [-0.1042, -0.0272] | 50/50 | +1.091 / -0.0210 | +0.288 / -0.0045 |
| Reference-informed oracle, true level damage difference | +0.436 [+0.218, +0.866] | -0.0281 [-0.0717, -0.0068] | 46/50 | +0.149 / -0.0035 | -0.055 / +0.029 |

The predicted combined map with k=0.5, cap=0.75 is the best balanced variant:
43/50 both wins, only 4 SNR and 6 EW-LSD losses, and the worst SNR loss is
-0.880 dB. Without the three known outlier tracks
(`ia_circulatory_system_0707`, `ia_lezet_a_bubble_of_hostility`,
`ia_yukiga_futte_uresii_nuuoonnuo`), it has 41/47 both wins, mean +0.188 dB
SNR / -0.0081 dB EW-LSD, worst -0.541 dB / +0.0070 dB. This is a modest
average gain with a real downside tail on some tracks, not a promotion result.

## Results 3: local weight oracle over 7 values (active cells)

A ridge model was also trained to predict the oracle `r` value directly.
Prediction correlation with the target oracle `r` was 0.540 for SNR
(sign accuracy 0.657), 0.472 for EW-LSD (0.697), and 0.518 for their average.
The predicted `r` map had mean +0.712 dB SNR / -0.0183 dB EW-LSD (34/50 both
wins), but the mean is outlier-driven (median +0.248 / -0.0030; worst
-5.513 / +0.248); without the three outliers it is +0.289 / -0.0012. The
per-cell oracle over the full 7-value grid (applied only to active cells)
reached **+2.146 dB SNR [+1.455, +3.302] / -0.0603 dB EW-LSD [-0.1209, -0.0296],
50/50 both wins**, worst +0.335 dB / -0.0017 dB; without the three outliers
+1.555 / -0.0384. The EW-LSD-optimal grid oracle reached +1.805 dB SNR /
-0.0660 dB EW-LSD (49/50 both wins).

Oracle chosen `r` is spread across the grid, not near zero: on SNR the counts
for `r` = -2.5, -1.5, -0.75, 0, +0.75, +1.5, +2.5 are 18,435 / 7,451 /
8,994 / 9,268 / 7,317 / 4,720 / 7,815. Thus the local optimum often wants a
strong shift toward one copy. The blind map recovers only a small, smooth
part of this pattern.

## Interpretation

1. **Time-band adaptivity has large headroom on direct 128k open clips.**
   A reference-informed per-cell weight oracle gains about +2.15 dB SNR and
   -0.060 dB EW-LSD with 50/50 both wins. This is much larger than earlier
   coarse per-track oracle headroom and confirms that local weights can help
   in principle.
2. **Copy-only codec features add group-clean predictive signal.** Adding 31
   codec/spectrum/packet features raises grouped-CV R² for both damage
   differences and for per-copy SNR damage. The strongest signal is in decoded
   spectral shape/level and stereo coherence, not packet metadata. The level
   sign AUC is weak (0.603), so that target should not be overclaimed.
3. **The blind map captures only a small part of the oracle.** The best
   balanced map variant gains about +0.21 dB SNR / -0.011 dB EW-LSD with
   43/50 both wins and a -0.88 dB worst SNR loss. Directly predicting the
   oracle weight has a higher mean but a heavy outlier tail and is not safe.
   A simple map-to-weight rule is not enough to realize the ceiling.
4. **No promotion.** The frozen rule stays in production. This diagnostic used
   all 50 open clips for choices and scoring; it has no fresh platform-copy
   holdout, no real songs, and no listening test.

## Limits and review notes

- **Effective sample size:** 29 recording groups, not 46,125 cells. Cells,
  bands, blocks and copies are strongly dependent. Group-held-out prediction
  and group bootstrap are used, but cell-level R²/AUC still overstate
  precision; treat the numbers as diagnostic.
- **Feature-target coupling:** decoded band levels and coherence come from
  the same copy spectra that define band-level truth. Shared music content
  can help both prediction and the delta target; the larger delta R² gain
  (versus smaller per-copy R² gains) is partly shared-content cancellation,
  not proof of a separate damage sensor. Packet bitrate is on the causal path
  to damage.
- **Codec identity is not held out:** every fold contains the same AAC/Opus
  pair. The delta model can learn a general "one codec is usually worse"
  bias; a constant majority baseline (sign accuracy 55.3% for SNR, 61.6% for
  level) is a partial control, not a codec-label-swap control.
- **Rate control and encoder:** AAC is ffmpeg native at 44.1 kHz; Opus is
  libopus 128k VBR on at 48 kHz. Actual Opus payload is 119–182 kbps. This is
  an encoder-implementation comparison, not "AAC versus Opus" in general.
  Opus mode/bandwidth cannot be studied here because all 50 files are CELT
  fullband 20 ms.
- **Alignment and active mask:** all 100 decoded copy-reference pairs have
  matching 20 s length; a coarse lag search over the first second chose lag 0
  for 90/100 pairs, with the rest at ±1 sample or at the search boundary on
  quiet content. The evaluation mask is reference-energy based, so it is a
  scoring mask, not a blind input feature; active cells are 72% of the full
  grid. The map sets inactive cells to 0.
- **Selection optimism:** feature sets, alpha, k and cap were inspected on
  these 50 open clips. The reported CIs do not correct for this model
  selection; a predeclared test is needed before any claim.
- **Metrics only:** SNR and EW-LSD are waveform/spectral metrics. No MUSHRA or
  ABX test was run; perceptual benefit is unverified.
- **Missing blind data:** the six real songs were already inspected in prior
  rounds, and no fresh platform-copy holdout exists. All prior results are
  unchanged.

## Next steps

- Predeclare one estimand, success rule and failure margin before any new
  candidate. Use fresh recording groups or platform copies that were not used
  in this diagnostic; keep the six real songs as an external check only.
- Train a small copy-only local controller directly with the metric loss and
  a safe constraint, rather than a hand map from predicted damage. Use
  nested group CV and report median, trimmed mean, worst case and losses.
- Replace the crude cutoff/hole proxies with proper codec-grid features:
  AAC MDCT grid/scalefactor/hole detection and Opus CELT band-energy lattice
  or fine-bit activity; add parser unit tests and configuration histograms.
- Test whether the 2.15 dB oracle gap survives platform-like copies, VBR/CBR
  matching, loudness/limiting processing, and perceptual listening checks.

## Files

- Diagnostic scripts and row arrays were local-only and not tracked; they use
  the existing `research/models/rulenet/train_rulenet.py` metrics and fusion.
- Summary results: [`codec-damage-map-results.json`](codec-damage-map-results.json)
  (aggregates plus per-track metric rows; no audio, residuals, weights or
  local paths).
- External check on 30 already-open U_direct tracks (exploratory, diagnostic
  STFT metric, not clean held-out): [`codec-damage-external.md`](codec-damage-external.md).
- Related report and predeclared test:
  [`rulenet-large.md`](rulenet-large.md),
  [`rulenet-predeclared-20261227.md`](rulenet-predeclared-20261227.md).
- Literature context: [`../codec-literature.md`](../codec-literature.md).
