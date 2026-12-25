# R5 — WaveLoom site outline and publication design guide

Branch: `review/publication-audio`. This is a content and design brief for the
static GitHub Pages site (`docs/`). It follows the user's rules: dark mode,
mobile-first, sleek and modern, clear evidence, progression of findings, charts
and spectrograms, no real-song audio playback, and playable audio only from
synthetic or clearly licensed lossless test files.

## 1. Design principles

**Mobile first**

- Design for a 360 px wide screen first; scale up to 768 px tablet and 1200 px
  desktop with CSS grid/flex, not fixed pixel layouts.
- Base body text 16–17 px, line height 1.55–1.7; headings use `clamp()` so they
  scale smoothly. Wrap long code/table content; allow horizontal scroll only
  inside table/code containers.
- Touch targets at least 44 × 44 px. Navigation collapses into a simple
  wrapping menu or checkbox/details menu; no hover-only controls.
- Keep reading width to about 65–75 characters on desktop.

**Dark mode by default**

- Near-black blue background (`#070b12`), raised panels (`#0f1722`), border
  lines (`#223044`), primary text (`#e7eef7`), muted text (`#93a4b8`).
- Accent colors with good contrast: mint/teal for good wins (`#34d399`), blue
  for baseline/raw copies (`#60a5fa`), amber for warnings (`#fbbf24`), red for
  regressions (`#f87171`), violet for shelved/model work (`#c084fc`).
- Do not rely on color alone: pair colors with labels, signs, patterns or
  direct text values. Maintain WCAG AA contrast for body and table text.

**Static, fast, accessible**

- Plain HTML + one shared CSS file + small progressive-enhancement JS. No
  external CDN, web fonts, frameworks, trackers or analytics.
- Core reading works with JavaScript off. Charts and spectrograms must have
  accessible captions/table fallbacks; use `<details>` for data tables.
- Inline SVG or `<canvas>` charts rendered from a small local JSON file. Keep
  initial page under ~1 MB excluding images/audio; lazy-load gallery images.
- Respect `prefers-reduced-motion`; avoid auto-playing animations. No autoplay
  audio anywhere.
- Visible focus outlines, skip-to-content link, semantic landmarks, descriptive
  image alt text, and `lang="en"`.

**No real-song playback**

- The only allowed `<audio>` elements live on `audio.html` and play cleared
  synthetic or verified third-party lossless files from `docs/audio/`.
- No `<audio>` tag, download link, embedded data URI or residual link for real
  songs. Real songs appear only as tables, charts and rendered spectrogram
  images with the caption “Derived visualization only; audio is not hosted.”
- Keep `docs/audio/manifest.json` with license, source, author, hash and date.
- Add a site-wide notice in the footer: “No copyrighted audio is hosted on
  this site.”

## 2. Site map

Static files under `docs/` (GitHub Pages branch deploy, `/docs` folder):

```text
docs/
  .nojekyll
  index.html              # home / overview
  paper.html              # central research-paper-style narrative
  experiments.html        # experiment timeline and status index
  spectrograms.html       # spectrogram gallery for real songs (images only)
  data.html               # sanitized data downloads and definitions
  audio.html              # cleared synthetic/lossless audio only
  reviews.html            # reviewer reports and issue summaries
  open-questions.html     # limits, failed ideas, planned retests
  assets/
    style.css
    app.js                # tiny nav/filter/chart helpers (optional)
    spectrograms/         # rendered PNG/WebP only
    charts/               # optional pre-rendered SVG/PNG fallbacks
  data/
    summary.json          # headline numbers used by charts
    methods.json          # experiment progression and variants
    bands.json            # per-band profiles
    audio-tests.json      # synthetic/cleared test results
  audio/
    manifest.json         # cleared audio manifest
    *.flac                # synthetic (or verified cleared) lossless only
```

### `/` — Home

- Hero: **WaveLoom** — “A research atlas of algorithmic audio reconstruction.”
  Short line: “Can several lossy copies of the same audio become closer to the
  original? We test that, show the failures, and publish the data.”
- Three or four headline metric cards from sanitized `summary.json`:
  - Rule blend baseline mean SNR and EW-LSD.
  - Best model result and why it was shelved.
  - Best low-band/rule follow-up result with its held-out warning.
  - Dataset count: 6 real songs, 30 controlled tracks, synthetic set, open
    test set when available.
- One “headline chart”: mean SNR gain vs tone error across method generations
  (raw copies → simple average → spectral blend → rule blend → refblend study
  → UnCodec variants → filtered hybrid/low-band). Mark best points and failures.
- Short “What we learned” cards:
  - More copies are not automatically better; averaging helps some bands and
    hurts others.
  - Codec strengths are band-dependent and repeat across songs, not a one-off.
  - UnCodec did not beat the blend; its useful part was small air-band detail.
  - Raw AAC lows look promising; must survive held-out tests.
- Links: Read the paper, Spectrograms, Data, Code, Reviews, Open questions.
- Footer: licenses (MIT code, CC BY 4.0 content, CC0 synthetic audio), repo
  link, “no copyrighted audio hosted”.

### `/paper.html` — Central research paper

Long-form readable paper with a sticky/compact table of contents on desktop
and a collapsible contents block on mobile. Suggested sections:

1. **Abstract** — goal, method, data, main result, main caveat.
2. **Why this exists** — lossy audio copies differ by codec; can independent
   errors cancel when combined? Relation to algorithmic audio reconstruction
   and prior work; do not copy another project's name or claims.
3. **Method** — decode to 48 kHz stereo, alignment by cross-correlation,
   least-squares gain, SNR gain, EW-LSD ≤20 kHz, per-band metrics, output
   checks. Link to code modules and data definitions.
4. **Datasets** — six real songs (names/IDs and codec copies; no audio), 30
   controlled tracks, synthetic sample, open/cleared set when ready. State
   license limits for MUSDB/NC data and never publish that audio.
5. **Progression of findings** — the core requested section. Do not only
   repeat the final numbers. Tell the story in order:
   - Early single-copy and simple-average results; why averaging helped and
     where it failed.
   - Spectral-weighted rule blend and selection rule; why simple rules won on
     real songs.
   - Reference-free selector (`refblend`): tiny real gain (+0.03 dB SNR,
     −0.005 LSD), 3/6 both-metric wins; kept as a study tool.
   - Null tests, spectrograms, VISQOL/validation: what they confirmed and what
     they could not prove; no listening responses yet.
   - UnCodec: all variants, one model per codec, why it failed overall; keep
     results as shelved evidence and explain no model code/weights in product.
   - Filtered band hybrid: model useful only as small 16–20 kHz air add-on;
     model AAC low band makes raw AAC worse; raw AAC low-band replacement is
     the real signal (+0.47 dB SNR / −0.013 LSD at 500 Hz; +0.54 / −0.014 at
     1000 Hz), winning 5/6 songs, with the RJ exception noted.
   - Codec behavior research: relate AAC low-band strength, Opus/HF behavior,
     pre-echo/bandwidth limits, and why band-level complementarity repeats.
   - Current conclusion and what would change our mind.
6. **Results tables and charts** — one subsection per experiment with status
   badge (kept / shelved / retest needed), method, mean/median, per-song wins,
   limits. Link to raw sanitized JSON.
7. **Threats to validity** — six real songs, one noise seed, cutoffs tuned on
   the same songs, sample-level alignment only, EW-LSD ≤20 kHz ignores >20 kHz,
   no listening test yet, MUSDB/secondary data limits. Short, blunt list.
8. **Open questions** — low-band held-out validation, uncertainty intervals,
   open lossless test set, stereo/phase effects, listening study, config
   schema, when a model might genuinely help.
9. **Reproduce** — build commands, data links, reviewer reports, commit tag.
10. **Citation and licenses** — how to cite, MIT code, CC BY 4.0 text/charts,
    CC0 audio.

### `/experiments.html` — Experiment timeline

- Vertical timeline (single column on mobile) with cards for each phase:
  single-copy analysis → simple average → spectral blends → rule decision →
  refblend selector → null tests/VISQOL → UnCodec → filtered band hybrid →
  raw AAC low-band sweep → product/research split → open audio retest.
- Each card shows: status badge, one-sentence question, what changed, mean
  ΔSNR/ΔLSD, both-metric wins, link to paper section and sanitized JSON.
- Include failed variants and negative results, not only best rows. A compact
  filter (JS optional) by status kept/shelved/retest; all cards visible without
  JS.

### `/spectrograms.html` — Spectrogram gallery (images only)

- Intro: “Spectrograms are derived images. Real-song audio is not hosted.”
- Six song cards (one per valid real song) with:
  - Reference (FLAC) spectrogram, raw Opus, rule blend, and a residual/difference
    panel when available. Consistent frequency scale (log or Mel), dB legend,
    20 kHz marker, same color map and scale across panels.
  - Short caption: sample rate, window/hop, dB floor, time range, what the
    brighter/darker regions mean; no overclaiming from one image.
  - Toggle/accordion for a compact “what to look for” and underlying table
    (no audio links).
- Add synthetic/open audio spectrogram comparison if useful.
- Generate PNG/WebP files under `docs/assets/spectrograms/`; compress to keep
  each panel small. Do not copy `experiments/listening_real/null/index.html`
  or raw local paths.

### `/data.html` — Data and definitions

- Download links to sanitized `docs/data/*.json` and small CSV summaries:
  summary, per-song results, per-band tables, experiment timeline, synthetic
  rows, codec profile tables. Include a short “what changed from raw archive”
  note (paths and `audio` fields removed).
- Definitions section: SNR gain, EW-LSD ≤20 kHz, per-band SNR/LSD, alignment
  lag, one least-squares gain, both-metric win, baseline, percentage bases
  (absolute + relative; do not call percentage-point changes percent).
- Licensing table for data, and caveat that real audio cannot be redistributed.
- Include a manifest of data files with sizes and source JSON/tool version.

### `/audio.html` — Cleared audio only

- Strong banner: “Synthetic and cleared lossless test audio only.”
- Table/cards for each clip: title, source/author, license badge, SHA-256
  shortened, duration, format (FLAC/WAV), what it demonstrates, `<audio
  controls preload="none">`.
- Synthetic reference plus copies/blends if comparing; label synthetic with
  CC0 or CC BY. If third-party CC0/public-domain recordings are added, show
  full attribution and source link and keep them separate from synthetic.
- No real song clips, no residuals, no download links to copyrighted copies.

### `/reviews.html` — Reviewer reports

- Cards/index for R1–R6 reports with status and issue counts.
- Link to Markdown/HTML versions rendered from `research/reviews/`.
- Summarize fixes applied and open issues; do not hide negative findings.

### `/open-questions.html` — Limits and retests

- Plain list of what is uncertain, what was tuned on test songs, what is
  biased, and what retest is planned. Link to low-band experiment issue and
  methods review. This is a trust page, not marketing.

## 3. Charts and data visualization plan

Build charts from sanitized `docs/data/*.json`, with accessible fallback tables:

1. **Method progression scatter/line:** mean SNR gain (x) vs mean LSD (y) for
   raw AAC/Opus, average, spectral-weighted rule, refblend, UnCodec variants,
   filtered hybrid, raw-AAC-low variants. Annotate direction “up-right is
   better after flipping tone axis” clearly; use axes with units.
2. **Per-song delta bars:** horizontal diverging bars for each song for the best
   follow-up vs rule; color by win/loss and mark the RJ exception.
3. **Low-band cutoff sweep:** SNR gain and LSD delta vs cutoff (100–1500 Hz),
   with raw AAC/Opus/rule controls and held-out markers. Include all cutoffs.
4. **Band strengths heatmap:** per-band SNR/LSD for raw AAC vs raw Opus vs rule
   blend vs model outputs; clearly show model weakness in mids and >20 kHz.
5. **UnCodec comparison bars:** rule vs raw copies vs UnCodec variants on both
   metrics; mark shelved.
6. **Null-test recovery bars:** error left / recovered % vs raw Opus baseline
   with absolute baseline values; keep the percent-base warning visible.
7. **Codec genre/bitrate profile:** from `profiles.json`, compare AAC/Opus/MP3/
   Vorbis band strengths and cutoff; separate controlled vs real data.
8. **Uncertainty chart (when ready):** bootstrap intervals or per-song spread
   for the low-band result; do not draw confidence from one seed.

Chart rules: label units and baseline, show absolute values near percentages,
do not truncate y-axes in misleading ways, use direct labels and accessible
tables, and never plot synthetic and real results as one pooled average without
separating them.

## 4. Story and content rules

- Lead with the question and the method; show the progression from early
  findings to current understanding. The user does not want a recycled copy of
  old initial findings; each claim needs context: what we tried, what changed,
  what failed, what remains.
- Say “mean over six real songs” when reporting those numbers; six songs is a
  small sample. State tuning risk near the low-band claim.
- Separate **measured** (SNR/LSD), **perceptual** (VISQOL is not a listening
  test), and **speculative** claims. No “lossless” wording for reconstructions;
  say “closer to the reference” or “recovered some error”.
- Explain jargon on first use: SNR (waveform accuracy), EW-LSD (tone/spectral
  error), Opus/AAC, alignment, gain matching.
- Use the word “shelved” for UnCodec/model work, not “removed”: results stay in
  the archive, product path has no model code/weights.
- Attribution: WaveLoom / Alec McCutcheon, MIT code, CC BY 4.0 content, and
  source citations for external codec research. Do not reproduce copyrighted
  lyrics, cover art, audio or long excerpts.

## 5. Acceptance checklist for the site

- [ ] Works at 360 px, 768 px and 1280 px without horizontal page scroll.
- [ ] Dark theme with WCAG AA body/table contrast; color not the only cue.
- [ ] Shared nav works without JS; core pages readable without JS.
- [ ] No `<audio>` outside `audio.html`; CI checks `docs/` for audio files and
      manifest entries.
- [ ] No `/home/`, `/var/mnt/`, `file://`, `/tmp/`, local usernames or raw
      `audio` path fields in `docs/`.
- [ ] Spectrogram gallery uses rendered images only; caption says audio is not
      hosted; images lazy-load and have alt text.
- [ ] Charts have units, baseline, direct labels and `<details>` tables.
- [ ] Progression timeline includes failed/shelved work, not only winners.
- [ ] Every headline number links to a row in sanitized data.
- [ ] License footer, repo link and no-copyright-audio notice on every page.
- [ ] Page weight budget: initial HTML/CSS/JS under ~200 KB; total gallery
      lazy-loaded; no external network requests.
