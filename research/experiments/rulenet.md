# RuleNet: training a per-track rule-set model with metric feedback

Date: 2026-12-26. Code: [`research/models/rulenet/`](../models/rulenet/README.md). Data summaries: [`rulenet-results.json`](rulenet-results.json).

## Question

Can a learned model take two lossy copies (AAC and Opus), predict a rule set for that track from copy-only information, and improve the blend without generating or inventing any audio content? The user also asked for metric feedback during training and for an alignment-aware model later.

## Method

RuleNet predicts 32 log AAC/Opus weight ratios, one per log-spaced band from 20 Hz to 20 kHz. The weights are used by the existing spectral-weighted fusion formula. Every output sample is a weighted combination of the two input copies. The predictor has no reference audio, track ID, or sample-generation path at inference.

- Input (247 copy-only features): per-band log energy for AAC and Opus, energy ratio, complex coherence, magnitude coherence, phase agreement, time variation of the ratio, and global level, crest factor, clipping, copy correlation, stereo width, spectral centroid/flatness, bandwidth and band-energy entropy.
- Model: MLP 247 -> 128 -> 128 -> 32 with GELU and dropout 0.2. The final log-ratio starts at zero, so the initial output is the frozen equal-weight rule. Weak L2 and band-smoothness terms keep predictions near a stable curve.
- Training loss: `mean(-SNR_dB + alpha * LSD_dB)` computed on differentiable fused spectra against the reference STFT, with `alpha = 25` for the joint model. The SNR-only ablation uses `alpha = 0`. This gives direct metric feedback rather than a target weight label.
- Training data: 10 controlled-dev tracks at four AAC/Opus bitrate pairs (128/128, 96/128, 128/96, 160/160) plus 20 open-initial tracks at 128/128. Random 6 s crops each epoch.
- Validation: 5 controlled-dev tracks and 4 open-initial tracks, used only for early stopping. Best epoch was 15 for both models.
- Held-out tests (never trained or selected): controlled test 15, open expansion 26, and the six full real platform songs. None of the test or real data was used for fitting, feature scaling, or checkpoint choice.

## Results

Deltas compare RuleNet with the frozen spectral-weighted rule on the same audio. Positive ΔSNR and negative ΔLSD are better.

| Model | Set | n | ΔSNR dB [95% track CI] | ΔLSD dB [95% track CI] | Both wins | Median ΔSNR / ΔLSD |
|---|---|---:|---|---|---:|---|
| Joint SNR+tone | Controlled test | 15 | +0.392 [+0.162, +0.629] | −0.0080 [−0.0143, −0.0023] | 12/15 | +0.314 / −0.0061 |
| Joint SNR+tone | Open expansion | 26 | +1.646 [+0.654, +3.154] | −0.0337 [−0.0806, −0.0055] | 22/26 | +0.632 / −0.0120 |
| Joint SNR+tone | Open initial, not trained (val) | 4 | +0.697 [−0.448, +2.104] | −0.0078 [−0.0404, +0.0271] | 2/4 | +0.435 / −0.0199 |
| Joint SNR+tone | Combined held-out clips | 41 | +1.187 [+0.530, +2.116] | −0.0243 [−0.0545, −0.0068] | 34/41 | +0.513 / −0.0095 |
| Joint SNR+tone | **Real full songs** | 6 | **−0.954 [−1.333, −0.565]** | **+0.0618 [+0.0334, +0.0943]** | **0/6** | −1.034 / +0.0501 |
| SNR-only | Controlled test | 15 | +0.447 [+0.200, +0.694] | −0.0079 [−0.0143, −0.0023] | 11/15 | +0.381 / −0.0058 |
| SNR-only | Open expansion | 26 | +1.831 [+0.825, +3.306] | −0.0333 [−0.0798, −0.0042] | 21/26 | +0.670 / −0.0105 |
| SNR-only | **Real full songs** | 6 | **−0.709 [−1.043, −0.408]** | **+0.0520 [+0.0265, +0.0808]** | **0/6** | −0.599 / +0.0382 |

Open-expansion recording-group CIs (22 groups) for the joint model were ΔSNR [+0.627, +3.173] dB and ΔLSD [−0.0855, −0.0059] dB. On controlled test the joint model had 2 SNR losses and 2 tone losses; its worst track lost 0.655 dB SNR / +0.0149 dB LSD. On open expansion it had 2 SNR losses and 4 tone losses; worst was −0.266 dB SNR / +0.0507 dB LSD.

The large open-expansion mean gain is outlier-driven. The three tracks with huge gains (Circulatory System +15.6 dB, Lezet +7.9 dB, Yukiga Futte +4.8 dB) are the known tracks where the Opus copy is much weaker than the best copy. The open-expansion median gain is +0.632 dB SNR / −0.0120 dB EW-LSD. The controlled-test gains are more ordinary and consistent with the earlier fixed-curve and phase-model prototypes.

## Real-song failure and diagnostics

On the six full fmt140/fmt251 songs the model lost on both metrics on every song. Its mean SNR fell from 20.295 to 19.341 dB and mean EW-LSD rose from 0.5645 to 0.6263 dB. On real songs the predicted band log-ratios saturate at the ±3 limit: the model asks for much more AAC weight at low frequencies and much more Opus weight at high frequencies. The equal-weight frozen rule remains better on platform copies.

Post-hoc diagnostics on the real songs (not used for training or selection):

| Real-song variant | ΔSNR dB | ΔLSD dB | Both wins |
|---|---:|---:|---:|
| Full-song averaged features, scale 1.0 (main result) | −0.954 | +0.0618 | 0/6 |
| Predict per 20 s chunk and average log-ratio | −0.807 | +0.0528 | 0/6 |
| Use first 20 s features only, apply to full song | −0.406 | +0.0349 | 1/6 |
| Shrink log-ratio by 0.5 | −0.435 | +0.0278 | 0/6 |
| Shrink log-ratio by 0.25 | −0.055 | +0.0050 | 0/6 |
| Clip log-ratio to ±1 | −0.252 | +0.0167 | 0/6 |

This is a domain-shift failure, not a feature-averaging bug. Training on direct 128k encodings and controlled bitrate pairs does not transfer to platform copies. A safety gate or more platform-like training data is required before this model could be useful outside the proxy sets. The model output was not promoted; `presets/rule-v1.json` is unchanged.

## Metric feedback observation

The SNR-only model performed nearly as well as the joint SNR+tone model on held-out clips. The tone term slightly reduced the worst tone losses and raised controlled-test both-metric wins from 11/15 to 12/15, but it did not improve mean tone error or prevent the real-song failure. With only 30 training tracks, metric feedback at this level is not enough to fix the domain gap.

## Next steps

1. Collect more real platform-copy songs from several platforms and encoders (not only 128k direct encodes), with locked train/dev/test splits. Do not train on the six external songs until a new independent external set exists.
2. Add augmentation that matches platform copy behavior: encoder differences, sample rates, bitrate pairs, clipping/limiting, stereo settings and longer track contexts.
3. Test an abstention or trust-region head that falls back to the frozen rule when features detect an out-of-distribution copy pair. The earlier quality-gate agent found feature-only gates unstable with current data, so this needs more data first.
4. If a rule-set model passes real platform held-out tests, try a frame-level direct weight model next. It must keep the same constraint: every output STFT bin is a bounded combination of the two input copies, with loss on SNR, tone error, per-band errors and later ViSQOL/listening checks. Alignment parameters should be predicted only from copy consistency.
5. Keep weights, real audio and residuals out of git; results JSON contains only metrics and per-track rows.

## Files

- `research/models/rulenet/train_rulenet.py`: model, features, training with metric loss.
- `research/models/rulenet/eval_rulenet.py`: evaluation and summaries.
- `research/models/rulenet/audio_eval.py`: project-style alignment, fusion, SNR and EW-LSD helpers.
- `research/experiments/rulenet-results.json`: tracked summaries, rows and real-song diagnostics.
