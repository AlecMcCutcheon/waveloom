# Predeclared protocol: TVLocal-38 diagnostics (feature ablation, block duration, weight smoothness)

Date: 2026-12-28. Status: locked before any diagnostic run. No arm under this
protocol has been trained or evaluated yet. This file does not change or reopen
`rulenet-timevarying-predeclared-20261228.md` or its locked `U_direct` test.

This protocol answers the first three questions from the 2026-12-28 TVLocal
follow-up review (R7, [`research/reviews/tvlocal-review.md`](../reviews/tvlocal-review.md)):

1. Which feature groups drive the validation gain?
2. Which block duration works best?
3. Does more continuity between neighboring blocks help?

## 1. Scope and limits

- This is a **validation-only** diagnostic study. It uses only the existing 775
  training entries (148 groups) and 25 validation entries (19 groups) from the
  TVLocal-38 protocol. No untouched test set is unlocked, decoded for features,
  or scored. The closed `U_direct` test must not be re-run under this protocol.
- No production promotion can come from this protocol. Production stays on
  `presets/rule-v1.json`. Validation was already exposed during TVLocal-38
  design (the 31 new features were chosen with open clips that include four
  validation tracks), so these results are exploratory, not blind confirmation.
- The candidate family stays bounded and reference-free:
  `TVLocalNet` maps a cell grid `[used_features, K, 32]` to one log-ratio `r`
  per block and band, with `r = 0.75 * tanh(z)`, fused with `beta = 0`
  (spectral-weighted magnitudes and weighted phase). No global track curve, no
  mode gate, no trust gate, no teacher, no generation path.
- This protocol does not cover the platform-copy test or listening. Both remain
  required before promotion; see Section 7.

## 2. Locked data and split

- The group-clean split is the same as TVLocal-38 Section 2:
  **775 training entries / 148 groups** and **25 validation entries / 19 groups**.
  Before any run, `split_spec()` must confirm these counts and zero group
  overlap. Audio stays local-only; nothing is downloaded.
- Feature scalers fit on training cells only and clip to ±5 standard deviations.
  For a feature subset, fit the scaler on exactly the used features.
- The archived TVLocal-38 checkpoint is the full-38 reference evaluation on
  validation. It is not retrained in this protocol. If it is unavailable, stop:
  do not replace it with a new training run.

## 3. Common training and evaluation recipe

All new arms use the TVLocal-38 recipe (Section 3.3 of the locked protocol)
except for the one factor named in Section 5:

- Seed 20261226; CPU PyTorch; batch size 8 training entries; 12 epochs.
- One random 6 s crop per training entry each epoch; full 20 s validation clips.
- AdamW learning rate 1.2e-3, weight decay 2e-3, cosine annealing, gradient
  clip 2.0; Gaussian feature noise std 0.015 on standardized training cells.
- Loss per batch: mean `-SNR_dB + 25 * EW-LSD_dB`, plus regularizers
  `0.0015 * mean(r^2)`, `0.02 * mean` squared difference between neighboring
  time blocks, and `0.01 * mean` squared difference between neighboring
  frequency bands. The time coefficient is the changed factor only in Section 5.3.
- Checkpoint: lowest full-scale validation loss `-SNR + 25 * EW-LSD`; ties go
  to the earlier epoch. The scaler is stored with the checkpoint.
- Scale selection: evaluate each trained arm on the 25 validation entries with
  `r_scale in {1.0, 0.75, 0.5, 0.35, 0.25}` using the TVLocal-38 validation
  score rule (mean `-ΔSNR + 25 * ΔEW-LSD` versus frozen rule; ties to the
  smaller scale). Report the selected scale and scale 1.0; the selected scale
  is used for comparisons. The archived reference uses scale 1.0.
- Metrics: existing aligned 48 kHz stereo decode, full-band SNR and EW-LSD
  <=20 kHz with the usual per-track global gain match. Deltas are against B0
  (frozen rule) on the same validation entries. Summaries use 95%
  recording-group percentile bootstraps (2000 resamples, seed 20261228) and
  report mean, median, worst value, SNR wins, EW-LSD wins and both-metric wins.
  Paired comparisons between arms resample recording groups from the same 19
  groups.

## 4. Required implementation checks before any run

The block-count bug from the locked TVLocal-38 test must not recur. Before
training or scoring any arm, all checks below must pass and be recorded:

- **D1 — K from frames, no silent alignment.** `K = ceil(T / BF)` where `T` is
  the STFT frame count, never the bin count. `grid.shape[0]` must equal `K`;
  remove or bypass any pad/truncate block alignment. For a 20 s 48 kHz clip at
  `BF = 47`, `K` is 40.
- **D2 — All blocks applied and time-aligned.** For a fixed test signal, set
  `r` nonzero in one middle block and separately in the last block. The fused
  STFT must differ only on frames assigned to that block. Check that the block
  list is exactly `0..K-1` with no repeats. Changing only the last block must
  change the last block's frames (no repeated earlier block).
- **D3 — Band alignment.** Changing `r` in one band must change the fused STFT
  only in the bins that belong to that band.
- **D4 — Feature parity.** For one training entry, the training feature cache
  and the inference grid builder must produce identical raw features
  (max absolute difference <= 1e-5).
- **D5 — No-generation bounds.** Existing C8 check: every output bin magnitude
  lies between the two input magnitudes (tolerance 1e-6), and the output equals
  the weighted copy blend.
- **D6 — Zero baseline.** Existing C7 check: `r = 0`, `beta = 0` through the
  candidate fusion path matches B0 within 1e-6 dB.
- **D7 — Archived reference reproduction.** Re-evaluate the archived TVLocal-38
  candidate on the 25 validation entries under the corrected loop. Mean ΔSNR
  (+0.7637 dB), mean ΔEW-LSD (−0.01671 dB) and both-wins (24/25) must match
  the saved validation results within 1e-3 dB and in count. If not, stop and
  report the difference; do not tune thresholds or replace the reference.

If any check fails, stop before training. Fix the code in a new commit and
rerun only the checks.

## 5. Diagnostic arms

All arms are trained once, reported whether good or bad, and never select a
production candidate.

### 5.1 Feature-group ablation

Feature groups (index ranges in `FEATURE_NAMES`):

- **L (local)**: 0–6, 7 features (`logea`, `logeo`, `logratio`, `c_coh`,
  `m_coh`, `phase_cos`, `lr_std`).
- **S (spectral)**: 7–23, 17 features (8 AAC + 8 Opus spectral features +
  `opus_above_bw`).
- **B (block/packet)**: 24–37, 14 features (AAC/Opus bitrate, packet CV,
  cutoff, high-band share, Opus mode, bandwidth, stereo share, frames per packet).

New trained arms, all at `BF = 47`, time smoothness 0.02, frequency smoothness 0.01:

| Arm | Used features | Purpose |
|---|---|---|
| ABL-Lminus | S + B (31) | Remove local features. |
| ABL-Sminus | L + B (21) | Remove spectral features. |
| ABL-Bminus | L + S (24) | Remove block/packet features. |
| ABL-Sonly | S (17) | Single-group spectral-only reference. |

References: archived full-38 candidate (`+0.7637 / −0.01671`, 24/25 both);
existing C1 `ctrl_tv7` (L only: `+0.5280 / −0.01209`, 23/25 both); existing C2
`ctrl_tv14` (B only: `+0.4206 / −0.01084`, 16/25 both). The C1/C2 validation
values are reused unchanged; they are not retrained.

Predeclared wording rule: a feature group is called **contributing** only if
removing it lowers validation mean ΔSNR by at least 0.10 dB **or** raises mean
ΔEW-LSD by at least 0.005 dB versus the full-38 reference, and the paired 95%
recording-group CI of that loss excludes zero. Otherwise the result is reported
as "not established". Single-group arms are descriptive and cannot establish
contribution.

### 5.2 Block duration (temporal resolution)

Block frame count `BF` gives nominal block duration `BF * 512 / 48000` s. New
arms: `BF in {12, 23, 94, 188}` (about 0.128, 0.245, 1.003 and 2.005 s), with
the reference `BF = 47` (about 0.501 s) from the archived candidate. All arms
use all 38 features, time smoothness 0.02 and frequency smoothness 0.01.

For `BF != 47`, every block-dependent value must derive from `BF`:
`K = ceil(T / BF)`, the 6 s crop's block count `ceil(crop_frames / BF)`,
packet overlap intervals, and time-smoothness neighbor differences. `BF = 47`
keeps the existing 0.5 s interval convention so D7 matches the archived
candidate. Expected K for a 20 s clip is about 157, 82, 20 and 10 for the four
new arms.

Predeclared wording rule: an alternative duration is **supported** only if its
validation mean ΔSNR is at least 0.10 dB higher **and** its mean ΔEW-LSD is at
least 0.005 dB lower than `BF = 47`, both paired 95% recording-group CIs
exclude zero in the better direction, and both-metric wins are at least 2
entries higher. If no arm meets all conditions, the next candidate keeps
`BF = 47`.

### 5.3 Weight smoothness

New trained arms at `BF = 47` with all 38 features, changing only the time
smoothness loss coefficient `lambda_time`: 0.0, 0.08 and 0.20. The reference
`lambda_time = 0.02` is the archived candidate; frequency smoothness stays 0.01.

Inference smoothing arms, no retraining: apply one pass of a symmetric
normalized kernel over time to the archived candidate's selected `r` map for
each band, with edge values clamped:

- INF-3: `[0.25, 0.5, 0.25]`.
- INF-5: `[0.1, 0.2, 0.4, 0.2, 0.1]`.

Report validation metrics and map roughness: mean `|r(t+1,b) − r(t,b)|` over
active validation cells, and the 95th percentile of that difference.

Predeclared wording rule: a smoothing setting is **supported** only if it
raises validation mean ΔSNR and lowers mean ΔEW-LSD versus the reference, both
paired 95% recording-group CIs exclude zero in the better direction, and
both-metric wins do not decrease. Otherwise report no benefit.

## 6. Reporting

- Every arm in Section 5 is reported once in a tracked results JSON
  (`research/experiments/rulenet-timevarying-diagnostics-results.json`) and a
  report (`research/experiments/rulenet-timevarying-results.md` is not edited;
  use `rulenet-timevarying-diagnostics.md`). Include per-entry validation rows,
  arm summaries, paired CIs, the code commit and the D1–D7 check output.
- Checkpoints, audio, features and local paths stay out of git. No arm is
  dropped after seeing results. A failed run is reported; a new seed or config
  after seeing validation is not allowed without a new dated protocol.
- A successful validation arm does not promote anything and does not validate
  the corrected loop on locked data. A future candidate needs a new predeclared
  protocol, a frozen checkpoint and a fresh untouched test.

## 7. What still blocks promotion

These items are repeated from the TVLocal-38 protocol and R7; none is satisfied
today:

- **Platform-copy stratum (`U_platform`).** At least 12 recordings from at least
  10 recording groups with independently produced platform AAC and Opus copies
  of the same master, a lossless reference and full-length evaluation. Every
  recording group, creator, album, source item URL and reference hash must be
  disjoint from all training, validation and seen sets. The six real songs are
  seen and are not eligible. The manifest must be audited, hashed and committed
  before any promotion run. `U_platform` is empty today.
- **Fresh untouched direct stratum.** The closed TVLocal-38 `U_direct` test
  cannot be reused. A new candidate needs a new untouched manifest.
- **One locked evaluation pass.** Success rule, failure margin (including the
  +0.010 dB group tone limit) and strata are as in the TVLocal-38 protocol.
  The test is opened once after validation passes and the candidate is frozen.
- **Blind listening test.** A separate predeclared protocol must compare the
  frozen rule, the candidate and the original copies with balanced blind
  presentation and reported responses. No listener responses exist today, and
  objective metrics alone cannot promote.

## 8. Start conditions

Do not start any run in Section 5 until all of these are true:

- [ ] This protocol is committed to git.
- [ ] The split audit passes (775 training entries / 148 groups; 25 validation
      entries / 19 groups; zero group overlap).
- [ ] Code passes D1–D7 and the commits are recorded.
- [ ] The archived TVLocal-38 checkpoint and training caches are available
      locally; no new test set exists or is unlocked.
- [ ] No diagnostic arm has been trained yet.

After the first arm starts, no arm, feature group, duration, kernel, threshold,
metric or interpretation rule may be added or changed. A change needs a new
dated protocol committed before the change; the old protocol stays in git.
