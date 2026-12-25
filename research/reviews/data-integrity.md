# Data integrity review (R1)

Reviewer: R1 (WaveLoom reviewer agent)  
Branch: `review/data-integrity`  
Scope: saved results and claims in the public repo snapshot `ff93fec` (116 tracked files; 92 under `experiments/`).

## Method

I read the tracked JSON/JSONL/Markdown result files and recomputed means, deltas, win counts, row counts, labels and lags with Node scripts. I also read the local source files that are present in the original working copy but absent from the clean git checkout (`experiments/real/results.json`, `experiments/listening_real/null/manifest.json`). I did not decode audio or rerun the Rust metric scorer. Audio files are not in git, so recomputation here is from saved numbers only.

Useful commands (run from the repo root or the worktree):

```bash
git ls-files
git ls-files --cached | grep -Ei '\.(wav|flac|m4a|webm|mp3|ogg|opus|aac|zip)$'
node -e '...'   # per-file checks described below
```

## 1. Inventory of tracked result files

The tracked snapshot contains 92 files under `experiments/`:

- `experiments/studies/`: `mix_study.json`, `mix_rows.jsonl`, `synthetic_rows.jsonl`, `refblend.json`, `uncodec.json`, `uncodec_filtered.json`.
- `experiments/validation/`: `VALIDATION_REPORT.md`, `AUDIT_AND_VALIDATION_PLAN.md`, `results/` (metrics, hybrid, neural and ViSQOL summaries plus Markdown/CSV), and `neural/` per-track JSON results/manifests.
- `experiments/profiles/`: `profiles.json`, ViSQOL fingerprint files, and report JSON/HTML/stamp files.
- `experiments/synthetic/`: result text files only; the synthetic WAV/FLAC/audio copies are ignored.
- No real-song audio is tracked. The only tracked files with model-related names are the two archived UnCodec study JSON files; no checkpoints, Python runtime or model code are tracked.

Some result files exist in the original working copy but are not trackable in a clean checkout because of `.gitignore`. See issues DI-01 and DI-02.

## 2. Confirmed calculations

### 2.1 Six-song baseline and alignment

`experiments/real/results.json` (local source) and both UnCodec studies agree exactly to six decimal places on the rule-blend baseline for all six songs. Lags also agree; every file in each UnCodec study has the same lag as its song baseline.

| Song | Rule SNR | Rule EW-LSD ≤20k | Lag (samples) |
|---|---:|---:|---:|
| `9f0iRfOBb6A` | 26.039193 | 0.224761 | −13 |
| `OrhLn2XjMa8` | 19.482113 | 0.561363 | 0 |
| `RJzS9DuzalA` | 18.385204 | 0.953522 | −112114 |
| `U0jcdVHbgcM` | 13.870672 | 0.899439 | +544 |
| `V2uscv1zIds` | 23.937499 | 0.281210 | 0 |
| `Y9CSY2Yu94Q` | 20.057327 | 0.466764 | +503 |

The `RJzS9DuzalA` lag is the documented 2.3357 s source-offset case. The six-song mean is **20.295335 / 0.564510**, which rounds to 20.295 / 0.565 in the docs.

### 2.2 UnCodec experiment (`experiments/studies/uncodec.json`)

All 10 variants recompute exactly from per-song rows: mean SNR, mean EW-LSD, deltas vs rule, win counts and per-song SNR delta arrays. The variant table in `README.md` and `RUN_REPORT.md` matches the file.

| Variant | Mean SNR / LSD | Δ SNR / Δ LSD vs rule | Both wins |
|---|---:|---:|---:|
| Rule blend | 20.295 / 0.565 | 0 / 0 | — |
| Raw fmt140 | 19.235 / 2.963 | −1.060 / +2.398 | 0/6 |
| Raw fmt251 | 17.765 / 0.712 | −2.530 / +0.147 | 0/6 |
| UnCodec fmt140 | 18.940 / 1.059 | −1.355 / +0.495 | 0/6 |
| UnCodec fmt251 | 18.068 / 0.722 | −2.228 / +0.158 | 0/6 |
| Rule → UnCodec Opus | 20.168 / 0.580 | −0.127 / +0.015 | 0/6 |
| Rule → UnCodec AAC | 20.034 / 0.567 | −0.261 / +0.002 | 0/6 |
| Both model outputs → blend | 20.395 / 0.602 | +0.100 / +0.037 | 0/6 |
| Model Opus + raw AAC → blend | 20.444 / 0.578 | +0.149 / +0.013 | 4/6 |
| Raw Opus + model AAC → blend | 20.262 / 0.580 | −0.033 / +0.015 | 0/6 |

No tested UnCodec variant beats the rule blend on both mean metrics; this agrees with the study findings.

### 2.3 Filtered band-hybrid study (`experiments/studies/uncodec_filtered.json`)

All 7 variants recompute exactly; every variant keeps the baseline lag per song.

| Variant | Mean SNR / LSD | Δ SNR / Δ LSD vs rule | Both wins |
|---|---:|---:|---:|
| Base rule blend | 20.295 / 0.565 | 0 / 0 | — |
| Model Opus air 16–20 kHz | 20.333 / 0.577 | +0.037 / +0.012 | 4/6 |
| Model AAC <500 Hz | 20.563 / 0.575 | +0.268 / +0.010 | 1/6 |
| Model AAC <500 Hz + Opus air | 20.603 / 0.586 | +0.307 / +0.022 | 1/6 |
| Raw AAC <500 Hz | 20.765 / 0.552 | +0.470 / −0.013 | 5/6 |
| Raw AAC <1000 Hz | 20.836 / 0.550 | +0.541 / −0.014 | 5/6 |
| Raw AAC <1000 Hz + Opus air | 20.877 / 0.562 | +0.582 / −0.002 | 4/6 |

The `README.md` and `RUN_REPORT.md` tables match these numbers. The `findings` strings match the computed means and win counts.

### 2.4 Mix study and synthetic rows

- `mix_study.json`: 25 sets, 30 tracks, 2 methods, 0 errors, generated `2026-12-25T00:00:18Z`.
- `mix_rows.jsonl`: 1,500 rows = 25 × 30 × 2; no duplicate `(track_id, set_id, method)` keys; 30 unique tracks and 25 unique set IDs.
- Every set/method mean in `mix_study.json` recomputes from `mix_rows.jsonl` with 0 mismatches (tolerance 1e-5).
- `synthetic_rows.jsonl`: 50 rows = 25 sets × 2 methods × 1 track; matches the synthetic section metadata (`n_tracks = 1`).
- Paired spectral-minus-average overall: ΔSNR −0.308726 dB (95% CI [−0.322686, −0.294463]), ΔEW-LSD −0.039961 dB (95% CI [−0.043743, −0.036392]); this matches `VALIDATION_REPORT.md`'s −0.31 dB / −0.04 dB summary.

### 2.5 Reference-free selector (`experiments/studies/refblend.json`)

- 66 songs, 3,492 candidates, 0 errors, wall 185.361 s, chosen config `a1b1g2_combined_S1.5_L0.5_F1_H0_LL0_LS0.5`.
- Dataset counts: 30 `controlled128`, 30 `controlled_mixed`, 6 `real`.
- Recomputed tables from `chosen_summary` match `README.md`/`RUN_REPORT.md`:
  - controlled128 dev: Δ +3.762 / −0.071, wins 14 both (matches 15/14/14).
  - controlled128 test: Δ +3.639 / −0.068, wins 14 both.
  - controlled_mixed dev: Δ +0.195 / −0.017, 15/15/15.
  - controlled_mixed test: Δ +0.222 / −0.014, 15/15/15.
  - combined dev total: 25.497 / 0.287 → 27.475 / 0.243, Δ +1.979 / −0.044, 30/29/29.
  - combined test total: 25.625 / 0.283 → 27.556 / 0.242, Δ +1.930 / −0.041, 30/29/29.
  - real: 20.986 / 0.465 → 21.017 / 0.460, Δ +0.031710 / −0.005245, wins SNR/LSD/both = 4/4/3.
- Each of the six real-song rows in the README table matches exactly one candidate's true metrics (checked against `per_song[].candidates[].actual`) and the methods/subset/alpha/lambda labels agree:
  - `9f0iRfOBb6A`: hybrid-50 weighted all5 α=4, 24.994 / 0.262.
  - `OrhLn2XjMa8`: hybrid-75 weighted all5 α=4, 19.787 / 0.537.
  - `RJzS9DuzalA`: waveform-avg pair fmt140+fmt251, 19.707 / 0.501.
  - `U0jcdVHbgcM`: hybrid-75 weighted all5 α=4, 14.264 / 0.842.
  - `V2uscv1zIds`: hybrid-50 weighted all5 α=4, 23.294 / 0.321.
  - `Y9CSY2Yu94Q`: spectral-weighted weighted all5 α=4, 24.059 / 0.295.
- Losses quoted in docs (9f lost both, RJ lost LSD, Y9 lost SNR) match the candidate values.

### 2.6 Validation, profiles, real study, null test and neural results

- `experiments/validation/results/metrics.jsonl`: 870 lines = 570 lossy + 300 anchor rows, matching the validation report.
- `experiments/profiles/profiles.json`: `n_entries = 600`, `all_entries.length = 600`, `n_tracks = 36`; entries are 570 `controlled_validation_lossy` + 30 `real_platform_copy`; dataset metadata has `real_songs = 6`, `real_entries = 30`.
- `experiments/validation/results/hybrid_metrics.jsonl`: 90 lines; hybrid summary has 30 tasks and dev/test n=15 each.
- `experiments/validation/neural/`: 54 mono result rows and 18 stereo result rows; `NEURAL_RESULTS.md` numbers match `neural_summary.json` and `neural_stereo_summary.json` for all rows sampled (including AudioSR below input on ViSQOL and stereo split values).
- `experiments/validation/results/visqol_fusion.json`: 8 entries, 10 comparisons; matches the ViSQOL section of the validation report (controlled spectral−average +0.0165 MOS, 7/15 wins; real +0.0537 MOS, 4/4 wins; 4 valid real songs).
- Real-study table in `RUN_REPORT.md` §3 matches `experiments/real/results.json` to the displayed rounding for all six songs, including U0's spectral LSD recovery of 11.51% using raw Opus 1.01643 dB as denominator.
- `experiments/listening_real/null/manifest.json` (local source): 6 tracks; control test passed with 0 nonzero samples and lag 0; the SNR and lag/correlation rows in `RUN_REPORT.md` §2 match the manifest's saved metrics (e.g. 9f Opus 21.87 / spectral 25.42 / avg 25.71; RJ Opus lag −2335.708 ms; U0 lag +11.333 ms). Mean spectral Δ over Opus = +2.5355 dB; mean average Δ = +2.8410 dB, matching +2.54/+2.84 in the report.
- `RUN_REPORT.md` and `README.md` correctly label percentages as relative to the raw Opus denominator; the null-test report explicitly separates mean-dB, outside-±3 dB share, and percentage-point changes. I found no mixed-denominator error in those sections.

## 3. Contradictions and issues

Severity scale: **high** = missing data or a wrong public claim; **medium** = misleading or incomplete repo data; **low** = wording/schema cleanup.

### High

1. **DI-01 — Core result and provenance JSON files are missing from the public checkout.**
   `README.md` and `RUN_REPORT.md` cite `experiments/real/results.json` and `experiments/listening_real/null/manifest.json` as sources, but `git ls-files` contains neither. The local files exist; `.gitignore` ignores the whole `experiments/real/` and `experiments/listening_real/` directories. `experiments/listening/` manifests/answer keys and `experiments/validation/dataset/musdb_cc30/` manifests/reference QA are also untracked for the same reason. A clean clone cannot trace the six-song baselines or null-test tables to their source files.
   **Fix:** keep audio ignored, but add explicit negation rules or `git add -f` for the non-audio JSON/Markdown manifests, or copy sanitized copies into a tracked `data/` directory. At minimum track `experiments/real/results.json`, `experiments/listening_real/null/manifest.json`, `experiments/listening_real/answer_key.json`, `experiments/listening/manifest.json`, `experiments/listening/answer_key.json`, and the MUSDB CC dataset manifests/QA JSON (no audio).

### Medium

2. **DI-02 — Other non-audio results referenced by docs are untracked or missing.**
   `experiments/validation/profiles_dev.json` (833,912 bytes locally) is referenced by `README.md` line 59 but is absent from the worktree and not ignored by `.gitignore`; it was simply not staged. `README.md` also references `experiments/profiles/README.txt`, `experiments/profiles/checksums.sha256`, and `experiments/profiles/report-profiles.html`; those exist locally but are untracked. `experiments/profiles/visqol-hybrid-emergence*.json` and root `experiments/9f.../` + `experiments/Y9.../` README/report text are local-only too.
   **Fix:** decide which generated artifacts are public evidence; track non-audio ones or mark them in docs as local-only. Do not commit audio. Add a CI/check script that fails when a doc-referenced result JSON is missing.

3. **DI-03 — Listening-test docs cite local-only pages without flagging them as local artifacts.**
   `README.md` and `RUN_REPORT.md` describe `experiments/listening/index.html`, `experiments/listening_real/index.html`, and `experiments/listening_real/null/index.html`; none are in the public checkout (the whole listening dirs are ignored). This is partly intentional because the pages contain real-song audio/clips, but the docs do not say so. The non-audio manifests and answer keys should be tracked and a public site should replace the playable real audio with charts/spectrograms.
   **Fix:** add a public note that real-song pages are local-only; track only manifests/answer keys or sanitized metadata; never add real audio.

### Low

4. **DI-04 — Model studies are preserved but not explicitly labelled “shelved” in the main docs.**
   `README.md` §UnCodec experiment and `RUN_REPORT.md` §7 present the model results as a completed experiment and say no variant beats the rule, but the word “shelved” / “archived, not active” is only in `PLAN.md`. The site plan asks for this label. No model code/checkpoints are tracked (checked with `git ls-files`).
   **Fix:** label both UnCodec sections and the site experiment page “shelved/archived evidence; no model code or weights in the product.”

5. **DI-05 — UnCodec song schema differs between the two study files.**
   `experiments/studies/uncodec.json` uses `songs[].song` as the song ID (keys: `song`, `title`, `duration_s`, `files`; there is no `id`), while `uncodec_filtered.json` uses `songs[].id` (keys: `id`, `reference`, `files`). All six IDs match in content (`9f0iRfOBb6A`, `OrhLn2XjMa8`, `RJzS9DuzalA`, `U0jcdVHbgcM`, `V2uscv1zIds`, `Y9CSY2Yu94Q`) and labels are consistent within each file; this is a consumer trap, not a numeric error.
   **Fix:** document the two schemas in the data dictionary or add an `id` alias when reading; avoid rewriting archived result files unless a versioned migration is done.

6. **DI-06 — README wording about profiles mixes tracks and copies.**
   `README.md` lines 57–58 says `profiles.json` has “30 controlled tracks plus 30 real platform copies from 6 valid songs”; `profiles.json` has `n_tracks = 36` (30 controlled + 6 real songs), `n_entries = 600` (570 controlled lossy entries + 30 real platform copies). Line 512 correctly says “600 entries, 36 tracks.” The earlier wording is ambiguous but the numbers in the data are consistent.
   **Fix:** reword to “30 controlled tracks (570 entries) plus 30 real platform copies from 6 valid songs (30 entries); 36 track IDs, 600 entries.”

## 4. What I could not verify

- I did not decode audio or rerun `metrics::evaluate`; all auditable files are saved numbers, and the audio is intentionally absent from git. Metric definitions and audio-level behavior still need the reproducibility reviewer and audio-aware checks.
- I did not recompute `entries_sha256` / dataset hashes or verify the dataset encoding manifest against files.
- I did not audit every neural/ViSQOL per-track number line by line; I checked counts, summary tables and representative values, and they agree.
- This review is of snapshot `ff93fec` only; the public site and future PRs are not part of this audit.

## 5. Verdict

The tracked numbers are internally consistent: baselines match across studies, variant aggregates recompute exactly, the refblend tables match both summary and per-song candidate values, and the validation/real/null-test numbers I checked agree with the docs. The main problem is repository packaging: important non-audio source results are missing from the clean checkout because broad audio-directory ignore rules also hide JSON manifests and baseline results. Fix DI-01 and DI-02 before publishing the data page.
