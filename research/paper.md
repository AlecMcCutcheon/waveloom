# WaveLoom: recovering quality from multiple lossy copies of audio

**Public research paper / project synthesis**
Repository: <https://github.com/AlecMcCutcheon/waveloom> · Site: <https://alemccutcheon.github.io/waveloom/>
Date: 2026-12-28 · Snapshot base: public snapshot `ff93fec`, review and CLI pull requests #1–#8, the low-band sweep, the gain-matching fix, RuleNet, the codec-damage map, TVLocal-38, the 2026-12-28 diagnostics and the public site. All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review.

---

## Abstract {#abstract}

WaveLoom asks a narrow question with a practical goal: if several lossy copies of the same audio exist, can a reference-free algorithm combine them into something closer to the lossless master? The project began with simple waveform averaging and spectral blending, added alignment and metric checks, tuned a small rule for choosing low-band and high-band sources, tested that rule on a controlled 30-track matrix and six real platform songs, then tested reference-free blend selection, spectral null tests, ViSQOL, an external neural restoration model (UnCodec), a band-filtered hybrid, a full raw-AAC low-band cutoff sweep, and the frozen rule on an independent open-license set of 50 FLAC tracks (24 initial plus 26 expansion tracks from 22 new recording groups).

The strongest full-song result on the tested data is modest: the frozen simple rule blend beats the best single copy on both waveform SNR and tone error on all six real songs (mean +1.06 dB SNR and −0.15 dB EW-LSD versus the best single copy), at mean 20.295 dB SNR / 0.565 dB EW-LSD. That is six songs from one platform. Simple waveform averaging has higher mean SNR but worse tone error; a neural model did not beat the rule and is shelved; and blending all five copies was worse than blending the best pair. Late in the project, replacing the rule blend below 1000 Hz with the raw AAC copy gave +0.537 dB SNR and −0.0140 dB EW-LSD on the six real songs (median +0.440 / −0.0158, 5/6 winning both), with leave-one-song-out selection choosing 1000 Hz in every fold. That lead did not transfer: the predeclared 1000 Hz test lost on both metrics on 30 controlled tracks (ΔSNR −0.949 dB, ΔEW-LSD +0.0594 dB, 0/30 both wins) and failed on tone error on 50 independent open-license tracks in 29 recording groups (ΔEW-LSD +0.0392 dB, track CI +0.0120 to +0.0592, group CI +0.0052 to +0.0615, 6/50 both wins; mean ΔSNR was near zero at −0.134 dB, track CI −0.974 to +0.966, 8/50 SNR wins). On the same 50 open tracks, fixed profiles still chose MP3+Opus on 50/50: against the best member per metric, the rule won both metrics on 30/50 and lowered mean tone error at track level (ΔEW-LSD −0.0383 dB; track CI −0.0704 to −0.0010, recording-group CI −0.0784 to +0.0052 includes zero), while its mean SNR gain is not confirmed (ΔSNR −1.172 dB, track CI −2.858 to +0.211, group CI −3.404 to +0.365; median +0.445 dB). The AAC ffmpeg + Opus pair (same pairing as rule-v1, on 128k proxies) won both metrics on 41/50 (ΔSNR +0.508 dB, track CI −0.576 to +1.385, group CI −1.008 to +1.432; ΔEW-LSD −0.0502 dB, track CI −0.0772 to −0.0193, group CI −0.0807 to −0.0143), so its small tone gain holds under performer grouping while its SNR gain is mixed. The 26 new expansion tracks alone gave the pair 20/26 both wins (ΔEW-LSD −0.0553 dB; group CI includes zero). For practical use, yt-dlp 2026.12.12 lists native AAC fmt140 (~128k) and Opus fmt251 (~106–146k) streams; the frozen rule blends them with +1.060 dB SNR / −0.147 dB EW-LSD over the best single copy on the six real songs (21.7% less waveform error, 1.68% less tone error, 6/6 both), while one copy alone gives 0 dB / 0% gain. A gain-matching bug found during the low-band work is fixed and covered by a unit test. This paper presents the progression, the disagreements, the reviewer corrections and the tests that still need to run.

A larger-data RuleNet follow-up (115 extra public-domain Musopen clips; 290 training examples) raised combined held-out 128k clips to +1.332 dB SNR / −0.0266 dB EW-LSD (35/41 both) and cut real-song loss to −0.520 dB SNR / +0.0484 dB EW-LSD (0/6 both). A bounded rule-basis variant confirmed both metrics on controlled test (+0.303 dB / −0.0072 dB, 12/15 both) and was near-neutral on real songs (+0.036 dB / +0.0024 dB, 2/6 both; both CIs include zero). Neither beat the frozen rule on the real songs, so production stays unchanged. A multi-level control model (local 0.5 s band weights, a blend-mode gate, a trust gate and a reference-guided local fusion teacher; 750 examples) raised combined held-out clips to +1.214 dB SNR / −0.0296 dB EW-LSD (36/41 both; +0.721 / −0.0172 without three known outliers, 33/38 both) but stayed near-neutral on real songs (+0.001 dB / +0.0029 dB worse, 2/6 both; CIs include zero), so it is also not promoted. Post-hoc diagnostics showed the local weights caused the real-song tone harm: disabling them gave +0.075 dB SNR / −0.0014 dB EW-LSD on real songs (5/6 both; CIs include zero). The trust gate is learned, not a guaranteed safety clamp, and finer control resolution had only modest oracle headroom. A 259-extra-recording follow-up (115 Musopen + 144 netlabel tracks; 1,033 examples; residual bound ±0.25; six teacher candidates) raised held-out both-metric wins to 37/41 (34/38 without three outliers; +1.067 dB SNR / −0.0256 dB EW-LSD) with open validation 4/4, but real songs still lost tone (+0.016 dB / +0.0052 dB worse, 1/6 both); an audit later found its validation split was not fully group-clean (32 Kimiko Ishizaka clips leaked into extra training). A post-hoc 0.25× output shrink, chosen after seeing the real songs, gave +0.090 dB SNR / −0.0027 dB EW-LSD on real songs (5/6 both; both CIs exclude zero) and 40/41 both on held-out clips; it is exploratory and not promoted. A wider network (hidden 384; 69,735 parameters vs 31,431) improved validation (−17.112 vs −17.075) and held-out both-metric wins to 38/41 (35/38 without outliers; +1.055 dB SNR / −0.0260 dB EW-LSD), but full-model real songs still lost tone (+0.004 dB SNR / +0.0054 dB EW-LSD worse, 1/6 both); under the same post-hoc 0.25× shrink it gave 5/6 both on real songs (+0.079 / −0.0025 dB) and 40/41 held-out both. More capacity is not the main wall, and no model is promoted. After the audit fixed the split (25 validation entries from 19 groups; all 50 held-out extra clips excluded from training), a predeclared test of output shrink, encoder/platform augmentation and stronger regularization selected the clean baseline (no augmentation) at scale 1.0 on validation only; augmentation and stronger regularization had lower validation scores and more bad per-track regressions. On locked tests the selected candidate reached +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both; 32/38 without outliers) and still lost real-song tone (+0.051 dB SNR / +0.0035 dB EW-LSD worse, 1/6 both; EW-LSD CI includes zero), so no model is promoted.

TVLocal-38, a predeclared time-varying weighted model, passed validation and all locked U_direct mean thresholds but failed the automatic one-group tone failure margin and had a block-count bug in the locked test loop; it is not promoted (Section 3.17). Exploratory 2026-12-28 studies measured residual correlation, Mid/Side fusion, extra objective metrics and an external codec-damage check; none is a listening test or promotion evidence (Section 3.18). Eight agent review passes (R1–R8) audited the project; all are agent reviews, not human peer review (Section 6). Production stays on the frozen rule.

---

## 1. Goal and research question {#goal}

Given copies of one recording encoded by different lossy codecs or at different bitrates, can we estimate the original better than any single copy? The project tests two separate ideas:

1. **Blind combination:** combine copies without reading the lossless reference. This is the product direction.
2. **Measurement:** compare candidate outputs with the reference using full-band SNR and energy-weighted log-spectral distance (EW-LSD) up to 20 kHz.

The practical goal is to make a small Rust blender that takes copies and a versioned blend config, produces a WAV/FLAC, and has a plain average mode. The research goal is to understand when combining helps, when it hurts, and which codec differences make it possible.

The production baseline remains the **frozen simple rule blend**: spectral-weighted fusion of a low-bitrate AAC copy (fmt140) and an Opus copy (fmt251), with input order AAC then Opus. No model runs in the product.

---

## 2. Data and methods {#methods}

### 2.1 Datasets {#datasets}

| Dataset | Size | What it is | Main limitation |
|---|---:|---|---|
| Controlled matrix | 30 MUSDB18-HQ tracks, first 20 s | Direct encodes across AAC (ffmpeg/FDK), Opus, MP3, Vorbis at 64–160 kbps plus lossless FLAC anchors; 570 lossy rows and 300 anchor rows; locked 15 dev / 15 test split | Rule rows use leave-one-track-out family profiles, but this is still one 30-track corpus; short clips; academic/non-commercial source audio |
| Real songs | 6 valid songs (1 rejected) | Full-song YouTube copies, rule pair fmt140 AAC + fmt251 Opus, with FLAC references | Single platform/master, six songs, known edit/decode caveats |
| Synthetic sample | 1 track, 12 s | Project-generated chords/noise/drums with lossy copies | Very small; useful as a playable demo, not as population evidence |
| Open-license set | 50 FLAC tracks, first 20 s | Public-domain, CC0, CC BY and CC BY-SA music in 29 recording groups (24 initial + 26 expansion from 22 new groups): 10 orchestral, 8 band, 6 electronic, 5 chamber, 5 piano, 3 jazz, 3 vocal/pop, 2 ambient, 2 rock and 6 singleton genres; source URLs, license URLs, recording groups, batches and hashes in `research/open/open-corpus.json` | Audio not tracked; skewed sample (20/50 tracks from three groups; 24/29 groups have one track); 128k direct encodes are proxies, not platform copies |
| Musopen training clips | 115 tracks, first 60 s | Public-domain training-only clips for the larger RuleNet follow-up (collected from the Musopen Collection as FLAC); 30 tracks by Musopen Symphony/Musopen String Quartet excluded because those groups are in the held-out open corpus | Audio not tracked; mostly Classical; direct ffmpeg encodes are proxies, not platform copies |
| Null-test clips | 6 songs, 30 s from 30–60 s | Aligned residuals and dense spectrograms against FLAC | Spectral magnitude only; no listening responses |

Real songs: `9f0iRfOBb6A` (Solo Dolo (Nightmare)), `OrhLn2XjMa8` (Bully), `RJzS9DuzalA` (Kaancepts 2), `U0jcdVHbgcM` (American Kids), `V2uscv1zIds` (Water (feat. ZOHARA)), `Y9CSY2Yu94Q` (Emergence). `zbcwKVOpeKM` was rejected because its reference matched fmt251 at SNR 50.34 dB and EW-LSD 0.02 dB: the FLAC was likely derived from that stream.

Known song caveats:

- `RJzS9DuzalA` (Kaancepts 2): streams start about 2.34 s before the reference; the aligner uses the overlap. Full-song baseline lag is −112,114 samples at 48 kHz (−2335.7 ms).
- `OrhLn2XjMa8` (Bully): the reference FLAC has a decode error around 71.9 s. Null-test clips at 30–60 s avoid it; full-song metrics need a warning.
- `U0jcdVHbgcM`: several mixing variants, especially model air-band injection and simple average, hurt tone error here.

Open-license audio: `research/open/open-corpus.json` lists 50 FLAC tracks (19 CC BY 4.0, 15 public domain, 5 CC BY 3.0, 4 CC0, 6 CC BY-SA 4.0, 1 CC BY-SA 3.0) with creator, source URL, license, batch and SHA-256. The initial 24 tracks came from Musopen, Magenta Six, Kimiko Ishizaka and four Wikimedia Commons pieces; the expansion adds 16 Internet Archive netlabel tracks (electronic, ambient, rock, hip-hop, pop, jazz, piano), 4 Musopen String Quartet chamber pieces and 6 Wikimedia Commons pieces (Purcell/ESMUC, Claude Reid, Flopinot2012, Pteraxys and DuoLectar). The audio stays outside the repository; only the manifest and numeric results (`research/experiments/open-set-results.json`) are tracked.

The larger RuleNet follow-up adds 115 public-domain Musopen training clips (first 60 s of each source FLAC; 30 tracks from 12 folders by Musopen Symphony and Musopen String Quartet were excluded to keep held-out open-corpus groups out of training). Source URLs, clip hashes and exclusions are listed in `research/open/musopen-training-manifest.json`; the audio is local-only. The UnCodec repository, full history and author accounts contain no training-track archive, list or download link: only one example WAV, checkpoints and a script that expects a user-supplied lossless folder.

Snapshot note (2026-12-26): the public site lives in `docs/` and serves only these numbers, derived charts and rendered spectrograms. Follow-up work after the first public snapshot added the low-band sweep and gain-matching fix (Sections 3.9–3.10), the held-out low-band test (Section 3.11), the independent open-license test and `open-study` command (Section 3.12), the 50-track open-corpus expansion and the yt-dlp format/expectation check (Section 3.13), leave-one-track-out rule replay, track-clustered confidence intervals, additional peak/SNR fields, and report/CLI guards. The sanitized site data files are under `docs/data/`.

### 2.2 Metrics and alignment {#metrics}

- **SNR gain dB:** full-band waveform SNR after alignment and one overall least-squares gain. Higher is better.
- **EW-LSD ≤20 kHz:** energy-weighted log-spectral distance from 0–20 kHz after the same alignment/gain. Lower is better. **It does not score content above 20 kHz.**
- **Cutoff Hz:** highest frequency within 60 dB of the strongest spectral bin. It is a bandwidth check, not a quality score.
- **Per-band metrics:** nine bands from Sub <60 Hz through Air 20–24 kHz.
- **Alignment:** FFT cross-correlation on a high-energy probe (12 s, search up to ±8 s), then crop to overlap and gain-match. Known real lags: `9f0iRfOBb6A` −13, `OrhLn2XjMa8` 0, `RJzS9DuzalA` −112114, `U0jcdVHbgcM` +544, `V2uscv1zIds` 0, `Y9CSY2Yu94Q` +503 samples.
- **Gain matching in blends:** band-weighted blending matches every input to source 0 with one least-squares gain (`dsp::optimal_gain`) before mixing. A bug found by reviewer R3 skipped this step; it is fixed in `src/blend.rs` and covered by a unit test (Section 3.10).
- **Headroom and ≤20 kHz SNR (MB-06, added after review):** `snr_20k_db` (STFT SNR limited to 20 kHz), sample peak dBFS, 4x oversampled true-peak dBFS and share of samples above 0.99 are now recorded for every evaluated copy and fusion in `experiments/real/results.json`, the held-out low-band JSON and the controlled mix study. They describe the raw estimate before the production peak guard; `audio-reconstruct` scales peaks above 0.99 to 0.98 before writing. `snr_20k_db` uses the same 2048-bin f32 STFT as EW-LSD, so it shares that band limit and a numerical roundoff floor (about 35–40 dB when loud >20 kHz error content is present). Archived UnCodec/filtered study rows predate these fields and cannot be rerun here. The six-song low-band sweep outputs peak near 0.98 with zero samples above 0.99.

### 2.3 Evaluation caution {#caution}

A gain in SNR or EW-LSD is not proof of audible improvement. No listening responses have been collected. The controlled tracks are 20 s clips starting at 0 s; real null clips are 30 s from 30 s; full-song results use full length. Those windows are different and cannot be treated as interchangeable.

---

## 3. Progression of the work {#progression}

This section is the history of what changed and why, rather than a list of isolated results.

### 3.1 Raw copies and the first blends {#first-blends}

The starting point was raw lossy copies and two simple ideas: waveform average and spectral-weighted fusion. On the six full real songs the raw copies already showed the codec tradeoff:

| Copy / variant | Mean SNR dB | Mean EW-LSD ≤20k dB |
|---|---:|---:|
| Raw fmt140 AAC | 19.235 | 2.963 |
| Raw fmt251 Opus | 17.765 | 0.712 |
| Rule blend (fmt140 + fmt251) | **20.295** | **0.565** |

The raw AAC copy has higher waveform SNR on average than raw Opus on these six songs, while raw Opus has much lower tone error. This is the first evidence that the two codecs are doing different damage. It is also the reason the earliest rule assigned AAC to the low band and Opus to the high band.

The rule blend beat the best single copy on both metrics for 6/6 songs. Its mean edge over the best single copy was +1.06 dB SNR and −0.15 dB EW-LSD. Simple average was not uniformly better: it reached higher SNR but had worse tone error (for example, `U0jcdVHbgcM` went from raw Opus EW-LSD 1.016 to 1.339 under simple average, a −31.70% “recovery” relative to raw Opus).

### 3.2 Spectral blend versus simple average {#simple-average}

The project initially treated spectral-weighted blending as the better method because it targets tone error. The larger controlled matrix showed the tradeoff clearly. Across 750 set/track pairs:

- Spectral-weighted minus simple average SNR: **−0.31 dB** (track-clustered 95% CI [−0.35, −0.27]; row-level CI [−0.32, −0.29]); spectral wins 16/750, average wins 734/750.
- Spectral-weighted minus simple average EW-LSD: **−0.040 dB** (track-clustered 95% CI [−0.056, −0.026], negative is better; row-level CI [−0.044, −0.036]); spectral wins 713/750, average wins 37/750.

So simple average is a strong waveform baseline, while spectral fusion is better on tone error. Calling either one the winner depends on the target metric. Reviewer R2 flagged that the overall CI bootstrapped 750 correlated rows as independent while there are only 30 tracks (MB-03). The fix in `src/study.rs` adds a track-clustered percentile bootstrap (2000 resamples over the 30 tracks, so each track's 25 set rows move together). Overall and per-set JSON now contain `ci95_track_clustered` beside the row-level `ci95`; the report uses the clustered interval as primary. The direction is unchanged and the intervals widen by about 0.03 dB SNR and 0.013 dB EW-LSD. Per-set CIs remain descriptive.

The null-test residual run gave another view on 30 s clips. Relative to raw Opus, spectral blending was closer on mean absolute spectral error for 6/6 songs (+8.87% to +27.61% recovered) and on outside-±3 dB cell share for 6/6 (+14.46% to +39.45%). Simple average was closer on mean error for 5/6 (+18.55% to +27.79%), but worse on `RJzS9DuzalA` (−6.07%). Spectral had lower mean |Δ| on 4/6 songs; simple average had lower mean |Δ| on `U0jcdVHbgcM` and `Y9CSY2Yu94Q`.

### 3.3 Controlled matrix: codec differences are large and structured {#controlled-matrix}

The controlled matrix made the codec story quantitative. At matched nominal 128 kbps (actual file bitrates differ slightly):

| Variant | Actual kbps | SNR dB | EW-LSD ≤20k dB | Cutoff Hz |
|---|---:|---:|---:|---:|
| AAC ffmpeg native 128 | 131.6 | 21.20 | 0.91 | 17,105 |
| AAC FDK 128 | 129.5 | 25.64 | 1.22 | 15,489 |
| Opus 128 | 131.7 | 20.89 | 0.45 | 19,488 |
| MP3 128 | 128.0 | 22.97 | 1.01 | 16,373 |
| Vorbis 128 | 118.1 | 20.65 | 0.63 | 18,492 |

At 128 kbps, the spread between the best and worst codec mean was **4.98 dB SNR**, **0.77 dB EW-LSD ≤20k**, and **3,999 Hz cutoff**. AAC encoders differ strongly from each other: FDK has much better low-band SNR and lower cutoff; ffmpeg native has higher cutoff and worse tone error. Opus has the widest cutoff at 128 kbps and the lowest EW-LSD, but lower waveform SNR than FDK AAC in this matrix.

The band pattern explains why a blend can help. At 128 kbps:

- Sub (<60 Hz) and Bass (60–250 Hz) SNR: AAC FDK 33.80 / 35.90; MP3 29.61 / 32.29; AAC ffmpeg 26.11 / 28.57; Vorbis 23.81 / 29.63; Opus 20.52 / 26.37.
- Brilliance (10–16 kHz) SNR: Opus 10.33; AAC FDK 9.52; AAC ffmpeg 8.35; Vorbis 7.00; MP3 6.98.
- Air 16–20 kHz SNR: Vorbis 3.12; AAC ffmpeg 2.17; MP3 0.29; AAC FDK 0.00; Opus −0.55.

Raw AAC is strong in the low band and weak in the high band. Raw Opus is comparatively strong in the high band and weaker in the low band on this matrix. No single codec dominates every band or both metrics. This is the empirical basis for the mixing hypothesis and for the later raw-AAC-low-band idea.

### 3.4 Tuning the simple rule {#rule}

The active rule is deliberately small: choose the available copy with the best low-band SNR for the low role, and the copy with the best higher-band EW-LSD for the high role, then apply spectral-weighted fusion. The rule uses only the copies that are available; it does not invent a missing format.

Controlled rule results (20 s clips, 30 tracks):

| Set | Chosen pair | SNR dB | ΔSNR vs best | SNR wins | EW-LSD | ΔLSD vs best | LSD wins |
|---|---|---:|---:|---:|---:|---:|---:|
| rule_all_128 | mp3_128 + opus_128 | 25.92 | +1.13 | 25/30 | 0.27 | −0.10 | 30/30 |
| rule_aac_ff_opus_128 | aac_ff_128 + opus_128 | 25.20 | +1.76 | 30/30 | 0.30 | −0.08 | 30/30 |
| rule_aac_fdk_opus_128 | aac_fdk_128 + opus_128 | 26.89 | −0.84 | 9/30 | 0.24 | −0.12 | 28/30 |
| rule_no_opus | mp3_128 + vorbis_128 | 25.62 | +0.87 | 23/30 | 0.44 | −0.11 | 27/30 |
| rule_mp3_opus | mp3_128 + opus_128 | 25.92 | +1.13 | 25/30 | 0.27 | −0.10 | 30/30 |

The FDK row is important: when FDK AAC is available, the rule improves tone error on 28/30 tracks but loses waveform SNR on 21/30. The rule is a tradeoff, not a promise to win every metric. For MB-01, every rule row is now chosen with leave-one-track-out family profiles: the target track is excluded from matched-128 family statistics. Replaying `profiles::select_copies` reproduces all 150/150 stored rule rows across 30 folds; the low-band family order (mp3 > aac > vorbis > opus) and tone order (opus > vorbis > mp3 > aac) are identical in 30/30 folds (`rule_loto_audit` in `mix_study.json`; `audio-lab mix-study --from-rows` regenerates the summaries from tracked rows). Audio scoring never used family stats, so this removes direct selection leakage. A stronger internal check rebuilds matched-128 family stats from the 15 dev tracks only (285 entries, no test-track data): replaying the rule on the 15 locked test tracks reproduces 75/75 stored rule choices, with the same dev-only order (low band mp3 > aac > vorbis > opus; tone opus > vorbis > mp3 > aac). On the locked test split, `rule_all_128` (MP3 + Opus) has 25.98 dB SNR (Δ +1.10 dB vs best single, 13/15 SNR wins) and 0.270 dB EW-LSD (Δ −0.105 dB, 15/15 tone wins); the dev split has 25.86 dB / 0.276 dB. The split is internal to the same corpus and encoders. It does not make these 30 tracks a fresh corpus: family ordering was still developed on them, so external confirmation on new tracks remains open.

Other controlled mix sets showed that combining more codecs helps when the members are strong and carry different errors. For example, at 128 kbps:

- `all_five_128` (AAC ffmpeg + FDK + Opus + MP3 + Vorbis): mean 29.31 dB SNR, +1.58 dB vs best single, 26/30 SNR wins; EW-LSD 0.18, −0.18 dB, 29/30 wins.
- `triple_aacff_opus_mp3`: 27.15 dB SNR, +2.36 dB, 30/30 SNR wins; EW-LSD 0.24, −0.13 dB, 30/30.
- Weak-member sets can lose badly; mixing is not automatic. The same matrix also shows why absolute codec means are not directly comparable to the six real songs: the matrix uses direct encodes from clean references, not platform copies.

### 3.5 Real songs and the frozen rule {#real-songs}

Full-song real results (`experiments/real/results.json`) for the six valid songs:

| Song | Opus SNR | Opus EW-LSD | Rule SNR (Δ Opus) | Rule EW-LSD (recovered vs Opus) |
|---|---:|---:|---:|---:|
| `9f0iRfOBb6A` | 22.09 | 0.345 | 26.04 (+3.95) | 0.225 (+34.81%) |
| `OrhLn2XjMa8` | 16.38 | 0.809 | 19.48 (+3.10) | 0.561 (+30.59%) |
| `RJzS9DuzalA` | 17.64 | 1.011 | 18.39 (+0.75) | 0.954 (+5.69%) |
| `U0jcdVHbgcM` | 13.05 | 1.016 | 13.87 (+0.82) | 0.899 (+11.51%) |
| `V2uscv1zIds` | 20.26 | 0.416 | 23.94 (+3.68) | 0.281 (+32.36%) |
| `Y9CSY2Yu94Q` | 17.17 | 0.673 | 20.06 (+2.89) | 0.467 (+30.68%) |

Rule vs raw Opus: SNR +0.75 to +3.95 dB on 6/6; EW-LSD error reduced 5.69–34.81% on 6/6. The gains are real on these files, but this is six songs from one platform, and the Orh reference caveat applies.

**Headroom and ≤20 kHz SNR (MB-06).** Rerunning the real-song study with the new metric fields left every SNR and EW-LSD value unchanged and added peak, true-peak, clipped-share and `SNR ≤20 kHz` fields to every copy and fusion. Raw rule-blend outputs exceed 0 dBFS on 6/6 songs: sample peaks 0.76–2.92 dBFS, 4x true peaks 0.86–2.92 dBFS, and shares of samples above 0.99 from 0.005% to 0.287%. Production `audio-reconstruct` scales peaks above 0.99 to 0.98 before writing; because SNR and EW-LSD are computed after optimal gain matching, that scalar guard does not change the table above. `SNR ≤20 kHz` is 1.1–2.1 dB above full-band SNR. The full report flags `OrhLn2XjMa8` in the real tables and prints a per-song headroom/≤20 kHz table.

### 3.6 Reference-free selection (`refblend`) {#refblend}

`refblend` asked whether a selector could choose among 48–57 candidate blends per song without reading the FLAC reference. It used features from the copies (bitrate, cutoff, agreement, spectral fingerprints, leave-one-out blends), tuned 765 configs on the controlled dev split only, and evaluated on controlled test and six real songs. The study contains 66 dataset-song cases across **36 unique tracks** (30 controlled appear in both copy pools, plus 6 real).

| Set | Rule SNR / LSD | Selected SNR / LSD | Δ SNR / Δ LSD | Wins SNR/LSD/both |
|---|---:|---:|---:|---:|
| controlled128 test (n=15) | 25.982 / 0.269 | 29.622 / 0.201 | +3.639 / −0.068 | 15 / 14 / 14 |
| controlled_mixed test (n=15) | 25.268 / 0.296 | 25.490 / 0.282 | +0.222 / −0.014 | 15 / 15 / 15 |
| real, held out (n=6) | 20.986 / 0.465 | 21.017 / 0.460 | +0.032 / −0.005 | 4 / 4 / 3 |

The controlled gains were encouraging, but the real gains were tiny. Per-song real losses remained (`9f0iRfOBb6A` lost both metrics; `RJzS9DuzalA` lost tone; `Y9CSY2Yu94Q` lost SNR). Decision: keep the simple rule for real songs and keep `refblend` as a study tool. This was the first strong signal that complexity on 30 controlled clips did not transfer cleanly to real platform copies.

### 3.7 Null tests and perceptual estimates {#null-tests}

The null-test page made alignment and residuals visible without pretending to be a listening test. Identical-file control passed: lag 0, zero nonzero samples. Cross-correlations after alignment were positive (0.9757–0.9987), and both blends beat raw Opus on SNR for 6/6 clips (spectral mean +2.54 dB; simple average mean +2.84 dB; simple average higher on all six). Spectral residual plus >20 kHz limits are documented in Section 2.

ViSQOL was run as an external perceptual estimate, not a substitute for listening. On 15 controlled MP3+Opus test tracks: raw MP3 4.10, raw Opus 4.48, spectral 4.48, simple average 4.47; spectral minus average +0.02, spectral minus Opus +0.01. On four older real AAC+Opus songs: raw AAC 4.10, raw Opus 4.60, spectral 4.61, average 4.55; spectral minus average +0.05, spectral minus Opus +0.01. Differences are small. AudioSR and earlier neural tests were removed from the active pipeline (AudioSR lost to the codec input on ViSQOL and collapsed stereo to mono).

### 3.8 UnCodec: powerful on raw AAC tone, not a rule-beater (shelved) {#uncodec}

UnCodec is an external PyTorch restoration model with separate checkpoints for YouTube Opus 251 and AAC 140. It was tested on the six real songs with the blend frozen, seed 1234, RTX 3080, FP16, 4 s chunks with 50% overlap. Mean inference was 4.78 s per song. Baseline re-score matched `experiments/real/results.json` exactly.

| Variant | Mean SNR / LSD | Δ SNR / Δ LSD vs rule | Both wins |
|---|---:|---:|---:|
| Rule blend | 20.295 / 0.565 | 0 / 0 | — |
| UnCodec on raw fmt251 (Opus) | 18.068 / 0.722 | −2.228 / +0.158 | 0/6 |
| UnCodec on raw fmt140 (AAC) | 18.940 / 1.059 | −1.355 / +0.495 | 0/6 |
| Rule → UnCodec (Opus checkpoint) | 20.168 / 0.580 | −0.127 / +0.015 | 0/6 |
| Rule → UnCodec (AAC checkpoint) | 20.034 / 0.567 | −0.261 / +0.002 | 0/6 |
| Both model outputs → blend | 20.395 / 0.602 | +0.100 / +0.037 | 0/6 |
| Model Opus + raw AAC → blend | 20.444 / 0.578 | +0.149 / +0.013 | 4/6 |
| Raw Opus + model AAC → blend | 20.262 / 0.580 | −0.033 / +0.015 | 0/6 |

What the model did: on raw AAC it lowered mean tone error strongly (2.963 → 1.059 dB) but lowered SNR and stayed below the rule; on raw Opus it raised SNR by 0.302 dB (docs previously said 0.303), still below the rule. Running the model after blending did not help. The best variant (model Opus + raw AAC blend) beat the rule on both metrics for 4/6 songs but lost on `RJzS9DuzalA` and `U0jcdVHbgcM`.

The model added content above 20 kHz (raised cutoff to roughly 19.94–21.63 kHz versus 19.5 kHz for the rule; up to 24 kHz on some outputs). EW-LSD ≤20 kHz ignores that band, while full-band SNR can move without tone change. There was one seed only.

**Status: shelved / archived evidence.** The repo preserves the result JSON (`experiments/studies/uncodec.json`), but no model code, checkpoints, or runtime are in the product. The numbers are traceable and reviewable, not regenerable offline from this repo.

### 3.9 Filtered band hybrid and the raw-AAC-low discovery {#filtered-hybrid}

The next attempt started from the rule blend and mixed in model or raw-copy pieces only in selected bands (16–20 kHz “air”, and/or low band <500–1000 Hz):

| Variant | Mean SNR / LSD | Δ SNR / Δ LSD vs rule | Both wins |
|---|---:|---:|---:|
| Rule blend | 20.295 / 0.565 | 0 / 0 | — |
| Model Opus in 16–20 kHz only | 20.333 / 0.577 | +0.037 / +0.012 | 4/6 |
| Model AAC <500 Hz | 20.563 / 0.575 | +0.268 / +0.010 | 1/6 |
| Model AAC <500 Hz + model Opus air | 20.603 / 0.586 | +0.307 / +0.022 | 1/6 |
| Raw AAC <500 Hz | 20.765 / 0.552 | +0.470 / −0.013 | 5/6 |
| Raw AAC <1000 Hz | 20.836 / 0.550 | +0.541 / −0.014 | 5/6 |
| Raw AAC <1000 Hz + model Opus air | 20.877 / 0.562 | +0.582 / −0.002 | 4/6 |

The important turn is what did **not** help. Filtered model output alone did not beat the rule on both mean metrics. The model’s AAC output made the low band slightly worse; the model was only mildly useful as a 16–20 kHz air-band add-on, and that add-on hurt tone error on `U0jcdVHbgcM` (+0.060 dB in the rawlow1000_air row). The large gain came from using the **raw AAC copy** in the low band, where the rule blend had been diluting it with Opus. In the archived filtered study, raw AAC below 500 Hz gave +0.470 dB SNR and −0.013 dB EW-LSD (5/6 both wins); below 1000 Hz gave +0.541 / −0.014 (5/6). Adding model Opus air raised SNR slightly but reduced the tone gain because of U0.

At this point only selected variants (500 and 1000 Hz) were archived, so reviewer R2 (MB-02) asked for the full cutoff grid, every variant, leave-one-song-out selection and a gain-matched pipeline. Section 3.10 reports that sweep. Reviewer R1 confirmed the arithmetic of all seven rows matches the file.

### 3.10 Raw AAC low-band cutoff sweep and gain-matching fix {#low-band}

`research/experiments/low-band-results.json` holds the full sweep (12 variants × 6 songs), the leave-one-song-out selection and the findings; `research/reviews/low-band-experiments.md` documents the method. Each variant starts from the frozen rule blend, replaces its output below a cutoff with the raw fmt140 AAC copy (aligned and gain-matched to the baseline), keeps a 60 Hz crossover and keeps the rule blend above the cutoff. Partial weights of 25% and 50% raw AAC at 500 Hz test whether full replacement is needed. Scoring uses the same full-song evaluator as the real results, plus peak and share of samples above 0.99.

| Variant | Mean SNR dB | Mean EW-LSD ≤20k dB | Δ SNR | Δ EW-LSD | Median Δ SNR | Median Δ EW-LSD | Both wins |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rule blend (baseline) | 20.295 | 0.565 | 0 | 0 | 0 | 0 | — |
| Raw AAC below 100 Hz | 20.545 | 0.560 | +0.250 | −0.0050 | +0.207 | −0.0053 | 5/6 |
| Raw AAC below 150 Hz | 20.596 | 0.558 | +0.300 | −0.0068 | +0.257 | −0.0073 | 5/6 |
| Raw AAC below 250 Hz | 20.661 | 0.555 | +0.366 | −0.0093 | +0.318 | −0.0097 | 5/6 |
| Raw AAC below 350 Hz | 20.709 | 0.553 | +0.414 | −0.0110 | +0.361 | −0.0115 | 5/6 |
| Raw AAC below 500 Hz | 20.764 | 0.552 | +0.469 | −0.0128 | +0.396 | −0.0138 | 5/6 |
| Raw AAC below 750 Hz | 20.821 | 0.550 | +0.525 | −0.0142 | +0.435 | −0.0164 | 5/6 |
| **Raw AAC below 1000 Hz** | **20.832** | **0.550** | **+0.537** | **−0.0140** | **+0.440** | **−0.0158** | **5/6** |
| Raw AAC below 1500 Hz | 20.735 | 0.557 | +0.439 | −0.0073 | +0.275 | −0.0099 | 4/6 |
| Raw AAC below 2000 Hz | 20.533 | 0.572 | +0.237 | +0.0071 | +0.052 | +0.0018 | 2/6 |
| Raw AAC below 500 Hz, 25% weight | 20.534 | 0.557 | +0.239 | −0.0071 | +0.195 | −0.0080 | 5/6 |
| Raw AAC below 500 Hz, 50% weight | 20.701 | 0.553 | +0.406 | −0.0116 | +0.330 | −0.0131 | 5/6 |

The shape is clear. Every cutoff from 100 to 1500 Hz improves both mean metrics; 2000 Hz loses mean tone quality (+0.0071 dB) and only 2/6 songs win both. The peak mean SNR is near 1000 Hz (+0.537 dB, −0.0140 dB EW-LSD). Partial weights at 500 Hz are monotonic: 25% gives +0.239 / −0.0071, 50% gives +0.406 / −0.0116, and 100% gives +0.469 / −0.0128, so the gain comes from giving the raw AAC copy full control of the low band rather than a small nudge.

The gain is not uniform across songs:

| Song | Δ SNR (dB) | Δ EW-LSD (dB) | Both metrics? |
|---|---:|---:|---|
| `9f0iRfOBb6A` | +1.279 | −0.0164 | yes |
| `OrhLn2XjMa8` | +0.478 | −0.0223 | yes |
| `RJzS9DuzalA` | −0.274 | −0.0004 | no |
| `U0jcdVHbgcM` | +0.136 | −0.0121 | yes |
| `V2uscv1zIds` | +1.201 | −0.0179 | yes |
| `Y9CSY2Yu94Q` | +0.401 | −0.0152 | yes |

`9f0iRfOBb6A` and `V2uscv1zIds` gain most. `RJzS9DuzalA` loses SNR at every cutoff (about −0.27 to −0.32 dB) while its EW-LSD is roughly flat or slightly better, so a per-song gate or quality predictor would be needed before using this broadly. All outputs keep the baseline lag per song, peak near 0.98 through the production peak guard, and have zero samples above 0.99.

**Leave-one-song-out selection.** For each held-out song, the cutoff (100–2000 Hz, partial weights excluded) with the best mean SNR delta on the other five songs, subject to mean EW-LSD delta ≤ 0, was selected. The selector picks **1000 Hz in every fold**. Held-out mean delta is **+0.537 dB SNR / −0.0140 dB EW-LSD** with 5/6 songs winning both; `RJzS9DuzalA` is again the only loser. This checks cutoff stability within the same six songs; it is not an independent dataset.

**The gain bug.** The band-weighted production pipeline did not gain-normalize inputs. Mixing the baseline directly with the raw AAC copy produced a much worse result on `9f0iRfOBb6A`: SNR 23.752 dB / EW-LSD 0.477 dB versus the 26.039 / 0.225 baseline. Pre-scaling the raw AAC copy to the baseline with one least-squares gain fixed it (27.108 / 0.211). The sweep above uses that gain-match workaround. After the review, `src/blend.rs` was changed to apply `dsp::optimal_gain` to every input against source 0 before band-weighted mixing, and a unit test now covers the case. `presets/rule-v1.json` is unchanged (whole-file spectral-weighted fusion). Archived filtered rows (Section 3.9) predate the sweep and agree with it within 0.01 dB for raw AAC below 1000 Hz (20.836 vs 20.832 dB SNR).

**Initial decision: do not auto-promote.** The six-song sweep made the low-band branch worth a predeclared held-out test, but cutoffs were tuned on the same six single-platform songs, there was no listening evidence, and one song lost SNR at every cutoff. Model air add-ons and the 2000 Hz upper end stayed out. Section 3.11 reports that held-out test: it failed.

### 3.11 Held-out low-band test: the six-song gain did not transfer {#low-band-heldout}

`audio-lab lowband-heldout` tests the predeclared cutoff from Section 3.10 on the locked 15 dev / 15 test split of the 30 controlled tracks (MUSDB18-CC30, first 20 s, non-commercial research subset). The baseline is `presets/rule-v1.json` on `aac_ff_128` + `opus_128`; it matches the mix-study `rule_aac_ff_opus_128` set exactly (25.201 dB SNR / 0.297 dB EW-LSD). Each variant starts from that rule blend, aligns the raw `aac_ff_128` copy to it, and uses band-weighted fusion (60 Hz crossover): raw AAC below the cutoff, the rule above it. Both inputs are gain-matched before band fusion. The full results, per-track rows and headroom fields are in `research/experiments/lowband-heldout-results.json`. Confidence intervals are track-clustered bootstraps (2000 resamples); each track contributes one pair per cutoff.

| Cutoff | ΔSNR dB | 95% CI | ΔEW-LSD dB | 95% CI | SNR wins | LSD wins | Both wins | Test ΔSNR dB | Test both |
|---|---:|---|---:|---|---:|---:|---:|---:|---:|
| 250 Hz | −0.004 | [−0.155, +0.147] | +0.0155 | [+0.0107, +0.0208] | 14/30 | 1/30 | 1/30 | −0.129 | 0/15 |
| 500 Hz | −0.420 | [−0.654, −0.191] | +0.0345 | [+0.0265, +0.0432] | 8/30 | 0/30 | 0/30 | −0.503 | 0/15 |
| 750 Hz | −0.780 | [−1.087, −0.487] | +0.0501 | [+0.0401, +0.0613] | 7/30 | 0/30 | 0/30 | −0.821 | 0/15 |
| **1000 Hz (predeclared)** | **−0.949** | **[−1.259, −0.655]** | **+0.0594** | **[+0.0483, +0.0724]** | **4/30** | **0/30** | **0/30** | **−1.011** | **0/15** |
| 1500 Hz | −1.176 | [−1.481, −0.876] | +0.0729 | [+0.0594, +0.0877] | 3/30 | 0/30 | 0/30 | −1.240 | 0/15 |
| 2000 Hz | −1.358 | [−1.670, −1.053] | +0.0843 | [+0.0688, +0.1015] | 3/30 | 0/30 | 0/30 | −1.427 | 0/15 |

At the predeclared 1000 Hz cutoff, the raw-AAC low band was worse than the frozen rule on both metrics: ΔSNR −0.949 dB (CI [−1.259, −0.655]), ΔEW-LSD +0.0594 dB (CI [0.0483, 0.0724]), SNR wins 4/30, EW-LSD wins 0/30, both-metric wins 0/30. The test split was slightly worse than dev (test ΔSNR −1.011 dB, both 0/15; dev ΔSNR −0.887 dB). Every cutoff from 250 to 2000 Hz made tone error worse (LSD wins 0–1/30) and every cutoff above 250 Hz made SNR worse; at 250 Hz SNR was near neutral (−0.004 dB, CI crosses zero) but EW-LSD still worsened (+0.0155 dB, CI [0.0107, 0.0208]). The direction agrees across dev and test splits for both metrics at every cutoff. Raw outputs on these clips stayed below full scale (max true peak −0.24 dBFS, zero samples above 0.99). **Decision:** the low-band branch is not promoted; the frozen rule stays in production. This is a negative transfer result: a cutoff tuned on six full real songs did not help on 30 other clips from a different dataset. Section 3.12 repeats the test on independent open-license audio and reaches the same conclusion.

### 3.12 Independent open-license test (50 tracks): mixed SNR, group-confirmed AAC + Opus tone gain, low-band tone failure {#open-set}

`audio-lab open-study` tests the frozen rule idea on 50 FLAC tracks with public-domain, CC0, CC BY or CC BY-SA licenses, in two batches: the initial predeclared 24-track set and a 26-track expansion from 22 new recording groups, added on 2026-12-26. Evidence: 12 public-domain Musopen orchestral and chamber recordings (Musopen Symphony 8, Musopen String Quartet 4), 8 CC BY 4.0 Magenta Six band tracks, 4 Bach piano tracks by Kimiko Ishizaka (3 CC0, 1 public domain), 16 Internet Archive netlabel tracks (CC0 / CC BY 3.0 / CC BY 4.0; electronic, ambient, rock, hip-hop, pop, jazz, experimental, piano), and 14 Wikimedia Commons pieces (CC0 / public domain / CC BY / CC BY-SA; including Purcell/ESMUC, Claude Reid, Flopinot2012, Pteraxys and DuoLectar). The tracked manifest `research/open/open-corpus.json` records creator, source URL, license, batch, size, duration and SHA-256 for each file; every file was downloaded to a temporary folder outside the repo, verified against the manifest, and is not committed. The tool deletes the temporary 20 s clips after scoring. Each track is analyzed on its first 20 s. The 50 tracks form 29 recording groups: Musopen Symphony (8), Magenta Six (8), Kimiko Ishizaka (4), Musopen String Quartet (4), ESMUC Purcell Fairy Queen (2) and 24 singleton groups. The group label is stored in the manifest and used for the group-clustered bootstrap; results are reported for the combined set and separately for the initial and expansion batches.

Protocol: five matched 128k direct encodes per clip — AAC ffmpeg, AAC FDK, Opus, MP3 and Vorbis — from the FLAC reference. Fixed profiles from the tracked 30-track matrix (`experiments/profiles/profiles.json`) select the copy pair without using open-set data; audio files are SHA-256 verified against the manifest, while the profile and rule-preset hashes are recorded in the result (not pinned). Tables report spectral-weighted results; waveform-average results are also stored. Every delta is against the best member per metric (highest SNR and lowest EW-LSD among the chosen copies, possibly different copies); both-win counts compare against both copies. Confidence intervals are percentile bootstraps (2000 resamples), clustered by track and, separately, by recording group; group clusters keep every track in a selected group so the 20/50 tracks from three groups are not treated as independent. The checks are in `src/open_study.rs`; results, per-track rows, combined and per-batch aggregates are in `research/experiments/open-set-results.json`.

| Rule set (spectral-weighted) | Chosen copies | Mean SNR dB | ΔSNR vs best [95% CI] | SNR wins | Mean EW-LSD dB | ΔEW-LSD vs best [95% CI] | LSD wins | Both wins |
|---|---|---:|---|---:|---:|---|---:|---:|
| `rule_all_128` | MP3+Opus, 50/50 | 27.657 | −1.172 [−2.858, +0.211] | 31/50 | 0.2468 | −0.0383 [−0.0704, −0.0010] | 35/50 | 30/50 |
| `rule_aac_ff_opus_128` | AAC ffmpeg+Opus, 50/50 | 26.955 | +0.508 [−0.576, +1.385] | 41/50 | 0.2678 | −0.0502 [−0.0772, −0.0193] | 44/50 | 41/50 |
| `rule_aac_fdk_opus_128` | AAC FDK+Opus, 50/50 | 28.739 | −3.307 [−4.971, −1.954] | 8/50 | 0.2222 | −0.0371 [−0.0713, +0.0011] | 30/50 | 8/50 |
| `rule_no_opus` | MP3+Vorbis, 50/50 | 28.794 | −0.097 [−1.133, +0.795] | 33/50 | 0.3006 | −0.0495 [−0.0710, −0.0296] | 32/50 | 31/50 |

Mean single copies on these 50 clips: SNR / EW-LSD = 25.707 / 0.6465 dB (AAC ffmpeg), 32.022 / 0.7431 dB (AAC FDK), 23.860 / 0.4406 dB (Opus), 28.591 / 0.6951 dB (MP3), 25.315 / 0.4197 dB (Vorbis). By mean tone error, Vorbis is narrowly lowest on the open set (0.4197 dB) ahead of Opus (0.4406 dB); these means are outlier-sensitive, and a few sparse tracks with very low raw Opus SNR pull down the mean waveform value for Opus (32.022 vs 23.860 dB between FDK AAC and Opus).

Cluster sensitivity for the three main estimates (95% CI):

| Estimate | ΔSNR track CI | ΔSNR group CI | ΔEW-LSD track CI | ΔEW-LSD group CI |
|---|---|---|---|---|
| `rule_all_128` (MP3+Opus) | [−2.858, +0.211] | [−3.404, +0.365] | [−0.0704, −0.0010] | [−0.0784, +0.0052] |
| `rule_aac_ff_opus_128` (AAC ffmpeg+Opus) | [−0.576, +1.385] | [−1.008, +1.432] | [−0.0772, −0.0193] | [−0.0807, −0.0143] |
| Raw AAC below 1000 Hz vs AAC+Opus rule | [−0.974, +0.966] | [−1.015, +1.346] | [+0.0120, +0.0592] | [+0.0052, +0.0615] |

**Rule result is mixed; the AAC + Opus tone gain holds at group level.** Fixed profiles chose MP3+Opus on all 50 tracks. Against the best member per metric, the rule won both metrics on 30/50 and lowered mean EW-LSD by 0.038 dB; the track-level CI excludes zero, but the 29-group CI [−0.078, +0.005] includes zero, so this tone gain is suggestive, not robust. Mean ΔSNR was −1.172 dB (both CIs include zero; median +0.445 dB): the rule's mean SNR gain is not confirmed. The mean is pulled down by one initial dobro track (Red Wing; MP3 44.83 dB vs blend 35.19 dB, ΔSNR −9.64 dB) and three expansion tracks where the Opus copy is much weaker than the best copy: Circulatory System (Opus 5.17 dB, ΔSNR −24.12 dB), Yukiga Futte Uresii (Opus 24.09 dB vs MP3 52.32 dB, ΔSNR −22.53 dB) and Lezet (Opus 31.45 dB vs MP3 54.89 dB, ΔSNR −18.12 dB). Median track SNR still improved. The AAC ffmpeg + Opus pair (same codec pairing as `rule-v1`, on matched 128k direct-encode proxies) won both metrics on 41/50; ΔEW-LSD −0.0502 dB (track CI [−0.0772, −0.0193], group CI [−0.0807, −0.0143], so the tone gain is confirmed under group clustering) and ΔSNR +0.508 dB (track CI [−0.576, +1.385]; group CI [−1.008, +1.432], mixed; median +1.582 dB). FDK+Opus lost SNR badly (−3.307 dB, 8/50 both wins) because the FDK single copy is strong on average; MP3+Vorbis lowered mean tone error (ΔEW-LSD −0.0495 dB, group CI excludes zero) but won both on only 31/50 and had near-zero mean SNR change. The controlled-data family ordering did not fully transfer, even though the AAC+Opus pairing did well.

**Batch split.** The initial 24 tracks were predeclared for the first open test and their results are unchanged; the 26-track expansion was added on 2026-12-26. The expansion has lower average single-copy SNR and more sparse tracks, so its rule SNR mean is worse, while the median track still gains and its AAC+Opus tone mean is similar:

| Batch | Tracks / groups | MP3+Opus both | Rule ΔSNR | Rule ΔLSD (group CI) | AAC+Opus both | Pair ΔSNR | Pair ΔLSD (group CI) | Low-band 1000 both | Low-band ΔSNR | Low-band ΔLSD |
|---|---:|---:|---:|---|---:|---:|---|---:|---:|---:|
| Initial | 24 / 7 | 15/24 | −0.215 | −0.0329 [−0.0738, +0.0049] | 21/24 | +1.242 | −0.0447 [−0.0556, −0.0244] | 2/24 | −1.208 | +0.0568 |
| Expansion | 26 / 22 | 15/26 | −2.055 | −0.0432 [−0.1014, +0.0295] | 20/26 | −0.169 | −0.0553 [−0.1063, +0.0079] | 4/26 | +0.858 | +0.0230 |
| Combined | 50 / 29 | 30/50 | −1.172 | −0.0383 [−0.0784, +0.0052] | 41/50 | +0.508 | −0.0502 [−0.0807, −0.0143] | 6/50 | −0.134 | +0.0392 |

| Raw AAC cutoff (vs AAC ffmpeg + Opus rule baseline, SNR 26.955 / EW-LSD 0.2678 dB) | ΔSNR dB [95% CI] | SNR wins | ΔEW-LSD dB [95% CI] | LSD wins | Both wins |
|---|---:|---:|---:|---:|---:|
| 250 Hz | +0.540 [+0.005, +1.269] | 22/50 | +0.0061 [−0.0140, +0.0194] | 11/50 | 11/50 |
| 500 Hz | +0.210 [−0.464, +1.060] | 16/50 | +0.0217 [−0.0018, +0.0379] | 9/50 | 9/50 |
| 750 Hz | −0.004 [−0.821, +1.050] | 8/50 | +0.0325 [+0.0063, +0.0510] | 7/50 | 7/50 |
| **1000 Hz (predeclared)** | **−0.134 [−0.974, +0.966]** | **8/50** | **+0.0392 [+0.0120, +0.0592]** | **6/50** | **6/50** |
| 1500 Hz | −0.294 [−1.154, +0.832] | 8/50 | +0.0488 [+0.0197, +0.0710] | 4/50 | 4/50 |
| 2000 Hz | −0.420 [−1.294, +0.704] | 8/50 | +0.0564 [+0.0261, +0.0804] | 4/50 | 4/50 |

**Low band failed on tone error.** At the predeclared 1000 Hz cutoff, raw AAC below the cutoff had near-zero mean SNR change against the AAC ffmpeg + Opus rule (ΔSNR −0.134 dB, track CI [−0.974, +0.966], group CI [−1.015, +1.346]; 8/50 SNR wins) and worse mean tone error (ΔEW-LSD +0.0392 dB, track CI [+0.0120, +0.0592], group CI [+0.0052, +0.0615]; 6/50 LSD wins; 6/50 both-metric wins). The tone loss holds under recording-group clustering; mean SNR change does not. Cutoffs from 750 Hz up made mean tone error worse with track CIs excluding zero; 250 Hz raised mean SNR (+0.540 dB, track CI [+0.005, +1.269], 22/50 wins) but its group CI includes zero and its tone change (+0.0061 dB) had CIs including zero. The 26-track expansion alone was slightly positive on SNR (+0.858 dB, CIs include zero) and tone (+0.023 dB, CIs include zero); the initial 24-track tone loss drives the combined tone result. Raw low-band outputs reached 3.45 dBFS true peak across cutoffs (the production peak guard applies to product output). **Decision:** the low-band candidate stays out of production.

**Category breakdown (rule_all_128 vs low-band 1000 Hz):** orchestral 10/10 both wins for the rule (mean ΔSNR +1.46 dB, ΔEW-LSD −0.078 dB); electronic 4/6 (+1.09, −0.127); band 5/8 (−0.31, −0.007); rock 2/2 (+1.80, −0.129); vocal/pop 2/3 (+0.77, −0.138); jazz 2/3 (−7.50, +0.167); ambient 1/2; chamber 2/5; piano 0/5 (ΔSNR −6.00, pulled down by extreme tracks); hip-hop 1/1; vocal 1/1; folk, dobro/folk, experimental and guitar/classical 0/1 each. The corpus is skewed: orchestral and band tracks are the largest blocks, and most genre cells have 1–5 tracks.

**Corpus sensitivity and limits.** The expansion was prelisted as 26 tracks from 22 new groups; all 50 tracks and both batches are reported. Initial 24 results reproduce the earlier run exactly. Adding the expansion moved mean rule ΔSNR from −0.215 to −1.172 dB (three tracks where the Opus copy is much weaker than the best copy) and left median ΔSNR positive (+0.445 dB combined). The 50-track set is still skewed (20/50 tracks from three groups; 24/29 groups have one track), uses 128k direct-encode proxies rather than platform streams, and has no listening data. Recording-group CIs and batch rows are the right guide, not the track-level intervals alone.

### 3.13 What to expect from yt-dlp downloads {#yt-dlp}

Practical use starts with copies from a downloader. Live format checks with yt-dlp 2026.12.12 and node v22.14.0 (pass `--js-runtimes node` if YouTube extraction fails or lists few formats) on two public videos (`jNQXAC9IVRw`, `aqz-KE-bpKQ`), plus format metadata stored for the six real songs, give the audio-only rows recorded in `research/experiments/yt-dlp-formats.json`. Availability and bitrate vary by upload; run `yt-dlp -F URL` first. `yt-dlp -F` lists format 139 as `mp4a.40.5` with `asr_hz` 22000; ffprobe reports HE-AAC decoded at 44.1 kHz, so this table calls it HE-AAC, not AAC-LC. File bitrates and declared approximate bitrates are stored separately in the JSON.

| Native yt-dlp rows | Container / codec | Typical bitrate | Use |
|---|---|---|---|
| `140` | M4A, AAC-LC 44.1 kHz stereo | ~128 kbps file (129–130 declared) | First choice; low-band source in `rule-v1` |
| `251` | WebM, Opus 48 kHz stereo | 106–146 kbps (127–146 in the six real songs) | Second choice; high-band source in `rule-v1` |
| `139` | M4A, HE-AAC with SBR, 22.05 kHz core / 44.1 kHz decoded, stereo | ~48 kbps file (~49 declared) | Fallback only; weaker, lower bandwidth; not AAC-LC |
| `249`, `250` | WebM, Opus 48 kHz stereo | 47–57 / 60–75 kbps | Lower-bitrate Opus copies; same codec family as 251 |
| `139-drc` to `251-drc` | M4A / WebM | same as base | DRC copies; dynamics changed; untested, avoid |
| `256`, `258`, `380`, `328` | M4A, HE-AAC / AAC-LC / AC-3 / E-AC-3 6-channel | ~195–388 kbps | Extra 6-channel rows on some videos; outside the stereo test setup |
| `18` | MP4, AAC-LC with video | ~44 kbps audio | Low-bitrate muxed video; avoid for blending |

The paired native streams used by the frozen rule are 140 (AAC) and 251 (Opus). Run `yt-dlp -f 140 -o song.fmt140.m4a URL`, `yt-dlp -f 251 -o song.fmt251.webm URL`, then `audio-reconstruct blend --config presets/rule-v1.json song.fmt140.m4a song.fmt251.webm --out song.rule.wav`. `audio-reconstruct ingest` automates the download and report. yt-dlp can also run `-x`/`--audio-format` through ffmpeg, but that transcodes one stream, adds another lossy step and does not create an independent second encode; two native copies are required. Only download audio you have the right to use and follow the platform's terms.

Raw copies vs the frozen rule on the six real songs (full song), and blend gains in dB and percent:

| Copy / situation | SNR dB | EW-LSD dB | Waveform error vs rule | Tone error vs rule |
|---|---:|---:|---:|---:|
| Raw 140 AAC | 19.235 | 2.963 | 27.6% more | 31.8% more |
| Raw 251 Opus | 17.765 | 0.712 | 79.1% more | 1.7% more |
| Frozen rule (140 + 251) | 20.295 | 0.565 | baseline | baseline |
| One copy only (no second copy) | 0.0 change | 0.000 change | 0 dB / 0% gain | 0 dB / 0% gain |
| Frozen rule vs best copy, six real songs | +1.060 | −0.147 | 21.7% less | 1.68% less (6/6 both) |
| AAC + Opus 128k pair vs best member, 30 controlled | +1.756 | −0.080 | 33.3% less | 0.92% less (30/30 both) |
| AAC + Opus 128k pair vs best member, 50 open-license | +0.508 | −0.0502 | 11.0% less | 0.58% less (41/50 both) |

Percent changes convert mean dB differences (waveform: 1 − 10^(ΔSNR/10); tone: 1 − 10^(ΔEW-LSD/20)); they are not averages of per-track percentages. On the open set, the tone gain is group-confirmed while the waveform gain is mixed. Batch split for the AAC + Opus pair: initial 24 tracks won 21/24 (24.9% less waveform error, 0.51% less tone error); expansion 26 tracks won 20/26 (4.0% more mean waveform error, 0.63% less tone error; mean ΔSNR −0.17 dB, group CI includes zero). Expectations are small and come from six real songs, 30 controlled tracks and 128k proxies; no blind listening result exists.

### 3.14 Trained RuleNet model: rule-set prediction with metric feedback {#rulenet}

A follow-up trained a small PyTorch model, RuleNet, that takes only features from the two copies and outputs 32 frequency-band AAC/Opus log-weight ratios for spectral-weighted fusion. The output never generates samples: every output STFT bin is a weighted combination of the two input copies, and inference uses no reference or track ID. The 247 copy-only features cover per-band energy ratios, coherence, phase agreement, time variation, clipping, stereo width and bandwidth. Training used a differentiable loss of `-SNR_dB + 25 * LSD_dB` (an SNR-only ablation used `alpha = 0`). Training data were 10 controlled-dev tracks at four AAC/Opus bitrate pairs plus 20 open-initial tracks; 5 other controlled-dev and 4 open-initial tracks were validation only. Controlled test 15, open expansion 26 and the six full real songs were never used for training or selection.

On held-out 128k clips the joint model improved both metrics: controlled test ΔSNR +0.392 dB (track CI [+0.162, +0.629]), ΔEW-LSD −0.0080 dB (CI [−0.0143, −0.0023]), 12/15 both wins; open expansion ΔSNR +1.646 dB (CI [+0.654, +3.154]), ΔEW-LSD −0.0337 dB (CI [−0.0806, −0.0055]), 22/26 both wins. The open-expansion mean is outlier-driven (three tracks where the Opus copy is much weaker than the best copy; median ΔSNR +0.632 dB, median ΔEW-LSD −0.0120 dB). On the six full real platform songs the model failed on both metrics on every song: ΔSNR −0.954 dB (CI [−1.333, −0.565]), ΔEW-LSD +0.0618 dB (CI [+0.0334, +0.0943], worse), 0/6 both wins. The SNR-only model was close on clips and also failed real songs (ΔSNR −0.709 dB, ΔEW-LSD +0.0520 dB, 0/6 both wins). Post-hoc chunk-averaging, first-20 s prediction, clipping or shrinking the predicted log-ratios did not fix the real-song failure. The likely cause is a domain gap: training on direct 128k encodes and controlled bitrate pairs does not transfer to platform copies. Production stays on the frozen rule. Code and report: `research/models/rulenet/`, `research/experiments/rulenet.md`; results: `research/experiments/rulenet-results.json`.


### 3.15 Scaling RuleNet: more lossless data and alternative rule models {#rulenet-large}

The first RuleNet run trained on 30 tracks. The follow-up adds 115 public-domain Musopen clips (first 60 s; 163 training tracks and 290 training examples in total) and keeps controlled test 15, open expansion 26, open validation 4 and the six real songs out of fitting and selection. Each example uses a 20 s feature context and a random 6 s loss crop per epoch; features get Gaussian noise (std 0.03); the loss is still `-SNR_dB + 25 * LSD_dB`. Three designs were trained: RuleNet-Large (MLP 247-192-192-32), RuleNet-Basis (a low-capacity softmax mixture of 10 smooth band curves and their negatives, bounded at ±1.5) and RuleNet-Conv (1D convolution across the 32 frequency bands). All keep the no-generation safety rule: output STFT bins are bounded combinations of the two input copies.

| Model | Set | n | ΔSNR dB [95% track CI] | ΔLSD dB [95% track CI] | Both wins |
|---|---|---:|---|---|---:|
| RuleNet-Large | Controlled test | 15 | +0.422 [+0.170, +0.664] | −0.0059 [−0.0140, +0.0038] | 12/15 |
| RuleNet-Large | Open expansion | 26 | +1.856 [+0.789, +3.356] | −0.0385 [−0.0840, −0.0138] | 23/26 |
| RuleNet-Large | Combined held-out clips | 41 | +1.332 [+0.632, +2.301] | −0.0266 [−0.0533, −0.0098] | 35/41 |
| RuleNet-Large | **Real full songs** | 6 | **−0.520 [−0.901, −0.135]** | **+0.0484 [+0.0173, +0.0842]** | **0/6** |
| RuleNet-Basis | Controlled test | 15 | +0.303 [+0.108, +0.489] | −0.0072 [−0.0126, −0.0024] | 12/15 |
| RuleNet-Basis | Open expansion | 26 | +1.115 [+0.491, +2.098] | −0.0291 [−0.0648, −0.0097] | 23/26 |
| RuleNet-Basis | Combined held-out clips | 41 | +0.818 [+0.392, +1.411] | −0.0211 [−0.0423, −0.0082] | 35/41 |
| RuleNet-Basis | **Real full songs** | 6 | **+0.036 [−0.078, +0.153]** | **+0.0024 [−0.0014, +0.0057]** | **2/6** |
| RuleNet-Conv | Controlled test | 15 | +0.150 [−0.040, +0.356] | −0.0046 [−0.0099, +0.0001] | 9/15 |
| RuleNet-Conv | Open expansion | 26 | +1.172 [+0.295, +2.584] | −0.0295 [−0.0743, −0.0046] | 15/26 |
| RuleNet-Conv | Combined held-out clips | 41 | +0.798 [+0.212, +1.674] | −0.0204 [−0.0469, −0.0043] | 24/41 |
| RuleNet-Conv | **Real full songs** | 6 | **−0.379 [−0.905, +0.114]** | **+0.0550 [+0.0137, +0.1063]** | **0/6** |

More data helped the proxies and cut the real-song harm: the large MLP improved combined held-out clips from +1.187 dB SNR / −0.0243 dB EW-LSD (34/41 both) to +1.332 dB / −0.0266 dB (35/41 both) and lost −0.520 dB / +0.0484 dB on real songs instead of −0.954 dB / +0.0618 dB. It still failed on both metrics on every real song. The bounded basis model confirmed both metrics on controlled test and won both on 35/41 clips, while its real-song change was near zero (CIs include zero; not a win). The convolution model was weaker. Real-song diagnostics for the large model still showed log-ratios saturating near ±3 in the low bands; shrinking them by 0.25 gave +0.075 dB SNR / +0.0023 dB EW-LSD (2/6 both wins), so the error is a domain gap, not overfitting to the training loss. Production stays on the frozen rule; the basis model is the best candidate for a future platform-copy test. Code, report and results: `research/models/rulenet/`, `research/experiments/rulenet-large.md`, `research/experiments/rulenet-large-results.json`; training manifest: `research/open/musopen-training-manifest.json`.

A follow-up tested whether the basis model was under-trained. Cutting each Musopen clip into three non-overlapping 20 s windows gave 750 examples from the same 163 tracks; training for 12 epochs picked epoch 4 (−16.99 validation loss vs −16.80 at epoch 7 with 290 examples). Held-out clips were flat: combined 41 clips gave +0.834 dB SNR / −0.0204 dB EW-LSD (34/41 both) vs +0.818 dB / −0.0211 dB (35/41 both). Real songs became slightly worse: −0.208 dB SNR (CI [−0.421, −0.016]) / +0.0055 dB EW-LSD (CI [−0.0008, +0.0113]), 1/6 both, vs +0.036 dB / +0.0024 dB (2/6 both). Longer training on the 290-example set had already flattened (best epochs 4–10). More of the same direct-encode Classical data does not close the gap; platform-like copies are the missing ingredient.

A second follow-up tested whether the model lacked control over fusion. RuleNetMulti adds a global band curve, half-second local residual band weights (7 copy-only per-band features → 2D convolution, bounded ±0.75), a per-band/block gate between spectral-weighted and spectral-average magnitudes, and a global trust gate that can return the frozen rule. On training batches only, a reference-guided local teacher scores seven fusion candidates from earlier work (frozen rule, `meta5`, `fc4000`, equal spectral average, strong AAC bias, strong Opus bias, low-band strong AAC bias + rule) in 0.5 s blocks and 32 bands, and trains the model to imitate the best local level with a small auxiliary loss (weight 0.2); validation and inference never read the reference. The "only" candidates reach about 92.4% weight at the ±2.5 clamp, not true single-copy selection, and the low-band candidate uses the 1 kHz cutoff chosen in the earlier six-real-song sweep (a design-level influence, not fitting or selection). With the same 750 examples and 10 epochs, validation was best at epoch 6 (−17.235 vs −16.989); an audit found open validation was track-held-out only (one Kimiko Ishizaka recording-group overlap with training; the 41-clip test is group-clean and unaffected) and the code now excludes whole validation groups. Controlled test gave +0.433 dB SNR [+0.235, +0.649] / −0.0120 dB EW-LSD [−0.0180, −0.0066] (12/15 both); open expansion gave +1.665 [+0.873, +2.947] / −0.0397 [−0.0857, −0.0149] (24/26 both, 26/26 SNR wins); open validation (track-held-out) gave +0.701 / −0.0221 (4/4 both); combined held-out clips gave **+1.214 [+0.670, +2.019] / −0.0296 [−0.0562, −0.0133] (36/41 both)**, or +0.721 / −0.0172 (33/38 both) without three known outlier tracks. Real songs stayed near-neutral: **+0.001 dB SNR [−0.141, +0.144] / +0.0029 dB EW-LSD [−0.0003, +0.0062] worse (2/6 both; worst −0.223 dB SNR / +0.0096 dB EW-LSD)**. The mode gate and trust gate barely engaged (mean mode 0.007–0.034; gate ≈0.99). Post-hoc diagnostics on the saved model found mean `|r|` 0.692 on held-out clips and 0.496 on real songs (local part 0.363); disabling the local part gave +0.863 / −0.0220 dB on held-out clips (36/41 both) and +0.075 dB SNR / −0.0014 dB EW-LSD on real songs (5/6 both; CIs include zero), so local weights drove the extra proxy gain but hurt real-song tone. A reference-informed oracle on the six real songs gave +0.763 / +0.0045 dB for a per-band global curve, +0.765 / −0.0016 for 32 bands × 0.5 s blocks, +0.877 / −0.0103 for 0.1 s blocks, +0.712 / +0.0183 for 1025 bins and +1.348 / +0.1114 for complex gain/phase; finer resolution had modest SNR and mixed tone headroom. The trust gate is a learned scalar, not a hard "never worse than rule" guarantee. Production stays on the frozen rule.

A 259-track follow-up used the 144 netlabel recordings plus the 115 Musopen clips (1,033 training examples from 286 tracks), an initial validation split later found not fully group-clean (32 Kimiko Ishizaka clips leaked into extra training), a local residual bound of ±0.25 and six teacher candidates (low-band 1 kHz candidate removed). With 7 epochs (best epoch 6, validation −17.075), controlled test gave +0.417 dB SNR / −0.0098 dB EW-LSD (13/15 both), open expansion +1.442 / −0.0347 (24/26 both), open validation +0.477 / −0.0157 (4/4 both), and combined held-out clips **+1.067 dB SNR [+0.611, +1.714] / −0.0256 dB EW-LSD [−0.0487, −0.0113] (37/41 both; 34/38 without three known outliers, +0.679 / −0.0149 dB)**. Real songs still lost tone: +0.0155 dB SNR [−0.179, +0.220] / +0.0052 dB EW-LSD [+0.0005, +0.0104] worse (1/6 both). A post-hoc global-only ablation kept 37/41 held-out wins and stayed 1/6 both on real songs, so the remaining real-song harm is mainly in the global curve. A post-hoc output shrink (multiply predicted log-ratio by 0.25, chosen after seeing the six real songs) gave held-out clips +0.361 [+0.234, +0.531] / −0.0110 [−0.0193, −0.0058] (40/41 both; 37/38 without outliers), open validation +0.175 / −0.0071 (4/4 both), and real songs **+0.090 dB SNR [+0.013, +0.164] / −0.0027 dB EW-LSD [−0.0037, −0.0010] (5/6 both; worst −0.046 dB SNR / +0.0010 dB EW-LSD)**; at 0.5 real gave +0.116 [−0.012, +0.247] / −0.0026 [−0.0042, −0.0005] (5/6 both). This is exploratory: the shrink was chosen after seeing the real songs and is not promoted. It needs independent real platform copies or a predeclared shrink rule before a promotion test.

A capacity check repeated the same 259-track run with `--hidden 384` (multi body width 192 instead of 96; 69,735 parameters instead of 31,431; same seed and settings). Validation improved: best epoch 5, loss −17.112 vs −17.075. Controlled test gave +0.403 dB SNR / −0.0095 dB EW-LSD (13/15 both), open expansion +1.431 / −0.0355 (25/26 both), open validation +0.493 / −0.0175 (4/4 both), and combined held-out clips **+1.055 dB SNR [+0.589, +1.726] / −0.0260 dB EW-LSD [−0.0500, −0.0112] (38/41 both; 35/38 without three known outliers, +0.656 / −0.0149 dB)**. Real songs still lost tone full-model: +0.004 dB SNR [−0.174, +0.188] / +0.0054 dB EW-LSD [+0.0012, +0.0100] worse (1/6 both; worst −0.256 dB SNR / +0.0151 dB EW-LSD). Post-hoc global-only gave 37/41 held-out both and 2/6 real-song both (+0.036 / +0.0031 dB worse). The same post-hoc 0.25× shrink gave held-out clips +0.356 / −0.0113 dB (40/41 both; 37/38 without outliers) and real songs **+0.079 dB SNR [+0.008, +0.151] / −0.0025 dB EW-LSD [−0.0032, −0.0013] (5/6 both; worst −0.047 dB SNR / +0.0002 dB EW-LSD)**. More capacity improved validation and held-out consistency but did not close the real-song gap; the shrink remains exploratory because it was chosen after seeing the real songs. No promotion.

An independent review then found the 259-track split was not fully group-clean: 32 Musopen `Bach_GoldbergVariations` clips by Kimiko Ishizaka (a validation group) were in extra training even though open-initial training excluded that group. The code now maps every extra clip to its manifest group, excludes every validation group from every training source, raises on overlap or missing provenance, and adds extra held-out groups. Validation became 25 entries from 19 groups (5 controlled dev + 4 open-initial + 16 extra validation clips from 10 extra groups); all 50 extra clips in validation groups are held out from extra training. Training entries: 775 for the clean baseline, 792 for augmented arms. The locked protocol was committed before training (`rulenet-predeclared-20261227.md`; commit `279e64b`, with count/eval-reference corrections in `027883a` and a cover-art `-vn` encoder fix in `e7aecf7`).

Three RuleNetMulti arms (hidden 384, 7 epochs, seed 20261226, residual bound ±0.25, teacher without the low-band candidate) were trained on the fixed split. `base` used no augmentation, dropout 0.2, weight decay 2e-3, output L2 0.0015. `aug` used six encoder/platform recipes (AAC at 96–160k, 44.1/48 kHz, cutoffs 15/16 kHz, native and libfdk; Opus 96–160k with VBR modes and audio/VoIP; copy gain offsets 0.93–1.07) on open-license training clips only, deterministic recipe assignment, same regularization. `aug_reg` added dropout 0.3, weight decay 1e-2 and output L2 0.2. Validation-only selection over scales {1.0, 0.75, 0.5, 0.35, 0.25} with metric-loss change `-ΔSNR + 25·ΔLSD` (lower is better) chose `base` at scale 1.0: −1.0735 vs −0.9789 (`aug`, scale 1.0) and −0.9544 (`aug_reg`, scale 1.0). Shrinking lowered validation quality for every arm (base: 0.75× −0.913, 0.5× −0.682, 0.35× −0.506, 0.25× −0.376). Augmentation and stronger regularization slightly raised validation mean SNR (+0.772 / −0.0073 to −0.0083 dB EW-LSD) but cut both-metric wins from 20/25 to 14/25 and 15/25 and worsened worst-track regressions (−0.86 to −0.92 dB SNR, +0.034 to +0.037 dB EW-LSD).

One locked test evaluation of `base` at scale 1.0 gave: controlled test +0.421 dB SNR [+0.219, +0.643] / −0.0102 dB EW-LSD [−0.0160, −0.0053] (13/15 both); open expansion +1.437 [+0.742, +2.504] / −0.0349 [−0.0766, −0.0126] (22/26 both); combined held-out clips **+1.065 [+0.591, +1.739] / −0.0259 [−0.0500, −0.0112] (35/41 both; 32/38 without three known outliers, +0.658 / −0.0148 dB)**; real songs **+0.051 dB SNR [−0.146, +0.273] / +0.0035 dB EW-LSD [−0.0008, +0.0079] worse (1/6 both; worst −0.211 dB SNR / +0.0122 dB EW-LSD)**. No post-hoc shrink or ablation was used for the selected candidate. It is not promoted. The six real songs were already inspected in earlier rounds, so this is an external check, not independent confirmation. A review of feature distributions found real song copies far outside the training range (clipping fraction, crest factor, loudness, high-band ratio; predicted curves nearly fixed near `meta5`), a teacher target (mean |r| ≈ 1.5, MSE + tone objective) mismatched to the bounded model, and no genuinely blind real holdout; next candidates to test are winsorized inputs, loudness/limiting/clipping and cutoff augmentation, a metric-aligned teacher, and a copy-only selector over a small safe ladder, validated on fresh platform copies.

---

### 3.16 Reference-free codec-damage map diagnostic (exploratory) {#codec-damage}

As a final diagnostic, copy-only features from the same 50 open-license clips (20 s, 29 recording groups; direct ffmpeg AAC 128k + libopus 128k; reference only for truth) were used to predict per-block (0.5 s), per-band (32 bands) codec damage in 46,125 active cells. Current local features (7) were compared with 31 new features from decoded spectra and packet metadata. In leave-one-recording-group-out ridge models, adding the 31 features raised R² for the AAC-minus-Opus SNR difference from 0.083 to 0.283 (sign AUC 0.619 to 0.744) and for the level-difference target from 0.057 to 0.267 (AUC 0.574 to 0.603); per-copy SNR-damage R² rose from 0.744 to 0.804 (AAC) and 0.767 to 0.827 (Opus). Packet metadata alone was weak (delta-SNR R² 0.079; level R² 0.003), and all 50 Opus files were constant CELT fullband 20 ms stereo, so mode features were constant. The level target's sign AUC was weak and its magnitude fits better than its direction; decoded-spectrum level/shape and stereo coherence drove the added signal, and features and targets share spectral content.

A predicted combined damage map set a local weight ratio `r = clip(-k*d, +-cap)` and was scored against the frozen rule (`r = 0`; 26.558 dB SNR / 0.2939 dB EW-LSD on these clips). The best balanced variant (k=0.5, cap=0.75) gave +0.211 dB SNR [group CI +0.101, +0.382] / -0.0109 dB EW-LSD [group CI -0.0206, -0.0053], 43/50 both wins, with worst -0.880 dB SNR / +0.0070 dB EW-LSD. A ridge model trained to predict the oracle local weight had a higher mean (+0.712 / -0.0183 dB) but a heavy outlier tail (median +0.248 / -0.0030; worst -5.513; 34/50 both wins). The reference-informed per-cell 7-value weight oracle reached +2.146 dB SNR [+1.455, +3.302] / -0.0603 dB EW-LSD [-0.1209, -0.0296], 50/50 both wins. Thus local time-band headroom is large on these direct 128k encodes, while the blind map captures only a small part of it. All 50 open clips were used for feature choices and scoring, so this is exploratory, not a locked test; no real-song run or listening test was done. No model is promoted; `rule-v1` stays in production. Report and results: `research/experiments/codec-damage-map.md`, `research/experiments/codec-damage-map-results.json`.

An exploratory external check trained the same fixed ridge map on the 50 open clips and scored it on the 30 already-open `U_direct` tracks (20 groups; all cache hashes matched the manifest) with a diagnostic STFT-domain metric, not the production time-domain metric. At k=0.5, cap=0.75 it gave ΔSNR +0.4487 dB [0.3069, 0.6136] and ΔEW-LSD −0.0306 dB [−0.0572, −0.0113], 29/30 both; k=1.0 gave +0.6711 / −0.0431 (28/30 both). A sign-flipped map lost (−0.5371 / +0.0504, 0/30 both), a constant-mean control lost (−0.1925 / +0.0218, 12/30 both), the zero control equalled B0 and the oracle gave +2.1476 / −0.1108 (30/30 both). Diagnostic B0 is 24.1800 / 0.4346 versus tracked time-domain 24.5569 / 0.3569. Those tracks were already used by the closed TVLocal test, so this is not a clean held-out corpus; the script requires a local-only diagnostic helper. Report: `research/experiments/codec-damage-external.md`.

---

### 3.17 TVLocal-38: time-varying local weights (predeclared test, not promoted) {#tvlocal}

TVLocal-38 extends RuleNet to bounded local AAC/Opus log-weights per 0.5 s time block and frequency band, predicted from 38 copy-only features. The protocol was locked before test unlock; the locked `U_direct` test ran once and stays closed. The candidate (best epoch 9, scale 1.0) passed the validation gate on 25 entries in 19 groups: mean ΔSNR +0.7637 dB (group CI +0.494 to +1.216), mean ΔEW-LSD −0.01671 dB (CI −0.0252 to −0.0106), 24/25 both-metric wins.

On 30 locked `U_direct` tracks in 20 recording groups the candidate met every mean and both-win threshold: mean ΔSNR +0.9813 dB (95% recording-group bootstrap CI +0.598 to +1.398), mean ΔEW-LSD −0.02757 dB (CI −0.0508 to −0.0124), 24/30 both-metric wins (threshold at least 20), 28/30 SNR wins and 24/30 EW-LSD wins. It failed the automatic failure margin: recording group Jared Sagar (one track) had mean ΔEW-LSD +0.01088 dB, above the locked +0.010 dB limit (ΔSNR +0.2826 dB). No other track or group breached a limit (worst track ΔSNR −0.3065 dB, ΔEW-LSD +0.01342 dB). `U_platform` was empty before training, so even a clean pass would be a direct-128k diagnostic only. The candidate is not promoted; `rule-v1` stays in production.

Controls on `U_direct` show the gain is not specific to the 38-feature time-varying map: the 7-local-feature control C1 gave +0.7591 dB / −0.02438 dB (25/30 both), the null-feature control C3 +0.7990 / −0.02101 (23/30 both), block-shuffle C4 +0.8608 / −0.02258 and time-mean C5 +0.9145 / −0.02505; the candidate gave +0.9813 / −0.02757 (24/30 both). The existing `pre_base` checkpoint B9 was stronger (+1.5414 dB / −0.03975 dB, 27/30 both, worst −0.144 / +0.0089; no failure-margin breach), but it is a larger, different model (70,119 vs 26,353 parameters; 247 features) and was not the predeclared candidate or affected by the bug. C7 (`r = 0`, `beta = 0`) matched B0 on every track; one track in C8 recomputation exceeded the larger input magnitude by 7.63e-6, consistent with float32 roundoff, and no track was re-run or removed.

A post-test code audit found a block-count bug in the locked test loop: `K` was computed from 1025 frequency bins instead of about 1876 STFT frames, so inferred weight grids were truncated to 22 of 40 time blocks (the first about 11 s) and block 21 was repeated for the rest. The candidate and C1–C6 are affected; B0–B4, B7–B11 and report-only oracles are unaffected. The locked protocol forbids a re-run after seeing test results, so the recorded numbers stand; the loop is fixed in `main` without another test run. R7 and R8 agent reviews call the result encouraging but not promotion-ready. A validation-only diagnostics protocol (feature-group ablation, block duration and weight smoothness; checks D1–D7) is predeclared and not run. Reports: `research/experiments/rulenet-timevarying.md`, `research/reviews/tvlocal-review.md`, `research/reviews/research-direction-review.md`; protocol: `research/experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md`; results: `research/experiments/rulenet-timevarying-results.json`.

---

### 3.18 Residual correlation, Mid/Side, extra metrics and external damage check (exploratory) {#diagnostics}

Four 2026-12-28 exploratory studies followed the R8 agent review. None is a listening test and none is promotion evidence. Reports, scripts and results are under `research/experiments/` and `research/scripts/`.

**Residual correlation (H2–H4).** On the 50 open clips (29 groups) the complex AAC–Opus residual correlation is +0.0229 overall (group CI +0.0151 to +0.0347) and +0.0417 per band (+0.0379 to +0.0474), positive in all 28 non-empty bands. Mean ρ is +0.015 below 500 Hz, +0.013 at 500 Hz–4 kHz, +0.085 above 4 kHz and +0.377 in 16–20 kHz, the reverse of H3 as stated. The H2 equal-power bound is +2.90 dB and the constrained scalar optimum is +1.88 dB [1.58, 2.09]. H4 transient-minus-steady correlation is −0.0016 (CI −0.0073 to +0.0033, includes zero). Six real songs give a descriptive mean ρ of +0.229, driven by two songs. The residual is reference-informed and diagnostic only.

**Mid/Side fusion (H5).** Applying the frozen rule independently to Mid and Side channels loses to Left/Right. On six real songs: ΔSNR −0.057 dB, ΔEW-LSD −0.0060 dB, 0/6 both-metric wins. On 50 open clips: ΔSNR −0.084 dB (group CI −0.155 to −0.044), ΔEW-LSD −0.0074 dB (CI −0.0115 to −0.0047), 13/50 both, 48/50 tone wins. The L/R baseline reproduced tracked metrics to 1e-6 dB. Simple M/S is not supported.

**Extra objective metrics.** SI-SDR agrees with SNR. Rule gains are larger on transient frames than steady frames (+1.39 vs +0.95 dB on real songs versus raw AAC; +1.88 vs +1.24 dB on open clips). Stereo is the weakest dimension: raw Opus has lower L/R correlation and side/mid error on 41/50 open clips, and raw AAC on 5/6 real songs. Raw rule output exceeds full scale on 6/6 real songs (worst true peak +2.92 dBFS) and 14/50 open clips (worst +2.10 dBFS); the production 0.98 guard removes clipping without changing SNR or EW-LSD. One open clip (`commons_redwing_dobro`) differs slightly from tracked values (rule +0.047 dB SNR) and the difference is disclosed.

**Codec-damage external check.** A fixed ridge map trained on the 50 open clips transferred to the 30 already-open `U_direct` tracks (20 groups) under a diagnostic STFT-domain metric, not the production time-domain metric. At k=0.5, cap=0.75: ΔSNR +0.4487 dB [0.3069, 0.6136], ΔEW-LSD −0.0306 dB [−0.0572, −0.0113], 29/30 both; k=1.0 gave +0.6711 / −0.0431 (28/30 both). A sign-flipped map gave −0.5371 / +0.0504 (0/30 both), a constant-mean control −0.1925 / +0.0218 (12/30 both), and the oracle +2.1476 / −0.1108 (30/30 both). Diagnostic B0 is 24.1800 / 0.4346 versus tracked time-domain 24.5569 / 0.3569. These tracks were already used by the closed TVLocal test, so this is not a clean held-out corpus; the script needs a local-only diagnostic helper. Residual spectrogram images (AAC, Opus and rule minus reference, fixed 0 to −100 dBFS magnitude) are in the public gallery; the report is `research/experiments/residual-spectrograms.md`.

---

## 4. What the data shows, with limits {#conclusions}

1. **Combining different codecs can help, but the gain is not universal.** The rule beats raw Opus on both metrics for all six full real songs and beats the best single copy on both metrics there. Cross-family controlled blends often beat the best single copy when members are strong and their errors differ. On 50 independent open-license tracks in 29 recording groups the rule won both metrics on 30/50 and lowered mean tone error at track level, but the recording-group CI includes zero and its mean SNR gain is not confirmed (ΔSNR −1.172 dB; track CI −2.858 to +0.211; median +0.445 dB). The AAC ffmpeg + Opus pair won both on 41/50 (ΔEW-LSD −0.0502 dB, group CI −0.0807 to −0.0143; ΔSNR +0.508 dB, track CI −0.576 to +1.385, group CI −1.008 to +1.432). When one copy already matches the reference closely, blending can lower SNR.
2. **There is no single metric winner.** Simple waveform averaging wins SNR often (734/750 controlled pairs; 4.19 dB mean gain over Opus on `9f0iRfOBb6A`), while spectral blending wins EW-LSD (713/750). The rule is a tone-weighted compromise, not a universal best.
3. **Codec behavior is structured in the matrix and partly transfers.** At 128 kbps, band SNR profiles differ substantially by codec family and encoder: low frequencies favor AAC (especially FDK in this matrix), high frequencies favor Opus for EW-LSD and Vorbis/AAC for 16–20 kHz SNR. This follows the codecs’ design choices rather than random per-song noise. The 50-track open-license check supports the AAC ffmpeg + Opus pairing but not the full family ordering: fixed profiles that pick MP3+Opus did not confirm a mean SNR gain, while FDK+Opus lost SNR because the FDK single copy was strong. Generalization beyond these corpora is still open.
4. **Neural restoration is not a drop-in win.** UnCodec improved raw AAC tone error but did not beat the rule on either average metric; blending before or after the model did not beat the rule on both means. Model outputs also add synthetic >20 kHz content that the tone metric ignores.
5. **The raw-AAC-low lead failed held-out and open validation.** On the six real songs every cutoff from 100 to 1500 Hz improved both mean metrics, and at 1000 Hz the mean gain was +0.537 dB SNR / −0.0140 dB EW-LSD (5/6 both wins). But that cutoff was tuned on the same six songs. On 30 controlled tracks the predeclared 1000 Hz variant lost on both metrics: ΔSNR −0.949 dB (CI [−1.259, −0.655]), ΔEW-LSD +0.0594 dB (CI [0.0483, 0.0724]), 0/30 both-metric wins; the test split lost by −1.011 dB. On 50 independent open-license tracks it failed on tone error: ΔSNR −0.134 dB (track CI [−0.974, +0.966], group CI [−1.015, +1.346]), ΔEW-LSD +0.0392 dB (track CI [0.0120, 0.0592], group CI [0.0052, 0.0615]), 6/50 both-metric wins. Cutoffs from 750 Hz up made mean tone error worse; 250 Hz raised mean SNR but its group CI includes zero and its tone change includes zero. The low-band branch is not promoted; the gain-matching bug found along the way remains fixed.
6. **A trained rule-set model helps on proxies but not on real platform copies.** RuleNet used copy-only features and SNR + tone-error training loss with no generation path. It improved both mean metrics on controlled test (+0.392 dB SNR, −0.0080 dB EW-LSD, 12/15 both) and open expansion (+1.646 dB, −0.0337 dB, 22/26 both; outlier-driven mean, median +0.632 dB / −0.0120 dB), but lost on all six real full songs (−0.954 dB SNR, +0.0618 dB EW-LSD, 0/6 both). The SNR-only ablation also failed real songs (−0.709 dB / +0.0520 dB). Shrinking or clipping predicted weights did not fix transfer; production stays on the frozen rule. A larger-data follow-up (115 extra public-domain clips; 290 examples; Section 3.15) raised combined held-out clips to +1.332 dB SNR / −0.0266 dB EW-LSD (35/41 both) and cut real-song loss to −0.520 dB / +0.0484 dB (0/6 both). A bounded rule-basis variant confirmed both metrics on controlled test (+0.303 dB / −0.0072 dB, 12/15 both) and was near-neutral on real songs (+0.036 dB / +0.0024 dB, 2/6 both; CIs include zero), but neither beat the frozen rule on real songs. Tripling the examples from the same Musopen clips (750 examples) left held-out clips flat (+0.834 dB / −0.0204 dB, 34/41 both) and made real songs slightly worse (−0.208 dB / +0.0055 dB, 1/6 both), confirming the gap is domain data, not training length. Adding local time-frequency weights, a mode gate, a trust gate and a local fusion teacher (RuleNetMulti) lifted combined held-out clips to +1.214 dB / −0.0296 dB (36/41 both) but left real songs near-neutral (+0.001 dB / +0.0029 dB worse, 2/6 both; CIs include zero). The mode and trust gates were barely used; post-hoc diagnostics attributed the real-song tone harm to the local weights and showed only modest oracle headroom from finer control. A 259-track follow-up with 144 open-license netlabel recordings raised held-out both-metric wins to 37/41 (34/38 without outliers) but still lost real-song tone (+0.0052 dB EW-LSD, 1/6 both); its split was later found not fully group-clean (32 Kimiko Ishizaka validation-group clips leaked into extra training). A post-hoc 0.25× output shrink, chosen after seeing the real songs, gave +0.090 dB SNR / −0.0027 dB EW-LSD (5/6 both; both CIs exclude zero) and 40/41 held-out both; it is exploratory only. A wider network (69,735 parameters vs 31,431) improved validation (−17.112 vs −17.075) and held-out both-metric wins to 38/41 (35/38 without outliers) but still lost real-song tone full-model (+0.0054 dB EW-LSD, 1/6 both); the same post-hoc 0.25× shrink gave 5/6 both on real songs (+0.079 / −0.0025 dB). After fixing the split leak (25 validation entries from 19 groups; 50 extra clips held out), a predeclared shrink/augmentation/regularization test selected the clean baseline at scale 1.0 on validation only; on locked tests it reached +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both) but still lost real-song tone (+0.0035 dB EW-LSD worse, 1/6 both; CI includes zero). No candidate beat the frozen rule on a predeclared real-song test. An exploratory codec-damage map diagnostic on the already-inspected 50 open clips (Section 3.16) confirmed large local time-band weight oracle headroom (+2.146 dB SNR / -0.0603 dB EW-LSD; 50/50 both wins) and a small group-held-out blind map gain (+0.211 dB / -0.0109 dB; 43/50 both; worst -0.880 dB), but it is not a locked test and uses all 50 open clips for choices and scoring.
7. **Small sample and remaining gaps.** Six real songs from one platform, one seed for the archived model, no listening responses, and an Orh reference decode glitch. The 50-track open-license set (audio outside git) now spans jazz, electronic, ambient, rock, hip-hop, pop, chamber, baroque and folk as well as orchestral, band and piano, but it is still skewed (20/50 from three groups; 24/29 groups have one track) and uses 128k proxies rather than native platform copies. One copy of a song gives no blend gain (0 dB / 0%). Track-clustered CIs, leave-one-track-out rule replay, and peak/≤20 kHz fields for rerunnable results are now in place; archived model rows still lack the new fields, and the 30 controlled tracks remain one corpus.

---

## 5. Why codecs differ: literature context {#literature}

A detailed literature note with citations and hypotheses lives in `research/codec-literature.md`; this section gives the short version needed to interpret the results.

### 5.1 AAC-LC and Opus make different tradeoffs {#literature-aac-opus}

- **AAC-LC** (YouTube fmt140 is ~128 kbps, 44.1 kHz) uses transform coding with psychoacoustic masking, joint stereo, intensity stereo at lower rates, and perceptual noise substitution for noise-like bands. Its typical artifacts include high-frequency loss, spectral holes, pre-echo around transients, and stereo-image change. The AAC encoder psychoacoustic model is not standardized; ffmpeg native and FDK AAC differ strongly, as the controlled table shows (cutoff 17,105 vs 15,489 Hz; SNR 21.20 vs 25.64 dB). Sources: Brandenburg, “MP3 and AAC Explained” (AES 1999); BBC R&D WHP 384 (2020); ETSI TS 126 403 v17.0.0 (2022).
- **Opus** at ~160 kbps (fmt251, 48 kHz) is fullband and uses CELT/SILK hybrid coding with short MDCTs, implicit per-band bit allocation, spectral folding for zero-bit high bands, collapse-prevention noise fill, and MS/intensity stereo handling. Its high band can sound plausible without matching the original waveform exactly. At ~160 kbps, intensity stereo is likely disabled (Xiph tuning notes it is turned off above about 130 kb/s effective rate for 20 ms frames), so stereo errors may differ structurally from AAC. Sources: RFC 6716 (2012); Valin, Terriberry & Montgomery, “High-Quality, Low-Delay Music Coding in the Opus Codec” (arXiv:1602.04845, 2013); Xiph Opus tuning wiki.
- **MP3 and Vorbis** have their own artifacts: MP3 zeroes quiet high-band content and has lower cutoffs at 128 kbps; Vorbis uses noise normalization and aggressive high-frequency stereo coupling. Sources: Xiph Vorbis stereo documentation; Hydrogenaudio knowledge base; controlled matrix.

### 5.2 Complementary errors and testable hypotheses {#literature-hypotheses}

The controlled matrix supports the idea that different codecs put their errors in different places: AAC is stronger in low bands, Opus has wider bandwidth and lower high-band EW-LSD, and codec families disagree enough that blends can win. The wider literature has no direct peer-reviewed study of fusing two different perceptual codecs such as AAC and Opus; the closest work is multi-copy audio restoration (Sprechmann et al., ICASSP 2013), multi-copy averaging theory (gain depends on residual correlation), and multiple-description coding (a different encoder-side problem). That gap is part of WaveLoom’s contribution.

Five hypotheses follow from the literature and data. H2–H5 now have exploratory diagnostics (Section 3.18); H1 is still untested directly. None is promotion evidence:

- **H1 — Bandwidth complementarity.** Most gain should appear above the AAC cutoff; Opus 16–20 kHz is largely folded/filled, so lower LSD there means plausible content, not exact recovery. Status: untested directly.
- **H2 — Residual correlation controls the SNR bound.** Uniform averaging of equal-power uncorrelated errors gives at most +3 dB; measure per-band correlation ρ between AAC−FLAC and Opus−FLAC. Status: measured +0.0229 overall; equal-power bound +2.90 dB, constrained scalar optimum +1.88 dB.
- **H3 — Optimal weights are frequency-dependent.** ρ should be high where both are transparent (low bands) and lower where AAC makes holes and Opus folds spectra (high bands). Status: not supported; ρ is +0.377 in 16–20 kHz versus +0.015 below 500 Hz.
- **H4 — Transients are the hard case.** Pre-echo is window-shaped and correlated; test per-frame weighting and compare steady vs transient frames. Status: transient-minus-steady correlation −0.0016, CI includes zero.
- **H5 — Mid/Side domain.** Blend in M/S or compare it with L/R; stereo side channels are starved differently by AAC and Opus, and L/R blending risks phase cancellation. Status: simple M/S lost to L/R on both metrics.

Citation marker: detailed URLs, source quality labels ([P] primary standard or author paper, [S] secondary or measured report, [B] blog/community measurement) and uncertain claims are in `research/codec-literature.md` (companion literature review). It also records YouTube's common formats: AAC fmt140 (44.1 kHz, about 128 kbps) and Opus fmt251 (48 kHz, about 160 kbps).

---

## 6. Agent review findings and corrections {#reviews}

Eight agent review passes audited the public snapshot: R1 data integrity, R2 methods and bias, R3 low-band experiments, R4 architecture and tests, R5 publication/audio/licenses, R6 reproducibility, R7 the TVLocal-38 follow-up, and R8 the research direction and full research atlas. Their reports and issue lists are under `research/reviews/`; issue-by-issue status is on the public site's agent reviews page (`docs/data/reviews.json`). **All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review; no human peer review is claimed.** A review is only useful if the fixes are visible, so this section records what changed and what is still open.

- **Data integrity (R1):** numbers and baselines are internally consistent: the six-song rule baseline matches `experiments/real/results.json` to six decimals and lags match; UnCodec/filtered tables recompute exactly; mix/refblend/validation counts agree. High issue **DI-01**: `.gitignore` hid core result and manifest JSON files (`experiments/real/results.json`, listening manifests/answer keys, MUSDB manifests) from the public checkout. Fix: track the JSON/Markdown while keeping audio ignored. Also **DI-02** untracked profile results; **DI-03** listening pages are local-only but not labelled; **DI-04** UnCodec sections need “shelved” wording (this paper and site add it); **DI-05** two study schemas use `song` vs `id`; **DI-06** README profile count wording.
- **Methods and bias (R2):** **MB-01** rule family profiles and evaluation reuse the same 30 tracks (selection leakage); controlled rule tables should be marked in-sample until a leave-one-track-out/held-out rerun. **MB-02** filtered band cutoffs were tuned on the same six songs and only selected variants were archived; mark exploratory and run a full sweep with held-out selection. **MB-03** the overall 95% CI treats 750 correlated rows as independent; rescore with trust in the direction, but use a track-clustered bootstrap. **MB-04** “66 songs” in refblend is 66 dataset-song cases across 36 unique tracks. **MB-05** six real songs from one platform, 20 s controlled clips, no listening responses; soften population claims. **MB-06** full-band SNR versus ≤20 kHz EW-LSD mismatch, missing clipping/true-peak fields, and Orh reference error need explicit reporting. **MB-07** the old Python-era `AUDIT_AND_VALIDATION_PLAN.md` is stale and should be marked historical.
- **Architecture (R4):** the original code was one 10.8k-line binary with no library target; the blend pipeline was duplicated in `profiles.rs`; there was no config/band-weighted fusion. The merged CLI split adds `src/lib.rs`, production `audio-reconstruct` (`average`, `blend --config` with band-weighted configs), research `audio-lab`, and `presets/rule-v1.json` (PR #2). The suite now has **38 passing tests** with no compiler warnings: 28 library unit tests (fusion methods, weights, short/silent inputs, metrics, config parsing, gain matching, leave-one-track-out selection, atomic WAV/FLAC writing, open-study manifest/ID validation, recording-group bootstrap and median logic), 3 production CLI parser tests (help returns instead of exiting, `--flag=value` and `--` supported) and 7 CLI/audio integration tests under `tests/cli.rs` (WAV/FLAC output, peak guard, missing files, invalid configs, analyze arguments, full-report guards and flags, open-study help/input guard; ffmpeg-dependent cases skip cleanly when ffmpeg is absent). Product WAV and FLAC writes go through temporary sibling files renamed on success (ARCH-009), and the WAV writer rejects inputs above the 4 GB RIFF limit (ARCH-008). Remaining: STFT and band tables are still repeated in a few modules; whole-file fusion has no gain-match option (policy documented in `presets/README.md`); research commands still assume repo-relative paths; clippy/rustfmt are not gated.
- **Publication and audio (R5):** no audio bytes or model weights are tracked; 1,346 local audio files (~18.9 GB) are untracked. Risks: 46 tracked files contain local paths and four tracked HTML reports contain `<audio>` elements pointing to local files; do not publish them. `.gitignore` should ignore model weights and restrict `docs/audio` to cleared lossless audio plus manifest. Public site: no real-song playback; charts/spectrograms only; synthetic audio is generated from the project and can be used with CC0 license.
- **Reproducibility (R6):** clean-checkout `cargo test --offline` and `cargo build --release --offline` passed at the initial snapshot; key numbers trace to JSON. **R6-001** missing tracked source JSON (same as DI-01); **R6-002** `full-report` exited 0 with missing inputs and overwrote the tracked report with “0 valid real platform songs” (now fixed: required-input validation, working `--out-md`/`--out-html`, atomic temp+rename writes); **R6-003** local-data commands fail on clean checkout without audio/datasets/yt-dlp (README “Local data setup” now separates clean-clone commands from local-data needs); **R6-006** small wording drift: UnCodec raw Opus gain is +0.302 dB (not +0.303), and cutoff range is 19.94–21.63 kHz (not only 20.6–21.6); **R6-007** model results are archive-only and not offline-regenerable. Old local zips are stale snapshots and should not be released untreated.

**What was fixed for the public snapshot and site**

- **Tracked source JSON (DI-01, DI-02, R6-001, MB-09):** result JSON, manifests, provenance and profile metadata are now tracked; audio, model weights and local-only HTML reports stay ignored. Profile count wording is corrected to 36 tracks / 600 entries (DI-06); refblend is 66 dataset-song cases across 36 unique tracks (MB-04); the raw Opus model gain is +0.302 dB, not +0.303 (R6-006).
- **Publication hygiene (PA-01 to PA-04, R6-004):** local filesystem paths were sanitized in tracked files (`git grep` now finds none); the four tracked HTML profile reports with `<audio>` controls were removed from the index and ignored; model weight extensions and model folders are ignored. The site emits `<audio>` elements only on `audio.html`, hosts only the synthetic CC0 files under `docs/audio/synthetic/`, lists every file with SHA-256 in `docs/audio/manifest.json`, and runs a CI audio gate. Listening-test pages are local-only and labelled that way (DI-03).
- **Shelved model status (DI-04, R6-007):** UnCodec is labelled shelved in README, paper and site. Its results stay as archived evidence; no model code, checkpoints or runtime are part of the product.
- **Product/research split and tests (ARCH-001 to 003, ARCH-010):** PR #2 added `src/lib.rs`, production `audio-reconstruct` (`average`, `blend --config`), research `audio-lab` and `presets/rule-v1.json`. Unit tests grew from 5 to 12, including band gain matching, then to 24 unit + 6 integration tests (`tests/cli.rs`), and now 28 library unit + 3 CLI parser + 7 integration tests (38 total).
- **Gain matching and low-band sweep (MB-02, R3):** `src/blend.rs` now matches every band-weighted input to source 0. The full cutoff sweep, partial-weight check and leave-one-song-out selection are archived in `research/experiments/low-band-results.json`.
- **Claim wording (MB-05, MB-08, MB-10, R6-003, R6-008):** the paper and site say “beats the best single copy on the tested songs”, separate full-song and 30 s clip baselines, state the six-song/one-platform limit near each claim, mark the old Python-era audit plan as historical (MB-07), and document which data is local-only.
- **Review follow-ups (MB-01, MB-02, MB-03, MB-06, MB-08, ARCH-010, R6-002):** added leave-one-track-out rule replay (150/150 rows matched across 30 folds, family order stable) and `mix-study --from-rows`; added a track-clustered bootstrap and made clustered CIs primary in the report; added `snr_20k_db`, sample peak, 4x true peak and clipped-share fields, reran the real-song study without changing SNR/EW-LSD, and flagged Orh; ran the predeclared held-out low-band test (failed on both metrics, not promoted); changed report wording from “verified end to end” to replayed rule choices; made `full-report` validate required inputs, honour `--out-md`/`--out-html`, write temp+rename and skip side files for custom outputs; added 6 CLI/audio integration tests. Follow-up 2: added dev-only profile replay (75/75 locked test-track choices matched) and per-split rule summaries (`rule_by_split`); unified the production CLI parser with testable help and `--`; made WAV/FLAC writes atomic and added the 4 GB WAV guard; cleared all compiler warnings; documented weight and gain-matching policy plus the failed held-out candidate in `presets/README.md`; added the README “Local data setup” section. Follow-up 3: added `audio-lab open-study` with a tracked open-license manifest and results (audio kept outside git, temp clips deleted, audio SHA-256 verified); added recording-group bootstrap CIs, manifest-id validation and `open-study --help` tests (38 tests total). Follow-up 4: expanded the corpus to 50 tracks in 29 recording groups (initial 24 + expansion 26 from 22 new groups; 16 Internet Archive netlabel tracks, 4 Musopen String Quartet chamber pieces, 6 Wikimedia Commons pieces), added optional `batch` support and per-batch aggregates to `open-study`, re-ran the study (initial 24 results unchanged), and added tracked yt-dlp format evidence (`research/experiments/yt-dlp-formats.json`) plus a site/paper/README section showing formats and expected dB/% results. Combined results: MP3+Opus 30/50 both wins with no confirmed mean SNR gain and track-level-only tone gain; AAC ffmpeg + Opus 41/50 with group-confirmed tone gain and mixed SNR; 1000 Hz low band failed on tone error (6/50 both wins).

**What remains open**

- **MB-01 (external part):** the open-license test is expanded to 50 tracks in 29 groups (24 initial + 26 expansion from 22 new groups), but fixed-profile MP3+Opus did not confirm a mean SNR gain (ΔSNR −1.172 dB, track CI −2.858 to +0.211, group CI −3.404 to +0.365; median +0.445 dB; 30/50 both wins) and its mean tone gain is track-level only (ΔEW-LSD −0.0383 dB; track CI −0.0704 to −0.0010, group CI −0.0784 to +0.0052 includes zero), while the AAC ffmpeg + Opus pair won both on 41/50 with a group-confirmed tone gain (ΔLSD group CI −0.0807 to −0.0143) and mixed SNR (group CI −1.008 to +1.432). The corpus is still skewed (20/50 tracks from three groups; 24/29 groups have one track) and uses 128k proxies; independent real copies and more groups are still needed.
- **MB-02 (open audio):** the predeclared 1000 Hz low band failed on tone error on 50 open-license tracks (ΔEW-LSD +0.0392 dB, group CI 0.0052 to 0.0615; ΔSNR −0.134 dB, group CI −1.015 to +1.346; 6/50 both wins); no listening test exists for any candidate.
- **MB-05:** six single-platform real songs, 20 s controlled clips and a skewed 50-track open-license set remain small samples; no listener responses.
- **MB-06 (archived rows):** UnCodec/filtered study rows cannot be rerun here and still lack peak/≤20 kHz fields; the Orh full-song row stays flagged.
- **Architecture and local data:** audio-decoding commands still require local audio, datasets and yt-dlp (documented in README “Local data setup”); product WAV/FLAC writes and `full-report` are atomic, but some research writers are not; STFT/band tables are repeated (ARCH-006), whole-file gain matching is documented but not implemented (ARCH-005), research paths stay repo-relative (ARCH-007), and clippy/rustfmt are not gated (ARCH-011).

- **TVLocal-38 follow-up (R7, agent review):** the locked U_direct result is encouraging but not promotion-ready. Controls show the 38 features are not proven responsible for the gain; `pre_base` is stronger but larger and different; the block-count bug leaves the corrected loop unvalidated; `U_platform` and listening evidence are missing. It recommends validation-only diagnostics (feature ablation, block duration, weight smoothness) before more capacity or any promotion run; `rule-v1` stays frozen.
- **Research direction and full atlas (R8, agent review):** methodology and negative-result documentation are the strongest contribution; codec complementarity is real but local reliability is the open question; more copies can hurt; learned weighting has a domain gap; the codec-damage map is promising but needs independent validation. It flags out-of-sync documentation, extra metric dimensions, residual/difference spectrograms, the unfinished listening page, TVLocal validation, and the lack of a conservative fallback or safe candidate ladder. Issue statuses are on the agent reviews page (`docs/data/reviews.json`).

Audit trail: review PRs #1, #3, #4, #5, #6 and #8, paper PR #7, CLI split PR #2, and the follow-up fix commit `494a1c9`. All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review. R3 confirmed the low-band gain bug and supplied the sweep; R1 confirmed the arithmetic of the six-song tables; R6 confirmed a clean-checkout build and test pass.

---

## 7. Reproduction {#reproduce}

Code uses Rust; audio decode/encode uses `ffmpeg`/`ffprobe`; platform ingest uses local `bin/yt-dlp` (not tracked).

```bash
# Build and test the crate (38 tests: 28 lib unit + 3 CLI parser + 7 CLI/audio integration; ffmpeg cases skip if absent)
cargo test --offline
cargo build --release --offline

# Production binary: plain average or frozen rule blend
./target/release/audio-reconstruct average song.fmt140.m4a song.fmt251.webm --out avg.wav
./target/release/audio-reconstruct blend --config presets/rule-v1.json \
  song.fmt140.m4a song.fmt251.webm --out out.wav

# Research binary (validation, studies, reports)
./target/release/audio-lab analyze song.fmt140.m4a
./target/release/audio-lab reconstruct --method spectral-weighted \
  --reference reference.flac --out blend.wav song.fmt140.m4a song.fmt251.webm
./target/release/audio-lab real-study
./target/release/audio-lab mix-study --from-rows
./target/release/audio-lab lowband-heldout   # needs local controlled dataset audio
./target/release/audio-lab open-study --audio-root DIR   # needs open-corpus FLACs (not tracked)
./target/release/audio-lab refblend --threads 8
./target/release/audio-lab full-report

# Public site data and HTML (tracked inputs only; no audio needed)
python3 tools/build_site_data.py
python3 tools/build_site.py
python3 tools/check_site.py
```

Band-weighted configs use smooth crossover bands (`presets/README.md`); `presets/rule-v1.json` preserves the frozen spectral-weighted rule in input order AAC then Opus. Band-weighted blending now gain-matches every input to source 0; the frozen preset uses whole-file spectral-weighted fusion and is unchanged.

Data reproduction limits:

- Real audio, controlled MUSDB audio, open-license corpus audio and local listening clips are intentionally absent from git. Commands that need them require local data; see R6-003 and README “Local data setup”.
- Clean-clone commands that need no audio: `audio-lab mix-study --from-rows`, `audio-lab profiles`, `audio-lab full-report`, and the site build/check scripts use tracked JSON only. To rerun `open-study`, download the 50 FLAC files listed in `research/open/open-corpus.json` outside the repo, verify their SHA-256, and pass the folder with `--audio-root`; the manifest `batch` field (initial/expansion) is optional and defaults to `initial`; temp clips are deleted and output has no local paths.
- Archived UnCodec results cannot be regenerated from this repo; they are stored as evidence only.
- RuleNet checkpoints, the 115 Musopen training clips and the six real/open audio files stay local. The Musopen clips are listed with URLs, hashes and exclusions in `research/open/musopen-training-manifest.json`; the follow-up training/eval commands are in `research/experiments/rulenet-large.md` and `research/models/rulenet/README.md`.
- The low-band sweep's audio outputs and temporary configs are not stored. The tracked sweep JSON, the method in `research/reviews/low-band-experiments.md` and `presets/README.md` describe how to regenerate a band-weighted config (raw AAC first, rule blend second) once local audio is available.
- The old zip files are dated local snapshots, not public release artifacts.
- The site data and HTML can be rebuilt from tracked JSON alone; CI runs the Rust tests, the site checks and the audio gate.

---

## 8. Open questions and planned tests {#open-questions}

1. **Low-band branch closed on controlled and open-license data.** The six-song sweep stays archived as exploratory evidence; the predeclared 1000 Hz test failed on both metrics on 30 controlled tracks (Section 3.11) and failed on tone error on 50 independent open-license tracks (Section 3.12: ΔEW-LSD +0.0392 dB, track CI 0.0120 to 0.0592, group CI 0.0052 to 0.0615, 6/50 both wins; mean ΔSNR −0.134 dB, CIs include zero). Keep raw-AAC low band out of production; blind listening remains untested.
2. **Residual correlation and phase (H2–H4).** Exploratory diagnostics ran (Section 3.18): mean complex residual correlation +0.0229 overall (CI +0.0151 to +0.0347), per-band +0.0417, equal-power bound +2.90 dB and constrained scalar optimum +1.88 dB. H3's direction was reversed (+0.377 in 16–20 kHz versus +0.015 below 500 Hz), and H4's transient-minus-steady correlation includes zero. These are reference-informed diagnostics; next test whether correlated high-band errors or per-frame weighting yield anything on fresh platform copies. No promotion evidence.
3. **Mid/Side domain (H5).** Simple M/S fusion lost to L/R on both metrics: open ΔSNR −0.084 dB (group CI −0.155 to −0.044), 13/50 both; real ΔSNR −0.057 dB, 0/6 both. Next test hybrid or adaptive stereo rules only on fresh untouched copies; no promotion evidence.
4. **Independent rule confirmation (mixed so far).** The 50-track, 29-group open check now spans jazz, electronic, ambient, rock, hip-hop, pop, chamber, baroque and folk as well as orchestral, band and piano: fixed-profile MP3+Opus wins both on 30/50 with no confirmed mean SNR gain (median +0.445 dB) and only a track-level tone gain (group CI includes zero), while AAC ffmpeg + Opus wins both on 41/50 with a group-confirmed tone gain and mixed SNR. Repeat with independent platform copies, more groups and a larger predeclared corpus; the controlled leave-one-track-out replay (150/150 rows) and dev-only profile replay (75/75 choices) cover only the same 30 tracks.
5. **Cleared/open audio.** 50 open-license tracks (24 initial + 26 expansion) are tested via manifest only, kept outside git, with licenses, creators, URLs, batches and SHA-256 tracked. Consider playable demos only when license, attribution and hashes are tracked; the public site currently plays only synthetic CC0 audio.
6. **Listening tests.** No listener responses exist. Run loudness-matched A/B comparisons in randomized blind order across genres, with separate bass, transient, vocal and stereo-imaging questions, and test whether listeners can distinguish the frozen rule from the best single copy (R8). Metrics and SI-SDR are not proof of audible benefit.
7. **Independent real copies.** Different uploads, CD rips, remasters and genres; test start-offset and clip-window sensitivity.
8. **Model work: UnCodec is shelved; RuleNet is tracked but not promoted.** RuleNet is a no-generation, copy-only rule-set model with metric-feedback training and tracked code/results (Sections 3.14–3.15). The first run won held-out 128k clips but failed all six real platform songs on both metrics. The larger-data run added 115 public-domain Musopen clips and tested MLP, bounded rule-basis and frequency-convolution designs: proxies improved and real-song harm shrank, but no model beat the frozen rule on real songs; the bounded basis model was near-neutral on real songs. UnCodec's repo/history/HF account has no training-track list or archive, so it cannot supply the platform-copy data needed here. The multi-level test (Section 3.15) improved proxy clips but left real songs near-neutral; its mode and trust gates barely moved, and diagnostics showed its local weights hurt real-song tone while finer control resolution had only modest oracle headroom. A 259-extra-recording run using 144 open-license netlabel tracks and 115 Musopen clips raised held-out both-metric wins to 37/41 (34/38 without outliers), but real songs still lost tone (+0.0052 dB EW-LSD, 1/6 both); its split was later found not fully group-clean (32 Kimiko Ishizaka clips leaked into extra training). A post-hoc 0.25× output shrink, chosen after seeing the real songs, gave +0.090 dB SNR / −0.0027 dB EW-LSD (5/6 both; CIs exclude zero) and 40/41 held-out both; it is exploratory only. A wider network (hidden 384; 69,735 parameters) improved validation (−17.112 vs −17.075) and held-out both-metric wins to 38/41 (35/38 without outliers; +1.055 / −0.0260 dB) but still lost real-song tone full-model (+0.0054 dB EW-LSD, 1/6 both); with the same post-hoc 0.25× shrink it gave 5/6 both on real songs (+0.079 / −0.0025 dB) and 40/41 held-out both. After the split leak was fixed (25 validation entries from 19 groups; 50 extra clips held out), a predeclared shrink/augmentation/regularization test selected the clean baseline at scale 1.0 on validation only; on locked tests it reached +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both) but still lost real-song tone (+0.0035 dB EW-LSD worse, 1/6 both; EW-LSD CI includes zero). The next useful step is fresh platform copies (encoder/platform processing, loudness/limiting/clipping, cutoff changes, not only direct ffmpeg encodes) of open-license recordings with independent masters, then a predeclared test on those copies of winsorized inputs, metric-aligned teacher targets and a copy-only selector over a small safe ladder; every output bin must stay inside the span of the two input copies. Weights, real audio and residuals stay out of git. A codec-damage map diagnostic (Section 3.16) found large local oracle headroom but only a small blind map gain on the already-inspected 50 open clips; it needs a predeclared protocol on fresh platform copies or new recording groups before any candidate. TVLocal-38 (Section 3.17) added local time-varying weights, passed the locked U_direct mean thresholds but failed one group tone failure margin and had a locked-test block-count bug; it is not promoted and the corrected loop is unvalidated on locked data. The 2026-12-28 exploratory diagnostics (Section 3.18) show weak positive residual correlation overall and stronger correlation in 16–20 kHz, no H4 transient effect, worse simple Mid/Side results, larger rule gains on transient frames, and clipping risk in unguarded outputs; none is a listening test or promotion evidence.
9. **TVLocal-38 validation and a conservative candidate ladder.** Preserve the locked result and keep the locked test closed. Run the predeclared validation-only diagnostics (feature ablation, block duration, weight smoothness) and investigate why shuffled features retain much of the gain. Build fresh untouched platform-copy records with independent masters; predeclare a small safe candidate ladder with a conservative fallback to the frozen rule when no adjustment is confidently beneficial. Extra objective metrics (SI-SDR, transients, stereo preservation, peaks) and residual spectrogram panels are exploratory (Section 3.18) and enter no promotion decision.
10. **Site and data upkeep.** Rebuild `docs/data/` and `paper.html` from tracked JSON before publishing; keep the audio manifest and CI gate current; add cleared third-party lossless audio only with full attribution, license and hashes in a separate section.

---

## 9. Licenses, data policy, and contributions {#licenses}

- **Code:** MIT License (`LICENSE`), copyright 2026 Alec McCutcheon. Use, modify and redistribute with attribution.
- **Research text, docs, charts, tables and original data:** CC BY 4.0 (`LICENSE-CONTENT`). Give credit and link the license.
- **Project-generated synthetic test audio:** CC0 1.0 (`LICENSE-AUDIO`); third-party cleared audio would keep its own license and require a manifest entry.
- **Real-song audio is never published.** No real-song copies, clips or residuals are in git or on the Pages site. The public site uses metrics, charts and spectrograms for copyrighted test songs and reserves playable audio for synthetic or clearly cleared lossless test audio.
- **Public repo:** <https://github.com/AlecMcCutcheon/waveloom>. Agent review reports (R1–R8; not human peer review) are in `research/reviews/`; archived model studies remain in `experiments/studies/`; no model code or weights are part of the product.

## 10. Public site and sanitized data {#site}

The static site lives in `docs/` and is published with GitHub Pages from the `main` branch `/docs` folder: <https://alemccutcheon.github.io/waveloom/>. It loads no external fonts, scripts, trackers or CDN assets, and it works at 360 px wide with JavaScript off for reading and tables.

- **Pages:** home (`index.html`), this paper (`paper.html`), experiment timeline and deep dives (`experiments.html`), spectrogram gallery (`spectrograms.html`), data and definitions (`data.html`), cleared audio (`audio.html`), agent reviews (`reviews.html`) and limits/retests (`open-questions.html`). All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review; the reviews page states this explicitly.
- **Sanitized data:** `docs/data/*.json` is built from the tracked result files by `tools/build_site_data.py`. Local filesystem paths and raw audio path fields are removed; numeric values are unchanged. `summary.json` and `real.json` hold headline and per-song values; `lowband.json` holds the sweep; `studies.json` includes `open_set` from `research/experiments/open-set-results.json`; `bands.json`, `codec-profiles.json`, `audio-tests.json`, `reviews.json` and `methods.json` hold the rest. Open-license provenance (50 tracks, 29 groups, batches) is in `research/open/open-corpus.json`; yt-dlp format evidence is in `research/experiments/yt-dlp-formats.json` and is included in `summary.json` for the home-page expectations section. No open-license audio files are tracked or served.
- **Spectrograms:** `docs/assets/spectrograms/*.webp` are rendered images (1244×528 px output: 960×400 plot area plus axes and color legend; Hann window, linear 0–22 kHz, log display scale, 100 dB range, magma colormap, identical settings for every panel). Rule-blend WAVs were rendered to images locally and then deleted; no real-song audio is committed. The gallery also has 18 gain-matched residual magnitude panels (AAC, Opus and rule minus reference, fixed 0 to −100 dBFS scale) for the six real songs. The one track with a known reference decode error (`OrhLn2XjMa8`, near 71.9 s) is captioned on its gallery card.
- **Audio policy:** the only `<audio>` elements are on `audio.html`; the only hosted audio is the seven-file synthetic set under `docs/audio/synthetic/`, listed with license CC0 1.0, author, date, length and SHA-256 in `docs/audio/manifest.json`.
- **CI and checks:** `tools/check_site.py` verifies that every hosted audio file is listed in the manifest with a matching hash, that no `<audio>` element appears outside `audio.html`, that no local path patterns or external asset URLs appear in `docs/`, that internal links and data references resolve, and that each page carries the license and no-copyright-audio notice. `.github/workflows/ci.yml` runs `cargo test`, `cargo build --release` and the site checks.

*Corrections and new evidence are welcome as issues or pull requests. A finding that fails a retest is still a result worth keeping.*
