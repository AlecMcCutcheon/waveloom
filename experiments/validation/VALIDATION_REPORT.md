# Audio reconstruction validation and real-copy report

Generated: 2026-12-26T18:04:31Z (Rust pipeline, `audio-reconstruct full-report`)

This report is generated in Rust from the controlled 30-track matrix, the Rust codec profiles, 6 valid real platform songs (1 rejected reference(s)), and the mixed-encoding studies. AudioSR is removed from the active pipeline.

## Executive summary

- **Rule choices replayed with leave-one-track-out profiles.** Stored rule rows match replayed `select_copies` choices on 150/150 rows (30 folds, all matched: true). Each track is excluded from its own matched-128 family statistics (MB-01).
- **Dev-only profiles pick the same test-track choices.** With matched-128 family stats built from the 15 dev tracks only (285 entries, no test-track data), the rule replay matches 75/75 locked test-track rule rows. Dev-only family order: low band `mp3 > aac > vorbis > opus`; tone `opus > vorbis > mp3 > aac` (MB-01 follow-up).
- **Rule picks from the encodings that are available.** With all five 128k family copies available, it chose **mp3_128+opus_128 x30**; with only AAC + Opus, it chose **aac_ff_128+opus_128 x30**. The highest low-band-SNR family gets the low role. A different family with the lowest EW-LSD ≤20k (tone error) gets the high role.
- **Controlled MP3 + Opus test (30 tracks, 20 s clips):** spectral-weighted SNR 25.92 dB (Δ +1.13 dB vs best single), EW-LSD 0.27 dB (Δ -0.10 dB), SNR beats best single on 25/30 tracks.
- **Controlled YouTube-like pool (AAC ffmpeg + Opus):** SNR 25.20 dB (Δ +1.76 dB), EW-LSD 0.30 dB (Δ -0.08 dB), SNR wins 30/30. This explains the old report: AAC + Opus was the only pair supplied to that test, not a failure of the rule.
- **Spectral-weighted is not a clear win over a simple average.** Across 750 paired set/track tests (30 tracks), spectral-weighted minus waveform-average is ΔSNR -0.31 dB (track-clustered 95% CI [-0.35, -0.27]) and ΔEW-LSD -0.04 dB (track-clustered 95% CI [-0.06, -0.03]; negative is better). Row-level CIs are kept in the JSON; use the track-clustered CIs for inference. Use the tradeoff, not a single “better” label.
- **ViSQOL (30 s window, external measurement):** spectral-weighted minus simple average is +0.02 MOS on 15 controlled test tracks (MP3+Opus rule pair; wins 7/15 (ties 0)) and +0.05 MOS on 4 valid real songs in the ViSQOL subset (AAC+Opus; wins 4/4 (ties 0)). Positive means spectral-weighted scored higher.
- **Blind listening test is ready, but no one has taken it yet.** `experiments/listening/index.html` has 6 tracks × 15 s A/B blind clips plus reference and a separate answer key.
- **Real platform copies (6 songs):** the rule pair (AAC + Opus, highest bitrate in each family) beats the best single copy on SNR for 6/6 songs and EW-LSD for 6/6 songs. Simple average beats the best single on SNR for 6/6 and EW-LSD for 5/6.
- **Raw rule-blend outputs exceed full scale on 6/6 real songs.** Worst raw true peak 2.92 dBFS; highest share of samples above 0.99 is 0.2874%. Production `audio-reconstruct` scales peaks above 0.99 to 0.98 before writing; SNR and EW-LSD are gain-invariant, so the table is unchanged by that scalar guard.
- **Rejected bad reference(s), not used:** `zbcwKVOpeKM` (The Recipe (Bonus Track)): Compressed copy fmt251 matches the reference at SNR 50.34 dB and EW-LSD 0.02 dB. The FLAC is likely derived from this stream, not an independent lossless master. These folders are moved to `experiments/real_rejected/` and are excluded from real-song counts, profiles, and fusions.
- **Caveats kept visible:** the controlled test is a best-case direct-encode setup. Real streams from the same YouTube video may be re-encodes of one master, and one valid song differs in start offset and length. A FLAC that matches a stream too closely is rejected as a leaked/bad reference. Cutoff is a bandwidth indicator, not a quality score. No listener responses have been collected yet; a blind A/B page is generated and ready.

## 1. Controlled validation matrix (recomputed in Rust)

- 30 tracks, 570 lossy rows, 300 FLAC-anchor rows. Matrix: 19 lossy variants and 10 downsampled FLAC anchors per track.
- Each codec is compared at its measured file bitrate. AAC ffmpeg and AAC FDK are kept separate. At 128k, the family values below are matched by nominal bitrate, not averaged over different bitrate mixes.

### Matched nominal 128 kbps

| variant | actual kbps | SNR dB | EW-LSD ≤20k | EW-LSD ≤16k | cutoff Hz | side SNR | onset SNR |
|---|---|---|---|---|---|---|---|
| aac_ff_128 | 131.6 | 21.20 | 0.91 | 0.53 | 17105 | 14.84 | 23.77 |
| aac_fdk_128 | 129.5 | 25.64 | 1.22 | 0.55 | 15489 | 19.28 | 28.33 |
| opus_128 | 131.7 | 20.89 | 0.45 | 0.43 | 19488 | 13.93 | 23.60 |
| mp3_128 | 128.0 | 22.97 | 1.01 | 0.43 | 16373 | 16.92 | 26.02 |
| vorbis_128 | 118.1 | 20.65 | 0.63 | 0.52 | 18492 | 13.78 | 23.04 |

| group | SNR min | SNR max | SNR spread | EW-LSD min | EW-LSD max | EW-LSD spread | cutoff min | cutoff max | cutoff spread |
|---|---|---|---|---|---|---|---|---|---|
| 128k spread | 20.65 | 25.64 | 4.98 | 0.45 | 1.22 | 0.77 | 15489 | 19488 | 3999 |

### Matched nominal 160 kbps

| variant | actual kbps | SNR dB | EW-LSD ≤20k | EW-LSD ≤16k | cutoff Hz | side SNR | onset SNR |
|---|---|---|---|---|---|---|---|
| aac_ff_160 | 164.3 | 24.19 | 0.64 | 0.37 | 17951 | 17.74 | 26.79 |
| aac_fdk_160 | 161.5 | 28.01 | 1.03 | 0.21 | 16071 | 21.60 | 30.51 |
| opus_160 | 164.8 | 22.42 | 0.36 | 0.36 | 19039 | 15.53 | 25.00 |
| mp3_160 | 160.1 | 26.03 | 0.75 | 0.27 | 16972 | 19.37 | 29.41 |
| vorbis_160 | 145.5 | 22.33 | 0.45 | 0.43 | 19117 | 15.41 | 24.71 |

| group | SNR min | SNR max | SNR spread | EW-LSD min | EW-LSD max | EW-LSD spread | cutoff min | cutoff max | cutoff spread |
|---|---|---|---|---|---|---|---|---|---|
| 160k spread | 22.33 | 28.01 | 5.68 | 0.36 | 1.03 | 0.67 | 16071 | 19117 | 3046 |

### Lossless FLAC anchors (downsampled only)

| anchor | file kbps | SNR dB | EW-LSD ≤20k | EW-LSD ≤16k | cutoff Hz | side SNR | onset SNR |
|---|---|---|---|---|---|---|---|
| flac_44100 | 795.7 | 150.00 | 0.00 | 0.00 | 19660 | 150.00 | 150.00 |
| flac_22050 | 454.4 | 28.11 | 3.29 | 3.01 | 11798 | 27.74 | 31.73 |
| flac_16000 | 343.7 | 23.37 | 6.39 | 6.23 | 8670 | 23.45 | 26.73 |
| flac_11025 | 249.8 | 20.19 | 9.94 | 9.79 | 6027 | 20.21 | 23.11 |
| flac_8000 | 188.2 | 17.85 | 13.11 | 13.00 | 4436 | 17.41 | 20.21 |
| flac_7000 | 165.5 | 16.71 | 14.72 | 14.61 | 3877 | 16.15 | 19.03 |
| flac_6000 | 143.6 | 15.51 | 17.05 | 16.96 | 3355 | 14.68 | 17.81 |
| flac_5000 | 121.0 | 13.91 | 20.15 | 20.06 | 2799 | 12.94 | 16.24 |
| flac_4000 | 97.6 | 12.22 | 24.69 | 24.62 | 2251 | 10.72 | 14.42 |
| flac_3000 | 73.8 | 10.41 | 30.25 | 30.19 | 1698 | 8.74 | 13.00 |

FLAC anchors separate bandwidth loss from codec noise. A downsample-only file can have much worse SNR and EW-LSD at a similar file size than a lossy codec at the same bitrate.

## 2. Codec profiles and selection rule

- Active profile: `experiments/profiles/profiles.json` (600 entries, 36 tracks, sha `94229c6a7560`).
- Matched-128 controlled family profiles are used for selection so bitrate mix cannot bias the ranking. AAC ffmpeg and AAC FDK are reported separately below.

- Low-band family order (matched 128k): mp3 > aac > vorbis > opus.
- Tone-error family order (EW-LSD ≤20k, lowest first; matched 128k): opus > vorbis > mp3 > aac.
### Family profiles at matched 128k

| family | entries | low-band SNR dB | EW-LSD ≤20k | cutoff Hz | SNR dB | kbps |
|---|---|---|---|---|---|---|
| mp3 | 30 | 30.5 | 1.01 | 16373 | 22.97 | 128.0 |
| aac | 60 | 30.2 | 1.06 | 16297 | 23.42 | 130.6 |
| vorbis | 30 | 27.0 | 0.63 | 18492 | 20.65 | 118.1 |
| opus | 30 | 23.9 | 0.45 | 19488 | 20.89 | 131.7 |

### Encoder profiles at matched 128k

| encoder | entries | low-band SNR dB | EW-LSD ≤20k | cutoff Hz | SNR dB |
|---|---|---|---|---|---|
| aac|ffmpeg_aac | 30 | 26.4 | 0.91 | 17105 | 21.20 |
| aac|libfdk_aac | 30 | 34.0 | 1.22 | 15489 | 25.64 |
| mp3|libmp3lame | 30 | 30.5 | 1.01 | 16373 | 22.97 |
| opus|libopus | 30 | 23.9 | 0.45 | 19488 | 20.89 |
| vorbis|libvorbis | 30 | 27.0 | 0.63 | 18492 | 20.65 |

### Real platform copy profiles (included in the production profile)

| family | entries | low-band SNR dB | EW-LSD ≤20k | cutoff Hz | SNR dB | kbps |
|---|---|---|---|---|---|---|
| aac | 12 | 28.0 | 3.23 | 15998 | 15.79 | 88.0 |
| opus | 18 | 19.9 | 1.27 | 19397 | 14.17 | 84.5 |

**Rule:** among the encodings that are available, pick the family with the highest matched-128 low-band SNR for the low role. Then pick a different available family with the lowest matched-128 EW-LSD ≤20k for the high role. Use the highest-bitrate copy from each family and fuse with `spectral-weighted`. Turn off the rule cleanly when only one family is available (no fusion). The old rule used widest cutoff; cutoff is still listed as a bandwidth check only, because cutoff does not measure sound quality and can be higher at low Opus bitrates.

## 3. Exact-rule and mixed-encoding tests

Controlled matrix test: 30 tracks, first 20 s per track, 25 sets × 2 fusion methods. Each set is a different mix of encodings that are present or missing. Wins compare fusion to the best single encoding inside the same set.

### Exact rule tested on different availability pools

| set | availability | chosen pair ×tracks | SNR | ΔSNR vs best | SNR wins | EW-LSD | ΔLSD vs best | LSD wins |
|---|---|---|---|---|---|---|---|---|
| rule_all_128 | All five 128k family copies available; rule should pick MP3 + Opus | mp3_128+opus_128 ×30 | 25.92 | +1.13 | 25/30 | 0.27 | -0.10 | 30/30 |
| rule_aac_ff_opus_128 | Only ffmpeg AAC + Opus available (YouTube-like pool) | aac_ff_128+opus_128 ×30 | 25.20 | +1.76 | 30/30 | 0.30 | -0.08 | 30/30 |
| rule_aac_fdk_opus_128 | Only FDK AAC + Opus available | aac_fdk_128+opus_128 ×30 | 26.89 | -0.84 | 9/30 | 0.24 | -0.12 | 28/30 |
| rule_no_opus | Opus missing; rule should pick MP3 + Vorbis | mp3_128+vorbis_128 ×30 | 25.62 | +0.87 | 23/30 | 0.44 | -0.11 | 27/30 |
| rule_mp3_opus | MP3 + Opus available | mp3_128+opus_128 ×30 | 25.92 | +1.13 | 25/30 | 0.27 | -0.10 | 30/30 |

This verifies the end-to-end selection. The old report's `aac: 30` came from a test that supplied only AAC and Opus copies, so the rule could not choose MP3. When FDK AAC is one of the two available families, the rule still improves tone (28/30) but not SNR (9/30): FDK's single-copy waveform SNR is already high, so the rule is a tone/band split, not a promise to win every metric.

### Rule sets by locked split (spectral-weighted)

| set | split | tracks | SNR | ΔSNR vs best | SNR wins | EW-LSD | ΔLSD vs best | LSD wins |
|---|---|---|---|---|---|---|---|---|
| rule_all_128 | dev | 15 | 25.86 | +1.17 | 12/15 | 0.28 | -0.09 | 15/15 |
| rule_all_128 | test | 15 | 25.98 | +1.10 | 13/15 | 0.27 | -0.10 | 15/15 |
| rule_aac_ff_opus_128 | dev | 15 | 25.13 | +1.60 | 15/15 | 0.30 | -0.08 | 15/15 |
| rule_aac_ff_opus_128 | test | 15 | 25.27 | +1.92 | 15/15 | 0.30 | -0.08 | 15/15 |
| rule_aac_fdk_opus_128 | dev | 15 | 26.75 | -0.67 | 6/15 | 0.25 | -0.12 | 14/15 |
| rule_aac_fdk_opus_128 | test | 15 | 27.02 | -1.02 | 3/15 | 0.24 | -0.12 | 14/15 |
| rule_no_opus | dev | 15 | 25.43 | +0.74 | 11/15 | 0.49 | -0.11 | 13/15 |
| rule_no_opus | test | 15 | 25.80 | +1.00 | 12/15 | 0.39 | -0.11 | 14/15 |
| rule_mp3_opus | dev | 15 | 25.86 | +1.17 | 12/15 | 0.28 | -0.09 | 15/15 |
| rule_mp3_opus | test | 15 | 25.98 | +1.10 | 13/15 | 0.27 | -0.10 | 15/15 |

Dev and test splits each hold 15 tracks. Test rows are the locked test split; family profiles never use the target track, and the dev-only replay above checks that dev-track profiles alone select the same test-track pairs. The split is internal to the same 30-track corpus, so it is not external confirmation.

### When mixing helps: all controlled sets (spectral-weighted)

| set | kind | members | SNR | ΔSNR vs best | SNR wins | EW-LSD | ΔLSD vs best | LSD wins | cutoff Hz |
|---|---|---|---|---|---|---|---|---|---|
| rule_all_128 | exact_rule | aac_ff_128+aac_fdk_128+opus_128+mp3_128+vorbis_128 | 25.92 | +1.13 | 25/30 | 0.27 | -0.10 | 30/30 | 18340 |
| rule_aac_ff_opus_128 | exact_rule | aac_ff_128+opus_128 | 25.20 | +1.76 | 30/30 | 0.30 | -0.08 | 30/30 | 18316 |
| rule_aac_fdk_opus_128 | exact_rule | aac_fdk_128+opus_128 | 26.89 | -0.84 | 9/30 | 0.24 | -0.12 | 28/30 | 18323 |
| rule_no_opus | exact_rule | aac_ff_128+mp3_128+vorbis_128 | 25.62 | +0.87 | 23/30 | 0.44 | -0.11 | 27/30 | 17327 |
| rule_mp3_opus | exact_rule | mp3_128+opus_128 | 25.92 | +1.13 | 25/30 | 0.27 | -0.10 | 30/30 | 18340 |
| pair_aacff_mp3 | cross_pair | aac_ff_128+mp3_128 | 26.07 | +1.34 | 29/30 | 0.69 | -0.10 | 30/30 | 16098 |
| pair_aacff_vorbis | cross_pair | aac_ff_128+vorbis_128 | 24.91 | +1.67 | 28/30 | 0.46 | -0.11 | 29/30 | 17234 |
| pair_aacfdk_mp3 | cross_pair | aac_fdk_128+mp3_128 | 28.52 | +0.79 | 26/30 | 0.80 | -0.10 | 29/30 | 15134 |
| pair_aacfdk_vorbis | cross_pair | aac_fdk_128+vorbis_128 | 26.65 | -1.08 | 12/30 | 0.42 | -0.12 | 27/30 | 17315 |
| pair_opus_vorbis | cross_pair | opus_128+vorbis_128 | 24.98 | +2.14 | 30/30 | 0.29 | -0.09 | 30/30 | 18309 |
| pair_mp3_vorbis | cross_pair | mp3_128+vorbis_128 | 25.62 | +0.87 | 23/30 | 0.44 | -0.11 | 27/30 | 17327 |
| same_aac_ff_fdk | same_family | aac_ff_128+aac_fdk_128 | 27.04 | -0.69 | 6/30 | 0.69 | -0.09 | 27/30 | 16106 |
| same_aacff_64_128 | same_family | aac_ff_64+aac_ff_128 | 19.55 | -3.26 | 0/30 | 0.96 | +0.13 | 0/30 | 16082 |
| same_opus_64_128 | same_family | opus_64+opus_128 | 21.19 | -1.45 | 0/30 | 0.44 | +0.06 | 0/30 | 18509 |
| same_opus_128_160 | same_family | opus_128+opus_160 | 24.98 | +0.81 | 29/30 | 0.26 | -0.04 | 30/30 | 18252 |
| mix_aacff64_opus128 | mixed_bitrate | aac_ff_64+opus_128 | 19.69 | -2.95 | 0/30 | 0.60 | +0.22 | 0/30 | 18336 |
| mix_aacff128_opus64 | mixed_bitrate | aac_ff_128+opus_64 | 21.40 | -1.42 | 5/30 | 0.46 | -0.17 | 25/30 | 18423 |
| mix_aacfdk128_opus64 | mixed_bitrate | aac_fdk_128+opus_64 | 22.08 | -5.65 | 0/30 | 0.43 | -0.18 | 21/30 | 18102 |
| mix_aacff128_opus160 | mixed_bitrate | aac_ff_128+opus_160 | 26.05 | +1.53 | 29/30 | 0.27 | -0.03 | 26/30 | 17760 |
| triple_aacff_opus_mp3 | multi_codec | aac_ff_128+opus_128+mp3_128 | 27.15 | +2.36 | 30/30 | 0.24 | -0.13 | 30/30 | 18338 |
| triple_aacff_opus_vorbis | multi_codec | aac_ff_128+opus_128+vorbis_128 | 26.53 | +2.97 | 30/30 | 0.25 | -0.13 | 30/30 | 18312 |
| triple_aacfdk_opus_mp3 | multi_codec | aac_fdk_128+opus_128+mp3_128 | 28.35 | +0.62 | 20/30 | 0.21 | -0.15 | 30/30 | 18340 |
| quad_aacff_opus_mp3_vorbis | multi_codec | aac_ff_128+opus_128+mp3_128+vorbis_128 | 27.93 | +3.13 | 29/30 | 0.21 | -0.16 | 30/30 | 18364 |
| quad_aacfdk_opus_mp3_vorbis | multi_codec | aac_fdk_128+opus_128+mp3_128+vorbis_128 | 28.76 | +1.03 | 22/30 | 0.19 | -0.17 | 29/30 | 18325 |
| all_five_128 | multi_codec | aac_ff_128+aac_fdk_128+opus_128+mp3_128+vorbis_128 | 29.31 | +1.58 | 26/30 | 0.18 | -0.18 | 29/30 | 18314 |

A negative ΔSNR or ΔLSD means fusion is worse than the best single copy in that set. Compare cross-family sets with same-family and low-bitrate mixed sets: mixing helps most when the copies carry different codec errors and all members are reasonably strong; it can lose when one member is weak or when a member already matches the reference closely.

### Spectral-weighted versus simple average

| metric | mean spectral − avg | row-level 95% CI | track-clustered 95% CI | spectral wins | avg wins | pairs |
|---|---|---|---|---|---|---|
| SNR dB (positive = spectral better) | -0.31 | [-0.32, -0.29] | [-0.35, -0.27] | 16 | 734 | 750 |
| EW-LSD ≤20k (negative = spectral better) | -0.04 | [-0.04, -0.04] | [-0.06, -0.03] | 713 | 37 | 750 |

Row-level CIs treat the correlated set/track rows as independent; the track-clustered CI resamples the 30 tracks and is the one to trust (MB-03).

| set | pairs | ΔSNR spectral−avg | SNR wins spec/avg | ΔLSD spectral−avg | LSD row-level 95% CI | LSD wins spec/avg |
|---|---|---|---|---|---|---|
| all_five_128 | 30 | -0.38 | 0/30 | -0.06 | [-0.08, -0.03] | 30/0 |
| mix_aacfdk128_opus64 | 30 | -0.52 | 0/30 | -0.04 | [-0.06, -0.02] | 27/3 |
| mix_aacff128_opus160 | 30 | -0.19 | 2/28 | -0.03 | [-0.04, -0.02] | 28/2 |
| mix_aacff128_opus64 | 30 | -0.50 | 0/30 | -0.04 | [-0.05, -0.02] | 27/3 |
| mix_aacff64_opus128 | 30 | -0.28 | 0/30 | -0.11 | [-0.14, -0.08] | 30/0 |
| pair_aacfdk_mp3 | 30 | -0.13 | 4/26 | -0.05 | [-0.07, -0.03] | 30/0 |
| pair_aacfdk_vorbis | 30 | -0.11 | 6/24 | -0.04 | [-0.05, -0.03] | 30/0 |
| pair_aacff_mp3 | 30 | -0.31 | 0/30 | -0.04 | [-0.06, -0.03] | 30/0 |
| pair_aacff_vorbis | 30 | -0.23 | 0/30 | -0.04 | [-0.05, -0.03] | 30/0 |
| pair_mp3_vorbis | 30 | -0.27 | 0/30 | -0.03 | [-0.04, -0.02] | 30/0 |
| pair_opus_vorbis | 30 | -0.24 | 0/30 | -0.02 | [-0.03, -0.01] | 30/0 |
| quad_aacfdk_opus_mp3_vorbis | 30 | -0.37 | 0/30 | -0.05 | [-0.07, -0.03] | 30/0 |
| quad_aacff_opus_mp3_vorbis | 30 | -0.42 | 0/30 | -0.04 | [-0.06, -0.02] | 30/0 |
| rule_aac_fdk_opus_128 | 30 | -0.28 | 1/29 | -0.03 | [-0.05, -0.02] | 29/1 |
| rule_aac_ff_opus_128 | 30 | -0.30 | 0/30 | -0.03 | [-0.05, -0.02] | 28/2 |
| rule_all_128 | 30 | -0.34 | 0/30 | -0.02 | [-0.04, -0.01] | 27/3 |
| rule_mp3_opus | 30 | -0.34 | 0/30 | -0.02 | [-0.04, -0.01] | 27/3 |
| rule_no_opus | 30 | -0.27 | 0/30 | -0.03 | [-0.04, -0.02] | 30/0 |
| same_aac_ff_fdk | 30 | -0.18 | 2/28 | -0.03 | [-0.04, -0.02] | 29/1 |
| same_aacff_64_128 | 30 | -0.32 | 1/29 | -0.09 | [-0.11, -0.07] | 30/0 |
| same_opus_128_160 | 30 | -0.15 | 0/30 | -0.01 | [-0.02, -0.00] | 23/7 |
| same_opus_64_128 | 30 | -0.38 | 0/30 | -0.02 | [-0.04, -0.01] | 24/6 |
| triple_aacfdk_opus_mp3 | 30 | -0.41 | 0/30 | -0.05 | [-0.08, -0.03] | 27/3 |
| triple_aacff_opus_mp3 | 30 | -0.45 | 0/30 | -0.04 | [-0.07, -0.03] | 27/3 |
| triple_aacff_opus_vorbis | 30 | -0.34 | 0/30 | -0.03 | [-0.05, -0.02] | 30/0 |

### Synthetic sample (non-real, 12 s)

| set | chosen pair | SNR | ΔSNR vs best | EW-LSD | ΔLSD vs best |
|---|---|---|---|---|---|
| rule_all_128 | mp3_128+opus_128 ×1 | 26.22 | -0.60 | 0.18 | -0.02 |
| rule_aac_ff_opus_128 | aac_ff_128+opus_128 ×1 | 26.44 | -0.60 | 0.17 | -0.03 |
| rule_aac_fdk_opus_128 | aac_fdk_128+opus_128 ×1 | 26.55 | -1.64 | 0.17 | -0.03 |
| rule_no_opus | mp3_128+vorbis_128 ×1 | 27.54 | +0.72 | 0.57 | -0.02 |
| rule_mp3_opus | mp3_128+opus_128 ×1 | 26.22 | -0.60 | 0.18 | -0.02 |

Synthetic paired spectral − average: ΔSNR -0.35 dB, ΔEW-LSD -0.08 dB.

## 4. Real platform songs (6 valid, 1 rejected reference(s))

Each song is in its own folder under `experiments/real/<id>/` with a copied `reference.flac` and unmodified yt-dlp streams in `copies/`. Every reference is checked against the copies before fusion. A reference that matches a compressed copy too closely is treated as a bad reference: the song is moved to `experiments/real_rejected/` and excluded from all counts and profiles.

### Rejected references (not used)

| song | title | copies | closest stream | SNR dB | EW-LSD ≤20k | why rejected |
|---|---|---|---|---|---|---|
| zbcwKVOpeKM | The Recipe (Bonus Track) | 5 | fmt251 | 50.34 | 0.02 | Compressed copy fmt251 matches the reference at SNR 50.34 dB and EW-LSD 0.02 dB. The FLAC is likely derived from this stream, not an independent lossless master. |

### Downloaded copies

| song | fmt | family | profile | kbps | SNR dB | EW-LSD ≤20k | cutoff Hz | side SNR |
|---|---|---|---|---|---|---|---|---|
| 9f0iRfOBb6A | 251 | opus |  | 146.3 | 22.09 | 0.34 | 19969 | 15.78 |
| 9f0iRfOBb6A | 140 | aac | LC | 128.0 | 25.56 | 0.75 | 15750 | 19.42 |
| 9f0iRfOBb6A | 250 | opus |  | 74.7 | 16.61 | 0.72 | 19969 | 9.89 |
| 9f0iRfOBb6A | 249 | opus |  | 56.5 | 14.87 | 1.04 | 20016 | 8.16 |
| 9f0iRfOBb6A | 139 | aac | HE-AAC | 48.0 | 16.22 | 1.26 | 16219 | 11.48 |
| OrhLn2XjMa8 | 140 | aac | LC | 128.0 | 17.47 | 1.27 | 15773 | 15.33 |
| OrhLn2XjMa8 | 251 | opus |  | 126.9 | 16.38 | 0.81 | 20016 | 14.12 |
| OrhLn2XjMa8 | 250 | opus |  | 63.1 | 10.61 | 1.70 | 20039 | 8.22 |
| OrhLn2XjMa8 | 139 | aac | HE-AAC | 48.0 | 10.44 | 2.40 | 16242 | 8.71 |
| OrhLn2XjMa8 | 249 | opus |  | 47.4 | 9.21 | 2.66 | 20039 | 6.96 |
| RJzS9DuzalA | 140 | aac | LC | 128.0 | 17.91 | 1.98 | 15773 | 10.77 |
| RJzS9DuzalA | 251 | opus |  | 126.9 | 17.64 | 1.01 | 20016 | 9.41 |
| RJzS9DuzalA | 250 | opus |  | 64.9 | 14.68 | 1.35 | 20039 | 6.48 |
| RJzS9DuzalA | 249 | opus |  | 50.4 | 13.27 | 1.61 | 20062 | 5.78 |
| RJzS9DuzalA | 139 | aac | HE-AAC | 48.0 | 13.17 | 2.39 | 16242 | 7.44 |
| U0jcdVHbgcM | 251 | opus |  | 136.4 | 13.05 | 1.02 | 20414 | 8.57 |
| U0jcdVHbgcM | 140 | aac | LC | 128.0 | 13.48 | 11.90 | 15961 | 9.21 |
| U0jcdVHbgcM | 250 | opus |  | 69.4 | 9.93 | 1.69 | 20414 | 5.22 |
| U0jcdVHbgcM | 249 | opus |  | 52.6 | 8.90 | 1.98 | 20391 | 4.38 |
| U0jcdVHbgcM | 139 | aac | HE-AAC | 48.0 | 9.54 | 11.35 | 16289 | 5.56 |
| V2uscv1zIds | 251 | opus |  | 131.8 | 20.26 | 0.42 | 19992 | 12.91 |
| V2uscv1zIds | 140 | aac | LC | 128.0 | 23.07 | 1.17 | 15750 | 15.17 |
| V2uscv1zIds | 250 | opus |  | 66.7 | 15.24 | 0.95 | 19992 | 7.40 |
| V2uscv1zIds | 249 | opus |  | 50.5 | 13.74 | 1.21 | 20016 | 6.23 |
| V2uscv1zIds | 139 | aac | HE-AAC | 48.0 | 14.25 | 1.71 | 16195 | 7.99 |
| Y9CSY2Yu94Q | 251 | opus |  | 135.8 | 17.17 | 0.67 | 16523 | 13.59 |
| Y9CSY2Yu94Q | 140 | aac | LC | 128.0 | 17.93 | 0.71 | 15656 | 14.23 |
| Y9CSY2Yu94Q | 250 | opus |  | 68.6 | 11.33 | 1.60 | 15609 | 7.51 |
| Y9CSY2Yu94Q | 249 | opus |  | 51.9 | 10.13 | 2.05 | 15633 | 6.31 |
| Y9CSY2Yu94Q | 139 | aac | HE-AAC | 48.0 | 10.47 | 1.84 | 16125 | 7.15 |

### Rule and fusion results

| song | rule-selected copies | best single SNR (fmt) | best single EW-LSD (fmt) | rule spectral SNR (Δbest) | rule spectral EW-LSD (Δbest) | rule avg SNR (Δbest) | rule avg EW-LSD (Δbest) | all-5 spectral SNR (Δbest) |
|---|---|---|---|---|---|---|---|---|
| 9f0iRfOBb6A | copies/9f0iRfOBb6A.fmt140.m4a + copies/9f0iRfOBb6A.fmt251.webm | fmt140 25.56 | fmt251 0.34 | 26.04 (+0.48) | 0.22 (-0.12) | 26.28 (+0.73) | 0.24 (-0.10) | 22.14 / -3.42 |
| OrhLn2XjMa8 † | copies/OrhLn2XjMa8.fmt140.m4a + copies/OrhLn2XjMa8.fmt251.webm | fmt140 17.47 | fmt251 0.81 | 19.48 (+2.01) | 0.56 (-0.25) | 19.73 (+2.26) | 0.59 (-0.22) | 16.30 / -1.16 |
| RJzS9DuzalA | copies/RJzS9DuzalA.fmt140.m4a + copies/RJzS9DuzalA.fmt251.webm | fmt140 17.91 | fmt251 1.01 | 18.39 (+0.47) | 0.95 (-0.06) | 18.43 (+0.52) | 0.99 (-0.02) | 17.35 / -0.56 |
| U0jcdVHbgcM | copies/U0jcdVHbgcM.fmt140.m4a + copies/U0jcdVHbgcM.fmt251.webm | fmt140 13.48 | fmt251 1.02 | 13.87 (+0.40) | 0.90 (-0.12) | 14.60 (+1.13) | 1.34 (+0.32) | 12.32 / -1.16 |
| V2uscv1zIds | copies/V2uscv1zIds.fmt140.m4a + copies/V2uscv1zIds.fmt251.webm | fmt140 23.07 | fmt251 0.42 | 23.94 (+0.87) | 0.28 (-0.13) | 24.21 (+1.14) | 0.32 (-0.10) | 20.27 / -2.80 |
| Y9CSY2Yu94Q | copies/Y9CSY2Yu94Q.fmt140.m4a + copies/Y9CSY2Yu94Q.fmt251.webm | fmt140 17.93 | fmt251 0.67 | 20.06 (+2.13) | 0.47 (-0.21) | 20.21 (+2.28) | 0.48 (-0.19) | 16.89 / -1.04 |

† `OrhLn2XjMa8` (Bully): the reference FLAC has a known decode glitch around 71.9 s. The row covers the aligned overlap and is reported with that caveat (MB-06).

### Rule-fusion output headroom and ≤20 kHz SNR (MB-06)

| song | full-band SNR dB | SNR ≤20 kHz dB | EW-LSD ≤20 kHz | sample peak dBFS | true peak dBFS | samples >0.99 | flag |
|---|---|---|---|---|---|---|---|
| 9f0iRfOBb6A | 26.04 | 28.10 | 0.22 | 0.76 | 0.86 | 0.0650% |  |
| OrhLn2XjMa8 | 19.48 | 20.89 | 0.56 | 1.61 | 1.80 | 0.2013% | reference decode glitch † |
| RJzS9DuzalA | 18.39 | 19.46 | 0.95 | 0.75 | 1.19 | 0.0343% |  |
| U0jcdVHbgcM | 13.87 | 15.40 | 0.90 | 2.92 | 2.92 | 0.0053% |  |
| V2uscv1zIds | 23.94 | 26.06 | 0.28 | 1.90 | 1.91 | 0.2874% |  |
| Y9CSY2Yu94Q | 20.06 | 21.87 | 0.47 | 1.32 | 1.32 | 0.0537% |  |

Peak values describe the raw fusion output before the production peak guard. SNR and EW-LSD are computed after optimal gain matching. `SNR ≤20 kHz` uses the same 2048-bin f32 STFT as EW-LSD, so it shares the EW-LSD band limit and f32 roundoff floor; the 20–24 kHz band is listed separately in each song's JSON bands.

Mean rule-spectral delta vs best single: ΔSNR +1.06 dB, ΔEW-LSD -0.15 dB. Mean rule-average delta: ΔSNR +1.34 dB, ΔEW-LSD -0.05 dB. Positive SNR is better; negative EW-LSD is better. All songs in this table passed the reference-leak check. Real streams from one platform video can still share one master, so this is not an estimate of independent internet copies.

## 5. ViSQOL on blending

| group | method | n | ViSQOL MOS | notes |
|---|---|---|---|---|
| controlled_test_rule_mp3_opus | mp3_128 | 15 | 4.10 | Exact rule pair MP3 128k + Opus 128k; 30 s window from 60 s; 15 test tracks |
| controlled_test_rule_mp3_opus | opus_128 | 15 | 4.48 | Exact rule pair MP3 128k + Opus 128k; 30 s window from 60 s; 15 test tracks |
| controlled_test_rule_mp3_opus | spectral_weighted | 15 | 4.48 | Exact rule pair MP3 128k + Opus 128k; 30 s window from 60 s; 15 test tracks |
| controlled_test_rule_mp3_opus | waveform_avg | 15 | 4.47 | Exact rule pair MP3 128k + Opus 128k; 30 s window from 60 s; 15 test tracks |
| real_songs_aac_opus | aac_fmt140 | 4 | 4.10 | Rule-selected AAC (fmt140) + Opus (fmt251); 30 s window from 60 s; 4 valid songs (zbcwKVOpeKM rejected as leaked reference; ViSQOL subset predates restored Y9CSY2Yu94Q and 9f0iRfOBb6A) |
| real_songs_aac_opus | opus_fmt251 | 4 | 4.60 | Rule-selected AAC (fmt140) + Opus (fmt251); 30 s window from 60 s; 4 valid songs (zbcwKVOpeKM rejected as leaked reference; ViSQOL subset predates restored Y9CSY2Yu94Q and 9f0iRfOBb6A) |
| real_songs_aac_opus | spectral_weighted | 4 | 4.61 | Rule-selected AAC (fmt140) + Opus (fmt251); 30 s window from 60 s; 4 valid songs (zbcwKVOpeKM rejected as leaked reference; ViSQOL subset predates restored Y9CSY2Yu94Q and 9f0iRfOBb6A) |
| real_songs_aac_opus | waveform_avg | 4 | 4.55 | Rule-selected AAC (fmt140) + Opus (fmt251); 30 s window from 60 s; 4 valid songs (zbcwKVOpeKM rejected as leaked reference; ViSQOL subset predates restored Y9CSY2Yu94Q and 9f0iRfOBb6A) |

| group | contrast | mean MOS delta | median MOS delta | wins |
|---|---|---|---|---|
| controlled_test_rule_mp3_opus | spectral_weighted − waveform_avg | +0.02 | -0.00 | 7/15 (ties 0) |
| controlled_test_rule_mp3_opus | spectral_weighted − mp3_128 | +0.38 | +0.37 | 15/15 (ties 0) |
| controlled_test_rule_mp3_opus | spectral_weighted − opus_128 | +0.01 | +0.01 | 11/15 (ties 0) |
| controlled_test_rule_mp3_opus | waveform_avg − mp3_128 | +0.36 | +0.36 | 15/15 (ties 0) |
| controlled_test_rule_mp3_opus | waveform_avg − opus_128 | -0.01 | +0.00 | 8/15 (ties 0) |
| real_songs_aac_opus | spectral_weighted − waveform_avg | +0.05 | +0.04 | 4/4 (ties 0) |
| real_songs_aac_opus | spectral_weighted − aac_fmt140 | +0.51 | +0.44 | 4/4 (ties 0) |
| real_songs_aac_opus | spectral_weighted − opus_fmt251 | +0.01 | +0.01 | 4/4 (ties 0) |
| real_songs_aac_opus | waveform_avg − aac_fmt140 | +0.45 | +0.41 | 4/4 (ties 0) |
| real_songs_aac_opus | waveform_avg − opus_fmt251 | -0.04 | -0.04 | 1/4 (ties 0) |

ViSQOL is a perceptual estimate, not a listening test. A positive delta means the first method in the contrast scored higher.

### Blind listening test

`experiments/listening/index.html` is a self-contained blind page with 6 controlled test tracks, 15 s clips from 60 s, and hidden A/B order. Each track has a reference clip plus the spectral-weighted and simple-average blends (exact-rule MP3+Opus pair). `experiments/listening/answer_key.json` reveals the A/B mapping and must stay unopened until listeners finish. The page downloads answers as JSON; responses are not collected yet.

## 6. Earlier low-blend and neural tests (historical)

- Old raw-copy low blend (test split, n=15): spectral-weighted SNR 23.77 dB / EW-LSD 0.33 dB; old hybrid SNR 23.12 dB / EW-LSD 0.40 dB. Hybrid minus spectral: ΔSNR -0.65 dB (95% CI [-1.03, -0.20]), ΔEW-LSD +0.07 dB (95% CI [0.05, 0.08]). The raw low blend hurt, so it stays removed.

AudioSR was removed after the neural test: it lost to the codec input on ViSQOL for every tested clip and collapsed stereo to mono. Overtone stays separate/experimental.

| codec | method | n | SNR dB | EW-LSD ≤20k | side SNR | ViSQOL MOS | wins vs input |
|---|---|---|---|---|---|---|---|
| aac_128 | audiosr | 6 | 11.50 | 0.77 | 0.00 | 3.88 | 0/6 |
| aac_128 | codec_input | 6 | 22.53 | 1.00 | 13.74 | 4.43 | 0/6 |
| aac_128 | overtone_base | 6 | 21.93 | 0.58 | 13.13 | 4.41 | 4/6 |
| mp3_128 | audiosr | 6 | 11.45 | 0.74 | 0.00 | 3.84 | 0/6 |
| mp3_128 | codec_input | 6 | 24.27 | 1.20 | 16.92 | 4.30 | 0/6 |
| mp3_128 | overtone_base | 6 | 23.11 | 0.53 | 15.35 | 4.44 | 6/6 |
| opus_128 | audiosr | 6 | 12.08 | 0.57 | 0.00 | 3.93 | 0/6 |
| opus_128 | codec_input | 6 | 22.01 | 0.39 | 12.82 | 4.56 | 0/6 |
| opus_128 | overtone_base | 6 | 21.87 | 0.41 | 12.61 | 4.57 | 3/6 |

These neural results are historical; they are not part of the active pipeline.

## 7. Limits and next steps

- **Real streams are not independent masters.** Streams from one YouTube video are often encoded from the same platform master, so real gains can be smaller than the controlled test. A reference that matches a copy too closely is rejected automatically and excluded; see the rejected-reference table above.
- **One real song has an edit/offset mismatch.** `RJzS9DuzalA` (Kaancepts 2) reference is 12.8 s longer and starts 2.34 s after the streams (reference has trailing silence and a different start edit). The Rust aligner searches ±6 s and crops to the overlap; its metrics are valid for that overlap but the edit difference remains a real-world caveat.
- **Cutoff is not a quality measure.** Opus at low bitrate can show a wider measured cutoff than at high bitrate. Selection uses EW-LSD for the high role; cutoff is shown only as a bandwidth check.
- **Format ranks are matched.** Controlled tables compare at 128k and 160k separately, with AAC ffmpeg and AAC FDK split out.
- **Metric scope (MB-06).** Full-band SNR is now reported beside SNR ≤20 kHz and EW-LSD ≤20 kHz in the JSON; sample peak, 4x true peak and share of samples above 0.99 are recorded for every evaluated output. Raw real-song rule blends exceed full scale and rely on the production peak guard. The Orh row carries a reference-glitch flag.
- **No listening responses yet.** A 6-track blind A/B page is ready at `experiments/listening/index.html`; collect responses before trusting small ViSQOL or LSD differences. A simple average is a strong baseline, so compare against it in every new test.
- **Next data to collect:** blind listening responses, independent copies (different uploads, CD rips, remasters), and more genres. Rerun `audio-reconstruct full-report` after each study.

## 8. Artifacts and Rust commands

| artifact | path | bytes | sha256 prefix |
|---|---|---|---|
| Controlled metrics | `experiments/validation/results/metrics.jsonl` | 3200275 | 6be2e27bfb078ffa |
| Active profiles | `experiments/profiles/profiles.json` | 1736613 | e05a21448ade8940 |
| Real results | `experiments/real/results.json` | 253395 | 69493f6c208692f3 |
| Mix study | `experiments/studies/mix_study.json` | 121043 | 4a5dbda820f3081e |
| Low-band held-out test | `research/experiments/lowband-heldout-results.json` | 108062 | b8ecfe1e59f0e8a7 |
| Real song folders | `experiments/real/` | – | – |
| Rejected reference folders | `experiments/real_rejected/` | – | – |
| Synthetic sample | `experiments/studies/synthetic/` | – | – |
| ViSQOL fusion (external) | `experiments/validation/results/visqol_fusion.json` | 8369 | 5be4c7e1c697716a |
| Blind listening page | `experiments/listening/index.html` | 4846 | 192531cb8270a225 |
| Blind listening manifest | `experiments/listening/manifest.json` | 1287 | 9a619306bed12793 |

Reproduce with the research binary (`audio-lab`):

```bash
audio-lab ingest --id SONG_ID --url URL --reference FILE.flac
audio-lab real-study
audio-lab mix-study --seconds 20 --threads 8
audio-lab mix-study --from-rows
audio-lab lowband-heldout
audio-lab profiles
audio-lab full-report
```

