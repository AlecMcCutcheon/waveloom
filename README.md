# audio-reconstruct

Rust tool for testing whether several lossy copies of the same song can be
combined into a copy that is closer to a lossless reference. The active project
uses Rust only. It calls `ffmpeg`/`ffprobe` for audio decode/encode and
`bin/yt-dlp` for platform downloads.

Run commands from the project root:

```bash
cd /var/mnt/NVME/Programs/audio-reconstruct
cargo test --offline
cargo build --release --offline
```

The binary is `./target/release/audio-reconstruct`.

## Commands

```text
analyze [--seconds N] <file...>
reconstruct [--out FILE.wav] [--flac] [--method NAME] [--seconds N]
            [--reference FILE] [--holdout] <file...>
report --reference REF --out report.html [--title TEXT] [--fused LABEL=FILE]... <file...>
ingest --url URL --reference REF [--id ID] [--out-root DIR]
real-study [--out-root DIR] [--out results.json]
mix-study [--seconds N] [--threads N] [--out mix.json] [--skip-synthetic]
profiles
profile-reconstruct --profiles FILE [--target-song ID] --out-dir DIR copies...
make-synthetic
listening-test [--out-dir DIR] [--tracks N] [--seconds N] [--start N]
listening-test-real [--out-dir DIR] [--seconds N] [--start N] [--results FILE]
null-test [--out-dir DIR] [--seconds N] [--start N] [--results FILE]
full-report
refblend [--datasets LIST] [--split all|dev|test] [--seconds N]
         [--real-seconds N] [--real-start N] [--threads N] [--out FILE]
         [--real-root DIR] [--only ID] [--write-dir DIR] [--no-eval]
         [--no-songs]
```

- `reconstruct` methods: `waveform-avg`, `spectral-avg`, `spectral-weighted`,
  `spectral-median`, `spectral-fuse`. All audio is decoded to 48 kHz stereo.
- `ingest` probes metadata, copies the reference FLAC, downloads every
  available audio-only stream from one URL with yt-dlp, writes a manifest, and
  checks the reference against the copies. A bad reference is moved to the
  sibling `<out-root>_rejected/` folder. If one format fails to download (for
  example HTTP 403), `ingest` prints a warning, records it in `failed_formats`,
  keeps the other copies, and continues. A live run with fmt139 blocked still
  wrote a valid manifest and a selected FLAC from the 4 remaining copies.
  Recent yt-dlp needs a JavaScript runtime; set `--js-runtimes node:<path>`.
- `real-study` evaluates all copies and several fusions for each organized
  real song, rejects bad references, updates manifests, and writes
  `experiments/real/results.json` with valid and rejected entries.
- `mix-study` runs 25 encoding-availability/mix sets × 2 fusion methods over
  the 30-track controlled matrix, plus a synthetic sample. Output:
  `experiments/studies/mix_study.json` and `mix_rows.jsonl`.
- `profiles` rebuilds `experiments/profiles/profiles.json` (30 controlled tracks
  plus 30 real platform copies from 6 valid songs) and
  `experiments/validation/profiles_dev.json` from the controlled metrics and
  real results.
- `profile-reconstruct` selects copies with no reference, fuses them, and writes
  `fused-profile.flac`, `.json`, and `pipeline.json`.
- `refblend` studies reference-free blend selection across `controlled128`,
  `controlled_mixed`, and `real` datasets. For each song it builds candidate
  blends from the provided copies, scores them without the reference, tunes the
  selector on the controlled dev split, and reports true metrics on dev, test,
  and the real songs. `--no-eval --only ID --real-root DIR --write-dir DIR`
  selects one real song without a reference and writes the full-song FLAC.
  Default output: `experiments/studies/refblend.json`.
- `full-report` regenerates `experiments/validation/VALIDATION_REPORT.md`,
  `report.html`, and `experiments/profiles/report-profiles.html` from the
  current JSON results.
- `listening-test` builds a blind A/B page with reference, spectral-weighted,
  and simple-average clips, plus a separate answer key.
- `listening-test-real` builds a blind page from real YouTube songs under
  `experiments/listening_real/`. Each track has four hidden clips: raw YouTube
  AAC, raw YouTube Opus, spectral-weighted blend, and simple average. A hidden
  answer key sits on the side with a Show/Hide button for each track.
- `null-test` writes `experiments/listening_real/null/` with three residual
  audio files and shared-scale spectrograms per song, all against the FLAC
  reference: Opus − FLAC, spectral-weighted blend − FLAC, and simple average −
  FLAC. Clips are aligned first. The audio uses a level-matched residual; the
  page also shows the gain, the raw equal-gain SNR, lag, correlation, and an
  identical-file control check. A fourth panel shows a spectrogram of simple
  average − spectral blend. It has no audio and is not an error against FLAC.
  Spectrograms use a dense 4096-sample Hann STFT (hop 512) at 688 × 324 cells,
  one cell per canvas plot pixel, with no image interpolation or compression.
  Each song also gets whole-grid spectral difference tables against FLAC
  (mean and RMS absolute dB difference, % cells within/outside ±3 dB, and a
  baseline-normalized table with FLAC = 0% error and raw Opus = 100% error).

## Reference-free blend selection (`refblend`)

`refblend` selects among blends using only information from the provided
encodings. It records true metrics after selection for evaluation, but the
selector never reads the reference.

### Candidate blends

For each song, the candidate pool uses every provided copy of that song:

- Subsets: all pairs, the top-3 bitrate copies, and all copies.
- Methods: `waveform-avg`, `spectral-weighted`, and `spectral-fuse`.
- Bitrate-weighted all-copy blends with alpha 1, 2, and 4 for
  `waveform-avg` and `spectral-weighted`.
- Hybrid time-domain blends: `(1−λ)·waveform-avg + λ·spectral-weighted` for
  λ = 0.25, 0.5, and 0.75 over the all-copy, weighted-all, top-3, top-2 pair,
  and rule-pair bases.

This gives 48 candidates per controlled128 song, 57 per controlled_mixed or
real song. The study evaluated 3,492 candidates over 66 songs in 185.36 s with
8 threads, including true reference evaluation and leave-one-out checks.

### Reference-free features

Each encoding contributes a small spectral fingerprint: 2048-sample Hann STFT,
2048 hop, 32 log bands from 23.4 Hz to 20 kHz. From these and file metadata the
selector computes:

- Copy quality: bitrate, measured cutoff, and agreement of each copy with its
  peers.
- Candidate closeness: coarse spectral distance (LSD) and gain-matched waveform
  SNR to each provided encoding; low-band (<500 Hz) and high-band (>4 kHz) LSD;
  and high-frequency energy share versus the weighted sources.
- Leave-one-out (LOO) checks: a blend is built without one source, then scored
  against that held-out encoding. This tests whether a blend generalizes beyond
  the copies it used.

Each source gets weight `bitrate_rel^α · cut_rel^β · exp(−γ·(base_lsd/mean−1))`.
The selected preset uses α=1, β=1, γ=2.

The combined score is computed from z-scored features inside each song's
candidate pool:

`1.5·z(SNR) − 0.5·z(coarse LSD) + 1.0·z(HF-share delta) + 0.5·z(LOO SNR)`

High-band LSD and LOO LSD have weight 0 in the chosen preset. The tuner tested
765 configs and chose the preset on the controlled dev split only. The tuning
target was `z(SNR) − 2·z(EW-LSD ≤20 kHz)` per song. EW-LSD gets twice the weight
because it is the tone-error target and earlier ViSQOL results favored
spectral blends. Controlled test songs and real songs were not used for tuning.

### Results on held-out and real songs

Clips: 20 s from 0 s for controlled songs; 30 s from 30 s for real songs.
Higher SNR is better; lower EW-LSD ≤20k is better. `wins` counts songs where
the selected blend beats the old rule (spectral-weighted rule pair) on SNR,
LSD, and both.

| Set | n | Rule SNR / LSD | Selected SNR / LSD | Δ SNR / Δ LSD vs rule | Wins SNR / LSD / both |
|---|---:|---:|---:|---:|---:|
| controlled128 dev | 15 | 25.859 / 0.276 | 29.621 / 0.205 | +3.762 / −0.071 | 15 / 14 / 14 |
| controlled128 test | 15 | 25.982 / 0.269 | 29.622 / 0.201 | +3.639 / −0.068 | 15 / 14 / 14 |
| controlled_mixed dev | 15 | 25.134 / 0.298 | 25.330 / 0.281 | +0.195 / −0.017 | 15 / 15 / 15 |
| controlled_mixed test | 15 | 25.268 / 0.296 | 25.490 / 0.282 | +0.222 / −0.014 | 15 / 15 / 15 |
| controlled dev total | 30 | 25.497 / 0.287 | 27.475 / 0.243 | +1.979 / −0.044 | 30 / 29 / 29 |
| controlled test total | 30 | 25.625 / 0.283 | 27.556 / 0.242 | +1.930 / −0.041 | 30 / 29 / 29 |
| real (held out) | 6 | 20.986 / 0.465 | 21.017 / 0.460 | +0.032 / −0.005 | 4 / 4 / 3 |

The selected blends beat the old rule on every dataset mean for both metrics.
The controlled gains are large. The real gains are small.

Real songs (selected candidate vs rule pair):

| Song | Selected blend | SNR / LSD | Rule SNR / LSD |
|---|---|---:|---:|
| 9f0iRfOBb6A | hybrid-50 weighted all5 α=4 | 24.99 / 0.262 | 25.42 / 0.253 |
| OrhLn2XjMa8 | hybrid-75 weighted all5 α=4 | 19.79 / 0.537 | 19.47 / 0.558 |
| RJzS9DuzalA | waveform-avg pair fmt140+fmt251 | 19.71 / 0.501 | 19.67 / 0.474 |
| U0jcdVHbgcM | hybrid-75 weighted all5 α=4 | 14.26 / 0.842 | 14.04 / 0.885 |
| V2uscv1zIds | hybrid-50 weighted all5 α=4 | 23.29 / 0.321 | 23.11 / 0.321 |
| Y9CSY2Yu94Q | spectral-weighted weighted all5 α=4 | 24.06 / 0.295 | 24.21 / 0.298 |

Selected methods: controlled128 chose mostly all-copy spectral/hybrid blends;
controlled_mixed chose weighted-all spectral-weighted blends for 30/30 test
songs; real chose weighted-all hybrids for 4/6 songs.

Real oracle limits: oracle SNR 21.363 / 0.554, oracle LSD 20.928 / 0.432, and
combined-q oracle 21.204 / 0.455. The selected blend is close to the rule on
real songs, where two strong copies already set a narrow range. Per-song
losses remain: `9f0iRfOBb6A` lost both metrics, `RJzS9DuzalA` lost LSD, and
`Y9CSY2Yu94Q` lost SNR. This is a metric study, not a listening test.

### yt-dlp to finished FLAC timing

Live run on 2026-12-25 on the same machine for `Y9CSY2Yu94Q` with
`bin/yt-dlp` and 5 formats requested:

| Stage | Time |
|---|---:|
| yt-dlp metadata | 3.11 s |
| yt-dlp downloads (4 copies; fmt139 failed HTTP 403) | 10.40 s |
| reference check | 9.29 s |
| `ingest` total | 22.80 s |
| `refblend --no-eval` candidate scoring | 11.04 s |
| full-song decode, fuse, FLAC write | 6.87 s |
| `refblend` wall time | 18.00 s |
| **Start of metadata to finished FLAC** | **40.80 s** |

The output was a 48 kHz stereo FLAC of 386.25 s (75 MB). Network speed varies,
so the download time will change between runs. Commands:

```bash
./target/release/audio-reconstruct ingest --url URL --id Y9CSY2Yu94Q \
  --reference experiments/real/Y9CSY2Yu94Q/reference.flac \
  --out-root /tmp/ar-out --max-formats 5
./target/release/audio-reconstruct refblend --datasets real \
  --real-root /tmp/ar-out --split all --only Y9CSY2Yu94Q --no-eval \
  --out /tmp/ar-out/selection.json --write-dir /tmp/ar-out/out
```

Study JSON: `experiments/studies/refblend.json`. It holds the full selector
table, tuning summary, and per-song features and metrics.

Decision: keep the simple rule below for real YouTube songs. The reference-free
selector barely changes real results (about +0.03 dB SNR and −0.005 dB EW-LSD)
and improved both measures on only 3 of 6 real songs. The `refblend` selector
stays as a study tool.

## UnCodec experiment (frozen rule baseline)

UnCodec (`https://github.com/SmezMorePrakezz/UnCodec`, commit
`da9a43fad9b3c0a44b6aebc07783c73a46e06b56`) is an external PyTorch audio
restoration model. It was tested on the six real songs with the blender frozen.
The baseline to beat is the simple rule blend (spectral-weighted fmt140 AAC +
fmt251 Opus). Scoring uses the same Rust `metrics::evaluate` as
`experiments/real/results.json`: full song, aligned, one least-squares gain,
SNR gain in dB, and EW-LSD ≤20 kHz. The baseline was re-scored with the same
wrapper and matched the saved values exactly.

Setup: UnCodec checkpoints `ytopus251-e100.pt` and `ytaac140-e100.pt`, RTX 3080,
FP16, batch size 1, 4 s chunks with 50% overlap, noise seed 1234. Mean model
inference time was 4.78 s per full song (range 3.44–6.78 s over 24 runs).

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
17.765 / 0.712. UnCodec alone raises raw Opus SNR by +0.303 dB on average
(4/6 songs) but does not reach the rule blend. On raw AAC, UnCodec lowers mean
tone error strongly (2.963 → 1.059 dB) but also lowers SNR (19.235 → 18.940 dB)
and stays below the rule blend.

Main findings:

- No tested UnCodec variant beats the rule blend on both mean metrics.
- Blending before the model does not help. UnCodec on the rule blend loses
  SNR on average with both checkpoints and lowers tone quality.
- The best mean-SNR variant is UnCodec(fmt251) blended with raw fmt140. It beats
  the rule blend on both metrics for 4/6 songs (`9f0iRfOBb6A`, `OrhLn2XjMa8`,
  `V2uscv1zIds`, `Y9CSY2Yu94Q`), with SNR gains +0.127 to +0.601 dB and tiny
  LSD changes −0.001 to −0.003 dB. It loses on `RJzS9DuzalA` (SNR −0.260,
  LSD +0.008) and `U0jcdVHbgcM` (SNR −0.277, LSD +0.079).
- UnCodec outputs raise measured cutoff on average (about 20.6–21.6 kHz for
  blended/model outputs versus 19.5 kHz for the rule; up to 24 kHz on some
  songs). EW-LSD ≤20 kHz gives no credit for added content above 20 kHz.
- These are metric results from one fixed noise seed, not listening results.
  The checkpoints were trained on separate codecs, not on spectral blends.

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

## Selection rule

The rule works only with the encodings that are available:

1. For the low role, choose the available family with the highest matched-128
   low-band SNR (Sub/Bass/Low-mid profile).
2. For the high role, choose a different available family with the lowest
   matched-128 EW-LSD ≤20k (tone error).
3. Take the highest-bitrate copy in each chosen family and fuse with
   `spectral-weighted`. Turn fusion off if only one family is available.

Cutoff is reported as a bandwidth check only. It is not a quality score and is
not used by the active rule. The old cutoff rule is kept only for comparison.

## Real platform songs

Six valid songs are organized under `experiments/real/<video_id>/`. Each folder
has a copied `reference.flac`, unmodified yt-dlp streams in `copies/`, and
`manifest.json`:

| ID | Title | Streams |
|---|---|---|
| `OrhLn2XjMa8` | Bully | fmt139/140 AAC, fmt249/250/251 Opus |
| `V2uscv1zIds` | Water (feat. ZOHARA) | same |
| `RJzS9DuzalA` | Kaancepts 2 | same |
| `U0jcdVHbgcM` | American Kids | same |
| `9f0iRfOBb6A` | Solo Dolo (Nightmare) | same |
| `Y9CSY2Yu94Q` | Emergence | same |

Originals were copied, not moved or changed. The two older pairs
(`Y9CSY2Yu94Q`, `9f0iRfOBb6A`) were restored into the same layout with five
copies each.

### Reference check

`ingest` and `real-study` test each reference against every copy after
alignment and gain matching. The reference is rejected as bad (or leaked) if
any copy has SNR ≥ 35 dB, or SNR ≥ 30 dB with EW-LSD ≤ 0.10 dB. A normal lossy
stream is far below these values. The tool moves a rejected song folder to
`experiments/real_rejected/<video_id>/`, records `reference_valid: false` and
the check evidence in its manifest, and excludes it from fusions, profiles,
counts, and report statistics.

`zbcwKVOpeKM` (The Recipe (Bonus Track)) is rejected. Its Opus fmt251 copy
matches the reference at SNR 50.34 dB and EW-LSD 0.02 dB. The FLAC was likely
derived from that stream. This is a bad reference, not a bad blend, and the
tool does not use it. The rejected folder is
`experiments/real_rejected/zbcwKVOpeKM/`.

Verified results for the 6 valid songs (all select AAC fmt140 + Opus fmt251):

- Rule fusion beats the best single copy on SNR and EW-LSD for 6/6 songs.
  Mean ΔSNR +1.06 dB; mean ΔEW-LSD −0.15 dB.
- Simple average beats the best single copy on SNR for 6/6 and EW-LSD for 5/6.
  Mean ΔSNR +1.34 dB; mean ΔEW-LSD −0.05 dB.
- `RJzS9DuzalA` has an edit offset: its streams start 2.34 s before the reference
  and the reference has trailing silence. The aligner searches ±6 s and crops
  to the overlap; after alignment the song behaves normally (rule ΔSNR +0.47 dB,
  ΔEW-LSD −0.06 dB).
- Other valid songs pass the reference check with best-copy SNR from 13.48 dB
  (`U0jcdVHbgcM`) to 25.56 dB (`9f0iRfOBb6A`).
- Streams from one YouTube video are often encoded from the same platform
  master, so these real results are not an independent-copy estimate.

## Controlled results

Controlled data: 30 MUSDB18-HQ tracks, 19 lossy variants and 10 FLAC anchors
per track (570 lossy + 300 anchor rows). Matched-128k codecs are compared
separately with AAC ffmpeg and AAC FDK split out:

| variant | actual kbps | SNR dB | EW-LSD ≤20k | cutoff Hz |
|---|---:|---:|---:|---:|
| aac_ff_128 | 131.6 | 21.20 | 0.91 | 17105 |
| aac_fdk_128 | 129.5 | 25.64 | 1.22 | 15489 |
| opus_128 | 131.7 | 20.89 | 0.45 | 19488 |
| mp3_128 | 128.0 | 22.97 | 1.01 | 16373 |
| vorbis_128 | 118.1 | 20.65 | 0.63 | 18492 |

No family wins every measure. FDK AAC has the best SNR, Opus has the lowest
tone error and widest measured cutoff, and MP3 has the best low-band SNR.

Exact-rule and mixed-encoding test (30 tracks, 20 s clips, 25 sets × 2 methods):

| availability | rule picks | SNR Δ vs best single | SNR wins | EW-LSD Δ vs best | EW-LSD wins |
|---|---|---:|---:|---:|---:|
| all five 128k families | MP3 + Opus (30/30) | +1.13 dB | 25/30 | −0.10 dB | 30/30 |
| AAC ffmpeg + Opus | AAC ffmpeg + Opus (30/30) | +1.76 dB | 30/30 | −0.08 dB | 30/30 |
| AAC FDK + Opus | AAC FDK + Opus (30/30) | −0.84 dB | 9/30 | −0.12 dB | 28/30 |
| no Opus | MP3 + Vorbis (30/30) | +0.87 dB | 23/30 | −0.11 dB | 27/30 |

The old report line `aac: 30` was not a rule failure: that test supplied only
AAC and Opus copies, so the rule could not pick MP3.

When mixing helps and when it does not:

- Cross-family pairs at comparable bitrate help most; MP3 + Opus, AAC ffmpeg +
  Opus, and Opus + Vorbis all improved both mean SNR and mean tone error.
- Adding a weak low-bitrate copy hurts: AAC ffmpeg 64k + 128k lost SNR on 30/30
  tracks (ΔSNR −3.26 dB, ΔEW-LSD +0.13 dB), and AAC ffmpeg 64k + Opus 128k lost
  on 30/30 (ΔSNR −2.95 dB, ΔEW-LSD +0.22 dB).
- Same-codec 64k + 128k pairs also hurt on 30/30; Opus 128k + 160k helped
  (ΔSNR +0.81 dB, ΔEW-LSD −0.04 dB, SNR wins 29/30).
- Three-codec sets helped: AAC ffmpeg + Opus + MP3 gave ΔSNR +2.36 dB and
  ΔEW-LSD −0.13 dB, both winning 30/30.
- FDK AAC + Opus is a tradeoff: tone improves on 28/30 but SNR loses because
  FDK's single-copy waveform SNR is already high.

Spectral-weighted versus simple average (paired over all 750 set/track pairs):

- SNR: spectral minus average is −0.31 dB (95% CI −0.32 to −0.29); average wins
  734/750 pairs. Simple average has higher waveform SNR.
- EW-LSD ≤20k: spectral minus average is −0.04 dB (95% CI −0.04 to −0.04);
  spectral wins 713/750 pairs. Spectral-weighted has lower tone error.
- The same tradeoff is visible in the synthetic sample: ΔSNR −0.35 dB,
  ΔEW-LSD −0.08 dB. Do not call spectral-weighted a clear winner; it trades
  waveform SNR for tone.

## ViSQOL (external measurement)

ViSQOL v3 (`speequal==3.3.3.post1`, audio mode, 48 kHz mono) ran externally as
a measurement only. The project stores its results and no longer includes the
Python wrapper or environment. Scoring used a 30 s window from 60 s,
gain-matched, with alignment.

| group | clip | ViSQOL MOS |
|---|---|---:|
| controlled test (n=15, MP3+Opus rule pair) | mp3_128 | 4.1047 |
| | opus_128 | 4.4773 |
| | spectral_weighted | 4.4848 |
| | waveform_avg | 4.4682 |
| real valid subset (n=4, AAC+Opus rule pair) | aac_fmt140 | 4.1024 |
| | opus_fmt251 | 4.5989 |
| | spectral_weighted | 4.6083 |
| | waveform_avg | 4.5546 |

- Controlled: spectral minus average is +0.0165 MOS (median −0.0036, 7/15
  wins); they are nearly tied. Both beat MP3 by about +0.38 MOS (15/15) and are
  roughly tied with Opus alone (+0.008 / −0.009 MOS).
- Real valid subset: spectral minus average is +0.0537 MOS (median +0.0402,
  4/4 wins); spectral minus Opus alone is +0.0094 MOS (4/4 wins). The subset
  excludes rejected `zbcwKVOpeKM` and does not include the later-restored
  `Y9CSY2Yu94Q` and `9f0iRfOBb6A` (the external ViSQOL run happened before they
  were restored).
- ViSQOL is a perceptual estimate, not a listening test. Full per-track scores:
  `experiments/validation/results/visqol_fusion.json`.

## Blind listening test

`experiments/listening/index.html` is a 6-track blind A/B page (15 s clips from
60 s, controlled test tracks, exact-rule MP3+Opus pair). Each track has a
reference player and hidden clips A and B: one is simple average, one is
spectral-weighted. A and B order differs by track. `answer_key.json` reveals the
mapping and must stay closed until listeners finish. Answers download as JSON;
no listener responses have been collected yet.

A local server for the page was started on `http://127.0.0.1:8780/index.html`.

### Real YouTube blind test

`experiments/listening_real/index.html` is a blind page built from the 6 valid
real songs. Each clip is a 15 s excerpt from 50 s of the aligned song. The
reference clip is the FLAC copy. A, B, C and D are four hidden clips: raw
YouTube AAC, raw YouTube Opus, spectral-weighted blend, and simple waveform
average. All four come from the rule-selected copies (AAC fmt140 + Opus fmt251)
after alignment.

The answer key is in a side panel. Every answer stays hidden until you click
"Show answer" for that track. You can hide it again and reveal other answers
one at a time. The page loads `answer_key.json` only when you first show an
answer. Choices (A/B/C/D or no clear difference) can be downloaded as JSON.

Local server: `http://127.0.0.1:8781/index.html`. Rebuild with:

```bash
./target/release/audio-reconstruct listening-test-real
```

### Null test page

`experiments/listening_real/null/index.html` has 30 s clips from 30 s of each
song. For each song it makes three leftovers (residuals) against the FLAC
reference, after alignment and one overall gain match: Opus − FLAC,
spectral-weighted blend − FLAC, and simple waveform average − FLAC. The
leftovers are 24-bit FLAC files for listening, and each song has four
spectrograms on one shared colour scale (relative to that song's FLAC spectral
peak). The page shows residual RMS, level-matched SNR, raw equal-gain SNR, the
gain in dB, the detected source lag, the correlation after alignment, and the
identical-file control result. A strict null test uses equal gain; the raw SNR
keeps any level error. A leftover shows difference from the original, not which
version sounds closer. A fourth panel shows a shared-scale spectrogram of simple
average − spectral blend, without audio. It shows where the two blends differ,
not error against the FLAC reference.

Spectrograms are computed with a 4096-sample Hann window (about 85 ms),
a 512-sample hop (about 10.7 ms), and 11.7 Hz FFT bins. The data grid is
688 × 324 cells, one cell per canvas plot pixel. The page embeds raw 8-bit
cell values (canvas only) and uses `image-rendering: pixelated`; there is no
image interpolation or lossy compression. The difference tables under each
song compare the full-precision spectrogram of each version with the FLAC
spectrogram cell by cell over the whole grid: mean absolute level difference,
RMS difference, share of cells within/outside ±3 dB, and baseline-normalized
values with FLAC as 0% error and raw Opus as the 100% error baseline. Recovered
% = (raw Opus error − version error) ÷ raw Opus error × 100 on the same metric;
negative means worse than raw Opus. These percentages are relative to the Opus
baseline, not a percent of sound quality. This is spectral magnitude only; it
ignores phase and is not an audibility or quality score.

Local server: `http://127.0.0.1:8781/null/index.html`. Rebuild with:

```bash
./target/release/audio-reconstruct null-test
```

## Artifacts

- `experiments/real/` - six valid song folders, copies, manifests, `results.json`
- `experiments/real_rejected/` - rejected bad-reference folder (`zbcwKVOpeKM`)
- `experiments/profiles/profiles.json` - active profiles (600 entries, 36 tracks)
- `experiments/profiles/README.txt` - profile summary
- `experiments/validation/dataset/musdb_cc30/` - controlled references, encodes,
  manifest, and splits
- `experiments/validation/results/` - metrics, old fusion/neural summaries,
  `visqol_fusion.json`
- `experiments/studies/` - mix study JSON/rows, synthetic sample,
  `refblend.json` reference-free blend study, and `uncodec.json` UnCodec
  experiment results
- `experiments/listening/` - blind test page, audio, answer key, manifest
- `experiments/listening_real/` - real YouTube blind test page, audio, manifest,
  and hidden side-panel answer key
- `experiments/listening_real/null/` - null-test audio residuals (Opus and
  blends against FLAC), shared-scale spectrogram page, and manifest
- `RUN_REPORT.md` - consolidated Markdown report for the null-test run and the
  current validation results
- `experiments/validation/VALIDATION_REPORT.md` and `report.html` - full report
  (copy at `experiments/profiles/report-profiles.html`)
- `experiments/validation/report_manifest.json` - report input hashes

The 30-track report and HTML are generated by:

```bash
./target/release/audio-reconstruct full-report
```

Rebuild the full analysis chain with:

```bash
./target/release/audio-reconstruct profiles
./target/release/audio-reconstruct real-study
./target/release/audio-reconstruct mix-study --seconds 20 --threads 8
./target/release/audio-reconstruct listening-test --tracks 6 --seconds 15 --start 60
./target/release/audio-reconstruct listening-test-real --seconds 15 --start 50
./target/release/audio-reconstruct null-test --seconds 30 --start 30
./target/release/audio-reconstruct full-report
```

## Metrics

Reference comparison after alignment and gain matching:

- SNR dB: waveform accuracy (higher is better). Stereo side SNR is reported too.
- EW-LSD ≤20k: energy-weighted log-spectral distance below 20 kHz (lower is
  better). EW-LSD ≤16k excludes the air band.
- Cutoff Hz: highest frequency within 60 dB of the strongest spectral bin. It
  measures bandwidth, not perceived quality.
- Nine-band SNR/EW-LSD, transient/onset SNR, and stereo side/mid metrics are in
  the JSON rows and report tables.

## Limits

- The controlled test encodes directly from the pristine reference. Real
  streams are often re-encodes of one platform master, different edits, or
  out of sync; expect smaller gains.
- A FLAC that is derived from one of the streams is not an independent
  reference. The reference check rejects it and excludes it; it is not a
  failure of blending.
- Cutoff does not measure sound quality; Opus at 48k can show a wider cutoff
  than at 160k.
- No listener responses exist yet. Small ViSQOL or LSD differences need blind
  listening before they support strong claims.
- The old Python pipeline, environments, AudioSR model cache, and stale Python
  report template were removed. Historical neural/AudioSR JSON results remain
  in `experiments/validation/results/` as evidence and are labeled historical
  in the report.
