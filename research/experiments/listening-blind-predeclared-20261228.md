# Predeclared protocol: blind listening study (R8-04)

Date: 2026-12-28. Status: predeclared, **not run**. No human listening
responses exist. This protocol does not promote any method. Production stays on
[`presets/rule-v1.json`](../../presets/rule-v1.json). All review passes R1–R8
are agent reviews, not human peer review.

## 1. Study question and hypotheses

The study asks whether listeners, with loudness-matched blind playback, find
the frozen rule closer to the lossless reference than the best single platform
copy, and whether they can tell the two apart at all.

The six real songs are already seen from earlier objective work. This is a
first listening study, not independent held-out validation, and it cannot by
itself promote a method.

Primary endpoints:

- **P1 — preference (closeness).** For each listener and track, after hearing
  the reference and hidden clips A and B, choose which clip sounds closer to
  the reference: A, B, or no clear difference.
- **P2 — discrimination (ABX).** For each listener and track, complete four
  blind ABX trials. X is one of A or B, chosen in a balanced random order. The
  listener must choose whether X matches A or B.

Predeclared hypotheses:

- **H1.** The frozen rule is preferred to the best single copy overall on the
  six tracks: mean preference score > 0 with a two-sided 95% listener-cluster
  bootstrap CI lower bound > 0, and at least 60% of non-tie choices favour the
  frozen rule with a 95% CI lower bound > 50%.
- **H2.** Listeners can distinguish the frozen rule from the best single copy:
  ABX accuracy > 0.5 with a two-sided 95% listener-cluster bootstrap CI lower
  bound > 0.5.
- **H3 (secondary, exploratory).** Category ratings (overall, bass, transients,
  vocals, stereo imaging) favour the frozen rule over the best single copy.
  These are reported with Holm-adjusted intervals and are not primary claims.

No directional hypothesis is made for production promotion. A positive,
negative or null result is reported as found; no result here promotes a method.

## 2. Methods compared (fixed before any listening)

- **Frozen rule (R).** `presets/rule-v1.json`: spectral-weighted equal-weight
  fusion of the track's chosen AAC 128k copy first and Opus copy second,
  identical to `rule_spectral_weighted` in `experiments/real/results.json`.
  Its clip is the `spectral-weighted` clip in
  `experiments/listening_real/audio`, verified by the generator against the
  saved rule SNR and EW-LSD (tolerance 0.01 dB) before any stimuli are built.
- **Best single copy (S).** For each track, the platform copy with the higher
  full-track SNR in `experiments/real/results.json` (`best_single_snr`).
  Tie-break if needed: lower full-track EW-LSD <=20 kHz, then AAC. On the six
  current tracks this selects AAC fmt140 for all six. The lower-EW-LSD copy is
  Opus fmt251 for all six; that choice is not used, because switching metrics
  after seeing results is not allowed. The choice rule is fixed now.
- No learned candidate is included. TVLocal-38 failed validation/failure
  margin and is not promoted; no candidate may be added or substituted after
  responses start. Any candidate comparison needs a new dated protocol after
  locked objective and platform-copy gates pass.

The other raw copy, waveform average and all learned models are outside this
study. The existing uncontrolled listening pages are separate and their clips
are not evidence for this protocol.

## 3. Tracks, clips and fallback

All six real tracks are required. One stratum `real_seen_6`:

| ID | Title | Artist/uploader | Genre | Rule inputs |
|---|---|---|---|---|
| `9f0iRfOBb6A` | Solo Dolo (Nightmare) | Kid Cudi | Hip-hop | AAC fmt140 + Opus fmt251 |
| `OrhLn2XjMa8` | Bully | Shinedown | Rock | AAC fmt140 + Opus fmt251 |
| `RJzS9DuzalA` | Kaancepts 2 | K.A.A.N. | Rap | AAC fmt140 + Opus fmt251 |
| `U0jcdVHbgcM` | American Kids | Kenny Chesney | Country | AAC fmt140 + Opus fmt251 |
| `V2uscv1zIds` | Water (feat. ZOHARA) | KREAM | Dance/electronic | AAC fmt140 + Opus fmt251 |
| `Y9CSY2Yu94Q` | Emergence | Sleep Token | Metal/rock | AAC fmt140 + Opus fmt251 |

Clip design: 15.0 s excerpts starting at 50.0 s from the aligned full-track
audio, matching the existing `experiments/listening_real` clips. Each block
includes the lossless reference excerpt for that track. The songs span
hip-hop/rap, rock, country, electronic and metal, but six tracks are not a
balanced genre sample.

Fallback rule: the generator must verify that all six track IDs agree across
`experiments/listening_real/manifest.json`,
`experiments/listening_real/answer_key.json` and
`experiments/real/results.json`. If any required source clip or reference is
missing, unreadable, has an unexpected format or fails a hash/reproduction
check, stop and report the failure. Do not replace, trim, drop or substitute a
track. The study does not run with fewer than six tracks.

## 4. Loudness matching

Tool: FFmpeg 9.0.3 `ebur128` filter (`peak=true`), which implements ITU-R
BS.1770 integrated loudness and true-peak measurement. Local availability was
checked: `ffmpeg` and `ffprobe` exist, and the `ebur128` and `loudnorm` filters
are present. No `pyloudnorm` or `scipy` package is installed.

Procedure per track:

1. Measure source integrated loudness `I` (LUFS) and true peak `TP` (dBTP) for
   R, S and the reference excerpt.
2. Apply one scalar linear gain to each clip; no limiter, compressor, EQ,
   dynamics or loudness-range processing. Choose the common target
   `L = min(-23.0 LUFS, min_i(I_i + (-1.0 - TP_i)))` over the three clips of
   that track. Each clip gets `gain_i = L - I_i`, so all three clips of a
   track reach the same integrated loudness and each rendered true peak stays
   at or below -1.0 dBTP.
3. Render 48 kHz stereo 24-bit FLAC clips (`-ar 48000 -ac 2 -c:a flac
   -sample_fmt s32`), with metadata stripped. Verify each output with
   `ebur128`: integrated loudness within 0.15 LU of `L`, pairwise loudness
   difference within 0.15 LU, and true peak <= -1.0 dBTP + 0.06 dB tolerance
   for measurement rounding. Record source and rendered values in the private
   answer key; record rendered values and hashes in the public manifest.
4. Playback uses the same device and volume for every clip. Listeners are told
   not to change system volume and to use headphones; the playback page does not
   normalize loudness again.

## 5. Blind randomized design

- **Listener IDs.** Pseudonymous `L01` to `L24`, assigned in recruitment order.
  No names, emails, IP addresses or ages are stored.
- **Block order.** Each listener hears the six tracks in a balanced order.
  Lists are built in blocks of six listeners from a single random permutation
  using a Latin-square rotation, so within each full block each track appears
  once at each of the six positions. Blocks alternate assignment parity.
- **Hidden A/B order.** For each listener, exactly three of six tracks put R in
  clip A and three put R in clip B. Across each full block of six listeners,
  each track has R in A three times and in B three times. No listener sees
  method names; only A and B labels and opaque clip IDs are shown.
- **ABX order.** Each listener completes four ABX trials per track, with X
  equal to R on two trials and S on two trials, in random order. A and B keep
  the same clip identities within the block. No feedback is given until all
  responses are submitted. The playback harness keeps the X mapping in the
  private key.
- **Randomization and blind checks.** Seed `20261228`. Schedules, clip order,
  ABX order and answer key are generated once before recruitment and are not
  adaptive. The generator validates balance counts, schedule diversity, opaque
  clip names, absence of method tokens in every public file, and hashes. Public
  and private outputs are separate; the private answer key is never served to
  listeners.

## 6. Listeners, screening, sample size and stopping

- **Eligibility.** Adults (18 or older) who self-report normal hearing and no
  known hearing condition. Convenience sample of volunteers; no claim of
  representativeness. Record device type, headphone use, environment and
  self-reported hearing status.
- **Screening.** Before the main blocks, play a left-ear and a right-ear 1 kHz
  check tone and ask which ear heard it. Exclude a listener who misses either
  check. Ask them to use headphones in a quiet room and set a comfortable
  volume. This is not an audiometric test.
- **Practice.** One unscored practice block using project-generated synthetic
  CC0 clips is played before the six tracks; practice answers are discarded.
- **Sample size.** Planned **24 complete eligible listeners**. That gives 144
  paired preference trials (24 listeners x 6 tracks), 720 category ratings and
  576 ABX trials (24 x 6 x 4). Under approximate independence, 144 paired
  trials detect a 60% preference against 50% at two-sided alpha 0.05; effective
  power is lower because trials cluster within listener and track, so
  intervals are reported and interpreted with that caveat.
- **Stopping rule.** Recruitment opens on a fixed date recorded before any
  responses and closes when 24 complete eligible listeners finish, or 8 weeks
  after opening, whichever comes first. No outcome data are inspected before
  closure. If 16–23 complete eligible listeners finish, the study is reported
  as underpowered exploratory; if fewer than 16, only counts and descriptive
  data are reported, with no inferential claim. Excluded sessions may be
  replaced only for screening failure before the main blocks or a technical
  failure unrelated to clip preference; no result-based replacement.

## 7. Task, questions and response fields

Each block proceeds: reference excerpt familiarization; listener may replay
reference; A and B playback in the scheduled order; questions; then four ABX
trials. Listeners may replay clips unlimited times; replay counts and response
times are recorded if the local playback page provides them.

Questions:

1. **Primary P1:** “Which clip sounds closer to the reference recording?”
   `A`, `B`, or `TIE` (no clear difference). Then rate confidence from 1
   (guess) to 5 (very sure).
2. **Secondary ratings:** “Compared with the other clip, which sounds closer
   to the reference for each attribute?” Attributes: overall, bass, transients
   (attack/decay), vocals, stereo imaging/width. Scale: `A much better` (+2),
   `A slightly better` (+1), `No difference` (0), `B slightly better` (-1),
   `B much better` (-2), plus `Cannot judge` (missing for that attribute only;
   vocals may be marked not applicable). Attribute ratings are collected for
   all six tracks; missing counts are reported.
3. **Primary P2 (ABX):** for each of four trials, the listener hears A, B and
   X, may replay them, and answers “X matches A” or “X matches B” (forced
   choice). Confidence 1–5 is optional per trial.

Response data fields (one JSON record per listener):

`listener_id`, `session_id`, `started_at`, `completed_at`, `adult_confirmed`,
`hearing_self_report`, `device`, `headphones`, `environment`,
`headphone_check_left`, `headphone_check_right`, `practice_completed`,
`blocks` (each: `order`, `track_id`, `a_clip`, `b_clip`, `preference`,
`confidence`, `ratings` with `overall`, `bass`, `transients`, `vocals`,
`stereo`, `abx` list with `trial`, `x_token`, `answer`, optional
`confidence`, `replays`, `comments`), and optional end-of-study `comments`.
No direct identifiers are collected.

Storage: raw responses and the answer key stay local-only and outside git.
The playback harness must not expose the private key in the public package.
Only de-identified aggregate summaries and analysis code may later be tracked,
and only if consent allows. Real-song audio and generated listening stimuli
are never committed to git or hosted on the public site.

## 8. Analysis plan

Analysis code and the unblinding step are prepared before recruitment closes.
The private answer key is opened only after all responses are collected and
frozen, and no outcome is inspected earlier. All six tracks and all eligible
listeners are reported; no outlier or subgroup removal.

- **Primary P1.** Code per trial +1 if the chosen clip is R, -1 if S, 0 for
  `TIE`. Report mean preference score, proportion of non-tie choices favouring
  R, per-track and per-genre descriptive summaries, and two-sided 95% CIs from
  2,000 listener-cluster bootstrap resamples (seed `20261228`) as the primary
  interval; a two-way listener-and-track bootstrap is a sensitivity analysis.
  A mixed-effects logistic model with random intercepts for listener and track
  is a sensitivity analysis if suitable software is available. H1 is supported
  only if the predeclared mean and 60% conditions both hold. Report two-sided
  exact binomial tests descriptively.
- **Primary P2.** Score each ABX trial correct/incorrect. Report overall
  accuracy with a listener-cluster bootstrap 95% CI (2,000 resamples, seed
  `20261228`), per-track accuracy with Wilson 95% CIs (Holm-corrected across
  the six tracks), and a two-sided exact binomial test against 0.5 as a
  descriptive check. A mixed-effects logistic model with random intercepts for
  listener and track is a sensitivity analysis; report its coefficient and
  likelihood-ratio test if available. H2 is supported only if accuracy > 0.5
  and the 95% cluster CI lower bound > 0.5. Trials are not treated as
  independent for the primary interval.
- **Secondary H3.** Recode each rating so positive always means R is closer
  (flip sign when R was label B; `Cannot judge` is missing). Report per-attribute
  mean contrast, win/tie/loss counts and 95% listener-cluster bootstrap CIs
  (2,000 resamples, seed `20261228`), with Holm correction across the five
  attributes. Treat ratings as ordinal summaries; no parametric interval claim
  beyond the bootstrap. Report missing counts by attribute and track.
- **Family-wise error.** The two primary endpoints (P1, P2) use Holm correction
  at alpha 0.05 for the two predeclared tests as a sensitivity check in
  addition to unadjusted 95% CIs. Secondary attribute tests are exploratory
  and Holm-corrected across five attributes. Any post-hoc comparison is clearly
  labelled exploratory.
- **Missing and excluded data.** Only complete eligible sessions enter primary
  analyses. Item-level missing ratings are reported, not imputed. Listener
  exclusions use only Section 6 rules. A participant who did not finish all
  six blocks is excluded and its counts reported. No exclusions based on
  preference, ABX performance or comments.
- **Interpretation rules.** If H1 holds without H2: report that preference was
  shown but discrimination was not demonstrated; do not claim audibility. If
  H2 holds without H1: report an audible difference without a demonstrated
  preference. If neither holds: report no demonstrated preference or
  discrimination. If both hold: report both on these six seen clips only.
  Negative or opposite-direction results are reported in full.

## 9. Limits and relation to promotion

- The six real songs were already inspected in earlier objective tests. This
  is not a fresh held-out stratum, and genre coverage is uneven.
- The sample is small, convenience-based and self-screened; there is no
  audiometric test. Headphone channel checks catch only gross routing errors.
- Clips are 15 s excerpts from 50 s; results may differ for full songs, other
  sections, speakers or room playback. Loudness matching uses static linear
  gain; it equalizes integrated loudness but not timbre, dynamic range or
  spatial impression.
- The study compares the frozen rule with one fixed comparator (the higher-SNR
  single copy, AAC fmt140 for all six current tracks). It does not compare the
  other raw copy, waveform average or any learned candidate. The lower-EW-LSD
  single copy is Opus for all six; a future protocol may add it as a separate
  arm.
- Objective metrics (SNR, EW-LSD, SI-SDR, ViSQOL and others) are not listening
  tests and cannot substitute for responses. No listener responses exist
  today.
- A positive result could support the claim that on these six seen clips,
  listeners preferred the frozen rule and/or could distinguish it from the best
  single copy. It does not prove general perceptual superiority and does not
  promote any change. Promotion still requires fresh independent tracks,
  locked `U_direct` and `U_platform` strata, objective success rules, a passing
  candidate protocol, and a listening study on fresh material.

## 10. Reproducibility and status

Generator: [`research/scripts/listening_study.py`](../scripts/listening_study.py).
It uses Python standard tools plus `ffmpeg`/`ffprobe`. Public outputs contain
opaque clip IDs, hashes, loudness measurements, schedules and a response
template; the hidden answer key (method mapping, source hashes, X mapping and
correct labels) is written separately. The script has a `self-check` subcommand on
small synthetic signals and validates loudness matching, randomization
balance, blindness, hashes, determinism and the response template.

Example commands (run after the protocol is committed, with local-only output
directories outside git):

```
python3 research/scripts/listening_study.py self-check
python3 research/scripts/listening_study.py build \
  --clips-dir experiments/listening_real/audio \
  --manifest experiments/listening_real/manifest.json \
  --answer-key experiments/listening_real/answer_key.json \
  --results experiments/real/results.json \
  --out-dir <local-only-output-directory> \
  --seed 20261228 --listeners 24
```

Status at predeclaration: **not run**. No stimuli have been played to
listeners, no human responses exist and no listening result is claimed. The
script self-check (synthetic signals only) is a code check, not a study result.
