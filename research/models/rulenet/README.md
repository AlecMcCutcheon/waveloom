# RuleNet: a trained per-track rule-set predictor

RuleNet is a small PyTorch model that receives only features from two lossy copies (AAC and Opus) and outputs a rule set: 32 frequency-band AAC/Opus weights for spectral-weighted fusion. Every output sample is a weighted combination of the two input copies. The model never generates new audio content, and inference does not use the reference or a track ID.

Full experiment report: [`research/experiments/rulenet.md`](../../experiments/rulenet.md). Results data: [`research/experiments/rulenet-results.json`](../../experiments/rulenet-results.json).

## Result

The joint model was trained with a training loss that includes SNR and EW-LSD (tone error): `mean(-SNR_dB + 25 * LSD_dB)`. An SNR-only ablation was trained with `alpha = 0`.

| Model | Controlled test 15 (held out) | Open expansion 26 (held out) | Real full songs 6 (external) |
|---|---|---|---|
| Frozen rule | 25.268 dB SNR / 0.2957 dB EW-LSD | 25.642 dB / 0.3050 dB | 20.295 dB / 0.5645 dB |
| RuleNet joint SNR+tone | **+0.392 dB / −0.0080 dB**, 12/15 both | **+1.646 dB / −0.0337 dB**, 22/26 both | **−0.954 dB / +0.0618 dB**, 0/6 both |
| RuleNet SNR-only | +0.447 dB / −0.0079 dB, 11/15 both | +1.831 dB / −0.0333 dB, 21/26 both | −0.709 dB / +0.0520 dB, 0/6 both |

The model improves both mean metrics on held-out 128k clips. Most of the open-expansion mean gain comes from three known outlier tracks where one copy is much weaker; the open-expansion median gain is +0.632 dB SNR / −0.0120 dB EW-LSD. The model **fails on the six full real platform songs** on every song and both metrics. Post-hoc checks (chunk-averaged predictions, first-20 s predictions, and shrinking the weight log-ratios by 0.25, 0.5, or clipping to ±1) did not fix this; even the 0.25 shrink gave −0.055 dB SNR / +0.0050 dB EW-LSD, 0/6 both wins. Production stays on the frozen rule.

## Data and leakage controls

- Training tracks: 10 controlled dev MUSDB18-CC30 tracks (128/128, 96/128, 128/96, 160/160 AAC+Opus pairs) and 20 of 24 open-initial tracks at 128/128. Random 6 s crops are used each epoch.
- Validation tracks: 5 other controlled dev tracks and 4 other open-initial tracks. They are used only for early stopping and checkpoint selection.
- Untouched tests: controlled test 15, open expansion 26, and the six full real songs. No test or real data was used for fitting or selection.
- Features (247): per-band log energies for AAC and Opus, energy ratio, complex coherence, magnitude coherence, phase agreement, time variation, plus global level, crest, clipping, copy correlation, stereo width, spectral flatness/centroid, bandwidth and entropy. All come from the copies only.
- The network is a 247 -> 128 -> 128 -> 32 MLP with GELU and dropout 0.2. The output log-ratio is initialized at zero, so training starts from the frozen equal-weight rule. Regularization keeps the log-ratio small and smooth across bands.
- No audio, references, weights, or local paths are tracked. Checkpoints are written only to a directory you choose and are ignored by git.

## Reproduce

Requirements: Python 3.12, `numpy`, PyTorch, `ffmpeg`. The original run used CPU-only PyTorch 2.16.0+cpu and Python 3.12.

```bash
cd research/models/rulenet
python -m pip install numpy torch
# OPEN_RAW: local folder with the 50 open-corpus FLACs listed in research/open/open-corpus.json
# OPEN_CACHE: local folder for optional encoded open clips; clips are created if absent
python train_rulenet.py --out /path/to/checkpoints \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --epochs 20 --alpha 25 --tag joint
python train_rulenet.py --out /path/to/checkpoints \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --epochs 20 --alpha 0 --tag snronly
python eval_rulenet.py --model /path/to/checkpoints/rulenet_joint.pt \
  --open-raw /path/to/open-flac-dir --open-cache /path/to/open-encoded-dir \
  --sets ctrl_test,open_expansion,open_val,real --out /path/to/eval.json
```

Controlled data is read from `experiments/validation/dataset/musdb_cc30/`. Real songs are read from `experiments/real/` if present locally. Both stay untracked (audio is ignored by git).

## Files

- `train_rulenet.py`: feature extraction, RuleNet, training loop, checkpoint saving.
- `eval_rulenet.py`: held-out evaluation summaries, bootstrap intervals and rows.
- `audio_eval.py`: alignment, spectral-weighted fusion, SNR and EW-LSD evaluation helpers matching the project metrics.
- `research/experiments/rulenet.md`: full report and interpretation.
- `research/experiments/rulenet-results.json`: tracked summaries and per-track rows (no weights or audio).
