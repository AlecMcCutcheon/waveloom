Codec profiles for audio-reconstruct (Rust pipeline)
====================================================

Generated: 2026-12-25T00:25:05Z
Active profile: experiments/profiles/profiles.json (600 entries, 36 tracks)
Entries sha256: 94229c6a7560231a839be6247586ed018d9db48f306da3657bdf79a237485376
Sources: controlled 30-track validation matrix + real platform copies (6 valid songs; bad references excluded).
AudioSR is removed from profiles and the active pipeline.

Selection rule (Rust `profile-reconstruct` / `real-study`):
  Pick the available family with the highest matched-128 low-band SNR (Sub/Bass/Low-mid).
  Then pick a different available family with the lowest matched-128 EW-LSD <=20k (tone error).
  Take the highest-bitrate copy from each selected family and fuse with spectral-weighted.
  Cutoff is reported as a bandwidth check only, not as a sound-quality ranking.

Matched-128 family profiles (controlled, all encoders mixed within family):
  mp3     n=30 low-band SNR= 30.52 dB EW-LSD<=20k= 1.01 dB cutoff= 16373 Hz
  aac     n=60 low-band SNR= 30.20 dB EW-LSD<=20k= 1.06 dB cutoff= 16297 Hz
  vorbis  n=30 low-band SNR= 27.04 dB EW-LSD<=20k= 0.63 dB cutoff= 18492 Hz
  opus    n=30 low-band SNR= 23.88 dB EW-LSD<=20k= 0.45 dB cutoff= 19488 Hz

Encoder profiles at matched 128k (AAC ffmpeg and FDK kept separate):
  aac|ffmpeg_aac       n=30 low-band SNR= 26.39 dB EW-LSD<=20k= 0.91 dB cutoff= 17105 Hz
  aac|libfdk_aac       n=30 low-band SNR= 34.01 dB EW-LSD<=20k= 1.22 dB cutoff= 15489 Hz
  mp3|libmp3lame       n=30 low-band SNR= 30.52 dB EW-LSD<=20k= 1.01 dB cutoff= 16373 Hz
  opus|libopus         n=30 low-band SNR= 23.88 dB EW-LSD<=20k= 0.45 dB cutoff= 19488 Hz
  vorbis|libvorbis     n=30 low-band SNR= 27.04 dB EW-LSD<=20k= 0.63 dB cutoff= 18492 Hz

Real platform copy profiles (6 valid songs):
  aac     n=12 low-band SNR= 28.00 dB EW-LSD<=20k= 3.23 dB cutoff= 15998 Hz
  opus    n=18 low-band SNR= 19.85 dB EW-LSD<=20k= 1.27 dB cutoff= 19397 Hz

Full report: experiments/validation/VALIDATION_REPORT.md and report.html
