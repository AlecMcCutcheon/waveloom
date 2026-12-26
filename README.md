# WaveLoom

**A research atlas of algorithmic audio reconstruction.**

Can several lossy copies of the same audio be combined into something closer to the lossless original? WaveLoom tests that question with a small Rust blender, a controlled codec matrix, six real platform songs and a synthetic sample. It publishes the wins, the failures, the reviewer corrections and the data.

- **Read the research:** [research/paper.md](research/paper.md)
- **Visit the site:** <https://alemccutcheon.github.io/waveloom/> (source in [`docs/`](docs/))
- **Codec literature review:** [research/codec-literature.md](research/codec-literature.md)
- **Reviewer reports:** [research/reviews/](research/reviews/)

License split: code [MIT](LICENSE) · research text, charts and data [CC BY 4.0](LICENSE-CONTENT) · project-generated synthetic audio [CC0 1.0](LICENSE-AUDIO).

**No copyrighted audio is hosted in this repo or on the site.** Real-song audio, controlled MUSDB18 audio, model weights and local listening pages stay out of git. The only playable audio is the seven-file synthetic set in [`docs/audio/synthetic/`](docs/audio/synthetic/), cleared under CC0 and listed with hashes in [`docs/audio/manifest.json`](docs/audio/manifest.json).

## Current status (2026-12-26)

- **Production baseline:** the frozen simple rule blend — spectral-weighted fusion of fmt140 AAC and fmt251 Opus, in that order, via [`presets/rule-v1.json`](presets/rule-v1.json). It beats the best single copy on both metrics on 6/6 real songs (+1.06 dB SNR, −0.15 dB EW-LSD). Mean over six songs: **20.295 dB SNR / 0.565 dB EW-LSD**.
- **UnCodec (neural restoration): shelved.** Results are kept as archived evidence in `experiments/studies/uncodec.json`; no model code, checkpoints or runtime are in the product.
- **Raw AAC low band: promising, exploratory.** Raw AAC below 1000 Hz gives **+0.537 dB SNR / −0.0140 dB EW-LSD** (median +0.440 / −0.0158, 5/6 songs winning both). It is not promoted: cutoffs were tuned on the same six songs and `RJzS9DuzalA` loses SNR at every cutoff. A full cutoff sweep (100–2000 Hz), partial-weight check and leave-one-song-out selection are archived in `research/experiments/low-band-results.json`.
- **Gain-matching fix:** band-weighted blending now matches every input to source 0 with one least-squares gain in `src/blend.rs`; a unit test covers it. `presets/rule-v1.json` is unchanged.
- **No listening responses yet.** ViSQOL is an external estimate, not a listening test.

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
# analyze, reconstruct, report, ingest, real-study, mix-study, profiles,
# profile-reconstruct, refblend, listening-test, listening-test-real, null-test, full-report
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
| `experiments/listening_real/null/manifest.json` | Null-test residual tables (audio pages are local-only) |
| `research/paper.md` | Central research paper (source for the site's paper page) |
| `research/codec-literature.md` | AAC/Opus/MP3/Vorbis artifacts, listening evidence, hypotheses H1–H5 |
| `research/reviews/` | R1–R6 reports, issue lists, low-band report, site outline, audio inventory |
| `research/experiments/low-band-results.json` | Raw-AAC low-band sweep, partial weights, leave-one-song-out selection |
| `docs/` | Static GitHub Pages site (no external assets): HTML, CSS, JS, data JSON, spectrogram WebP, synthetic audio |
| `tools/` | `build_site_data.py`, `build_site.py`, `check_site.py` |
| `RUN_REPORT.md` | Historical local-data report (2026-12-25 snapshot) with a current-status banner |

## Datasets and what they can prove

- **Real songs:** six valid full songs (`9f0iRfOBb6A`, `OrhLn2XjMa8`, `RJzS9DuzalA`, `U0jcdVHbgcM`, `V2uscv1zIds`, `Y9CSY2Yu94Q`) from one platform, each with a FLAC reference and up to five copies. `zbcwKVOpeKM` was rejected because its reference matched fmt251 at 50.34 dB SNR. Six songs is a small sample. `OrhLn2XjMa8` has a reference decode error near 71.9 s; `RJzS9DuzalA` streams start 2.34 s before the reference.
- **Controlled matrix:** 30 MUSDB18-HQ tracks, first 20 s, 19 lossy variants at 64–160 kbps (570 rows) plus 10 downsampled FLAC anchors (300 rows). Source audio is academic/non-commercial and never hosted. Family ordering is in-sample for the rule until a leave-one-track-out rerun (MB-01).
- **Synthetic sample:** one 12 s project-generated track with five lossy copies and blends. Playable on the site's audio page; demo only.
- **Listening:** no responses collected. The blind listening pages (`experiments/listening/`, `experiments/listening_real/`) are local-only and not in git; their manifests and null-test tables are tracked.

## What reviewers found and what is open

Six reviewers audited the public snapshot; see [`research/reviews/`](research/reviews/) and the site's reviews page for issue-by-issue status. Fixed for the public site: tracked result JSON/manifests, sanitized local paths, removed tracked HTML reports with audio controls, audio gate and manifest, shelved wording for UnCodec, corrected counts (`36 tracks / 600 entries`, `66 dataset-song cases across 36 unique tracks`, `+0.302 dB` raw Opus model gain), and the band-weighted gain bug.

Still open:
- **MB-01:** controlled family profiles reuse the 30 evaluation tracks; rerun with leave-one-track-out or a held-out set.
- **MB-02:** low-band cutoffs were chosen on the same six songs; test a predeclared cutoff on held-out cleared/open audio.
- **MB-03:** reported CIs treat 750 correlated rows as independent; use a track-clustered bootstrap.
- **MB-06:** general result files lack clipping/true-peak fields and SNR ≤20 kHz; the low-band sweep records peak/clipped share.
- **R6-002:** `full-report` should fail loudly on incomplete checkouts and honour its output flags.
- **ARCH-010:** audio I/O and CLI integration tests are still thin.
- **No listening test** and **six songs from one platform** remain the largest evidence limits.

Production stays on the frozen rule until a replacement wins a fair held-out test on both metrics with no song losing badly.

## Rebuilding the site

The site data and HTML build from tracked JSON alone. No audio input is needed.

```bash
python3 tools/build_site_data.py   # optional: regenerate docs/data/*.json + audio manifest
python3 tools/build_site.py        # all HTML pages; paper.html is rendered from research/paper.md
python3 tools/check_site.py        # audio gate, manifest hashes, links, no local paths
```

`tools/check_site.py` enforces: only manifest-listed audio under `docs/audio/`; hashes match; `<audio>` appears only on `audio.html`; no local path patterns or external asset URLs; internal links and data files resolve; every page has the license and no-copyright-audio notice. CI (`.github/workflows/ci.yml`) runs `cargo test`, `cargo build --release` and the site checks.

## Local data notes

Real-song copies, MUSDB18 source audio, `bin/yt-dlp`, listening pages and model checkpoints are not tracked. Commands in `audio-lab` that read them need a local data setup:

- `ingest` downloads platform copies from one URL with local `bin/yt-dlp` and a local reference FLAC.
- `real-study`, `mix-study`, `profiles`, `refblend`, `listening-test-real` and `null-test` read local audio under `experiments/` and write ignored or tracked result files.
- `full-report` regenerates `experiments/validation/VALIDATION_REPORT.md` from local results; do not run it on an incomplete checkout.
- Archived UnCodec results cannot be regenerated from this repo; they are evidence only.

## Citing and license

If you use the code, data, charts or text, credit **WaveLoom / Alec McCutcheon** and link the repository. Code is MIT; research text, charts, tables and data are CC BY 4.0; project-generated synthetic audio is CC0 1.0. Corrections and new evidence are welcome as issues or pull requests — a finding that fails a retest is still a result worth keeping.
