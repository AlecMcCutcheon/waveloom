# Predeclared protocol: bounded time-varying weight candidate (TVLocal)

Date: 2026-12-28. Status: locked before any candidate training or test-set
feature inspection. No candidate has been trained under this protocol yet.

This protocol defines the next time-varying weight candidate for WaveLoom, a
strict group-clean training and validation split, a fresh untouched test set,
the success rule, the failure margin, every baseline and every control. All
items in this file are fixed before training. No item may be added, dropped or
changed after training starts or after any test result is seen.

## 1. Scope and safety rule

The candidate estimates a local AAC/Opus power-weight ratio `r(t, b)` for each
0.5 s block `t` and each of 32 frequency bands `b`. Fusion uses the existing
multi-level fusion with `beta = 0` (spectral-weighted magnitudes and weighted
phase):

- `w1 = exp(clip(r, -2.5, 2.5))`; Opus weight is 1.
- Output magnitude per bin lies between the two input magnitudes.
- Output phase vector is `w1 * SAAC + SOpus`.
- Positive `r` favors AAC; negative `r` favors Opus; `r = 0` is the frozen rule.

Inference reads only the two copies. It never reads the reference, track ID,
group, file name or test metadata. Every output sample is a weighted blend of
the two input copies; the model never generates new content.

## 2. Locked data

### 2.1 Training set (group-clean)

The training set is the clean split from `split_spec()` at commit `4745942`,
the same split locked in `rulenet-predeclared-20261227.md`. It has 775
training entries from 148 recording groups:

- Controlled dev: 10 tracks, each with 4 direct pairs (128/128, 96/128,
  128/96, 160/160) = 40 entries. The 5 controlled validation tracks are
  excluded.
- Open initial training: 17 tracks, each with the fixed 128/128 direct pair =
  17 entries. The 4 open validation tracks and the 3 open-initial tracks in
  their recording groups are excluded. The 17 tracks are
  `commons_satie_gymnopedie3`, the 8 `magenta_*` tracks, and the 8
  `musopen_*` initial tracks listed by `split_spec()`.
- Extra training: 75 Musopen clips x 3 non-overlapping 20 s windows x 2 pairs
  = 450 entries; 134 netlabel clips x 1 window x 2 pairs = 268 entries. Total
  extra = 718 entries. The 50 held-out extra clips (32 Kimiko Ishizaka + 18
  clips in the 10 extra validation groups) are excluded from every source.
- Total: 40 + 17 + 718 = **775 entries**. No encoder or platform augmentation
  is used. The training pairs are the existing fixed direct encodes.

The extra manifest `group` fields are the only group source. `split_spec()`
already raises on a missing group or a training/validation overlap. Before
training, rerun it and confirm 775 training entries, 25 validation entries,
19 validation groups and zero group overlap.

### 2.2 Validation set (group-clean)

The validation set is the locked 25-entry set from 19 recording groups in
`split_spec()`:

- 5 controlled dev tracks (every-third dev split): `cand_test_the-easton-ellises-falcon-69`,
  `train_alexander-ross-goodbye-bolero`, `train_lushlife-toynbee-suite`,
  `train_music-delta-country1`, `train_night-panther-fire`.
- 4 open-initial tracks: `commons_arirang_2021`, `commons_asari_love_song`,
  `commons_bach_goldberg_aria`, `commons_redwing_dobro`.
- 16 extra clips from 10 groups: all 4 Brahms Symphony No. 1 clips, all 4
  Mozart String Quartet No. 15 clips, and one deterministic clip from each of
  8 netlabel groups (`"Chiaki Nanami"`, `Club Sonoro Deportivo`,
  `Hama Yoko & Ethnomite Pux`, `Justin Wierbonski`,
  `Northrhine Westphalia`, `Sherman M4`, `WG01`, `ky green`).

All validation pairs are fixed direct 128/128 pairs, first 20 s, start 0.
Validation is used only for checkpoint choice, shrink-scale choice and the
validation gate. It is not used for weight updates, feature statistics or
test-set choices.

**Known exposure:** the 31 new codec features in Section 3.1 were chosen after
an exploratory diagnostic that used all 50 open clips, including the 4 open
validation tracks. The validation set is therefore a development set, not a
blind holdout. Only the new untouched test set is blind confirmation.

### 2.3 Untouched test set (must be created and locked before training)

**No untouched test set exists today.** Existing data are seen or not
group-clean:

- Controlled test 15 was used in locked tests.
- Open initial 24 and open expansion 26 (all 50 open clips) were used in
  earlier evaluations and the codec-damage diagnostic.
- The six real songs were inspected in many earlier rounds.
- The 50 held-out extra clips are not usable as a test set: 32 Kimiko
  Ishizaka clips share their recording group with an open validation track,
  and 2 held-out netlabel clips share groups with evaluated validation clips.

Do not train under this protocol until a new test manifest is collected,
audited, hashed and committed as
`research/open/timevarying-test-manifest.json`. Audio stays local-only; the
manifest records metadata, URLs, licenses and hashes. The manifest has two
predeclared strata:

**U_direct (required for every run):** at least **30 new open-license
recordings from at least 20 recording groups**. Each track needs a lossless
reference and a direct ffmpeg 9.0.3 pair: AAC 128k 44.1 kHz and libopus 128k
VBR on audio 48 kHz, first 20 s starting at 0. Licenses are PD, CC0, CC BY or
CC BY-SA only (no NC or ND).

**U_platform (required for any production promotion claim):** at least **12
recordings from at least 10 recording groups** with independently encoded
platform copies of the same master: an AAC copy and an Opus copy from one
external upload (for example, the same formats as platform AAC ~128k and Opus
~160k), full-length evaluation, lossless reference. Copies must not be made
with local ffmpeg. A track may be in both strata when both copy types are
verified. If U_platform cannot be locked before training, a direct-only run
is diagnostic only and cannot promote the candidate.

Test-set rules:

- Every test recording group, creator, album, source item URL and reference
  SHA-256 must be disjoint from all training and validation groups, creators,
  albums and URLs, and from every existing manifest and seen test set.
- Run a duplicate check against every training and validation reference
  (metadata, title, creator, album, source item, hash and audio fingerprint or
  waveform similarity). Exclude any near-duplicate before the manifest lock.
- Record per track: ID, title, creator, `recording_group`, license and license
  URL, source/page URL, reference SHA-256, duration, sample rate, channels,
  stratum, copy source/format/bitrate/codec probe output, copy SHA-256, encode
  command (direct) or platform IDs (platform). No local paths.
- Exclude tracks without a verified license, hash or required copies before
  the lock. Once the manifest is committed, the track list is fixed. Do not
  add, drop or swap tracks after seeing metrics. A transport failure stops
  the run; it does not shrink the set silently.
- No feature extraction, metric run, listening check or model choice may touch
  the test audio before the locked evaluation. The test manifest commit is
  the lock record.

### 2.4 Group-clean lock checks

The training, validation and test audit code must assert:

- Neither test stratum shares a recording group with training or validation.
  `U_direct` and `U_platform` may share a track or group only when the same
  locked recording has both copy types (`U_platform` is a subset of
  `U_direct`); otherwise their groups are disjoint too.
- No creator, album, source item URL or reference SHA-256 repeats across
  training, validation and either test stratum, or with any existing manifest
  or seen test set.
- The test manifest has all required fields and hashes; audio paths are not in
  git.
- Training and validation counts match Section 2.1 and 2.2.
- The frozen-rule metrics on the untouched test set are not computed until
  the validation gate passes and the candidate is frozen.

## 3. Candidate: TVLocal-38

### 3.1 Grid and copy-only features

The grid is 48 kHz, STFT window 2048, hop 512, 32 geometric bands from 20 Hz
to 20 kHz, and 0.5 s blocks (47 frames). Each block-band cell has 38 features:

- 7 current RuleNetMulti local features: `logea`, `logeo`, `logratio`,
  `c_coh`, `m_coh`, `phase_cos`, `lr_std`.
- 17 decoded-spectrum features per copy: `aac_dip`, `aac_lr_coh`,
  `aac_log_sm`, `aac_flat`, `aac_hole`, `aac_flux`, `aac_relmax`,
  `aac_above_cut`, and the same 8 for `opus_*`, plus `opus_above_bw`.
- 14 block/packet features: `aac_kbps`, `aac_pkt_cv`, `aac_cutoff`,
  `aac_hi_share`, `opus_kbps`, `opus_pkt_cv`, `opus_cutoff`,
  `opus_hi_share`, `opus_celt_frac`, `opus_silk_frac`,
  `opus_hybrid_frac`, `opus_bw_idx`, `opus_stereo_frac`,
  `opus_frames_pkt`.

Feature definitions are the same as the exploratory codec-damage diagnostic.
Fit channel means and standard deviations on training cells only; winsorize to
±5 standard deviations. All features are reference-free and deterministic.
No test-set statistics are used for scaling.

### 3.2 Architecture

`TVLocalNet` maps a standardized cell grid `[D, K, 32]` (D = 38, K = blocks) to
one local log-ratio per cell:

1. Conv2d(D -> 48, kernel (1, 3), padding (0, 1)), GELU, dropout 0.2.
2. Conv2d(48 -> 48, kernel (3, 3), padding (1, 1)), GELU, dropout 0.2.
3. Conv2d(48 -> 1, kernel 1), zero-initialized.
4. Output `r = 0.75 * tanh(z)` (hard bound ±0.75).

There is no global track curve, no mode gate (`beta = 0`), no trust gate and
no local teacher supervision. The output is fused by `fuse_torch_multi` with
`beta = 0`.

### 3.3 Training

- Seed 20261226; CPU PyTorch; batch size 8 training entries; 12 epochs.
- Each epoch samples one random 6 s crop from each training entry's 20 s
  context. Validation uses full 20 s clips.
- AdamW learning rate 1.2e-3, weight decay 2e-3, cosine annealing over 12
  epochs, gradient clip 2.0.
- Gaussian feature noise std 0.015 on standardized cell features during
  training only.
- Loss per batch: mean `-SNR_dB + 25 * EW-LSD_dB` (same `_snr_lsd` metric and
  global gain match as earlier RuleNet training), plus these fixed
  regularizers on `r`: `0.0015 * mean(r^2)`, `0.02 * mean` squared difference
  between neighboring time blocks, and `0.01 * mean` squared difference
  between neighboring frequency bands.
- No encoder/platform augmentation, no reference-guided teacher, no extra
  training data beyond Section 2.1.

Checkpoint selection: keep the epoch with the lowest mean validation metric
loss `-SNR + 25 * EW-LSD` at full weight scale (`r_scale = 1.0`). Ties go to
the earlier epoch. The checkpoint stores the training-only scaler.

### 3.4 Validation selection and gate

Evaluate the saved checkpoint on the 25 validation entries with shrink grid
`r_scale ∈ {1.0, 0.75, 0.5, 0.35, 0.25}` (multiply predicted `r` by
`r_scale`; no retraining). Validation score is mean
`-ΔSNR + 25 * ΔEW-LSD` versus the frozen rule; lower is better. Pick the
lowest score; ties go to the smaller `r_scale`. This picks one
`(checkpoint, r_scale)` for the candidate. Controls use the same checkpoint
and scale rule on validation.

**Validation gate before unlocking the test set:** the selected candidate
must have, on the 25 validation entries, mean ΔSNR > 0, mean ΔEW-LSD < 0, at
least 15/25 both-metric wins, worst validation ΔSNR ≥ -0.30 dB and worst
validation ΔEW-LSD ≤ +0.015 dB. If any condition fails, stop. Report the
validation result and do not run the untouched test set. The test set stays
unopened.

## 4. Frozen baselines

All baselines are defined now and evaluated in the same one test pass after
the validation gate. None uses test data for tuning. `Δ` always means the
baseline minus the frozen rule for SNR (positive better) and EW-LSD (negative
better). Only B0 is the promotion comparison; the others are descriptive.

| ID | Baseline | Definition |
|---|---|---|
| B0 | `frozen_rule` | `presets/rule-v1.json`: equal `spectral-weighted`, `r = 0`, `beta = 0`. Primary baseline. |
| B1 | `raw_aac` | The first (AAC) copy alone. |
| B2 | `raw_opus` | The second (Opus) copy alone. |
| B3 | `waveform_average` | Time-domain plain average of aligned copies. |
| B4 | `spectral_average` | Multi fusion with `r = 0`, `beta = 1` (equal-magnitude spectral average). |
| B5 | `meta5` | Fixed 5-band AAC/Opus curve from `fusion_ladder(include_lowband=False)`. |
| B6 | `fc4000` | Fixed 4000 Hz smooth crossover curve from `fusion_ladder(include_lowband=False)`. |
| B7 | `aac_only` | Fixed clamp `r = +2.5`, `beta = 0` (old teacher-ladder `aac_only`; about 92.4% phase weight, not a true single copy). |
| B8 | `opus_only` | Fixed clamp `r = -2.5`, `beta = 0` (old teacher-ladder `opus_only`; about 7.6% AAC phase weight, not a true single copy). |
| B9 | `pre_base` | Existing clean RuleNetMulti checkpoint `pre_base` at scale 1.0, unchanged. |
| B10 | `pre_base_global` | Same `pre_base` checkpoint with the local residual branch disabled (`--global-only`), unchanged. |
| B11 | `best_single_oracle` | Reference-informed per-track best of {B1, B2, B3, B0} per metric. Diagnostic only, not deployable. |

No other baseline is allowed after training starts.

## 5. Frozen controls

Controls use the same split, seed, training recipe and validation scale rule
unless stated. None is eligible to replace the candidate if the candidate
fails.

| ID | Control | Definition | Purpose |
|---|---|---|---|
| C1 | `ctrl_tv7` | Train the same architecture on the 7 current local features only. | Feature ablation. |
| C2 | `ctrl_tv14` | Train the same architecture on the 14 block/packet metadata features only. | Check whether packet metadata alone explains any gain. |
| C3 | `ctrl_null` | Train the same TVLocal-38 model after replacing each training entry's cell features with features from the next recording group in sorted cyclic order, keeping its own audio and reference. | Null/leakage check; should show no gain over B0. |
| C4 | `ctrl_block_shuffle` | At inference, permute the selected candidate's 0.5 s block weight maps within each track with seed 20261228, then fuse. | Test whether time alignment, not just a band curve, drives a gain. |
| C5 | `ctrl_time_mean` | At inference, replace the selected candidate's `r(t, b)` with its mean over all blocks for each band. | Test whether time variation adds over a static learned band curve. |
| C6 | `ctrl_swap` | At inference, swap AAC and Opus feature blocks, negate `r`, and swap the two fusion inputs. | Check codec-order dependence; report difference from the candidate. |
| C7 | `ctrl_zero` | Set `r = 0`, `beta = 0` and run the candidate fusion path. | Implementation check: must match B0 within 1e-6 dB. |
| C8 | `safety_bounds` | For every output STFT bin, check magnitude lies between the two input magnitudes (tolerance 1e-6) and the output equals the weighted copy blend. | No-generation safety check; must pass before test unlock. |

C1–C3 are trained once before test unlock. C4–C6 are computed from the frozen
candidate output in the same test pass. C7–C8 are deterministic code checks
that must pass before training starts.

## 6. Oracle upper bounds (report only)

After the test pass, also report two reference-informed per-cell oracles on
the same test cells: a 7-value `r` grid
{-2.5, -1.5, -0.75, 0, 0.75, 1.5, 2.5} chosen per active reference cell to
minimize local SNR error or local level/LSD loss, applied only to cells with
reference band-block energy within 55 dB of the track maximum. Label them as
oracles. They never enter selection, success or promotion.

## 7. Test evaluation and statistics

1. Freeze the selected candidate checkpoint, `r_scale`, control outputs and
   baseline code. Record the git commit. Confirm the validation gate passed.
2. Run one locked evaluation on the committed test manifest. This is the only
   test access. Compute B0–B11, candidate, C1–C6 and oracles in the same
   deterministic pass.
3. Metrics are the existing project metrics: aligned 48 kHz stereo decode,
   full-band SNR and EW-LSD ≤20 kHz, with the usual per-track global gain
   match. Report true peak and clipped sample share too.
4. Primary statistics use recording groups as clusters. Report per-track
   paired deltas vs B0, mean, median, worst value, SNR wins, EW-LSD wins,
   both-metric wins, and 95% percentile CIs from 2000 group-bootstrap
   resamples (seed 20261228). For U_platform, groups are its recording groups.
   Report each stratum separately; do not pool strata for the promotion
   decision.
5. Report all locked tracks. Do not drop outliers. If desired, show a
   descriptive row without known outliers, but it cannot affect the decision.
6. Save per-track metric rows, summaries and code commit in a tracked results
   JSON. Checkpoints, audio, residuals and local paths stay out of git.

## 8. Success rule and failure margin

The primary candidate comparison is against B0 (`frozen_rule`) on each
untouched stratum. `ΔSNR = SNR_candidate - SNR_rule` (positive better) and
`ΔEW-LSD = EW-LSD_candidate - EW-LSD_rule` (negative better).

### 8.1 Success rule

On **U_direct** (at least 30 tracks, 20 groups), the candidate must meet all
of these:

1. Mean ΔSNR ≥ **+0.10 dB**, and its 95% recording-group bootstrap CI lower
   bound is > 0.
2. Mean ΔEW-LSD ≤ **-0.005 dB**, and its 95% group-bootstrap CI upper bound
   is < 0.
3. Both-metric wins on at least **2/3 of test tracks** (20 of 30 or more).
4. No failure-margin breach in Section 8.2.

On **U_platform** (at least 12 tracks, 10 groups), the same four conditions
must hold for any production promotion claim. Passing U_direct alone gives a
diagnostic "direct-128k pass" only. Both strata must pass for the candidate to
qualify for promotion review.

### 8.2 Failure margin (automatic fail, any stratum)

A candidate fails automatically if any of these occurs, even if the mean
improves:

- Any test track has **ΔSNR < -0.50 dB** or **ΔEW-LSD > +0.020 dB**.
- Any test recording group has mean **ΔSNR < -0.25 dB** or mean
  **ΔEW-LSD > +0.010 dB**.
- Any locked track is excluded after seeing results, or the test set is
  enlarged, replaced or re-run after seeing results.

These bounds are fixed non-inferiority limits. No averaging, post-hoc shrink,
outlier removal or subgroup choice can override them. A validation-gate
failure stops the run with the test unopened. If the test fails, record all
results and keep production on `rule-v1`; do not add a follow-up baseline or
tune on the failed test.

## 9. Prohibitions and start conditions

Do not start training unless all of these are true:

- [ ] This protocol is committed to git.
- [ ] `research/open/timevarying-test-manifest.json` exists, is committed,
      meets Section 2.3, and has the group/hash audit result recorded.
- [ ] The split audit confirms 775 training entries, 25 validation entries,
      19 validation groups, and zero train/validation/test group overlap.
- [ ] Candidate, control and evaluation code is committed; C7 and C8 checks
      pass on frozen-rule data.
- [ ] Test audio has not been decoded, inspected or scored.

After training starts, no new baseline, control, feature, threshold, shrink
value, metric, stratum or test track may be added. A protocol change requires
a new dated version committed before any test access, and the old failed or
unused protocol stays in git.

## 10. Current status

No TVLocal training has started. No untouched test set has been collected.
The next action before training is to collect and lock the two test strata in
Section 2.3, then commit the manifest and the candidate/control/evaluation
code. Production stays on `presets/rule-v1.json`.
