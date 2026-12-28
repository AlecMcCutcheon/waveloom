# R7 — TVLocal-38 follow-up review

Date: 2026-12-28. Scope: agent follow-up review of the TVLocal-38 predeclared
experiment, its controls and the public experiment page. This review adds no new
site defects. It records research concerns and next steps after the locked test
closed. Source: WaveLoom TVLocal-38 experiment and results. All review passes
R1-R8 on this site are agent reviews (AI sub-agents), not human peer review.

## Overall impression

WaveLoom is becoming a genuinely interesting piece of audio research. It lets
negative results change the direction of the project instead of trying to prove
the original hypothesis. Three things stand out:

1. Controlled experiments are separated from real-world results. A technique
   can look excellent on a small dataset and still fail to generalize.
2. Production stays separate from experimental research. Experimental
   complexity does not creep into the reconstruction tool.
3. Failed experiments are preserved. The low-band AAC experiment kept the
   promising six-song result and also documented that it failed on the
   controlled held-out test and on the independent corpus.

## TVLocal-38

TVLocal-38 is a meaningful evolution of earlier approaches:

- It predicts AAC/Opus blending weights from 38 features derived from the copies.
- It changes weights every 0.5 s.
- It uses separate frequency bands instead of one global mixing ratio.
- Outputs stay bounded to combinations of the original audio sources.

Instead of assuming that AAC is better in one range and Opus in another, the
algorithm can adapt its decisions as the music changes.

### 1. The results are encouraging

Versus frozen `rule-v1` on the locked test:

| Metric | Value |
|---|---:|
| SNR improvement | +0.981 dB |
| EW-LSD improvement | −0.02757 dB |
| Both metrics improved | 24/30 (80%) |
| Locked test tracks | 30 |
| Recording groups | 20 |

The confidence intervals exclude zero for both metrics.

### 2. The controls are arguably more interesting than the main result

| Method | ΔSNR | ΔEW-LSD | Both wins |
|---|---:|---:|---:|
| TVLocal-38 | +0.981 | −0.02757 | 24/30 |
| 7-feature control | +0.759 | −0.02438 | 25/30 |
| Shuffled features | +0.799 | −0.02101 | 23/30 |
| Block shuffle | +0.861 | −0.02258 | 19/30 |
| Time-mean weights | +0.915 | −0.02505 | 21/30 |
| Existing `pre_base` | +1.541 | −0.03975 | 27/30 |

How much of the improvement comes from understanding the audio, versus simply
having a better mechanism for adjusting the blend? The shuffled-feature control
keeps much of the performance. That suggests the model may benefit more from
learned weighting tendencies or structure than from its interpretation of the
audio. This is not a failure; it is an important research finding. The next
question is what the model learns:

- General weighting preferences.
- Genre or recording characteristics.
- Time-varying codec reliability.
- Spectral patterns that correlate with reconstruction quality.

### 3. The `pre_base` result deserves investigation

The existing model beat TVLocal-38 on both metrics. Because it was not the
predeclared candidate, it is not a fair head-to-head victory. Its architecture,
features and weight distribution should be compared before more TVLocal work.

### 4. The implementation audit matters

The locked test had a block-count bug: inferred weight maps were truncated to
the first 22 of 40 time blocks, with the final block repeated after that. The
code was fixed later, but the locked test was not rerun because that would
violate the predeclared protocol. Preserving the original results is correct.
The next experiment should verify:

- All 40 time blocks are applied.
- Output weights align with their intended time positions.
- All frequency bands receive the correct weights.
- Training and inference feature pipelines agree.

The existing test cannot be used to claim that the corrected implementation is
validated.

## Suggested priorities

Do not immediately make TVLocal-38 bigger or add another neural architecture.
Focus on what it learns:

1. **Feature ablation.** Remove feature groups and measure their contribution:
   spectral, temporal, codec-artifact and block-level features.
2. **Temporal resolution.** Test block durations around 0.125, 0.25, 0.5, 1 and
   2 s. There is a tradeoff between responsiveness and stability; a model that
   reacts too quickly could add audible fluctuation.
3. **Weight smoothness.** Test whether neighboring blocks need continuity.
   Abrupt frequency-dependent weight changes could create artifacts even when
   single blocks score well.
4. **A genuine platform-copy test.** Controlled direct-encode results are
   useful, but the application uses independently produced platform encodes.
   Generalization to real-world copies must be shown before production.
5. **Listening tests.** Higher SNR and lower EW-LSD do not prove that audio
   sounds better. Blind A/B comparisons are needed between the frozen rule,
   TVLocal and the original copies.

## Recommendation

TVLocal is a more interesting direction than more fixed cutoffs or more codecs
in a static rule. Resist adding model complexity. A recurring theme is that
techniques which do well on controlled data struggle on real platform audio.
The next breakthrough is more likely to come from understanding codec behavior,
source characteristics and copy reliability over time than from a larger
network.

One useful experiment would show whether the model can identify when one copy
becomes less reliable than another, not only which copy is better on average.
That would be a stronger demonstration of adaptive reconstruction. Keep
`rule-v1` frozen until something shows repeatable gains on both real platform
audio and an independently held-out dataset.

## Handling record

Statuses match `docs/reviews.html` and `docs/data/reviews.json`.

| ID | Issue | Status | What changed / what is open |
|---|---|---|---|
| R7-01 | Controls do not show that the 38 features cause the gain | Addressed in wording | The report and TVLocal site section already state that most gain is not specific to full time-varying 38-feature inference and show the control table. |
| R7-02 | `pre_base` scores higher on both metrics and needs a fair comparison | Open | Recorded as a follow-up question. `pre_base` is larger (70,119 vs 26,353 parameters), uses 247 features and was not affected by the test-loop bug. No new run started. |
| R7-03 | Block-count bug leaves the corrected implementation unvalidated | Partly addressed | The test-loop K fix is in `main`; the locked test stays closed. Validation-only diagnostics ran once at code commit `e751cf9` with all D1–D7 checks passing (K from frames, every block applied and aligned, band alignment, feature parity, C7/C8, archived-reference reproduction). The corrected loop is still not validated on locked or fresh data. |
| R7-04 | No independent platform-copy stratum exists | Open | `U_platform` is still empty. No promotion run can start without a locked, untouched platform-copy stratum. |
| R7-05 | No listening evidence | Open - protocol predeclared | A blind listening protocol is predeclared at [`listening-blind-predeclared-20261228.md`](../experiments/listening-blind-predeclared-20261228.md) (loudness-matched, randomized, frozen rule vs higher-SNR single copy, six seen real songs; generator self-check passes). No listener responses exist. |
| R7-06 | Test feature groups, block duration and weight continuity before adding capacity | Addressed in docs - study run | Predeclared validation-only diagnostics ran once at code commit `e751cf9`; report [`rulenet-timevarying-diagnostics.md`](../experiments/rulenet-timevarying-diagnostics.md). Spectral and block/packet feature removal meet the loss rule, local removal does not; no block duration or smoothing setting meets its rule (BF=47 stays); no arm promotes production. |

Related: [TVLocal report](../experiments/rulenet-timevarying.md) ·
[TVLocal results](../experiments/rulenet-timevarying-results.json) ·
[diagnostics protocol](../experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md) ·
[diagnostics report](../experiments/rulenet-timevarying-diagnostics.md) ·
[safe-ladder report](../experiments/safe-ladder.md) ·
[listening protocol](../experiments/listening-blind-predeclared-20261228.md).
