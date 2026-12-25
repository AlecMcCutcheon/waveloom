# R6 — Reproducibility and claims review

Reviewer: R6  
Date: 2026-12-25  
Repository: `AlecMcCutcheon/waveloom`  
Branch: `review/reproducibility`  
Base commit: `ff93fec` (initial snapshot)

## Summary

The Rust build and existing unit tests work from a clean checkout. All tracked
JSON and JSONL files parse. Most headline numbers can be traced to a source JSON
with a script. The main problems are packaging and reproducibility:

1. Several files named as data sources or artifacts in `README.md` and
   `RUN_REPORT.md` are not tracked in git. `.gitignore` excludes whole
   directories (`experiments/real/`, `experiments/listening_real/`) before the
   JSON files inside them can be added. A clean checkout therefore cannot trace
   the start of the public report without using a local copy.
2. `full-report` exits successfully on a clean checkout and overwrites the
   tracked `experiments/validation/VALIDATION_REPORT.md` with a different report
   that says “0 valid real platform songs”. The command does not fail when the
   real results are missing. The `--out-md` and `--out-html` options shown in the
   help text are not implemented: the code uses fixed paths.
3. Several documented rebuild commands fail on a clean checkout because they
   need local audio or a local `bin/yt-dlp`. That is reasonable for copyrighted
   audio, but the docs should state the required local data and show a clean
   setup path. At present a reader gets a raw file-not-found error.
4. Minor claim drift: UnCodec raw Opus SNR gain is +0.302 dB (not +0.303 dB),
   and the stated cutoff range “20.6–21.6 kHz” misses the AAC model output at
   19.94 kHz and two model blends around 20.4 kHz.
5. The two local zip files are stale or partial snapshots, and neither is
   tracked or documented as an archive.

## Command reproduction

Run in `/tmp/waveloom-reviews/reproducibility` from the clean `ff93fec` checkout.

| Documented command or check | Result | Evidence |
|---|---|---|
| `cargo test --offline` | PASS | 5 tests passed, 0 failed: `metrics::tests::rejects_reference_leak`, `accepts_independent_reference`, `waveform_average_of_two_identical_sources_is_identity`, `spectral_fusion_preserves_identical_sources`, `finds_delayed_candidate_lag`. |
| `cargo build --release --offline` | PASS | Built in 8.73 s with 10 warnings (unused variables in `metrics.rs`, `refblend.rs`, `synthetic.rs`; dead code in `dsp.rs`, `listening.rs`, `profiles.rs`). |
| `audio-reconstruct real-study --out-root experiments/real --out /tmp/r6-real.json` | FAIL | `error: read experiments/real: No such file or directory (os error 2)`, exit 1. |
| `audio-reconstruct null-test` | FAIL | `error: read experiments/real/results.json: No such file or directory (os error 2)`, exit 1. |
| `audio-reconstruct refblend --threads 1 --no-eval --no-songs` | FAIL | `error: read controlled manifest: No such file or directory (os error 2)`, exit 1. |
| `audio-reconstruct full-report --out-md /tmp/r6-full.md --out-html /tmp/r6-full.html` | FAIL (silent wrong output) | Exit 0. Ignored the requested output paths and wrote `experiments/validation/VALIDATION_REPORT.md` (22,192 bytes), `experiments/validation/report.html`, `experiments/profiles/report-profiles.html`, and `experiments/validation/report_manifest.json`. The rewritten report line 5 says “0 valid real platform songs (0 rejected reference(s))” and line 230 says no blind listening page exists. The tracked report was restored after the test. |
| `audio-reconstruct ingest ...` | BLOCKED | `bin/yt-dlp` is not tracked and is ignored by `.gitignore` (`/bin/yt-dlp`); README gives no setup instruction. |
| `audio-reconstruct mix-study ...` | NOT RUN — inputs missing | Controlled dataset `experiments/validation/dataset/musdb_cc30/` and `experiments/synthetic/copies/` are not tracked (`.gitignore` excludes audio/dataset trees). |
| `audio-reconstruct listening-test-real` / `listening-test` | NOT RUN — inputs/pages missing | `experiments/listening/`, `experiments/listening_real/`, and their answer keys/pages are not tracked. |
| `audio-reconstruct profiles` | NOT RUN — likely data-dependent | Depends on controlled dataset and real results, both absent in the clean checkout. |

## Claim trace results

| Claim in README / RUN_REPORT | Result | Source and check |
|---|---|---|
| Rule full-song mean 20.295 / 0.565 (README UnCodec table, RUN_REPORT §3) | PASS in original data; source missing in clean checkout | Recomputed from `experiments/real/results.json` in the main working tree: six spectral-weighted rule values give mean SNR 20.295335, LSD 0.564510. Table rows for all six songs match to 2 decimals. The file is not in the clean checkout (Issue R6-001). |
| Null-test ranges and means (RUN_REPORT §2: SNR, residual RMS, gains, correlations, recovery percentages) | PASS in original data; source missing in clean checkout | Checked against `experiments/listening_real/null/manifest.json` in the main working tree: 6 tracks; spectral Δ SNR 0.77–3.66 dB, mean +2.54; average Δ SNR 0.81–3.93 dB, mean +2.84; average > spectral on all 6; RMS and correlation ranges match; recovery means +20.28% / +18.95% and +27.94% / +7.61% match. Manifest is not in the clean checkout. |
| Refblend table (README §Reference-free blend selection; RUN_REPORT §6) | PASS | `experiments/studies/refblend.json` `chosen_summary`: all seven rows match the shown SNR/LSD, deltas and wins; `timings.wall_s = 185.361218`, `n_songs = 66`, `n_candidates_total = 3492`, `errors = []`. The “8 threads” detail is not stored in the JSON and cannot be verified from it. |
| Real refblend baseline 20.986 / 0.465 and selected 21.017 / 0.460, wins 4/4/3 | PASS | Same JSON, `chosen_summary.real` and `baselines.rule_spec`. |
| UnCodec variant table and losses on `RJzS9DuzalA` / `U0jcdVHbgcM` | PASS | `experiments/studies/uncodec.json` `variants`: all eight table rows match when rounded to 3 decimals; best variant per-song deltas match (+0.127 to +0.601 dB SNR; −0.001 to −0.003 LSD on 4/6; RJ −0.260 / +0.008; U0 −0.277 / +0.079). |
| “UnCodec alone raises raw Opus SNR by +0.303 dB (4/6)” | FAIL by 0.001 dB | Exact difference of variant means is 0.302339 dB. The 4/6 count is correct (9f, Orh, V2, Y9 improve; RJ and U0 worsen). README line 247 and RUN_REPORT line 391 say +0.303. |
| “Model/blended outputs cutoff 20.6–21.6 kHz vs rule 19.5; up to 24 kHz” | PARTIAL / wording wrong | `uncodec.json`: rule mean 19.49 kHz; `uncodec_fmt140` mean 19.94 kHz, `uncodec_fmt251` 20.62 kHz, `uncodec_rule_opus` 20.62, `uncodec_rule_aac` 21.63, blends 20.44/20.41 kHz; max 24.0 kHz on four songs. The broad range is 19.94–21.63 kHz, not 20.6–21.6 kHz. README lines 262–264 and RUN_REPORT lines 406–408. |
| Filtered band-hybrid table | PASS | `experiments/studies/uncodec_filtered.json`: all seven rows match to 2–3 decimals, both-win counts match (4/6, 1/6, 5/6, 5/6, 4/6); U0 `rawlow1000_air` delta LSD +0.05982 matches the stated +0.060. Internal delta consistency passed for all songs. |
| Controlled 128k table and mix-study values | PASS | `experiments/studies/mix_study.json`: 30 tracks, 25 sets, 0 errors; rule rows match (chosen pairs 30/30; deltas +1.13 / +1.76 / −0.84 / +0.87; paired SNR −0.309 dB CI [−0.323, −0.294], average wins 734/750; LSD −0.040 dB, spectral wins 713/750). `analysis_summary.json` variant means match README values. |
| ViSQOL numbers | PASS | `experiments/validation/results/visqol_fusion.json` comparisons match README: spectral−avg +0.0165 MOS controlled (7/15), +0.0537 real (4/4), spectral−Opus +0.0094 real (4/4). |
| “A re-score of the baseline matched results.json exactly” | UNVERIFIABLE in clean checkout | The baseline values in the studies match the main-tree `experiments/real/results.json`, but that file is not tracked. See R6-001. |

## Zip artifacts

- `validation-results-2026-12-24.zip` (1,161,437 bytes, 19:25): 53 JSON/MD/TXT
  files in its scope all match the main working tree byte for byte, but the
  archive predates the newer `refblend.json`, `uncodec*.json`, null-test files
  and the later README/RUN_REPORT text. It is not tracked (`*.zip` is ignored)
  and no doc links it.
- `reports-new-2026-12-24.zip` (1,394,719 bytes, 16:19): contains an older
  `profiles.json`, `README.txt` and `report-profiles.html` that differ from the
  current live files, plus two tuning HTML pages (`solo-dolo`, `emergence`) not
  present in `experiments/profiles/`. It is not tracked and no doc links it.

Neither zip is a current reproducibility entry point. Either label them as
dated snapshots with a manifest, or keep them out of the published repo.

## Reproducibility limits of the model archive

`experiments/studies/uncodec.json` and `uncodec_filtered.json` record the
external repository commit, checkpoint names and hashes, seed, device and
wall times, but the model wrapper, environment and checkpoints are not in the
repo. The numbers can be traced and reviewed, not regenerated offline. This is
consistent with keeping model work shelved, but the public page should say
“archived result” rather than implying the model run is reproducible here.

## Issues

Detailed machine-readable list: `research/reviews/reproducibility-issues.json`.

| ID | Severity | Title |
|---|---|---|
| R6-001 | high | Referenced result JSON and manifests absent from clean checkout because `.gitignore` excludes their folders |
| R6-002 | high | `full-report` succeeds and overwrites tracked report with 0 real songs; output flags ignored |
| R6-003 | high | Documented rebuild commands fail on clean checkout without local data/youtube-dlp |
| R6-004 | medium | Absolute local path, stale local server URLs and missing yt-dlp setup in README |
| R6-005 | medium | Zip artifacts are stale/partial snapshots and undocumented |
| R6-006 | medium | Minor claim drift: +0.303 vs +0.302 dB and incomplete cutoff range |
| R6-007 | medium | Model results cannot be regenerated from repo; archive-only statement missing |
| R6-008 | low | README artifact inventory includes untracked/local-only files and omits `uncodec_filtered.json` |

## Minimal fixes before public launch

1. Make non-audio result files trackable, then add at least
   `experiments/real/results.json`, `experiments/listening_real/null/manifest.json`,
   `experiments/listening/manifest.json`, `experiments/listening/answer_key.json`
   and `experiments/listening_real/answer_key.json`. Keep audio ignored.
2. Make `full-report` fail with a non-zero exit when required inputs are missing,
   honor `--out-md`/`--out-html` or remove them from help, and avoid overwriting
   tracked reports with partial data.
3. Add a “Local data setup” section: clone/setup commands, `bin/yt-dlp` install,
   local audio/copies, `musdb_cc30`, and which commands are local-only. Replace
   the hardcoded `/var/mnt/...` path and remove stale localhost server lines.
4. Mark the zips as old snapshots or drop them from the public release.
5. Fix the two wording/rounding items (+0.302 dB; cutoff range 19.94–21.63 kHz)
   and say the thread count is not recorded.
6. In the public research page, label model results as archived evidence from an
   external environment, not as an offline-reproducible pipeline.
