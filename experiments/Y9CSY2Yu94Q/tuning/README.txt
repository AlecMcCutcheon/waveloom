PROFILE HYBRID RULE (latest; old tuned candidates kept below for comparison)
==============================================================================

No reference audio is used in any signal path. The lossless reference is used
only to score results and to choose settings during development.

LATEST RULE TESTED ON BOTH SONGS (scripts/profile_fuse.py):
1. Hybrid base: waveform-avg below 6000 Hz (profiles show it wins SNR and
   equal/lower LSD through Upper-mid 2-6 kHz) and spectral-weighted main
   above 6000 Hz (better Presence/Brilliance/Air LSD and keeps cutoff
   16523 Hz). Zero-phase 4200-7800 Hz transition.
2. Low band: profile-selected AAC (fmt140) gain-matched to the hybrid base
   by 2-10 kHz RMS (-1.374 dB), blended below a smooth 500-1500 Hz
   zero-phase 4097-tap FIR.
3. Top air: SR top fill is OFF by default (--sr-policy off). On this song
   gains 0.03-0.15 kept SNR at 20.61 dB but ViSQOL fell at every gain (4.5661
   no fill -> 4.5635/4.5578/4.5425/4.4844); --sr-policy gate or --force-sr
   only remain as opt-in tests.

OLD TUNED RULE (superseded; kept for comparison):
1. Low band: AAC (fmt140) gain-matched to fused (-1.36 dB), smooth 500-1200
   Hz crossover (hard 800 Hz alt); fused main in the middle up to 16523 Hz.
2. Top air: add AudioSR CFG 0.5 above 17000 Hz, gain 0.15 (old) or 0.10.
   - AudioSR full-song run: basic model, seed 42, 50 DDIM steps,
     guidance_scale 0.5, chunk 10.24 s, overlap 1.0 s, no pre-lowpass, cuda:0.
     Output is mono; duplicated to stereo only for the top band.
     Inference 155.8 s. Peak 0.0 dBFS, 14 isolated clipped samples.
   - AudioSR is NOT used below its cutoff. It replaces no real content.

FILES (48 kHz):
- fused-profile-hybrid.flac/.json/.log (latest improved rule)
  Stereo. Hybrid base: waveform-avg below 6000 Hz + spectral-weighted main
  above 6000 Hz; AAC low smooth 500-1500 Hz. SR off by default. No reference.
- fused-smooth-aac-low.flac
  Stereo. Old: AAC low (smooth 500-1200 Hz) + fused main. No AudioSR.
- fused-hard800-aac-low.flac
  Stereo. Alternative: AAC hard below 800 Hz + fused main.
- fused-smooth-aac-low-asr-cfg0.5-top-g0.10.flac
  Stereo. Tuned low blend + 0.10 * AudioSR CFG0.5 above 17 kHz.
- fused-smooth-aac-low-asr-cfg0.5-top-g0.15.flac
  Stereo. Old: tuned low blend + 0.15 * AudioSR CFG0.5 above 17 kHz
  (superseded; SR top fill is now off by default).
- audiosr-cfg0.5-fused.flac
  Mono. Full AudioSR CFG 0.5 output on reconstructed.flac.

SCORES AGAINST THE LOSSLESS REFERENCE (full song, mono downmix):
All SNR and LSD values below are gain-matched. Report scores now use
gain-matched overall LSD too; older logs/reports did not, so old overall LSD
values differ slightly. Per-band and per-segment LSD were already matched.

Track                                          Gain SNR dB  LSD dB
---------------------------------------------  -----------  ------
Opus 136k raw (fmt251)                              17.17   23.39
AAC 128k raw (fmt140)                               17.93   31.32
Fused main (spectral-weighted)                      20.06   20.41
Alt low: AAC <0.8k + fused                          20.50   20.06
Tuned low: AAC smooth 0.5-1.2k + fused              20.53   20.25
Tuned low + AudioSR CFG0.5 top g0.10                20.53    7.68
Tuned low + AudioSR CFG0.5 top g0.15 (old)          20.53    7.50
Profile hybrid: hybrid base + AAC low, SR off        20.61   20.25
AudioSR CFG0.5 full (mono)                           6.53   11.67
AudioSR CFG1.0 full (mono)                           6.33   12.09
AudioSR CFG3.5 baseline (mono)                       5.24   17.38

Key bands, SNR dB / LSD dB:
Track                  Sub <60      Bass 60-250  Low-mid 250-500  Mid 500-2k   Brill 10-16k  Air >16k
---------------------  -----------  -----------  ---------------  -----------  ------------  ------------
Fused main             27.80/5.54   30.34/0.90    27.46/1.07       21.95/1.78    9.13/5.49    -1.06/35.23
Alt low hard 800       37.00/2.24   35.67/0.69    30.78/0.81       22.11/1.74    9.17/5.49    -1.01/34.54
Tuned low smooth       37.00/2.24   35.67/0.69    30.78/0.81       22.24/1.71    9.17/5.49    -1.01/34.91
Tuned + SR top g0.10   37.00/2.24   35.67/0.69    30.78/0.81       22.24/1.71    9.17/5.49    -1.11/12.28
Tuned + SR top g0.15   37.00/2.24   35.67/0.69    30.78/0.81       22.24/1.71    9.17/5.49    -1.24/11.88
Profile hybrid         37.0/2.2     35.6/0.7      30.8/0.8        22.4/1.7     9.2/5.5     -1.0/34.9

Segment and band-time results (39 ten-second segments, 8 x 39 = 312 cells):
- Profile hybrid beats fused main on SNR in 39/39 segments and LSD in 33/39
  segments; SNR 20.61 dB (+0.55 vs fused, +0.08 vs old tuned low 20.53) and
  LSD 20.25 dB. Mid SNR 22.4 dB, Upper-mid 14.7 dB, Brilliance/Air unchanged
  (cutoff 16523 Hz preserved). ViSQOL 4.5661 (old tuned low 4.5648, fused
  4.5583).
- Tuned low beats fused main on SNR in 39 of 39 segments and on LSD in
  34 of 39 segments. Its band-time SNR cells: 176 better, 6 worse.
- Alt low hard 800 beats fused on SNR 39/39 and LSD 39/39; cells 182 better,
  7 worse. It trades a little Mid accuracy for slightly lower Air residue.
- Tuned + AudioSR top g0.15 beats fused on SNR 39/39 and LSD 39/39; cells
  161 better, 35 worse. The worse cells are almost all Air >16k, where the
  added top fill lowers Air SNR from -1.01 to -1.24 dB while lowering Air LSD
  from 34.91 to 11.88 dB. Mid/high bands are unchanged.

WHAT THE EXPERIMENTS SHOWED:
- Low-band codec awareness is real: AAC raw beats fused in Sub (36.48 vs
  27.80 dB), Bass (35.21 vs 30.34) and Low-mid (30.60 vs 27.46). Opus is weak
  there, and the two low-bitrate Opus copies are worse than fused in every
  band. Replacing only the low band with level-matched AAC raises overall SNR
  by about 0.5 dB and wins every 10-second segment.
- Level matching is required. Unmatched AAC low blend dropped overall SNR to
  18.4-18.9 dB. Matching in 2000-10000 Hz gave the best result; 300-3000 Hz
  and 1000-8000 Hz were within 0.01-0.02 dB. The optimum low crossover is
  broad: hard cutoffs 700-950 Hz all score about 20.48-20.50 dB; smooth
  500-1200/500-1400 gives 20.53 dB. Cutoffs at or above 1.2 kHz start to
  lose Mid SNR.
- Hybrid base from the profiles: waveform-avg beats spectral-weighted through
  Upper-mid 2-6 kHz, while spectral-weighted wins Presence/Brilliance/Air and
  keeps cutoff. Using waveform-avg below 6000 Hz and spectral-weighted above,
  then AAC low smooth 500-1500 Hz, gives 20.61/20.25 dB and ViSQOL 4.5661.
- SR top fill is now off by default: gains 0.03/0.05/0.08/0.15 on the hybrid
  candidate keep SNR at 20.61 dB and lower Air LSD 34.91 -> 16.03/14.11/
  12.74/11.88 dB, but Air SNR falls from -1.02 to -1.02/-1.04/-1.08/-1.23 dB
  and ViSQOL drops at every gain: 4.5661 -> 4.5635/4.5578/4.5425/4.4844.
  Keep SR as an opt-in test (--sr-policy gate or --force-sr).
- AudioSR settings: CFG 0.5 is cleaner than CFG 1.0 on this song, but slower
  (155.8 s vs 100.8 s; CFG 1.0 skips the unconditional pass). Full AudioSR
  CFG 0.5 scores SNR 6.53 / LSD 11.67 with >16 kHz energy 0.002% and cutoff
  18727 Hz; CFG 1.0 scores 6.33 / 12.09, 0.009%, 20883 Hz; CFG 3.5 scores
  5.24 / 17.38, 0.740%, 24000 Hz. On a 30 s excerpt, CFG 0.5 had better
  Brilliance SNR (-1.13 vs -2.59 dB) and Air SNR (-10.24 vs -15.11 dB) than
  CFG 1.0. A different seed (7 vs 42 at CFG 1.0) was slightly worse on that
  excerpt, so seed variance matters; only one seed was tested full-song.
- AudioSR does not recover real missing detail. On the 30 s excerpt (285-315
  s, strong 10-16 kHz content), lowpassing fused at 10 kHz removed the band.
  AudioSR CFG 1.0 filled 10-16 kHz with plausible energy (LSD 9.68 dB) but
  negative waveform accuracy (Brilliance SNR -2.73 dB, vs 8.69 dB for the
  intact fused excerpt). CFG 3.5 was much worse (-13.91 dB, >16 kHz 4.53%).
  Therefore SR is used only as a quiet air filler above the measured cutoff.
- Cutoff and gain for top fill: cutoffs from measured 16523 Hz + 500 Hz
  (17000 Hz) to 19000 Hz differ little; below 16.5 kHz SR starts to replace
  real Brilliance content and hurts it (e.g., >14 kHz g0.25 lowered Brilliance
  SNR from 9.14 to 8.35 dB). Above 17 kHz, SNR stays flat at 20.53 dB for all
  tested gains because Air energy is tiny; LSD is lowest near gain 0.15
  (7.50 dB). Air SNR gets worse above about 0.15 (g0.10 -1.11, g0.15 -1.24,
  g0.20 -1.40, g0.30 -1.84), so keep the gain small.
- Quiet gating of the SR top band (by fused 10-16 kHz energy) gave no metric
  improvement. Cutting SR above 20-22 kHz made LSD much worse without helping
  SNR. Neither is in the latest rule (SR top fill is off by default).
- Overall LSD caution: silent Air bins dominate the average log error. The
  huge LSD drop from AudioSR top fill (20.25 to 7.50 dB) mostly reflects
  non-zero bins above 17 kHz, while overall SNR stays at 20.53 dB. Use the
  band table and SNR, then judge the air by ear at matched volume.

CAVEATS:
- The low-band picker is held out per song, but the hybrid split, 500-1500 Hz
  crossover and SR-off choice were tuned and validated on both songs with
  reference metrics. The signal path uses only input files, profile priors,
  measured cutoff/RMS and fixed settings. Two songs are not proof of general
  quality; test more songs.
- I cannot listen to audio. Match volume before judging, especially because
  the candidates were saved at peak 0.97 and differ slightly in RMS.

WHOLE-SONG REPORT:
- ../report-tuning.html includes all tuning tracks and baselines plus
  tuning/fused-profile-hybrid.flac, with whole-song spectrogram maps at 480
  time columns (0.80 s each) x 120 log-frequency rows (30 Hz-20 kHz),
  difference mode, and a band-by-time map (8 bands x 39 ten-second segments,
  absolute or delta vs fused).
- Served at http://127.0.0.1:8765/report-tuning.html while the HTTP server
  runs in the experiment directory.
- Rebuild from the experiment directory:
    ../../target/release/audio-reconstruct report --reference reference.flac \
      --out report-tuning.html \
      --title 'Emergence - tuned band-aware hybrid (whole-song report)' \
      --fused 'Fused main (spectral-weighted)=reconstructed.flac' \
      --fused 'Tuned low: AAC <0.5-1.2k + fused=tuning/fused-smooth-aac-low.flac' \
      --fused 'Alt low: AAC <0.8k + fused=tuning/fused-hard800-aac-low.flac' \
      --fused 'Tuned + AudioSR CFG0.5 top g0.10=tuning/fused-smooth-aac-low-asr-cfg0.5-top-g0.10.flac' \
      --fused 'Tuned + AudioSR CFG0.5 top g0.15 (old)=tuning/fused-smooth-aac-low-asr-cfg0.5-top-g0.15.flac' \
      --fused 'Profile hybrid: hybrid base + AAC low (SR off)=tuning/fused-profile-hybrid.flac' \
      --audiosr 'AudioSR CFG0.5 on fused (mono)=tuning/audiosr-cfg0.5-fused.flac' \
      --audiosr 'AudioSR CFG1.0 on fused (mono)=candidates/audiosr-cfg1.0-fused.flac' \
      --audiosr 'AudioSR CFG3.5 baseline on fused=audiosr/audiosr-from-fused.flac' \
      copies/Y9CSY2Yu94Q.fmt251.webm copies/Y9CSY2Yu94Q.fmt140.m4a \
      copies/Y9CSY2Yu94Q.fmt250.webm copies/Y9CSY2Yu94Q.fmt249.webm
- Checksums for tuning files and report: tuning/checksums.sha256.
