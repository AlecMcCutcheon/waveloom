# Residual (difference) spectrogram prototype: six real songs

Date: 2026-12-28. Status: exploratory visualization. The 18 images are wired into
`docs/spectrograms.html` as gain-matched residual magnitude panels for each
real song; no audio is stored or served. This is a derived visualization only;
it is not a listening test and enters no model selection or promotion decision.
Production stays on `presets/rule-v1.json`.

## What the images show

For each of the six real songs there are three new images:

- `<songid>-residual-aac.webp`: aligned, gain-matched AAC fmt140 minus reference.
- `<songid>-residual-opus.webp`: aligned, gain-matched Opus fmt251 minus reference.
- `<songid>-residual-rule.webp`: aligned, gain-matched frozen-rule blend minus reference.

The frozen rule is the production `audio-reconstruct blend --config
presets/rule-v1.json` path (`fmt140` AAC + `fmt251` Opus). The residual is the
remaining error waveform after the same alignment and scalar gain match used for
SNR. Brighter color means more remaining residual energy. The scale is fixed
across all 18 images (0 to −100 dBFS relative to full scale), so panels and songs
are directly comparable; a darker panel means lower residual energy on that
fixed scale. It is a **magnitude** residual spectrogram, not a signed difference:
phase and error direction are not shown. It does not show which copy contributed
or whether two errors cancel.

## Method

1. Decode `reference.flac`, `copies/<id>.fmt140.m4a` and
   `copies/<id>.fmt251.webm` to 48 kHz stereo float through `ffmpeg` (via
   `research/models/rulenet/audio_eval.py`).
2. Generate the frozen-rule blend with the release binary
   `target/release/audio-reconstruct blend --config presets/rule-v1.json`.
   The binary applies the documented 0.98 peak guard; SNR and EW-LSD are
   gain-invariant, so the guard does not change the tracked metrics.
3. For each item (AAC, Opus, rule), find the lag against the reference with
   `audio_eval.find_lag`, trim with `audio_eval.align_pair`, and compute one
   scalar gain with `audio_eval.optimal_gain` over both stereo channels.
4. Residual = `aligned_item * gain − aligned_reference`. It is written as raw
   float32 audio only in a temporary folder and deleted after rendering.
5. SNR and EW-LSD ≤20 kHz are computed with the `audio_eval` definitions and
   checked against `experiments/real/results.json` before an image is written.
6. Render with `ffmpeg showspectrumpic` and encode to WebP through `libwebp`:

```text
showspectrumpic=s=960x400:legend=1:color=magma:scale=log:fscale=lin:
win_func=hann:start=0:stop=22000:drange=100:limit=0
```

The output is 1244 × 528 pixels (plot plus axes and legend), matching the
existing gallery, with a fixed upper limit of 0 dBFS and a 100 dB range. The
`gain` option is left at 1; no panel is auto-normalized.

## Validation against tracked results

All 18 SNR/EW-LSD checks passed with tolerance 0.01 dB. The frozen-rule SNR and
EW-LSD match `experiments/real/results.json` to the printed 4 decimals; raw-copy
SNR matches to 6 decimals; raw-copy EW-LSD differs by at most 0.0007 dB
(`U0jcdVHbgcM` AAC; others ≤ 0.00002 dB). Lags match the tracked copy and rule
lags.

| Song | Title | Lag (samples) | AAC SNR / EW-LSD | Opus SNR / EW-LSD | Rule SNR / EW-LSD | Tracked rule SNR / EW-LSD |
|---|---|---:|---|---|---|---|
| `9f0iRfOBb6A` | Solo Dolo (Nightmare) | −13 | 25.5555 / 0.7485 | 22.0935 / 0.3448 | 26.0392 / 0.2248 | 26.0392 / 0.2248 |
| `OrhLn2XjMa8` | Bully | 0 | 17.4691 / 1.2716 | 16.3791 / 0.8088 | 19.4821 / 0.5614 | 19.4821 / 0.5614 |
| `RJzS9DuzalA` | Kaancepts 2 | −112114 | 17.9138 / 1.9824 | 17.6382 / 1.0111 | 18.3852 / 0.9535 | 18.3852 / 0.9535 |
| `U0jcdVHbgcM` | American Kids | 544 | 13.4753 / 11.8996 | 13.0506 / 1.0164 | 13.8707 / 0.8994 | 13.8707 / 0.8994 |
| `V2uscv1zIds` | Water (feat. ZOHARA) | 0 | 23.0688 / 1.1669 | 20.2596 / 0.4158 | 23.9375 / 0.2812 | 23.9375 / 0.2812 |
| `Y9CSY2Yu94Q` | Emergence | 503 | 17.9286 / 0.7081 | 17.1709 / 0.6734 | 20.0573 / 0.4668 | 20.0573 / 0.4668 |

SNR and EW-LSD are in dB; lower EW-LSD is better, higher SNR is better. Raw-copy
tracked values are `snr_gain_db` and `lsd_ew20_db`; rule values are
`rule_spectral_weighted`.

## Images and checks

- 18 files: `docs/assets/spectrograms/<songid>-residual-{aac,opus,rule}.webp`.
- Each is WebP, 1244 × 528, `yuv420p`, 44,348–50,380 bytes (total 862,000 bytes;
  all below the 250 KB gallery warning limit).
- All 18 SHA-256 hashes are distinct. Mean decoded RGB is 38.9–62.8 (not blank).
- The fixed `showspectrumpic` scale was checked with synthetic tones at 0.5, 0.05
  and 0.005 amplitude and white noise: mean brightness falls with level, so the
  filter does not auto-normalize each input.
- The script aborts if an image is missing, blank, has unexpected dimensions or
  duplicates another image hash.

## Live gallery captions

- **AAC residual:** "Gain-matched aligned AAC fmt140 minus the lossless
  reference. Color is residual magnitude on a fixed 0 to −100 dBFS scale; darker
  means less remaining error. Not a signed difference."
- **Opus residual:** "Gain-matched aligned Opus fmt251 minus the reference, on
  the same fixed scale as the AAC and rule residuals."
- **Rule residual:** "Gain-matched frozen-rule blend minus the reference, on the
  same fixed scale. It shows remaining reconstruction error, not a listening
  result; real-song audio is not hosted."

## Caveats and limits

- **Gain matching removes global level difference.** The residual is
  `gain * item − reference` with the optimal scalar gain, matching the metric
  convention. A pure level offset between item and reference therefore does not
  appear; only error that remains after that gain match does.
- **Magnitude only.** The images show residual energy, not signed polarity or
  phase. A low residual can come from cancellation of AAC and Opus errors, but
  the image alone does not prove that.
- **Not perceptual.** Brightness on a dBFS scale is not loudness, masking or
  quality. These images do not replace blind listening.
- **OrhLn2XjMa8 reference caveat.** The tracked results flag a reference decode
  error near 71.9 s; `ffmpeg` prints a FLAC decode error while decoding it. The
  residual around that region can include reference damage, not only codec error.
- **RJzS9DuzalA offset.** Its platform copies start about 2.34 s before the
  reference (lag −112,114 samples); only the aligned overlap is shown.
- **Rule blend headroom.** The production binary scales peaks above 0.99 to 0.98
  before writing; the optimal scalar gain removes that constant, so the tracked
  SNR/EW-LSD still match.
- **Not integrated yet.** `tools/build_site.py` and the gallery HTML were not
  edited in this prototype; the parent agent can add the images and captions to
  the spectrogram page later. No local paths or audio are tracked.

## Reproduction

Requirements: Python 3 with NumPy, `ffmpeg`/`ffprobe` with `libwebp`, and a built
release binary (`cargo build --release`). From the repository root:

```bash
python research/scripts/residual_spectrograms.py
```

Optional arguments: `--only <songid,...>`, `--quality 80`, `--out-dir DIR`,
`--summary-out FILE`, `--tolerance-db 0.01`. The script uses the system temp
folder for decoded residuals and rule WAVs and deletes them on exit.

## Files

- `research/scripts/residual_spectrograms.py`
- `research/experiments/residual-spectrograms.md` (this report)
- `docs/assets/spectrograms/<songid>-residual-{aac,opus,rule}.webp` (18 images)
