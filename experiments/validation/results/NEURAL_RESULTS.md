# Neural restoration and AudioSR separate test (30 s clips, 128 kbps inputs)

Methods are evaluated independently against the lossless excerpt. No method is combined with fusion or enabled by default.

| codec | method | SNR | EW-LSD ≤20k | cutoff Hz | ref cutoff Hz | side SNR | mid SNR | onset SNR | pre-onset dB | TP dBFS |
|---|---|---|---|---|---|---|---|---|---|---|
| aac_128 | audiosr | 11.50 | 0.77 | 22762 | 19301 | 0.00 | 18.88 | 19.98 | -0.18 | -0.18 |
| aac_128 | codec_input | 22.53 | 1.00 | 16746 | 19301 | 13.74 | 23.96 | 24.11 | -0.08 | -1.00 |
| aac_128 | overtone_base | 21.93 | 0.58 | 18703 | 19301 | 13.13 | 23.36 | 23.67 | -0.18 | -0.80 |
| mp3_128 | audiosr | 11.45 | 0.74 | 22492 | 19301 | 0.00 | 18.93 | 21.31 | -0.14 | -0.17 |
| mp3_128 | codec_input | 24.27 | 1.20 | 16137 | 19301 | 16.92 | 25.51 | 27.42 | -0.02 | -1.35 |
| mp3_128 | overtone_base | 23.11 | 0.53 | 18328 | 19301 | 15.35 | 24.43 | 26.40 | -0.09 | -1.15 |
| opus_128 | audiosr | 12.08 | 0.57 | 23711 | 19301 | 0.00 | 19.96 | 21.01 | -0.13 | -0.05 |
| opus_128 | codec_input | 22.01 | 0.39 | 18555 | 19301 | 12.82 | 23.59 | 24.19 | -0.19 | -0.78 |
| opus_128 | overtone_base | 21.87 | 0.41 | 18738 | 19301 | 12.61 | 23.50 | 24.17 | -0.26 | -0.75 |

AudioSR output is mono; its side-channel SNR is very low by construction. Overtone output is stereo. All tracks are dev tracks from the MUSDB CC subset; AudioSR/Overtone training data may overlap MUSDB, so treat these as pipeline checks, not unbiased training-data-independent generalization.

## ViSQOL v3 (audio mode, 48 kHz mono, 30 s clip, gain-matched)

| codec | method | n | ViSQOL MOS mean | min–max | wins vs codec input | mean Δ vs codec input |
|---|---|---|---|---|---|---|
| aac_128 | audiosr | 6 | 3.8825 | 3.3629–4.2628 | 0/6 | -0.5471 |
| aac_128 | codec_input | 6 | 4.4296 | 4.1030–4.5744 | 0/6 | +0.0000 |
| aac_128 | overtone_base | 6 | 4.4082 | 4.1073–4.6000 | 4/6 | -0.0214 |
| mp3_128 | audiosr | 6 | 3.8416 | 3.1071–4.3129 | 0/6 | -0.4541 |
| mp3_128 | codec_input | 6 | 4.2957 | 4.1120–4.4144 | 0/6 | +0.0000 |
| mp3_128 | overtone_base | 6 | 4.4440 | 4.2247–4.5814 | 6/6 | +0.1483 |
| opus_128 | audiosr | 6 | 3.9264 | 3.2601–4.4805 | 0/6 | -0.6324 |
| opus_128 | codec_input | 6 | 4.5588 | 4.1345–4.6983 | 0/6 | +0.0000 |
| opus_128 | overtone_base | 6 | 4.5666 | 4.2017–4.7011 | 3/6 | +0.0078 |

ViSQOL is a perceptual similarity score from mono 48 kHz signals; it cannot show stereo loss directly. All scores use the same 6 dev clips.

## Stereo AudioSR test: separate left/right channels recombined (AAC 128k, 6 clips)

AudioSR is mono. This test runs left and right separately and recombines them into stereo. Same 6 dev clips and reference as the mono test; no fusion.

| method | n | L/R SNR | mid SNR | side SNR | EW-LSD ≤20k | cutoff Hz | onset SNR | true peak dBFS |
|---|---|---|---|---|---|---|---|---|
| codec_input | 6 | 22.53 | 23.96 | 13.74 | 1.00 | 16746 | 24.11 | -1.00 |
| audiosr_mono | 6 | 11.50 | 18.88 | 0.00 | 0.77 | 22762 | 19.98 | -0.18 |
| audiosr_stereo_lr | 6 | 18.49 | 19.55 | 10.64 | 0.73 | 22504 | 20.18 | -1.02 |

Paired stereo − mono AudioSR (n=6): ΔL/R SNR +7.00 dB; Δmid SNR +0.68 dB; Δside SNR +10.64 dB; ΔEW-LSD ≤20k -0.04 dB (negative is better).

ViSQOL on the same 6 stereo AudioSR outputs: 3.8206 MOS, compared with 3.8825 for mono AudioSR and 4.4296 for the AAC 128k codec input. The stereo split restores stereo (side SNR 10.64 dB vs 0 dB; L/R SNR +7.00 dB) at a small mid-SNR gain (+0.68 dB), but it adds no perceptual gain and remains far below the codec input (Δ -0.61 MOS vs input).

Conclusion: Overtone is small and inconsistent: its ViSQOL gain is +0.148 on MP3 (6/6 clips), -0.021 on AAC, and +0.008 on Opus, while waveform SNR falls in every case. AudioSR is below the input on ViSQOL for all 18 clips (0/6 per codec), drops mid SNR and onset SNR, and in mono mode removes stereo. Neither neural method is enabled or combined with fusion. The stereo split fixes AudioSR's mono collapse, but AudioSR still degrades fidelity and is not recommended.

