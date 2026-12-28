# Predeclared protocol: conservative fallback and small safe candidate ladder (R8-08)

Date: 2026-12-28. Status: locked before any validation scoring for this study.
No metric for this study has been computed. This file answers recommendation 5
(conservative fallback) and recommendation 7 (small safe candidate ladder) from
the 2026-12-28 research-direction agent review (R8,
[`research/reviews/research-direction-review.md`](../reviews/research-direction-review.md)).
All review passes R1-R8 are agent reviews, not human peer review.

## 1. Scope and limits

- This is an **exploratory validation-only** study. It uses only the existing
  25 validation entries (19 recording groups) from the locked TVLocal-38
  split. It does not unlock, inspect or score any fresh test set. It does not
  re-run or reuse the closed TVLocal-38 `U_direct` test.
- No model is trained. The only candidate family is a fixed, small ladder of
  existing prevalidated profiles plus the frozen rule, selected per track by
  one fixed reference-free confidence score with the frozen rule as the
  conservative default.
- Every candidate output is an existing bounded blend of the two decoded
  copies (spectral-weighted or spectral-average magnitude with the existing
  weighted phase; `|r| <= 2.5`, `0 <= beta <= 1`). Inference never reads the
  reference, track ID, group, file name or test metadata. There is no
  generation path.
- Validation was already exposed during TVLocal-38 design (the 31 codec
  features were chosen with open clips that include four validation tracks).
  This study is therefore exploratory, not blind confirmation.
- No production promotion can come from this study. Production stays on
  [`presets/rule-v1.json`](../../presets/rule-v1.json). A fresh untouched
  direct test, a platform-copy stratum (`U_platform`) and a blind listening
  test remain required before any promotion claim.

## 2. Locked data

The group-clean split is the same as TVLocal-38 Section 2
([`rulenet-timevarying-predeclared-20261228.md`](rulenet-timevarying-predeclared-20261228.md)):
**25 validation entries from 19 recording groups** from `split_spec()`:

- 5 controlled dev tracks (every-third dev split): `cand_test_the-easton-ellises-falcon-69`,
  `train_alexander-ross-goodbye-bolero`, `train_lushlife-toynbee-suite`,
  `train_music-delta-country1`, `train_night-panther-fire`.
- 4 open-initial tracks: `commons_arirang_2021`, `commons_asari_love_song`,
  `commons_bach_goldberg_aria`, `commons_redwing_dobro`.
- 16 extra clips from 10 recording groups: all 4 Brahms Symphony No. 1 clips,
  all 4 Mozart String Quartet No. 15 clips, and one deterministic clip from
  each of 8 netlabel groups (`"Chiaki Nanami"`, `Club Sonoro Deportivo`,
  `Hama Yoko & Ethnomite Pux`, `Justin Wierbonski`,
  `Northrhine Westphalia`, `Sherman M4`, `WG01`, `ky green`).

All entries are the first 20 s at start 0 of the fixed direct 128/128 pair
(AAC 128k 44.1 kHz and libopus 128k VBR on 48 kHz), matching TVLocal-38
validation. Audio stays local-only; no audio or local paths are tracked.
Before evaluation, the loader must confirm 25 entries, 19 recording groups,
5 controlled entries, 4 open entries and 16 extra entries. No entry may be
dropped, added or swapped after results are seen.

## 3. Fixed profiles and ladder

All profiles are constant over time (block frame count `BF = 47`, about 0.5 s)
and use the existing multi fusion with the declared `beta`. Profiles come
unchanged from `fusion_ladder(include_lowband=False)` in
[`research/models/rulenet/train_rulenet.py`](../models/rulenet/train_rulenet.py)
at the commit recorded by the evaluation results.

| Rung | Profile | Definition |
|---|---|---|
| R0 | `frozen_rule` | `r = 0`, `beta = 0`. Existing spectral-weighted rule (`presets/rule-v1.json`). Conservative default. |
| R1 | `fc4000` | Fixed smooth 4000 Hz crossover `r = log(1 - 0.5 * t)` with `t` the smoothstep of `log2(center_hz)` from 4000 Hz - 0.5 octave to + 0.5 octave; `beta = 0`. |
| R2 | `meta5` | Fixed 5-band AAC/Opus power curve from the earlier WaveLoom ladder; `beta = 0`. Band ratios `p = [0.737, 0.473, 0.452, 0.268, 0.357]` over `<250`, `250-1000`, `1000-4000`, `4000-10000`, `10000-20000` Hz; `r = log(p / (1 - p))`. |

`fc4000` ranges from `0` to `-0.6931`; `meta5` ranges from `-1.0048` to
`+1.0304`. Both are inside the existing `[-2.5, +2.5]` clamp. The ladder is
`[R0, R1, R2]`; `spectral_average` (`r = 0`, `beta = 1`) is a descriptive
baseline only and is not a ladder rung.

## 4. Reference-free confidence score and fallback

The selector reads only the two aligned decoded copies. It never reads the
reference or metadata. For one validation entry:

1. Compute the aligned 48 kHz STFT of each copy with the project window
   (2048 samples, hop 512, Hann) using the same `TrackData` representation as
   the existing metrics.
2. For each copy, sum power over both channels and all STFT frames in the
   frequency bins at or below 20 kHz, then sum those bin powers into the 32
   geometric bands from `EDGES` (20 Hz to 20 kHz). Call the two band energy
   vectors `e_aac[b]` and `e_opus[b]`.
3. Let `eps = 1e-6 * max(max_b e_aac[b], max_b e_opus[b])` (clamped above at
   `1e-20`). For each band,
   `delta[b] = clip(10 * log10((e_aac[b] + eps) / (e_opus[b] + eps)), -12, +12)`
   in dB.
4. Define the **low bands** as the 12 bands whose geometric band center is
   below 250 Hz and the **high bands** as the 7 bands whose center is at or
   above 4000 Hz. The confidence score is
   `S = mean(delta over low bands) - mean(delta over high bands)` in dB
   (equal weight per band, both means over non-empty fixed sets).

Positive `S` means AAC has relatively more energy in low bands than Opus and
Opus has relatively more energy in high bands, which is the complementarity
pattern the fixed rungs assume. Negative or near-zero `S` means that pattern
is absent, so the selector keeps the frozen rule.

**Primary gate (`gate_three`), fixed tiers (boundaries use `>=`):**

- `S < 1.0 dB`: choose R0 `frozen_rule`.
- `1.0 dB <= S < 3.0 dB`: choose R1 `fc4000`.
- `S >= 3.0 dB`: choose R2 `meta5`.

**Descriptive single-step gates (predeclared, not eligible for the primary
supported/not-supported label):**

- `gate_fc4000_only`: `S < 1.0 dB` -> R0, otherwise R1 `fc4000`.
- `gate_meta5_only`: `S < 3.0 dB` -> R0, otherwise R2 `meta5`.

The thresholds 1.0 dB and 3.0 dB are fixed in advance. They may not be tuned,
added to, or replaced after validation scoring or after any result is seen.

## 5. Predeclared arms and baselines

All arms are computed in the same deterministic pass on the 25 validation
entries. `Delta` is always the arm minus B0 (`frozen_rule`); positive `ΔSNR`
and negative `ΔEW-LSD` are better.

| ID | Arm | Definition |
|---|---|---|
| B0 | `frozen_rule` | R0 only. Primary baseline. |
| B1 | `fc4000` | Fixed R1 profile. Descriptive baseline/rung. |
| B2 | `meta5` | Fixed R2 profile. Descriptive baseline/rung. |
| B3 | `spectral_average` | Fixed `r = 0`, `beta = 1` spectral average. Descriptive baseline, not a rung. |
| L0 | `gate_three` | Primary conservative fallback selector over R0/R1/R2 using the fixed tiers in Section 4. |
| L1 | `gate_fc4000_only` | Descriptive single-step gate (R0/R1 only). |
| L2 | `gate_meta5_only` | Descriptive single-step gate (R0/R2 only). |
| O1 | `best_rung_oracle` | Report-only reference-informed per-track best of {R0, R1, R2} per metric (best SNR, best EW-LSD). Diagnostic only, not deployable. |

No other profile, threshold, feature or gate may be added after scoring
starts.

## 6. Evaluation and statistics

- Run one evaluation pass only after this protocol and
  [`research/models/rulenet/safe_ladder.py`](../models/rulenet/safe_ladder.py)
  are committed. Before the pass, `selfcheck` must pass: C7 zero fusion
  matches B0 within 1e-6 dB; C8 magnitude bounds and weighted-blend identity
  pass; ladder construction and gate selection are deterministic. The
  self-check output is recorded and contains no validation metrics.
- Metrics are the existing project metrics: aligned 48 kHz stereo decode,
  full-band SNR and EW-LSD at or below 20 kHz with the usual per-track global
  gain match. Also record sample peak, 4x-upsampled true peak and clipped
  sample share above 0.99 for each output, and the C8 magnitude-bound result.
- Selection and metrics: per track, compute `S` from copies only, apply the
  gates, then evaluate the selected profile. For the gate arms, the output is
  the already-evaluated profile for the selected rung. The reference is used
  only for metrics, never for selection.
- Statistics use recording groups as clusters (25 entries, 19 groups). For
  each arm report per-track paired deltas vs B0, mean, median, worst value
  (minimum ΔSNR, maximum ΔEW-LSD), SNR wins, EW-LSD wins, both-metric wins,
  and 95% percentile recording-group bootstrap CIs from 2000 resamples with
  seed 20261228 (sampling groups with replacement and keeping all entries of
  each sampled group). Also report descriptive per-source means
  (controlled/open/extra) without separate claims.
- Report paired differences between `gate_three` and each fixed rung
  (`gate_three - fc4000`, `gate_three - meta5`) for mean SNR and mean EW-LSD
  with 95% group-bootstrap CIs from the same resampled groups.
- Report every one of the 25 entries. No outlier removal, post-hoc shrink,
  subgroup choice or re-run is allowed. The locked TVLocal-38 `U_direct` test
  is not run or reused.

## 7. Predeclared wording rules

The primary candidate is `gate_three`. It is called **supported on
validation** only if all of these conditions hold on the full 25 validation
entries:

1. Mean ΔSNR > 0 and its 95% group-bootstrap CI lower bound is > 0.
2. Mean ΔEW-LSD < 0 and its 95% group-bootstrap CI upper bound is < 0.
3. Both-metric wins on at least **15/25** entries.
4. No track breach: every track has ΔSNR >= -0.50 dB and ΔEW-LSD <= +0.020 dB.
5. No group breach: every recording group has mean ΔSNR >= -0.25 dB and mean
   ΔEW-LSD <= +0.010 dB.

If any condition fails, the result is reported as **not supported**.
Separately, the report says **selection adds value over the fixed rungs** only
if `gate_three` has higher mean SNR and lower mean EW-LSD than both `fc4000`
and `meta5`, and both paired group-bootstrap CIs exclude zero in the better
direction; otherwise it says **not established**. Descriptive gates L1/L2 and
the report-only oracle O1 cannot substitute for `gate_three` and cannot
receive a supported label. A result of "supported on validation" is still
exploratory and is not a production promotion.

## 8. Start conditions and prohibitions

Do not run `evaluate` until all of these are true:

- [ ] This protocol is committed to git.
- [ ] `research/models/rulenet/safe_ladder.py` is committed.
- [ ] `selfcheck` passes and is recorded.
- [ ] No validation metric for this study has been computed before the code
      commit.
- [ ] The locked `U_direct` test and any fresh test audio are untouched.

After the first validation metric is computed, no arm, profile, threshold,
metric, score component, statistic or interpretation rule may be added or
changed. A change requires a new dated protocol committed before any scoring;
the old protocol stays in git. Results are written to
`research/experiments/safe-ladder-results.json` and the report to
`research/experiments/safe-ladder.md`; checkpoints, audio and local paths stay
out of git.
