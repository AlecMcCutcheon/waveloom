HYBRID FUSION PROTOTYPES (not final; main result reconstructed.flac is unchanged)
================================================================================

No reference audio is used in any signal path below. The lossless reference was
used only to score results and to compare prototype settings during
development.

FILES:
- audiosr-cfg1.0-fused.flac
  Full AudioSR on reconstructed.flac, mono 48 kHz. Settings: basic model,
  seed 42, 50 DDIM steps, guidance_scale 1.0, chunk 10.24 s, overlap 1.0 s,
  no pre-lowpass, cuda:0. Inference 100.75 s (baseline CFG 3.5 was 157.1 s).
  Peak 0.0 dBFS, 12 isolated clipped samples from the upstream clamp.
- fused-aac-low.flac
  Stereo. AAC (fmt140) below 1000 Hz + fused main at and above 1000 Hz.
  AAC first gain-matched to fused by RMS in 300-3000 Hz: gain 0.8466
  (-1.45 dB). No reference used.
- fused-audiosr-cfg1.0-top.flac
  Stereo. Fused main at and below 16500 Hz + 0.25 * AudioSR CFG1.0 above
  16500 Hz. 16500 Hz is just below the measured fused cutoff (16523 Hz).
  AudioSR is mono and was copied to both channels.
- combined-aac-low-audiosr-cfg1.0-top.flac
  Stereo. Both ideas together: gain-matched AAC below 1000 Hz + fused from
  1000 to 16500 Hz + 0.25 * AudioSR CFG1.0 above 16500 Hz.

SCORES AGAINST THE LOSSLESS REFERENCE (full song, mono-downmix metrics):
Track                                             Gain SNR dB  LSD dB
-----------------------------------------------  -----------  ------
Opus 136k raw (fmt251)                                 17.17   23.37
AAC 128k raw (fmt140)                                  17.93   31.30
Fused main (reconstructed.flac)                        20.06   20.97
AAC low <1k + fused                                    20.48   20.59
AudioSR CFG 3.5 full baseline                           5.24   15.69
AudioSR CFG 1.0 full                                    6.33   11.02
Fused + AudioSR CFG1.0 >16.5k (g=0.25)                20.06    8.28
AAC low + fused + AudioSR CFG1.0 top (g=0.25)         20.47    8.18

Key band values (SNR dB / LSD dB):
Track                 Sub <60    Bass 60-250  Low-mid 250-500  Brill 6-12k  Air >16k
--------------------  ---------  -----------  ---------------  -----------  ------------
Fused main            27.80/5.54  30.34/0.90    27.46/1.07        9.13/5.49   -1.06/35.23
AAC low + fused       36.81/2.24  35.49/0.69    30.70/0.81        9.14/5.49   -1.05/34.50
Combined prototype    36.81/2.24  35.49/0.69    30.70/0.81        9.14/5.49   -3.08/13.39
AudioSR CFG3.5        12.22/7.15  10.70/3.03     9.41/3.09       -8.08/16.30  -29.94/28.47
AudioSR CFG1.0        19.77/6.39  18.02/1.83    15.22/1.92       -2.97/12.42  -11.37/17.98

CFG1.0 AudioSR full output: >16 kHz energy 0.009% (baseline 0.740%),
measured cutoff 20883 Hz (baseline 24000 Hz); reference has 0.001% >16 kHz,
cutoff 16523 Hz.

AUDIOSR SETTINGS GRID (30-second excerpt, fused input, same reference excerpt):
Variant                         SNR dB  LSD dB  Brill SNR  Air SNR  >16k %  Infer s
------------------------------  ------  ------  ---------  -------  ------  -------
baseline CFG 3.5, 50 steps       7.05   12.92      -4.88   -27.30   0.04    15.2
CFG 2.6, 50 steps                7.05   12.04      -4.42   -24.21   0.02    15.1
CFG 2.0, 50 steps                7.05   11.39      -4.27   -22.01   0.01    15.4
CFG 1.0, 50 steps                7.04    9.81      -3.44   -16.12   0.00     9.9
CFG 2.6, 100 steps               7.06   11.71      -4.63   -24.05   0.02    25.3
CFG 3.5, chunk 5.12/0.5 s        7.09   12.61      -3.99   -27.37   0.04    22.6
CFG 3.5, pre-lowpass 16 kHz      6.72   12.53      -4.56   -25.64   0.03    14.9
Fused excerpt (no AudioSR)      24.78   22.28      12.04    -2.39   0.00     -

Notes from research and tests:
- Published AudioSR defaults differ by entry point (CLI/README 50 steps,
  CFG 3.5, 15 s chunk, 2 s overlap; repo app sometimes uses CFG 2.6 and
  5.1 s/0.5 s; library examples up to 200 steps). Lower CFG reduced the harsh
  high-band noise on this song; 100 steps did not help and doubled time.
  The 5.12 s chunk gave slightly better Brilliance SNR but was slower.
- The repo's official inference.py multiband ensemble keeps the input below
  crossover_freq = input_cutoff - 1000 and only uses generated audio above
  that, with a 23 kHz lowpass on the high band. Our 16.5 kHz top blend follows
  the same principle, placed just below the measured fused cutoff.
- The CFG 1.0 test uses seed 42 only. Research notes seed variance matters;
  best-of-N seeds or multi-seed averaging were not tested here.

CAVEATS:
- The blend signal path needs only the input files, codec names, measured
  cutoff levels, and shared-band RMS matching. It does not need the reference.
- However, crossovers (1 kHz, 16.5 kHz) and the 0.25 top-band gain were chosen
  by comparing scores on this one reference song. That is development tuning;
  the rule could overfit and needs tests on other tracks.
- Tests used one seed and one song. Listen with matched volume before judging.
- AudioSR output is mono; the stereo candidates duplicate it only above
  16.5 kHz, so stereo width is preserved below that.

VISUAL REPORT:
- ../report-candidates.html includes all prototype tracks and AudioSR
  settings outputs with players, band/segment charts, and spectrogram maps.
- Served at http://127.0.0.1:8765/report-candidates.html while the local HTTP
  server runs in the experiment directory.
- Rebuild from the experiment directory:
    ../../target/release/audio-reconstruct report --reference reference.flac \
      --out report-candidates.html \
      --title 'Emergence - hybrid fusion prototypes (not final)' \
      --fused 'Fused main=reconstructed.flac' \
      --fused 'AAC low <1k + fused=candidates/fused-aac-low.flac' \
      --fused 'Fused + AudioSR CFG1.0 >16.5k g0.25=candidates/fused-audiosr-cfg1.0-top.flac' \
      --fused 'AAC low + fused + AudioSR CFG1.0 top g0.25=candidates/combined-aac-low-audiosr-cfg1.0-top.flac' \
      --audiosr 'AudioSR CFG3.5 baseline=audiosr/audiosr-from-fused.flac' \
      --audiosr 'AudioSR CFG1.0 full=candidates/audiosr-cfg1.0-fused.flac' \
      copies/Y9CSY2Yu94Q.fmt251.webm copies/Y9CSY2Yu94Q.fmt140.m4a
- Checksums for candidate files and report: candidates/checksums.sha256.

NOTE (updated later): report-candidates.html was rebuilt after the report
overall-LSD fix (overall LSD is now gain-matched like band/segment LSD) and
with higher-resolution whole-song spectrograms plus the band-by-time map.
Overall LSD values in the table above were recorded before that fix; per-band
and per-segment LSD values did not change. See tuning/README.txt and
report-tuning.html for the newer tuned candidates and current scores.
