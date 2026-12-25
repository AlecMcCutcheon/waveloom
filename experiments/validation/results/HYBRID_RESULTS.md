# Hybrid validation on 30 new songs (AAC 128k + Opus 128k)

Profiles are built from dev tracks only and target lineage is excluded. Test tracks are locked and use the dev profile. SR is off. Baselines are the two raw copies, waveform average, spectral-weighted fusion, and the current hybrid base + AAC low blend. Tracks are paired by song; dev is leave-one-song-out, test is dev-profile-only.

## dev split (15 tracks)

| method | n | SNR | EW-LSD ≤20k | EW-LSD ≤16k | cutoff Hz | side SNR | onset SNR | true peak dBFS |
|---|---|---|---|---|---|---|---|---|
| aac_ff_128 | 15 | 20.97 | 1.01 | 0.53 | 17073 | 13.58 | 24.14 | -0.46 |
| opus_128 | 15 | 20.88 | 0.43 | 0.41 | 19552 | 12.68 | 23.95 | -0.01 |
| waveform_avg | 15 | 23.68 | 0.37 | 0.34 | 18558 | 15.73 | 26.58 | -0.31 |
| spectral_weighted | 15 | 23.44 | 0.34 | 0.32 | 19556 | 15.49 | 26.35 | -0.25 |
| hybrid | 15 | 22.85 | 0.41 | 0.39 | 19548 | 15.15 | 26.16 | -0.40 |

Hybrid - spectral: ΔSNR -0.59 dB (95% CI -1.01..-0.15; 3/15 songs improved); ΔEW-LSD +0.07 dB (95% CI +0.05..+0.09; negative is better; 0/15 songs improved).

| band | aac_ff_128 | opus_128 | spectral_weighted | hybrid |
|---|---|---|---|---|
| Sub <60 | 27.01 | 20.93 | 25.39 | 27.01 |
| Bass 60-250 | 29.11 | 26.22 | 30.22 | 29.12 |
| Low-mid 250-500 | 24.33 | 24.63 | 27.30 | 24.34 |
| Mid 500-2k | 21.04 | 23.33 | 24.78 | 23.18 |
| Upper-mid 2k-6k | 14.84 | 17.87 | 18.80 | 19.00 |
| Presence 6k-10k | 9.76 | 13.60 | 13.83 | 13.92 |
| Brilliance 10k-16k | 7.98 | 10.01 | 11.32 | 11.34 |
| Air 16k-20k | 2.06 | -0.12 | 1.01 | 1.02 |
| Air 20k-24k | 0.01 | -1.43 | -1.43 | -1.43 |

## test split (15 tracks)

| method | n | SNR | EW-LSD ≤20k | EW-LSD ≤16k | cutoff Hz | side SNR | onset SNR | true peak dBFS |
|---|---|---|---|---|---|---|---|---|
| aac_ff_128 | 15 | 21.43 | 0.81 | 0.52 | 17138 | 16.10 | 23.40 | -0.26 |
| opus_128 | 15 | 20.90 | 0.47 | 0.46 | 19425 | 15.18 | 23.25 | 0.15 |
| waveform_avg | 15 | 23.95 | 0.36 | 0.34 | 18259 | 18.34 | 25.86 | -0.19 |
| spectral_weighted | 15 | 23.77 | 0.33 | 0.32 | 19423 | 18.12 | 25.75 | -0.17 |
| hybrid | 15 | 23.12 | 0.40 | 0.39 | 19369 | 17.54 | 25.78 | -0.28 |

Hybrid - spectral: ΔSNR -0.65 dB (95% CI -1.03..-0.20; 3/15 songs improved); ΔEW-LSD +0.07 dB (95% CI +0.05..+0.08; negative is better; 0/15 songs improved).

| band | aac_ff_128 | opus_128 | spectral_weighted | hybrid |
|---|---|---|---|---|
| Sub <60 | 25.21 | 20.11 | 24.58 | 25.22 |
| Bass 60-250 | 28.04 | 26.52 | 29.87 | 28.05 |
| Low-mid 250-500 | 24.67 | 24.84 | 27.45 | 24.67 |
| Mid 500-2k | 22.31 | 23.37 | 25.50 | 24.22 |
| Upper-mid 2k-6k | 14.79 | 17.69 | 18.59 | 18.83 |
| Presence 6k-10k | 10.08 | 13.98 | 14.19 | 14.30 |
| Brilliance 10k-16k | 8.72 | 10.64 | 12.00 | 12.05 |
| Air 16k-20k | 2.29 | -0.97 | 0.28 | 0.30 |
| Air 20k-24k | 0.00 | -0.40 | -0.40 | -0.40 |

Profile entries: 285 from dev; selection families: {'aac': 30}; errors: 0.

