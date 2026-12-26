# Blend presets

`audio-reconstruct blend --config FILE [--out FILE] [--flac] input...`

Inputs are decoded to 48 kHz stereo and aligned before blending. `average` uses
equal waveform averaging with no config file.

## `rule-v1.json`

The frozen simple rule blend. Pass the YouTube AAC copy first and the YouTube
Opus copy second:

```bash
audio-reconstruct blend --config presets/rule-v1.json --out blended.wav \
  song.fmt140.m4a song.fmt251.webm
```

## Band-weighted configs

`method: "band-weighted"` selects per-band relative weights. Bands must start at
0 Hz, meet without gaps and cover through 24 kHz. Each band has one weight per
input, in input order. Weights are normalized across inputs. `crossover_hz`
sets a smooth transition centered on each band edge; it must be no wider than
the narrowest band.

```json
{
  "version": 1,
  "name": "low-band-example",
  "method": "band-weighted",
  "sources": ["fmt140 AAC", "fmt251 Opus"],
  "crossover_hz": 100,
  "bands": [
    {"low_hz": 0, "high_hz": 500, "weights": [1, 0]},
    {"low_hz": 500, "high_hz": 24000, "weights": [0, 1]}
  ]
}
```

Other valid whole-file methods are `waveform-avg`, `spectral-avg`,
`spectral-weighted`, `spectral-median` and `spectral-fuse`, with optional
`weights` (one per input; default equal).

## Weights and gain matching

Weight semantics:

- Whole-file weighted methods (`spectral-weighted`, `spectral-avg`,
  `spectral-median`, `spectral-fuse`) take one positive reliability weight per
  input in input order; weights are normalized and applied to spectral
  magnitudes. `waveform-avg` takes the same weights and applies them to samples.
  Weights are not gain estimates.
- `band-weighted` takes one weight per input in each band; weights are
  normalized per band.
- Band-weighted blending gain-matches every input to source 0 before mixing
  (one least-squares gain per input, `dsp::optimal_gain`). This was fixed after
  reviewer R3 found that direct band-weighted mixing skipped the gain step.
- Whole-file fusion does **not** apply per-input gain matching: aligned inputs
  are fused as decoded. This is the historical policy, and `presets/rule-v1.json`
  depends on it. An explicit `gain_match` option is not implemented; ARCH-005
  is documented but open.

The frozen `rule-v1.json` uses whole-file `spectral-weighted` fusion and is
unchanged.

## Exploratory candidate (tested, not promoted)

A raw-AAC low-band candidate uses the raw fmt140 AAC copy below 1000 Hz and the
rule blend above it. With gain-matched inputs this gave +0.537 dB mean SNR and
−0.0140 dB mean EW-LSD over six real songs (5/6 both-metric wins), with
leave-one-song-out selection picking 1000 Hz in every fold. The cutoffs were
tuned on those six songs, so a predeclared held-out test ran at 1000 Hz on 30
controlled MUSDB18 tracks (15 dev / 15 test, first 20 s). It lost on both
metrics: ΔSNR −0.949 dB (track-clustered 95% CI −1.259 to −0.655), ΔEW-LSD
+0.0594 dB (CI 0.0483 to 0.0724), 0/30 both-metric wins; test split ΔSNR
−1.011 dB. Every cutoff hurt tone error. On 24 independent open-license tracks
the 1000 Hz variant also lost: ΔSNR −1.208 dB (track CI −1.632 to −0.688,
group CI −1.705 to −0.086), ΔEW-LSD +0.0568 dB (track CI 0.0389 to 0.0767,
group CI 0.0284 to 0.0817), 2/24 both-metric wins; every cutoff hurt mean
tone error. It is **not** a preset and is not promoted. Full sweep, held-out,
open-license results and caveats: `research/experiments/low-band-results.json`,
`research/experiments/lowband-heldout-results.json`,
`research/experiments/open-set-results.json` and
`research/reviews/low-band-experiments.md`.

The frozen rule itself was also checked on those 24 open-license tracks. Fixed
profiles pick MP3+Opus 24/24; against the best member per metric, the rule
lowers mean EW-LSD (ΔEW-LSD −0.0329 dB; track CI −0.0586 to −0.0096,
recording-group CI −0.0738 to +0.0049 includes zero) and wins both metrics on
15/24, but mean SNR does not improve (ΔSNR −0.215 dB; track CI −1.387 to
+0.851; median +0.555 dB). The AAC ffmpeg + Opus pair (same pairing as
`rule-v1`, on 128k proxies) wins both on 21/24 (ΔLSD group CI −0.0556 to
−0.0244; ΔSNR group CI −0.006 to +1.729). The 24 tracks form 7 recording groups
(20/24 from three groups); `rule-v1.json` is unchanged.
