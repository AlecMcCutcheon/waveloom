# RuleNet: trained per-track rule-set models

RuleNet is a small PyTorch family that receives only features from two lossy copies (AAC and Opus) and outputs 32 frequency-band AAC/Opus weights for spectral-weighted fusion. Every output sample is a weighted combination of the two input copies. The models never generate new audio content, and inference does not use the reference or a track ID.

Reports: [`research/experiments/rulenet.md`](../../experiments/rulenet.md) (first 30-track run) and [`research/experiments/rulenet-large.md`](../../experiments/rulenet-large.md) (larger-data run and alternative models). Results data: [`rulenet-results.json`](../../experiments/rulenet-results.json), [`rulenet-large-results.json`](../../experiments/rulenet-large-results.json). Training-data provenance: [`research/open/musopen-training-manifest.json`](../../open/musopen-training-manifest.json).

## Result

The joint objective is the training loss `mean(-SNR_dB + 25 * LSD_dB)`; the SNR-only ablation uses `alpha = 0`.

| Model | Controlled test 15 (held out) | Open expansion 26 (held out) | Combined held-out clips 41 | Real full songs 6 (external) |
|---|---|---|---|---|
| Frozen rule baseline | 25.268 dB SNR / 0.2957 dB EW-LSD | 25.642 / 0.3050 | — | 20.295 / 0.5645 |
| First RuleNet joint (30 training tracks) | +0.392 dB / −0.0080 dB, 12/15 both | +1.646 / −0.0337, 22/26 | +1.187 / −0.0243, 34/41 | −0.954 / +0.0618, 0/6 |
| RuleNet-Large (MLP, 163 tracks, 290 examples) | +0.422 [+0.170, +0.664] / −0.0059 [−0.0140, +0.0038], 12/15 | +1.856 [+0.789, +3.356] / −0.0385 [−0.0840, −0.0138], 23/26 | +1.332 [+0.632, +2.301] / −0.0266 [−0.0533, −0.0098], 35/41 | **−0.520 [−0.901, −0.135] / +0.0484 [+0.0173, +0.0842], 0/6** |
| RuleNet-Basis (bounded smooth mixture) | +0.303 [+0.108, +0.489] / −0.0072 [−0.0126, −0.0024], 12/15 | +1.115 [+0.491, +2.098] / −0.0291 [−0.0648, −0.0097], 23/26 | +0.818 [+0.392, +1.411] / −0.0211 [−0.0423, −0.0082], 35/41 | **+0.036 [−0.078, +0.153] / +0.0024 [−0.0014, +0.0057], 2/6** |
| RuleNet-Basis, 3 windows (750 examples, 12 epochs) | +0.291 [+0.105, +0.473] / −0.0067 [−0.0118, −0.0019], 13/15 | +1.147 [+0.519, +2.159] / −0.0282 [−0.0642, −0.0087], 21/26 | +0.834 [+0.403, +1.438] / −0.0204 [−0.0421, −0.0073], 34/41 | **−0.208 [−0.421, −0.016] / +0.0055 [−0.0008, +0.0113], 1/6** |
| RuleNetMulti, 3 windows (750 examples, 10 epochs, local weights + mode/trust gates + teacher) | +0.433 [+0.235, +0.649] / −0.0120 [−0.0180, −0.0066], 12/15 | +1.665 [+0.873, +2.947] / −0.0397 [−0.0857, −0.0149], 24/26 | +1.214 [+0.670, +2.019] / −0.0296 [−0.0562, −0.0133], 36/41 | **+0.001 [−0.141, +0.144] / +0.0029 [−0.0003, +0.0062], 2/6** |
| RuleNetMulti-net259 (259 extra recordings, 1,033 examples, 7 epochs, residual ±0.25, 6 teacher candidates) | +0.417 [+0.208, +0.642] / −0.0098 [−0.0156, −0.0048], 13/15 | +1.442 [+0.779, +2.471] / −0.0347 [−0.0747, −0.0129], 24/26 | +1.067 [+0.611, +1.714] / −0.0256 [−0.0487, −0.0113], 37/41 (34/38 without outliers) | **+0.016 [−0.179, +0.220] / +0.0052 [+0.0005, +0.0104], 1/6** |
| RuleNetMulti-net259 wide (hidden 384, 69,735 params, 7 epochs) | +0.403 [+0.179, +0.635] / −0.0095 [−0.0156, −0.0039], 13/15 | +1.431 [+0.752, +2.509] / −0.0355 [−0.0769, −0.0130], 25/26 | +1.055 [+0.589, +1.726] / −0.0260 [−0.0500, −0.0112], 38/41 (35/38 without outliers) | **+0.004 [−0.174, +0.188] / +0.0054 [+0.0012, +0.0100], 1/6** |
| RuleNet-Conv (per-band convolution) | +0.150 [−0.040, +0.356] / −0.0046 [−0.0099, +0.0001], 9/15 | +1.172 [+0.295, +2.584] / −0.0295 [−0.0743, −0.0046], 15/26 | +0.798 [+0.212, +1.674] / −0.0204 [−0.0469, −0.0043], 24/41 | **−0.379 [−0.905, +0.114] / +0.0550 [+0.0137, +0.1063], 0/6** |

Deltas compare each model with the frozen rule on the same audio. Positive ΔSNR and negative ΔEW-LSD are better; CIs are 95% track-level bootstraps.

The first run improved held-out 128k clips but failed on all six real songs. The larger-data follow-up added 115 public-domain Musopen clips (first 60 s; 30 tracks by Musopen Symphony/Musopen String Quartet excluded to keep held-out open-corpus groups out of training), giving 290 training examples from 163 tracks. RuleNet-Large improved the combined held-out clip mean and cut the real-song loss in half but still lost on every real song. RuleNet-Basis, a low-capacity model whose output is a bounded (±1.5) softmax mixture of 10 smooth band curves and their negatives, was the best candidate before the multi-level test: both metrics are confirmed on controlled test, it wins both on 35/41 held-out clips, and its real-song change is near zero. It does **not** beat the frozen rule on real songs, so **production stays on `presets/rule-v1.json`**. RuleNet-Conv was weaker. A follow-up tripled the examples by cutting each Musopen clip into three non-overlapping 20 s windows (750 examples, `--extra-windows 3`); validation loss improved slightly (−16.99 vs −16.80) but held-out clips stayed flat and real songs became slightly worse (−0.208 dB SNR, 1/6 both). Training longer on 290 examples did not help either (validation loss was flat after the best epoch in all runs). More of the same data does not close the domain gap. UnCodec's repo/history/Hugging Face has no training-track archive or list (only one example WAV, checkpoints and a local-folder dataset script); the larger run uses Musopen public-domain audio instead.

RuleNetMulti then added controls over the fusion process: half-second local residual band weights, a per-band/block gate between spectral-weighted and spectral-average magnitudes, a global trust gate, and a reference-guided local fusion teacher on training batches only. It raised combined held-out clips to +1.214 dB SNR / −0.0296 dB EW-LSD (36/41 both; open expansion 26/26 SNR wins), partly driven by three known outlier tracks: without them the mean is +0.721 / −0.0172 dB (33/38 both). It stayed near-neutral on real songs (+0.001 dB SNR / +0.0029 dB EW-LSD worse, 2/6 both; both CIs include zero) and reached best validation loss at epoch 6 of 10 (−17.235). The blend-mode gate and trust gate barely moved (mean mode 0.007–0.034; gate about 0.99).

An independent audit and post-hoc diagnostics found three corrections. Open validation was track-held-out only: one Kimiko Ishizaka validation track shared its group with three training tracks (the 41-clip test is group-clean; `build_data` now excludes whole validation groups). Teacher "only" candidates reach about 92.4% weight due to the ±2.5 clamp, not 100%, and the low-band candidate uses the 1 kHz cutoff from the earlier real-song sweep (design-level influence only). Disabling the half-second local part on the saved model kept held-out clips at +0.863 dB / −0.0220 dB (36/41) and changed real songs by +0.075 dB SNR / −0.0014 dB EW-LSD (5/6 both; CIs include zero); local weights caused the real-song tone harm. A reference-informed oracle on real songs showed only modest headroom from finer time/frequency control (±0.5 s to 0.1 s adds ~0.11 dB SNR; per-bin and complex phase hurt tone). The trust gate is a learned gate, not a hard "never worse than rule" clamp. It does not beat the frozen rule on real songs and is not promoted.

The next run, RuleNetMulti-net259, trained on 259 extra real recordings: the 115 Musopen clips plus 144 open-license netlabel tracks (30 s FLAC, 121 creators, mixed genres; metadata in `research/open/netlabels-extra-manifest.json`, audio local-only). That gave 1,033 training examples from 286 tracks with a group-clean validation split, local residual bound ±0.25, six teacher candidates (low-band 1 kHz candidate removed), teacher stride 16 and 7 epochs (best epoch 6, validation −17.075). It raised held-out combined wins to 37/41 (34/38 without three known outliers; mean +1.067 dB SNR / −0.0256 dB EW-LSD) and open validation was 4/4 both (group-clean), but mean gain was lower than the earlier 750-example multi run and real songs still lost tone (+0.016 dB SNR / +0.0052 dB EW-LSD worse, 1/6 both). A post-hoc global-only ablation kept 37/41 held-out wins and stayed 1/6 both on real songs, so the remaining real-song harm is now mainly in the global curve.

Post-hoc output shrink (exploratory; chosen after seeing the real songs) multiplied the predicted log-ratio by 0.25. It gave held-out clips +0.361 dB SNR / −0.0110 dB EW-LSD (40/41 both; 37/38 without outliers), open validation +0.175 / −0.0071 (4/4), and real songs **+0.090 dB SNR [+0.013, +0.164] / −0.0027 dB EW-LSD [−0.0037, −0.0010], 5/6 both** (worst −0.046 dB SNR / +0.0010 dB EW-LSD). At 0.5, real songs gave +0.116 [−0.012, +0.247] / −0.0026 [−0.0042, −0.0005], 5/6 both. This is the first both-metric real-song signal, but it is not a predeclared candidate and is not promoted; it needs independent real platform copies or a predeclared shrink rule before a promotion test.

To test capacity, the same 259-track run was repeated with `--hidden 384` (multi body width 192 instead of 96; 69,735 parameters instead of 31,431; same seed and settings). Validation improved: best epoch 5, validation loss −17.112 vs −17.075. Held-out clips: controlled test +0.403 / −0.0095 (13/15), open expansion +1.431 / −0.0355 (25/26), open validation +0.493 / −0.0175 (4/4), combined 41 clips +1.055 dB SNR / −0.0260 dB EW-LSD (38/41 both; 35/38 without three outliers). Real songs full model still lost tone: +0.004 dB SNR / +0.0054 dB EW-LSD worse (1/6 both). Global-only gave 2/6 both on real songs. The same post-hoc 0.25× shrink gave held-out clips +0.356 / −0.0113 dB (40/41 both; 37/38 without outliers) and real songs +0.079 dB SNR [+0.008, +0.151] / −0.0025 dB EW-LSD [−0.0032, −0.0013], 5/6 both. More capacity helped validation and held-out consistency, but did not close the real-song gap; the shrink is still exploratory. Not promoted.

## Data and leakage controls

- First run: 10 controlled-dev tracks at four AAC/Opus bitrate pairs plus 20 open-initial tracks at 128/128; random 6 s crops. Validation: 5 controlled-dev + 4 open-initial tracks.
- Larger run: 10 controlled-dev tracks × 4 pairs (40), 20 open-initial tracks × 128/128 (20), and 115 Musopen public-domain tracks × 2 pairs each (230: 128/128 always; 96/128 on even indices, 128/160 on odd indices). Each example keeps one random 20 s feature context and uses a random 6 s loss crop per epoch; feature noise std 0.03. Validation is the same 9 tracks and is used only for early stopping/checkpoint selection. Audit note: open validation was track-held-out only (one recording-group overlap with open training); the code now excludes all validation groups from open training, and extra windows are capped by clip length.
- Follow-up: the 115 Musopen tracks are cut into three non-overlapping 20 s windows each, with the same pair mix, giving 750 training examples (+690) from the same 163 tracks. Validation and tests are unchanged.
- 259-track run: 115 Musopen clips (3 windows each) plus 144 netlabel clips (1 window each; windows capped by clip length), two direct pairs per clip, 1,033 training examples from 286 tracks. Validation is group-clean: whole recording groups of the 4 open validation tracks are excluded from training. The low-band teacher candidate is omitted; local residual bound is ±0.25.
- Untouched tests: controlled test 15, open expansion 26, and the six full real songs. No test or real data was used for fitting, feature scaling, or selection. The low-band teacher candidate reuses a 1 kHz cutoff chosen in the earlier real-song sweep, so it is a design-level influence from the six songs, not fitting or selection.
- Features (247): per-band log energies for AAC and Opus, energy ratio, complex coherence, magnitude coherence, phase agreement, time variation, plus global level, crest, clipping, copy correlation, stereo width, spectral flatness/centroid, bandwidth and entropy. All come from the copies only.
- Models: `RuleNet` MLP (247 -> hidden -> hidden -> 32; GELU, dropout 0.2; output zero-initialised, clamped to ±3 by `3*tanh`); `RuleNetBasis` (247 -> 96 -> 48 -> 10 softmax over 10 smooth basis curves, amplitude 1.5); `RuleNetConv` (7 per-band channels over 32 bands, two 1D convolutions of 48 channels/kernel 3, global projection, 1x1 output); `RuleNetMulti` (global basis curve + 2D local convolution over 7 per-band features × 32 bands × 0.5 s blocks, ±0.75 residual, spectral-weighted/spectral-average mode gate, trust gate, and a reference-guided local fusion-teacher loss during training only).
- Teacher candidates for `RuleNetMulti`: frozen rule, `meta5`, `fc4000`, equal-weight spectral average, strong AAC bias, strong Opus bias and (except in the 259-track run) low-band strong AAC bias with the rule above. The "only" candidates reach about 92.4% weight at the ±2.5 clamp, not true single-copy selection; the low-band one uses the earlier 1 kHz cutoff. The teacher uses the training reference; validation and inference use copy-only features.
- No audio, references, weights, or local paths are tracked. Checkpoints are written only to a directory you choose and are ignored by git. Musopen training clips are local-only; their URLs, clip SHA-256 and group exclusions are in `research/open/musopen-training-manifest.json`. The 144 open-license netlabel tracks used in the 259-track run are listed with metadata and hashes in `research/open/netlabels-extra-manifest.json`; audio is local-only.

## Reproduce

Requirements: Python 3.12, `numpy`, PyTorch, `ffmpeg`. The original run used CPU-only PyTorch 2.16.0+cpu. The current script defaults are the larger-data settings (20 s context, hidden 192); the original 30-track run code is preserved at commit `a5f9c41`.

```bash
cd research/models/rulenet
python -m pip install numpy torch
# OPEN_RAW: local folder with the 50 open-corpus FLACs listed in research/open/open-corpus.json
# OPEN_CACHE: local folder for optional encoded open clips; clips are created if absent
# EXTRA_RAW: local folder with extra lossless clips (e.g. the 115 Musopen clips in the provenance manifest)
# EXTRA_CACHE: local cache for encoded extra clips
python train_rulenet.py --out /path/to/checkpoints \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --extra-lossless-dir /path/to/extra-lossless-clips --extra-cache /path/to/extra-encoded-cache \
  --arch mlp --hidden 192 --noise 0.03 --epochs 16 --alpha 25 --tag large_joint
python train_rulenet.py ... --arch basis --epochs 14 --tag large_basis
python train_rulenet.py ... --arch conv --epochs 14 --tag large_conv
# Three non-overlapping 20 s windows per extra clip = 750 examples; best epoch 4 of 12
python train_rulenet.py ... --arch basis --extra-windows 3 --epochs 12 --tag more_basis
# Multi-level fusion controls and local teacher; best epoch 6 of 10
python train_rulenet.py ... --arch multi --extra-windows 3 --epochs 10 --alpha 25 --teacher-weight 0.2 --teacher-stride 8 --tag multi_750
# 259 extra recordings, group-clean split, residual ±0.25, six teacher candidates; best epoch 6 of 7
python train_rulenet.py ... --arch multi --extra-windows 3 --epochs 7 --alpha 25 --teacher-weight 0.2 --teacher-stride 16 --residual-amp 0.25 --teacher-no-lowband --tag multi_net259
# Wider body (hidden 384); best epoch 5 of 7
python train_rulenet.py ... --arch multi --hidden 384 --extra-windows 3 --epochs 7 --alpha 25 --teacher-weight 0.2 --teacher-stride 16 --residual-amp 0.25 --teacher-no-lowband --tag multi_net259_h384
# Post-hoc evaluation options: --global-only disables local residuals; --r-scale 0.25 shrinks log-ratios
# Without --extra-lossless-dir the script trains on the original 30 tracks only.
python eval_rulenet.py --model /path/to/checkpoints/rulenet_large_basis.pt \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --sets ctrl_test,open_expansion,open_val,real --out /path/to/eval.json
```

Controlled data is read from `experiments/validation/dataset/musdb_cc30/`. Real songs are read from `experiments/real/` if present locally. Both stay untracked (audio is ignored by git).

## Files

- `train_rulenet.py`: feature extraction, RuleNet MLP/basis/conv/multi models, local fusion teacher, 20 s context sampling, training loop, checkpoint saving.
- `eval_rulenet.py`: held-out evaluation summaries, bootstrap intervals and rows.
- `audio_eval.py`: alignment, spectral-weighted, spectral-average and time-varying mode fusion, SNR and EW-LSD evaluation helpers matching the project metrics.
- `research/experiments/rulenet.md`, `rulenet-results.json`: first 30-track report and results.
- `research/experiments/rulenet-large.md`, `rulenet-large-results.json`: larger-data report, alternative model results, real-song diagnostics, the 750-example follow-up, the RuleNetMulti follow-up, the 259-track netlabel follow-up and the wider-network capacity check.
- `research/open/musopen-training-manifest.json`: local training-data provenance (no audio).
- `research/open/netlabels-extra-manifest.json`: metadata and hashes for 144 open-license netlabel training tracks (audio local-only).
