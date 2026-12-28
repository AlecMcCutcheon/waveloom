# TVLocal-38 validation-only diagnostics: feature ablation, block duration and weight smoothness

Date: 2026-12-28. Protocol: [`rulenet-timevarying-diagnostics-predeclared-20261228.md`](rulenet-timevarying-diagnostics-predeclared-20261228.md).
Checks: [`rulenet-timevarying-diagnostics-checks.json`](rulenet-timevarying-diagnostics-checks.json). Results JSON: [`rulenet-timevarying-diagnostics-results.json`](rulenet-timevarying-diagnostics-results.json).
Code: [`research/models/rulenet/tvlocal_diagnostics.py`](../models/rulenet/tvlocal_diagnostics.py). Code commit: `e751cf929d97fd36c3f79f01c38c947b6bbe1bd4`.

## Scope and status

- This is a **validation-only exploratory diagnostic**. It uses the 25 validation entries (19 recording groups) and the 775 training entries (148 groups); zero group overlap. Validation was exposed during TVLocal-38 design, so these are not blind confirmation.
- No untouched test set was unlocked, decoded for features or scored. The closed `U_direct` test was **not** re-run. No production promotion is claimed; production stays on `presets/rule-v1.json`.
- All arms and checks in the predeclared protocol ran once as specified; no arm was dropped. D1-D7 checks: **passed**.

## Pre-run checks D1-D7 and split audit

| Check | Result | Key numbers |
|---|---|---|
| D1 frames-based K, no alignment | pass | source frames 1876; grid K 40; eval blocks 40 |
| D2 all blocks applied/time-aligned | pass | middle block changed only own 47 frames; last block changed only own 47 frames |
| D3 band alignment | pass | 28 non-empty bands; 0 outside-band leaks |
| D4 feature parity | pass | max abs diff 0 (limit 1e-5) |
| D5 no-generation bounds (C8) | pass | max magnitude excess 1.16e-10 |
| D6 zero baseline (C7) | pass | max diff 0 dB |
| D7 archived reference reproduction | pass | recomputed +0.7637 dB / -0.01671 dB, 24/25 both |

Split audit: 775 training entries / 148 groups, 25 validation entries / 19 groups, group overlap 0. Extra block-duration feature shapes: pass.

Metrics are aligned 48 kHz stereo, full-band SNR and EW-LSD <=20 kHz with per-track global gain match. Delta is versus frozen rule B0 on the same validation entries; positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% recording-group percentile bootstraps (2000 resamples, seed 20261228). For trained arms the selected scale is used in comparisons; scale 1.0 values are listed below each table and full summaries (median, worst, SNR wins, EW-LSD wins, both wins, both scales) are in the results JSON. The archived full-38 candidate (BF=47, lambda_time=0.02, scale 1.0) and existing C1/C2 validation rows are reused unchanged; D7 confirms the archived candidate numbers.

## Feature-group ablation (BF=47)

| Arm | Features | Scale | Mean ΔSNR dB [CI] | Mean ΔEW-LSD dB [CI] | Both wins | Loss ΔSNR / loss ΔEW-LSD [CI] | Wording |
|---|---|---:|---|---|---:|---|---|
| REF full-38 | L+S+B (38) | 1.0 | **+0.7637** [+0.4937, +1.2161] | **-0.01671** [-0.02523, -0.01060] | **24/25** | reference | - |
| ABL-Lminus | S+B (31) | 1 | +0.6816 [+0.4026, +1.1146] | -0.01312 [-0.02132, -0.00720] | 20/25 | +0.0821 [+0.0314, +0.1429] / +0.00359 [+0.00171, +0.00596] | **not established** |
| ABL-Sminus | L+B (21) | 1 | +0.6500 [+0.4032, +1.0692] | -0.01334 [-0.02074, -0.00786] | 22/25 | +0.1136 [+0.0556, +0.2050] / +0.00336 [+0.00148, +0.00629] | **contributing** |
| ABL-Bminus | L+S (24) | 1 | +0.6405 [+0.3989, +1.0238] | -0.01474 [-0.02185, -0.00968] | 24/25 | +0.1232 [+0.0496, +0.2259] / +0.00197 [-0.00074, +0.00584] | **contributing** |
| ABL-Sonly | S (17) | 1 | +0.4104 [+0.2088, +0.7243] | -0.00714 [-0.01314, -0.00230] | 19/25 | +0.3533 [+0.2133, +0.5557] / +0.00957 [+0.00439, +0.01730] | **contributing** |

Scale 1.0 mean ΔSNR / ΔEW-LSD: ABL-Lminus +0.6816 / -0.01312; ABL-Sminus +0.6500 / -0.01334; ABL-Bminus +0.6405 / -0.01474; ABL-Sonly +0.4104 / -0.00714.

Wording rule: a feature group is **contributing** only if removing it lowers mean ΔSNR by at least 0.10 dB or raises mean ΔEW-LSD by at least 0.005 dB versus full-38 and the paired 95% group CI of that loss excludes zero. Single-group references are descriptive only: C1 `ctrl_tv7` (L only) +0.5280 dB / -0.01209 dB, 23/25 both; C2 `ctrl_tv14` (B only) +0.4206 dB / -0.01084 dB, 16/25 both (values from the archived validation results, not retrained).

## Block duration (all 38 features, lambda_time=0.02)

| Arm | BF (seconds) | Scale | Mean ΔSNR dB [CI] | Mean ΔEW-LSD dB [CI] | Both wins | Gain ΔSNR / gain ΔEW-LSD vs BF=47 [CI] | Wording |
|---|---:|---:|---|---|---:|---|---|
| REF BF=47 | 47 (0.5) | 1.0 | **+0.7637** [+0.4937, +1.2161] | **-0.01671** [-0.02523, -0.01060] | **24/25** | reference | - |
| BF-12 | 12 (0.128) | 1 | +0.8359 [+0.5541, +1.2923] | -0.01865 [-0.02722, -0.01247] | 25/25 | +0.0722 [+0.0411, +0.1175] / +0.00194 [+0.00084, +0.00341] | **not supported** |
| BF-23 | 23 (0.245) | 1 | +0.7802 [+0.5063, +1.2306] | -0.01774 [-0.02609, -0.01165] | 25/25 | +0.0165 [-0.0066, +0.0431] / +0.00104 [+0.00020, +0.00188] | **not supported** |
| BF-94 | 94 (1.003) | 1 | +0.7334 [+0.4664, +1.1807] | -0.01586 [-0.02397, -0.01008] | 24/25 | -0.0302 [-0.0545, -0.0112] / -0.00084 [-0.00180, -0.00021] | **not supported** |
| BF-188 | 188 (2.005) | 1 | +0.6855 [+0.4078, +1.1380] | -0.01463 [-0.02241, -0.00924] | 24/25 | -0.0781 [-0.1480, -0.0248] / -0.00208 [-0.00508, -0.00017] | **not supported** |

Scale 1.0 mean ΔSNR / ΔEW-LSD: BF-12 +0.8359 / -0.01865; BF-23 +0.7802 / -0.01774; BF-94 +0.7334 / -0.01586; BF-188 +0.6855 / -0.01463.

Wording rule: a duration is **supported** only if mean ΔSNR is at least 0.10 dB higher and mean ΔEW-LSD at least 0.005 dB lower than BF=47, both paired 95% group CIs exclude zero in the better direction, and both-metric wins are at least 2 entries higher. Otherwise the next candidate keeps BF=47.

## Weight smoothness and map roughness

| Arm | Setting | Scale | Mean ΔSNR dB [CI] | Mean ΔEW-LSD dB [CI] | Both wins | Roughness mean / p95 | Gain ΔSNR / gain ΔEW-LSD vs ref [CI] | Wording |
|---|---|---:|---|---|---:|---|---|---|
| REF lambda_time=0.02 | trained, BF=47 | 1.0 | **+0.7637** [+0.4937, +1.2161] | **-0.01671** [-0.02523, -0.01060] | **24/25** | 0.1066 / 0.4676 | reference | - |
| SMOOTH-0.00 | trained lambda_time=0.00 | 1 | +0.7589 [+0.4884, +1.2167] | -0.01649 [-0.02495, -0.01048] | 24/25 | 0.1089 / 0.4829 | -0.0048 [-0.0192, +0.0069] / -0.00022 [-0.00072, +0.00010] | **no benefit** |
| SMOOTH-0.08 | trained lambda_time=0.08 | 1 | +0.7628 [+0.4891, +1.2147] | -0.01680 [-0.02532, -0.01064] | 24/25 | 0.1001 / 0.4302 | -0.0008 [-0.0082, +0.0092] / +0.00009 [-0.00022, +0.00046] | **no benefit** |
| SMOOTH-0.20 | trained lambda_time=0.20 | 1 | +0.7589 [+0.4873, +1.2138] | -0.01657 [-0.02503, -0.01053] | 24/25 | 0.0956 / 0.4032 | -0.0048 [-0.0138, +0.0027] / -0.00014 [-0.00050, +0.00014] | **no benefit** |
| INF-3 | inference [0.25,0.5,0.25] | 1 | +0.7566 [+0.4881, +1.2103] | -0.01643 [-0.02495, -0.01034] | 23/25 | 0.0686 / 0.2928 | -0.0071 [-0.0226, +0.0025] / -0.00028 [-0.00093, +0.00016] | **no benefit** |
| INF-5 | inference [0.1,0.2,0.4,0.2,0.1] | 1 | +0.7534 [+0.4845, +1.2082] | -0.01628 [-0.02476, -0.01027] | 23/25 | 0.0552 / 0.2240 | -0.0103 [-0.0312, +0.0035] / -0.00043 [-0.00133, +0.00017] | **no benefit** |

Scale 1.0 mean ΔSNR / ΔEW-LSD: SMOOTH-0.00 +0.7589 / -0.01649; SMOOTH-0.08 +0.7628 / -0.01680; SMOOTH-0.20 +0.7589 / -0.01657; INF-3 +0.7566 / -0.01643; INF-5 +0.7534 / -0.01628.

Roughness is mean |r(t+1,b) - r(t,b)| (and 95th percentile) of the selected r map over adjacent validation cells active in the reference (20 kHz band-block energy within 55 dB of track max). Wording rule: a smoothing setting is **supported** only if it raises mean ΔSNR and lowers mean ΔEW-LSD versus the reference, both paired 95% group CIs exclude zero in the better direction, and both-metric wins do not decrease. Otherwise report no benefit.

## What this does not show

- No arm promotes production; production stays on `presets/rule-v1.json`.
- Validation was already exposed during TVLocal-38 design. These diagnostics do not validate the corrected loop on locked data and do not reopen the closed `U_direct` test.
- No new untouched test, platform-copy stratum (`U_platform`) or blind listening result exists here; all remain required before a future promotion claim.
- No fallback or safe candidate ladder is tested here; that is a separate predeclared item.

