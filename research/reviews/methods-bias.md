# Methods and bias review (R2)

Reviewer: R2, methods and bias
Review date: 2026-12-25
Base commit: `ff93fec` (`main`, WaveLoom initial snapshot)
Branch: `review/methods-bias`

## Verdict

The project is careful about several standard traps: it reports paired per-song
results, keeps the frozen rule as the production baseline, labels the reference
as a bad-reference check, and already admits many limits. The main remaining
problem is **where the evidence stops being independent**. Several “validation”
numbers reuse the same 30 controlled tracks or the same six real songs that
were used to design or choose the method. The public story must separate
in-sample/exploratory results from held-out tests, or the confidence will be
too high.

I did not find a reason to discard the project. I found wording and analysis
choices that should be fixed before the web paper presents the results.

## What I confirmed

- Full-song real baseline, checked read-only against the local
  `experiments/real/results.json` (the file is not in this worktree; see
  MB-09): six valid songs, one rejected reference, rule spectral-weighted mean
  **20.2953 dB SNR / 0.5645 dB EW-LSD**, matching `RUN_REPORT.md` Section 3.
- UnCodec study lags match the rule blend lag for every song and variant:
  `9f0iRfOBb6A -13`, `OrhLn2XjMa8 0`, `RJzS9DuzalA -112114`,
  `U0jcdVHbgcM 544`, `V2uscv1zIds 0`, `Y9CSY2Yu94Q 503`.
- UnCodec filtered study base values and means match the declared JSON numbers;
  all listed variants share the same lag per song.
- The UnCodec filtered study explicitly calls its band choice exploratory and
  tuned on the same six songs (`uncodec_filtered.json`, `filter_basis`).
- Current `experiments/profiles/profiles.json` has zero occurrences of
  `samples-excerpt`; the old Emergence excerpt leakage described in the stale
  audit file is not in the current profile file.
- `refblend` says tuning used controlled dev only; its real gains are small and
  already reported honestly (+0.032 dB SNR, −0.005 dB LSD, 3/6 both wins).

## Findings

### MB-01 — High — Rule profile selection and evaluation reuse the same 30 tracks

**Evidence**

- `experiments/profiles/profiles.json`: 30 controlled tracks, with the dev and
  test lists both included in profile data (`dataset.dev_tracks`,
  `dataset.test_tracks`; `n_tracks: 36` = 30 controlled + 6 real).
- `experiments/validation/VALIDATION_REPORT.md:9` says “Rule verified end to
  end”; line 72 says “Matched-128 controlled family profiles are used for
  selection”; line 118 says “This verifies the end-to-end selection.”
- The controlled rule results in `RUN_REPORT.md:234-256` and
  `README.md:359-410` are reported on those same 30 tracks.

**Why it matters**

The low-role and high-role family order comes from matched-128 profiles built
on the same 30 tracks that later show the rule winning. A leave-one-out or
track-held-out profile test is not in the current report. This is selection
leakage for the rule itself, even though the implementation selection is
replayed correctly. The FDK AAC result (SNR wins only 9/30, tone wins 28/30;
`VALIDATION_REPORT.md:118`) already shows the rule is not uniformly better.

**Action**

1. Rebuild the family ordering with leave-one-track-out (or only the 15 dev
   tracks) and report the 15 test tracks as true holdout.
2. Confirm the result on a new cleared/open lossless dataset before using
   “verified” for performance.
3. On the site, label the current controlled rule table “controlled matrix,
   in-sample for rule family ordering” unless the holdout rerun is done.

### MB-02 — High — Filtered band-hybrid cutoffs were chosen on the same six songs

**Evidence**

- `experiments/studies/uncodec_filtered.json:34-43`: low cutoffs `[500, 1000]`
  and air band `[16000, 20000]`; `filter_basis` says “Band choice comes from the
  saved per-band metrics in `experiments/studies/uncodec.json`. This is an
  exploratory tuning on the same six songs, not a held-out tuning.”
- `RUN_REPORT.md:414-437` and `README.md:270-293` headline the raw-AAC-low
  variants with +0.470/+0.541 dB SNR and 5/6 both-metric wins.
- The saved study has 7 variants. Earlier exploratory sweeps included more low
  cutoffs and model/air combinations; they are not in the saved JSON. The saved
  file therefore does not show the full search space.

**Why it matters**

With six songs, testing many cutoffs and picking the best one gives an
optimistic mean. A naive bootstrap over the saved six songs gives an SNR gain
CI that excludes zero for `rawlow500` (+0.470 dB, [0.076, 0.861]) and
`rawlow1000` (+0.541 dB, [0.103, 0.981]), and a tone gain CI that excludes zero.
Those CIs do **not** account for cutoff selection, so they cannot be used as
confirmatory evidence. The six-song sample also cannot establish that the
effect “regularly happens” in a codec population.

**Action**

1. Write the full search grid and every failed variant to the study archive.
2. Treat the raw-AAC-low result as a hypothesis. Predefine a cutoff rule
   (for example from measured copy bandwidth) and test on a held-out open set.
3. On public pages, mark the filtered hybrid “exploratory, same six songs, not
   production” and do not quote its SNR gain as an established improvement.

### MB-03 — High — Overall 95% CIs treat 750 correlated pairs as independent

**Evidence**

- `src/study.rs:504-525` (`bootstrap_ci`) resamples the flat value list.
- `src/study.rs:667-700` builds `all_pairs` from all 25 sets × 30 tracks =
  750 rows and calls `delta_summary(&all_pairs)` for `overall`.
- `experiments/validation/VALIDATION_REPORT.md:12,154-157` reports
  spectral-minus-average SNR −0.31 dB with 95% CI [−0.32, −0.29] and EW-LSD
  −0.04 dB with 95% CI [−0.04, −0.04] over 750 pairs.
- The 750 rows come from only 30 tracks, each repeated across 25 overlapping
  sets; the same audio and encode lineage appears in many rows.

**Why it matters**

The pair is not the independent sampling unit; the track is. Resampling rows
ignores the within-track correlation and makes the CI too narrow. The mean
differences are large enough that the direction is likely real, but the very
tight CIs and the “across all paired set/track tests” confidence claim are
overstated.

**Action**

- Replace the overall CI with a track-clustered bootstrap (resample 30 tracks,
  keep all their set rows) or a mixed model with track and set effects.
- Keep per-set CIs only as descriptive; state `n = 30 tracks × 25 sets, 750
  correlated pairs`.
- Update `full_report.rs:311,456-467` and the validation report wording after
  recomputing from the existing `mix_rows.jsonl`/`mix_study.json` rows.

### MB-04 — Medium — “66 songs” overstates independent tracks in `refblend`

**Evidence**

- `experiments/studies/refblend.json`: `n_songs: 66`, `per_song` length 66,
  but unique `id` count is **36**; the 30 controlled tracks appear once in
  `controlled128` and again in `controlled_mixed` (plus 6 real songs).
- `RUN_REPORT.md:307` says “The study ran 66 songs and 3,492 candidates”.
- `README.md:143-181` reports separate dev/test tables for both pools but does
  not state that the 30 controlled tracks are shared across the two pools.

**Why it matters**

“66 songs” sounds like 66 independent pieces of music. In fact it is 36 unique
tracks (30 controlled, 6 real) and 66 dataset-song cases. This affects how
strong the controlled evidence looks and how the dev/test split should be
interpreted, since the same tracks appear in both copy pools.

**Action**

- Report “66 dataset-song cases across 36 unique tracks (30 controlled + 6
  real)” everywhere.
- Treat the two controlled pools as two conditions on the same 30 tracks for
  uncertainty calculations; cluster by track if pooling them.
- Do not present the two dev/test tables as 60 independent tracks.

### MB-05 — Medium — Small single-platform real sample and best-case controlled data limit generalization

**Evidence**

- Real set: 6 valid songs, all from one platform video each, 1 rejected
  reference (`experiments/real/results.json`; `RUN_REPORT.md:198-227`,
  `README.md:309-357`); ViSQOL real subset has only 4 older songs
  (`RUN_REPORT.md:258-268`); no listening responses exist (`README.md:441-451`,
  `RUN_REPORT.md:269-278`).
- Controlled set: 30 MUSDB18-HQ tracks, first 20 s per track, direct encodes
  from pristine references (`VALIDATION_REPORT.md:5,29-68`; `README.md:361-410`).
  Real clips in the null test are 30 s from 30 s, the real full-song study is
  full length, and refblend uses 30 s from 30 s; windows differ from the
  controlled 20 s from 0 s (`RUN_REPORT.md:59,198,323`; `README.md:145`).
- `RUN_REPORT.md:279-293` and `VALIDATION_REPORT.md:305-316` already state
  several of these limits.

**Why it matters**

The data shows a useful effect on the tested items, including consistent
codec-family band patterns across the 30-track matrix. It does not show that
the exact real-song gain or the raw-AAC-low cutoff generalizes to music in
general, other platform masters or other genres. A clip from the start of a
track can also differ strongly from a middle excerpt.

**Action**

- Add a small cleared/non-copyright lossless set as planned, separated from
  the six real songs.
- Test clip-start sensitivity (for example 0 s, 30 s, 60 s) on controlled
  tracks; report by window.
- Recruit listening responses and report sample size and uncertainty.
- Avoid phrases like “proven for codecs”, “regularly happens across codecs” or
  “always” until a larger, independent set is tested.

### MB-06 — Medium — Full-band SNR and ≤20 kHz tone error measure different bandwidths, and clipping is not checked in the main results

**Evidence**

- `src/metrics.rs:52-68` (`EvalMetrics`): SNR fields are full-band; EW-LSD has
  `lsd_ew20_db` and `lsd_ew16_db`; there is no clipping, peak or true-peak
  field. `evaluate()` returns all bands, but the summary studies quote only
  `snr_gain_db` and `lsd_ew20_db`.
- `experiments/studies/uncodec.json` and `uncodec_filtered.json` song entries
  contain `snr_gain_db`, `lsd_ew20_db`, `lsd_ew16_db`, band metrics and lag,
  but no clipped-sample count or true peak.
- The UnCodec section itself notes that model outputs add content above
  20 kHz and that EW-LSD ≤20 kHz ignores it (`RUN_REPORT.md:405-410`). The
  filtered study rejects model content above 20 kHz but still reports
  full-band SNR next to ≤20 kHz EW-LSD.
- `OrhLn2XjMa8` (Bully) reference has a decode error around 71.9 s
  (`RUN_REPORT.md:287-288`), yet its full-song metrics are in the main Section
  3 table (line 207) without a row-level warning.

**Why it matters**

A change at 20–24 kHz moves SNR but not EW-LSD≤20k. Conversely, clipping from
mixing/model output could be hidden by gain matching and waveform metrics.
Full-song numbers on a reference with a known decode error deserve an explicit
per-song caveat or an excluded/recomputed row.

**Action**

- Add `snr_20k_db` (or per-band SNR up to 20 kHz) alongside full-band SNR, and
  report clipped samples, true peak and headroom for every candidate.
- State in every “both metrics” table that SNR is full-band while tone error
  stops at 20 kHz; keep >20 kHz results in their own band row.
- Put the Orh decode warning beside the song row, or mark the row “contains
  reference decode error; treat with care”.

### MB-07 — Medium — A stale audit file reads like a current review

**Evidence**

- `experiments/validation/AUDIT_AND_VALIDATION_PLAN.md` is dated 2026-12-24
  and says, among other things: “There is indirect profile leakage for
  Emergence…” (line 9), “The hybrid rule has only been evaluated on the two
  songs…” (line 10), “There is no listening test, no 20–30 track dataset in
  the project…” (line 13), and describes removed Python files
  (`profile_fuse.py`, line 25).
- The current Rust report (`experiments/validation/VALIDATION_REPORT.md`) has a
  30-track matrix and a 6-song real set; current `profiles.json` has zero
  `samples-excerpt` entries. The audit file is not referenced from `README.md`,
  `RUN_REPORT.md` or `VALIDATION_REPORT.md`.

**Why it matters**

The file is named “Independent validation audit and plan” and sits in the
submitted validation folder. A reader or future reviewer can quote its stale
leakage and hybrid claims as if they describe the current pipeline.

**Action**

- Move it to a clearly named archive path (for example
  `research/archive/python-era-audit-2026-12-24.md`) or add a prominent
  “HISTORICAL / SUPERSEDED — describes the removed Python pipeline” header at
  the top.
- Do not link it from the public paper except in a “history” section.

### MB-08 — Medium — “Verified end to end” wording mixes implementation checks with performance validation

**Evidence**

- `experiments/validation/VALIDATION_REPORT.md:9`: “Rule verified end to end.”
- `VALIDATION_REPORT.md:118`: “This verifies the end-to-end selection.”
- Same paragraph admits FDK AAC pair SNR wins only 9/30; tone wins 28/30.
- `README.md:378-400` and `RUN_REPORT.md:234-256` give the controlled table
  with several sets where spectral fusion loses SNR versus the best single.

**Why it matters**

The replay does verify that the selector code follows its stated rule on the
supplied pools. It does not validate that the rule is a superior method on new
data. The public site should keep those claims separate, especially given
MB-01.

**Action**

- Rename the claim to “Selection logic replayed as specified on the 30-track
  matrix” and add a separate “Held-out performance” section after the
  leave-one-out/new-set rerun.
- Keep the FDK tradeoff and losing sets next to the headline, not only deeper
  in the report.

### MB-09 — Medium — Key result files cited by the reports are not in the public git tree

**Evidence**

- In this clean worktree, `git ls-files experiments/real` returns nothing and
  `git ls-files experiments/listening_real` returns nothing, because
  `.gitignore` ignores those directories (this is correct for copyrighted
  audio, but it also hides `results.json`, manifests and answer keys).
- `RUN_REPORT.md:17-18` lists `experiments/real/results.json` and the null-test
  manifest as data sources; `README.md:508-549` lists real/synthetic artifacts.
- I could verify Section 3 only by reading the original working copy at
  `/var/mnt/NVME/Programs/audio-reconstruct/experiments/real/results.json`
  read-only. A public clone cannot do that.

**Why it matters**

The plan says keep metrics and drop real audio. The initial `.gitignore`
currently drops the metrics and manifests too, so the main real-song results
cannot be recomputed or audited from a fresh clone. That weakens the “open
data” claim without protecting any audio.

**Action**

- Commit sanitized JSON/CSV data with no audio: `experiments/real/results.json`,
  `experiments/listening_real/null/manifest.json`, `answer_key.json` (only
  answer keys that do not leak copyrighted audio), and the public site data.
- Keep `.gitignore` blocking only media extensions/paths, then add an automated
  check that fails if audio files are staged.

### MB-10 — Low — Two different “rule” baselines are easy to confuse

**Evidence**

- Full-song baseline: mean 20.295 dB SNR / 0.565 dB EW-LSD
  (`RUN_REPORT.md:198-227`).
- Reference-free study baseline: mean 20.986 / 0.465 on 30 s clips from 30 s
  (`RUN_REPORT.md:323-334`; `README.md:145-158`).
- The clips are stated in the table headings and nearby text, so this is not a
  hidden error, but the same name “rule” is used for both in summary prose.

**Why it matters**

A reader comparing the “rule” in the full-song table with the “rule” in the
refblend table may think one number is wrong or that results changed without
notice.

**Action**

- Use explicit names everywhere: “Full-song rule baseline (6 songs, 48 kHz
  full length)” and “30 s clip rule baseline (30–60 s window)”.
- In the paper, show both windows in one small methods table and never call them
  directly comparable.

## Retest and fix order

1. MB-01: leave-one-track-out/profile holdout for rule family order; then decide
   what the controlled results may claim.
2. MB-02: predefine cutoff and test low-band hybrid on held-out/open set; archive
   full grid.
3. MB-03/MB-04: recompute CIs clustered by track and fix song counts in text.
4. MB-06: add clipping/true-peak/SNR≤20k fields and per-song Orh warning.
5. MB-05: acquire cleared lossless test set and blind listening responses.
6. MB-07/MB-08/MB-09/MB-10: documentation, git hygiene and claim wording.

## Review limits

- Read-only methods review; no audio was decoded, re-mixed or listened to and
  no result rows were regenerated from audio.
- I inspected tracked data in the worktree and read a few untracked JSON files
  from the original project read-only. I did not run the Rust binary or the
  full report generator.
- Line numbers refer to commit `ff93fec` of the initial snapshot; docs may move
  during integration.
