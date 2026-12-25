# Architecture and test review (R4)

Reviewer: R4, architecture and test reviewer  
Scope: `Cargo.toml`, `src/` (10,830 lines), command behavior and test coverage  
Branch: `review/architecture`  
Date: 2026-12-25

## Summary

The current crate is a single 10,830-line binary with one `main.rs` that privately declares every module. It mixes the production blending path with data collection, reporting, blind-listening pages, synthetic generation and research selectors. The production path is small. Most code is research tooling.

The baseline is healthy but lightly tested:

- `cargo test --offline` passes **5/5** tests in 5.37 s.
- `cargo check --offline` emits **10 warnings** (unused metrics variables, unused fields, unused helpers).
- There is no library target, no integration/CLI test suite, no CI workflow and no tests for audio I/O, alignment end to end, config parsing or clipping.

Recommended first refactor: keep one package, add `src/lib.rs` for shared core code, and create two binaries:

1. `audio-reconstruct` — small production tool: `average`, `blend --config FILE`, and optionally `analyze`.
2. `audio-lab` — all research, ingestion, report, listening and selector commands.

A workspace split into `crates/audio-core`, `crates/audio-reconstruct` and `crates/audio-lab` is the cleaner long-term shape, but it is a larger file move and can follow after the library boundary and tests exist.

## Current layout

| Module | Lines | Role | Proposed owner |
|---|---:|---|---|
| `audio.rs` | 239 | `Audio`, ffmpeg/ffprobe decode, WAV/FLAC write | `audio-core` |
| `dsp.rs` | 834 | Lag search, alignment, basic/band/segment metrics, spectrogram | split in `audio-core`: alignment + metrics + STFT helpers |
| `metrics.rs` | 388 | Full reference evaluation, reference-leak check | `audio-core` |
| `fuse.rs` | 455 | Five fusion methods, weighted fusion, all in one STFT loop | `audio-core` |
| `main.rs` | 599 | Usage text, `analyze`, `reconstruct`, `report` parsing, dispatch | split: product CLI + lab CLI |
| `study.rs` | 859 | Real-song and mix studies | `audio-lab` |
| `refblend.rs` | 2481 | Reference-free candidate selection study | `audio-lab` |
| `profiles.rs` | 733 | Profile building, `profile-reconstruct` | `audio-lab` (selection is research for now) |
| `full_report.rs` | 713 | Markdown/HTML report generation | `audio-lab` |
| `listening.rs` | 648 | Synthetic and real blind-listening pages | `audio-lab` |
| `null_test.rs` | 742 | Residual files, spectrograms and null-test page | `audio-lab` |
| `ingest.rs` | 583 | yt-dlp download, SHA-256, probes, manifest | `audio-lab` |
| `synthetic.rs` | 192 | Synthetic sample generation | `audio-lab` |
| `report.rs` | 428 | Reference report page from `webui/report_template.html` | `audio-lab` (template moves with it) |

The production path needs only `audio.rs`, the alignment part of `dsp.rs`, `fuse.rs`, new config/pipeline code and a small CLI. The rest is research or data tooling.

## Problems found

### A1 — No library boundary; all modules are private to `main.rs`

`src/main.rs:1-13` declares every module with private `mod` statements. Nothing outside the binary can reuse alignment, fusion or metrics; tests can only be unit tests inside each module. `Cargo.toml:1-14` defines no `[lib]` or extra `[[bin]]` targets.

**Effect:** the production path cannot be tested as a library or reused by a separate product binary. Every binary must include all 10.8k lines of source and all dependencies.

**Fix:** add `src/lib.rs` and split binaries as described below.

### A2 — The blend pipeline is duplicated in `profiles.rs`

`main.rs:263-326` (`reconstruct_cmd`) decodes inputs, calls `align_sources`, prints lag, fuses, applies a peak guard when peak > 0.99, writes WAV and optionally FLAC.

`profiles.rs:699-715` (`run_profile_reconstruct`) repeats decode → `align_sources` → `fuse_sources` → `write_wav_f32` → `encode_flac`, but:

- has no clipping/peak guard;
- does not print or record the alignment lags;
- uses its own selection and method parsing;
- writes two JSON manifests with the same document (`profiles.rs:724-728`).

**Effect:** product behavior depends on which command is used. A band-aware or config-aware blend would have to be implemented twice.

**Fix:** one `audio-core` pipeline function, for example:

```rust
pub struct BlendRequest { pub inputs: Vec<PathBuf>, pub config: BlendConfig, pub out: PathBuf, pub flac: bool, pub seconds: Option<f64> }
pub struct BlendResult { pub output: Audio, pub lags: Vec<i64>, pub peak_scale: Option<f64> }
pub fn run_blend(req: &BlendRequest) -> Result<BlendResult, AudioError>;
```

`reconstruct` and `profile-reconstruct` both call it.

### A3 — CLI parsers are hand-written per command and inconsistent

Parsing is reimplemented in `main.rs:203-261` (`reconstruct`), `main.rs:434-522` (`report`), `main.rs:537-566` (`analyze`), plus `ingest.rs:173-240`, `study.rs:259-290`, `profiles.rs:651-685`, `refblend.rs:2044-2120`, `listening.rs:135-165` and `null_test.rs:470-500`.

Observed inconsistencies:

- `reconstruct` and `report` accept both `--flag value` and `--flag=value`; most research parsers accept only one form.
- `--help` inside `parse_reconstruct` and `parse_report` calls `std::process::exit(0)` (`main.rs:211-214`, `main.rs:444-447`). Parsers cannot be unit-tested, and help handling is not a return value.
- `analyze` treats a missing `--seconds` value as `""` and reports `invalid --seconds value ''` (`main.rs:539-555`).
- Unknown flags are checked after positional collection in some commands, so a path that starts with `-` cannot be passed without a `--` separator.
- Error text and exit behavior are spread across `main.rs`, `ingest.rs` and other modules.

**Fix:** small shared argument helper (or one small dependency already in the lockfile if acceptable) with `parse_args` returning structs; move help/exit decisions to `main`. Keep zero new dependencies if desired: a 100-line `cli.rs` is enough.

### A4 — Product fusion has global weights only; no band/source config

`fuse.rs` supports five methods and global source weights (`fuse_sources_weighted`, `fuse_refs_weighted`, `fuse.rs:39-69`), but:

- `Method` is a closed enum (`fuse.rs:8-36`); no config file is read anywhere;
- `reconstruct` always passes uniform weights (`fuse_sources`);
- no band masks, per-band weights, smooth crossovers or source roles exist;
- `method` selection and input order live only on the command line;
- there is no serialized preset for the frozen rule blend.

The raw-AAC-low hypothesis needs per-band weights. The current code cannot express it without new code.

**Fix:** add `config.rs` and a `band-spectral-weighted` method in `audio-core` (schema below). Keep `Method` for the existing five methods so current commands remain stable.

### A5 — Source gain policy is implicit

`main.rs` decodes copies and calls `fuse_sources` with no global level matching. Spectral methods mix magnitude and phase directly; `WaveformAvg` adds sample values. Raw copies in the six-song set have different RMS levels (for example the rule log shows about 1.5 dB between blend and inputs), and model outputs differed more.

**Effect:** a weighted band blend can suffer cancellation or loudness bias if inputs have different global gain. The rule blend has worked in practice, but this behavior is undocumented and untested.

**Fix:** decide and document one policy. Recommended for config v1: optional `"gain_match": "optimal"` using the existing `dsp::optimal_gain` against the first positive-weight input, default `"none"` for strict backward compatibility with the frozen rule. Add tests showing the difference.

### A6 — STFT logic and band boundaries are repeated

FFT/STFT code appears in:

- `fuse.rs:102-210` — 2048 window, 512 hop, Hann, overlap-add;
- `metrics.rs:129-240` — 2048 window, 512 hop for EW-LSD and bands;
- `dsp.rs` — `detailed_compare` and `spectrogram_power` use their own windows/settings;
- `refblend.rs:21-24` — 2048 window/hop, 32 fingerprint bands;
- `null_test.rs:13-20` — 4096 window, 512 hop, 688 × 324 output.

Band definitions also differ:

- `metrics.rs:12-22` has 9 `BAND_DEFS`;
- `dsp.rs:522` has 8 `BANDS`;
- `refblend.rs` has 32 fingerprint bands.

**Effect:** reports can compare different band definitions, and a band config can drift from the evaluation bands. Duplicate FFT loops make bug fixes expensive.

**Fix:** put a generic windowed-FFT iterator and one band table in `audio-core`; let research code request its own window/hop where needed, but keep metric bands in one place.

### A7 — Research commands depend on the repository working directory

Hardcoded paths include:

- `full_report.rs:7-15`: `experiments/validation/...`, `experiments/profiles/...`;
- `study.rs:14-18`, `profiles.rs:7-12`, `refblend.rs:16-24`;
- `listening.rs:11-12,289`;
- `null_test.rs:11-20`;
- `report.rs:9`: `include_str!("../webui/report_template.html")`.

**Effect:** commands silently read or write the wrong place when run outside the repo root, and hardcoded defaults make tests and packaged use harder. `profile-reconstruct` defaults to `experiments/out` (`profiles.rs:656`) even though it is presented as a reconstructive command.

**Fix:** pass data/output paths explicitly, or resolve defaults from a single documented project-root helper. Production must not depend on `experiments/`.

### A8 — External tools and platform assumptions are not isolated

- `audio.rs:138-190` requires `ffmpeg` on `PATH`; `probe` and `encode_flac` require `ffprobe`/`ffmpeg`; failures return strings, not typed capability errors.
- `ingest.rs:45-52` shells out to `date -u -d @SECONDS` for ISO timestamps. GNU `date` syntax fails on non-GNU systems; if it fails, the timestamp falls back to raw Unix seconds.
- `ingest.rs` and `main.rs` refer to `yt-dlp` and `bin/yt-dlp` (network and Node runtime assumptions); none of this is needed for the product.
- `audio.rs:195` stores WAV data length in `u32`; files above 4 GB overflow the RIFF size.
- Only 48 kHz stereo is supported by design (`audio.rs:6`); mono is duplicated to stereo in `decode` (`audio.rs:164-169`).

**Fix:** move ingest to `audio-lab`; replace `date` with a small pure-Rust UTC formatter or a maintained time crate; return typed errors for missing ffmpeg/ffprobe; document the 4 GB WAV limit or write RF64/FLAC for long inputs.

### A9 — Error handling and output safety

- Every command returns `Result<(), String>` and `main` prints `error: ...` and exits 1 (`main.rs:590-598`). That is acceptable for a CLI, but loses error categories.
- Output files are written directly; a failure partway through can leave a partial WAV/FLAC (`audio.rs:193-221`).
- `unwrap`/`expect` appear in research writers and report path handling (`full_report.rs:706`, `listening.rs:271/282`, `refblend.rs:938/2429`, `report.rs:140/249`). Most are after checked values, but a read-only output directory can turn into a panic in some paths.
- No atomic write or overwrite prompt; `reconstruct` always defaults to `reconstructed.wav` in the current directory (`main.rs:311-321`).

**Fix:** in the product pipeline, write to a temporary file in the target directory and rename only on success; require `--out` or keep a clearly named default; return errors without panics.

### A10 — Tests cover only a small part of core behavior

Current tests (all unit tests inside modules):

- `dsp.rs:817` — delayed candidate lag;
- `metrics.rs:376/383` — reference leak rejected/accepted;
- `fuse.rs:436/449` — spectral-fuse identity on two identical sources; waveform average identity.

Missing coverage:

- `fuse.rs`: spectral-avg, spectral-weighted, spectral-median, weighted fusion (uniform weights match unweighted; zero-weight source ignored; differing weights), silence, short signals (< window), odd frame count, clipping guard.
- `audio.rs`: decode mono/stereo, bad input, missing ffmpeg, WAV header/round-trip, FLAC encode, >4 GB guard.
- `main.rs`/CLI: help exit code, missing values, unknown flags, `--flag=value`, config missing/invalid, output path errors, exit codes.
- Pipeline: lag alignment and overlap trimming end to end, source order, gain policy, config preset `rule-v1` reproducing the current rule blend.
- Research regressions: report generation, profile selection, study aggregation and refblend invariants should at least have smoke tests from fixture JSON.

**Test target:** add integration tests under `tests/` that run the product binary on two short synthetic WAVs (generated in-test, no audio committed). Gate ffmpeg-dependent tests behind a runtime check or CI install.

### A11 — Build hygiene and CI

- `cargo check --offline` produces 10 warnings, including unused `ew_all_num`/`ew_all_den` (`metrics.rs:160-161,205-206`), unused fields on `BandMetric` (`dsp.rs:488`), unused `esc` (`listening.rs:22`), `target_kbps` (`profiles.rs:31`) and two unused variables in `refblend.rs`.
- No `.github/workflows`, no clippy/rustfmt configuration, no MSRV statement.
- `Cargo.lock` is present, but `--offline` builds require a populated Cargo cache; CI needs network for the first fetch or a vendored cache.
- Release only sets `opt-level = 3`; no test for release binary.

**Fix:** clear warnings before the split; add CI running `cargo test --offline`, `cargo build --release --offline`, and a no-audio-files check; optionally add a clippy job after the split.

## Proposed module split (first PR)

```text
src/
  lib.rs                 # pub mod audio; pub mod dsp; pub mod fuse; pub mod metrics; pub mod config; pub mod pipeline;
  audio.rs
  dsp.rs                 # split later into align.rs / metrics.rs / stft.rs if needed
  fuse.rs
  metrics.rs
  config.rs              # NEW: versioned JSON config, validation, band masks
  pipeline.rs            # NEW: decode -> align -> blend -> peak guard -> write
  bin/
    audio-reconstruct.rs # product CLI: blend, average, optional analyze
    audio-lab.rs         # existing main command dispatch and research modules
```

Research modules can stay in the same library initially, but put them behind `#[cfg(feature = "lab")]` (default feature includes `lab` so current commands/tests work). The product binary then supports `--no-default-features` for a minimal build. Moving to three workspace crates is step 2 and should not block the product/config work.

### Product CLI

```text
audio-reconstruct average [--out FILE] [--flac] <file...>
audio-reconstruct blend --config FILE [--out FILE] [--flac] <file...>
audio-reconstruct analyze [--seconds N] <file...>    # optional; keep if it stays useful without reference
```

Rules:

- `average` is simple waveform average over inputs after alignment (or explicitly documented as such).
- `blend` requires a config; no hidden method default.
- Inputs are mapped to config weights by position. Print the mapping and fail on count mismatch.
- `--reference` is not part of the product command. Evaluation stays in `audio-lab`.
- Exit 0 on success/help, nonzero on error with one clear message on stderr.
- Default output if `--out` is omitted: `blended.wav` for `blend`, `averaged.wav` for `average` (or require `--out`; pick one and test it).
- Peak guard: same 0.98 scaling as current `reconstruct`, printed on stdout and recorded in the result.

`audio-lab` keeps the existing commands: `report`, `ingest`, `real-study`, `mix-study`, `profiles`, `profile-reconstruct`, `full-report`, `listening-test`, `listening-test-real`, `null-test`, `refblend`, `make-synthetic`, plus `reconstruct` for backward compatibility during the transition.

## Config schema v1

Keep JSON (`serde_json` already exists). Use a `version` field and reject unknown versions.

```json
{
  "version": 1,
  "name": "rule-v1",
  "method": "spectral-weighted",
  "input_order": ["aac", "opus"],
  "weights": [1.0, 1.0]
}
```

Band-aware example for the current low-band experiment (weights are per input in `input_order`):

```json
{
  "version": 1,
  "name": "aac-low-500",
  "method": "band-spectral-weighted",
  "input_order": ["aac", "opus"],
  "gain_match": "none",
  "transition_hz": 100.0,
  "bands": [
    { "low_hz": 0,    "high_hz": 500,   "weights": [1.0, 0.0] },
    { "low_hz": 500,  "high_hz": 20000, "weights": [1.0, 1.0] },
    { "low_hz": 20000,"high_hz": 24000, "weights": [1.0, 1.0] }
  ]
}
```

Validation requirements:

- `version == 1`; `name` non-empty; `method` one of `waveform-avg`, `spectral-avg`, `spectral-weighted`, `spectral-median`, `spectral-fuse`, `band-spectral-weighted`.
- `weights` length equals number of inputs; finite and >= 0; at least one positive weight in each band; if `input_order` is present, its length equals input count and it is used only for printed mapping and errors.
- For band configs: bands sorted, start at 0 Hz, no gaps/overlaps, end at least 20 kHz (allow 24 kHz), `high_hz > low_hz`, per-band weight count equals input count, `transition_hz` finite and >= 0.
- `band-spectral-weighted` applies a smooth mask (raised-cosine or smoothstep over `transition_hz`) around each band edge to the complex STFT before inverse STFT; `gain_match` is `"none"` (default) or `"optimal"`.
- `presets/rule-v1.json` must produce the current frozen rule blend within numerical tolerance of the existing `spectral-weighted` code (test with two short synthetic signals).

Do not put model weights, reference paths or hidden tuning state in the config. A preset is a blend recipe, not a claim of quality.

## Refactor steps (small, testable PRs)

1. **Add library + config/pipeline and two binary targets (no behavior change in lab).**
   - Add `src/lib.rs`, `config.rs`, `pipeline.rs`, `src/bin/audio-reconstruct.rs`, `src/bin/audio-lab.rs`; move current `main.rs` content to the lab bin and adapt imports.
   - Add `presets/rule-v1.json`.
   - Keep existing `reconstruct` in lab for compatibility; product `blend`/`average` use the shared pipeline.
   - Add unit/integration tests from the list below; clear the 10 compiler warnings.
2. **Add band-spectral-weighted fusion in `audio-core`.**
   - Implement per-bin masks and per-band weights on top of the existing STFT path; add tests for low-band/AAC takeover, upper-band unity, smooth crossover, and `band`s total coverage.
   - Add `gain_match: "optimal"` only if separately tested; keep default `"none"` for the frozen rule.
3. **Harden product I/O.**
   - Atomic temp write + rename, peak guard, clear errors for missing ffmpeg/ffprobe, config/input count mismatch, and empty/zero-length audio.
4. **Move research behind `feature = "lab"` (default on) and add CI.**
   - CI: test, release build, CLI smoke test, no real audio extensions tracked.
5. **Optional workspace extraction.**
   - `crates/audio-core`, `crates/audio-reconstruct`, `crates/audio-lab` once modules are stable and tests cover the boundary.

Do not combine the research command port, band method, config schema and output hardening into one giant PR. Each step must keep `cargo test --offline` green.

## Required test list

### Config (`config.rs`)
- Parse `presets/rule-v1.json`; reject missing/unknown version, unknown method, non-finite/negative/too-few weights, no positive weight in a band, unsorted/overlapping bands, bands not starting at 0 or ending below 20 kHz, unknown fields if `deny_unknown_fields` is used.
- Band mask partition: at each frequency, sum of band weights is continuous; crossover center equals 0.5; >24 kHz edge is safe.

### Fusion (`fuse.rs` / `band`)
- Existing 5 tests continue to pass.
- All five methods on identical sources are identity within tolerance (including weighted uniform = unweighted, weighted ignores zero-weight source).
- Short signal (< 2048 frames), odd frame count, silence, and a signal with a single impulse do not panic and return the right frame count.
- `band-spectral-weighted`: a 200 Hz tone uses only the low-band source; a 5 kHz tone uses the mid-band source; a 16 kHz tone uses the air-band source; crossover band does not clip or blow up.
- Peak guard scales only when peak > 0.99 and preserves shape.

### Pipeline and CLI (`tests/cli.rs`)
- `average` on two short synthetic WAVs equals their sample average; identical copies are unchanged.
- `help`/`-h`/`--help` exit 0; unknown command and missing values exit nonzero with stderr text.
- `blend --config presets/rule-v1.json a.wav b.wav --out out.wav` writes a valid WAV with expected frame count and sample rate 48 kHz; `--flac` writes a FLAC when ffmpeg is available.
- Config input-count mismatch exits nonzero and does not leave an output file.
- Missing `ffmpeg`/`ffprobe` produces a clear error (simulate with empty `PATH` in a subprocess test, if practical).
- Output path with spaces works; a read-only output directory fails cleanly (no panic, nonzero exit).
- `audio-lab --help` lists research commands; `audio-lab report`/`profile-reconstruct` smoke tests on fixtures where feasible.

### Audio I/O (`audio.rs`)
- Decode synthetic mono/stereo WAV, confirm stereo duplication and 48 kHz resampling path via ffmpeg when available.
- WAV round-trip header/levels; reject empty input; document/test the 4 GB data-length limit or reject beyond it.
- FLAC encode error when ffmpeg is absent is typed, not a panic.

### Platform/CI
- `cargo test --offline` and `cargo build --release --offline`.
- Ensure no real-song audio files are tracked (`git ls-files` check for `.wav/.flac/.m4a/.webm/...` outside `docs/audio/` cleared assets).
- Check `bin/yt-dlp` and `downloads/` are not tracked; document required external tools (`ffmpeg`, `ffprobe`, optional `yt-dlp` for lab ingest only).

## Out of scope for this review

This report does not change `src/`, command behavior or test results. It does not decide the low-band cutoff. It recommends keeping the first implementation small and preserving the frozen rule blend as `presets/rule-v1.json` until R3's held-out results justify another default.
