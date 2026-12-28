# Conservative fallback and small safe candidate ladder: validation-only exploratory result

Date: 2026-12-28. Protocol: [`safe-ladder-predeclared-20261228.md`](safe-ladder-predeclared-20261228.md). Results JSON: [`safe-ladder-results.json`](safe-ladder-results.json). Code: [`research/models/rulenet/safe_ladder.py`](../models/rulenet/safe_ladder.py).

## Outcome

- **Primary gate label: not supported.** `L0_gate_three` uses the frozen rule as the default, fixed `fc4000` for 1.0 <= S < 3.0 dB, and fixed `meta5` for S >= 3.0 dB. S is a reference-free copy-only low-vs-high band energy score.
- **Selection adds value over fixed rungs: not established.**
- Primary `L0_gate_three` on 25 validation entries / 19 groups: mean ΔSNR **+0.0201 dB** (95% group CI [+0.0000, +0.0681]), mean ΔEW-LSD **-0.00042 dB** (CI [-0.0013, +0.0000]), both-metric wins **2/25**, worst ΔSNR +0.0000 dB / worst ΔEW-LSD +0.00000 dB.
- Selection counts (gate_three): {'rule': 23, 'fc4000': 2, 'meta5': 0}.
- This is exploratory validation-only evidence. It is not a promotion and does not validate the corrected TVLocal loop on fresh data. Production stays on `presets/rule-v1.json`. No listener responses exist; no `U_platform` stratum exists; the locked TVLocal-38 `U_direct` test was not re-run.

## Validation summaries

Delta is versus B0 frozen rule on the same audio. Positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% recording-group percentile bootstraps (2000 resamples, seed 20261228).

| Arm | Mean ΔSNR dB [group CI] | Mean ΔEW-LSD dB [group CI] | Both wins | SNR wins | EW-LSD wins | Worst ΔSNR / ΔEW-LSD |
|---|---|---|---:|---:|---:|---|
| B0 frozen rule | +0.0000 [+0.0000, +0.0000] | +0.00000 [+0.00000, +0.00000] | 0/25 | 0 | 0 | +0.0000 / +0.00000 |
| B1 fc4000 fixed | +0.1124 [+0.0489, +0.2017] | -0.00548 [-0.00957, -0.00256] | 22/25 | 22 | 24 | -0.1791 / +0.00841 |
| B2 meta5 fixed | +0.4940 [+0.1579, +1.0902] | -0.00435 [-0.01126, +0.00073] | 9/25 | 14 | 9 | -0.1678 / +0.00966 |
| B3 spectral average (descriptive) | +0.2101 [+0.1359, +0.2755] | +0.01130 [+0.00442, +0.02156] | 10/25 | 25 | 10 | +0.0350 / +0.05802 |
| **L0 gate_three (primary)** | +0.0201 [+0.0000, +0.0681] | -0.00042 [-0.00125, +0.00000] | 2/25 | 2 | 2 | +0.0000 / +0.00000 |
| L1 gate_fc4000_only (descriptive) | +0.0201 [+0.0000, +0.0681] | -0.00042 [-0.00125, +0.00000] | 2/25 | 2 | 2 | +0.0000 / +0.00000 |
| L2 gate_meta5_only (descriptive) | +0.0000 [+0.0000, +0.0000] | +0.00000 [+0.00000, +0.00000] | 0/25 | 0 | 0 | +0.0000 / +0.00000 |
| O1 best rung oracle (report-only) | +0.5563 [+0.2377, +1.1227] | -0.00941 [-0.01580, -0.00498] | 24/25 | 24 | 24 | +0.0000 / +0.00000 |

## Predeclared wording checks

- `mean_d_snr_gt_0`: pass
- `snr_ci_lower_gt_0`: fail
- `mean_d_lsd_lt_0`: pass
- `lsd_ci_upper_lt_0`: fail
- `both_wins_ge_15`: fail
- `no_failure_margin_breach`: pass
- failure-margin breaches: 0

## Paired comparisons

- `gate_three_minus_fc4000`: mean SNR difference -0.0923 dB (CI [-0.1700, -0.0349]), mean EW-LSD difference +0.00507 dB (CI [+0.00216, +0.00918]), SNR wins 3/25, EW-LSD wins 1/25.
- `gate_three_minus_meta5`: mean SNR difference -0.4738 dB (CI [-1.0556, -0.1466]), mean EW-LSD difference +0.00393 dB (CI [-0.00097, +0.01078]), SNR wins 11/25, EW-LSD wins 16/25.

## Per-track results

| Track | Group | Source | S dB | gate_three rung | ΔSNR dB | ΔEW-LSD dB |
|---|---|---|---:|---|---:|---:|
| cand_test_the-easton-ellises-falcon-69 | cand_test_the-easton-ellises-falcon-69 | controlled_val | +0.26 | rule | +0.0000 | +0.00000 |
| train_alexander-ross-goodbye-bolero | train_alexander-ross-goodbye-bolero | controlled_val | +0.54 | rule | +0.0000 | +0.00000 |
| train_lushlife-toynbee-suite | train_lushlife-toynbee-suite | controlled_val | +1.84 | fc4000 | +0.0538 | -0.00261 |
| train_music-delta-country1 | train_music-delta-country1 | controlled_val | +0.74 | rule | +0.0000 | +0.00000 |
| train_night-panther-fire | train_night-panther-fire | controlled_val | +0.43 | rule | +0.0000 | +0.00000 |
| commons_arirang_2021 | Yoon Do-hyun et al. | open_val | +0.20 | rule | +0.0000 | +0.00000 |
| commons_asari_love_song | Kitty | open_val | +0.38 | rule | +0.0000 | +0.00000 |
| commons_bach_goldberg_aria | Kimiko Ishizaka | open_val | -0.17 | rule | +0.0000 | +0.00000 |
| commons_redwing_dobro | Ragesoss | open_val | -0.26 | rule | +0.0000 | +0.00000 |
| extra_m040 | Brahms_SymphonyNo.1inCMinor | extra_val | -0.12 | rule | +0.0000 | +0.00000 |
| extra_m041 | Brahms_SymphonyNo.1inCMinor | extra_val | -0.12 | rule | +0.0000 | +0.00000 |
| extra_m042 | Brahms_SymphonyNo.1inCMinor | extra_val | -0.44 | rule | +0.0000 | +0.00000 |
| extra_m043 | Brahms_SymphonyNo.1inCMinor | extra_val | -0.15 | rule | +0.0000 | +0.00000 |
| extra_m075 | Mozart_StringQuartetNo.15inDMinorK421 | extra_val | -0.35 | rule | +0.0000 | +0.00000 |
| extra_m076 | Mozart_StringQuartetNo.15inDMinorK421 | extra_val | -0.54 | rule | +0.0000 | +0.00000 |
| extra_m077 | Mozart_StringQuartetNo.15inDMinorK421 | extra_val | -0.31 | rule | +0.0000 | +0.00000 |
| extra_m078 | Mozart_StringQuartetNo.15inDMinorK421 | extra_val | -0.66 | rule | +0.0000 | +0.00000 |
| extra_xm023 | Sherman M4 | extra_val | +0.59 | rule | +0.0000 | +0.00000 |
| extra_xm072 | WG01 | extra_val | +0.84 | rule | +0.0000 | +0.00000 |
| extra_xm078 | Justin Wierbonski | extra_val | +0.53 | rule | +0.0000 | +0.00000 |
| extra_xm089 | ky green | extra_val | +1.68 | fc4000 | +0.4499 | -0.00783 |
| extra_xm106 | Club Sonoro Deportivo | extra_val | +0.49 | rule | +0.0000 | +0.00000 |
| extra_xm112 | Northrhine Westphalia | extra_val | -0.10 | rule | +0.0000 | +0.00000 |
| extra_xm116 | Hama Yoko & Ethnomite Pux | extra_val | +0.46 | rule | +0.0000 | +0.00000 |
| extra_xm125 | "Chiaki Nanami" | extra_val | -0.16 | rule | +0.0000 | +0.00000 |

## Safety checks and limits

- C7 zero fusion max absolute difference: 0.00e+00 dB (passed: True).
- C8 magnitude-bound max excess: 9.54e-07 (passed: True).
- Every candidate output is a bounded blend of the two input copies; selection uses copies only and never reads the reference.
- Validation was already exposed during TVLocal-38 design. Thresholds and profiles are fixed; no tuning, outlier removal, subgroup choice or re-run is allowed.
- Validation set was exposed during TVLocal-38 design; exploratory, not blind confirmation.
- No locked U_direct test rerun; no fresh test or U_platform stratum; no listening test.
- Fixed thresholds and profiles are predeclared; no post-hoc tuning is allowed.
- Results cannot promote any model; production stays on presets/rule-v1.json.

