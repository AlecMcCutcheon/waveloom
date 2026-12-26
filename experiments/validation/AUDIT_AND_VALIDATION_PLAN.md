# Independent validation audit and plan

> **Historical document (2026-12-24, Python era).** Kept for the audit trail only. It describes an earlier implementation and earlier two-song numbers; current methods, results and limits are in `research/paper.md`, `research/reviews/methods-bias.md` and the public site in `docs/`. Where this file conflicts with tracked Rust results, the tracked results and paper win (review issue MB-07).

Date: 2026-12-24  
Scope: audit the current reconstruction implementation, profiles, reports and metrics. No reconstruction algorithm was changed.

## Bottom line

- Production synthesis does not read the lossless reference. Alignment is already source-to-source.
- There is indirect profile leakage for Emergence (Y9CSY2Yu94Q): the generated 30 s corpus comes from the Emergence reference, but its entries are labeled `samples-excerpt`, so they are not excluded when Y9 is held out.
- The hybrid rule has only been evaluated on the two songs that were also used to choose its parameters. Those results are development results, not independent evidence of general audio quality.
- Most of the measured SNR gain comes from the AAC low-band blend. The hybrid base adds only +0.07 to +0.12 dB SNR over spectral-weighted fusion plus the same AAC low blend. Simple waveform average plus AAC low has slightly higher SNR than the hybrid on both songs, but worse high-band LSD and lower cutoff.
- Overall LSD is dominated by near-silent Air bins. On the two songs, Air is 341 of 1024 FFT bins (33%). Excluding Air, the hybrid overall LSD drops from about 19.8/20.3 dB to about 3.7/4.1 dB. A forced-Opus-low hybrid has lower overall LSD than the current hybrid despite 1.8-4.5 dB lower SNR. Overall LSD must not be used as a quality score.
- There is no listening test, no 20-30 track dataset in the project, and no stereo or transient metric in the current report. ViSQOL differences between good fused candidates are within about 0.001 MOS and use mono, two 30 s windows per song.
- Recommendation: do not extend the hybrid now. First fix measurement and lineage issues, build the held-out dataset, and keep the conservative fallback (best available original copy or a simple baseline) unless combining sources shows a clear benefit.

## 1. Implementation audit

Files reviewed: `src/audio.rs`, `src/dsp.rs`, `src/fuse.rs`, `src/main.rs`, `src/report.rs`, `scripts/profile_fuse.py`, `scripts/profile_pipeline.py`, `scripts/visqol_score.py`, `scripts/build_profiles.py`.

### Pipeline trace

1. **Decode** (`src/audio.rs:decode`, `profile_fuse.py:decode_stereo`). All inputs go through `ffmpeg -map 0:a:0 -vn -ac 2 -ar 48000 -f f32le -`. Original sample rate, channel layout and codec delay handling are lost except for probe strings. Multichannel inputs are downmixed by ffmpeg defaults.
2. **Alignment** (`src/dsp.rs:find_lag`, `align_sources`; `profile_fuse.py:find_shift`, `place_on_timeline`). Rust uses one 4 s high-energy slice of source 0 and integer-sample cross-correlation with a +/-2 s search limit, then trims all sources to the common overlap. Python uses one 20 s high-energy slice of the fused base and the same integer-lag model. There is no drift tracking, sub-sample lag, polarity check or alignment confidence.
3. **Fusion** (`src/fuse.rs`). Waveform average is an unweighted sample mean. Spectral-weighted fusion uses `out_mag = sum(m^2)/sum(m)` and the phase of the raw complex vector sum. All sources have equal status; there is no per-source gain matching, reliability weight, coherence test or decision to fall back to one source. STFT is 2048-sample Hann, hop 512, with window-squared overlap-add.
4. **Hybrid base** (`profile_fuse.py`). The base is `fused + lowpass(base_low - fused, 4097-tap firwin2)`, with the transition at 4200-7800 Hz around the 6000 Hz split. The low copy is aligned to the spectral-weighted base and gain-matched by mono STFT energy in 2-10 kHz.
5. **Low blend** (`profile_fuse.py`). `out = base + lowpass(copy_gain * copy - base, 4097-tap firwin2)` with a smooth 500-1500 Hz transition. The filter is linear-phase and sliced at its centre, so it behaves as zero-phase; the edges use zero padding and are truncated.
6. **Headroom** (`src/main.rs`, `profile_fuse.py`). Rust scales the whole output down if sample peak > 0.99 to peak 0.98. Python scales if sample peak > 0.99 to peak 0.99. There is no 4x oversampled true-peak check, no loudness normalisation and no dither before FLAC writing.
7. **Reference use**. `--reference` in Rust `reconstruct` is decoded only after the output WAV/FLAC is written; it is used only for the comparison table. `report` requires a reference by design and is evaluation-only. `profile_fuse.py` and `profile_pipeline.py` take no reference file. `find_shift` uses another source copy as the timeline anchor, not the lossless reference.

### Implementation findings

- **Mono channel gain bug and inconsistency.** Measured on the mono AudioSR file: `ffmpeg -ac 2` gives left-channel RMS 0.707107 of the mono RMS (-3.01 dB) because ffmpeg upmix uses 0.7071 per channel. Rust `decode` uses `-ac 2` for every input; Python `profile_fuse.decode_stereo` duplicates mono at full amplitude. Rust `analyze`/`report` therefore show mono sources 3 dB quieter for RMS/peak and can undercount clipping; Python blends a full-amplitude duplicate. Gain-normalised SNR/LSD hide this, but raw level, headroom, blind cutoff context and SR top-fill relative gain are affected.
- **Alignment is source-to-source, but fragile.**
  - On the two current songs, AAC and Opus copies had integer lag 0 in 7 windows of 15 s across each song. Drift range was 0 samples. Fractional peak offsets were 0.01-0.03 samples.
  - Complex STFT coherence between AAC and Opus was high below 6 kHz: 0.998-0.999 Sub/Bass/Low-mid/Mid, 0.975/0.947 Upper-mid, 0.954/0.906 Presence, 0.909/0.863 Brilliance. Above 16 kHz, coherence was 0.014-0.016 (AAC has almost no Air energy while Opus does).
  - The HE-AAC 48k copy has about a 22 ms SBR delay (-1047 samples in the old log). A single integer lag catches it, but there is no fractional adjustment. At 10-16 kHz, a half-sample error is tens of degrees of phase, which matters for phase averaging.
  - A different platform upload or resampled master can have drift, separate offsets, polarity inversion or different encoder delay. One 4 s window near the strongest section cannot detect the rest of the song. `find_lag` also anchors on `sources[0]`, so results can depend on input order.
- **No production loudness matching between sources.** Rust fusion averages copies directly. If two platform copies differ by a few dB, waveform average is biased and spectral-weighted magnitude follows the louder copy. Only the low copy in `profile_fuse.py` is gain matched, using a mono 2-10 kHz energy ratio with no bounds or confidence check. 2-10 kHz is a reasonable shared anchor here, but it can be wrong for EQ-shaped or partially cut-off sources.
- **Phase cancellation risk in spectral fusion.** Phase comes from a sum of raw complex spectra; when coherence drops (Presence 0.86-0.95, Brilliance 0.86-0.91, and much lower for unrelated uploads), averaging phases can attenuate transient/high-frequency content. Spectral-weighted magnitude weighting is not a reliability estimate and does not check whether sources carry independent detail.
- **Crossover and transition effects.** The fixed 6000 Hz split (4200-7800 Hz transition) and 500-1500 Hz AAC blend are applied on every song. The 4097-tap FIR zero-pads the edges; start/end transient content is not separately validated. A 1 kHz low transition is narrow and may ring around strong low-frequency transients. There is no blend-weight parameter other than moving the crossover and choosing different bases.
- **Source lineage is not tracked.** Both real-copy sets are streams from one YouTube upload per song. They are different encodings, but not independent masters or independent original information. Multiple copies from one lossy master cannot restore details already removed from that master; they can only average codec noise and reduce variance. The code and profiles do not record lineage or forbid combining dependent transcodes.

## 2. Reference leakage and alignment problems

### Direct reference use

None found in synthesis. Output is written before `--reference` is decoded in Rust `reconstruct`; `profile_fuse.py` and `profile_pipeline.py` do not read a reference. Production alignment uses source audio, not the reference.

### Indirect leakage and holdout problems

1. **Emergence excerpt leakage in profile lookup.** The 18 generated samples are made from Emergence reference 288.77-318.77 s and stored as `song = "samples-excerpt"`. `build_profiles.py` and `profile_fuse.py:select_low_copy` exclude only entries where `song == target_song`. When target is `Y9CSY2Yu94Q`, the excerpt entries remain in training even though they come from the target reference.
   - Current Y9 low-band lookup: AAC LC 24.81 dB (n=7) vs Opus 21.64 dB (n=10).
   - Excluding generated entries: AAC LC 34.27 dB (n=2) vs Opus 23.29 dB (n=4).
   - Real-copy only: AAC LC 37.30 dB (n=1) vs Opus 22.25 dB (n=3).
   - The pick stays AAC, but the published held-out score and margin are contaminated. The Solo Dolo lookup has no Solo Dolo entries, but generated/synthetic dilution still changes its score: AAC 24.35 dB currently vs 32.66 dB excluding generated entries.
2. **Parameter selection on the same two songs.** The 6000 Hz split, 500-1500 Hz crossover, 0.15 SR gain grid and SR-off choice were selected after looking at reference metrics from both Solo Dolo and Emergence. Solo Dolo is therefore not an untouched holdout for the final hybrid rule; only the low-band family lookup is held out. The old caveat in the profiles README says this, but report headlines still read as validation.
3. **No lineage or independence check.** Profiles and pipeline metadata have no `master_lineage_id`, `is_independent`, encoder version or transcoding parent. Same-master copies are treated as independent evidence.
4. **Automatic profile exclusion relies on the caller.** If `--target-song` is omitted or a new song has no matching ID, nothing is excluded.

### Alignment conclusions

Current alignment does not depend on the reference, so a new source-to-source method is not required to remove reference leakage. It does need confidence checks, multi-window drift tracking and sub-sample interpolation before the hybrid can be trusted on unrelated platform copies. A conservative rule should refuse to combine or fall back to the best source when alignment is uncertain.

## 3. Profile dataset weaknesses

Current codec table: 32 entries = 18 generated + 5 synthetic + 9 real-song copies.

| Family | Generated | Synthetic | Real | Real songs/notes |
|---|---:|---:|---:|---|
| AAC LC | 5 | 1 | 2 | One 128k copy per song, both 44.1 kHz source |
| HE-AAC | 0 | 0 | 1 | Solo Dolo 48 kbps only, 44.1 kHz input |
| Opus | 6 | 1 | 6 | 48 kHz; 52-146 kbps; several low-bitrate copies |
| MP3 | 4 | 2 | 0 | No real song MP3 at all |
| Vorbis | 3 | 1 | 0 | No real song Vorbis at all |

Problems:

- **Source type is mixed into one family average.** All-entry vs generated-only vs real-only low-band means:
  - AAC LC: all 25.97 dB (n=8), generated 21.03 dB (n=5), real 35.70 dB (n=2).
  - Opus: all 21.00 dB (n=13), generated 20.54 dB (n=6), real 20.55 dB (n=6).
  - MP3: all 34.16 dB (n=6), generated/synthetic only, ranks first overall despite having no real-world copy.
  Generated copies show almost no AAC-vs-Opus low-band gap (21.03 vs 20.54 dB); the real-copy average shows a large gap (35.70 vs 20.55 dB). These are not interchangeable evidence.
- **Bitrate and count imbalance.** Real AAC has two copies at about 128 kbps. Real Opus has six copies from 52 to 146 kbps, including four low-bitrate streams. Family averages are pulled down by low-bitrate Opus. Generated families also have different bitrate ranges: MP3 96-320k, AAC 64-256k, Opus 46-186k, Vorbis q2-q6.
- **Encoder differences are unrecorded.** Generated samples use ffmpeg encoders and explicit settings. Real YouTube copies use unknown encoders, quality modes and platform processing. Profiles record codec name/profile/bitrate/sample rate/channels only; no encoder name/version, CBR/VBR/quality setting, or transcoding path.
- **Single source material for the controlled corpus.** All 18 generated samples come from one 30 s excerpt of Emergence (chosen for strong 8-16 kHz content). That excerpt has no energy above 16 kHz (reference cutoff 16523 Hz). Air behavior is therefore absent from generated data. The synthetic set is one 12 s test signal.
- **Only two real songs and two uploads.** Both songs are modern produced tracks. There is no genre, language, decade, dynamic-range or stereo-width diversity. The two streams per song come from the same upload lineage.
- **Sample rate and channel differences are not modeled.** AAC real copies are 44.1 kHz inputs resampled to 48 kHz; Opus copies are native 48 kHz. All real copies are stereo, so mono/layout behavior is untested. Sample rate and channel count are stored but not used in the prior.
- **No uncertainty or confidence.** Family means have no confidence interval, no shrinkage, no source-quality estimate and no fallback logic. A hard best-family pick is used even when the available copy is a low bitrate or when the family has one training point.
- **Held-out scores are diluted.** Generated/synthetic data dominate the training count (18+5 of 32 entries), so held-out family margins are heavily pulled toward one excerpt and one synthetic signal rather than real platform behavior.

What the profiles should become: a weak, stratified prior. Key fields: `codec`, `encoder_name`, `encoder_version`, `quality_mode`, `nominal_bitrate_kbps`, `measured_audio_bitrate_kbps`, `sample_rate_hz`, `channels`, `channel_layout`, `source_type` (controlled/platform/multi-upload), `master_lineage_id`, `transcode_parent`, `is_independent`, content descriptors (genre, decade, dynamic range, cutoff), and reference-derived quality target with uncertainty. Decisions should also use source-level evidence (measured bandwidth/cutoff, estimated codec noise, cross-source coherence, bitrate/settings, alignment confidence). Unknown or weak evidence should favor the conservative base, not a fixed family rule.

## 4. Metric audit

### Current calculations

- **Waveform SNR.** `compare`/`detailed_compare` align to the reference, compute stereo time-domain energy error with raw and least-squares scalar gain (`snr_gain_db`), and report gain-matched SNR. This is waveform/phase accuracy after one global scalar gain.
- **Band/segment SNR.** Computed from mono STFT complex differences after the global gain, over all frames (no active-frame gate), not from waveform time-domain error. Overall waveform SNR and band SNR are different quantities.
- **Overall LSD.** `lsd_between` uses 2048 Hann, hop 512, active frames where reference unwindowed frame RMS >= 1e-3, average of per-frame RMS log error over bins 1..1024, bin magnitude floor 1e-7.
- **Band/segment LSD.** `detailed_compare` uses 2048 Hann, hop 1024, active frames based on reference frame RMS >= 1e-3, floor 1e-7. Each band's LSD is the RMS of log errors over all active frames and all bins in that band; there is no per-bin activity gate.
- **Loss/excess/bias.** `build_profiles.py:signed_metrics` splits log error into positive/negative parts and computes band RMS plus energy ratio on active frames. It uses the report's rounded lag/gain and a separate Python mono decode. `split_lsd = sqrt(loss^2+excess^2)` differs from the Rust band LSD by up to 0.544 dB for bands <= 40 dB LSD and 2.661 dB overall. Contributors identified: different hop (512 vs 1024) between overall and band LSD, separate active gating, mono vs stereo gain computation, rounded lag/gain, float32 vs float64 FFT and the 1e-7 floor in near-silent bins.
- **Blind metrics.** Cutoff = highest power-spectrum bin within 60 dB of the strongest bin over all frames; clipping counts samples with |x| >= 0.999 (sample peak, not true peak); stereo is one global correlation coefficient; rest are RMS/peak/crest/quiet RMS/BW95/BW99.9/centroid/>16k%.
- **ViSQOL wrapper.** Decodes mono 48 kHz, uses fixed 30 s windows (60 s and 150 s), aligns each window using a central 20 s slice, gain-matches least-squares, calls ViSQOL audio mode. No stereo, no transient-focused windows, no long-term drift and no full-song coverage.

### Why overall LSD is misleading

The eight bands contain 1023 assigned bins of 1024 non-DC bins. Air 16-24 kHz is 341 bins (33.3%). Air is almost silent in the reference (`>16k` energy is 0.008% on Solo Dolo and near zero on Emergence; generated excerpt cutoff is 16523 Hz). Because overall LSD is an unweighted RMS over bins, Air holes dominate it.

Approximate decomposition from the profile band LSDs:

| Track | Overall LSD | Approx LSD without Air | Air LSD | Air SNR |
|---|---:|---:|---:|---:|
| Solo Dolo hybrid | 19.77 | 3.65 | 33.95 | 0.41 |
| Solo Dolo fused main | 19.87 | 3.66 | 34.14 | 0.4 |
| Emergence hybrid | 20.25 | 4.07 | 34.91 | -1.02 |
| Emergence fused main | 20.41 | 4.09 | 35.23 | -1.06 |

Consequences:
- Filling near-silent Air with AudioSR noise cuts overall LSD from 19.8 to 7.5 dB while waveform SNR stays flat and ViSQOL falls.
- A forced-Opus-low Solo Dolo variant had overall LSD 19.73 (slightly better than the hybrid's 19.77) with SNR 23.06 vs 27.54 dB and Mid SNR 26.90 vs 30.55 dB. Overall LSD ranked it above the hybrid.
- Low-frequency gains barely move overall LSD because Sub/Bass/Low-mid are only 21/1024 bins (2%), while they drive waveform SNR.

### Missing or weak measures

- No transient/onset metric; no pre-echo or short-time envelope check. 10 s segments are too coarse.
- No stereo fidelity: SNR is stereo time-domain, but LSD, spectrograms and ViSQOL are mono; only one global stereo correlation exists. No per-band ILD/IPC, side-channel SNR/LSD, mid/side energy or inter-channel delay.
- No true-peak/clipping check, loudness (ITU-R BS.1770) or loudness-matching measure, noise floor/distortion measure.
- No alignment confidence, drift residual or phase-coherence report in validation outputs.
- No uncertainty on scores; 10 s segment wins are not independent songs.

### Proposed measurement rules

1. Report **audible-band LSD** (energy-weighted across bins or restricted to active reference bins above a fixed relative threshold) as the primary spectral distance. Keep all-bin LSD only as a diagnostic. Align hop, window, gain and gating across overall/band/segment calculations; document the 1e-7 floor.
2. Add **energy-weighted band SNR/LSD**, and report both all-frame and active-frame band metrics.
3. Add **transient measures**: onset-envelope correlation, transient-window SNR, pre-echo metric around detected onsets and worst 1 s segment SNR/LSD.
4. Add **stereo measures**: L/R SNR separately, side-channel SNR/LSD, per-band inter-channel level difference and phase coherence, stereo correlation, mid/side energy ratio, inter-channel delay.
5. Add **output safety/loudness measures**: 4x oversampled true peak, sample peak, clipping count, integrated LUFS/LRA, noise floor, HF distortion above cutoff.
6. Extend **ViSQOL** to L/R and mid/side outputs, with windows spread across the song (including loud, quiet, transient and vocal sections), or --full where practical.
7. Use **song-level paired statistics** (median/mean delta with bootstrap confidence intervals and win/loss counts) as the main evidence. Do not pool windows from the same song as independent samples.
8. Treat **ABX/listening preference** as the primary quality endpoint for the final decision; metrics are guardrails and diagnostics, not proof of quality.

## 5. Baseline comparisons and sensitivity

These numbers are in-sample on the two development songs. They show what the current code does, not generalization.

### Baselines measured with the current Rust report (gain-matched SNR / LSD)

| Song | Track | SNR dB | LSD dB | Cutoff Hz |
|---|---|---:|---:|---:|
| Solo Dolo | Raw AAC 128k (best raw SNR) | 25.56 | 34.07 | 15750 |
| Solo Dolo | Raw Opus 146k (best raw LSD) | 22.09 | 21.56 | 19969 |
| Solo Dolo | Simple waveform average | 26.28 | 21.49 | 18305 |
| Solo Dolo | Spectral-weighted fusion | 26.04 | 19.87 | 19969 |
| Solo Dolo | Current profile hybrid | 27.54 | 19.77 | 19969 |
| Emergence | Raw AAC 128k (best raw SNR) | 17.93 | 31.32 | 15656 |
| Emergence | Raw Opus 136k (best raw LSD) | 17.17 | 23.39 | 16523 |
| Emergence | Simple waveform average | 20.21 | 21.88 | 15586 |
| Emergence | Spectral-weighted fusion | 20.06 | 20.41 | 16523 |
| Emergence | Current profile hybrid | 20.61 | 20.25 | 16523 |

- Best individual source depends on metric: AAC wins SNR on both songs, Opus wins LSD and cutoff on both.
- Spectral-weighted fusion beats every single copy on both metrics on both songs.
- The hybrid beats spectral-weighted fusion by +1.50 dB SNR on Solo Dolo and +0.55 dB on Emergence, with small LSD changes.
- The hybrid beats waveform average by +1.26 dB SNR on Solo Dolo and +0.40 dB on Emergence, with LSD better by 1.72 dB and 1.63 dB.

### Independent best-source selection by frequency band (oracle, using reference to pick per band)

Compared with the best raw copy in each band:

- Solo Dolo: hybrid matches or beats the best raw copy SNR in 7/8 bands (Mid +1.9, Upper-mid +2.4, Presence +2.5, Brilliance +1.9 dB; Sub -0.1 dB). Hybrid beats the best raw LSD in all 8 bands (e.g. Brilliance 4.5 vs 4.9, Mid 1.9 vs 2.4 dB).
- Emergence: hybrid beats the best raw SNR in 7/8 bands (Mid +2.6, Upper-mid +2.2, Presence +2.1, Brilliance +1.6 dB) but loses Air SNR (-1.0 vs 0.0 dB for AAC). Hybrid beats the best raw LSD in all 8 bands.
- This is a band-table upper bound from raw copies, not a stitched waveform baseline; a real selector must handle crossover filters and phase. It shows the hybrid is a strong band-wise combiner on these songs, while raw-copy selection alone would lose SNR in Mid/Presence and LSD in several bands.

### Attribution and sensitivity with the unmodified fuser

| Song | Variant | SNR dB | LSD dB | Cutoff Hz |
|---|---|---:|---:|---:|
| Solo Dolo | Current hybrid (split 6000, xover 500-1500, AAC low) | 27.54 | 19.77 | 19969 |
| Solo Dolo | Waveform base + AAC low (no spectral high blend) | 27.65 | 21.30 | 18211 |
| Solo Dolo | Spectral base + AAC low (no hybrid base) | 27.42 | 19.80 | 19969 |
| Solo Dolo | Hybrid split 3000 Hz | 27.48 | 19.79 | 19969 |
| Solo Dolo | Hybrid split 9000 Hz | 27.58 | 19.76 | 19969 |
| Solo Dolo | Hybrid crossover 300-900 Hz | 27.45 | 19.77 | 19969 |
| Solo Dolo | Hybrid crossover 800-2400 Hz | 27.36 | 19.78 | 19969 |
| Solo Dolo | Forced Opus low | 23.06 | 19.73 | 19969 |
| Emergence | Current hybrid | 20.61 | 20.25 | 16523 |
| Emergence | Waveform base + AAC low | 20.65 | 21.59 | 15609 |
| Emergence | Spectral base + AAC low | 20.53 | 20.27 | 16523 |
| Emergence | Hybrid split 3000 Hz | 20.57 | 20.27 | 16523 |
| Emergence | Hybrid split 9000 Hz | 20.64 | 20.24 | 16523 |
| Emergence | Hybrid crossover 300-900 Hz | 20.59 | 20.25 | 16523 |
| Emergence | Hybrid crossover 800-2400 Hz | 20.39 | 20.25 | 16523 |
| Emergence | Forced Opus low | 18.77 | 20.23 | 16523 |

Interpretation:
- **Low source choice is the biggest factor.** Forcing Opus as the low copy loses 4.48 dB SNR on Solo Dolo and 1.84 dB on Emergence (Mid SNR 30.55 -> 26.90 and 22.32 -> 20.87 dB). Correct AAC selection matters, but this was only tested on two songs.
- **AAC low blend drives most of the gain.** Spectral-weighted base alone is 26.04/20.06 dB; adding AAC low raises it to 27.42/20.53 dB (+1.38/+0.47 dB). The hybrid base adds only +0.12/+0.08 dB over that.
- **Hybrid base is a trade-off, not a strict win.** Pure waveform base + AAC low has slightly higher SNR on both songs (+0.11/+0.04 dB) but loses 1.3-1.5 dB overall LSD, 0.9-1.0 dB high-band LSD and lowers cutoff by 0.9-1.8 kHz.
- **The 6000 Hz split is not a sharp optimum.** Split 9000 Hz is slightly better on both songs (27.58/19.76 and 20.64/20.24), and split 3000 Hz is slightly worse. This is in-sample drift, not evidence for 9 kHz. The split should be frozen by validation, not picked from these two songs.
- **Crossover width matters.** Moving the upper edge to 2400 Hz hurts Mid SNR and total SNR on both songs. 500-1500 Hz is reasonable on these songs, but 300-900 vs 500-1500 differ by 0.02-0.09 dB SNR.
- **Overall LSD gives the wrong ordering for forced Opus low** (19.73 vs 19.77 on Solo Dolo despite -4.48 dB SNR), again showing the metric is dominated by quiet bins.
- **The hybrid improvement over a simpler spectral+AAC low baseline is small** (+0.08 to +0.12 dB SNR) and has not been shown to be audible or general.

## 6. AudioSR evaluation

- Full AudioSR outputs have waveform SNR 5-10 dB, weak Brilliance/Air SNR, mono output and no stereo information. They are not replacements.
- On the Emergence hybrid, top-fill gains 0.03/0.05/0.08/0.15 keep SNR flat at 20.61 dB and lower Air LSD from 34.91 to 16.03/14.11/12.74/11.88 dB. Air SNR does not recover (it stays near -1.0 to -1.2 dB; -1.24 dB in the saved 0.15-gain profile run), and ViSQOL falls monotonically from 4.5661 to 4.5635/4.5578/4.5425/4.4844.
- SR is mono and `profile_fuse.py` duplicates it into both channels, so any top fill is centred and removes stereo difference above the cutoff. No stereo listening or stereo metric exists for it.
- The Rust/Python mono upmix mismatch (0.7071 vs 1.0) also makes SR gain and headroom reporting inconsistent.
- Conclusion: keep AudioSR outside the default path. There is no reliable demonstrated use case. If tested later, require a held-out song with a real cutoff gap, stereo-preserving processing, and blind ABX confirmation; do not enable by default.

## 7. Proposed validation dataset and process

### Current inventory

The project has only two lossless references, both external symlinks (`experiments/Y9CSY2Yu94Q/reference.flac` and `experiments/9f0iRfOBb6A/reference.flac`), plus one 30 s excerpt and one synthetic reference. There are no 20-30 diverse lossless tracks in the project, and I did not search outside it. The dataset must be supplied or acquired separately with clear licensing.

### Dataset design

- **Size and split.** Minimum 24, target 30 lossless reference masters. Split by song/master lineage into a development set (12-15) and a locked test set (12-15). No song, master or transcoded child crosses the split. Use song-level folds for development; use the test set once after freezing code, profiles and thresholds.
- **Diversity quotas.** At least 8 genres; mix of male/female/instrumental; 1970s-2020s; at least 5 tracks with strong transients/percussion, 5 with wide stereo, 3 narrow/mono-like mixes, 5 bass-heavy, 5 vocal-forward, 5 acoustic/dynamic, plus some older/noisy/clipped masters. Include 44.1 and 48 kHz sources, 16/24-bit, 2-6 minute length, and varied loudness. Record genre, year, source, duration, sample rate, bit depth, channels, integrated LUFS, true peak and checksum.
- **Group A: controlled lossy encodings.** From every reference, generate copies with explicit settings:
  - AAC LC at 64/96/128/192 kbps (ffmpeg AAC; optionally libfdk if available);
  - Opus at 48/64/96/128/160 kbps;
  - MP3 at 96/128/192/320 kbps;
  - Vorbis at q2/q4/q6.
  Use both 44.1 and 48 kHz source subsets and record encoder name/version, CBR/VBR/quality, container, codec delay handling and measured audio bitrate. All copies share `master_lineage_id = reference`; they are controlled-derived, not independent evidence for cross-source recovery.
- **Group B: independently sourced real-world copies.** Collect at least 8-10 songs with a lossless reference and 2-4 copies from different platforms/uploads/encoders (e.g. YouTube AAC/Opus, SoundCloud Opus/MP3, Bandcamp Vorbis/MP3, streaming AAC). For each copy record platform, URL/source, encoder, bitrate/quality, sample rate, channels, transcode parent and lineage. If two streams come from the same upload or one lossy master, mark them dependent and never count them as independent evidence. If independent lineage cannot be established, mark `lineage_known=false`.
- **Manifest schema.** One JSON/JSONL entry per reference and per copy with: `track_id`, `master_lineage_id`, `group` (`controlled`/`real_world`), `split` (`dev`/`locked_test`), `reference_path`, `reference_sha256`, `duration_s`, `sample_rate_hz`, `bit_depth`, `channels`, `genre`, `year`, `loudness_lufs`, `true_peak_dbtp`; for copies also `copy_id`, `path`, `copy_sha256`, `platform`, `source_url`, `codec`, `encoder`, `encoder_version`, `quality_mode`, `nominal_bitrate_kbps`, `measured_bitrate_kbps`, `is_independent`, `transcode_parent`, `lineage_known`, `notes`. Keep files outside the synthesis lookup path and record license/permission. Build and checksum the manifest before any scoring.
- **Exclusion rule.** Held-out lookup must exclude all entries sharing `master_lineage_id` with the target, not just matching song ID. This fixes the Emergence excerpt leak.

### Validation protocol

1. **Freeze current code and metrics.** Record git/file hashes and the exact config. Write the metric definitions (including audible-band LSD and Air separation).
2. **Audit metrics first by synthetic tests.** Verify gain matching, integer/fractional lag, drift, polarity, clipping, mono/stereo, truth of `sqrt(loss^2+excess^2)` under identical bins/gating, and reference independence (run synthesis with the reference unreadable or moved; it must fail only at evaluation).
3. **Develop on dev set only.** Implement baselines: best raw copy by blind criteria, waveform average, spectral average, spectral-weighted, spectral-fuse, band selection oracle, old profile low blend, current hybrid. Tune sensitivity only on dev songs. Do not use locked test for choices.
4. **Evaluate stability and ablations on dev.** Crossovers, base splits, blend weights, source selection, alignment/phase-confidence gating; report song-level paired deltas with confidence intervals, worst-case regressions, and all guardrail metrics (transients, stereo, true peak, Air/audible band).
5. **Freeze and run locked test once.** Lock algorithm/config hash and profile thresholds before opening test references. Report both groups separately: controlled encodings (does fusion beat best copy and simple fusion under known-good sources?) and real-world copies (does it survive bitrate/upload/lineage variation?). Record any failures and fallback decisions.
6. **Conservative fallback gate.** The default should remain the best available original copy or a simple baseline unless the confidence/quality gate shows a clear benefit. Proposed gate inputs: alignment confidence and drift, cross-source coherence, source independence/lineage, measured bandwidth/cutoff, estimated noise, and cross-source quality difference. If uncertain, do not combine.
7. **Listening test (separate from metrics).** Loudness-matched randomized comparisons:
   - Match integrated loudness to a common target (ITU-R BS.1770, e.g. -23 LUFS, or the quieter candidate) with pure gain; true peak <= -1 dBTP; no limiter/compressor. Verify residual loudness difference and alignment.
   - Compare: best raw copy, waveform average, spectral-weighted fusion, current hybrid, improved candidates. Include AudioSR top-fill separately only as an explicit test, not in the default set.
   - Use 20-30 s excerpts covering transients, vocals, quiet passages, bass-heavy and wide-stereo sections. Randomize order and labels with a fixed seed; hide references and method names.
   - Use blind ABX for pairwise claims (e.g. 16 trials per listener per comparison, counterbalanced) and MUSHRA-style 0-100 ratings with hidden reference and anchors for multi-candidate preference if resources allow. Include 12-20 listeners with normal hearing; calibrate equipment/volume; collect stereo headphones and speaker results separately.
   - Pre-register primary endpoint (preference/ABX correctness) and report confidence intervals. A difference in SNR/LSD/ViSQOL without a listening effect is not a quality claim; listener results that disagree with metrics must be reported.

## 8. Prioritized changes supported by evidence

### P0: fix before trusting or extending the hybrid

1. **Fix lineage leakage and held-out reporting.** Exclude all entries from the same master/reference excerpt; add lineage IDs to profiles/manifests; stop describing Solo Dolo/Emergence as final holdouts for parameters already selected on them.
2. **Fix overall LSD interpretation and metric consistency.** Report audible-band/energy-weighted LSD as primary; keep all-bin/Air LSD only as a diagnostic; align hop/gating/gain, investigate the 0.54-2.66 dB split discrepancy, and report both all-frame and active-frame band SNR. Do not use overall LSD for SR or candidate ranking.
3. **Fix mono channel handling.** Make Rust and Python agree on mono decode/upmix; record channel layout; correct gain/clipping/true-peak reporting for mono. Prefer rejecting or explicitly flagging single-channel inputs in stereo fusion.
4. **Add conservative gating and fallback.** Require alignment confidence/drift checks, polarity/phase checks, lineage/independence check and a benefit estimate; otherwise return the best original copy or spectral baseline. Never force fusion merely because multiple streams exist.
5. **Keep AudioSR off by default.** Treat full SR and top fill as research experiments only; require stereo-aware processing, held-out evaluation and ABX before any default.

### P1: changes to implement after P0 and dev validation

6. **Robust source-to-source alignment.** Multi-window lag/drift tracking, fractional-sample interpolation (or phase-aware alignment), confidence/secondary-peak checks, source-order-independent anchor selection, and tests for delay, drift, resampling and polarity.
7. **Weak, stratified profiles with source-quality/confidence.** Add encoder, quality mode, bitrate, sample rate, channel/layout, source type and lineage fields; separate controlled/synthetic/real evidence; use bitrate-matched comparisons, shrinkage/uncertainty, and measurable source quality instead of a hard family pick. Keep the old profiles only as a weak prior.
8. **Phase/reliability-aware fusion.** Use source coherence and per-bin reliability to decide whether and how to combine; protect transients; validate waveform average vs spectral-weighted vs spectral-fuse; replace fixed 6000 Hz / 500-1500 Hz parameters with dev-validated settings or confidence-driven selection.
9. **Loudness and headroom.** Add per-source gain matching with sanity bounds, true-peak limiting/scaling and dither; document output loudness; verify no clipping.

### P2: validation and tooling

10. **Add transient, stereo and temporal metrics** and song-level confidence intervals to the report and profile builder.
11. **Build the dataset manifest and locked dev/test split**; acquire 24-30 diverse lossless tracks with clear licensing and real-world lineage; do not tune on locked test.
12. **Run blind loudness-matched listening tests** (ABX/MUSHRA) for source vs fusion vs hybrid vs candidates, including stereo and transients.

### Approaches to abandon or demote

- AudioSR full replacement, and SR top fill as a default quality feature: no SNR gain, lower ViSQOL at every tested gain, mono/stereo damage, no listening evidence.
- Optimizing overall LSD or treating large Air-bin LSD drops as quality improvement.
- Hard codec-family rules from generated/synthetic-only evidence (for example MP3/Vorbis family rankings) and treating same-upload streams as independent sources.
- Claiming the current hybrid generalizes from two development songs; it remains an unvalidated candidate until the locked dataset and listening tests pass.
- Single-window integer-lag alignment without confidence gating as a general solution for independently sourced uploads.
- Tuning crossover/split values further on the two existing songs; any such tuning must move to the dev split.

## Limits of this audit

- I did not listen to any audio. All quality statements are from code inspection and reference-based metrics on two songs.
- No new dataset was downloaded or fabricated. Only project files were inspected.
- The baseline/sensitivity tables use the two development songs and are explicitly in-sample.
- Temporary audit files were written only in `/tmp` and removed.
