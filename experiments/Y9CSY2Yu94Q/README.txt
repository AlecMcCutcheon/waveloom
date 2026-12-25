YouTube Music test: Y9CSY2Yu94Q ("Emergence")
Reference-tested with /var<local-downloads>/Sleep Token - Emergence.flac
================================================================================

RAW COPIES (saved unmodified in copies/):
- Y9CSY2Yu94Q.fmt251.webm  Opus ~136 kbps
- Y9CSY2Yu94Q.fmt140.m4a   AAC  ~128 kbps (44.1 kHz source stream)
- Y9CSY2Yu94Q.fmt250.webm  Opus ~69 kbps
- Y9CSY2Yu94Q.fmt249.webm  Opus ~52 kbps
Format 139 (AAC ~49 kbps) failed with HTTP 403 from YouTube and was skipped.

MAIN RESULT (reference-tested):
- reconstructed.flac / reconstructed.wav
  Fused only the two higher-quality copies (fmt251 + fmt140) with the
  spectral-weighted method. 48 kHz stereo, 386.25 seconds.
  Output peak was +1.32 dBFS, so it was scaled down 1.49 dB to peak at
  about -0.2 dBFS. It is about 1.5 dB quieter than the raw copies.
- reconstructed-waveform-avg.flac / .wav
  Same two copies, plain waveform average, scaled down 1.34 dB.

MEASUREMENTS AGAINST THE LOSSLESS REFERENCE (full song):
The reference FLAC is 44.1 kHz stereo, same duration, same loudness.
All copies aligned at 0 samples to each other; the reference has a 10.48 ms
offset that the comparison step aligns before measuring.

Signal                         Raw SNR dB  Gain-matched SNR dB  LSD dB
-----------------------------  ----------  ---------------------  ------
fmt251 (Opus 136k)                    17.15                  17.17   23.37
fmt140 (AAC 128k)                     17.92                  17.93   31.30
fmt250 (Opus 69k)                     11.25                  11.33   24.53
fmt249 (Opus 52k)                     10.01                  10.13   24.55
All 4, spectral-avg                   12.84                  16.94   22.67
Top 2, spectral-avg                   15.04                  20.18   22.43
Top 2, spectral-fuse                  15.24                  20.11   21.51
Top 2, waveform-avg                   15.21                  20.21   23.07
Top 2, spectral-weighted (main)       14.77                  20.06   21.31

LSD and gain-matched SNR are the fair comparisons here because the main
output was scaled down to avoid clipping. Higher SNR is better; lower LSD is
better.

What the reference test showed:
- Fusing the two good copies beats every single copy on both fair metrics:
  +2.13 dB gain-matched SNR over the best single copy (AAC 128k, 17.93 dB),
  and 2.06 dB lower LSD than the best single copy (Opus 136k, 23.37 dB).
- Adding the two low-bitrate copies made waveform SNR worse (16.94 dB for all
  four vs 20.06 dB for the top two). The low-bitrate copies dragged the result
  down.
- The main result preserves the full 16.5 kHz bandwidth of the Opus copy while
  gaining much of the waveform accuracy of the AAC copy.
- This proves the method can recover real detail against a true lossless
  reference in this case. It does not mean every song or every set of copies
  will improve.

FILES:
- reconstructed.flac / reconstructed.wav - main reference-tested result
- reconstructed-waveform-avg.flac / .wav - alternate waveform average
- copies/ - four raw downloaded streams
- reference-eval/ - logs from every method and subset tried
- result-spectral-weighted.txt - main result log with reference table
- result-waveform-avg.txt - alternate log with reference table
- result-all4-spectral-avg.txt / result-all4-waveform-avg.txt - earlier all-4 logs
- analyze.txt - blind metrics of raw copies
- checksums.sha256 - SHA-256 for outputs and raw copies

I cannot listen to audio here. Judge the main result by ear against the raw
copies and the reference. Match volume first because the output is about 1.5 dB
quieter.

VISUAL REPORT / WEB UI (added later, updated with AudioSR tracks):
- report.html: self-contained visual report with audio players, leaderboard,
  SNR/LSD bar charts, per-band charts, 10-second segment charts, and
  log-frequency spectrogram and difference-from-reference maps. Tracks:
  4 raw copies, 2 fused outputs, 3 AudioSR outputs (purple AudioSR role).
- reference.flac is a symlink to your Downloads reference.
- Served at http://127.0.0.1:8765/report.html while the local Python HTTP
  server is running. To restart it:
    cd <repo>/experiments/Y9CSY2Yu94Q
    python3 -m http.server 8765 --bind 127.0.0.1
- To rebuild the report:
    ../../target/release/audio-reconstruct report --reference reference.flac \
      --out report.html \
      --title 'Emergence - YouTube Music copies, fusion and AudioSR' \
      --fused 'Top 2 spectral-weighted (main)=reconstructed.flac' \
      --fused 'Top 2 waveform-avg=reconstructed-waveform-avg.flac' \
      --audiosr 'AudioSR on AAC 128k=audiosr/audiosr-from-aac128.flac' \
      --audiosr 'AudioSR on Opus 136k=audiosr/audiosr-from-opus136.flac' \
      --audiosr 'AudioSR on fused (top 2)=audiosr/audiosr-from-fused.flac' \
      copies/Y9CSY2Yu94Q.fmt251.webm copies/Y9CSY2Yu94Q.fmt140.m4a \
      copies/Y9CSY2Yu94Q.fmt250.webm copies/Y9CSY2Yu94Q.fmt249.webm

EXTRA REFERENCE TESTS (band, time and spectrogram):
- Main fused (spectral-weighted): 4 of 8 frequency bands beat the best single
  copy on SNR. It lost SNR in Sub, Bass and Low-mid to AAC 128k, but won in
  Mid through Brilliance. It beat the best single copy on LSD in 8 of 8 bands.
- Main fused vs best single copy by 10-second segments: wins 33 of 39 segments
  on SNR (mean +1.15 dB; 6 segments worse) and 39 of 39 segments on LSD
  (mean +2.96 dB lower).
- Waveform-avg vs best single copy: wins 33 of 39 segments on SNR (mean
  +1.35 dB) and 39 of 39 on LSD (mean +1.52 dB lower).
- Main vs waveform-avg: waveform-avg has higher SNR in all 39 segments;
  main spectral-weighted has lower LSD in all 39 segments. The trade-off is
  visible in the band chart and spectrogram difference map.
- Main result LSD in the report is 20.97 dB (lower than the 23.37 dB best
  single copy). Report scores are computed by the report command from the
  saved FLAC files; earlier reconstruct logs had slightly different LSD
  values because they measured the in-memory output before FLAC save.
- Blind metrics: all four raw copies have similar loudness and stereo image,
  but the 69k and 52k Opus copies have much lower waveform SNR against the
  reference (11.33 and 10.13 dB vs 17.93 dB for AAC 128k).
- The report still does not prove that every YouTube track can be improved.
  It proves this specific two-copy fusion recovered real detail from this
  song against the lossless reference, while also showing its weak bands and
  time segments.

AUDIOSR SUPER-RESOLUTION (added later):
Setup:
- Project venv: <repo>/.venv
  Python 3.10.20, torch 2.0.1+cu118, torchaudio 2.0.2+cu118, numpy 1.23.5,
  librosa 0.9.2, transformers 4.30.2, huggingface_hub 0.16.4, and AudioSR
  0.0.7 installed editable from third_party/versatile_audio_super_resolution.
- Weights: haoheliu/audiosr_basic (6.18 GB checkpoint) in the project cache
  .cache/huggingface/ (HF_HOME is set by the wrapper scripts).
- Local interface: scripts/audiosr_server.py runs at
  http://127.0.0.1:8766/ (upload page, /health, POST /super-resolve with
  multipart upload or JSON input/output paths). CLI: scripts/audiosr_infer.py.
- The server loads the model once on cuda:0, uses about 6 GB VRAM, and runs
  one request at a time (HTTP 409 if busy).

Inputs fed to AudioSR (all three full songs, same settings):
- copies/Y9CSY2Yu94Q.fmt140.m4a  (AAC 128k, best single copy by SNR)
- copies/Y9CSY2Yu94Q.fmt251.webm  (Opus 136k, best single copy by LSD)
- reconstructed.flac             (top-2 spectral-weighted main fused result)
Settings: model basic, seed 42, ddim_steps 50, guidance_scale 3.5,
chunk_duration_s 10.24, overlap_duration_s 1.0, pre_lowpass off, cuda:0.
Output: 48 kHz mono 32-bit float WAV, 24-bit FLAC copy, JSON metadata.
Run time: 158.1 s / 157.8 s / 157.1 s of inference (~42 chunks each);
159 s / 160 s / 158 s wall per song. Output duration = 386.253333 s
(same as input). Output peak = 0.0 dBFS from the upstream +/-1.0 clamp:
18 / 20 / 15 isolated clipped samples (no flat-top runs; 0.0001%).
Note: the report's blind peak of -3.0 dBFS for AudioSR tracks is a -3 dB
mono-to-stereo ffmpeg upmix offset; the actual WAV peak is 0.0 dBFS.

RESULTS AGAINST THE LOSSLESS REFERENCE (full song, mono-downmix metrics):
Signal                          Gain SNR dB  LSD dB
------------------------------  -----------  ------
AAC 128k raw (fmt140)                 17.93   31.30
Opus 136k raw (fmt251)                17.17   23.37
Top 2 spectral-weighted (main)        20.06   20.97
AudioSR on AAC 128k                    4.93   16.73
AudioSR on Opus 136k                   4.92   16.54
AudioSR on fused (top 2)               5.24   15.69

What the AudioSR test showed:
- AudioSR on the fused track produced the best AudioSR result on both
  metrics: LSD 15.69 dB (1.04 dB lower than AudioSR on AAC, 0.85 dB lower
  than AudioSR on Opus) and SNR 5.24 dB (0.31 and 0.32 dB higher). Feeding
  the fused copy helped AudioSR a little.
- Overall LSD improved a lot: AudioSR on fused is 5.28 dB lower than the
  fused main result, 7.68 dB lower than the best single copy on LSD
  (Opus 136k, 23.37 dB), and 14.61 dB lower than AAC 128k (31.30 dB).
- Waveform SNR collapsed: AudioSR on fused is 5.24 dB vs 20.06 dB for the
  fused main and 17.93 dB for the best single copy on SNR (AAC). AudioSR
  wins 0 of 39 ten-second segments on SNR against the fused main and
  best single copy (mean -14.92 dB vs fused; range -24.79 to -6.59 dB).
- Per-band LSD exposes the catch: AudioSR on fused beats the fused main and
  the best single copy on LSD in only 1 of 8 bands, Air >16k (28.47 dB vs
  35.23 dB fused / 40.36 dB best single). It is worse in all other 7 bands:
  Sub 7.15 vs 5.54, Bass 3.03 vs 0.90, Low-mid 3.09 vs 1.07, Mid 3.47 vs
  1.78, Upper-mid 4.82 vs 2.85, Presence 7.29 vs 3.46, Brilliance 16.30 vs
  5.49 (fused main values). The overall LSD gain comes almost entirely from
  the >16 kHz band.
- Why: the lossless reference itself has cutoff 16523 Hz and only 0.001%
  spectral energy above 16 kHz; the raw copies have 0.00% >16k. AudioSR
  added energy above 16 kHz (0.74-0.85% >16k, measured cutoff 24000 Hz) and
  raised Brilliance/Air band SNR to -8.1/-29.9 dB. That high band is likely
  generated noise/harmonics, not recovered detail. AudioSR also gives
  negative SNR in Air and much worse low/mid band LSD; SNR is harsh for
  generative models, but here the waveform is clearly farther from the
  reference than the raw or fused copies.
- AudioSR downmixes to mono. Raw copies and fused outputs are stereo (L/R
  corr 0.59); AudioSR outputs are mono (L/R corr 1.00 after report decode).
  SNR/LSD in the report are computed on mono downmix for every track, so
  those scores are fair, but stereo width is lost in AudioSR outputs.
- Listen before judging, and match volume first: actual AudioSR WAV RMS is
  -15.04 / -14.76 / -15.58 dBFS vs -12.3 dBFS for the raw copies (about
  1.5-2.7 dB quieter). The report shows -18.1 / -17.8 / -18.6 dBFS because
  ffmpeg mono-to-stereo upmix adds a -3 dB offset before blind metrics.

AUDIOSR FILES (in audiosr/):
- audiosr-from-aac128.wav / .flac / .json - AudioSR on AAC 128k
- audiosr-from-opus136.wav / .flac / .json - AudioSR on Opus 136k
- audiosr-from-fused.wav / .flac / .json - AudioSR on fused main
- report.html includes all three as purple AudioSR tracks with players,
  band/segment charts, and spectrogram maps; served at
  http://127.0.0.1:8765/report.html.

TALK TO AUDIOSR / RERUN:
- Server (currently running at http://127.0.0.1:8766/):
    cd <repo>
    .venv/bin/python scripts/audiosr_server.py --host 127.0.0.1 --port 8766
- Upload file -> WAV bytes:
    curl -sS -F "file=@input.m4a" -F "seed=42" -F "ddim_steps=50" \
      -F "chunk_duration_s=10.24" -F "overlap_duration_s=1.0" \
      http://127.0.0.1:8766/super-resolve -o output.wav
- Local path -> output + JSON metadata (add "flac": true for FLAC):
    curl -sS -X POST http://127.0.0.1:8766/super-resolve \
      -H 'Content-Type: application/json' \
      -d '{"input":"/abs/in.flac","output":"/abs/out.wav","flac":true,"seed":42,"ddim_steps":50,"chunk_duration_s":10.24,"overlap_duration_s":1.0}'
- CLI:
    .venv/bin/python scripts/audiosr_infer.py input.m4a -o out.wav \
      --flac --metadata out.json --chunk-seconds 10.24 --overlap-seconds 1.0
- Health: curl -sS http://127.0.0.1:8766/health

HYBRID PROTOTYPES AND SETTINGS TESTS (added later; not final):
- candidates/ holds four prototype FLACs: AudioSR CFG 1.0 on fused (mono),
  AAC low <1k + fused, fused + AudioSR CFG1.0 >16.5k (g=0.25), and the
  combined AAC low + fused + AudioSR top blend. Detail, formulas, settings
  grid, and caveats: candidates/README.txt.
- Best prototype: AAC low <1k + fused + AudioSR CFG1.0 >16.5k g0.25 gives
  gain SNR 20.47 dB / LSD 8.18 dB (main fused: 20.06 / 20.97; AudioSR CFG1.0
  full: 6.33 / 11.02; AudioSR CFG3.5 full: 5.24 / 15.69).
- CFG 1.0 AudioSR cut noise a lot, ran in 101 s vs 157 s for CFG 3.5, and
  reduced >16 kHz energy to 0.009% (baseline 0.740%).
- report-candidates.html shows the prototype tracks and AudioSR settings
  outputs at http://127.0.0.1:8765/report-candidates.html. Main report.html
  and reconstructed.flac are unchanged.
- No reference audio is used in any prototype signal path; the reference was
  used only for scoring and development comparisons. Crossovers and gain were
  tuned on this one song, so test other tracks before adopting.
- Candidate checksums: candidates/checksums.sha256.

TUNED BAND-AWARE HYBRID (earlier candidates; kept for comparison):
- tuning/ holds tuned candidates and the full AudioSR CFG 0.5 output. Old
  rule: gain-matched AAC below smooth 500-1200 Hz, fused main in the middle
  up to its 16523 Hz cutoff, and AudioSR CFG 0.5 above 17000 Hz at gain 0.10
  or 0.15. No reference is used in the path. Details: tuning/README.txt.
- Old tuned low only: SNR 20.53 / LSD 20.25 (alt hard 800 Hz: 20.50 / 20.06).
- Old tuned + AudioSR top g0.15: SNR 20.53 / LSD 7.50 (the 7.50 comes from
  filling quiet Air bins; ViSQOL dropped from 4.5648 to 4.4789, and a later
  gain grid showed ViSQOL falls at every SR gain).
- AudioSR CFG 0.5 is cleaner than CFG 1.0 and 3.5, but slower (156 s vs
  101 s vs 157 s). Cut-excerpt tests show AudioSR fills missing 10-16 kHz
  with plausible sound, not recovered detail; never use full SR as a
  replacement.

IMPROVED PROFILE HYBRID (latest; no reference in signal path):
- tuning/fused-profile-hybrid.flac: profile-picked AAC 128k low blend with a
  hybrid base (waveform-avg below 6000 Hz + spectral-weighted main above
  6000 Hz), smooth 500-1500 Hz crossover, gain -1.374 dB. SR top fill is OFF
  by default now because it never raised SNR and ViSQOL fell at every gain
  (0.03-0.15).
- SNR 20.61 dB / LSD 20.25 dB vs fused 20.06 / 20.41 (+0.55 dB SNR, -0.16
  LSD); +0.08 dB SNR over old tuned low. Wins SNR 39/39 and LSD 33/39
  segments vs fused; cutoff 16523 Hz preserved. ViSQOL 4.5661 vs old tuned
  low 4.5648 vs fused 4.5583.
- report-tuning.html is the whole-song report for these tracks (including
  the hybrid candidate): spectrogram maps at 480 columns x 120 log-frequency
  rows, difference mode, and a band-by-time map (8 bands x 39 segments).
  Served at http://127.0.0.1:8765/report-tuning.html.
- Tuning checksums: tuning/checksums.sha256.
