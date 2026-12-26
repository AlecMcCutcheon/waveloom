# WaveLoom

**A research atlas of algorithmic audio reconstruction.**

Can several lossy copies of the same audio be combined into something closer to the lossless original? WaveLoom tests that question with a small Rust blender, a controlled codec matrix, six real platform songs, an independent 24-track open-license set and a synthetic sample. It publishes the wins, the failures, the reviewer corrections and the data.

- **Read the research:** [research/paper.md](research/paper.md)
- **Visit the site:** <https://alemccutcheon.github.io/waveloom/> (source in [`docs/`](docs/))
- **Codec literature review:** [research/codec-literature.md](research/codec-literature.md)
- **Reviewer reports:** [research/reviews/](research/reviews/)

License split: code [MIT](LICENSE) · research text, charts and data [CC BY 4.0](LICENSE-CONTENT) · project-generated synthetic audio [CC0 1.0](LICENSE-AUDIO).

**No copyrighted audio is hosted in this repo or on the site.** Real-song audio, controlled MUSDB18 audio, open-license corpus audio, model weights and local listening pages stay out of git. The only playable audio is the seven-file synthetic set in [`docs/audio/synthetic/`](docs/audio/synthetic/), cleared under CC0 and listed with hashes in [`docs/audio/manifest.json`](docs/audio/manifest.json).

## Current status (2026-12-26)

- **Production baseline:** the frozen simple rule blend — spectral-weighted fusion of fmt140 AAC and fmt251 Opus, in that order, via [`presets/rule-v1.json`](presets/rule-v1.json). It beats the best single copy on both metrics on 6/6 real songs (+1.06 dB SNR, −0.15 dB EW-LSD). Mean over six songs: **20.295 dB SNR / 0.565 dB EW-LSD**.
- **UnCodec (neural restoration): shelved.** Results are kept as archived evidence in `experiments/studies/uncodec.json`; no model code, checkpoints or runtime are in the product.
- **Raw AAC low band: failed held-out and open tests, exploratory only.** The six-song sweep gave **+0.537 dB SNR / −0.0140 dB EW-LSD** at 1000 Hz (5/6 both), but the cutoff was tuned on those songs. On 30 controlled tracks (15 dev / 15 test) the predeclared 1000 Hz variant was **worse on both metrics**: ΔSNR **−0.949 dB** (track-clustered 95% CI −1.259 to −0.655), ΔEW-LSD **+0.0594 dB** (CI 0.0483 to 0.0724), 0/30 both-metric wins; test split ΔSNR −1.011 dB. On 24 independent open-license tracks it also lost: ΔSNR **−1.208 dB** (CI −1.632 to −0.688), ΔEW-LSD **+0.0568 dB** (CI 0.0389 to 0.0767), 2/24 both-metric wins. Every cutoff hurt mean tone error. It is not promoted; the frozen rule stays in production. Sources: `research/experiments/low-band-results.json`, `research/experiments/lowband-heldout-results.json`, `research/experiments/open-set-results.json`.
- **Open-license check (mixed).** On 24 independent open-license FLAC tracks in 7 recording groups (first 20 s, fixed 30-track profiles, five 128k direct encodes; audio not tracked), fixed profiles chose MP3+Opus on 24/24. Against the best member per metric, the rule won both metrics on **15/24** and lowered mean tone error (ΔEW-LSD **−0.0329 dB**; track CI −0.0586 to −0.0096, recording-group CI −0.0738 to +0.0049, includes zero), but its mean SNR gain did not hold (ΔSNR **−0.215 dB**, CI −1.387 to +0.851; median +0.555 dB). The AAC ffmpeg + Opus pair (same pairing as `rule-v1`, on 128k proxies) won both metrics on **21/24** (ΔSNR **+1.242 dB**, track CI +0.709 to +1.690, group CI −0.006 to +1.729; ΔEW-LSD −0.0447 dB, group CI −0.0556 to −0.0244). The corpus is small and skewed: 20/24 tracks come from three recording groups. Sources: `research/open/open-corpus.json`, `research/experiments/open-set-results.json`.
- **Review follow-ups:** rule choices replay with leave-one-track-out profiles (150/150 rows; family order stable in 30/30 folds); dev-only profiles (15 tracks, 285 entries) reproduce 75/75 locked test-track choices (test split SNR 25.98 dB, EW-LSD 0.270); track-clustered CIs are primary (ΔSNR −0.31 dB, CI −0.35 to −0.27; ΔEW-LSD −0.040 dB, CI −0.056 to −0.026); rerunnable results record SNR ≤20 kHz, sample/4x true peak and clipped share >0.99; `full-report` validates inputs, honours `--out-md`/`--out-html` and writes atomically; WAV and FLAC outputs write through temp files; 38 tests pass (28 library unit + 3 production CLI parser + 7 CLI/audio integration) with no compiler warnings.
- **Gain-matching fix:** band-weighted blending now matches every input to source 0 with one least-squares gain in `src/blend.rs`; a unit test covers it. `presets/rule-v1.json` is unchanged.
- **No listening responses yet.** ViSQOL is an external estimate, not a listening test. Raw real rule-blend outputs exceed full scale on 6/6 songs (worst true peak 2.92 dBFS); the production CLI scales peaks above 0.99 to 0.98.

| Version on six real songs (full song) | Mean SNR dB | Mean EW-LSD ≤20k dB | Δ vs rule (SNR / LSD) | Status |
|---|---:|---:|---:|---|
| Raw fmt140 AAC | 19.235 | 2.963 | −1.060 / +2.399 | raw copy |
| Raw fmt251 Opus | 17.765 | 0.712 | −2.530 / +0.147 | raw copy |
| Rule pair, plain average | 20.578 | 0.661 | +0.282 / +0.096 | baseline method |
| All five copies, spectral blend | 17.544 | 0.690 | −2.751 / +0.126 | negative |
| **Frozen rule blend** | **20.295** | **0.565** | 0 / 0 | **kept baseline** |
| UnCodec best mean-SNR variant (model Opus + raw AAC → blend) | 20.444 | 0.578 | +0.149 / +0.013 | shelved |
| Model Opus in 16–20 kHz only | 20.333 | 0.577 | +0.037 / +0.012 | exploratory |
| Raw AAC below 500 Hz | 20.764 | 0.552 | +0.469 / −0.013 | exploratory |
| **Raw AAC below 1000 Hz** | **20.832** | **0.550** | **+0.537 / −0.014** | **exploratory** |
| Raw AAC below 1000 Hz + model Opus air | 20.877 | 0.562 | +0.582 / −0.002 | exploratory |
| `refblend` selector (30 s clips, not full songs) | 21.017 | 0.460 | +0.032 / −0.005* | study tool |

\* Against its own 30 s clip rule baseline (20.986 / 0.465 dB); 3/6 both-metric wins. Not comparable with full-song rows.

Held-out check at the predeclared 1000 Hz cutoff on 30 controlled tracks: ΔSNR −0.949 dB (CI −1.259 to −0.655), ΔEW-LSD +0.0594 dB (CI 0.0483 to 0.0724), 0/30 both-metric wins. On 24 independent open-license tracks the same cutoff gave ΔSNR −1.208 dB (CI −1.632 to −0.688), ΔEW-LSD +0.0568 dB (CI 0.0389 to 0.0767), 2/24 both-metric wins. The low-band rows above stay exploratory and are not promoted.

## Quick start

Requirements: Rust toolchain, `ffmpeg` and `ffprobe`. Platform ingest also needs a local `bin/yt-dlp` (not tracked).

```bash
cargo test --offline
cargo build --release --offline

# Production binary: plain average or frozen rule blend (AAC copy first, Opus copy second)
./target/release/audio-reconstruct average song.fmt140.m4a song.fmt251.webm --out avg.wav
./target/release/audio-reconstruct blend --config presets/rule-v1.json \
  song.fmt140.m4a song.fmt251.webm --out rule.wav
```

The production binary takes copies plus a config and writes a WAV (optionally FLAC). It has no research, report or model commands. Band-weighted configs are documented in [`presets/README.md`](presets/README.md).

Research, validation and reporting live in the second binary:

```bash
./target/release/audio-lab --help
# analyze, reconstruct, report, ingest, real-study, mix-study, lowband-heldout,
# open-study, profiles, profile-reconstruct, refblend, listening-test,
# listening-test-real, null-test, full-report
```

## Repository layout

| Path | Contents |
|---|---|
| `src/bin/audio-reconstruct.rs`, `src/blend.rs`, `src/lib.rs` | Production blender: alignment, gain matching, average, config blend, metrics |
| `src/bin/audio-lab.rs`, other `src/` modules | Research tools (studies, ingestion, reports, null tests, refblend) |
| `presets/` | `rule-v1.json` frozen baseline and config schema notes |
| `experiments/real/results.json` | Six full real songs: copies, fusions, reference check, caveats (audio not tracked) |
| `experiments/studies/` | `mix_study.json`, `mix_rows.jsonl`, `synthetic_rows.jsonl`, `refblend.json`, `uncodec.json` (shelved), `uncodec_filtered.json` |
| `experiments/validation/results/` | Controlled codec matrix metrics, summaries, ViSQOL results, historical neural results |
| `experiments/profiles/profiles.json` | Codec profiles: 36 tracks / 600 entries (570 controlled + 30 real) |
| `research/open/open-corpus.json` | 24-track open-license manifest: URLs, creators, licenses, durations, sizes, SHA-256 (audio not tracked) |
| `research/experiments/open-set-results.json` | Independent open-license study: 24 tracks, rule sets, low-band cutoffs, category aggregates |
| `experiments/listening_real/null/manifest.json` | Null-test residual tables (audio pages are local-only) |
| `research/paper.md` | Central research paper (source for the site's paper page) |
| `research/codec-literature.md` | AAC/Opus/MP3/Vorbis artifacts, listening evidence, hypotheses H1–H5 |
| `research/reviews/` | R1–R6 reports, issue lists, low-band report, site outline, audio inventory |
| `research/experiments/low-band-results.json` | Raw-AAC low-band sweep, partial weights, leave-one-song-out selection |
| `research/experiments/lowband-heldout-results.json` | Held-out low-band test on 30 controlled tracks (negative; predeclared 1000 Hz) |
| `tests/cli.rs` | CLI/audio integration tests (ffmpeg-gated WAV I/O, configs, guard, full-report flags) |
| `docs/` | Static GitHub Pages site (no external assets): HTML, CSS, JS, data JSON, spectrogram WebP, synthetic audio |
| `tools/` | `build_site_data.py`, `build_site.py`, `check_site.py` |
| `RUN_REPORT.md` | Historical local-data report (2026-12-25 snapshot) with a current-status banner |

## Datasets and what they can prove

- **Real songs:** six valid full songs (`9f0iRfOBb6A`, `OrhLn2XjMa8`, `RJzS9DuzalA`, `U0jcdVHbgcM`, `V2uscv1zIds`, `Y9CSY2Yu94Q`) from one platform, each with a FLAC reference and up to five copies. `zbcwKVOpeKM` was rejected because its reference matched fmt251 at 50.34 dB SNR. Six songs is a small sample. `OrhLn2XjMa8` has a reference decode error near 71.9 s; `RJzS9DuzalA` streams start 2.34 s before the reference.
- **Controlled matrix:** 30 MUSDB18-HQ tracks, first 20 s, 19 lossy variants at 64–160 kbps (570 rows) plus 10 downsampled FLAC anchors (300 rows). Source audio is academic/non-commercial and never hosted. Rule rows use leave-one-track-out family profiles (150/150 replayed; family order stable in 30/30 folds); dev-only profiles from the 15 dev tracks reproduce 75/75 locked test-split choices. This is still one 30-track corpus (MB-01).
- **Open-license set:** 24 FLAC tracks in 7 recording groups (10 public domain, 3 CC0, 9 CC BY 4.0, 2 CC BY-SA; 8 orchestral, 8 band, 4 piano, 1 guitar, 1 dobro/folk, 2 vocal), first 20 s, five matched 128k direct encodes, fixed 30-track profiles. Source URLs, creators, license URLs, recording groups and SHA-256 are in `research/open/open-corpus.json`; the audio stays outside git. Small, skewed sample (20/24 tracks from three groups): rule wins both on 15/24 with mean tone error lower at track level only (group CI includes zero) and no mean SNR gain; AAC+Opus pair wins both on 21/24; low band wins both on 2/24 at 1000 Hz.
- **Synthetic sample:** one 12 s project-generated track with five lossy copies and blends. Playable on the site's audio page; demo only.
- **Listening:** no responses collected. The blind listening pages (`experiments/listening/`, `experiments/listening_real/`) are local-only and not in git; their manifests and null-test tables are tracked.

## What reviewers found and what is open

Six reviewers audited the public snapshot; see [`research/reviews/`](research/reviews/) and the site's reviews page for issue-by-issue status. Fixed for the public site: tracked result JSON/manifests, sanitized local paths, removed tracked HTML reports with audio controls, audio gate and manifest, shelved wording for UnCodec, corrected counts (`36 tracks / 600 entries`, `66 dataset-song cases across 36 unique tracks`, `+0.302 dB` raw Opus model gain), and the band-weighted gain bug.

Addressed in the review follow-up: MB-01 direct leakage and locked-split replay (leave-one-track-out 150/150 rows; dev-only profiles 75/75 on test rows), MB-02 held-out test (predeclared 1000 Hz failed on 30 controlled tracks; not promoted), open-license follow-up (`audio-lab open-study`, 24 tracks in 7 recording groups, manifest only, audio outside git: rule wins both 15/24 with only a track-level tone gain (group CI includes zero) and no mean SNR gain; AAC+Opus pair wins both 21/24; low band fails again with 2/24 both wins and group CIs excluding zero), MB-03 (track-clustered bootstrap is primary), MB-06 for rerunnable results (SNR ≤20 kHz, peak/true peak/clipped share; Orh flagged), MB-08 wording, ARCH-004 (one testable CLI parser, help no longer exits, `--` supported), ARCH-008 WAV 4 GB guard, ARCH-009 product WAV/FLAC writes via temp+rename, ARCH-010 (38 tests), ARCH-011 (warnings cleared; CI runs tests, build and site checks), ARCH-012/R6-002 preset docs and report guard, R6-003 local-data setup section.

Still open:
- **MB-01 external part:** initial 24-track open-license test done (fixed profiles pick MP3+Opus 24/24; 15/24 both wins, no mean SNR gain, tone gain only at track level because the 7-group CI includes zero; AAC+Opus pair wins both 21/24). The set is small and skewed; a larger predeclared open corpus (jazz, electronic, more vocals) is needed.
- **MB-02 open audio:** the 1000 Hz low band also failed on 24 open-license tracks (2/24 both wins; both group-clustered CIs exclude zero); no listening test exists.
- **MB-06 archived rows:** UnCodec/filtered study rows predate the new fields and cannot be rerun here.
- **Other architecture items:** STFT and band tables are still repeated (ARCH-006); whole-file methods have no gain-match option (ARCH-005, policy documented); research commands still use repo-relative paths (ARCH-007); ingest needs yt-dlp/node/ffmpeg and audio stays 48 kHz stereo (ARCH-008); some research writers are not atomic and rustfmt/clippy are not gated (ARCH-009, ARCH-011).
- **No listening test**, six songs from one platform and the small skewed open set remain the largest evidence limits.

Production stays on the frozen rule until a replacement wins a fair held-out test on both metrics with no song losing badly.

## Rebuilding the site

The site data and HTML build from tracked JSON alone. No audio input is needed.

```bash
python3 tools/build_site_data.py   # optional: regenerate docs/data/*.json + audio manifest
python3 tools/build_site.py        # all HTML pages; paper.html is rendered from research/paper.md
python3 tools/check_site.py        # audio gate, manifest hashes, links, no local paths
```

`tools/check_site.py` enforces: only manifest-listed audio under `docs/audio/`; hashes match; `<audio>` appears only on `audio.html`; no local path patterns or external asset URLs; internal links and data files resolve; every page has the license and no-copyright-audio notice. CI (`.github/workflows/ci.yml`) runs `cargo test`, `cargo build --release` and the site checks.

## Local data setup

These commands work from a clean clone with tracked JSON only (no audio):

- `cargo test --offline` and `cargo build --release --offline` — ffmpeg audio tests skip when ffmpeg is absent.
- `./target/release/audio-lab mix-study --from-rows` — rebuilds the mix study summary and rule audit from tracked JSON.
- `./target/release/audio-lab profiles` — rebuilds codec profiles from tracked metrics, splits, manifests and real-song results.
- `./target/release/audio-lab full-report` — rewrites the tracked validation report from tracked results.
- `python3 tools/build_site_data.py`, `python3 tools/build_site.py` and `python3 tools/check_site.py` — rebuild and check the site.

Commands that need local-only data (not tracked):

- `ffmpeg` and `ffprobe` on `PATH` for decoding, encoding and audio tests.
- Controlled MUSDB18 audio under `experiments/validation/dataset/` for `mix-study` (without `--from-rows`), `lowband-heldout`, `refblend` and matrix encoding.
- Open-license FLAC corpus: download the 24 files listed in `research/open/open-corpus.json` to a folder outside the repo (pass it as `--audio-root DIR`), verify their SHA-256, then run `./target/release/audio-lab open-study --audio-root DIR --out research/experiments/open-set-results.json`. Temporary 20 s clips are deleted and the output contains no local paths.
- Real-song copies and reference FLACs under `experiments/real/` for `real-study`, `listening-test-real` and real listening pages.
- Local `bin/yt-dlp`, node and ffmpeg for `ingest`. Audio is limited to 48 kHz stereo.

Real-song copies, MUSDB18 source audio, open-license corpus audio, local listening pages and model weights never enter git. Archived UnCodec results cannot be regenerated from this repo; they are evidence only.

## Citing and license

If you use the code, data, charts or text, credit **WaveLoom / Alec McCutcheon** and link the repository. Code is MIT; research text, charts, tables and data are CC BY 4.0; project-generated synthetic audio is CC0 1.0. Corrections and new evidence are welcome as issues or pull requests — a finding that fails a retest is still a result worth keeping.
