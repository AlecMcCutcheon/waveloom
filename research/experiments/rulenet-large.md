# Scaling RuleNet: more lossless data and alternative rule models

Date: 2026-12-26. Code: [`research/models/rulenet/`](../models/rulenet/README.md). Results: [`rulenet-large-results.json`](rulenet-large-results.json). Training-data provenance: [`research/open/musopen-training-manifest.json`](../open/musopen-training-manifest.json).

## Question

The first RuleNet run trained on 30 tracks (10 controlled dev + 20 open initial) and failed on all six real platform songs. This follow-up asks three questions:

1. Does much more lossless training data improve held-out 128k clips and reduce the real-song failure?
2. Do different model designs behave differently on held-out clips and on real platform copies?
3. What does the failure imply for the next step?

Every model here keeps the same safety rule: output STFT bins are a bounded, weighted combination of the two input copies. No model reads the reference, a track ID, or a generation path at inference.

## Why the UnCodec repository was not used as a training set

The UnCodec repository does not contain or link a training-track archive. Checked: the current file tree, all 13 commits and full git history (including deleted files), branches, tags, releases, issues, the Hugging Face model repository and the author's other public repositories/datasets. The repository has source scripts, one `example.wav`, example outputs, and six checkpoints on Hugging Face. `prepare_dataset.py` takes a local lossless folder supplied by the user. The README's "500+ tracks" statement has no track list, archive, or download link anywhere in that history.

So this run uses a different legal source: **Musopen Collection as FLAC** on Internet Archive (Public Domain Mark 1.0), which has 145 FLAC files (7.70 GB). The first 60 s of each file was streamed from archive.org and re-encoded as FLAC for local training only. All tracks performed by **Musopen Symphony** or **Musopen String Quartet** (30 files in 12 folders) were excluded because those performers appear in the held-out open corpus (12 tracks, initial and expansion). That leaves **115 training tracks**. Source URLs, source sizes, and SHA-256 hashes of the 60 s clips are in `research/open/musopen-training-manifest.json`. No audio or weights are tracked.

## Method

### Training data and sampling

- **290 training examples from 163 tracks**: 10 controlled-dev tracks × 4 AAC/Opus pairs (40; 128/128, 96/128, 128/96, 160/160), 20 open-initial tracks × 128/128 (20), and 115 Musopen tracks × 2 pairs (230). For Musopen, every track gets 128/128; even-index tracks get 96/128 and odd-index tracks get 128/160. The Musopen clips are direct ffmpeg AAC and libopus encodes of the lossless source.
- Each example keeps one random **20 s context window**. Its 247 copy-only features (same feature set as the first RuleNet run) are computed once on that 20 s window. Each epoch picks a random **6 s loss crop** inside the context window. The feature context matches the 20 s window used by evaluation; the old run used 6 s crops for both features and loss.
- Training adds Gaussian noise (std 0.03) to the standardised features and uses joint loss `mean(-SNR_dB + 25 * LSD_dB)`. Optimiser: AdamW, learning rate 1.2e-3 cosine-decayed, weight decay 2e-3, batch size 8, gradient clip 2.0, plus L2 (0.0015) and band-smoothness (0.02) terms.
- Validation: the same 9 tracks as before (5 controlled-dev + 4 open-initial), used only for early stopping and checkpoint choice. Validation loss is computed on full 20 s clips.
- Untouched tests: controlled test 15, open expansion 26, and the six full real platform songs. They are not used for fitting, feature scaling, or checkpoint choice.

### Models

All models see the same 247 standardised copy-only features and output 32 log AAC/Opus band weights. The output is passed to the existing spectral-weighted fusion formula.

1. **RuleNet-Large** — MLP `247 -> 192 -> 192 -> 32`, GELU, dropout 0.2, output `3*tanh(head/3)` (initialised at zero, so training starts at the frozen equal-weight rule). 16 epochs; best epoch 10 on validation.
2. **RuleNet-Basis** — low-capacity, bounded rule mixture. MLP `247 -> 96 -> 48 -> 10` produces 10 logits; softmax mixes 10 smooth basis curves over the 32 bands: constant, linear ramp, quadratic curve, and low/mid/high Gaussian bumps, each paired with its negative. Output `r = 1.5 * mixture @ basis`. This limits each band to a bounded smooth combination and prevents extreme saturation. 14 epochs; best epoch 7.
3. **RuleNet-Conv** — per-band convolution. The 7 per-band features are reshaped to a `7 x 32` band-frequency matrix; two 1D convolutions (48 channels, kernel 3, padding 1) run across frequency bands, a projection of the 23 global features is added, and a 1x1 convolution outputs 32 band weights. 14 epochs; best epoch 4.

## Results

Deltas compare each model with the frozen spectral-weighted rule on the same audio. Positive ΔSNR and negative ΔEW-LSD are better. CIs are track-level percentile bootstraps (2000 resamples).

| Model | Set | n | ΔSNR dB [95% CI] | ΔLSD dB [95% CI] | Both wins | Median ΔSNR / ΔLSD |
|---|---|---:|---|---|---:|---|
| RuleNet-Large | Controlled test | 15 | +0.422 [+0.170, +0.664] | −0.0059 [−0.0140, +0.0038] | 12/15 | +0.350 / −0.0064 |
| RuleNet-Large | Open expansion | 26 | +1.856 [+0.789, +3.356] | −0.0385 [−0.0840, −0.0138] | 23/26 | +0.598 / −0.0130 |
| RuleNet-Large | Open validation (track-held-out) | 4 | +0.883 [+0.029, +2.145] | −0.0229 [−0.0447, −0.0023] | 3/4 | +0.475 / −0.0216 |
| RuleNet-Large | Combined held-out clips | 41 | +1.332 [+0.632, +2.301] | −0.0266 [−0.0533, −0.0098] | 35/41 | +0.544 / −0.0095 |
| RuleNet-Large | **Real full songs** | 6 | **−0.520 [−0.901, −0.135]** | **+0.0484 [+0.0173, +0.0842]** | **0/6** | −0.478 / +0.0340 |
| RuleNet-Basis | Controlled test | 15 | +0.303 [+0.108, +0.489] | −0.0072 [−0.0126, −0.0024] | 12/15 | +0.243 / −0.0042 |
| RuleNet-Basis | Open expansion | 26 | +1.115 [+0.491, +2.098] | −0.0291 [−0.0648, −0.0097] | 23/26 | +0.495 / −0.0103 |
| RuleNet-Basis | Open validation (track-held-out) | 4 | +0.359 [+0.094, +0.660] | −0.0062 [−0.0154, +0.0018] | 3/4 | +0.324 / −0.0067 |
| RuleNet-Basis | Combined held-out clips | 41 | +0.818 [+0.392, +1.411] | −0.0211 [−0.0423, −0.0082] | 35/41 | +0.387 / −0.0080 |
| RuleNet-Basis | **Real full songs** | 6 | **+0.036 [−0.078, +0.153]** | **+0.0024 [−0.0014, +0.0057]** | **2/6** | +0.010 / +0.0029 |
| RuleNet-Conv | Controlled test | 15 | +0.150 [−0.040, +0.356] | −0.0046 [−0.0099, +0.0001] | 9/15 | +0.158 / −0.0029 |
| RuleNet-Conv | Open expansion | 26 | +1.172 [+0.295, +2.584] | −0.0295 [−0.0743, −0.0046] | 15/26 | +0.186 / −0.0093 |
| RuleNet-Conv | Open validation (track-held-out) | 4 | +0.922 [+0.295, +2.001] | −0.0308 [−0.0413, −0.0117] | 4/4 | +0.451 / −0.0394 |
| RuleNet-Conv | Combined held-out clips | 41 | +0.798 [+0.212, +1.674] | −0.0204 [−0.0469, −0.0043] | 24/41 | +0.175 / −0.0045 |
| RuleNet-Conv | **Real full songs** | 6 | **−0.379 [−0.905, +0.114]** | **+0.0550 [+0.0137, +0.1063]** | **0/6** | −0.275 / +0.0371 |

Frozen-rule baselines: controlled test 25.268 dB SNR / 0.2957 dB EW-LSD; open expansion 25.642 / 0.3050; open validation 26.458 / 0.3655; real full songs 20.295 / 0.5645.

### What changed with more data

- The larger MLP improved the combined held-out clip mean from +1.187 dB SNR / −0.0243 dB EW-LSD (first run, 41 clips, 34/41 both) to **+1.332 dB / −0.0266 dB, 35/41 both**, and won SNR on all 26 open-expansion tracks. Its real-song loss shrank from −0.954 dB SNR / +0.0618 dB EW-LSD (0/6 both) to **−0.520 dB / +0.0484 dB (0/6 both)**. It still loses on both mean metrics and on 6/6 tone errors, so it is not promoted.
- The bounded **RuleNet-Basis** is the best generalising design in this round: it confirms both metrics on controlled test (ΔSNR CI above zero, ΔLSD CI below zero) and wins both on 35/41 combined held-out clips, while its real-song change is near zero (+0.036 dB SNR / +0.0024 dB EW-LSD; both CIs include zero; 2/6 both wins). It avoids the real-song harm of the larger MLP, but it does **not** beat the frozen rule on real songs, so it is not promoted either.
- **RuleNet-Conv** is weaker: controlled-test CIs include zero on both metrics (9/15 both), only 15/26 open-expansion both wins, and it loses on real songs (+0.0550 dB EW-LSD, 0/6 both). The frequency-local convolution is not worth keeping.
- On real songs, the large model still predicts band log-ratios near the ±3 limit in the low bands (+3 at the lowest bands on all six songs), the same saturation pattern as the first run. Post-hoc diagnostics (not used for selection) confirm that shrinking the weights reduces the harm but does not produce a real-song win.

| RuleNet-Large real-song variant | ΔSNR dB | ΔLSD dB | Both wins | SNR wins / tone wins |
|---|---:|---:|---:|---:|
| Full-song features, scale 1.0 (main) | −0.520 | +0.0484 | 0/6 | 1 / 0 |
| Chunk-averaged predictions | −0.414 | +0.0409 | 0/6 | 1 / 0 |
| First-20 s features, applied to full song | −0.243 | +0.0310 | 1/6 | 2 / 1 |
| Shrink log-ratio by 0.5 | −0.136 | +0.0191 | 0/6 | 1 / 1 |
| Shrink log-ratio by 0.25 | +0.075 | +0.0023 | 2/6 | 3 / 2 |
| Clip log-ratio to ±1 | −0.029 | +0.0125 | 1/6 | 2 / 1 |

The basis model's bounded output already gives a similar conservative effect without a hand-tuned shrink factor. The remaining gap is data, not capacity: the extra Musopen tracks are mostly Classical orchestral/chamber/piano recordings with direct ffmpeg encodes, not modern platform copies with unknown encoder, rate-control, and processing differences. More of the same data improves 128k proxies but does not make the model trustworthy on the six real platform songs.

### Follow-up: three times the examples (750) without new audio

To test whether the basis model was under-trained, the same 115 Musopen clips were cut into three non-overlapping 20 s windows each (`--extra-windows 3`), with the same two bitrate pairs per track. This gives 750 training examples from the same 163 tracks (+690 extra); validation is unchanged. RuleNet-Basis trained for 12 epochs; validation loss was best at epoch 4 (−16.99, versus −16.80 at epoch 7 with 290 examples). Training longer on the 290-example set had already flattened: validation loss in the three earlier runs was best at epochs 4–10 and did not improve afterwards.

| RuleNet-Basis training | Set | n | ΔSNR dB [95% CI] | ΔLSD dB [95% CI] | Both wins |
|---|---|---:|---|---|---:|
| 290 examples | Controlled test | 15 | +0.303 [+0.108, +0.489] | −0.0072 [−0.0126, −0.0024] | 12/15 |
| 750 examples | Controlled test | 15 | +0.291 [+0.105, +0.473] | −0.0067 [−0.0118, −0.0019] | 13/15 |
| 290 examples | Open expansion | 26 | +1.115 [+0.491, +2.098] | −0.0291 [−0.0648, −0.0097] | 23/26 |
| 750 examples | Open expansion | 26 | +1.147 [+0.519, +2.159] | −0.0282 [−0.0642, −0.0087] | 21/26 |
| 290 examples | Combined held-out clips | 41 | +0.818 [+0.392, +1.411] | −0.0211 [−0.0423, −0.0082] | 35/41 |
| 750 examples | Combined held-out clips | 41 | +0.834 [+0.403, +1.438] | −0.0204 [−0.0421, −0.0073] | 34/41 |
| 290 examples | **Real full songs** | 6 | **+0.036 [−0.078, +0.153]** | **+0.0024 [−0.0014, +0.0057]** | **2/6** |
| 750 examples | **Real full songs** | 6 | **−0.208 [−0.421, −0.016]** | **+0.0055 [−0.0008, +0.0113]** | **1/6** |

The extra examples left held-out clips flat (combined mean +0.834 vs +0.818 dB SNR, 34/41 vs 35/41 both wins) and made the real songs slightly worse (−0.208 dB SNR, SNR CI below zero; 1/6 both). Validation loss improved a little, but that set is also used for checkpoint choice and was not the failing set. More of the same direct-encode data does not close the domain gap.

### Follow-up: multi-level fusion controls and a local fusion teacher (750 examples)

To test whether the model lacked control over the fusion process, a new **RuleNetMulti** model gives the predictor several connected controls instead of one weight curve per track:

- **Global level:** the same bounded smooth rule-basis curve as RuleNet-Basis (10 basis curves, ±1.5 log AAC/Opus weight ratio).
- **Local level:** a small 2D convolution over 7 copy-only per-band features produces residual log-ratios for all 32 bands in 0.5 s blocks (47 STFT frames), bounded to ±0.75. The 7 local features are the same per-band copy features used globally (AAC energy, Opus energy, energy ratio, coherence, magnitude coherence, phase agreement, ratio variation).
- **Blend-mode level:** the same local head outputs a per-band, per-block gate between spectral-weighted magnitudes and spectral-average (linear-magnitude) magnitudes. The phase stays the weighted complex sum. Mode 0 is the frozen rule; mode 1 is the existing spectral-average method.
- **Trust gate:** a global scalar gate multiplies both the weight and mode outputs; gate 0 returns the frozen rule unchanged.
- **Teacher:** on training batches only, a reference-guided local teacher scores seven fusion candidates from earlier work on each band/block: frozen rule, `meta5`, `fc4000`, equal-weight spectral average, strong AAC bias, strong Opus bias, and low-band strong AAC bias with the rule above. The code names the bias candidates `aac_only` and `opus_only`, but the ±2.5 log-ratio clamp makes them reach only about 92.4% weight on one copy (not a true single-copy choice). The low-band candidate uses the 1 kHz cutoff chosen in the earlier six-real-song sweep; that is a design-level influence from the real songs, though they were not used for fitting, scaling or checkpoint choice. It picks the lowest local error (complex error plus 0.04 × energy-weighted log-magnitude error) and adds a small loss (smooth L1 on log-ratio plus 0.5 BCE on mode, weight 0.2). Validation and inference never read the reference or these target labels.

The training data, feature scaler and tests are the same as the 750-example Basis run. A later audit found that open validation was track-held-out only: validation track `commons_bach_goldberg_aria` (Kimiko Ishizaka) shares its recording group with three tracks left in open training. Validation was used only for checkpoint choice; the combined 41-clip test (controlled test + open expansion) is group-clean and unaffected. The code now excludes whole validation recording groups from open training for future runs. RuleNetMulti trained for 10 epochs; validation loss was best at epoch 6 (−17.235 vs −16.989 for the 750-example Basis run and −16.803 for the 290-example run). Training history is in the results JSON.

| RuleNetMulti (750 examples) | Set | n | ΔSNR dB [95% CI] | ΔLSD dB [95% CI] | Both wins |
|---|---|---:|---|---|---:|
| RuleNetMulti | Controlled test | 15 | +0.433 [+0.235, +0.649] | −0.0120 [−0.0180, −0.0066] | 12/15 |
| RuleNetMulti | Open expansion | 26 | +1.665 [+0.873, +2.947] | −0.0397 [−0.0857, −0.0149] | 24/26 |
| RuleNetMulti | Open validation (track-held-out) | 4 | +0.701 [+0.353, +1.157] | −0.0221 [−0.0352, −0.0083] | 4/4 |
| RuleNetMulti | Combined held-out clips | 41 | +1.214 [+0.670, +2.019] | −0.0296 [−0.0562, −0.0133] | 36/41 |
| RuleNetMulti | **Real full songs** | 6 | **+0.001 [−0.141, +0.144]** | **+0.0029 [−0.0003, +0.0062]** | **2/6** |

The held-out 41-clip mean rose from +0.834 dB SNR / −0.0204 dB EW-LSD (34/41 both) for the 750-example Basis model to +1.214 dB / −0.0296 dB (36/41 both), and open expansion won SNR on 26/26 clips. Three known outlier tracks carry much of that mean: without `ia_circulatory_system_0707`, `ia_lezet_a_bubble_of_hostility` and `ia_yukiga_futte_uresii_nuuoonnuo`, the 38-clip mean is +0.721 dB SNR / −0.0172 dB EW-LSD (33/38 both), versus +0.463 dB / −0.0100 dB (31/38 both) for the 750-example Basis run. The model is still near-neutral on the six real songs: +0.001 dB mean SNR (CI includes zero), +0.0029 dB mean EW-LSD (slightly worse; CI includes zero), 3/6 SNR wins, 2/6 EW-LSD wins, 2/6 both wins. Worst real-song changes were −0.223 dB SNR and +0.0096 dB EW-LSD. The frozen rule is not beaten there, so the model is not promoted.

Two controls did little. The blend-mode gate stayed near spectral-weighted: mean mode value was 0.013 on controlled test, 0.034 on open expansion, 0.015 on open validation and 0.0065 on real songs. The trust gate stayed open (mean 0.99 on every set), so it did not act as an abstention signal on real platform copies. The original run had no ablation to assign the proxy gain, and the trust gate is a learned scalar, not a hard "never worse than rule" clamp: it can return the rule only if it learns to close, and inference has no reference to check that.

### Audit corrections and post-hoc diagnostics

After the run, an independent audit and a diagnostic pass (post-hoc, no refitting, not used for selection) found these gaps:

- **Validation group leak:** open validation was track-held-out, not group-held-out (Kimiko Ishizaka overlap above). The combined 41-clip test stays clean. `build_data` now removes every validation recording group from open training.
- **Teacher labels:** the "only" candidates reach about 92.4% weight, not 100%; the low-band candidate inherits the 1 kHz cutoff from the earlier real-song sweep. These weaken the claim that the teacher taught exact known fusion levels.
- **Outliers:** full 41-clip mean +1.214 / −0.0296 dB; without the three known outliers +0.721 / −0.0172 dB (33/38 both). The positive median (+0.622 dB) is unchanged.
- **Global vs local controls:** mean `|r|` was 0.692 on held-out clips and 0.496 on real songs (global part 0.310, local part 0.363); local block-to-block std was 0.243 on clips and 0.192 on real songs. Forcing the local part off (global curve only, same saved model) gave +0.863 dB / −0.0220 dB (36/41 both) on held-out clips and +0.075 dB SNR / −0.0014 dB EW-LSD (5/6 both; both CIs include zero) on real songs. Against the full model, removing local improved real songs by +0.074 dB / −0.0043 dB and lowered held-out SNR by −0.351 dB (EW-LSD +0.0076 dB). Local time-frequency weights drove the extra proxy gain but hurt tone on real songs; the teacher contribution was not isolated.
- **Resolution check (reference-informed oracle on the six real songs):** global band curve +0.763 dB SNR / +0.0045 dB EW-LSD; 32 bands × 0.5 s blocks +0.765 / −0.0016; 32 bands × 0.1 s blocks +0.877 / −0.0103; 1025 bins × 0.5 s +0.712 / +0.0183; M/S independent 0.5 s +0.709 / −0.0078; L/R independent 0.5 s +0.687 / −0.0129; complex gain/phase per band/block +1.348 / +0.1114 (tone much worse). Finer control adds only modest SNR and mixed tone headroom; unconstrained phase badly hurts tone. Resolution is not the main limit; choosing the right local deviations on a new domain is.
- **New open-license real recordings:** 144 tracks from the Internet Archive netlabels collection were collected for the next run (first 30 s, 48 kHz stereo FLAC; 121 creators; 144 albums; 511 MiB; ambient 35, rock 27, hip-hop 26, electronic 13, pop 13, folk 11, jazz 8, classical/world 7, experimental 4; PD/CC0/CC BY/CC BY-SA only). Metadata and SHA-256 are in `research/open/netlabels-extra-manifest.json`; audio stays local-only. These are direct lossless masters, not platform copies; they were used in the 259-track run below, but still need platform-like encoding augmentation. Together with the 115 Musopen clips they give 259 extra real recordings (up from 115).

### Follow-up: 259 extra real recordings and group-clean validation

The next run trained on the 144 netlabel clips plus the 115 Musopen clips: 259 extra real recordings, 286 training recordings and 1,033 training examples. Extra windows are capped by clip length (3 for 60 s Musopen clips, 1 for 30 s netlabel clips). Each extra clip still uses two direct ffmpeg pairs (128/128 plus 96/128 or 128/160). Open-initial training excluded the 4 open-validation groups, but an audit after the wider run found that 32 Musopen `Bach_GoldbergVariations` clips by Kimiko Ishizaka (a validation group) were still in the extra training set. The 259-track and wider validation numbers below therefore used a validation set that was not group-clean; the predeclared run after the capacity check fixes the split and retrains the baseline. RuleNetMulti used a local residual bound of ±0.25 (previously ±0.75), a teacher over six candidates without the real-song-tuned low-band one (frozen rule, `meta5`, `fc4000`, spectral average, strong AAC bias, strong Opus bias), teacher stride 16 and 7 epochs. Best epoch was 6 (validation loss −17.075; the validation set changed, so this is not directly comparable to the earlier −17.235).

| RuleNetMulti-net259 | Set | n | ΔSNR dB [95% CI] | ΔLSD dB [95% CI] | Both wins |
|---|---|---:|---|---|---:|
| Full | Controlled test | 15 | +0.417 [+0.208, +0.642] | −0.0098 [−0.0156, −0.0048] | 13/15 |
| Full | Open expansion | 26 | +1.442 [+0.779, +2.471] | −0.0347 [−0.0747, −0.0129] | 24/26 |
| Full | Open validation (group-clean) | 4 | +0.477 [+0.299, +0.669] | −0.0157 [−0.0269, −0.0055] | 4/4 |
| Full | Combined held-out clips | 41 | +1.067 [+0.611, +1.714] | −0.0256 [−0.0487, −0.0113] | 37/41 |
| Full | Combined without 3 known outliers | 38 | +0.679 [+0.467, +0.917] | −0.0149 [−0.0211, −0.0095] | 34/38 |
| Full | **Real full songs** | 6 | **+0.0155 [−0.179, +0.220]** | **+0.0052 [+0.0005, +0.0104]** | **1/6** |
| Global-only (post-hoc ablation) | Combined held-out clips | 41 | +0.923 [+0.508, +1.525] | −0.0223 [−0.0443, −0.0088] | 37/41 |
| Global-only (post-hoc ablation) | **Real full songs** | 6 | **+0.0174 [−0.117, +0.153]** | **+0.0047 [+0.0024, +0.0066]** | **1/6** |

The extra diverse tracks improved robustness on held-out clips: both-metric wins rose to 37/41 (34/38 without the three outliers), above the earlier multi run's 36/41 (33/38). Mean gains were smaller: +1.067 vs +1.214 dB SNR, and +0.679 vs +0.721 dB without the outliers. Open validation is group-clean and 4/4 both. Real songs still fail: +0.0155 dB mean SNR (CI includes zero) and +0.0052 dB mean EW-LSD worse (CI above zero), only 1/6 both, so no promotion. The model still shifts strongly on real songs (about +1.5 log weight in low bands and −1.2 in high bands). Disabling the local residual branch post-hoc kept held-out both wins at 37/41 and left real songs at +0.0174 / +0.0047 dB worse (1/6 both), so the real-song tone loss now comes mainly from the global curve, not only the local part. The remaining gap is the direct-encode training domain, not the amount of data.

**Post-hoc output shrink (exploratory, not promoted):** Multiplying the predicted log-ratio by 0.25 or 0.5 was tested after seeing the six real songs. It changes no model parameters. At 0.25 the model gave held-out clips +0.361 [+0.234, +0.531] / −0.0110 [−0.0193, −0.0058] (40/41 both; 37/38 without outliers), open validation +0.175 / −0.0071 (4/4 both), and real songs **+0.090 dB SNR [+0.013, +0.164] / −0.0027 dB EW-LSD [−0.0037, −0.0010] (5/6 both; worst −0.046 dB SNR / +0.0010 dB EW-LSD)**. At 0.5 real songs gave +0.116 [−0.012, +0.247] / −0.0026 [−0.0042, −0.0005] (5/6 both). This is the first both-metric real-song result, but the shrink factor was chosen after seeing those songs. Treat it as exploratory evidence that smaller deviations are safer on platform copies. It needs validation on independent real platform copies, or a shrink rule predeclared before a new test, before any promotion.

### Capacity check: wider RuleNetMulti (hidden 384)

To test whether the model needed more capacity, the same 259-track run was repeated with `--hidden 384`: the multi body width rose from 96 to 192 and parameter count from 31,431 to 69,735. All other settings and the seed were the same. Validation improved: best epoch 5, validation loss −17.112 vs −17.075. Evaluations used the same sets.

| RuleNetMulti-net259 wide (h384) | Set | n | ΔSNR dB [95% CI] | ΔLSD dB [95% CI] | Both wins |
|---|---|---:|---|---|---:|
| Full | Controlled test | 15 | +0.403 [+0.179, +0.635] | −0.0095 [−0.0156, −0.0039] | 13/15 |
| Full | Open expansion | 26 | +1.431 [+0.752, +2.509] | −0.0355 [−0.0769, −0.0130] | 25/26 |
| Full | Open validation (group-clean) | 4 | +0.493 [+0.303, +0.684] | −0.0175 [−0.0288, −0.0061] | 4/4 |
| Full | Combined held-out clips | 41 | +1.055 [+0.589, +1.726] | −0.0260 [−0.0500, −0.0112] | 38/41 |
| Full | Combined without 3 known outliers | 38 | +0.656 [+0.445, +0.895] | −0.0149 [−0.0214, −0.0094] | 35/38 |
| Full | **Real full songs** | 6 | **+0.004 [−0.174, +0.188]** | **+0.0054 [+0.0012, +0.0100]** | **1/6** |
| Global-only (post-hoc) | Combined held-out clips | 41 | +0.907 [+0.493, +1.513] | −0.0223 [−0.0442, −0.0089] | 37/41 |
| Global-only (post-hoc) | **Real full songs** | 6 | **+0.036 [−0.098, +0.166]** | **+0.0031 [+0.0007, +0.0054]** | **2/6** |
| 0.25× shrink (post-hoc) | Combined held-out clips | 41 | +0.356 [+0.226, +0.532] | −0.0113 [−0.0200, −0.0059] | 40/41 |
| 0.25× shrink (post-hoc) | Open validation (group-clean) | 4 | +0.176 [+0.124, +0.242] | −0.0076 [−0.0133, −0.0019] | 4/4 |
| 0.25× shrink (post-hoc) | **Real full songs** | 6 | **+0.079 [+0.008, +0.151]** | **−0.0025 [−0.0032, −0.0013]** | **5/6** |

The wider network is modestly better on validation and held-out both-metric wins (38/41 vs 37/41; 35/38 vs 34/38 without outliers). Its mean gain is slightly lower (+1.055 vs +1.067 dB SNR) and its worst controlled-test SNR regression is larger (−0.533 vs −0.325 dB). Real songs still fail full-model tone (+0.0054 dB EW-LSD worse, 1/6 both; worst −0.256 dB SNR / +0.0151 dB EW-LSD). Global-only helps tone less than the local weights hurt; the 0.25× shrink again gives 5/6 both on real songs (+0.079 / −0.0025 dB) and 40/41 held-out both, but that shrink remains exploratory because it was chosen after seeing the real songs in the earlier run. More capacity is not the main wall; the platform-copy domain gap is. No promotion.

### Corrected group-clean split and predeclared shrink/augmentation test

An independent review found that the earlier 259-track split leaked 32 Musopen `Bach_GoldbergVariations` clips by Kimiko Ishizaka (a validation group) into extra training, even though open-initial training excluded that group. The wider run's validation numbers (−17.112 vs −17.075) therefore used a validation set that was not fully group-clean. The split code now maps every extra clip to its manifest recording group, excludes every group in validation from every training source, raises an error on any overlap or missing provenance, and adds a larger validation set. The locked protocol is [`rulenet-predeclared-20261227.md`](rulenet-predeclared-20261227.md); it was committed as `279e64b` before training, with the eval-reference and count corrections in `027883a` and the cover-art `-vn` fix in `e7aecf7`.

Validation has 25 entries from 19 groups: 5 controlled dev tracks, the 4 open-initial validation tracks, and 16 extra validation tracks from 10 extra groups (2 Musopen albums with 8 clips total, plus one deterministic clip from each of 8 netlabel groups). All 50 held-out extra clips (32 Kimiko Ishizaka + 8 Musopen validation + 10 netlabel validation) are excluded from extra training. Remaining training entries: `base` 775 (40 controlled + 17 open-initial + 718 extra), `aug`/`aug_reg` 792 (40 + 34 + 718; two augmented open-initial pairs instead of one direct pair). Locked tests: controlled test 15, open expansion 26, real songs 6.

Three arms were trained on the fixed split with RuleNetMulti hidden 384, 7 epochs, seed 20261226, residual bound ±0.25, teacher without the low-band candidate, and 3 windows per Musopen clip. `base` used no augmentation, dropout 0.2, weight decay 2e-3, output L2 0.0015. `aug` used six encoder/platform recipes (native AAC and libfdk_aac at 96–160k, 44.1/48 kHz, cutoffs 15/16 kHz; Opus 96–160k with VBR on/constrained/off and audio/VoIP; copy gain offsets 0.93–1.07) on open-license training clips only, deterministic recipe assignment, same regularization. `aug_reg` added dropout 0.3, weight decay 1e-2 and output L2 0.2. Validation selection used only `val_all` and the predeclared metric-loss change `-ΔSNR + 25·ΔLSD` over scales 1.0, 0.75, 0.5, 0.35, 0.25; lower is better.

| Arm | Dropout | Weight decay | Output L2 | Best val loss (scale 1.0, 25 entries) | Val ΔSNR / ΔLSD at scale 1.0 | Val both wins | Selected scale | Val metric-loss change |
|---|---:|---:|---:|---:|---|---:|---:|---:|
| `base` (clean, no aug) | 0.2 | 2e-3 | 0.0015 | −20.1902 (epoch 3) | +0.770 / −0.0121 | 20/25 | **1.0** | **−1.0735** |
| `aug` | 0.2 | 2e-3 | 0.0015 | −20.0701 (epoch 6) | +0.772 / −0.0083 | 14/25 | 1.0 | −0.9789 |
| `aug_reg` | 0.3 | 1e-2 | 0.2 | −20.0667 (epoch 4) | +0.772 / −0.0073 | 15/25 | 1.0 | −0.9544 |

The validation grid chose `base` at scale 1.0 (no shrink): shrinking reduced validation quality for every arm (base scores: 0.75× −0.913, 0.5× −0.682, 0.35× −0.506, 0.25× −0.376). Augmentation and stronger regularization did not help validation; both had slightly higher mean SNR on validation but fewer both-metric wins and much worse worst-track regressions (`aug` worst −0.858 dB SNR / +0.0337 dB EW-LSD; `aug_reg` −0.924 / +0.0365; `base` −0.212 / +0.0110).

With the selection frozen, the single locked test evaluation gave:

| Selected predeclared candidate (`pre_base`, scale 1.0) | Set | n | ΔSNR dB [95% CI] | ΔLSD dB [95% CI] | Both wins | Worst ΔSNR / ΔLSD |
|---|---|---:|---|---|---:|---|
| Full | Controlled test | 15 | +0.421 [+0.219, +0.643] | −0.0102 [−0.0160, −0.0053] | 13/15 | −0.310 / +0.0050 |
| Full | Open expansion | 26 | +1.437 [+0.742, +2.504] | −0.0349 [−0.0766, −0.0126] | 22/26 | −0.041 / +0.0034 |
| Full | Combined held-out clips | 41 | +1.065 [+0.591, +1.739] | −0.0259 [−0.0500, −0.0112] | 35/41 | −0.310 / +0.0050 |
| Full | Combined without 3 known outliers | 38 | +0.658 [+0.448, +0.894] | −0.0148 [−0.0212, −0.0094] | 32/38 | −0.310 / +0.0050 |
| Full | **Real full songs** | 6 | **+0.051 [−0.146, +0.273]** | **+0.0035 [−0.0008, +0.0079] (worse)** | **1/6** | **−0.211 / +0.0122** |

The clean retrain has fewer training entries (775 vs 1,033), so its held-out wins are lower than the leaked-split runs (35/41 vs 37–38/41; 32/38 vs 34–35/38). The predeclared selection did not choose a shrink, and the selected candidate still loses tone on the six real songs (+0.0035 dB EW-LSD, 1/6 both; LSD CI includes zero). It is not promoted. The six real songs were already inspected in earlier rounds, so this is an external check, not independent confirmation.

Subagent reviews added two concrete next directions: (1) real-songs feature shifts are large (standardized `clip_a` mean −0.06 on open expansion vs +2.90 on real songs; top-band AAC/Opus log-energy ratio +0.30 vs −3.57 SD), and the model predicts a nearly fixed global curve on all six real songs; (2) the teacher targets large ±2.5 log-ratios that the bounded local branch cannot reach and scores candidates with a different objective. Future work should predeclare loudness/limiting/clipping augmentation, a copy-only selector over a small safe fusion ladder, winsorized inputs, and a teacher aligned to `-SNR + 25·LSD`; it must be validated on new platform copies, not the same six songs.

### Follow-up: reference-free codec-damage map diagnostic (exploratory)

The next diagnostic asked whether copy-only codec features can estimate a time-band damage map and drive local AAC/Opus weights. The full report is [`codec-damage-map.md`](codec-damage-map.md); results are in [`codec-damage-map-results.json`](codec-damage-map-results.json). It used the 50 open-license clips (20 s, 29 recording groups; direct ffmpeg AAC 128k + libopus 128k; reference only for truth) in 0.5 s blocks x 32 bands (46,125 active cells). Current local features (7) were compared with 31 new features from decoded spectra and packets in group-held-out ridge models. Adding the 31 features raised R² for `delta_snr` (AAC minus Opus SNR) from 0.083 to 0.283 (sign AUC 0.619 to 0.744) and for `delta_lev` from 0.057 to 0.267 (AUC 0.574 to 0.603), and raised per-copy SNR-damage R² from 0.744 to 0.804 (AAC) and 0.767 to 0.827 (Opus); packet metadata alone was weak. All 50 Opus files were constant CELT fullband 20 ms stereo.

A predicted combined damage map set local weight ratio `r = clip(-k*d, +-cap)` and was scored against the frozen rule (`r = 0`; 26.558 dB SNR / 0.2939 dB EW-LSD on these clips). The best balanced variant (k=0.5, cap=0.75) gave +0.211 dB SNR [+0.101, +0.382] / -0.0109 dB EW-LSD [-0.0206, -0.0053], 43/50 both wins, worst -0.880 dB SNR / +0.0070 dB EW-LSD. A ridge model trained to predict the oracle local weight had a higher mean (+0.712 / -0.0183 dB) but a heavy outlier tail (median +0.248; worst -5.513 dB; 34/50 both wins). The reference-informed per-cell 7-value weight oracle reached +2.146 dB SNR [+1.455, +3.302] / -0.0603 dB EW-LSD [-0.1209, -0.0296], 50/50 both wins. Local time-band headroom is large on these direct encodes, but the blind map captures only a small part of it. The level target's sign AUC is weak and packet metadata adds little. All 50 open clips were used for feature choices and scoring; there is no fresh platform-copy or real-song check in this diagnostic. No promotion; `rule-v1` stays in production.

## Decision

Production stays on the frozen rule (`presets/rule-v1.json`). The promotion rule is unchanged: a candidate must beat the frozen rule on held-out data on both SNR and EW-LSD, with no bad per-song regressions. None of these models meets it on the real songs with a predeclared setting. Tripling the examples did not close the gap. RuleNetMulti with local weights raised the held-out mean, and the 259-track run with 144 more open-license recordings raised held-out both-metric wins to 37/41 (34/38 without outliers) with a group-clean split; real songs stayed worse on tone (+0.0052 dB EW-LSD, 1/6 both). Post-hoc shrinking the predicted log-ratio to 0.25 gave +0.090 dB SNR / −0.0027 dB EW-LSD on the six real songs (5/6 both; both CIs exclude zero) and 40/41 both on held-out clips, but that shrink was chosen after seeing the real songs and is exploratory only. A wider network (hidden 384, 69,735 parameters vs 31,431) improved validation (−17.112 vs −17.075) and held-out both-metric wins (38/41; 35/38 without outliers) but still lost real-song tone full-model (+0.0054 dB EW-LSD, 1/6 both); under the same post-hoc 0.25× shrink it gave 5/6 both on real songs (+0.079 / −0.0025 dB). More capacity is not the wall. An audit then found the earlier split leaked 32 Kimiko Ishizaka Bach Goldberg clips into extra training. The corrected group-clean split and predeclared selection (base vs encoder/platform augmentation vs stronger output regularization, shrink grid on validation only) selected `base` at scale 1.0; the locked evaluation gave +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both; 32/38 without outliers) and +0.051 dB SNR / +0.0035 dB EW-LSD worse on real songs (1/6 both; LSD CI includes zero). Augmentation and regularization both had worse validation scores and worse per-track regressions. No model is promoted. Next steps: get true platform copies of open-license recordings (not only direct ffmpeg encodes), predeclare loudness/clipping augmentation and an aligned teacher or safe-ladder selector, and validate on independent real copies. No promotion until a real-song test wins both metrics.

The codec-damage map diagnostic (above) confirmed large local time-band oracle headroom on direct 128k open clips (+2.15 dB SNR / -0.060 dB EW-LSD; 50/50 both) and a small group-held-out blind map gain (+0.21 dB / -0.011 dB; 43/50 both; worst -0.88 dB), but it is exploratory only and uses the already-inspected 50 open clips. No model is promoted.

## Reproduce

Requirements: Python 3.12, numpy, PyTorch, ffmpeg. Checkpoints and audio stay local.

```bash
cd research/models/rulenet
# Extra Musopen clips are local-only; provenance is in research/open/musopen-training-manifest.json
python train_rulenet.py --out /path/to/checkpoints \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --extra-lossless-dir /path/to/extra-lossless-clips --extra-cache /path/to/extra-encoded-cache \
  --arch mlp --hidden 192 --noise 0.03 --epochs 16 --alpha 25 --tag large_joint
python train_rulenet.py ... --arch basis --hidden 192 --noise 0.03 --epochs 14 --alpha 25 --tag large_basis
python train_rulenet.py ... --arch conv --hidden 192 --noise 0.03 --epochs 14 --alpha 25 --tag large_conv
# Three non-overlapping 20 s windows per extra clip = 750 examples; best epoch 4 of 12
python train_rulenet.py ... --arch basis --extra-windows 3 --epochs 12 --alpha 25 --tag more_basis
# Multi-level fusion: local band weights, mode gate, trust gate and local teacher; best epoch 6 of 10
python train_rulenet.py ... --arch multi --extra-windows 3 --epochs 10 --alpha 25 --teacher-weight 0.2 --teacher-stride 8 --tag multi_750
# 259 extra recordings (Musopen + netlabel), group-clean validation, residual ±0.25, six teacher candidates; best epoch 6 of 7
python train_rulenet.py ... --arch multi --extra-windows 3 --epochs 7 --alpha 25 --teacher-weight 0.2 --teacher-stride 16 --residual-amp 0.25 --teacher-no-lowband --tag multi_net259
# Wider body (hidden 384, 69,735 params); best epoch 5 of 7
python train_rulenet.py ... --arch multi --hidden 384 --extra-windows 3 --epochs 7 --alpha 25 --teacher-weight 0.2 --teacher-stride 16 --residual-amp 0.25 --teacher-no-lowband --tag multi_net259_h384
python eval_rulenet.py --model /path/to/checkpoints/rulenet_large_basis.pt \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --sets ctrl_test,open_expansion,open_val,real --out /path/to/eval.json
```

The original 30-track run is preserved in `research/experiments/rulenet.md` and results JSON; the current training script extends that code with 20 s context features, extra lossless clips, feature noise, and the `--arch` choices. Encoded extra clips are cached locally and never tracked.

## Files

- `research/models/rulenet/train_rulenet.py`: feature extraction, RuleNet MLP/basis/conv models, training loop, checkpoint saving.
- `research/models/rulenet/eval_rulenet.py`: held-out evaluation summaries, bootstrap intervals, per-track rows.
- `research/models/rulenet/README.md`: usage and summary.
- `research/open/musopen-training-manifest.json`: 115 Musopen training files, source URLs, clip hashes and exclusions.
- `research/open/netlabels-extra-manifest.json`: metadata and hashes for 144 open-license netlabel tracks used in the 259-track run (audio local-only).
- `research/experiments/codec-damage-map.md`, `codec-damage-map-results.json`: exploratory codec-damage map diagnostic and results (no audio, residuals or weights).
- `research/experiments/rulenet-timevarying-predeclared-20261228.md`: locked protocol for the next time-varying weight candidate and untouched test requirements (no training started).
- `research/experiments/rulenet-large-results.json`: summaries, rows and real-song diagnostics (no weights or audio), plus the `more_training_examples_followup` block for the 750-example run and the `multi_level_fusion_followup` block for RuleNetMulti.
