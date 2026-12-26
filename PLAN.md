# WaveLoom — research repo, review and blend plan

Status: executed (updated 2026-12-26). Repo created at <https://github.com/AlecMcCutcheon/waveloom>; review PRs #1–#8 merged; production/research CLI split shipped; low-band sweep archived; public site in `docs/` published with GitHub Pages. Section 9 records the decisions that were made. This document is kept as the original plan.

## 1. Working name

Recommended name: **WaveLoom**.

- Short and memorable.
- It describes the method: weave several lossy copies into one cleaner signal.
- It does not lock the project to YouTube. YouTube and Opus/AAC codec tests can be a named case study.
- Suggested tagline: “A research atlas of algorithmic audio reconstruction.”
- Suggested repo slug: `waveloom` (use `waveloom-audio` if the name is taken).

Other options:

- **ReFusion** — reconstruction plus fusion; check for name collisions first.
- **Second Signal** — an independent second look at lossy audio.
- **Overlap** — short, but likely taken.

Before creating the repo, check GitHub, crates.io and npm for name collisions. A rename later is easy before the first public release.

## 2. Goal and rules

WaveLoom is a research-first project about recovering quality from multiple lossy copies of the same audio. The current production method is the simple frozen rule blend. The repo must make the evidence easy to inspect, repeat and challenge.

Rules for the public repo and website:

1. Keep the simple rule blend as the production baseline until a replacement wins a fair test on held-out data.
2. Keep the UnCodec results as archived evidence, but remove model code, checkpoints and model instructions from the product. Current repo files show model material only in study JSON and docs; the reviewer audit must confirm no model files or checkpoints are committed.
3. Never commit or host real-song audio, real-song clips, or real-song residuals. Store only metrics, manifests, charts and derived tables for real songs.
4. Public audio is limited to synthetic audio or clearly licensed lossless test audio (public domain / CC0, or another license recorded in the manifest). Every audio file needs a source URL, license, author, hash and date in `audio_manifest.json`.
5. The public repo gets an open-source license. Proposed split:
   - Code: MIT (shipped as `LICENSE`).
   - Research text, charts and data: CC BY 4.0.
   - Synthetic test audio made by this project: CC0.
   - Any third-party test audio keeps its own license and attribution.
6. Do not upload copyrighted audio to GitHub Issues, pull requests, releases or Pages.

## 3. Target repo structure

```text
waveloom/
  README.md                 # short landing page and quick start
  PLAN.md                   # this plan
  LICENSE-MIT
  LICENSE-APACHE
  Cargo.toml                # workspace or multi-target crate
  crates/
    audio-core/             # decode, align, metrics, fusion, band config
    audio-reconstruct/      # production binary: blend + average/output modes
    audio-lab/              # research/test binary: studies, reports, ingest, refblend
  presets/
    rule-v1.json            # current frozen rule blend as a config file
  research/
    paper.md                # central research-paper-style document
    methods.md              # metrics, alignment, limits
    data-audit.md           # consolidated data inventory and definitions
    experiments/            # one page or folder per experiment
    reviews/                # reviewer reports and issue lists
    open-questions.md       # what failed, what is uncertain, what to retest
  data/
    summaries/              # sanitized JSON/CSV only; no real-song audio
    synthetic/              # synthetic test rows and manifests
    uncodec/                # archived model study results, no model code
    manifests/              # audio licenses and hashes
  audio-public/             # only synthetic/CC0/cleared lossless test audio
  site/                     # GitHub Pages static site
  tools/                    # download, validation and Pages helpers
  .github/workflows/        # CI (Rust tests + site build/checks)
```

The exact layout can shrink during the architecture review. The important split is:

- `audio-reconstruct`: small, stable production tool. It takes copies and a blend config, then writes a WAV/FLAC. It offers a plain average mode and a configurable band/weight blend mode. It has no research/report commands.
- `audio-lab`: test, validation and study commands. This holds the current study/report/refblend/listening/null-test tools.
- `audio-core`: shared library so production and research use the same alignment, metrics and fusion code.

## 4. Blend config and product direction

The current production tool already has `waveform-avg`, `spectral-avg`, `spectral-weighted` and other methods. The target is a small product interface:

```text
audio-reconstruct blend --config presets/rule-v1.json [--out out.wav] input...
audio-reconstruct average [--out out.wav] input...
```

Config requirements:

- Versioned JSON schema, for example `{"version":1,"method":"band-weighted","bands":[{"range_hz":[0,500],"weights":{"aac":1.0,"opus":0.0}}, ...]}`.
- Per-band source weights and optional gains; band edges in Hz; smooth crossover width.
- A fixed preset for the frozen rule blend, reproducible from the config.
- Optional measured-cutoff mode that sets band edges from the copies, not from the reference.
- Output gains are matched in one documented place. Clipping checks and output format are part of the product tests.
- No model dependency in the product path.

## 5. Blend research: raw AAC lows and band-aware mixing

The filtered hybrid study suggests the rule blend underweights raw AAC in the low band. That result is promising but was tuned on the same six songs. Treat it as a hypothesis, not a finished method.

Hypothesis: a band-aware blend with more raw AAC below roughly 250–1000 Hz improves both SNR and EW-LSD without hurting other bands.

Tests to run and document:

1. **Low-band sweep:** cutoffs 100, 150, 250, 350, 500, 750, 1000 and 1500 Hz; crossovers 25–200 Hz; source choices raw AAC, raw Opus and rule blend. Compare with a fixed rule and record every variant, not only winners.
2. **Protect the rest of the spectrum:** keep the rule blend from the low-band edge to 20 kHz; test whether model air-band injection is worth keeping at all. Current evidence says drop the model for now.
3. **Held-out evaluation:** use leave-one-song-out selection on the six real songs, the existing controlled 30-track matrix (`experiments/studies/mix_study.json`) and synthetic rows. Do not choose cutoffs on the same songs that report the final score.
4. **Fair metrics:** report SNR gain, EW-LSD ≤20 kHz, per-band SNR/LSD, clipping, peaks, output length and lag. Show mean, median and per-song wins. Add a simple uncertainty check (for example bootstrap over songs) because six songs is a small sample.
5. **Controls:** simple average, raw AAC, raw Opus, rule blend and raw-AAC-low hybrid. Check whether the gain survives when the extra >20 kHz band is removed or kept.
6. **Non-copyright audio:** add a small open test set of lossless music/voice recordings with clear licenses. Verify license and record the source and hash. Run the same pipeline on it, but keep real-song and open-audio results separate.
7. **Decision rule:** promote a config to production only if it beats the frozen rule on both metrics on held-out data, with no song losing badly on tone or waveform accuracy. Otherwise keep it as a study result.

Archive all failed variants. The decisive finding can be a clear “no” with numbers.

## 6. Reviewer plan

Each reviewer gets one branch, one output folder and no write access to another reviewer’s files. Reviewers produce a Markdown report plus a machine-readable issue list (`issues.json` or a table). They should show exact file paths, line numbers or row keys and reproducible calculations.

Suggested branches:

- `review/data-integrity`
- `review/methods-bias`
- `review/low-band-experiments`
- `review/architecture`
- `review/publication-audio`
- `review/reproducibility`

### R1 — Data integrity reviewer

Owns `research/reviews/data-integrity.md` and `research/reviews/data-integrity-issues.json`.

Tasks:

- Inventory every saved result file under `experiments/`: `real/results.json`, `studies/mix_study.json`, `mix_rows.jsonl`, `synthetic_rows.jsonl`, `refblend.json`, `uncodec.json`, `uncodec_filtered.json`, `validation/`, `profiles/`, `listening_real/null/`.
- Recompute the six-song rule baseline from saved outputs and confirm it matches `experiments/real/results.json` to six decimals and the recorded lags.
- Check that labels, row counts, per-song IDs, means and deltas agree across JSON, JSONL and Markdown.
- Check alignment lags and song-level values, including the known `RJzS9DuzalA` −112114 sample offset.
- Look for duplicate rows, missing variants, mixed denominators, wrong percentage bases and stale report numbers.
- Check that model results are preserved and clearly labelled as shelved.

Deliverable: a table of confirmed facts, contradictions and file paths that need a fix.

### R2 — Methods and bias reviewer

Owns `research/reviews/methods-bias.md` and `research/reviews/methods-bias-issues.json`.

Tasks:

- Audit each experiment for train/test leakage, tuning on the six real songs, pick-the-best-cutoff bias and unreported failed variants.
- Check whether SNR and EW-LSD are used consistently; flag places where EW-LSD ≤20 kHz is described as overall quality.
- Check sample size, per-song variability, clipping, >20 kHz content, phase/lag handling and one-seed limits.
- Review synthetic, controlled and real datasets for what they can and cannot prove.
- List retests that are needed before any claim goes on the public paper page.

Deliverable: findings by severity, plus a short list of claims that must be softened or removed.

### R3 — Low-band blend reviewer

Owns `research/reviews/low-band-experiments.md`, `research/reviews/low-band-results.json` and experiment scripts/presets under `research/experiments/low-band/`. Does not edit production Rust code.

Tasks:

- Reproduce the current filtered result on all six real songs.
- Run the cutoff and crossover sweep from Section 5.
- Compare raw AAC low band, raw Opus low band and rule low band; run leave-one-song-out evaluation.
- Check the open/synthetic test set if available.
- Report both metrics, per-song results, clipping, lag and variance. Include failed variants.
- Propose one config or conclude that the evidence is not strong enough.

Deliverable: a self-contained experiment page with commands, config files and a clear recommendation.

### R4 — Architecture and test reviewer

Owns `research/reviews/architecture.md` and `research/reviews/architecture-issues.json`.

Tasks:

- Audit `src/` and list which modules belong in `audio-core`, `audio-reconstruct` (product) and `audio-lab` (research).
- Propose the config schema and CLI for `blend` and `average`.
- Find duplicated DSP, alignment, metrics and CLI parsing; list test gaps and platform assumptions (ffmpeg, `bin/yt-dlp`, release build).
- Check current command behavior, error handling and exit codes.
- Keep the first refactor small: shared library plus two binaries, with existing behavior and tests preserved.

Deliverable: a step-by-step refactor plan and a test list. Implementation is a separate approved PR.

### R5 — Publication, audio and license reviewer

Owns `research/reviews/publication-audio.md`, `research/reviews/audio-inventory.json` and `site/` content outline.

Tasks:

- Audit every file that contains audio or could contain copyrighted material; list what must not enter git or Pages.
- Check current `.gitignore` needs for audio, temporary outputs and model weights.
- Verify licenses and sources for synthetic/CC0/public-domain test audio; reject files with unclear licenses.
- Draft the site map and the central research-paper page outline:
  - Overview and goal
  - Method and metrics
  - Real-song results (charts and tables only, no playable real audio)
  - Controlled/synthetic tests (playable cleared audio)
  - Experiments timeline: what was tried, what failed, what remains
  - Data and download links
  - Reproducibility and open questions
- Check the site design is static, fast, mobile-friendly and works without JavaScript for core reading.

Deliverable: a publication checklist, asset license table and page outline.

### R6 — Reproducibility and claims reviewer

Owns `research/reviews/reproducibility.md` and `research/reviews/reproducibility-issues.json`.

Tasks:

- Follow the documented build and test commands from a clean checkout (offline where documented).
- Verify that key numbers in `README.md`, `RUN_REPORT.md` and study JSON can be regenerated or traced to a source file.
- Check the zipped validation/report artifacts and confirm whether they match their live JSON sources.
- Find commands that depend on missing local files, absolute paths, cached binaries or network access.
- Compare every public-facing claim with its evidence and flag unsupported wording.

Deliverable: a pass/fail table for each documented command and claim, with exact failures.

### Cross-review and pull requests

- Each reviewer opens a pull request with only their folder/files.
- The integrator reads all reports before merging anything.
- R1 and R2 cross-check each other’s issues. R3 and R4 check that experiment configs match the production config plan. R5 and R6 check that every public page claim is backed by a saved result and that no real audio is present.
- Fix PRs are separate from review PRs so the review trail stays readable.
- Run the relevant Rust tests and site checks before merging a fix PR.

## 7. GitHub and website plan

1. Create a local git repo after approval; add licenses, `.gitignore` and sanitized files.
2. Create the GitHub repository (public unless you choose private first). Use `gh` if authenticated; otherwise ask you to create it and give the remote URL.
3. Add GitHub Pages deployment from `site/` through a Actions workflow, or publish from a `docs/` folder if Actions is not available. Keep the site fully static.
4. Pages:
   - Home: concise summary, key chart, links to paper, data, code and open questions.
   - Research paper: long-form narrative with numbered sections and source tables.
   - Experiments: one page per study, with status (kept, shelved, retest needed).
   - Data: sanitized JSON/CSV downloads, definitions and manifests.
   - Audio: only synthetic/CC0/cleared lossless test clips with license labels.
   - Reviews: published reviewer reports and issue status.
5. Add CI: `cargo test --offline`, `cargo build --release --offline` where feasible, site link/asset check, and a check that blocks audio files outside `audio-public/`.
6. Tag a first release only after reviewer fixes are merged.

## 8. Execution order

1. Approve name, license split, privacy rule and reviewer list.
2. Create git repo, sanitize tracked files, add licenses and this plan.
3. Spawn reviewers R1–R6 in parallel; each writes a report and issue list on its branch.
4. Integrate findings: fix data/report errors, record disputed claims and retests.
5. Run low-band experiments and the architecture split; keep production rule-v1 working.
6. Build the static site and publish GitHub Pages with synthetic/cleared audio only.
7. Final review pass, tag release and write the short changelog.

## 9. Decisions made

- Repo name: **WaveLoom** (public: <https://github.com/AlecMcCutcheon/waveloom>).
- Licenses: code MIT (`LICENSE`); research text, charts and data CC BY 4.0 (`LICENSE-CONTENT`); project-generated synthetic audio CC0 (`LICENSE-AUDIO`).
- Repo visibility: public.
- Cleared audio: only the project-generated synthetic sample is hosted, under `docs/audio/synthetic/`, with a manifest and CI audio gate. Third-party cleared lossless audio is planned and not yet added.
- Model study: kept as archived evidence in `experiments/studies/` and on the site as a “shelved” section; no model code, checkpoints or runtime in the product.
- Site: static GitHub Pages from `docs/` (branch `main`, folder `/docs`), replacing the earlier `site/` plan in Section 7.
- Production baseline: frozen rule blend unchanged. Raw AAC low-band sweep is exploratory and not promoted until a held-out cleared/open test passes.
