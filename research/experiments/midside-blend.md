# Mid/Side vs Left/Right frozen-rule fusion (H5 exploratory test)

Date: 2026-12-28. Status: exploratory only; no promotion. Production stays on `presets/rule-v1.json`.

## Question

Does applying the frozen spectral-weighted rule independently to Mid and Side stereo channels beat the same rule applied in Left/Right? This is hypothesis H5 in `research/paper.md`: AAC and Opus can treat stereo information differently, so M/S reconstruction may preserve imaging or detail better than L/R blending.

## Data and method

- **Real songs:** six full-length songs from the real study, platform fmt140 AAC and fmt251 Opus copies, aligned to each other as in the tracked rule run. Tracked L/R baseline values come from `experiments/real/results.json`.
- **Open clips:** 50 open-license FLAC clips, first 20 s, ffmpeg AAC 128k + libopus 128k direct copies, 29 recording groups (`research/open/open-corpus.json`). Tracked L/R baseline values come from `research/experiments/open-set-results.json`.
- **Frozen rule math:** equal-weight `spectral-weighted` fusion per STFT bin (2048 sample Hann window, hop 512, 48 kHz): output magnitude `(m_aac^2 + m_opus^2) / (m_aac + m_opus)` and the unit phase of `S_aac + S_opus` (fallback to the larger-magnitude copy where the phase sum is near zero). This matches `src/fuse.rs::fuse_weighted` with equal weights and `audio_eval.fuse_spectral_weighted` with unit weight arrays.
- **M/S variant:** for each aligned copy, `M = (L + R)/sqrt(2)` and `S = (L - R)/sqrt(2)`. The same rule is applied independently to AAC_M + Opus_M and AAC_S + Opus_S. The fused channels are converted back with `L = (M + S)/sqrt(2)` and `R = (M - S)/sqrt(2)`. Alignment is shared with the L/R baseline, so only the fusion domain changes.
- **Metrics:** existing WaveLoom full-band stereo SNR (dB) and mid-channel EW-LSD <=20 kHz (dB), with alignment to the reference and one per-track global gain match, identical to the tracked rule evaluation. Outputs are not peak-guarded; SNR and EW-LSD are gain-invariant.
- **Paired deltas:** M/S minus L/R. Positive ΔSNR is better; negative ΔLSD is better. The open-set 95% CIs resample recording groups (2000 resamples, seed 20261228). Real-song results have six tracks and no CI.

## Baseline reproduction check

The L/R path in this script reproduces the tracked frozen-rule values: six real songs max |ΔSNR| 0.000000 dB and max |ΔLSD| 0.000001 dB; 50 open clips max |ΔSNR| 0.000001 dB and max |ΔLSD| 0.000000 dB (50/50 open and 6/6 real within 0.001 dB on both metrics).

For `commons_redwing_dobro`, the cached copies did not match the tracked open-study encoding (the source reference is mono and the cached copies used a different mono-to-stereo upmix). The script regenerated that pair from the reference with the official open-study ffmpeg arguments; the L/R baseline then matched and the reported M/S result uses the regenerated pair.

## Real songs (full length, n = 6)

| Song | ID | L/R SNR | M/S SNR | ΔSNR (M/S−L/R) | L/R EW-LSD | M/S EW-LSD | ΔEW-LSD (M/S−L/R) |
|---|---|---:|---:|---:|---:|---:|---:|
| Solo Dolo (Nightmare) | `9f0iRfOBb6A` | 26.039 | 25.950 | -0.089 | 0.2248 | 0.2217 | -0.0030 |
| Bully | `OrhLn2XjMa8` | 19.482 | 19.449 | -0.033 | 0.5614 | 0.5468 | -0.0146 |
| Kaancepts 2 | `RJzS9DuzalA` | 18.385 | 18.302 | -0.083 | 0.9535 | 0.9542 | +0.0007 |
| American Kids | `U0jcdVHbgcM` | 13.871 | 13.860 | -0.010 | 0.8994 | 0.8965 | -0.0030 |
| Water (feat. ZOHARA) | `V2uscv1zIds` | 23.937 | 23.837 | -0.101 | 0.2812 | 0.2755 | -0.0057 |
| Emergence | `Y9CSY2Yu94Q` | 20.057 | 20.029 | -0.029 | 0.4668 | 0.4565 | -0.0103 |

- **Mean:** L/R 20.295 dB SNR / 0.5645 dB EW-LSD; M/S 20.238 dB SNR / 0.5585 dB EW-LSD; mean ΔSNR -0.057 dB, mean ΔEW-LSD -0.0060 dB.
- **Wins:** M/S better SNR on 0/6, better EW-LSD on 5/6, both on 0/6. Worst ΔSNR -0.101 dB; worst ΔEW-LSD +0.0007 dB.

## Open-license clips (first 20 s, n = 50, 29 groups)

| Metric | L/R mean | M/S mean | Mean delta (M/S−L/R) | 95% group CI | Median delta | M/S wins |
|---|---:|---:|---:|---|---:|---:|
| SNR dB | 26.955 | 26.872 | -0.084 | [-0.155, -0.044] | -0.022 | 14/50 |
| EW-LSD dB (lower better) | 0.2678 | 0.2604 | -0.0074 | [-0.0115, -0.0047] | -0.0039 | 48/50 |

Both metrics improve on 13/50 clips. Worst ΔSNR -0.644 dB; worst ΔEW-LSD +0.0005 dB.

Largest open-clip SNR losses for M/S:

| Track | Group | ΔSNR | ΔEW-LSD |
|---|---|---:|---:|
| `commons_satie_gymnopedie3` | Michael Laucke | -0.644 | -0.0012 |
| `ia_chump_change_footage` | Chump Change | -0.521 | -0.0064 |
| `commons_nachtwaechterlied` | Flopinot2012 | -0.501 | -0.0008 |
| `ia_88_diagrams_left_right` | 88 Diagrams | -0.341 | -0.0042 |
| `ia_psychosid_lit` | Tobias Peterson | -0.313 | -0.0096 |

Largest open-clip EW-LSD regressions for M/S:

| Track | Group | ΔSNR | ΔEW-LSD |
|---|---|---:|---:|
| `ia_gurdonark_rosevere_blooming_flower` | Gurdonark and Lee Rosevere | +0.026 | +0.0005 |
| `ia_circulatory_system_0707` | The Circulatory System | -0.015 | +0.0001 |
| `ia_lezet_a_bubble_of_hostility` | Lezet | -0.080 | -0.0000 |
| `commons_redwing_dobro` | Ragesoss | -0.003 | -0.0000 |
| `ia_yukiga_futte_uresii_nuuoonnuo` | Yukiga Futte Uresii | +0.038 | -0.0008 |

## Interpretation

On the open-license clips, M/S lowers mean SNR by 0.084 dB (95% group CI for the delta [-0.155, -0.044]) while it lowers mean EW-LSD by 0.0074 dB (group CI [-0.0115, -0.0047]). M/S wins SNR on 14/50, EW-LSD on 48/50 and both metrics on 13/50.

On the six real songs, M/S changes SNR by -0.057 dB (0/6 SNR wins) and EW-LSD by -0.0060 dB (5/6 EW-LSD wins; 0/6 both wins).

Because M/S does not improve both metrics, this simple frozen-rule M/S transform does not support H5. EW-LSD is measured on the mid channel; M/S applies the rule directly to mid, so the small EW-LSD gain is partly expected from the metric geometry and does not show better stereo fidelity. Other M/S designs remain untested: fusing mid only, independent per-channel alignment, phase-aware side handling or learned weights.

## Limits

- Exploratory: the same 50 open clips have been used in several earlier analyses; this is not a fresh held-out test, and the six real songs were inspected in earlier rounds.
- Only one stereo transform and one rule curve/weighting are tested. The M/S transform is applied after the copies are aligned in L/R; alternative alignment or gain handling is not explored.
- Metrics are waveform SNR and spectral EW-LSD. EW-LSD is computed on the mid channel, which favors any transform that fuses mid directly. There is no listening test, so no claim is made about perceived stereo imaging or audio quality.
- Only one AAC + Opus pair is tested (platform fmt140/fmt251 for real songs; ffmpeg AAC 128k + libopus 128k for open clips).

## Files and reproduction

- Code: `research/scripts/midside_blend.py`
- Per-track rows and summaries: `research/experiments/midside-blend-results.json`

Run from the repository root with local-only audio directories:

```bash
python research/scripts/midside_blend.py \
  --real-dir experiments/real \
  --open-raw <open-flac-dir> \
  --open-cache <open-encoded-cache-dir> \
  --out-json research/experiments/midside-blend-results.json \
  --out-md research/experiments/midside-blend.md
```
