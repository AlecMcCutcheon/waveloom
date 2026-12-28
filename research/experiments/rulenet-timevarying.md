# TVLocal-38 predeclared time-varying test: direct-128k gain, automatic failure-margin stop, not promoted

Date: 2026-12-28. Protocol: [`rulenet-timevarying-predeclared-20261228.md`](rulenet-timevarying-predeclared-20261228.md).
Results JSON: [`rulenet-timevarying-results.json`](rulenet-timevarying-results.json).
Code: [`research/models/rulenet/tvlocal.py`](../models/rulenet/tvlocal.py).
Audio, feature caches, checkpoints and per-track working files stayed outside git.

## Outcome

- **The validation gate passed before test unlock.** TVLocal-38 (best epoch 9, selected scale 1.0) reached mean ΔSNR **+0.7637 dB** (group CI +0.494 to +1.216), mean ΔEW-LSD **−0.01671 dB** (group CI −0.0252 to −0.0106), **24/25** both-metric wins, worst ΔSNR +0.0758 dB and worst ΔEW-LSD +0.0018 dB on the 25 validation entries (19 groups).
- **The locked U_direct test ran once** on the 30 committed tracks (20 groups). The candidate met every mean/CI/both-win threshold: mean ΔSNR **+0.9813 dB** (95% group bootstrap CI **+0.598 to +1.398**), mean ΔEW-LSD **−0.02757 dB** (CI **−0.0508 to −0.0124**), **24/30** both-metric wins (need ≥20), **28/30** SNR wins and **24/30** EW-LSD wins.
- **The candidate failed one automatic failure-margin limit, so it is not promoted.** Recording group **Jared Sagar** (one track, `new_hr076__hr076_05_terricolari`) had mean ΔEW-LSD **+0.01088 dB**, above the locked **+0.010 dB** limit. Its ΔSNR was +0.2826 dB. No other track or group breached the limits (worst track: ΔSNR −0.3065 dB, ΔEW-LSD +0.01342 dB).
- **U_platform was unavailable before training**, so even a clean U_direct pass would be a direct-128k diagnostic only. Production stays on [`presets/rule-v1.json`](../../presets/rule-v1.json).
- **C7 passed; the test-time C8 recomputation reported one tiny roundoff excess.** C7 (`r = 0`, `beta = 0`) matched B0 on every track (max absolute difference 0.0 dB). C8 passed before training on frozen-rule dev data; during the test pass, one track had a magnitude excess of **7.63e-6** above the larger input magnitude (tolerance 1e-6), consistent with float32 roundoff in the fusion formula. No track was re-run or removed.
- **Post-test audit found a test-loop block-count bug.** See the section below. The recorded locked test numbers stand because the protocol forbids a re-run after seeing results; the code is fixed without another test run.

## Validation and frozen controls

Delta is versus B0 (frozen rule) on the same audio. Positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% recording-group percentile bootstraps (2000 resamples, seed 20261228).

| Model | Scale | Best epoch | Mean ΔSNR dB [group CI] | Mean ΔEW-LSD dB [group CI] | Both wins | Worst ΔSNR / ΔEW-LSD |
|---|---:|---:|---|---|---:|---|
| TVLocal-38 candidate | 1.0 | 9 | **+0.7637 [+0.494, +1.216]** | **−0.01671 [−0.0252, −0.0106]** | **24/25** | +0.0758 / +0.0018 |
| C1 `ctrl_tv7` (7 local features) | 1.0 | 11 | +0.5280 | −0.01209 | 23/25 | −0.351 / +0.0113 |
| C2 `ctrl_tv14` (block/packet features) | 1.0 | 3 | +0.4206 | −0.01084 | 16/25 | −0.651 / +0.0082 |
| C3 `ctrl_null` (permuted features) | 1.0 | 8 | +0.5169 | −0.00828 | 18/25 | −0.327 / +0.0096 |

## Locked U_direct test (30 tracks, 20 groups)

| Method | Mean ΔSNR dB [group CI] | Mean ΔEW-LSD dB [group CI] | Both wins | SNR wins | EW-LSD wins | Worst ΔSNR / ΔEW-LSD |
|---|---|---|---|---:|---:|---|
| B0 `frozen_rule` | 0 [0, 0] | 0 [0, 0] | 0/30 | 0 | 0 | 0 / 0 |
| B1 `raw_aac` | +0.0995 [−1.293, +1.928] | +1.24045 [+0.4581, +2.3217] | 2/30 | 9 | 2 | −4.165 / +13.4508 |
| B2 `raw_opus` | −3.6809 [−4.361, −3.070] | +0.26108 [+0.1190, +0.4722] | 0/30 | 0 | 1 | −8.085 / +2.1647 |
| B3 `waveform_average` | +0.1030 [−0.138, +0.270] | +0.09677 [+0.0409, +0.1624] | 4/30 | 24 | 4 | −2.864 / +0.6099 |
| B4 `spectral_average` | +0.0730 [−0.110, +0.205] | +0.06817 [+0.0248, +0.1193] | 5/30 | 23 | 5 | −2.175 / +0.5377 |
| B5 `meta5` | +1.0968 [+0.610, +1.671] | −0.02445 [−0.0537, −0.0047] | 20/30 | 24 | 20 | −0.511 / +0.0520 |
| B6 `fc4000` | +0.0334 [−0.022, +0.094] | −0.00296 [−0.0070, +0.0004] | 15/30 | 17 | 19 | −0.290 / +0.0205 |
| B7 `aac_only` | +0.3574 [−0.843, +1.931] | +0.07593 [+0.0069, +0.1345] | 6/30 | 11 | 6 | −3.485 / +0.4795 |
| B8 `opus_only` | −3.0464 [−3.676, −2.480] | +0.16638 [+0.0819, +0.2899] | 0/30 | 0 | 2 | −6.744 / +1.4057 |
| B9 `pre_base` | +1.5414 [+0.869, +2.397] | −0.03975 [−0.0815, −0.0148] | 27/30 | 29 | 27 | −0.144 / +0.0089 |
| B10 `pre_base_global` | +1.3370 [+0.738, +2.049] | −0.03389 [−0.0708, −0.0109] | 20/30 | 25 | 21 | −0.145 / +0.0143 |
| B11 `best_single_oracle` (diagnostic) | +1.7142 [+0.704, +3.121] | −0.00250 [−0.0056, −0.0003] | 4/30 | 26 | 5 | 0 / 0 |
| **TVLocal-38 candidate** | **+0.9813 [+0.598, +1.398]** | **−0.02757 [−0.0508, −0.0124]** | **24/30** | **28** | **24** | **−0.3065 / +0.0134** |
| C1 `ctrl_tv7` | +0.7591 [+0.430, +1.121] | −0.02438 [−0.0471, −0.0086] | 25/30 | 26 | 26 | −0.376 / +0.0172 |
| C2 `ctrl_tv14` | +0.6175 [+0.296, +0.991] | −0.02201 [−0.0444, −0.0077] | 19/30 | 22 | 21 | −0.356 / +0.0120 |
| C3 `ctrl_null` | +0.7990 [+0.477, +1.180] | −0.02101 [−0.0443, −0.0056] | 23/30 | 28 | 23 | −0.383 / +0.0261 |
| C4 `ctrl_block_shuffle` | +0.8608 [+0.430, +1.303] | −0.02258 [−0.0465, −0.0058] | 19/30 | 24 | 19 | −0.421 / +0.0338 |
| C5 `ctrl_time_mean` | +0.9145 [+0.511, +1.340] | −0.02505 [−0.0487, −0.0092] | 21/30 | 26 | 22 | −0.255 / +0.0186 |
| C6 `ctrl_swap` | +0.8122 [+0.363, +1.294] | −0.02080 [−0.0452, −0.0042] | 21/30 | 23 | 21 | −0.974 / +0.0484 |
| C7 `ctrl_zero` | 0 [0, 0] | 0 [0, 0] | 0/30 | 0 | 0 | 0 / 0 |

Report-only oracles (never enter selection, success or promotion): per-cell SNR oracle mean ΔSNR **+2.8391 dB** / ΔEW-LSD **−0.06723 dB**; per-cell EW-LSD oracle **+2.5475 dB** / **−0.07246 dB**; both 30/30 both-metric wins.

## Post-test implementation audit

A code audit after the locked pass found a block-count bug in `run_eval_test` at commit `7be8ed5`: `K` was computed from the 1025 frequency bins instead of the ~1876 STFT frames. The inferred `r` grids were therefore truncated to 22 of 40 time blocks (the first ~11 s), and block 21 was repeated for the rest of each clip. Candidate and C1–C6 use the inferred `r` grid and are affected. B0–B4, B7–B11 and the report-only oracles are unaffected. B5, B6, B7, B8 and C7 use constant-in-time weights, so repeating the last block does not change them. The locked protocol forbids a re-run after seeing test results, so the recorded test numbers stand. The candidate already failed the automatic group tone failure margin and stays unpromoted. The loop is fixed for future runs in the following commit, without another test run.

## What the result shows

1. **The locked rule stops the candidate at one group tone margin.** All four headline success thresholds pass, but one single-track group (Jared Sagar) has mean ΔEW-LSD +0.01088 dB against the +0.010 dB limit. The locked protocol forbids removing that track, shrinking output after seeing test results or switching to another control, so the candidate fails and stays out of production.
2. **The gain is not specific to full time-varying 38-feature inference.** The 7-local-feature control C1 reaches +0.7591 dB / −0.02438 dB (25/30 both) and the null-feature control C3 reaches +0.7990 dB / −0.02101 dB (23/30 both). Block-shuffle (C4, +0.8608 / −0.02258) and time-mean (C5, +0.9145 / −0.02505) also stay close to the candidate. Most of the gain comes from bounded learned weights near the frozen rule, not clearly from the time-varying 38-feature map.
3. **The existing `pre_base` checkpoint is stronger on this test** (B9: +1.5414 dB / −0.03975 dB, 27/30 both, worst −0.144 / +0.0089; no failure-margin breach), but it was not the predeclared candidate and production keeps `rule-v1`.
4. **No platform-copy stratum exists**, so no promotion claim is possible in this round. The automatic failure margin applies on top of that.

## Visualization

- Site view: [`docs/experiments.html#tvlocal`](../../docs/experiments.html#tvlocal). It shows a rotatable 3D scatter of the 30 locked U_direct tracks (frozen-rule SNR, ΔSNR and ΔEW-LSD for each method) and a rotatable 3D local time–frequency improvement surface.
- Site data: [`docs/data/tvlocal.json`](../../docs/data/tvlocal.json), built by `research/models/rulenet/tvlocal.py viz-data` from the tracked test results plus a validation-only reference-informed local diagnostic. The surface uses the 25 validation clips only, never the locked test audio, and never enters selection, success or promotion.

## Follow-up review and next protocol

An agent follow-up review (R7) is recorded at [`research/reviews/tvlocal-review.md`](../reviews/tvlocal-review.md). It agrees that the result is encouraging but not promotion-ready. Its main open items are: controls do not show that the 38 features cause the gain; `pre_base` is stronger but a different, larger model and was not affected by the bug; the corrected block loop is not validated on locked data; `U_platform` and listening evidence are missing. The R8 research-direction agent review ([`research/reviews/research-direction-review.md`](../reviews/research-direction-review.md)) makes the same validation points and adds that a fresh untouched test with a platform-copy stratum is needed before any promotion. All review passes R1-R8 are agent reviews, not human peer review. Separate 2026-12-28 exploratory diagnostics cover residual correlation, Mid/Side blending, extra objective metrics and an external codec-damage check ([`research/experiments/residual-correlation.md`](residual-correlation.md), [`midside-blend.md`](midside-blend.md), [`extra-metrics.md`](extra-metrics.md), [`codec-damage-external.md`](codec-damage-external.md)); they are not TVLocal validation and do not promote any model.

## Validation-only follow-ups (2026-12-28)

- **Diagnostics protocol ran once.** [`rulenet-timevarying-diagnostics-predeclared-20261228.md`](rulenet-timevarying-diagnostics-predeclared-20261228.md) was committed before any run. Code commit `e751cf9` added the worker thread fix; checks D1–D7 all passed and the run finished once (11 trained arms at CPU PyTorch, seed 20261226, 12 epochs; `INF-3`/`INF-5` inference arms; no arm dropped). Report: [`rulenet-timevarying-diagnostics.md`](rulenet-timevarying-diagnostics.md); results: [`rulenet-timevarying-diagnostics-results.json`](rulenet-timevarying-diagnostics-results.json); checks: [`rulenet-timevarying-diagnostics-checks.json`](rulenet-timevarying-diagnostics-checks.json).
  - Feature ablation (BF=47): removing spectral features lowers mean ΔSNR by 0.1136 dB (group CI +0.0556 to +0.2050) and removing block/packet features by 0.1232 dB (CI +0.0496 to +0.2259); both meet the predeclared loss rule ("contributing"). Removing local features lowers mean ΔSNR by 0.0821 dB (CI +0.0314 to +0.1429) and raises EW-LSD by 0.00359 dB, below the 0.10 dB / 0.005 dB thresholds ("not established"). Spectral-only is descriptive (+0.4104 dB / −0.00714 dB, 19/25 both).
  - Block duration: no arm is supported. BF=12 is best descriptively (+0.8359 dB / −0.01865 dB, 25/25 both; gain over BF=47 +0.0722 dB SNR, CI +0.0411 to +0.1175, and +0.00194 dB EW-LSD), but below the predeclared 0.10 dB / 0.005 dB gain thresholds and only +1 both-win entry; BF=23, 94 and 188 are not supported. The next candidate keeps BF=47.
  - Weight smoothness: no trained setting (lambda_time 0.0, 0.08, 0.20) or inference kernel (3-tap, 5-tap) meets the rule ("no benefit"). The inference kernels lower map roughness (mean 0.1066 to 0.0686 and 0.0552; p95 0.4676 to 0.2928 and 0.2240) but slightly lower mean metrics (−0.0071 / −0.00028 dB and −0.0103 / −0.00043 dB, 23/25 both).
  - No arm promotes production. Validation was already exposed during TVLocal-38 design; the corrected loop is checked on validation only and is still not validated on locked or fresh data.
- **Safe candidate ladder protocol ran once.** [`safe-ladder-predeclared-20261228.md`](safe-ladder-predeclared-20261228.md) tested a conservative frozen-rule default plus fixed `fc4000` and `meta5` rungs selected by a copy-only score. Primary `L0_gate_three` is **not supported**: mean ΔSNR +0.0201 dB (group CI +0.0000 to +0.0681), mean ΔEW-LSD −0.00042 dB (CI −0.00125 to +0.00000), 2/25 both wins; selected the rule on 23/25 tracks, `fc4000` on 2 and `meta5` on 0. Selection adds value is **not established**. Fixed `fc4000` is descriptive only (+0.1124 dB / −0.00548 dB, 22/25 both). Report: [`safe-ladder.md`](safe-ladder.md); results: [`safe-ladder-results.json`](safe-ladder-results.json).
- **Blind listening protocol is predeclared and not run.** [`listening-blind-predeclared-20261228.md`](listening-blind-predeclared-20261228.md) and generator [`research/scripts/listening_study.py`](../scripts/listening_study.py) fix six seen real songs, FFmpeg `ebur128` loudness matching to −23 LUFS, frozen rule vs higher-SNR single copy (AAC fmt140 for all six), blind A/B and ABX, 24-listener target. Synthetic self-check passes; no listener responses exist.
- Production stays on [`presets/rule-v1.json`](../../presets/rule-v1.json); the locked test is not re-run; `U_platform` is empty.

## Reproduction notes

- Protocol locked at `b5d6071`; test manifest and pipeline committed at `7be8ed5`. The locked manifest has 30 U_direct tracks in 20 recording groups, hashes/probes/audit, empty U_platform, and zero train/validation/test group overlap (training 775 entries/148 groups; validation 25 entries/19 groups).
- The `eval-test` pass ran with the committed pipeline plus one working-tree fix: test feature extraction uses raw decoded AAC/Opus copies (as training did) instead of aligned copies. A post-hoc alignment check found 6/30 test tracks with a 1–2 sample AAC/Opus lag (max 0.04 ms); that fix changed feature cells by at most 2 samples on those tracks and did not change fusion, metrics, checkpoints or scales. No test metric was recomputed.
- No audio, residuals, checkpoints, local paths or per-track working files are in git. Only manifests, hashes, metadata, code and results JSON are tracked.
