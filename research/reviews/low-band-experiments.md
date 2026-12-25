# R3 — Low-band raw-AAC blend experiment

Reviewer branch: `review/low-band-experiments`  
Date: 2026-12-25  
Data: `research/experiments/low-band-results.json`

## Question

The earlier filtered-band study suggested the frozen rule blend underweights raw
YouTube AAC in the low band. This experiment tests whether replacing part of
the rule blend with raw fmt140 AAC improves full-song SNR gain and EW-LSD
(≤20 kHz) on the six real songs.

## Method

- Baseline: frozen rule blend (`presets/rule-v1.json`) from fmt140 AAC then
  fmt251 Opus, generated with the new production binary.
- Low-band source: raw `fmt140.m4a`, aligned to the baseline and gain-matched
  with one least-squares gain (`dsp::optimal_gain`) before band mixing.
- Mix: production `audio-reconstruct blend --config CFG` with a
  `band-weighted` config. Below the cutoff: raw AAC weight 1 (or partial weight
  at 500 Hz); above the cutoff: baseline weight 1. Crossover width 60 Hz.
- Cutoffs: 100, 150, 250, 350, 500, 750, 1000, 1500, 2000 Hz.
  Partial weights at 500 Hz: 25% and 50% raw AAC.
- Scoring: `audio_reconstruct::metrics::evaluate` (full song, project aligner,
  one least-squares gain, SNR gain, EW-LSD ≤20 kHz), plus peak and share of
  samples above 0.99.
- Baseline check: all six re-scored baselines match
  `experiments/real/results.json` to 6 decimals and keep the same lags.

## Results

Mean over the six songs; Δ is versus the rule baseline (20.295 dB SNR /
0.565 dB LSD).

| Variant | Mean SNR | Mean LSD | Δ SNR | Δ LSD | Median Δ SNR | Median Δ LSD | Both wins |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rule baseline | 20.295 | 0.565 | — | — | — | — | — |
| raw AAC below 100 Hz | 20.545 | 0.560 | +0.250 | −0.0050 | +0.207 | −0.0053 | 5/6 |
| raw AAC below 150 Hz | 20.596 | 0.558 | +0.300 | −0.0068 | +0.257 | −0.0073 | 5/6 |
| raw AAC below 250 Hz | 20.661 | 0.555 | +0.366 | −0.0093 | +0.318 | −0.0097 | 5/6 |
| raw AAC below 350 Hz | 20.709 | 0.553 | +0.414 | −0.0110 | +0.361 | −0.0115 | 5/6 |
| raw AAC below 500 Hz | 20.764 | 0.552 | +0.469 | −0.0128 | +0.396 | −0.0138 | 5/6 |
| raw AAC below 750 Hz | 20.821 | 0.550 | +0.525 | −0.0142 | +0.435 | −0.0164 | 5/6 |
| **raw AAC below 1000 Hz** | **20.832** | **0.550** | **+0.537** | **−0.0140** | **+0.440** | **−0.0158** | **5/6** |
| raw AAC below 1500 Hz | 20.735 | 0.557 | +0.439 | −0.0073 | +0.275 | −0.0099 | 4/6 |
| raw AAC below 2000 Hz | 20.533 | 0.572 | +0.237 | +0.0071 | +0.052 | +0.0018 | 2/6 |
| 25% raw AAC below 500 Hz | 20.534 | 0.557 | +0.239 | −0.0071 | +0.195 | −0.0080 | 5/6 |
| 50% raw AAC below 500 Hz | 20.701 | 0.553 | +0.406 | −0.0116 | +0.330 | −0.0131 | 5/6 |

Per-song deltas for the best fixed cutoff (1000 Hz), SNR / LSD:

| Song | Δ SNR (dB) | Δ LSD (dB) | Both? |
|---|---:|---:|---|
| `9f0iRfOBb6A` | +1.279 | −0.0164 | yes |
| `OrhLn2XjMa8` | +0.478 | −0.0223 | yes |
| `RJzS9DuzalA` | −0.274 | −0.0004 | no |
| `U0jcdVHbgcM` | +0.136 | −0.0121 | yes |
| `V2uscv1zIds` | +1.201 | −0.0179 | yes |
| `Y9CSY2Yu94Q` | +0.401 | −0.0152 | yes |

The gain is not uniform: `9f0iRfOBb6A` and `V2uscv1zIds` gain most, while
`RJzS9DuzalA` loses SNR at every cutoff. All rows preserve the baseline lag
and have zero samples above 0.99; outputs peak near 0.98 because the CLI scales
peaks to avoid clipping.

## Leave-one-song-out cutoff selection

For each held-out song, I picked the cutoff among 100–2000 Hz with the highest
mean SNR delta on the other five songs, subject to mean LSD delta ≤ 0
(tie-break: lower LSD). Partial-weight variants were excluded from selection.

The selector picks **1000 Hz in every fold**. Held-out mean delta is
**+0.537 dB SNR / −0.0140 dB LSD**, and 5/6 held-out songs win both metrics
(only `RJzS9DuzalA` loses SNR). This checks instability of the cutoff within
the same six songs; it is not an independent dataset.

## Important implementation bug

The new production `band-weighted` blend **does not gain-normalize inputs**.
Blending the rule blend with raw AAC directly produced a much worse result on
`9f0iRfOBb6A`: SNR 23.751519 dB / LSD 0.476633 dB versus baseline 26.039193 /
0.224761. Pre-scaling raw AAC to the baseline with one least-squares gain fixed
it (27.108170 / 0.210671). All sweep results above use that gain-match
workaround. The CLI should align and gain-match sources before band-weighted
mixing; until then, a production preset using band weights is unsafe.

## Caveats

- Same six real songs, single platform, one reference set; cutoffs were swept
  and selected on this small set. Leave-one-out only tests cutoff stability.
- Metrics only. No blind listening test, no clipping in outputs, and EW-LSD
  stops at 20 kHz.
- The baseline itself was produced by the new production binary, but it matched
  the saved project baseline to six decimals.
- `RJzS9DuzalA` is a consistent SNR loser; a per-song gate or quality
  predictor would be needed before using this broadly.

## Recommendation

Do not auto-promote yet. The raw-AAC low-band result is strong and consistent
enough to justify a production candidate config around **750–1000 Hz** once
the CLI gain-matching bug is fixed. Validate it on a held-out open/synthetic
set and a larger song set first. Keep the 2000 Hz upper end and model air-band
add-ons out. If a fixed config must be chosen now, **1000 Hz** has the best mean
both-metric result, with the `RJzS9DuzalA` risk stated plainly.
