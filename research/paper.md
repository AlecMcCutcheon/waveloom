# WaveLoom: recovering quality from multiple lossy copies of audio

**Public research paper / project synthesis**
Repository: <https://github.com/AlecMcCutcheon/waveloom>
Date: 2026-12-25 · Snapshot base: initial public snapshot `ff93fec` plus merged review and CLI PRs

---

## Abstract

WaveLoom asks a narrow question with a practical goal: if several lossy copies of the same audio exist, can a reference-free algorithm combine them into something closer to the lossless master? The project began with simple waveform averaging and spectral blending, added alignment and metric checks, tuned a small rule for choosing the low-band and high-band sources, tested that rule on a controlled 30-track matrix and six real platform songs, then tested reference-free blend selection, spectral null tests, ViSQOL, an external neural restoration model (UnCodec), and a band-filtered hybrid.

The strongest repeatable result is modest but real on the tested data: the frozen simple rule blend beats the best single copy on both waveform SNR and tone error on all six full real songs tested (mean +1.06 dB SNR and −0.15 dB EW-LSD versus the best single copy). The rule is not a universal winner. Simple waveform averaging has higher SNR on average but worse tone error; a neural model did not beat the rule; and the largest raw-AAC-low-band gain found late in the project is an exploratory hypothesis that was tuned on the same six songs. Several reviewer findings show where the evidence is in-sample, undersized or missing data. This paper presents the progression, the disagreements, and the tests that still need to run.

---

## 1. Goal and research question

Given copies of one recording encoded by different lossy codecs or at different bitrates, can we estimate the original better than any single copy? The project tests two separate ideas:

1. **Blind combination:** combine copies without reading the lossless reference. This is the product direction.
2. **Measurement:** compare candidate outputs with the reference using full-band SNR and energy-weighted log-spectral distance (EW-LSD) up to 20 kHz.

The practical goal is to make a small Rust blender that takes copies and a versioned blend config, produces a WAV/FLAC, and has a plain average mode. The research goal is to understand when combining helps, when it hurts, and which codec differences make it possible.

The production baseline remains the **frozen simple rule blend**: spectral-weighted fusion of a low-bitrate AAC copy (fmt140) and an Opus copy (fmt251), with input order AAC then Opus. No model runs in the product.

---

## 2. Data and methods

### 2.1 Datasets

| Dataset | Size | What it is | Main limitation |
|---|---:|---|---|
| Controlled matrix | 30 MUSDB18-HQ tracks, first 20 s | Direct encodes across AAC (ffmpeg/FDK), Opus, MP3, Vorbis at 64–160 kbps plus lossless FLAC anchors; 570 lossy rows and 300 anchor rows | In-sample for the rule-family profiles; short clips; academic/non-commercial source audio |
| Real songs | 6 valid songs (1 rejected) | Full-song YouTube copies, rule pair fmt140 AAC + fmt251 Opus, with FLAC references | Single platform/master, six songs, known edit/decode caveats |
| Synthetic sample | 1 track, 12 s | Project-generated chords/noise/drums with lossy copies | Very small; useful as a playable demo, not as population evidence |
| Null-test clips | 6 songs, 30 s from 30–60 s | Aligned residuals and dense spectrograms against FLAC | Spectral magnitude only; no listening responses |

Real songs: `9f0iRfOBb6A` (Solo Dolo (Nightmare)), `OrhLn2XjMa8` (Bully), `RJzS9DuzalA` (Kaancepts 2), `U0jcdVHbgcM` (American Kids), `V2uscv1zIds` (Water (feat. ZOHARA)), `Y9CSY2Yu94Q` (Emergence). `zbcwKVOpeKM` was rejected because its reference matched fmt251 at SNR 50.34 dB and EW-LSD 0.02 dB: the FLAC was likely derived from that stream.

Known song caveats:

- `RJzS9DuzalA` (Kaancepts 2): streams start about 2.34 s before the reference; the aligner uses the overlap. Full-song baseline lag is −112,114 samples at 48 kHz (−2335.7 ms).
- `OrhLn2XjMa8` (Bully): the reference FLAC has a decode error around 71.9 s. Null-test clips at 30–60 s avoid it; full-song metrics need a warning.
- `U0jcdVHbgcM`: several mixing variants, especially model air-band injection and simple average, hurt tone error here.

### 2.2 Metrics and alignment

- **SNR gain dB:** full-band waveform SNR after alignment and one overall least-squares gain. Higher is better.
- **EW-LSD ≤20 kHz:** energy-weighted log-spectral distance from 0–20 kHz after the same alignment/gain. Lower is better. **It does not score content above 20 kHz.**
- **Cutoff Hz:** highest frequency within 60 dB of the strongest spectral bin. It is a bandwidth check, not a quality score.
- **Per-band metrics:** nine bands from Sub <60 Hz through Air 20–24 kHz.
- **Alignment:** FFT cross-correlation on a high-energy probe (12 s, search up to ±8 s), then crop to overlap and gain-match. Known real lags: `9f0iRfOBb6A` −13, `OrhLn2XjMa8` 0, `RJzS9DuzalA` −112114, `U0jcdVHbgcM` +544, `V2uscv1zIds` 0, `Y9CSY2Yu94Q` +503 samples.
- **Not in the main result files:** clipped-sample share, true peak, and SNR restricted to ≤20 kHz. Reviewers flagged this as a gap (MB-06).

### 2.3 Evaluation caution

A gain in SNR or EW-LSD is not proof of audible improvement. No listening responses have been collected. The controlled tracks are 20 s clips starting at 0 s; real null clips are 30 s from 30 s; full-song results use full length. Those windows are different and cannot be treated as interchangeable.

---

## 3. Progression of the work

This section is the history of what changed and why, rather than a list of isolated results.

### 3.1 Raw copies and the first blends

The starting point was raw lossy copies and two simple ideas: waveform average and spectral-weighted fusion. On the six full real songs the raw copies already showed the codec tradeoff:

| Copy / variant | Mean SNR dB | Mean EW-LSD ≤20k dB |
|---|---:|---:|
| Raw fmt140 AAC | 19.235 | 2.963 |
| Raw fmt251 Opus | 17.765 | 0.712 |
| Rule blend (fmt140 + fmt251) | **20.295** | **0.565** |

The raw AAC copy has higher waveform SNR on average than raw Opus on these six songs, while raw Opus has much lower tone error. This is the first evidence that the two codecs are doing different damage. It is also the reason the earliest rule assigned AAC to the low band and Opus to the high band.

The rule blend beat the best single copy on both metrics for 6/6 songs. Its mean edge over the best single copy was +1.06 dB SNR and −0.15 dB EW-LSD. Simple average was not uniformly better: it reached higher SNR but had worse tone error (for example, `U0jcdVHbgcM` went from raw Opus EW-LSD 1.016 to 1.339 under simple average, a −31.70% “recovery” relative to raw Opus).

### 3.2 Spectral blend versus simple average

The project initially treated spectral-weighted blending as the better method because it targets tone error. The larger controlled matrix showed the tradeoff clearly. Across 750 set/track pairs:

- Spectral-weighted minus simple average SNR: **−0.31 dB** (reported 95% CI [−0.32, −0.29]); spectral wins 16/750, average wins 734/750.
- Spectral-weighted minus simple average EW-LSD: **−0.04 dB** (reported 95% CI [−0.04, −0.04], negative is better); spectral wins 713/750.

So simple average is a strong waveform baseline, while spectral fusion is better on tone error. Calling either one the winner depends on the target metric. Reviewer R2 later flagged that the overall CI bootstraps 750 correlated rows as independent while there are only 30 tracks (MB-03); the direction is likely real, but the interval is too narrow.

The null-test residual run gave another view on 30 s clips. Relative to raw Opus, spectral blending was closer on mean absolute spectral error for 6/6 songs (+8.87% to +27.61% recovered) and on outside-±3 dB cell share for 6/6 (+14.46% to +39.45%). Simple average was closer on mean error for 5/6 (+18.55% to +27.79%), but worse on `RJzS9DuzalA` (−6.07%). Spectral had lower mean |Δ| on 4/6 songs; simple average had lower mean |Δ| on `U0jcdVHbgcM` and `Y9CSY2Yu94Q`.

### 3.3 Controlled matrix: codec differences are large and structured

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

### 3.4 Tuning the simple rule

The active rule is deliberately small: choose the available copy with the best low-band SNR for the low role, and the copy with the best higher-band EW-LSD for the high role, then apply spectral-weighted fusion. The rule uses only the copies that are available; it does not invent a missing format.

Controlled rule results (20 s clips, 30 tracks):

| Set | Chosen pair | SNR dB | ΔSNR vs best | SNR wins | EW-LSD | ΔLSD vs best | LSD wins |
|---|---|---:|---:|---:|---:|---:|---:|
| rule_all_128 | mp3_128 + opus_128 | 25.92 | +1.13 | 25/30 | 0.27 | −0.10 | 30/30 |
| rule_aac_ff_opus_128 | aac_ff_128 + opus_128 | 25.20 | +1.76 | 30/30 | 0.30 | −0.08 | 30/30 |
| rule_aac_fdk_opus_128 | aac_fdk_128 + opus_128 | 26.89 | −0.84 | 9/30 | 0.24 | −0.12 | 28/30 |
| rule_no_opus | mp3_128 + vorbis_128 | 25.62 | +0.87 | 23/30 | 0.44 | −0.11 | 27/30 |
| rule_mp3_opus | mp3_128 + opus_128 | 25.92 | +1.13 | 25/30 | 0.27 | −0.10 | 30/30 |

The FDK row is important: when FDK AAC is available, the rule improves tone error on 28/30 tracks but loses waveform SNR on 21/30. The rule is a tradeoff, not a promise to win every metric. The numbers also have a selection-leakage problem: the family profiles used to build the rule were trained on the same 30 tracks that evaluate it (MB-01). Until a leave-one-track-out or held-out profile test is run, the controlled table should be labelled **in-sample for family ordering**.

Other controlled mix sets showed that combining more codecs helps when the members are strong and carry different errors. For example, at 128 kbps:

- `all_five_128` (AAC ffmpeg + FDK + Opus + MP3 + Vorbis): mean 29.31 dB SNR, +1.58 dB vs best single, 26/30 SNR wins; EW-LSD 0.18, −0.18 dB, 29/30 wins.
- `triple_aacff_opus_mp3`: 27.15 dB SNR, +2.36 dB, 30/30 SNR wins; EW-LSD 0.24, −0.13 dB, 30/30.
- Weak-member sets can lose badly; mixing is not automatic. The same matrix also shows why absolute codec means are not directly comparable to the six real songs: the matrix uses direct encodes from clean references, not platform copies.

### 3.5 Real songs and the frozen rule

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

### 3.6 Reference-free selection (`refblend`)

`refblend` asked whether a selector could choose among 48–57 candidate blends per song without reading the FLAC reference. It used features from the copies (bitrate, cutoff, agreement, spectral fingerprints, leave-one-out blends), tuned 765 configs on the controlled dev split only, and evaluated on controlled test and six real songs. The study contains 66 dataset-song cases across **36 unique tracks** (30 controlled appear in both copy pools, plus 6 real).

| Set | Rule SNR / LSD | Selected SNR / LSD | Δ SNR / Δ LSD | Wins SNR/LSD/both |
|---|---:|---:|---:|---:|
| controlled128 test (n=15) | 25.982 / 0.269 | 29.622 / 0.201 | +3.639 / −0.068 | 15 / 14 / 14 |
| controlled_mixed test (n=15) | 25.268 / 0.296 | 25.490 / 0.282 | +0.222 / −0.014 | 15 / 15 / 15 |
| real, held out (n=6) | 20.986 / 0.465 | 21.017 / 0.460 | +0.032 / −0.005 | 4 / 4 / 3 |

The controlled gains were encouraging, but the real gains were tiny. Per-song real losses remained (`9f0iRfOBb6A` lost both metrics; `RJzS9DuzalA` lost tone; `Y9CSY2Yu94Q` lost SNR). Decision: keep the simple rule for real songs and keep `refblend` as a study tool. This was the first strong signal that complexity on 30 controlled clips did not transfer cleanly to real platform copies.

### 3.7 Null tests and perceptual estimates

The null-test page made alignment and residuals visible without pretending to be a listening test. Identical-file control passed: lag 0, zero nonzero samples. Cross-correlations after alignment were positive (0.9757–0.9987), and both blends beat raw Opus on SNR for 6/6 clips (spectral mean +2.54 dB; simple average mean +2.84 dB; simple average higher on all six). Spectral residual plus >20 kHz limits are documented in Section 2.

ViSQOL was run as an external perceptual estimate, not a substitute for listening. On 15 controlled MP3+Opus test tracks: raw MP3 4.10, raw Opus 4.48, spectral 4.48, simple average 4.47; spectral minus average +0.02, spectral minus Opus +0.01. On four older real AAC+Opus songs: raw AAC 4.10, raw Opus 4.60, spectral 4.61, average 4.55; spectral minus average +0.05, spectral minus Opus +0.01. Differences are small. AudioSR and earlier neural tests were removed from the active pipeline (AudioSR lost to the codec input on ViSQOL and collapsed stereo to mono).

### 3.8 UnCodec: powerful on raw AAC tone, not a rule-beater (shelved)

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

### 3.9 Filtered band hybrid and the raw-AAC-low discovery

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

The important turn is what did **not** help. Filtered model output alone did not beat the rule on both mean metrics. The model’s AAC output made the low band slightly worse; the model was only mildly useful as a 16–20 kHz air-band add-on, and that add-on hurt tone error on `U0jcdVHbgcM` (+0.060 dB in the rawlow1000_air row). The large gain came from using the **raw AAC copy** in the low band, where the rule blend had been diluting it with Opus. Raw AAC below 500 Hz gave +0.470 dB SNR and −0.013 dB EW-LSD (5/6 both wins); below 1000 Hz gave +0.541 / −0.014 (5/6). Adding model Opus air raised SNR slightly but reduced the tone gain because of U0.

This is an **exploratory hypothesis, not a production result**. Cutoffs 500 and 1000 Hz were chosen from the same six songs; only selected variants are archived in `uncodec_filtered.json`. Reviewer R2 (MB-02) correctly flags the need for the full cutoff sweep, leave-one-song-out selection, a predeclared cutoff rule, and a held-out cleared/open dataset before calling this a real improvement. Reviewer R1 confirmed the arithmetic of all seven rows matches the file.

---

## 4. What the data shows, with limits

1. **Combining different codecs can help.** The rule beats raw Opus on both metrics for all six full real songs and beats the best single copy on both metrics there. Cross-family controlled blends often beat the best single copy when members are strong and their errors differ.
2. **There is no single metric winner.** Simple waveform averaging wins SNR often (734/750 controlled pairs; 4.19 dB mean gain over Opus on `9f0iRfOBb6A`), while spectral blending wins EW-LSD (713/750). The rule is a tone-weighted compromise, not a universal best.
3. **Codec behavior is structured and repeatable in the matrix.** At 128 kbps, band SNR profiles differ substantially by codec family and encoder: low frequencies favor AAC (especially FDK in this matrix), high frequencies favor Opus for EW-LSD and Vorbis/AAC for 16–20 kHz SNR. This is not random per-song noise; it follows the codecs’ design choices. How far that generalizes beyond these 30 MUSDB18-HQ tracks and six real songs is still open.
4. **Neural restoration is not a drop-in win.** UnCodec improved raw AAC tone error but did not beat the rule on either average metric; blending before or after the model did not beat the rule on both means. Model outputs also add synthetic >20 kHz content that the tone metric ignores.
5. **The raw-AAC-low effect is promising but unproven.** It has the largest exploratory mean gain (+0.470 to +0.541 dB SNR with better mean EW-LSD), but tuning and evaluation used the same six songs. It needs the planned held-out low-band sweep.
6. **Small sample and missing controls.** Six real songs, one platform, one seed for the model, no listening responses, no clipping/true-peak fields in most results, and an Orh reference decode error. These limit public claims.

---

## 5. Why codecs differ: literature context

A detailed literature note with citations and hypotheses lives in `research/codec-literature.md`; this section gives the short version needed to interpret the results.

### 5.1 AAC-LC and Opus make different tradeoffs

- **AAC-LC** (YouTube fmt140 is ~128 kbps, 44.1 kHz) uses transform coding with psychoacoustic masking, joint stereo, intensity stereo at lower rates, and perceptual noise substitution for noise-like bands. Its typical artifacts include high-frequency loss, spectral holes, pre-echo around transients, and stereo-image change. The AAC encoder psychoacoustic model is not standardized; ffmpeg native and FDK AAC differ strongly, as the controlled table shows (cutoff 17,105 vs 15,489 Hz; SNR 21.20 vs 25.64 dB). Sources: Brandenburg, “MP3 and AAC Explained” (AES 1999); BBC R&D WHP 384 (2020); ETSI TS 126 403 v17.0.0 (2022).
- **Opus** at ~160 kbps (fmt251, 48 kHz) is fullband and uses CELT/SILK hybrid coding with short MDCTs, implicit per-band bit allocation, spectral folding for zero-bit high bands, collapse-prevention noise fill, and MS/intensity stereo handling. Its high band can sound plausible without matching the original waveform exactly. At ~160 kbps, intensity stereo is likely disabled (Xiph tuning notes it is turned off above about 130 kb/s effective rate for 20 ms frames), so stereo errors may differ structurally from AAC. Sources: RFC 6716 (2012); Valin, Terriberry & Montgomery, “High-Quality, Low-Delay Music Coding in the Opus Codec” (arXiv:1602.04845, 2013); Xiph Opus tuning wiki.
- **MP3 and Vorbis** have their own artifacts: MP3 zeroes quiet high-band content and has lower cutoffs at 128 kbps; Vorbis uses noise normalization and aggressive high-frequency stereo coupling. Sources: Xiph Vorbis stereo documentation; Hydrogenaudio knowledge base; controlled matrix.

### 5.2 Complementary errors and testable hypotheses

The controlled matrix supports the idea that different codecs put their errors in different places: AAC is stronger in low bands, Opus has wider bandwidth and lower high-band EW-LSD, and codec families disagree enough that blends can win. The wider literature has no direct peer-reviewed study of fusing two different perceptual codecs such as AAC and Opus; the closest work is multi-copy audio restoration (Sprechmann et al., ICASSP 2013), multi-copy averaging theory (gain depends on residual correlation), and multiple-description coding (a different encoder-side problem). That gap is part of WaveLoom’s contribution.

Five hypotheses follow from the literature and data; none is fully tested yet:

- **H1 — Bandwidth complementarity.** Most gain should appear above the AAC cutoff; Opus 16–20 kHz is largely folded/filled, so lower LSD there means plausible content, not exact recovery.
- **H2 — Residual correlation controls the SNR bound.** Uniform averaging of equal-power uncorrelated errors gives at most +3 dB; measure per-band correlation ρ between AAC−FLAC and Opus−FLAC.
- **H3 — Optimal weights are frequency-dependent.** ρ should be high where both are transparent (low bands) and lower where AAC makes holes and Opus folds spectra (high bands).
- **H4 — Transients are the hard case.** Pre-echo is window-shaped and correlated; test per-frame weighting and compare steady vs transient frames.
- **H5 — Mid/Side domain.** Blend in M/S or compare it with L/R; stereo side channels are starved differently by AAC and Opus, and L/R blending risks phase cancellation.

Citation marker: detailed URLs, source quality labels and uncertain claims are in `research/codec-literature.md` (companion literature review, planned/added alongside this paper).

---

## 6. Reviewer findings and corrections

Five independent reviewers audited the public snapshot. Their reports and machine-readable issue lists are under `research/reviews/`; this section records the most important corrections rather than hiding them.

- **Data integrity (R1):** numbers and baselines are internally consistent: the six-song rule baseline matches `experiments/real/results.json` to six decimals and lags match; UnCodec/filtered tables recompute exactly; mix/refblend/validation counts agree. High issue **DI-01**: `.gitignore` hid core result and manifest JSON files (`experiments/real/results.json`, listening manifests/answer keys, MUSDB manifests) from the public checkout. Fix: track the JSON/Markdown while keeping audio ignored. Also **DI-02** untracked profile results; **DI-03** listening pages are local-only but not labelled; **DI-04** UnCodec sections need “shelved” wording (this paper and site add it); **DI-05** two study schemas use `song` vs `id`; **DI-06** README profile count wording.
- **Methods and bias (R2):** **MB-01** rule family profiles and evaluation reuse the same 30 tracks (selection leakage); controlled rule tables should be marked in-sample until a leave-one-track-out/held-out rerun. **MB-02** filtered band cutoffs were tuned on the same six songs and only selected variants were archived; mark exploratory and run a full sweep with held-out selection. **MB-03** the overall 95% CI treats 750 correlated rows as independent; rescore with trust in the direction, but use a track-clustered bootstrap. **MB-04** “66 songs” in refblend is 66 dataset-song cases across 36 unique tracks. **MB-05** six real songs from one platform, 20 s controlled clips, no listening responses; soften population claims. **MB-06** full-band SNR versus ≤20 kHz EW-LSD mismatch, missing clipping/true-peak fields, and Orh reference error need explicit reporting. **MB-07** the old Python-era `AUDIT_AND_VALIDATION_PLAN.md` is stale and should be marked historical.
- **Architecture (R4):** the original code was one 10.8k-line binary with no library target; the blend pipeline was duplicated in `profiles.rs`; there was no config/band-weighted fusion. The merged CLI split adds `src/lib.rs`, production `audio-reconstruct` (`average`, `blend --config` with band-weighted configs), research `audio-lab`, and `presets/rule-v1.json` (PR #2, 11 passing tests per the implementation report). Remaining test gaps: audio I/O end-to-end, clipping, CLI errors, shared STFT/band tables.
- **Publication and audio (R5):** no audio bytes or model weights are tracked; 1,346 local audio files (~18.9 GB) are untracked. Risks: 46 tracked files contain local paths and four tracked HTML reports contain `<audio>` elements pointing to local files; do not publish them. `.gitignore` should ignore model weights and restrict `docs/audio` to cleared lossless audio plus manifest. Public site: no real-song playback; charts/spectrograms only; synthetic audio is generated from the project and can be used with CC0 license.
- **Reproducibility (R6):** clean-checkout `cargo test --offline` and `cargo build --release --offline` passed at the initial snapshot; key numbers trace to JSON. **R6-001** missing tracked source JSON (same as DI-01); **R6-002** `full-report` exited 0 with missing inputs and overwrote the tracked report with “0 valid real platform songs”; fix needed before public docs; **R6-003** local-data commands fail on clean checkout without audio/datasets/yt-dlp; **R6-006** small wording drift: UnCodec raw Opus gain is +0.302 dB (not +0.303), and cutoff range is 19.94–21.63 kHz (not only 20.6–21.6); **R6-007** model results are archive-only and not offline-regenerable. Old local zips are stale snapshots and should not be released untreated.

The review branches were merged as PRs #1, #3, #4, #5, #6; the CLI split was PR #2. Follow-up fixes for the listed issues are tracked separately and are not hidden by this paper.

---

## 7. Reproduction

Code uses Rust; audio decode/encode uses `ffmpeg`/`ffprobe`; platform ingest uses local `bin/yt-dlp` (not tracked).

```bash
# Build and test the current crate
cargo test --offline
cargo build --release --offline

# Production binary: frozen rule blend or plain average
./target/release/audio-reconstruct blend --config presets/rule-v1.json \
  song.fmt140.m4a song.fmt251.webm --out out.wav
./target/release/audio-reconstruct average song.fmt140.m4a song.fmt251.webm --out avg.wav

# Research tools
./target/release/audio-lab analyze song.fmt140.m4a
./target/release/audio-lab reconstruct --method spectral-weighted \
  --reference reference.flac --out blend.wav song.fmt140.m4a song.fmt251.webm
./target/release/audio-lab real-study
./target/release/audio-lab refblend --threads 8
./target/release/audio-lab full-report
```

Band-weighted configs use smooth crossover bands (`presets/README.md`); `presets/rule-v1.json` preserves the frozen spectral-weighted rule in input order AAC then Opus.

Data reproduction limits:

- Real audio, controlled MUSDB audio and local listening clips are intentionally absent from git. Commands needing them require a local data setup; see the review finding R6-003 and the repository setup notes.
- Archived UnCodec results cannot be regenerated from this repo; they are stored as evidence only.
- The old zip files are dated local snapshots, not public release artifacts.
- A clean checkout should rely on the tracked JSON results for audit; `tests`/scripts for full audio reproduction require local data and are documented separately.

---

## 8. Open questions and planned tests

1. **Low-band cutoff sweep.** Run every cutoff (100, 150, 250, 350, 500, 750, 1000, 1500, 2000 Hz) and crossover width on all six songs, archive failed variants, then test leave-one-song-out selection and a predeclared cutoff rule on a held-out cleared/open set. Check clipping/true peak and full-band versus ≤20 kHz SNR.
2. **Residual correlation.** Compute per-band and per-frame ρ between AAC−FLAC and Opus−FLAC; test H2–H4 (the 3 dB bound, frequency-dependent weights, transients).
3. **Mid/Side test.** Compare L/R and M/S blending for H5; check whether side-channel gains are real and phase-safe.
4. **Metric repairs.** Add clipping/peak fields, SNR≤20 kHz, and a note on Orh’s reference error; rerun controlled profiles with leave-one-track-out and cluster bootstrap by track.
5. **Cleared/open audio.** Add a small set of clearly licensed lossless music/voice recordings plus the project synthetic sample, kept separate from real-song results, so claims can be tested beyond six songs and the public site can offer lawful audio demos.
6. **Listening tests.** Collect blind responses for rule versus average versus band hybrid; metrics alone are not proof of audible benefit.
7. **Independent real copies.** Different uploads, CD rips, remasters and genres; test start-offset and clip-window sensitivity.
8. **Model work remains shelved.** Revisit only if a retrained model is compared against the rule with the same controls and no >20 kHz loophole.

---

## 9. Licenses, data policy, and contributions

- **Code:** MIT License (`LICENSE`), copyright 2026 Alec McCutcheon. Use, modify and redistribute with attribution.
- **Research text, docs, charts, tables and original data:** CC BY 4.0 (`LICENSE-CONTENT`). Give credit and link the license.
- **Project-generated synthetic test audio:** CC0 1.0 (`LICENSE-AUDIO`); third-party cleared audio would keep its own license and require a manifest entry.
- **Real-song audio is never published.** No real-song copies, clips or residuals are in git or on the Pages site. The public site uses metrics, charts and spectrograms for copyrighted test songs and reserves playable audio for synthetic or clearly cleared lossless test audio.
- **Public repo:** <https://github.com/AlecMcCutcheon/waveloom>. Reviewer reports are in `research/reviews/`; archived model studies remain in `experiments/studies/`; no model code or weights are part of the product.

*Corrections and new evidence are welcome as issues or pull requests. A finding that fails a retest is still a result worth keeping.*
