YouTube Music test: 9f0iRfOBb6A ("Solo Dolo (Nightmare)" - Kid Cudi)
Reference-tested with /var<local-downloads>/Kid Cudi - Solo Dolo (Nightmare).flac
==============================================================================================

Source link:
https://music.youtube.com/watch?v=9f0iRfOBb6A&list=OLAK5uy_m7hP3M7qj_uCp44DIGHI2Kt5WHottxJ9k

RAW COPIES (saved unmodified in copies/; manifest.json copied too):
- 9f0iRfOBb6A.fmt251.webm  Opus ~146 kbps (48 kHz)
- 9f0iRfOBb6A.fmt140.m4a   AAC LC ~130 kbps (44.1 kHz)
- 9f0iRfOBb6A.fmt250.webm  Opus ~75 kbps
- 9f0iRfOBb6A.fmt249.webm  Opus ~57 kbps
- 9f0iRfOBb6A.fmt139.m4a   HE-AAC ~49 kbps (44.1 kHz, SBR delay ~22 ms)
reference.flac is a symlink to your Downloads FLAC (44.1 kHz stereo, 266.31 s,
cutoff 19781 Hz, >16 kHz energy 0.01%; it has a cover stream, decoder uses audio).

MEASUREMENTS AGAINST THE LOSSLESS REFERENCE (full song, gain-matched, mono downmix):
Track                              Raw SNR  Gain SNR  LSD     Cutoff Hz  >16k %
---------------------------------  -------  --------  ------  ---------  -------
fmt251 Opus 146k (raw)               21.94     22.09   21.56     19969    0.01
fmt140 AAC 128k (raw)                25.38     25.56   34.07     15750    0.00
fmt250 Opus 75k (raw)                 --       16.61   22.89     19969    0.01
fmt249 Opus 57k (raw)                 --       14.87   23.13     20016    0.01
fmt139 HE-AAC 49k (raw)               --       16.22   28.33     16219    0.00
Fused main: top 2 spectral-weighted  19.72     26.04   19.87     19969    0.01
Profile rule: AAC low + fused         --       27.40   19.79     19969    0.01
Profile hybrid: hybrid base + AAC low --       27.54   19.77     19969    0.01
AudioSR CFG0.5 full on fused (mono)   --        9.72    9.70     19922    0.00
AudioSR CFG1.0 full on fused (mono)   --        9.68    9.33     21117    0.01

Main result:
- reconstructed.flac / reconstructed.wav: spectral-weighted fusion of fmt251
  (Opus 146k) + fmt140 (AAC 128k), 48 kHz stereo. Peak +0.76 dBFS was scaled
  -0.93 dB to avoid clipping. Fused beats the best single copy (AAC 128k) by
  +0.48 dB gain SNR, and lowers LSD by 1.69 dB vs Opus 146k. It wins LSD in
  27/27 ten-second segments vs AAC 128k and SNR in 22/27.
- Band shape repeats the Emergence pattern: AAC 128k wins Sub (39.7 dB),
  Bass (37.4), Low-mid (34.8) vs fused (29.2 / 31.8 / 32.1), while fused
  wins Mid (29.5 vs 28.7), Upper-mid, Presence and Brilliance (12.6 vs 10.2).
  HE-AAC 139 is worse than fused in every band (SNR 16.22 overall).

OLD PROFILE-DRIVEN HELD-OUT FUSION (kept for comparison; no reference in path):
Profiles from other songs/samples only were used to choose the low source.
With Solo Dolo entries excluded, the lookup scored AAC LC 24.36 dB vs Opus
20.62 dB in the three low bands; HE-AAC had no training profile. It selected
fmt140 AAC LC 128k (the family's highest bitrate), aligned at 0 samples,
gain-matched 2-10 kHz by -0.779 dB, and blended AAC below a smooth
500-1200 Hz zero-phase FIR crossover (4097 taps) with fused above it.
- tuning/fused-profile-low.flac: SNR 27.40 dB (+1.36 vs fused), LSD 19.79
  (-0.08 vs fused). Beats fused on SNR in 26/27 and LSD in 26/27 segments;
  beats raw AAC 128k on SNR in 26/27 and LSD in 27/27 segments; beats raw
  Opus 146k in 27/27 on both. Band-time SNR cells vs fused: 190 better,
  21 worse, 5 tied (216 cells). Bands (SNR/LSD): Sub 39.4/1.1, Bass 37.4/0.8,
  Low-mid 34.8/0.9, Mid 30.3/1.9, Upper-mid 18.6/2.9, Presence 15.2/3.6,
  Brilliance 12.6/4.5, Air 0.4/34.0. Low bands now match raw AAC; Mid also
  improves slightly (+0.8 dB) because the crossover ends at 1200 Hz.
- tuning/fused-profile-hybrid.flac (latest improved rule): hybrid base uses
  reconstructed-waveform-avg.flac below 6000 Hz and reconstructed.flac above
  6000 Hz (zero-phase 4200-7800 Hz transition); AAC 128k gain-matched -0.841
  dB and blended below smooth 500-1500 Hz. SNR 27.54 / LSD 19.77 (+1.50 /
  -0.10 vs fused; +0.14 dB SNR over the previous profile low). Wins SNR
  26/27 and LSD 27/27 segments vs fused; 39/39 band-time cells improve.
  Bands (SNR/LSD): Sub 39.6/1.1, Bass 37.4/0.8, Low-mid 34.8/0.9, Mid
  30.6/1.9, Upper-mid 18.9/2.9, Presence 15.2/3.6, Brilliance 12.6/4.5, Air
  0.4/34.0. Cutoff 19969 Hz preserved. ViSQOL 4.5819 (old profile low
  4.5826, fused 4.5809; all within 0.001 noise).
- tuning/fused-holdout-hard800.flac: AAC hard <800 Hz: SNR 27.26 / LSD 19.79.
- tuning/fused-holdout-heaac-low.flac: forced HE-AAC low (aligned -1047
  samples, gain -0.441 dB): SNR 23.31 / LSD 19.90; loses to fused in 27/27
  segments on SNR. Confirms not choosing the unprofiled family.
- SR policy: blind cutoffs are base 19969 Hz, AudioSR CFG0.5 19922 Hz,
  AudioSR CFG1.0 21117 Hz. SR top fill is OFF by default now because it
  never raised SNR and ViSQOL fell at every tested gain on Emergence (see
  ../profiles/README.txt); this song's cutoff already reaches 20 kHz too.
  The old gate and --force-sr remain opt-in controls. Forced controls above
  base cutoff+500 = 20469 Hz:
    * forced SR CFG0.5 top g0.15: SNR 27.40 / LSD 7.50;
    * forced SR CFG1.0 top g0.15: SNR 27.39 / LSD 7.28.
  Both leave SNR essentially unchanged and Air SNR 0.44 -> 0.43 dB while
  Air LSD falls 33.99 -> 11.60 dB. The huge overall LSD drop is quiet Air
  bins being filled, not recovered detail; hence the gate skips it.

AUDIOSR (server http://127.0.0.1:8766, basic model, seed 42, 50 steps,
chunk 10.24 s, overlap 1.0 s, cuda:0; output 48 kHz mono):
- audiosr/audiosr-cfg05-fused.wav: CFG 0.5, inference 107.2 s, RMS -11.88 dBFS
  (actual), 21 clipped samples, cutoff 19922 Hz, >16k 0.003%.
- audiosr/audiosr-cfg10-fused.wav: CFG 1.0, inference 71.0 s, RMS -11.96 dBFS,
  20 clipped samples, cutoff 21117 Hz, >16k 0.011%.
- Full SR profiles (SNR/LSD by band): low bands keep 25-27 dB SNR (phase
  differs, so overall waveform SNR is only 9.7), but Brilliance SNR is 0.7 /
  -0.3 dB and Air -1.2 / -3.6 dB; low/mid LSD is the same or worse than fused.
  SR top fill is off by default (ViSQOL fell at every tested gain); keep it
  only as an opt-in test.

GOOGLE VISQOL v3 SCORES (30 s windows at 60 s and 150 s, 48 kHz mono,
gain-matched; mean MOS-LQO, ceiling ~4.73 for identical audio):
Track                              ViSQOL
---------------------------------  ------
fmt251 Opus 146k raw               4.5824
fmt140 AAC 128k raw                4.2379
fmt250 Opus 75k raw                4.0789
fmt249 Opus 57k raw                4.0888
fmt139 HE-AAC 49k raw              3.8715
Fused main                         4.5809
Profile rule low                   4.5826
Profile hybrid (SR off)            4.5819
Forced SR CFG0.5 top               4.5858
Forced SR CFG1.0 top               4.5841
HE-AAC low alt                     4.5844
AAC hard800 alt                    4.5826
AudioSR CFG0.5 full                4.1168
AudioSR CFG1.0 full                4.3383
Differences among the good fused candidates are tiny (<=0.005 MOS).
ViSQOL does not track the low-band waveform gain that SNR/LSD show; on
Emergence it rejected SR top fill at every gain (hybrid 4.5661 low vs 4.5635
at g0.03, 4.4844 at g0.15), so SR is off by default.

FILES:
- reconstructed.flac / reconstructed.wav, result-spectral-weighted.txt
- reconstructed-waveform-avg.flac / .wav / .txt (low/mid hybrid base; built
  from fmt251 + fmt140 with no reference input)
- analyze.txt, reference-analyze.txt
- copies/ (5 streams + manifest.json), reference.flac symlink
- report.html (8 tracks: copies, fused, two AudioSR outputs)
- report-tuning.html (14 tracks: all copies, fused, 6 fusion candidates,
  two AudioSR outputs); report-initial.html (first baseline check)
- audiosr/ (two WAVs, JSON metadata, analyze-sr.txt)
- tuning/ (6 candidate FLAC/JSON/log sets + checksums)
- checksums.sha256, tuning/checksums.sha256
- Whole-song reports at http://127.0.0.1:8767/9f0iRfOBb6A/report-tuning.html
  and .../report.html (server rooted at experiments/, port 8767).
- Cross-song profiles and ViSQOL table:
  http://127.0.0.1:8767/profiles/report-profiles.html

REBUILD:
  ../../target/release/audio-reconstruct report --reference reference.flac \
    --out report-tuning.html \
    --title 'Kid Cudi - Solo Dolo (Nightmare) - copies, fusion and AudioSR' \
    --fused 'Fused main (spectral-weighted)=reconstructed.flac' \
    --fused 'Profile rule: AAC low + fused (SR skipped)=tuning/fused-profile-low.flac' \
    --fused 'Profile hybrid: hybrid base + AAC low (SR off)=tuning/fused-profile-hybrid.flac' \
    --fused 'Alt low: AAC hard 800 Hz=tuning/fused-holdout-hard800.flac' \
    --fused 'Alt low: HE-AAC 139 (profile unknown)=tuning/fused-holdout-heaac-low.flac' \
    --fused 'Forced SR CFG0.5 top g0.15 (gate failed)=tuning/fused-holdout-rule-sr0.5-forced.flac' \
    --fused 'Forced SR CFG1.0 top g0.15 (gate failed)=tuning/fused-holdout-rule-sr1.0-forced.flac' \
    --audiosr 'AudioSR CFG0.5 on fused (mono)=audiosr/audiosr-cfg05-fused.wav' \
    --audiosr 'AudioSR CFG1.0 on fused (mono)=audiosr/audiosr-cfg10-fused.wav' \
    copies/*.webm copies/*.m4a
  Profile hybrid candidate (no reference input; SR off by default):
    .venv/bin/python scripts/profile_fuse.py \
      --profiles experiments/profiles/profiles.json --target-song 9f0iRfOBb6A \
      --fused experiments/9f0iRfOBb6A/reconstructed.flac \
      --base-low experiments/9f0iRfOBb6A/reconstructed-waveform-avg.flac \
      --base-split-hz 6000 --xlow-hz 500 --xhigh-hz 1500 \
      --copy experiments/9f0iRfOBb6A/copies/9f0iRfOBb6A.fmt251.webm \
      --copy ...fmt140.m4a ...fmt250.webm ...fmt249.webm ...fmt139.m4a \
      --sr experiments/9f0iRfOBb6A/audiosr/audiosr-cfg05-fused.wav --sr-cfg 0.5 \
      --out experiments/9f0iRfOBb6A/tuning/fused-profile-hybrid.flac
  Or end to end (picks top two profile families and builds both bases):
    .venv/bin/python scripts/profile_pipeline.py \
      --profiles experiments/profiles/profiles.json --target-song 9f0iRfOBb6A \
      --out-dir /tmp/solo-pipeline \
      --sr experiments/9f0iRfOBb6A/audiosr/audiosr-cfg05-fused.wav --sr-cfg 0.5 \
      experiments/9f0iRfOBb6A/copies/*.webm experiments/9f0iRfOBb6A/copies/*.m4a

CAVEATS:
- One song, one AudioSR seed, 30 s ViSQOL windows. The low-band lookup is
  held out for Solo Dolo; the hybrid split/crossover and SR-off choice used
  measurements from both songs, so this is validation on two songs, not an
  untouched holdout. No reference is used in the signal path.
- I cannot listen to audio. Match volume before judging; candidate RMS is
  -13.75 dBFS vs fused -13.87, raw copies -12.9.
