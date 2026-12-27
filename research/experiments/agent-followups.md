# Follow-up experiments: rule refinement, learned predictors, and direct fusion

Date: 2026-12-26. These are exploratory experiments on the frozen AAC ffmpeg 128k + Opus 128k pair and on the six real platform songs (fmt140 + fmt251). Production stays on `presets/rule-v1.json`. No experiment below beat the frozen rule on both metrics across real songs and held-out 128k proxies.

## Data and leakage rules

- Controlled: 30 MUSDB18-CC30 tracks, locked 15 dev / 15 test split (`experiments/validation/dataset/musdb_cc30/splits.json`), first 20 s.
- Open license: 50 FLACs, 24 initial + 26 expansion, first 20 s, direct 128k encodes.
- Real songs: six full songs, platform fmt140 AAC + fmt251 Opus.
- Any fitting, feature scaling, target selection, or threshold choice used controlled dev only, unless stated. Controlled test, open initial/expansion, and real songs were reported as held-out checks. Python/NumPy implementations reproduced the tracked baselines to six decimals before testing candidates.

## 1. Fixed frequency-weighted rule refinement

A generalized `spectral-weighted` fusion was tested with frequency-dependent AAC/Opus weight ratios. On 128k proxies, two fixed curves improved both metrics on controlled test and both open batches:

| Candidate | Controlled test ΔSNR / ΔLSD (both wins) | Open 50 ΔSNR [track CI] / ΔLSD [track CI] | Open both wins | Open initial / expansion ΔSNR |
|---|---|---|---:|---|
| `fc4000`: ratio 1 below ~2.8 kHz, smooth 1-octave step to 0.5 above ~5.7 kHz | +0.135 dB / −0.0068 dB (13/15) | +0.130 dB [+0.07, +0.21] / −0.0057 dB [−0.0089, −0.0030] | 46/50 | +0.057 / +0.197 dB |
| `fc2000`: same curve centered at 2 kHz | +0.105 dB / −0.0061 dB (12/15) | +0.114 dB / −0.0064 dB | 32/50 | — |
| `meta5`: fixed 5-band AAC weight curve learned on controlled dev | +0.276 dB / −0.0049 dB (11/15) | +0.429 dB [+0.233, +0.653] / −0.0053 dB [−0.0102, −0.0010] | 43/50 vs best raw copy | +0.106 / +0.728 dB |

The open-set recording-group CIs excluded zero for `fc4000` and `meta5` on both metrics. However, **both failed the independent six-song real check** against the frozen equal-weight rule (full songs, SNR 20.295 dB / EW-LSD 0.5645 dB):

| Candidate | Real mean SNR / EW-LSD | Real ΔSNR | Real ΔLSD | Both wins |
|---|---:|---:|---:|---:|
| Frozen rule | 20.295 / 0.5645 | 0 | 0 | — |
| `fc4000` | 20.202 / 0.5683 | −0.094 dB | +0.0038 dB (worse) | 0/6 |
| `fc2000` | 20.170 / 0.5686 | −0.125 dB | +0.0041 dB (worse) | 0/6 |
| `meta5` | 20.375 / 0.5649 | +0.079 dB | +0.0004 dB (worse) | 3/6 |

Linear complex blends and least-squares residual-covariance weights raised 128k-proxy SNR but worsened EW-LSD on held-out tests (for example, open +0.761 dB SNR / +0.0156 dB LSD; 9/50 both wins). They were rejected. Conclusion: the high-frequency Opus weighting helps on direct 128k proxies, but does not transfer to full platform copies; no rule change is promoted.

## 2. Learned per-track rule-set predictor

A 5-band AAC/Opus weight vector was predicted from copy-only features (79 features: per-band energy ratios, copy coherence, spectral distance, phase disagreement, clipping/dynamics, bandwidth, etc.). Targets were reference-informed per-track complex least-squares band weights on the 15 controlled dev tracks. Inference used no reference or track ID.

- Fixed dev curve `meta5`: controlled test +0.276 dB SNR / −0.0049 dB LSD (11/15 both); open 50 +0.429 dB SNR / −0.0053 dB LSD (group CIs exclude zero), 43/50 both-metric wins vs best raw copy (baseline 41/50).
- Ridge per-track predictor: controlled test +0.383 dB / −0.0078 dB; open 50 +0.622 dB SNR / −0.0084 dB LSD (group CIs exclude zero), 42/50 vs best raw copy. It had larger per-track regressions (worst open SNR −0.89 dB), and extra gain over the fixed curve was concentrated in the expansion batch.
- Reference-informed per-band oracle upper bound: open 50 +1.148 dB SNR / −0.0202 dB LSD, 47/50 both wins. This shows headroom for a per-track rule, but only 15 dev tracks are available and the predictor was not tested on real platform copies.

## 3. Direct two-copy audio-domain fusion

Every output was a weighted STFT/mask combination of the two input copies; no generative model or invented content.

- Complex least-squares weights optimized for waveform MSE: controlled test +0.709 dB SNR but +0.0067 dB EW-LSD (worse); open expansion +1.315 dB SNR / +0.0263 dB LSD; 9/26 both wins. Rejected.
- Adaptive cross-spectral Wiener weights failed on every set (negative SNR, worse tone).
- Best prototype (`phase_ls_frozen_mag`): keep the frozen rule magnitudes and take phase from a linear complex least-squares combination of the copies, trained on controlled dev only. Controlled test +0.383 dB SNR / −0.0071 dB LSD (14/15 both); open 50 +0.583 dB SNR (group CI +0.370 to +0.883) / −0.0077 dB LSD (group CI −0.0128 to −0.0048), 42/50 both wins.
- **Real-song failure:** on all six full platform songs, the same phase weights gave +0.031 dB SNR (CI −0.144 to +0.202) and +0.0032 dB LSD worse (CI +0.0021 to +0.0044), 0/6 both wins. Copy-copy lag was zero on all controlled and open-initial tracks and nonzero on 2/26 open-expansion tracks.

## 4. Reference-free blend quality gate

Features from the copies were used to choose among frozen blend, plain average, raw AAC, and raw Opus.

- The frozen blend beat both single copies on 30/30 controlled and 41/50 open tracks.
- A fallback copy beat the blend on both metrics on only 2/30 controlled and 9/50 open tracks; an oracle fallback would add +0.901 dB SNR / −0.0132 dB LSD on open (driven by three outliers).
- A 94-feature learned gate was unstable: training on controlled dev switched 2 expansion tracks with 1 win / 1 loss and a worst case of −1.61 dB SNR / +0.388 dB LSD; adding open-initial tracks switched 4 expansion tracks for only +0.058 dB / −0.0001 dB (1 win / 0 losses); leave-one-group-out CV gave 0 wins / 1 loss.
- Simple copy-mismatch thresholds flagged `ia_circulatory_system_0707`, but thresholds were inspected after seeing open data. Conclusion: always-blend remains the default; treat mismatch flags as warnings for manual review, not automatic gating.

## 5. UnCodec and metric-feedback research

The UnCodec repository at commit `da9a43f` was read for reference. It is a single-copy generative restorer (~5.31M-parameter M/S complex U-Net, 2048-point STFT, 3 s crops, 100 epochs on 500+ lossless tracks in its README, GAN/stochastic noise branch). The repository ships no 500-track dataset, no license file, and Hugging Face checkpoints without a license tag; its code and weights should not be copied without permission. Reusable ideas are the M/S complex representation, alignment checks, codec-parameter augmentation, and multi-resolution losses.

For WaveLoom, a no-hallucination design should keep every output inside the span of the input copies:

1. Small reference-free config predictor (copy-only features to band weights/crossover/alignment parameters), applied with the existing blend math. This is the first experiment to scale because it is cheap, interpretable, and has no generation branch.
2. Bounded linear/mask STFT model whose weights combine only the two input STFTs, trained with a joint loss: waveform SNR, EW-LSD ≤20 kHz, per-band errors, and optionally ViSQOL as a secondary metric. Add blind listening tests before any promotion.
3. Alignment parameters (sample lags or sub-sample offsets) should be estimated from copy consistency and checked on platform copies with nonzero lag.

Training on the 15 locked controlled dev tracks risks overfitting; multi-track augmentation, synthetic mixes from open-license/CC0 audio, and later more independent data are needed. ViSQOL is not yet installed or validated here, and the archived UnCodec rows cannot be rerun. Any model should stay out of production until it wins a predeclared held-out test on both metrics across real platform copies and open tracks.

## 6. Trained RuleNet model (added after the agent round)

A real trainable model was then built and trained with PyTorch CPU: 247 copy-only features -> 32 band AAC/Opus log-weight ratios -> spectral-weighted fusion of the two copies. Training used 10 controlled-dev tracks at four AAC/Opus bitrate pairs plus 20 open-initial tracks, with random 6 s crops and a loss of `-SNR_dB + 25 * LSD_dB` (an SNR-only ablation was also trained). Validation used 5 controlled-dev and 4 open-initial tracks; controlled test 15, open expansion 26 and the six full real songs were untouched.

The joint model improved both metrics on held-out 128k clips: controlled test +0.392 dB SNR / −0.0080 dB EW-LSD (12/15 both wins) and open expansion +1.646 dB / −0.0337 dB (22/26 both wins; mostly three known outlier tracks, median +0.632 / −0.0120 dB). It failed on all six real full platform songs: −0.954 dB SNR / +0.0618 dB EW-LSD, 0/6 both wins. The SNR-only model was close on clips and also failed real songs (−0.709 dB / +0.0520 dB). Shrinking or clipping the predicted weights did not fix the real-song failure. Production stays on the frozen rule. Full report: [`rulenet.md`](rulenet.md); code: [`research/models/rulenet/`](../models/rulenet/README.md); results: [`rulenet-results.json`](rulenet-results.json).

## 7. Independent audit and fixes

An audit verified all 50 open-corpus hashes, manifest totals, initial-batch equivalence to the earlier 24-track summary, and site checks. It found and this change fixes: format 139 was mislabeled AAC-LC (it is HE-AAC with SBR, 22.05 kHz core / 44.1 kHz decoded), real-song bitrate ranges mixed computed file bitrate and declared approximate bitrate, stale low-band review status still said “exploratory” after the open test failed, the architecture issue title still mentioned old compiler warnings, and one main-page sentence called outlier copies “very low SNR” instead of weaker than the best copy.

## Bottom line

- Production rule: unchanged (`presets/rule-v1.json`), because every promising 128k-proxy refinement, trained RuleNet model, or two-copy model failed to transfer to the six real full songs on both metrics.
- The trained RuleNet shows that copy-only features can select better band weights on held-out 128k proxies, and the model has no generation path. Its real-song failure is a data/domain gap, not leakage. The next useful step is more independent platform-copy songs and encoder/bitrate augmentation, then a predeclared held-out test of RuleNet and a frame-level direct weight model. Use SNR, EW-LSD, per-band errors, and ViSQOL or listening tests together; never let a model generate audio outside the two copies.
- Follow-up (2026-12-26, `research/experiments/rulenet-large.md`): added 115 public-domain Musopen clips (290 examples from 163 tracks, 20 s feature context) and trained RuleNet-Large (MLP), RuleNet-Basis (bounded smooth rule mixture) and RuleNet-Conv. The larger MLP reached +1.332 dB SNR / −0.0266 dB EW-LSD on 41 combined held-out clips (35/41 both) and cut real-song loss to −0.520 dB / +0.0484 dB (0/6 both). The bounded basis model confirmed both metrics on controlled test and was near-neutral on real songs (+0.036 dB / +0.0024 dB, 2/6 both; CIs include zero) but did not beat the frozen rule there. No model was promoted. UnCodec's repo/history/Hugging Face has no training-track archive or list; only an example WAV, checkpoints and a local-folder dataset script exist.
- Follow-up (2026-12-27, `research/experiments/rulenet-large.md`): tripled the examples from the same 115 Musopen clips using three non-overlapping 20 s windows (750 examples); RuleNet-Basis with 12 epochs selected epoch 4. Held-out clips stayed flat (+0.834 dB SNR / −0.0204 dB EW-LSD on 41 combined clips, 34/41 both) and real songs became slightly worse (−0.208 dB / +0.0055 dB, 1/6 both). Training longer on 290 examples did not help (validation flat after the best epoch). No model was promoted.
- Follow-up (2026-12-27, `research/experiments/rulenet-large.md`): RuleNetMulti added 0.5 s local residual band weights, a spectral-weighted/spectral-average mode gate, a trust gate, and a reference-guided local fusion teacher over seven fusion candidates from earlier work (training only). With the same 750 examples and 10 epochs (best epoch 6, validation −17.235), combined held-out clips improved to +1.214 dB SNR / −0.0296 dB EW-LSD (36/41 both; open expansion 26/26 SNR wins), partly driven by three known outliers (+0.721 / −0.0172 dB without them, 33/38 both). Real songs stayed near-neutral (+0.001 dB SNR / +0.0029 dB EW-LSD worse, 2/6 both; both CIs include zero). The mode gate (0.007–0.034) and trust gate (≈0.99) barely moved. Audit corrections: open validation was track-held-out only (one recording-group overlap; the 41-clip test is clean; code fixed); teacher "only" candidates reach about 92.4% weight and the low-band one uses the earlier real-song 1 kHz cutoff. Post-hoc diagnostics showed the local weights hurt real songs: disabling them gave +0.075 dB SNR / −0.0014 dB EW-LSD on real songs (5/6 both; CIs include zero) and +0.863 / −0.0220 dB on held-out clips. Finer time/frequency oracle headroom was modest. No model was promoted; production stays on `rule-v1`. A 259-track run then added the 144 open-license netlabel tracks to the 115 Musopen clips (1,033 examples, 286 tracks, group-clean validation, residual bound ±0.25, six teacher candidates, best epoch 6 of 7). Combined held-out wins rose to 37/41 (34/38 without three outliers; +1.067 dB SNR / −0.0256 dB EW-LSD), open validation 4/4 both, but real songs still lost tone (+0.016 dB SNR / +0.0052 dB EW-LSD worse, 1/6 both). Global-only ablation stayed 1/6 both on real songs. A post-hoc 0.25× output shrink (chosen after seeing the real songs; exploratory) gave +0.090 dB SNR / −0.0027 dB EW-LSD on real songs (5/6 both; both CIs exclude zero) and 40/41 both on held-out clips. No model was promoted; production stays on `rule-v1`. Metadata: `research/open/netlabels-extra-manifest.json`. A wider run (`--hidden 384`, multi body 192, 69,735 parameters vs 31,431; same data and seed) improved validation (−17.112 vs −17.075; best epoch 5) and held-out both-metric wins to 38/41 (35/38 without outliers; +1.055 dB SNR / −0.0260 dB EW-LSD), with open validation 4/4. Full-model real songs still lost tone (+0.004 dB SNR / +0.0054 dB EW-LSD worse, 1/6 both); global-only gave 2/6 both. Post-hoc 0.25× shrink gave +0.079 dB SNR / −0.0025 dB EW-LSD on real songs (5/6 both) and 40/41 held-out both (37/38 without outliers). More capacity helped validation and consistency but not real-song tone; the shrink remains exploratory. No model was promoted.
- Follow-up (2026-12-27, `research/experiments/rulenet-large.md` and `rulenet-predeclared-20261227.md`): an audit found the 259-track split leaked 32 Musopen `Bach_GoldbergVariations` clips by Kimiko Ishizaka (a validation group) into extra training. `train_rulenet.py` now maps every extra clip to its manifest group, excludes every validation group from every training source, raises on overlap or missing provenance, and adds extra validation groups: 25 validation entries from 19 groups (5 controlled dev + 4 open-initial + 16 extra validation clips from 10 extra groups), 50 extra clips held out (32 Kimiko + 8 Musopen + 10 netlabel). The predeclared protocol (commit `279e64b`; count/eval fixes `027883a`; cover-art `-vn` encoder fix `e7aecf7`) locked three RuleNetMulti hidden-384 arms on 775 (`base`) or 792 (`aug`, `aug_reg`) training entries: `base` (no augmentation; dropout 0.2, weight decay 2e-3, output L2 0.0015), `aug` (six AAC/Opus encoder/platform recipes plus copy gain offsets on open-license training clips only), `aug_reg` (dropout 0.3, weight decay 1e-2, output L2 0.2). Validation-only selection over scales {1.0, 0.75, 0.5, 0.35, 0.25} with metric-loss change `-ΔSNR + 25·ΔLSD` chose `base` at scale 1.0 (−1.0735 vs −0.9789 `aug` and −0.9544 `aug_reg`); shrinking lowered validation quality for every arm. One locked test evaluation gave controlled test +0.421 dB SNR / −0.0102 dB EW-LSD (13/15 both), open expansion +1.437 / −0.0349 (22/26), combined 41 clips +1.065 [+0.591, +1.739] / −0.0259 [−0.0500, −0.0112] (35/41 both; 32/38 without outliers: +0.658 / −0.0148), and real songs +0.051 [−0.146, +0.273] / +0.0035 [−0.0008, +0.0079] dB worse (1/6 both; worst −0.211 / +0.0122). Real-song EW-LSD CI includes zero, the six songs were already inspected, and the candidate is not promoted; production stays on `rule-v1`. Review findings: real-song features are far outside the training range (clipping, crest, loudness, high-band ratio; predicted curves nearly fixed near `meta5`), the teacher scores MSE + 0.04 tone with targets near ±1.5 while the local branch is bounded ±0.25, and the trust gate stays ≈0.999. Possible next tests: winsorized inputs, loudness/limiting/clipping and cutoff augmentation, a teacher aligned to `-SNR + 25·LSD` within the achievable range, a copy-only selector over a small safe ladder (`rule`, `meta5`, `fc4000`, spectral average), validated on fresh platform copies.
