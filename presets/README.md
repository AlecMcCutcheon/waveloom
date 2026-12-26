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

## Gain matching

Inputs are decoded, aligned and gain-matched to source 0 before band-weighted
mixing (one least-squares gain per input, `dsp::optimal_gain`). This was fixed
after reviewer R3 found that direct band-weighted mixing skipped the gain step.
`rule-v1.json` uses whole-file `spectral-weighted` fusion and is unchanged.

## Exploratory candidate (not shipped)

A raw-AAC low-band candidate uses the raw fmt140 AAC copy below 1000 Hz and the
rule blend above it. With gain-matched inputs this gave +0.537 dB mean SNR and
−0.0140 dB mean EW-LSD over six real songs (5/6 both-metric wins), with
leave-one-song-out selection picking 1000 Hz in every fold. It is **not** a
preset here: cutoffs were tuned on the same six songs and `RJzS9DuzalA` loses
SNR at every cutoff. Full sweep and caveats: `research/experiments/low-band-results.json`
and `research/reviews/low-band-experiments.md`. Do not promote it until a
held-out cleared/open test passes.
