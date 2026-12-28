# Codec-damage map external check on the 30 U_direct tracks (exploratory)

Date: 2026-12-28. Status: exploratory external check on already-open tracks; not
a predeclared test, not a TVLocal model re-run, not promoted. Production stays
on `presets/rule-v1.json`. Results:
[`codec-damage-external-results.json`](codec-damage-external-results.json).
Code: [`research/scripts/codec_damage_external.py`](../scripts/codec_damage_external.py).

This check asks whether the fixed codec-damage map from
[`codec-damage-map.md`](codec-damage-map.md) transfers to recordings that were
not used in that diagnostic. The 50 open-license clips were used for feature
choices, alpha, `k`/`cap` and scoring in the original diagnostic. The check
below trains the same fixed model on those 50 clips and evaluates the fixed
best-balanced map on the 30 `U_direct` tracks from the TVLocal test manifest.

**Important:** those 30 tracks were already used for the closed TVLocal-38
locked test, so they are not a clean unseen corpus for WaveLoom. They were not
used to design, fit, select or score the codec-damage diagnostic. This is a
new-dataset check for the codec-damage map, not a clean promotion test.

## Fixed method

- **Training data:** 50 open-license clips, 20 s each, 29 recording groups
  (`research/open/open-corpus.json`); 46,125 active reference band-block cells
  (within 55 dB of the track maximum). Features, targets and clipping are
  copied from the original diagnostic with no change.
- **Features (38):** 7 RuleNet local features (`logea`, `logeo`, `logratio`,
  `c_coh`, `m_coh`, `phase_cos`, `lr_std`) plus the 31 codec features (decoded
  spectrum per copy, Opus above-bandwidth share, AAC and Opus block/packet
  fields). The test-run feature order is asserted equal to the 50-clip order.
- **Targets:** per-copy damage rows clipped as in the diagnostic:
  `-SNR_AAC` and `-SNR_Opus` to [-15, 30], `lev_AAC` and `lev_Opus` to
  [0, 12]. Ridge regression `alpha = 100` on features standardized and
  clipped to ±5 standard deviations (fit on training rows only).
- **Combined map:** predicted SNR damage difference plus predicted level
  damage difference, each divided by its training-prediction standard
  deviation, then divided by the standard deviation of the summed map.
  Normalization uses only the 50-clip fit (not the 30 test tracks).
  Training OOF and in-sample prediction scales are nearly identical
  (`snr` 2.340 vs 2.363, `lev` 0.587 vs 0.607, combined 1.801 vs 1.796).
- **Weights:** `r = clip(-k * combined_map, -cap, cap)` on active cells,
  `r = 0` on inactive cells, `beta = 0` in `fuse_torch_multi`. Primary is the
  pre-specified `k = 0.5, cap = 0.75`; secondary `k = 1.0, cap = 0.75` is
  reported only. Positive `r` favors AAC; negative `r` favors Opus.
- **Metric pipeline:** the same STFT-domain fusion and SNR / EW-LSD
  (`train_rulenet.fuse_torch_multi`, `_snr_lsd`) used by the original
  codec-damage diagnostic, applied identically to the 50 training clips and
  the 30 external tracks. This is not the time-domain production metric.
- **Evaluation data:** the 30 `U_direct` tracks from
  `research/open/timevarying-test-manifest.json` (20 groups), first 20 s, from
  the local test cache (`ref20.wav`, direct `aac_ff_128.m4a`, `opus_128.opus`).
  All 30 cache file SHA-256 hashes were checked against the manifest before
  scoring. All three files per track decode to 960,000 samples (20 s).

## Checks

| Check | Result |
|---|---|
| Ridge fold check vs the original diagnostic OOF routine | max abs diff 0.0 |
| Feature order/base names vs the 50-clip diagnostic | match |
| All 30 test cache hashes vs manifest | pass |
| Zero-map control vs frozen-rule baseline | max abs diff 0.0 dB |
| Decoded length equal for ref, AAC, Opus per track | pass (960,000 samples) |
| AAC–Opus lags (report only; diagnostic uses no alignment) | 6/30 tracks have 1–2 sample lag |

The diagnostic's baseline is the frozen equal-weight rule (`r = 0`, `beta = 0`).
Its absolute mean on these 30 tracks is **24.1800 dB SNR / 0.4346 dB EW-LSD**
in this STFT-domain metric. The tracked TVLocal frozen-rule baseline on the
same tracks in the time-domain production metric is 24.5569 dB SNR /
0.3569 dB EW-LSD. The absolute levels differ because the two pipelines use
different gains, frame masks and reconstruction; deltas below are comparable
to the 50-clip codec-damage diagnostic (+0.2109 dB / −0.0109 dB), not directly
to TVLocal's production-metric deltas.

## Primary result

Deltas are against the frozen rule on the same track. Positive ΔSNR and
negative ΔEW-LSD are better. CIs are 95% recording-group percentile
bootstraps (20 groups, 2000 resamples, seed 20261228).

| Variant | ΔSNR dB [group CI] | ΔEW-LSD dB [group CI] | Both wins | SNR / LSD wins | Median ΔSNR / ΔLSD | Worst ΔSNR / ΔLSD |
|---|---|---|---:|---:|---|---|
| **Predicted combined, k=0.5, cap=0.75 (primary)** | **+0.4487 [+0.3069, +0.6136]** | **−0.0306 [−0.0572, −0.0113]** | **29/30** | **30 / 29** | +0.2778 / −0.0081 | +0.0251 / +0.0006 |
| Predicted combined, k=1.0, cap=0.75 (secondary) | +0.6711 [+0.4428, +0.9258] | −0.0431 [−0.0784, −0.0155] | 28/30 | 29 / 29 | +0.4123 / −0.0107 | −0.0118 / +0.0162 |
| Sign-flipped map, k=−0.5, cap=0.75 | −0.5371 [−0.7075, −0.3901] | +0.0504 [+0.0204, +0.0910] | 0/30 | 0 / 0 | −0.3986 / +0.0146 | −1.6945 / +0.4230 |
| Constant mean map, k=0.5, cap=0.75 (control) | −0.1925 [−0.3648, −0.0499] | +0.0218 [+0.0020, +0.0492] | 12/30 | 12 / 13 | −0.0163 / +0.0003 | −1.1139 / +0.2581 |
| Reference-informed oracle, k=1.0, cap=1.5 | +2.1476 [+1.5390, +2.7986] | −0.1108 [−0.1879, −0.0512] | 30/30 | 30 / 30 | +1.4973 / −0.0394 | +0.4008 / −0.0057 |

Primary absolute means: **24.6287 dB SNR / 0.4041 dB EW-LSD** (from 24.1800 /
0.4346). The active-cell mask covers 27,469 of 38,400 band-block cells (71.5%).
The primary map is not dominated by clipping: mean `r` over active cells is
−0.1004 (a small average lean toward Opus), and 7.7% of active cells sit at the
±0.75 cap. The constant-map control shows that the gain is not just a global
shift: applying each track's mean `r` everywhere loses on both metrics.

Notable tracks for the primary map:

- Best SNR: `new_hr095__hr095_01_Solo1` +1.5429 dB SNR / −0.2149 dB EW-LSD.
- Best tone: `new_SPUTNIKRECORDS044__Recurrent_STP_Violation` +0.9609 dB SNR /
  −0.2686 dB EW-LSD.
- Smallest SNR gain: `new_TPZ08__TPZ08_12_-_Spengg_-_IIMTMN_-_pretentious`
  +0.0251 dB SNR / −0.0042 dB EW-LSD.
- Only tone loss: `new_PILOTELEVEN_015__01_fortitude_a1` +0.5758 dB SNR /
  +0.0006 dB EW-LSD.

## Comparison with the 50-clip diagnostic

| Result | ΔSNR dB | ΔEW-LSD dB | Both wins | Worst ΔSNR / ΔLSD |
|---|---:|---:|---:|---|
| 50 open clips, original diagnostic (best balanced map, k=0.5, cap=0.75; in-sample/OOF-selected) | +0.2109 | −0.0109 | 43/50 | −0.880 / +0.0070 |
| 30 `U_direct` tracks, this external fit (primary) | +0.4487 | −0.0306 | 29/30 | +0.0251 / +0.0006 |
| 30 `U_direct` tracks, reference-informed oracle (this pipeline) | +2.1476 | −0.1108 | 30/30 | +0.4008 / −0.0057 |

The fixed map transfers to the 30 tracks with a larger mean gain and a milder
downside tail than in the 50-clip diagnostic. This is a genuinely new dataset
for the codec-damage method, and the sign-flip and constant controls rule out
a trivial sign or bias explanation. It is not proof that the method will
transfer to platform copies or to a clean held-out corpus. The 50-clip set has
three known outlier tracks and a different source/genre mix; this 30-track set
has no SNR loss under the primary map. The sample difference is a plausible
reason for the larger mean, but this check does not isolate that cause. The
blind map still captures only about 21% of the oracle SNR gain and 28% of the
oracle EW-LSD reduction on this set.

## Limits

- **Not a clean test for WaveLoom.** The 30 `U_direct` tracks were used for
  TVLocal's closed locked test. They were not used for codec-damage design or
  fitting. The result is an external check of one diagnostic, not a predeclared
  held-out test and not a promotion run.
- **Selection optimism on training.** The 38 features, alpha, target clipping
  and k/cap came from inspecting the 50 open clips. They were fixed here and
  not re-selected on the 30 tracks, but the training design is not independent
  of those 50 clips.
- **Encoder pair only.** Direct ffmpeg AAC 128k + libopus 128k VBR CELT. No
  independently produced platform copies; Opus mode/bandwidth codec features
  are constant. The six real songs were not evaluated here.
- **Metric and mask limits.** STFT-domain SNR/EW-LSD, not the time-domain
  production metric or listening. The active-cell mask uses reference energy
  (a scoring mask, not an input feature; inactive cells are set to `r = 0`),
  as in the original diagnostic. Global gain is matched per track. No
  loudness, transient, stereo or perceptual evaluation.
- **No promotion.** `rule-v1` stays in production. A future candidate needs a
  fresh predeclared protocol with untouched direct and platform-copy strata
  (see the TVLocal diagnostics protocol and R7/R8 follow-ups).

## Reproduction

The tracked script takes local-only paths as arguments:

```bash
python research/scripts/codec_damage_external.py \
  --diag-dir <local codec-damage diagnostic dir> \
  --open-raw <50 open-license FLAC dir> \
  --open-cache <50 cached AAC/Opus dir> \
  --diag-rows <optional cached 50-clip cell rows .npz> \
  --test-cache <30 U_direct cached pairs dir> \
  --out research/experiments/codec-damage-external-results.json
```

It imports the feature and truth functions from the original diagnostic's
local-only `diag.py`; that helper is not tracked in git (the original
diagnostic report notes the same limit). The run took 51.7 s on CPU with 4
threads. The results JSON records per-track rows, per-group summaries, checks
and limitations; no audio, checkpoints or local paths are tracked.
