# R8 — Research direction and public atlas review

Date: 2026-12-28. Agent follow-up review of the full public research atlas
(home, paper, experiments, spectrograms, data, audio, reviews and open
questions), including TVLocal-38 in the context of the wider progression.
Source: WaveLoom research atlas, paper and experiment results.

This review adds no new experimental claim. It records research concerns,
next steps and documentation gaps. All review passes on this site (R1–R8) are
agent reviews (AI sub-agents), not human peer review.

## Overall impression

WaveLoom's strongest contribution may be its research methodology and the
evidence accumulated, rather than any single blending algorithm. Improving
reconstruction metrics is not the same as producing audio that sounds better
to a listener; that distinction must stay explicit.

Four findings stand out.

### A. Codec complementarity is real, but codec rankings are not universal

The controlled codec matrix shows that AAC, Opus, MP3 and Vorbis have
different error characteristics. No codec wins across all frequencies and
both metrics. The point is not to combine different encodings; it is to use
the fact that their errors can be different.

On the six real songs, AAC gives better waveform accuracy in low frequencies
and Opus generally gives better spectral accuracy in high frequencies. The
frozen blend uses those differences. The 50-track open-license study
complicates the story: the AAC + Opus pairing wins both metrics on 41/50
tracks, but its mean waveform gain is not confirmed under recording-group
clustering. Complementarity has support; how best to exploit it is open.

### B. More copies can make reconstruction worse

The all-five-copy experiment is one of the most valuable negative findings:

| Method | SNR | EW-LSD |
|---|---:|---:|
| Frozen pair | 20.30 | 0.565 |
| All five copies | 17.54 | 0.690 |

Weaker copies add errors that outweigh their extra information. The project
needs to estimate input reliability before deciding how much influence each
copy should have. That principle should apply to every future architecture.

### C. Neural reconstruction has a domain-generalization problem

The RuleNet progression shows the pattern:

1. Original RuleNet (247 features, 32 band weights) improved held-out
   controlled and open clips, but lost on all six real songs.
2. RuleNet-Large improved proxies with more data and capacity; real-song
   results still regressed.
3. RuleNet-Basis restricted outputs to smooth bounded curves; real-song
   performance became nearly neutral.
4. RuleNetMulti added local time-frequency weights, gates and a training
   teacher; proxies improved, but local weights hurt real-song tone.
5. The corrected group-clean split and predeclared follow-up selected the
   clean baseline on validation, not the aggressive augmentation or
   regularization variants; it still did not beat the frozen rule on real
   songs.

More training examples from similar direct-encode sources did not solve the
problem. This is an argument against simply scaling the network again.

### D. The codec-damage map is a promising direction

The exploratory codec-damage diagnostic predicts local AAC/Opus damage from
copy-only features. Its best balanced blind map gave +0.211 dB SNR and
−0.0109 dB EW-LSD (43/50 both wins) on the same exploratory open corpus. A
reference-informed oracle reached +2.146 dB SNR and −0.0603 dB EW-LSD.

The oracle is not deployable, but it shows substantial local headroom. The
blind map captures only a small part. The caveat is large: the same 50 tracks
were used for feature choices and scoring, so this is exploratory evidence,
not independent validation. This direction is more interesting than another
global or fixed frequency curve.

## Assessment of site sections

| Section | Assessment |
|---|---|
| Home / research atlas | Strongest overview. Accessible percentages and limitations sit next to positive results. |
| Research paper | Most important technical document. Needs to stay synchronized with the latest experiments. |
| Experiments | Best research history. Kept, exploratory, shelved and failed approaches are separate; newest model research should be in the main timeline more consistently. |
| Spectrograms | Good explanatory evidence with consistent scales. Add difference and residual views. |
| Data and definitions | Excellent transparency: sanitized data, definitions and traceability. |
| Audio demonstrations | Needs work. The synthetic sample is a sanity check, not representative; loudness-matched controlled listening comparisons are missing. |
| Reviewer reports | Unusually valuable. Addressed documentation items are not proof that scientific questions are solved. Reviews must be labelled as agent reviews. |
| Open questions | Good roadmap. Residual correlation, transients and Mid/Side are not exhausted. |

## Documentation issues

### A. Research documentation has fallen out of sync

The paper includes RuleNet and the codec-damage map; the experiments page
includes TVLocal-38. But the home page does not surface the newer RuleNet and
codec-damage research, the paper does not include TVLocal-38 as a numbered
experiment, the data page has `tvlocal.json` while the paper progression does
not account for it, and the experiment timeline introduction still says
twelve stages. A single canonical research chronology should drive the
overview pages.

### B. Metrics need another dimension

SNR and EW-LSD are useful but not sufficient. Add or report more dimensions:
SI-SDR, ViSQOL, transient preservation, stereo correlation, residual
correlation and true peak. Do not optimize one dimension at the expense of
another. SI-SDR and ViSQOL are not replacements for listening tests.

### C. The spectrogram gallery could show residuals

Add AAC residual, Opus residual, reconstruction residual and a view of where
source errors reinforce or cancel. Let readers select song, method, frequency
range and time interval. A map of where each source contributes useful
information would explain why an algorithm works.

### D. The listening page is unfinished

The synthetic CC0 sample is sensible for a public site, but the project needs
a proper listening study: loudness-matched A/B, randomized order, blind
preference, separate comparisons for bass, transients, vocals and stereo
imaging, multiple genres, and a test of whether listeners can distinguish the
frozen rule from the best single copy.

## Recommended next research

Do not abandon adaptive blending or machine learning. Change the question
from "can we predict the best AAC/Opus weighting?" to "can we estimate the
local reconstruction reliability of each input and make bounded, conservative
decisions?"

1. **Validate TVLocal properly.** Preserve the locked results, fix the
   block-count issue, use a fresh independent test, and investigate why
   shuffled features retain so much performance.
2. **Investigate the codec-damage map.** Test whether its gains survive a
   genuinely independent corpus and real platform encodes.
3. **Measure residual relationships.** Compute frequency-dependent error
   correlation, including transient and steady-state frames. This can explain
   when blending helps and when it hurts.
4. **Investigate Mid/Side reconstruction.** AAC and Opus treat stereo
   differently; test whether independent M/S or hybrid blending beats L/R.
5. **Add a conservative fallback.** If a beneficial adjustment is not
   confident, keep the frozen rule instead of forcing an improvement.
6. **Run blind listening tests.** Establish perceptual meaning before
   stronger claims.
7. **Consider a small safe candidate ladder.** Choosing among prevalidated
   profiles with a conservative default may be more robust than unrestricted
   time-frequency weight prediction, and is easier to test and reproduce.

The next major milestone should be perceptual improvement on genuinely
independent real-world recordings, not another gain on controlled proxies.

## Verdict

| Area | Assessment |
|---|---|
| Research methodology | Excellent |
| Experimental transparency | Excellent |
| Negative-result documentation | Excellent |
| Codec characterization | Strong |
| Reconstruction approach | Promising |
| Generalization evidence | Incomplete |
| Perceptual validation | Missing |
| Documentation consistency | Needs attention |
| Production architecture | Sensible |

## Handling record

Statuses match `docs/reviews.html` and `docs/data/reviews.json`. All review
passes R1–R8 are agent reviews; no human peer review is claimed.

| ID | Issue | Status | What changed / what is open |
|---|---|---|---|
| R8-01 | Research docs out of sync: paper lacks TVLocal, home lacks newer research, timeline says twelve stages | Addressed in docs | Paper adds numbered TVLocal-38, diagnostics and validation-diagnostics sections; timeline adds RuleNet, codec-damage, diagnostics and validation-diagnostics stages; home findings and open questions include the newer research. Pages still repeat text rather than generate from one source. |
| R8-02 | Metric framework needs SI-SDR, transients, stereo and residual dimensions | Addressed in docs - study added | Exploratory extra-metrics study added (SI-SDR, transient vs steady SNR, stereo preservation, peaks and clipping). It is in the paper and open questions; it is not a listening test and enters no promotion decision. |
| R8-03 | Spectrogram gallery lacks difference and residual views | Partly addressed | 18 residual magnitude panels added to the real-song gallery (AAC, Opus and rule minus reference, fixed 0 to -100 dBFS scale). Signed difference, source-contribution maps and interactive selectors are not built. |
| R8-04 | Listening page needs loudness-matched blind comparisons | Open - protocol predeclared | A blind listening study is predeclared in [`listening-blind-predeclared-20261228.md`](../experiments/listening-blind-predeclared-20261228.md) with generator `research/scripts/listening_study.py` (six seen real songs, FFmpeg `ebur128` loudness match to -23 LUFS, frozen rule vs higher-SNR single copy, AAC fmt140 for all six, blind A/B and ABX, 24-listener target). Synthetic self-check passes; no listener responses exist and no listening test has run. |
| R8-05 | Reviews page does not state that review passes are agent reviews | Addressed | Reviews page, paper, README and data note now state that all review passes R1-R8 are agent reviews (AI sub-agents), not human peer review. |
| R8-06 | Codec-damage map lacks independent validation | Partly addressed | Exploratory external check on the 30 already-open U_direct tracks (STFT diagnostic metric, not clean held-out) gave +0.4487 dB SNR / -0.0306 dB EW-LSD, 29/30 both; fresh independent corpus and real platform encodes are still needed. |
| R8-07 | TVLocal needs proper validation of the fixed loop on fresh data | Partly addressed | Locked TVLocal results stay closed and unchanged. Validation-only diagnostics ran once at code commit `e751cf9` with all D1–D7 checks passing; results in [`rulenet-timevarying-diagnostics.md`](../experiments/rulenet-timevarying-diagnostics.md). The corrected loop is still unvalidated on locked or fresh data and U_platform is empty. |
| R8-08 | No conservative fallback or safe candidate ladder tested | Partly addressed | Predeclared validation-only safe-ladder study ran on 25 validation entries/19 groups. Primary `L0_gate_three` is not supported: mean ΔSNR +0.0201 dB (CI [+0.0000, +0.0681]), mean ΔEW-LSD -0.00042 dB (CI [-0.00125, +0.00000]), 2/25 both-metric wins, selected rule 23/25, fixed fc4000 2/25, meta5 0/25; selection adds value beyond fixed rungs is not established. Fixed fc4000 is descriptive only (+0.1124 dB / -0.00548 dB, 22/25 both). `rule-v1` stays frozen; fresh test/platform data and listening remain open. |

Related: [TVLocal report](../experiments/rulenet-timevarying.md) ·
[TVLocal diagnostics protocol](../experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md) ·
[TVLocal diagnostics report](../experiments/rulenet-timevarying-diagnostics.md) ·
[safe-ladder report](../experiments/safe-ladder.md) ·
[listening protocol](../experiments/listening-blind-predeclared-20261228.md) ·
[codec-damage map](../experiments/codec-damage-map.md) ·
[R7 review](tvlocal-review.md).
