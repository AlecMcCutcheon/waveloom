# Run report: audio reconstruction null tests and validation

Generated: 2026-12-25

> **Historical snapshot (2026-12-25 local data).** Kept for the audit trail. Current results, wording and limits are in `research/paper.md`, `README.md` and the public site in `docs/`. Corrections after this report was written: UnCodec and model work are **shelved** (results archived in `experiments/studies/`, no model code or weights in the product); the raw Opus UnCodec gain is **+0.302 dB** (not +0.303); refblend is **66 dataset-song cases across 36 unique tracks** (30 controlled tracks appear in both pools); the blind listening and null-test pages are **local-only** and not tracked; the raw-AAC low-band result was extended to a full cutoff sweep with leave-one-song-out selection in `research/experiments/low-band-results.json` (best mean at 1000 Hz: +0.537 dB SNR / −0.0140 dB EW-LSD, 5/6 both wins, exploratory); and band-weighted blending now gain-matches inputs to source 0 in `src/blend.rs`.

Generated: 2026-12-25

This is one consolidated report for the current null-test run and the other saved
validation results. Data sources:

- `experiments/listening_real/null/manifest.json` (generated 2026-12-25T01:31:29Z)
  and `experiments/listening_real/null/index.html`
- `experiments/real/results.json` (generated 2026-12-25T00:25:04Z)
- `experiments/validation/VALIDATION_REPORT.md` (generated 2026-12-25T00:25:50Z)
- `experiments/validation/results/visqol_fusion.json`
- `experiments/studies/refblend.json` (reference-free blend selection study,
  generated 2026-12-25)
- `experiments/studies/uncodec_filtered.json` (UnCodec filtered band hybrid,
  six real songs)
- `experiments/studies/uncodec.json` (UnCodec experiment on six real songs,
  generated 2026-12-25)

All numbers below come from those files. No listening responses have been
collected yet.

## 1. How to read the percentages (reference points)

A percentage needs a non-zero reference. FLAC is the original reference, so its
error is 0; "percent error versus FLAC" is therefore undefined. The useful
reference is the raw YouTube Opus copy (fmt251): it is the loss we start with.

Use these reference points for the null-test tables:

- **FLAC (reference):** 0 error, 0% error left, 100% recovered by definition.
- **Raw Opus (baseline):** 100% error left, 0% recovered by definition.
- **Version:** spectral blend or simple average.

For any error metric `E` where lower is better:

- `Error left % = E_version / E_Opus × 100`
- `Recovered % = (E_Opus − E_version) / E_Opus × 100`
- A positive recovered % means closer to FLAC than raw Opus. A negative value
  means worse than raw Opus.

Each percentage uses the same metric and denominator in its column. Do not mix
the two bases below:

1. **Mean |ΔdB| per spectrogram cell** (log-scale level error).
2. **Share of cells outside ±3 dB** (a count share; changes in the share are
   percentage points, not a relative percent, so the relative reduction of the
   outside-cell share is shown as a separate column).

The mean-dB percent is **not** a percent reduction in noise energy, resolution,
or audible quality. It is only a relative reduction of that one error measure.
This follows standard reporting advice: give the absolute base value with every
relative percentage, name the baseline, and do not call a percentage-point change
a percent improvement ([Tulkens](https://stephantul.github.io/blog/evals),
[StackM](https://stackm.ai/blog/benchmark-absolute-relative-effect-bridge),
[Kjeldsen](https://mkjeldsen.gitlab.io/blog/communicating-relative-change),
[Circle to Sphere](https://circletosphere.ca/math/measurement/percentage-error)).

## 2. Null-test run (6 real songs, 30 s clips from 30–60 s)

Setup:

- 6 valid songs; 18 level-matched 24-bit FLAC leftover files (3 per song:
  Opus − FLAC, spectral blend − FLAC, simple average − FLAC).
- One overall least-squares gain is applied to each clip before subtraction.
  Gain changes are small: −0.40 to +0.02 dB. The raw equal-gain SNR is also
  measured.
- Alignment control: each song's Opus source is aligned to the FLAC reference.
  The identical-file control (FLAC minus itself) passed: exact silence, lag 0,
  0 nonzero samples.
- Spectrograms: dense 4096-sample Hann window (85.3 ms), 512-sample hop
  (10.67 ms), 11.7 Hz FFT bins, 688 × 324 data cells, one cell per canvas plot
  pixel, −100 dB floor relative to the FLAC peak. The page embeds raw 8-bit
  cells without image compression or smoothing; the tables use full-precision
  spectra.
- A fourth panel per song shows the spectrogram of simple average − spectral
  blend (no audio). It shows where the two blends differ, not error against
  FLAC.
- The page loaded with 6 songs, 24 panels, 24 canvases, 18 audio clips of 30 s,
  and 12 result tables. All audio decoded with no media errors.

### 2.1 Waveform null test

All values are dB. "Matched" uses one least-squares gain; "raw" uses equal gain.
Higher SNR is better. Deltas compare the blend with raw Opus on the matched
metric. SNR is already logarithmic, so it is reported in dB, not percent.

| Song | Opus SNR (matched / raw) | Spectral SNR (matched / raw) | Spectral Δ vs Opus | Simple avg SNR (matched / raw) | Avg Δ vs Opus |
|---|---:|---:|---:|---:|---:|
| 9f0iRfOBb6A | 21.87 / 21.70 | 25.42 / 25.18 | +3.55 | 25.71 / 25.52 | +3.84 |
| OrhLn2XjMa8 | 16.41 / 16.38 | 19.46 / 19.45 | +3.05 | 19.71 / 19.71 | +3.30 |
| RJzS9DuzalA | 18.90 / 18.89 | 19.67 / 19.67 | +0.77 | 19.71 / 19.71 | +0.81 |
| U0jcdVHbgcM | 13.19 / 13.00 | 14.04 / 13.85 | +0.85 | 14.81 / 14.73 | +1.62 |
| V2uscv1zIds | 19.45 / 19.44 | 23.11 / 23.11 | +3.66 | 23.38 / 23.38 | +3.93 |
| Y9CSY2Yu94Q | 20.89 / 20.88 | 24.21 / 24.21 | +3.32 | 24.43 / 24.43 | +3.55 |

Both blends beat raw Opus on SNR for 6/6 songs:

- Spectral blend: +0.77 to +3.66 dB (mean +2.54 dB).
- Simple average: +0.81 to +3.93 dB (mean +2.84 dB).

The simple average has higher SNR than the spectral blend on all 6 clips.

Residual RMS (level-matched audio files): Opus −37.51 to −26.06 dBFS,
spectral blend −40.84 to −27.64 dBFS, simple average −41.06 to −28.41 dBFS.
Simple average − spectral difference RMS is −55.85 to −36.15 dBFS (this is a
difference between blends, not an error score).

Alignment, gain, and correlation:

| Song | Opus source lag (ms) | Opus corr. | Spectral corr. | Avg corr. | Opus gain (dB) | Spectral gain (dB) | Avg gain (dB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 9f0iRfOBb6A | −0.27 | 0.9967 | 0.9986 | 0.9987 | −0.14 | −0.11 | −0.10 |
| OrhLn2XjMa8 | 0.00 | 0.9885 | 0.9943 | 0.9946 | −0.10 | −0.05 | +0.02 |
| RJzS9DuzalA | −2335.71 | 0.9935 | 0.9946 | 0.9946 | −0.04 | −0.02 | −0.01 |
| U0jcdVHbgcM | +11.33 | 0.9757 | 0.9801 | 0.9833 | −0.40 | −0.36 | −0.22 |
| V2uscv1zIds | 0.00 | 0.9943 | 0.9976 | 0.9977 | −0.05 | −0.02 | +0.01 |
| Y9CSY2Yu94Q | +10.48 | 0.9959 | 0.9981 | 0.9982 | −0.04 | −0.01 | +0.01 |

All correlations after alignment are positive (0.9757 to 0.9987). No polarity
flip was found. `RJzS9DuzalA` (Kaancepts 2) streams start about 2.34 s before the
reference; the aligner shifts them and compares the overlap.

### 2.2 Spectrogram difference versus FLAC (whole 688 × 324 grid)

Both spectra use the same −100 dB floor. Lower is better.

Reference rows for every song: **FLAC = 0.00 mean |Δ| dB, 0.00 RMS Δ dB, 100.00%
of cells within ±3 dB, 0.00% outside ±3 dB**. The raw Opus row is the starting
loss; the two blend rows are the candidates.

**Absolute closeness**

| Song | Opus mean abs dB | Spect mean abs dB | Avg mean abs dB | Opus RMS Δ | Spect RMS Δ | Avg RMS Δ | Opus within ±3 dB % | Spect within ±3 dB % | Avg within ±3 dB % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 9f0iRfOBb6A | 0.81 | 0.62 | 0.66 | 1.58 | 1.26 | 1.43 | 94.69 | 96.78 | 95.14 |
| OrhLn2XjMa8 | 0.75 | 0.54 | 0.56 | 1.43 | 1.11 | 1.12 | 95.88 | 97.34 | 96.87 |
| RJzS9DuzalA | 0.99 | 0.90 | 1.05 | 1.78 | 1.67 | 1.95 | 93.53 | 94.46 | 92.17 |
| U0jcdVHbgcM | 1.01 | 0.79 | 0.74 | 2.02 | 1.59 | 1.48 | 92.53 | 95.19 | 94.40 |
| V2uscv1zIds | 1.34 | 1.04 | 1.06 | 3.86 | 3.35 | 2.97 | 92.38 | 94.31 | 92.26 |
| Y9CSY2Yu94Q | 2.25 | 1.85 | 1.62 | 5.28 | 4.70 | 3.81 | 83.65 | 86.50 | 85.41 |

Raw Opus starting loss: mean |Δ| 0.75–2.25 dB, RMS 1.43–5.28 dB, and 4.12–16.35%
of cells outside ±3 dB.

**Percent of the raw Opus mean-|Δ| error**

Reference: FLAC = 0.0% error left, 100.0% recovered. Raw Opus = 100.0% error
left, 0.0% recovered.

| Song | Opus mean abs dB (100% baseline) | Spectral error left % | Spectral recovered % | Avg error left % | Avg recovered % |
|---|---:|---:|---:|---:|---:|
| 9f0iRfOBb6A | 0.81 | 76.83 | +23.17 | 81.45 | +18.55 |
| OrhLn2XjMa8 | 0.75 | 72.39 | +27.61 | 75.34 | +24.66 |
| RJzS9DuzalA | 0.99 | 91.13 | +8.87 | 106.07 | −6.07 |
| U0jcdVHbgcM | 1.01 | 78.07 | +21.93 | 72.53 | +27.47 |
| V2uscv1zIds | 1.34 | 77.65 | +22.35 | 78.73 | +21.27 |
| Y9CSY2Yu94Q | 2.25 | 82.27 | +17.73 | 72.21 | +27.79 |

**Percent of the raw Opus outside-±3 dB share**

Reference: FLAC = 0.0% error left, 100.0% recovered. Raw Opus = 100.0% error
left, 0.0% recovered.

| Song | Opus outside ±3 dB % (baseline) | Spectral outside ±3 dB % | Spectral outside recovered % | Avg outside ±3 dB % | Avg outside recovered % |
|---|---:|---:|---:|---:|---:|
| 9f0iRfOBb6A | 5.31 | 3.22 | +39.45 | 4.86 | +8.61 |
| OrhLn2XjMa8 | 4.12 | 2.66 | +35.40 | 3.13 | +23.89 |
| RJzS9DuzalA | 6.47 | 5.54 | +14.46 | 7.83 | −21.02 |
| U0jcdVHbgcM | 7.47 | 4.81 | +35.57 | 5.60 | +25.01 |
| V2uscv1zIds | 7.62 | 5.69 | +25.35 | 7.74 | −1.57 |
| Y9CSY2Yu94Q | 16.35 | 13.50 | +17.43 | 14.59 | +10.72 |

What the two tables show:

- **Spectral blend:** closer than raw Opus on mean |Δ| for 6/6 songs
  (+8.87% to +27.61% recovered) and on outside-±3 dB cells for 6/6 songs
  (+14.46% to +39.45% recovered).
- **Simple average:** closer than raw Opus on mean |Δ| for 5/6 songs
  (+18.55% to +27.79%); on `RJzS9DuzalA` it is worse by 6.07%. Its
  outside-±3 dB share recovers on 4/6 songs (+8.61% to +25.01%); it is worse on
  `RJzS9DuzalA` (−21.02%) and `V2uscv1zIds` (−1.57%).
- **Across songs (descriptive, not tested for significance):** mean-|Δ| recovery
  averages +20.28% for spectral and +18.95% for simple average. Outside-±3 dB
  recovery averages +27.94% for spectral and +7.61% for simple average. Spectral
  has the lower mean |Δ| on 4/6 songs; simple average has the lower mean |Δ| on
  `U0jcdVHbgcM` and `Y9CSY2Yu94Q`.
- **Why labels matter:** on `9f0iRfOBb6A`, the spectral blend's within-±3 dB
  share moves from 94.69% to 96.78%, which is +2.09 percentage points. Its
  outside-cell share drops from 5.31% to 3.22%, which is 39.45% fewer
  outside-±3 dB cells relative to the raw Opus baseline. Its mean-dB error drops
  from 0.81 to 0.62 dB, which is 23.17% recovered relative to raw Opus. These
  are three different, correct statements; none is a 39% or 23% gain in sound
  quality.
- **Not measured here:** this is spectral magnitude only. Phase is ignored, and
  a leftover or spectrogram error alone does not prove audibility or quality.

## 3. Real-study results (full songs, n = 6)

Source: `experiments/real/results.json`. All six valid songs used the rule pair
**fmt140 AAC + fmt251 Opus**. `recovered` below is the reduction of full-song
EW-LSD ≤20k versus raw Opus fmt251 on the same song; SNR changes are shown in
dB. Positive recovery means lower tone error than raw Opus.

| Song | Title | Opus fmt251 SNR | Opus EW-LSD | Spectral SNR (Δ Opus) | Spectral EW-LSD (recovered) | Avg SNR (Δ Opus) | Avg EW-LSD (recovered) | Best single SNR | Best single EW-LSD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 9f0iRfOBb6A | Solo Dolo (Nightmare) | 22.09 | 0.345 | 26.04 (+3.95) | 0.225 (+34.81%) | 26.28 (+4.19) | 0.245 (+28.97%) | 25.56 (fmt140) | 0.345 (fmt251) |
| OrhLn2XjMa8 | Bully | 16.38 | 0.809 | 19.48 (+3.10) | 0.561 (+30.59%) | 19.73 (+3.35) | 0.588 (+27.30%) | 17.47 (fmt140) | 0.809 (fmt251) |
| RJzS9DuzalA | Kaancepts 2 | 17.64 | 1.011 | 18.39 (+0.75) | 0.954 (+5.69%) | 18.43 (+0.79) | 0.995 (+1.63%) | 17.91 (fmt140) | 1.011 (fmt251) |
| U0jcdVHbgcM | American Kids | 13.05 | 1.016 | 13.87 (+0.82) | 0.899 (+11.51%) | 14.60 (+1.55) | 1.339 (−31.70%) | 13.48 (fmt140) | 1.016 (fmt251) |
| V2uscv1zIds | Water (feat. ZOHARA) | 20.26 | 0.416 | 23.94 (+3.68) | 0.281 (+32.36%) | 24.21 (+3.95) | 0.316 (+24.03%) | 23.07 (fmt140) | 0.416 (fmt251) |
| Y9CSY2Yu94Q | Emergence | 17.17 | 0.673 | 20.06 (+2.89) | 0.467 (+30.68%) | 20.21 (+3.04) | 0.482 (+28.38%) | 17.93 (fmt140) | 0.673 (fmt251) |

Starting loss from raw Opus fmt251: SNR 13.05–22.09 dB, EW-LSD 0.345–1.016 dB.

- **Spectral blend vs raw Opus:** SNR +0.75 to +3.95 dB (6/6); EW-LSD error
  reduced 5.69–34.81% (6/6).
- **Simple average vs raw Opus:** SNR +0.79 to +4.19 dB (6/6); EW-LSD error
  reduced 1.63–28.97% on 5/6 songs, but worse on `U0jcdVHbgcM` (−31.70%).
- **Rule blend vs best single copy:** spectral wins SNR 6/6 and EW-LSD 6/6
  (mean ΔSNR +1.06 dB, mean ΔEW-LSD −0.15 dB). Simple average wins SNR 6/6 and
  EW-LSD 5/6 versus the best single copy (mean +1.34 dB / −0.05 dB).
- **Rejected reference:** `zbcwKVOpeKM` (The Recipe (Bonus Track)) was rejected
  because fmt251 matches the reference at SNR 50.34 dB and EW-LSD 0.02 dB; the
  FLAC is likely derived from that stream. It is excluded from all counts and
  moved to `experiments/real_rejected/`.

## 4. Other results from the current validation run

From `experiments/validation/VALIDATION_REPORT.md` (generated
2026-12-25T00:25:50Z). Controlled matrix: 30 tracks, 570 lossy rows, 300
FLAC-anchor rows.

### 4.1 Rule selection on controlled pools (20 s clips)

| Set | Chosen pair × tracks | SNR dB | ΔSNR vs best | SNR wins | EW-LSD | ΔLSD vs best | LSD wins |
|---|---|---:|---:|---:|---:|---:|---:|
| rule_all_128 | mp3_128 + opus_128 ×30 | 25.92 | +1.13 | 25/30 | 0.27 | −0.10 | 30/30 |
| rule_aac_ff_opus_128 | aac_ff_128 + opus_128 ×30 | 25.20 | +1.76 | 30/30 | 0.30 | −0.08 | 30/30 |
| rule_aac_fdk_opus_128 | aac_fdk_128 + opus_128 ×30 | 26.89 | −0.84 | 9/30 | 0.24 | −0.12 | 28/30 |
| rule_no_opus | mp3_128 + vorbis_128 ×30 | 25.62 | +0.87 | 23/30 | 0.44 | −0.11 | 27/30 |
| rule_mp3_opus | mp3_128 + opus_128 ×30 | 25.92 | +1.13 | 25/30 | 0.27 | −0.10 | 30/30 |

Positive SNR delta is better; negative EW-LSD delta is better. When FDK AAC is
available, the rule improves tone error (28/30) but not waveform SNR (9/30); it
is a tone/band split, not a promise to win every metric.

### 4.2 Spectral-weighted versus simple average (controlled, 750 pairs)

- SNR: mean spectral − avg = **−0.31 dB** (95% CI [−0.32, −0.29]); spectral wins
  16, average wins 734. The simple average has higher waveform SNR.
- EW-LSD ≤20k: mean spectral − avg = **−0.04 dB** (95% CI [−0.04, −0.04],
  negative is better); spectral wins 713, average wins 37. Spectral has lower
  tone error.

This is a metric tradeoff, not a single winner.

### 4.3 ViSQOL (perceptual estimate, external measurement; not a listening test)

| Group | n | Raw AAC/MP3 | Raw Opus | Spectral | Simple avg | Spectral − avg | Spectral − Opus | Avg − Opus |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Controlled test (rule pair MP3 + Opus) | 15 | 4.10 (MP3) | 4.48 | 4.48 | 4.47 | +0.02 | +0.01 | −0.01 |
| Real songs AAC + Opus subset | 4 | 4.10 (AAC) | 4.60 | 4.61 | 4.55 | +0.05 | +0.01 | −0.04 |

The real ViSQOL subset has 4 songs. It excludes the rejected reference and
predates the restored `Y9CSY2Yu94Q` and `9f0iRfOBb6A`, so it is not the same 6
songs as Section 3. ViSQOL is a perceptual estimate, not proof of audibility.

### 4.4 Historical tests (not active)

- Earlier low-blend raw-copy neural test and AudioSR are removed from the active
  pipeline. AudioSR lost to the codec input on ViSQOL for every tested clip and
  collapsed stereo to mono. Overtone stays separate/experimental. Full details
  are in `experiments/validation/VALIDATION_REPORT.md`.
- Blind listening pages are ready but no responses have been collected:
  `experiments/listening/index.html` (6 controlled tracks) and
  `experiments/listening_real/index.html` (4 hidden clips A–D per real song).
  These pages and their clips are local-only (ignored by git) because they
  contain controlled or real-song audio; only manifests/answer keys are tracked.

## 5. Limits

- Six real songs, one 30 s excerpt each; no confidence intervals or significance
  tests were computed for the null-test page. Descriptive means across songs are
  not proof of a population effect.
- Real streams from one YouTube video can share a master. Leaked-reference
  checks catch obvious cases, but do not prove independent sources.
- `OrhLn2XjMa8` (Bully) reference FLAC has a decode error around 71.9 s. The null
  clips use 30–60 s and avoid it; treat full-song Bully metrics with care.
- `RJzS9DuzalA` (Kaancepts 2) has a start offset and different length; metrics
  are valid for the aligned overlap only.
- The spectrogram difference is spectral magnitude only, ignores phase, and is
  not literal "resolution". A 4096-sample window gives about 85 ms time smearing
  and 11.7 Hz frequency bins; these cannot both be maximized at once.
- No metric here replaces a blind listening test.

## 6. Reference-free blend selection (`refblend`)

`refblend` picks a blend from all provided copies without reading the FLAC
reference. It generates candidate blends per song, scores them with features
from the encodings, tunes the selector on the controlled dev split, and then
measures true reference metrics on dev, controlled test, and six real songs.

Candidate pool per song: all pairs, top-3 bitrate, and all copies; methods
`waveform-avg`, `spectral-weighted`, and `spectral-fuse`; bitrate-weighted
all-copy blends with alpha 1, 2, 4 for waveform and spectral-weighted; hybrid
mixes `(1−λ)·waveform-avg + λ·spectral-weighted` for λ = 0.25, 0.5, 0.75.
This gives 48 candidates per controlled128 song and 57 per controlled_mixed or
real song. The study ran 66 dataset-song cases across 36 unique tracks (30
controlled tracks appear in both pools, plus 6 real songs) and 3,492 candidates
in 185.36 s with 8 threads, including reference evaluation and leave-one-out
checks.

Selector features: coarse 32-band fingerprints (2048-sample Hann, 2048 hop,
23.4 Hz–20 kHz), coarse spectral distance and gain-matched SNR to each copy,
low-band (<500 Hz) and high-band (>4 kHz) LSD, high-frequency share change, and
leave-one-out blends scored against held-out copies. Source weights use
bitrate, measured cutoff, and agreement with peers. The selected preset weighs
features inside each song's candidate pool as:

`1.5·z(SNR) − 0.5·z(coarse LSD) + 1.0·z(HF-share delta) + 0.5·z(LOO SNR)`

High-band LSD and LOO LSD weights are 0. Tuning tested 765 configs on dev only
with target `z(SNR) − 2·z(EW-LSD ≤20 kHz)`. Test songs and real songs were
held out from tuning.

Results (20 s controlled clips; 30 s real clips from 30 s; higher SNR and lower
EW-LSD are better):

| Set | n | Rule SNR / LSD | Selected SNR / LSD | Δ SNR / Δ LSD | Wins SNR / LSD / both |
|---|---:|---:|---:|---:|---:|
| controlled128 dev | 15 | 25.859 / 0.276 | 29.621 / 0.205 | +3.762 / −0.071 | 15 / 14 / 14 |
| controlled128 test | 15 | 25.982 / 0.269 | 29.622 / 0.201 | +3.639 / −0.068 | 15 / 14 / 14 |
| controlled_mixed dev | 15 | 25.134 / 0.298 | 25.330 / 0.281 | +0.195 / −0.017 | 15 / 15 / 15 |
| controlled_mixed test | 15 | 25.268 / 0.296 | 25.490 / 0.282 | +0.222 / −0.014 | 15 / 15 / 15 |
| controlled dev total | 30 | 25.497 / 0.287 | 27.475 / 0.243 | +1.979 / −0.044 | 30 / 29 / 29 |
| controlled test total | 30 | 25.625 / 0.283 | 27.556 / 0.242 | +1.930 / −0.041 | 30 / 29 / 29 |
| real (held out) | 6 | 20.986 / 0.465 | 21.017 / 0.460 | +0.032 / −0.005 | 4 / 4 / 3 |

Selected blends beat the old rule on both metrics for every dataset mean.
Controlled gains are large; real gains are small. Real per-song results:

| Song | Selected blend | SNR / LSD | Rule SNR / LSD |
|---|---|---:|---:|
| 9f0iRfOBb6A | hybrid-50 weighted all5 α=4 | 24.99 / 0.262 | 25.42 / 0.253 |
| OrhLn2XjMa8 | hybrid-75 weighted all5 α=4 | 19.79 / 0.537 | 19.47 / 0.558 |
| RJzS9DuzalA | waveform-avg pair fmt140+fmt251 | 19.71 / 0.501 | 19.67 / 0.474 |
| U0jcdVHbgcM | hybrid-75 weighted all5 α=4 | 14.26 / 0.842 | 14.04 / 0.885 |
| V2uscv1zIds | hybrid-50 weighted all5 α=4 | 23.29 / 0.321 | 23.11 / 0.321 |
| Y9CSY2Yu94Q | spectral-weighted weighted all5 α=4 | 24.06 / 0.295 | 24.21 / 0.298 |

Real oracle limits: SNR 21.363 / 0.554, LSD 20.928 / 0.432, combined-q oracle
21.204 / 0.455. Real per-song losses remain (`9f0iRfOBb6A` lost both metrics,
`RJzS9DuzalA` lost LSD, `Y9CSY2Yu94Q` lost SNR). The study uses metrics, not
listening responses.

Live yt-dlp timing for `Y9CSY2Yu94Q` (5 formats requested, 4 downloaded; fmt139
failed HTTP 403): metadata 3.11 s, downloads 10.40 s, reference check 9.29 s,
ingest total 22.80 s; `refblend --no-eval` scoring 11.04 s plus full-song FLAC
write 6.87 s, wall 18.00 s. Total from metadata start to finished FLAC: 40.80 s.
Output: 386.25 s, 48 kHz stereo FLAC, 75 MB. Download time depends on network
speed. The failed fmt139 download did not stop the run: ingest recorded it and
selection wrote the FLAC from the four remaining copies.

Decision: keep the simple rule for real YouTube songs. The reference-free
selector improved both measures on only 3/6 real songs and changed the means
by about +0.03 dB SNR and −0.005 dB EW-LSD. It remains a study tool.

## 7. UnCodec experiment (frozen rule baseline; shelved, archived evidence)

UnCodec results are kept as archived evidence. No model code, checkpoints or runtime are part of the product, and these results cannot be regenerated from this repo.

UnCodec (`https://github.com/SmezMorePrakezz/UnCodec`, commit
`da9a43fad9b3c0a44b6aebc07783c73a46e06b56`) was tested on the six real songs
with the blender frozen. Baseline: simple rule blend, spectral-weighted fmt140
AAC + fmt251 Opus. Scoring used the same Rust `metrics::evaluate` as Section 3:
full song, aligned, one least-squares gain, SNR gain dB, EW-LSD ≤20 kHz. A
re-score of the baseline matched `experiments/real/results.json` exactly.

Setup: checkpoints `ytopus251-e100.pt` and `ytaac140-e100.pt`, RTX 3080, FP16,
batch size 1, 4 s chunks, 50% overlap, noise seed 1234. Mean model inference
time was 4.78 s per full song (range 3.44–6.78 s over 24 runs). All model
variants completed without errors.

| Variant | Mean SNR / LSD | Δ SNR / Δ LSD vs rule | Both wins |
|---|---:|---:|---:|
| Rule blend (baseline) | 20.295 / 0.565 | 0 / 0 | — |
| UnCodec on raw fmt251 (Opus) | 18.068 / 0.722 | −2.228 / +0.158 | 0/6 |
| UnCodec on raw fmt140 (AAC) | 18.940 / 1.059 | −1.355 / +0.495 | 0/6 |
| Rule blend → UnCodec (Opus checkpoint) | 20.168 / 0.580 | −0.127 / +0.015 | 0/6 |
| Rule blend → UnCodec (AAC checkpoint) | 20.034 / 0.567 | −0.261 / +0.002 | 0/6 |
| UnCodec both copies → blend | 20.395 / 0.602 | +0.100 / +0.037 | 0/6 |
| UnCodec fmt251 + raw fmt140 → blend | 20.444 / 0.578 | +0.149 / +0.013 | 4/6 |
| Raw fmt251 + UnCodec fmt140 → blend | 20.262 / 0.580 | −0.033 / +0.015 | 0/6 |

Raw copies for reference: raw fmt140 mean 19.235 / 2.963, raw fmt251 mean
17.765 / 0.712. UnCodec alone raises raw Opus SNR by +0.302 dB on average
(4/6 songs) but stays below the rule blend. On raw AAC, UnCodec lowers mean
tone error strongly (2.963 → 1.059 dB) but lowers SNR (19.235 → 18.940 dB) and
stays below the rule blend.

Findings:

- No tested UnCodec variant beats the rule blend on both mean metrics.
- Blending before the model does not help. UnCodec on the rule blend loses SNR
  with both checkpoints and increases mean EW-LSD.
- Best mean-SNR variant is UnCodec(fmt251) blended with raw fmt140. It beats the
  rule on both metrics on 4/6 songs (`9f0iRfOBb6A`, `OrhLn2XjMa8`,
  `V2uscv1zIds`, `Y9CSY2Yu94Q`): SNR +0.127 to +0.601 dB, LSD −0.001 to
  −0.003 dB. It loses on `RJzS9DuzalA` (SNR −0.260, LSD +0.008) and
  `U0jcdVHbgcM` (SNR −0.277, LSD +0.079).
- UnCodec outputs raise measured cutoff on average (about 20.6–21.6 kHz for
  blended/model outputs vs 19.5 kHz for the rule; up to 24 kHz on some songs).
  EW-LSD ≤20 kHz ignores added content above 20 kHz.
- Results use one fixed noise seed and metrics only. The checkpoints were
  trained on individual codecs, not on spectral blends.

Full per-song metrics and band details: `experiments/studies/uncodec.json`.

### Filtered band-hybrid follow-up

A follow-up started from the frozen rule blend and added model output only in
chosen frequency bands: 16–20 kHz (air) from the Opus model, and/or below
500–1000 Hz from the AAC model. The base re-score again matched
`experiments/real/results.json` exactly.

| Variant | Mean SNR / LSD | Δ SNR / Δ LSD vs rule | Both wins |
|---|---:|---:|---:|
| Rule blend (baseline) | 20.295 / 0.565 | 0 / 0 | — |
| Model Opus in 16–20 kHz only | 20.333 / 0.577 | +0.037 / +0.012 | 4/6 |
| Model AAC <500 Hz | 20.563 / 0.575 | +0.268 / +0.010 | 1/6 |
| Model AAC <500 Hz + model Opus air | 20.603 / 0.586 | +0.307 / +0.022 | 1/6 |
| Raw AAC <500 Hz | 20.765 / 0.552 | +0.470 / −0.013 | 5/6 |
| Raw AAC <1000 Hz | 20.836 / 0.550 | +0.541 / −0.014 | 5/6 |
| Raw AAC <1000 Hz + model Opus air | 20.877 / 0.562 | +0.582 / −0.002 | 4/6 |

Filtered model output alone does not beat the rule blend on both mean metrics.
The large hybrid gain comes from using the raw AAC copy in the low band, where
UnCodec makes it worse. The model helps only as a small air-band add-on, and
it adds tone error on `U0jcdVHbgcM`. These are exploratory results on the same
six songs; the frozen rule blend is unchanged.

Full details: `experiments/studies/uncodec_filtered.json`.

## 8. Files and rebuild commands

- Null-test page (local-only, ignored): `experiments/listening_real/null/index.html`
- Null-test manifest (tracked): `experiments/listening_real/null/manifest.json`
- Null-test audio (local-only, ignored): `experiments/listening_real/null/audio/` (18 FLAC files)
- Blind real test (local-only, ignored): `experiments/listening_real/index.html`
- Real-study results: `experiments/real/results.json`
- Full validation report: `experiments/validation/VALIDATION_REPORT.md`
- Reference-free study: `experiments/studies/refblend.json`
- UnCodec study (shelved): `experiments/studies/uncodec.json`
- Filtered band hybrid (exploratory): `experiments/studies/uncodec_filtered.json`
- Raw-AAC low-band sweep (exploratory): `research/experiments/low-band-results.json`
- Profiles: `experiments/profiles/profiles.json` (36 tracks / 600 entries)
- Public site data: `docs/data/*.json`; audio manifest: `docs/audio/manifest.json`

```bash
# Research binary (needs local audio for audio-reading commands)
./target/release/audio-lab null-test
./target/release/audio-lab listening-test-real
./target/release/audio-lab real-study
./target/release/audio-lab refblend --threads 8
./target/release/audio-lab full-report

# Site data and HTML (tracked inputs only; no audio needed)
python3 tools/build_site_data.py
python3 tools/build_site.py
python3 tools/check_site.py
```

Rebuild the Rust project with `cargo build --release --offline`. Production uses `./target/release/audio-reconstruct average|blend`.
