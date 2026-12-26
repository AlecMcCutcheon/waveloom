# Codec behavior and audio-fusion literature review

Companion to `research/paper.md`. This page collects what is known about how
lossy audio codecs fail, where their errors are complementary, and what that
means for WaveLoom. It separates standards and primary papers from blogs and
unverified measurements.

Confidence labels: **[P]** primary standard or author paper; **[S]** secondary
or measured report; **[B]** blog/community measurement with no peer review.

## 1. Short version

- Opus and AAC make **different kinds of errors** in the same music.
- AAC-LC at YouTube's common rate (~128 kbps) is low-passed near 15–17 kHz and
  can zero quiet spectral bands ("holes") or replace noise-like bands with
  generated noise. **[P/S]**
- Opus at YouTube's common rate (~160 kbps nominal) usually reaches about
  20 kHz, uses short MDCT windows to control pre-echo, and fills zero-bit high
  bands with **spectral folding** and noise fill instead of leaving holes. Its
  high band can sound plausible without matching the original waveform. **[P]**
- The errors are therefore partly structural, not random. This makes selective
  blending plausible. It also means a higher SNR or lower spectral distance
  does not prove that a band is musically accurate, because both codecs can
  synthesize plausible content.
- I found no peer-reviewed study that fuses decodes of two different
  off-the-shelf perceptual codecs (AAC + Opus). The closest work is multi-copy
  audio restoration, averaging theory, multiple-description coding and
  single-codec neural restoration. WaveLoom sits in a gap, so its claims need
  careful controls.

## 2. Opus

**RFC 6716** (2012-09): <https://www.rfc-editor.org/rfc/rfc6716.txt> **[P]**

- Defines mid-side, intensity and dual stereo modes.
- CELT uses a prefilter/postfilter pair: the encoder attenuates harmonics and
  the decoder restores their gain while shaping coding noise around them.
- Time-frequency resolution changes by band.

**Valin, Terriberry, Montgomery, "High-Quality, Low-Delay Music Coding in the
Opus Codec," AES 135th / arXiv:1602.04845 (2013):**
<https://arxiv.org/html/1602.04845v1> **[P]**

Key behaviors that matter to blending:

- Bit allocation is implicit and targets a nearly constant SNR per band, with
  more resolution in low frequencies.
- The psychoacoustic model does not model tonality well: tones mask less than
  noise, so tonal frames need finer resolution. Inter-band masking is weak.
- Zero-bit high bands use **spectral folding**: a normalized copy of
  lower-frequency MDCT coefficients at the right energy. The paper says folding
  is less advanced than SBR. The result is plausible high-frequency texture
  that is not the original waveform.
- Zero-pulse bands in short MDCTs are detected as holes and filled with
  pseudo-random noise at a minimum recent energy.
- Pre-echo is controlled by MDCT size: eight short 5 ms windows per 20 ms
  frame. Shorter windows increase spectral leakage into neighboring bands.
- Sparse high-frequency coefficients create "birdies" (tonal artifacts), so
  spreading rotations decorrelate them.
- Mid/side coupling happens after per-channel energy normalization; angle
  coding reduces stereo unmasking. Intensity stereo replaces the side channel
  with an inversion flag above a signaled band.

**Xiph Opus tuning wiki:** <https://wiki.xiph.org/Opus_tuning> **[P/S]**

- Intensity stereo is disabled above roughly 130 kb/s effective rate (for
  20 ms frames effective rate is about actual rate minus 4 kb/s).
- YouTube's Opus 251 is about 160 kbps nominal, so it should normally use full
  mid/side or dual stereo without intensity collapse, while AAC at a similar
  low rate is more likely to use intensity stereo at high frequencies.

**Xiph recommended settings:** <https://wiki.xiph.org/Opus_Recommended_Settings>
**[S]** Fullband (3–20 kHz) needs only about 14 kb/s for stereo music at
reasonable quality. At 160 kbps the Opus cutoff is not caused by a hard
bandwidth limit; bit allocation and folding shape the top octave.

**Xiph Opus 1.1 release demo:**
<https://people.xiph.org/~xiphmont/demo/opus/demo3.shtml> **[P-adjacent]**
Shorter MDCT windows have more spectral leakage, which hurts strong tones;
dynamic per-band allocation limits the damage.

## 3. AAC-LC

**Brandenburg, "MP3 and AAC Explained," AES 17th Conference (1999):**
<https://www.iis.fraunhofer.de/content/dam/iis/de/doc/ame/conference/AES-17-Conference_mp3-and-AAC-explained_AES17.pdf>
**[P]** Explains transform quantization, pre-echo as noise spread backward from
transients, and mid/side plus intensity stereo. It warns that intensity stereo
can move the stereo image at low rates.

**BBC R&D WHP 384 (2020-07-21):**
<https://downloads.bbc.co.uk/rd/pubs/whp/whp-pdf-files/WHP384.pdf> **[S]**
Lists AAC-LC artifacts: lost high-frequency content, pre-echo around transients,
distortion/aliasing and degraded stereo imaging at lower rates.

**ETSI TS 126 403 (3GPP AAC encoder specification, v17.0.0, 2022-05):**
<https://www.etsi.org/deliver/etsi_ts/126400_126499/126403/17.00.00_60/ts_126403v170000p.pdf>
**[P]** Describes spectral holes when quantization zeroes too many bands, and
requires hole-avoidance logic. It targets about 29 dB SNR per band and does not
distinguish tonal from noisy content in the same way Opus does.

**Perceptual noise substitution (PNS) demo, FAU Erlangen:**
<https://www.audiolabs-erlangen.de/content/resources/aesCodingTutorial/pns.html>
**[P-adjacent]** Replaces noise-like bands with generated noise after a
tonality check; misapplication creates audible artifacts. A decoded AAC high
band can therefore be uncorrelated with the master.

**Encoder-dependence:** the AAC standard defines the decoder, not the
psychoacoustic encoder ([CMU 15-322 notes](https://www.cs.cmu.edu/~15322/book/ch15/02.html))
so "AAC at 128 kbps" is not one fixed cutoff. Community measurements put
FFmpeg native AAC 128 kbps near a hard 17.3 kHz wall and Apple AAC 128 kbps
near 18.3 kHz with a softer slope
(<https://audiocipher.app/blog/fake-flac-spectrogram>, 2026-11-09) **[B]**.
YouTube's AAC fmt140 is 44.1 kHz and about 128 kbps; common measurements put its
cutoff near 15.2–15.9 kHz
(<https://ryoelectric.sakura.ne.jp/wp/videosite-soundquality>,
<https://y2down.cc/en/youtube-audio-quality-test>) **[B]**.

## 4. MP3 and Vorbis (context only)

- MP3 is band-limited and hole-ridden at low rates. LAME 3.100 CBR 128 kbps uses
  a lowpass near 17 kHz nominal; community measurements show an edge around
  16.7 kHz and zeroed content above 16 kHz at 128 kbps
  (<https://audiocipher.app/blog/fake-flac-spectrogram>,
  <https://www.cs.cmu.edu/~15322/book/ch15/02.html>) **[B/S]**. Pre-echo is
  reduced by switching to shorter windows on transients
  (<https://dialnet.unirioja.es/descarga/articulo/6041499.pdf>) **[S]**.
- Vorbis uses phase/point stereo above about 4 kHz when energy is low, and noise
  normalization re-injects noise into bands that lost energy, especially below
  q4 (<https://www.xiph.org/vorbis/doc/stereo.html>,
  <https://people.xiph.org/~xiphmont/demo/surround/demo.html>,
  <https://wiki.hydrogenaudio.org/index.php?title=Noise_normalization>) **[P/S]**.
  Lowpass is a configurable encoder choice
  (<https://www.xiph.org/vorbis/doc/vorbisenc/overview.html>) **[P]**.

## 5. Listening-test evidence and disagreements

- Deezer Research preprint, "Evaluating perceptual transparency of lossy music
  audio compression with Opus codec," arXiv 2610.20246 (2026-10-14):
  <https://arxiv.org/html/2610.20246> **[S/preprint]**. 21 listeners, 23
  excerpts. 128 kbps was not distinguishable on average in phase 1, but was
  degraded for the 10 most critical listeners; 160 kbps reached transparency.
- Hydrogenaudio blind-test threads report mixed ordering between AAC and Opus
  around 128 kbps:
  <https://hydrogenaudio.org/index.php/topic,120007.0.html>,
  <https://hydrogenaudio.org/index.php/topic,120166.0.html> **[S]**. One test
  found AAC 128 better than Opus 112 and AAC 112; at ~192 kbps VBR Opus scored
  highest.
- A 2026 community post re-examining the 128 kbps transparency claim cites
  Hines et al. 2014 (Opus 128 vs AAC-LC 128 on studio monitors) and argues the
  claim rests on a small listener sample:
  <https://hydrogenaudio.org/index.php/topic,129326.0.html> **[S]**.
- Conclusion: codec ranking depends on bitrate, encoder, content and listener
  training. Do not treat "Opus beats AAC" as a universal rule.

## 6. Are codec errors complementary?

I found no direct peer-reviewed AAC+Opus fusion study. Relevant neighbors:

**Sprechmann, Bronstein, Morel, Sapiro, "Audio restoration from multiple
copies," ICASSP 2013:** <https://vista.cs.technion.ac.il/wp-content/uploads/2018/10/SprBroMorSapICASSP13.pdf>
**[P, different noise model]** Copies share a master but have record-dependent
impulsive degradation. The method aligns copies and reconstructs in a
derivative domain. It supports the need for robust alignment, not the claim
that codec quantization errors are independent.

**Multi-copy averaging theory:** SoundFusion
<http://networks.cs.northwestern.edu/website/publications/soundfusion.pdf>
**[P-adjacent]** says gain depends on noise uncorrelatedness. If signal is
common and errors are independent, averaging N copies can give up to
`10 log10(N)` dB SNR; correlated errors reduce or cancel the gain.

**Multiple-description coding (MDC):** Schuller et al., IEEE TSAP 2005
<http://jelena.ece.cmu.edu/repository/journals/05_SchullerKMG.pdf> adds
encoder-side redundancy; it is not post-hoc fusion of ordinary AAC and Opus
streams. A Tohoku study of MP3 MDC
(<https://tohoku.elsevierpure.com/en/publications/multiple-description-coding-for-an-mp3-coded-sound-signal>)
uses Wiener filtering plus a "spectrum complement" to recover from split
descriptions **[S]**; this is the closest analogue to filling each codec's
holes from the other.

**Codec artifact taxonomy:** Hennequin, Royo-Letelier, Moussallam, ICASSP 2017
<https://romain-hennequin.fr/doc/ICASSP2017_Deezer_quality_estimation.pdf>
**[P]** names the common artifacts: high-frequency cut, discontinuities between
bands, and spectral holes/islands. Those are observable and differ by codec.

**Error signatures differ by design:**

| Cell | AAC-LC low rate | Opus around 160 kbps |
|---|---|---|
| Quiet high band | zeroed hole or PNS noise | spectral fold / noise fill |
| Transients | pre-echo from long transform | short MDCT reduces pre-echo but leaks across bands |
| Stereo high band | intensity stereo can collapse side | intensity stereo generally off above ~130 kb/s effective |
| Band edge | often ~15–17 kHz on YouTube | often ~20 kHz |

This supports the structural claim that the two errors are not the same object
everywhere. It does **not** prove that their residuals have low correlation or
that blending always wins; that must be measured.

## 7. How this connects to our data

- Our six real-song tests show the two copies have very different strengths:
  raw AAC has lower error in low frequencies, raw Opus is stronger through much
  of the mid/high range, and rule blending beats both overall on waveform SNR.
  The direction matches the structural difference above, but six songs are a
  small sample.
- The filtered hybrid study found UnCodec output useful only as a small
  16–20 kHz air-band add-on and harmful in low bands and above 20 kHz. This is
  consistent with Opus's high-band folding/noise-fill behavior: a model can
  change high-band plausibility even when it does not know the true waveform.
- The raw-AAC low-band sweep (`research/experiments/low-band-results.json`)
  finds a fixed 1000 Hz raw-AAC low band improves mean SNR and tone error on
  5/6 songs, while `RJzS9DuzalA` loses SNR. That is a strong clue about the rule
  blend, not proof that all codecs behave this way.
- Our `mix-study` 30-track controlled matrix shows the spectral-weighted blend
  beats simple average and single copies across many codec combinations. That
  supports a general regularity of complementary codec errors, while the
  reviewer reports warn that the same 30 tracks were used to tune and validate
  the rule; the effect size may be optimistic.

## 8. Testable hypotheses for WaveLoom

**H1 — Bandwidth complementarity is real but concentrated above the AAC edge.**
A frequency-dependent blend that uses AAC low and Opus high should beat both
single copies in the 14–20 kHz band. Check per-band LSD, not just overall score.
Risk: Opus high-band content may be folded/plausible rather than accurate.

**H2 — Blend SNR gain is bounded by residual correlation.**
Measure residual correlation `rho` between `AAC - FLAC` and `Opus - FLAC` per
band and frame. Independent equal errors cap uniform averaging at about +3 dB;
if `rho` is near 1 in a band, blending cannot help there. This check is missing
from the current reports.

**H3 — Optimal band weights vary with frequency and with the copies.**
Measure `rho(f)` and per-band error powers; compute optimal weights per band.
This explains the raw-AAC low-band result and tests whether the frozen rule's
weights leave easy gains on the table.

**H4 — Transient frames are the hard case.**
Pre-echo is correlated in time and direction across codecs. Compare blend gain
in transient vs steady frames and test frame-adaptive weights. Not yet tested.

**H5 — Mid/side blending should beat left/right blending.**
Both codecs starve the side channel at high frequencies. Compare L/R and M/S
band blends; check whether extra gain lives in the side channel above ~8 kHz.
Not yet tested.

**Metric guard:** because both codecs synthesize plausible high bands, an SNR
gain from averaging two wrong high bands does not prove recovered music. Add a
per-band error decomposition, clipping/peak checks and eventually a blind
listening test.

## 9. Open uncertainties

- Exact YouTube encoders, versions, and whether the two streams share
  pre-processing (loudness/DRC) are unknown. Shared processing could correlate
  part of the errors.
- Many cutoff figures are from community measurements marked **[B]**. They
  should be treated as guides, not standards.
- No direct prior art on AAC+Opus post-hoc fusion was found. Absence of
  evidence is not proof that nobody has tried it.
- Literature ranking of AAC vs Opus at 128 kbps conflicts across tests. Our
  project compares copies, not "which codec is better".
