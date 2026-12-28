# WaveLoom

**A research atlas of algorithmic audio reconstruction.**

Can several lossy copies of the same audio be combined into something closer to the lossless original? WaveLoom tests that question with a small Rust blender, a controlled codec matrix, six real platform songs, an independent 50-track open-license set and a synthetic sample. It publishes the wins, the failures, the agent review corrections and the data. All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review.

- **Read the research:** [research/paper.md](research/paper.md)
- **Visit the site:** <https://alemccutcheon.github.io/waveloom/> (source in [`docs/`](docs/))
- **Codec literature review:** [research/codec-literature.md](research/codec-literature.md)
- **Agent review reports:** [research/reviews/](research/reviews/) (R1–R8; AI sub-agents, not human peer review)

License split: code [MIT](LICENSE) · research text, charts and data [CC BY 4.0](LICENSE-CONTENT) · project-generated synthetic audio [CC0 1.0](LICENSE-AUDIO).

**No copyrighted audio is hosted in this repo or on the site.** Real-song audio, controlled MUSDB18 audio, open-license corpus audio, model weights and local listening pages stay out of git. The only playable audio is the seven-file synthetic set in [`docs/audio/synthetic/`](docs/audio/synthetic/), cleared under CC0 and listed with hashes in [`docs/audio/manifest.json`](docs/audio/manifest.json).

## Current status (2026-12-28)

- **Production baseline:** the frozen simple rule blend — spectral-weighted fusion of fmt140 AAC and fmt251 Opus, in that order, via [`presets/rule-v1.json`](presets/rule-v1.json). It beats the best single copy on both metrics on 6/6 real songs (+1.06 dB SNR, −0.15 dB EW-LSD). Mean over six songs: **20.295 dB SNR / 0.565 dB EW-LSD**.
- **UnCodec (neural restoration): shelved.** Results are kept as archived evidence in `experiments/studies/uncodec.json`; no model code, checkpoints or runtime are in the product.
- **RuleNet follow-up model (trained, not promoted):** a small PyTorch model maps copy-only features to 32 frequency-band AAC/Opus weights and trains with SNR + tone-error loss. On held-out 128k clips it improved the frozen rule on controlled test (+0.392 dB SNR, −0.0080 dB EW-LSD, 12/15 both wins) and open expansion (+1.646 dB, −0.0337 dB, 22/26 both wins, mostly three outlier tracks). It failed on all six full real platform songs (−0.954 dB SNR, +0.0618 dB EW-LSD, 0/6 both), so `rule-v1` stays in production. Code: [`research/models/rulenet/`](research/models/rulenet/README.md); report: [`research/experiments/rulenet.md`](research/experiments/rulenet.md).
- **Larger RuleNet run and alternative rule models (trained, not promoted):** added 115 public-domain Musopen clips (first 60 s; 30 tracks by Musopen Symphony/String Quartet excluded to keep held-out open groups out of training), giving 290 training examples from 163 tracks with a 20 s feature context. RuleNet-Large improved combined held-out 128k clips to **+1.332 dB SNR / −0.0266 dB EW-LSD (35/41 both)** and cut its real-song loss to **−0.520 dB SNR / +0.0484 dB EW-LSD (0/6 both)**. RuleNet-Basis (bounded smooth rule mixture) confirmed both metrics on controlled test (+0.303 dB / −0.0072 dB, 12/15 both), won both on 35/41 combined held-out clips, and was near-neutral on real songs (+0.036 dB / +0.0024 dB, 2/6 both; CIs include zero). RuleNet-Conv was weaker. None beats the frozen rule on real songs, so `rule-v1` stays in production. A follow-up tripled the examples from the same 115 clips (three non-overlapping 20 s windows each; 750 examples, 12 epochs): RuleNet-Basis held-out clips stayed flat (+0.834 dB SNR / −0.0204 dB EW-LSD combined, 34/41 both) and real songs became slightly worse (−0.208 dB SNR / +0.0055 dB EW-LSD, 1/6 both). A multi-level follow-up (RuleNetMulti: local 0.5 s band weights, spectral-weighted/spectral-average mode gate, trust gate and reference-guided local fusion teacher; 750 examples, 10 epochs, best epoch 6) raised combined held-out clips to **+1.214 dB SNR / −0.0296 dB EW-LSD (36/41 both)**, partly driven by three known outlier tracks (without them +0.721 / −0.0172 dB, 33/38 both), but stayed near-neutral on real songs (+0.001 dB SNR / +0.0029 dB EW-LSD worse, 2/6 both; both CIs include zero). Its mode gate and trust gate barely moved (mean mode ≤0.034; gate ≈0.99). An audit found open validation was track-held-out only (one recording-group overlap with training; the 41-clip test is group-clean and unaffected) and teacher labels were overstated (the "only" candidates reach about 92.4% weight; the low-band one uses the earlier real-song 1 kHz cutoff). Post-hoc diagnostics showed the local weights hurt real songs: disabling them gave +0.075 dB SNR / −0.0014 dB EW-LSD on real songs (5/6 both; CIs include zero) and kept +0.863 / −0.0220 dB on held-out clips; an oracle showed small headroom from finer time/frequency control. The trust gate is a learned gate, not a hard "never worse than rule" clamp. Still not promoted. A follow-up trained on 259 extra real recordings (115 Musopen + 144 netlabel) with an initial group-clean split (later found to leak 32 Kimiko Ishizaka clips from the extra corpus), local residual bound ±0.25 and six teacher candidates: held-out 41 clips reached +1.067 dB SNR / −0.0256 dB EW-LSD (37/41 both; 34/38 without three outliers), open validation was 4/4 both (later found not group-clean), but real songs still lost tone (+0.016 dB SNR / +0.0052 dB EW-LSD worse, 1/6 both), so it is still not promoted. A post-hoc 0.25× output shrink, chosen after seeing the real songs, gave +0.090 dB SNR / −0.0027 dB EW-LSD on real songs (5/6 both; both CIs exclude zero) and 40/41 both on held-out clips; it is exploratory only and needs independent validation. A wider network (hidden 384, 69,735 parameters vs 31,431) improved validation (−17.112 vs −17.075) and held-out both-metric wins to 38/41 (35/38 without outliers), but its full model still lost tone on real songs (+0.0054 dB EW-LSD worse, 1/6 both); the same post-hoc 0.25× shrink gave 5/6 both on real songs (+0.079 dB SNR / −0.0025 dB EW-LSD) and 40/41 held-out both. More capacity is not the main wall; no model is promoted. A later audit found the earlier split leaked 32 Kimiko Ishizaka Bach Goldberg clips into extra training. A corrected group-clean split (25 validation entries from 19 groups; all 50 held-out extra clips excluded) and predeclared shrink/augmentation/regularization test selected the clean `base` arm at scale 1.0 on validation only; encoder/platform augmentation and stronger output regularization had worse validation scores and more bad per-track regressions. On locked tests the selected candidate reached +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both; 32/38 without outliers) and +0.051 dB SNR / +0.0035 dB EW-LSD worse on real songs (1/6 both; EW-LSD CI includes zero), so no model is promoted. Protocol: `research/experiments/rulenet-predeclared-20261227.md`. An exploratory codec-damage map diagnostic on the already-inspected 50 open clips found large local time-band weight headroom (reference-informed per-cell oracle +2.15 dB SNR / −0.060 dB EW-LSD, 50/50 both) and a small group-held-out blind map gain (+0.21 dB / −0.011 dB, 43/50 both; worst −0.88 dB), with weak packet-metadata signal and a weak level sign AUC; it is not a locked test and does not promote a model. Report: `research/experiments/codec-damage-map.md`. Metadata for the 144 open-license netlabel tracks is in `research/open/netlabels-extra-manifest.json`; audio stays local-only. Training longer on 290 examples did not help (validation loss was flat after the best epoch). UnCodec's repo/history/Hugging Face has no training-track archive/list (only one example WAV, checkpoints and a script needing a local lossless folder). Report: [`research/experiments/rulenet-large.md`](research/experiments/rulenet-large.md); results: [`research/experiments/rulenet-large-results.json`](research/experiments/rulenet-large-results.json); training manifest: [`research/open/musopen-training-manifest.json`](research/open/musopen-training-manifest.json).
- **Raw AAC low band: failed held-out and open tests, exploratory only.** The six-song sweep gave **+0.537 dB SNR / −0.0140 dB EW-LSD** at 1000 Hz (5/6 both), but the cutoff was tuned on those songs. On 30 controlled tracks (15 dev / 15 test) the predeclared 1000 Hz variant was **worse on both metrics**: ΔSNR **−0.949 dB** (track-clustered 95% CI −1.259 to −0.655), ΔEW-LSD **+0.0594 dB** (CI 0.0483 to 0.0724), 0/30 both-metric wins; test split ΔSNR −1.011 dB. On 50 independent open-license tracks it failed on tone error: ΔSNR **−0.134 dB** (track CI −0.974 to +0.966; group CI −1.015 to +1.346), ΔEW-LSD **+0.0392 dB** (track CI 0.0120 to 0.0592; group CI 0.0052 to 0.0615), 6/50 both-metric wins. Cutoffs from 750 Hz up made mean tone error worse; 250 Hz raised mean SNR (+0.540 dB, track CI 0.004 to 1.269) but its group CI includes zero and its tone change includes zero. It is not promoted; the frozen rule stays in production. Sources: `research/experiments/low-band-results.json`, `research/experiments/lowband-heldout-results.json`, `research/experiments/open-set-results.json`.
- **Open-license check (mixed, 50 tracks).** On 50 independent open-license FLAC tracks in 29 recording groups (24 initial plus 26 expansion tracks from 22 new groups; first 20 s, fixed 30-track profiles, five 128k direct encodes; audio not tracked), fixed profiles chose MP3+Opus on 50/50. Against the best member per metric, the rule won both metrics on **30/50** and lowered mean tone error at track level (ΔEW-LSD **−0.0383 dB**; track CI −0.0704 to −0.0010, recording-group CI −0.0784 to +0.0052, includes zero); mean SNR was **−1.172 dB** (track CI −2.858 to +0.211; group CI −3.404 to +0.365; median +0.445 dB), so its mean SNR gain is not confirmed. A few tracks where the Opus copy is much weaker than the best copy pull the mean down. The AAC ffmpeg + Opus pair (same pairing as `rule-v1`, on 128k proxies) won both metrics on **41/50** and its tone gain holds at group level (ΔEW-LSD **−0.0502 dB**, track CI −0.0772 to −0.0193, group CI −0.0807 to −0.0143), while mean SNR is mixed (ΔSNR **+0.508 dB**, track CI −0.576 to +1.385, group CI −1.008 to +1.432; median +1.582 dB). The 26-track expansion alone gave the rule both wins on 15/26 and the pair on 20/26. The corpus is skewed: 20/50 tracks come from three groups and 24/29 groups have one track. Sources: `research/open/open-corpus.json`, `research/experiments/open-set-results.json`.
- **Review follow-ups:** rule choices replay with leave-one-track-out profiles (150/150 rows; family order stable in 30/30 folds); dev-only profiles (15 tracks, 285 entries) reproduce 75/75 locked test-track choices (test split SNR 25.98 dB, EW-LSD 0.270); track-clustered CIs are primary (ΔSNR −0.31 dB, CI −0.35 to −0.27; ΔEW-LSD −0.040 dB, CI −0.056 to −0.026); rerunnable results record SNR ≤20 kHz, sample/4x true peak and clipped share >0.99; `full-report` validates inputs, honours `--out-md`/`--out-html` and writes atomically; WAV and FLAC outputs write through temp files; 38 tests pass (28 library unit + 3 production CLI parser + 7 CLI/audio integration) with no compiler warnings.
- **Gain-matching fix:** band-weighted blending now matches every input to source 0 with one least-squares gain in `src/blend.rs`; a unit test covers it. `presets/rule-v1.json` is unchanged.
- **TVLocal-38 predeclared time-varying test (failed, not promoted):** trained under the locked 2026-12-28 protocol (775 training entries/148 groups; 25 validation entries/19 groups) and passed the validation gate (mean +0.7637 dB SNR / −0.01671 dB EW-LSD, 24/25 both). On the locked 30-track/20-group U_direct test it met all mean and CI thresholds (+0.9813 dB SNR, group CI +0.598 to +1.398; −0.02757 dB EW-LSD, CI −0.0508 to −0.0124; 24/30 both), but failed the automatic failure-margin limit on one group (Jared Sagar, 1 track: mean ΔEW-LSD +0.01088 dB vs +0.010 dB). U_platform was unavailable, so it cannot promote; production stays on `rule-v1`. Report: [`research/experiments/rulenet-timevarying.md`](research/experiments/rulenet-timevarying.md). A 2026-12-28 follow-up review (R7) calls the result encouraging but not promotion-ready: controls do not show that the 38 features cause the gain, `pre_base` is stronger but different, the block-count bug leaves the corrected loop unvalidated, and platform-copy and listening evidence are missing. Validation-only follow-ups: the predeclared diagnostics ran once at code commit `e751cf9` with all D1–D7 checks passing ([protocol](research/experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md), [report](research/experiments/rulenet-timevarying-diagnostics.md), [results](research/experiments/rulenet-timevarying-diagnostics-results.json)): removing spectral features (loss 0.1136 dB SNR) or block/packet features (0.1232 dB) meets the predeclared loss rule, removing local features does not (0.0821 dB); no alternative block duration or weight smoothing meets its rule (BF=47 stays; inference kernels lower map roughness but not metrics). The predeclared safe-ladder study ([report](research/experiments/safe-ladder.md), [results](research/experiments/safe-ladder-results.json)) found the primary `L0_gate_three` **not supported** (mean ΔSNR +0.0201 dB, 2/25 both wins, selected the rule on 23/25 tracks; selection adds value not established; fixed `fc4000` descriptive +0.1124 dB / −0.00548 dB, 22/25 both). A blind listening protocol is predeclared but not run ([protocol](research/experiments/listening-blind-predeclared-20261228.md), [generator](research/scripts/listening_study.py), self-check passes; no listener responses). Review: [`research/reviews/tvlocal-review.md`](research/reviews/tvlocal-review.md).
- **2026-12-28 exploratory diagnostics (not promoted):** residual correlation on 50 open clips is weak overall (+0.0229; per-band +0.0417) and highest at 16–20 kHz (+0.377, the reverse of H3), with H2 equal-power bound +2.90 dB and constrained scalar optimum +1.88 dB; H4 transient-minus-steady difference includes zero. Simple Mid/Side lost to L/R (open ΔSNR −0.084 dB, 13/50 both; real ΔSNR −0.057 dB, 0/6 both). Extra metrics: SI-SDR agrees with SNR; rule gains are larger on transient frames than steady; stereo is the weakest dimension; raw rule output exceeds full scale on 6/6 real songs (worst true peak +2.92 dBFS) and the 0.98 guard removes clipping. An external codec-damage check on 30 already-open U_direct tracks gave +0.4487 dB SNR / −0.0306 dB EW-LSD (29/30 both) on a diagnostic STFT metric; it is not a clean held-out test. Eighteen residual spectrogram panels are on the gallery. Reports: [`research/experiments/residual-correlation.md`](research/experiments/residual-correlation.md), [`midside-blend.md`](research/experiments/midside-blend.md), [`extra-metrics.md`](research/experiments/extra-metrics.md), [`codec-damage-external.md`](research/experiments/codec-damage-external.md), [`residual-spectrograms.md`](research/experiments/residual-spectrograms.md). The R8 agent review of the full research atlas is [`research/reviews/research-direction-review.md`](research/reviews/research-direction-review.md).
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

Held-out check at the predeclared 1000 Hz cutoff on 30 controlled tracks: ΔSNR −0.949 dB (CI −1.259 to −0.655), ΔEW-LSD +0.0594 dB (CI 0.0483 to 0.0724), 0/30 both-metric wins. On 50 independent open-license tracks the same cutoff failed on tone error: ΔSNR −0.134 dB (track CI −0.974 to +0.966; group CI −1.015 to +1.346), ΔEW-LSD +0.0392 dB (track CI 0.0120 to 0.0592; group CI 0.0052 to 0.0615), 6/50 both-metric wins. The low-band rows above stay exploratory and are not promoted.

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

### What to expect from yt-dlp downloads

Checked live with yt-dlp 2026.12.12 and node v22.14.0 (pass `--js-runtimes node` if YouTube extraction fails or lists few formats). Common native audio-only rows are `139` (HE-AAC with SBR, 22.05 kHz core / 44.1 kHz decoded, ~48k file, not AAC-LC), `249`/`250` (Opus 48 kHz, ~47–57k / 60–75k), `140` (AAC-LC 44.1 kHz, ~128k file / ~130k declared) and `251` (Opus 48 kHz, ~127–146k file, varies by song). DRC copies (`139-drc` etc.), 6-channel extras (`256`, `258`, `380`, `328`) and muxed video `18` also appear; DRC and 6-channel are untested, and `18` is low-bitrate video audio. Use plain `140` and `251` as separate native downloads:

```bash
yt-dlp -f 140 -o "song.fmt140.m4a" "URL"
yt-dlp -f 251 -o "song.fmt251.webm" "URL"
audio-reconstruct blend --config presets/rule-v1.json \
  song.fmt140.m4a song.fmt251.webm --out song.rule.wav
```

| Copy / situation (six real songs unless noted) | SNR dB | EW-LSD dB | Waveform error vs rule | Tone error vs rule |
|---|---:|---:|---:|---:|
| Raw 140 AAC | 19.235 | 2.963 | 27.6% more | 31.8% more |
| Raw 251 Opus | 17.765 | 0.712 | 79.1% more | 1.7% more |
| Frozen rule (140 + 251) | 20.295 | 0.565 | baseline | baseline |
| One yt-dlp copy only, blended with nothing | 0.00 change | 0.000 change | 0 dB / 0% gain | 0 dB / 0% gain |
| Rule 140 + 251 vs best copy | +1.060 | −0.147 | 21.7% less | 1.68% less (6/6 both) |
| AAC + Opus 128k pair, 30 controlled tracks | +1.756 | −0.080 | 33.3% less | 0.92% less (30/30 both) |
| AAC + Opus 128k pair, 50 open-license tracks | +0.508 | −0.0502 | 11.0% less | 0.58% less (41/50 both) |

On the open tracks, the tone gain holds under recording-group clustering but the waveform gain is not confirmed. Percentages convert mean dB differences. `-x`/`--audio-format` transcodes one stream, adds another lossy step and does not create an independent copy. Only download audio you may use, and run `yt-dlp -F URL` first because formats vary. Format evidence: [`research/experiments/yt-dlp-formats.json`](research/experiments/yt-dlp-formats.json).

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
| `research/open/open-corpus.json` | 50-track open-license manifest (initial 24 + expansion 26): URLs, creators, licenses, durations, sizes, SHA-256, batches (audio not tracked) |
| `research/experiments/open-set-results.json` | Independent open-license study: 50 tracks, combined and per-batch rule sets, low-band cutoffs, category aggregates |
| `research/experiments/yt-dlp-formats.json` | Tracked yt-dlp 2026.12.12 format checks, bitrate ranges and transcode note |
| `research/experiments/agent-followups.md` | Follow-up experiments: refined frequency-weighted rules, per-track and direct two-copy models, quality gate, UnCodec design notes |
| `research/models/rulenet/` | Trained RuleNet model code, evaluation helpers and README (checkpoints stay local) |
| `research/experiments/rulenet.md` | RuleNet model report: method, held-out and real-song results, failure diagnostics |
| `research/experiments/rulenet-results.json` | RuleNet summaries and per-track rows (no weights or audio) |
| `research/experiments/rulenet-large.md` | Larger-data RuleNet report: 115 extra Musopen clips, MLP/basis/conv/multi models, 750-example and multi-level follow-ups, held-out and real-song results |
| `research/experiments/rulenet-large-results.json` | Larger RuleNet run summaries, rows and real-song diagnostics, plus the 750-example and multi-level follow-ups (no weights or audio) |
| `research/open/musopen-training-manifest.json` | 115 public-domain Musopen training clips: source URLs, clip SHA-256, license and group-exclusion note (audio not tracked) |
| `experiments/listening_real/null/manifest.json` | Null-test residual tables (audio pages are local-only) |
| `research/paper.md` | Central research paper (source for the site's paper page) |
| `research/codec-literature.md` | AAC/Opus/MP3/Vorbis artifacts, listening evidence, hypotheses H1–H5 |
| `research/reviews/` | R1–R8 agent reviews, issue lists, low-band report, site outline, audio inventory (R7 is the TVLocal-38 follow-up; R8 is the research-direction and full-atlas review; not human peer review) |
| `research/experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md`, `rulenet-timevarying-diagnostics.md`, `rulenet-timevarying-diagnostics-results.json`, `rulenet-timevarying-diagnostics-checks.json` | Predeclared validation-only TVLocal diagnostics (feature ablation, block duration, weight smoothness): protocol, report, results and D1–D7 checks (ran once; no promotion) |
| `research/experiments/safe-ladder-predeclared-20261228.md`, `research/experiments/safe-ladder.md`, `research/experiments/safe-ladder-results.json` | Predeclared conservative fallback and safe candidate ladder protocol and validation-only results (primary not supported) |
| `research/experiments/listening-blind-predeclared-20261228.md`, `research/scripts/listening_study.py` | Predeclared blind listening protocol and stimulus generator (self-check passes; not run, no listener responses) |
| `research/experiments/low-band-results.json` | Raw-AAC low-band sweep, partial weights, leave-one-song-out selection |
| `research/experiments/lowband-heldout-results.json` | Held-out low-band test on 30 controlled tracks (negative; predeclared 1000 Hz) |
| `tests/cli.rs` | CLI/audio integration tests (ffmpeg-gated WAV I/O, configs, guard, full-report flags) |
| `docs/` | Static GitHub Pages site (no external assets): HTML, CSS, JS, data JSON, spectrogram WebP, synthetic audio |
| `tools/` | `build_site_data.py`, `build_site.py`, `check_site.py` |
| `RUN_REPORT.md` | Historical local-data report (2026-12-25 snapshot) with a current-status banner |

## Datasets and what they can prove

- **Real songs:** six valid full songs (`9f0iRfOBb6A`, `OrhLn2XjMa8`, `RJzS9DuzalA`, `U0jcdVHbgcM`, `V2uscv1zIds`, `Y9CSY2Yu94Q`) from one platform, each with a FLAC reference and up to five copies. `zbcwKVOpeKM` was rejected because its reference matched fmt251 at 50.34 dB SNR. Six songs is a small sample. `OrhLn2XjMa8` has a reference decode error near 71.9 s; `RJzS9DuzalA` streams start 2.34 s before the reference.
- **Controlled matrix:** 30 MUSDB18-HQ tracks, first 20 s, 19 lossy variants at 64–160 kbps (570 rows) plus 10 downsampled FLAC anchors (300 rows). Source audio is academic/non-commercial and never hosted. Rule rows use leave-one-track-out family profiles (150/150 replayed; family order stable in 30/30 folds); dev-only profiles from the 15 dev tracks reproduce 75/75 locked test-split choices. This is still one 30-track corpus (MB-01).
- **Open-license set:** 50 FLAC tracks in 29 recording groups (24 initial + 26 expansion from 22 new groups): 19 CC BY 4.0, 15 public domain, 5 CC BY 3.0, 4 CC0, 6 CC BY-SA 4.0 and 1 CC BY-SA 3.0; categories include orchestral (10), band (8), electronic (6), chamber (5), piano (5), jazz (3), vocal/pop (3), ambient (2), rock (2) and six singleton genres. First 20 s, five matched 128k direct encodes, fixed 30-track profiles. Source URLs, creators, license URLs, recording groups, batches and SHA-256 are in `research/open/open-corpus.json`; the audio stays outside git. Still skewed (20/50 tracks from three groups; 24/29 groups have one track): rule wins both on 30/50 with mean tone error lower at track level only (group CI includes zero) and no confirmed mean SNR gain (median +0.445 dB); AAC+Opus pair wins both on 41/50 with a group-confirmed tone gain and mixed SNR; the predeclared 1000 Hz low band wins both on 6/50 and fails on tone error.
- **Musopen training clips:** 115 public-domain FLAC first-60s clips from the Musopen Collection as FLAC (30 tracks by Musopen Symphony/Musopen String Quartet excluded to avoid held-out open-corpus group overlap), used only for the larger RuleNet follow-up. Source URLs and clip hashes are in `research/open/musopen-training-manifest.json`; audio is not tracked.
- **Synthetic sample:** one 12 s project-generated track with five lossy copies and blends. Playable on the site's audio page; demo only.
- **Listening:** no responses collected. A blind listening study protocol is predeclared in [`research/experiments/listening-blind-predeclared-20261228.md`](research/experiments/listening-blind-predeclared-20261228.md) with generator [`research/scripts/listening_study.py`](research/scripts/listening_study.py): six seen real songs, FFmpeg `ebur128` loudness match to -23 LUFS, frozen rule vs higher-SNR single copy (AAC fmt140 for all six), blind A/B and ABX, 24-listener target; synthetic self-check passes; not run. The blind listening pages (`experiments/listening/`, `experiments/listening_real/`) are local-only and not in git; their manifests and null-test tables are tracked.

## What the agent reviews found and what is open

All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review. R1–R6 audited the public snapshot, R7 reviewed the TVLocal-38 experiment, and R8 reviewed the research direction and full public atlas; see [`research/reviews/`](research/reviews/) and the site's agent reviews page for issue-by-issue status. Fixed for the public site: tracked result JSON/manifests, sanitized local paths, removed tracked HTML reports with audio controls, audio gate and manifest, shelved wording for UnCodec, corrected counts (`36 tracks / 600 entries`, `66 dataset-song cases across 36 unique tracks`, `+0.302 dB` raw Opus model gain), and the band-weighted gain bug.

Addressed in the review follow-up: MB-01 direct leakage and locked-split replay (leave-one-track-out 150/150 rows; dev-only profiles 75/75 on test rows), MB-02 held-out test (predeclared 1000 Hz failed on 30 controlled tracks; not promoted), open-license follow-up (`audio-lab open-study`, now 50 tracks in 29 recording groups, manifest only, audio outside git: rule wins both 30/50 with only a track-level tone gain (group CI includes zero) and no confirmed mean SNR gain; AAC+Opus pair wins both 41/50 with a group-confirmed tone gain and mixed SNR; the predeclared 1000 Hz low band fails on tone error with 6/50 both wins), MB-03 (track-clustered bootstrap is primary), MB-06 for rerunnable results (SNR ≤20 kHz, peak/true peak/clipped share; Orh flagged), MB-08 wording, ARCH-004 (one testable CLI parser, help no longer exits, `--` supported), ARCH-008 WAV 4 GB guard, ARCH-009 product WAV/FLAC writes via temp+rename, ARCH-010 (38 tests), ARCH-011 (warnings cleared; CI runs tests, build and site checks), ARCH-012/R6-002 preset docs and report guard, R6-003 local-data setup section.

Still open:
- **MB-01 external part:** open-license test expanded to 50 tracks in 29 groups (24 initial predeclared + 26 expansion from 22 new groups; initial results unchanged). Fixed profiles pick MP3+Opus 50/50; 30/50 both wins, no confirmed mean SNR gain, tone gain only at track level because the 29-group CI includes zero; AAC+Opus pair wins both 41/50 with tone gain confirmed at group level and mixed SNR. The set remains skewed (20/50 from three groups; 24/29 singleton groups); independent real copies and listening remain open.
- **MB-02 open audio:** the 1000 Hz low band failed on tone error on 50 open-license tracks (ΔEW-LSD +0.0392 dB; both CIs exclude zero), while mean SNR was near zero (ΔSNR −0.134 dB, CIs include zero), 6/50 both wins; cutoffs from 750 Hz up made tone error worse. No listening test exists.
- **MB-06 archived rows:** UnCodec/filtered study rows predate the new fields and cannot be rerun here.
- **Other architecture items:** STFT and band tables are still repeated (ARCH-006); whole-file methods have no gain-match option (ARCH-005, policy documented); research commands still use repo-relative paths (ARCH-007); ingest needs yt-dlp/node/ffmpeg and audio stays 48 kHz stereo (ARCH-008); some research writers are not atomic and rustfmt/clippy are not gated (ARCH-009, ARCH-011).
- **No listening test**, six songs from one platform and the skewed 50-track open set (128k proxies, 20/50 from three groups) remain the largest evidence limits. A blind listening protocol is predeclared but not run. TVLocal validation-only diagnostics and the safe-ladder study ran without promoting anything; the corrected loop is still unvalidated on fresh data, `U_platform` is empty, and a fallback that adds value over fixed rungs is not established. R8 also leaves open independent codec-damage validation on new platform copies and residual differences beyond magnitude panels (signed error, source-contribution maps, interactive selection).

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
- Open-license FLAC corpus: download the 50 files listed in `research/open/open-corpus.json` to a folder outside the repo (pass it as `--audio-root DIR`), verify their SHA-256, then run `./target/release/audio-lab open-study --audio-root DIR --out research/experiments/open-set-results.json`. The manifest's `batch` field (initial/expansion) is optional and defaults to `initial`; the study reports combined and per-batch aggregates. Temporary 20 s clips are deleted and the output contains no local paths.
- Real-song copies and reference FLACs under `experiments/real/` for `real-study`, `listening-test-real` and real listening pages.
- Extra lossless training clips (e.g. the 115 Musopen clips listed in `research/open/musopen-training-manifest.json`) for the larger RuleNet run; pass with `--extra-lossless-dir DIR --extra-cache CACHE`, and add `--extra-windows N` to cut each clip into N non-overlapping 20 s windows (see `research/models/rulenet/README.md`). Checkpoints stay local.
- Local `bin/yt-dlp`, node and ffmpeg for `ingest`. Audio is limited to 48 kHz stereo.

Real-song copies, MUSDB18 source audio, open-license corpus audio, local listening pages and model weights never enter git. Archived UnCodec results cannot be regenerated from this repo; they are evidence only.

## Citing and license

If you use the code, data, charts or text, credit **WaveLoom / Alec McCutcheon** and link the repository. Code is MIT; research text, charts, tables and data are CC BY 4.0; project-generated synthetic audio is CC0 1.0. Corrections and new evidence are welcome as issues or pull requests — a finding that fails a retest is still a result worth keeping.
