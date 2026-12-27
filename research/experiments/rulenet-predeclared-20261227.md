# Predeclared RuleNet shrink, regularization and encoder-augmentation test

Date: 2026-12-27. Status: locked before the training runs in this round.

## Why this test exists

Earlier RuleNet runs selected the 0.25× output shrink, the global-only ablation and a low-band teacher cutoff after looking at the six real songs. The open validation set was also not group-clean: 32 Musopen `Bach_GoldbergVariations` clips by Kimiko Ishizaka were in the extra training set even though Kimiko Ishizaka is in open validation. This protocol fixes the split, predeclares every candidate and selection rule, and tests encoder/platform augmentation and stronger output regularization without post-hoc tuning.

The six real songs have been seen in earlier rounds, so they remain an external check, not a blind holdout. A result on them cannot prove platform transfer; true confirmation still needs new platform copies of open-license recordings.

## Fixed data split

- Validation (25 entries from 19 groups; group-clean): 5 controlled dev tracks + 4 open-initial validation tracks + 16 extra validation tracks (from 18 held-out extra files in 10 extra groups; one deterministic clip per selected netlabel group is evaluated, all clips in the two selected Musopen groups are evaluated).
  - 5 controlled dev tracks (deterministic every-third split of controlled dev, unchanged).
  - 4 open-initial validation tracks: `commons_arirang_2021`, `commons_asari_love_song`, `commons_bach_goldberg_aria`, `commons_redwing_dobro`.
  - Extra validation (16 evaluated clips): all 8 clips in Musopen groups `Brahms_SymphonyNo.1inCMinor` and `Mozart_StringQuartetNo.15inDMinorK421`, plus one deterministic clip from each of 8 netlabel groups: `"Chiaki Nanami"`, `Club Sonoro Deportivo`, `Hama Yoko & Ethnomite Pux`, `Justin Wierbonski`, `Northrhine Westphalia`, `Sherman M4`, `WG01`, `ky green`.
- Every clip whose group is in validation is excluded from all training sources by `split_spec()` in `train_rulenet.py`; the code raises an error on any training/validation group overlap or extra clip without manifest provenance.
- Excluded from extra training: 40 Musopen clips (32 Kimiko Ishizaka Goldberg clips + 8 new validation clips) and 10 netlabel clips from the 8 new validation groups. Remaining extra training clips: 75 Musopen + 134 netlabel = 209, giving 718 extra training entries. The `base` arm has 775 training entries (controlled 40 + open-initial 17 + extra 718). The `aug` and `aug_reg` arms have 792 entries (controlled 40 + open-initial 34 + extra 718): the 17 extra open-initial entries are two augmented pairs per open-initial clip instead of one direct pair, and are part of the augmentation treatment.
- Locked final test sets: controlled test (15), open expansion (26), and the six real full songs (6). Open validation is now part of validation, not a test. The combined held-out clip test is controlled test + open expansion (41 clips; 38 without the three previously noted outliers).
- Extra clip groups come from `research/open/musopen-training-manifest.json` (`group` field) and `research/open/netlabels-extra-manifest.json`. Validation clips use only their existing direct 128/128 pair, first 20 s, fixed start 0.

## Predeclared arms

All arms use `RuleNetMulti` with hidden 384 (effective multi body width 192), 7 epochs, seed 20261226, batch size 8, learning-rate 1.2e-3 cosine schedule, residual bound ±0.25, teacher weight 0.2, teacher stride 16, teacher without the low-band candidate, 3 extra windows per Musopen clip, and feature noise 0.03.

| Arm | Encoder/platform augmentation | Dropout | AdamW weight decay | Output L2 (`--r-l2`) |
|---|---|---:|---:|---:|
| `base` | off | 0.20 | 2e-3 | 0.0015 |
| `aug` | on | 0.20 | 2e-3 | 0.0015 |
| `aug_reg` | on | 0.30 | 1e-2 | 0.2 |

Encoder/platform augmentation is used only for open-license training entries (open-initial training tracks and extra training clips). Controlled training pairs, validation pairs and all test pairs stay fixed. Six recipes are used:

| id | AAC | Opus | AAC gain | Opus gain |
|---:|---|---|---:|---:|
| 0 | native `aac`, 128k, 44.1 kHz | `libopus`, 128k, VBR on, audio | 1.00 | 1.00 |
| 1 | `libfdk_aac`, 96k, 44.1 kHz | `libopus`, 96k, VBR constrained, audio | 1.00 | 0.93 |
| 2 | native `aac`, 160k, 48 kHz, cutoff 16 kHz | `libopus`, 160k, VBR on, audio | 1.07 | 1.00 |
| 3 | `libfdk_aac`, 128k, 44.1 kHz | `libopus`, 128k, VBR on, VoIP application | 1.00 | 1.06 |
| 4 | native `aac`, 96k, 44.1 kHz, cutoff 15 kHz | `libopus`, 128k, VBR constrained, audio | 0.94 | 1.00 |
| 5 | `libfdk_aac`, 160k, 48 kHz | `libopus`, 160k, VBR off, audio | 1.00 | 1.00 |

Recipe assignment is deterministic: for extra clip sorted index `i` and window `w`, the two training pairs use recipes `(2*i + w) mod 6` and `(2*i + w + 1) mod 6`; for open-initial training clip sorted index `i`, the two pairs use `2*i mod 6` and `(2*i + 1) mod 6`. Cached encodes go in the local-only cache, never in git.

## Predeclared selection rule

1. Train all three arms on the fixed split. Checkpoint selection uses mean validation metric loss `-SNR + 25 * LSD` on the 25 validation entries, as in earlier runs.
2. For each arm, evaluate the saved checkpoint on the validation set with output shrink grid `r_scale ∈ {1.0, 0.75, 0.5, 0.35, 0.25}` (multiply predicted log-ratio by `r_scale`; no parameter change). Allowed inputs: validation only, no test or real-song results.
3. Validation score = mean `(-delta_SNR + 25 * delta_LSD)` = change in metric loss versus the frozen rule; lower is better. Pick the single lowest `(arm, r_scale)`. Ties go to the smaller `r_scale`, then arm order `base`, `aug`, `aug_reg`.
4. Freeze the selected arm and scale. Run one final evaluation on `ctrl_test`, `open_expansion` and `real` with that checkpoint and scale. No post-hoc shrink, global-only ablation, outlier removal or threshold changes are allowed in this selection. Report per-set means, 95% track CIs, group CIs where available, both-metric wins and worst cases.
5. The candidate is not promoted by this test alone. Promotion still needs a predeclared test on independent real platform copies that confirms both SNR and EW-LSD improvements with no bad tone or waveform regressions.

## Reproduction

After the runs, the exact commands and results are recorded in `research/experiments/rulenet-large.md` and `research/experiments/rulenet-large-results.json` under a new follow-up block. Checkpoints, audio and local paths stay out of git.
