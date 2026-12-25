use crate::audio::decode;
use crate::metrics::{check_reference_leak, evaluate};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::HashSet;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

const DEFAULT_OUT_ROOT: &str = "experiments/real";

pub fn rejected_root_for(root: &Path) -> PathBuf {
    let name = root.file_name().and_then(|s| s.to_str()).unwrap_or("real");
    let parent = root.parent().unwrap_or_else(|| Path::new("."));
    parent.join(format!("{}_rejected", name))
}

pub fn sha256_file_pub(path: &Path) -> Result<String, String> {
    sha256_file(path)
}

fn sha256_file(path: &Path) -> Result<String, String> {
    let mut f = fs::File::open(path).map_err(|e| format!("open {}: {}", path.display(), e))?;
    let mut h = Sha256::new();
    let mut buf = [0u8; 1 << 16];
    loop {
        let n = f
            .read(&mut buf)
            .map_err(|e| format!("read {}: {}", path.display(), e))?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(format!("{:x}", h.finalize()))
}

pub fn now_iso() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    Command::new("date")
        .args(["-u", "-d", &format!("@{}", secs), "+%Y-%m-%dT%H:%M:%SZ"])
        .output()
        .ok()
        .and_then(|o| String::from_utf8(o.stdout).ok())
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| format!("{}", secs))
}

fn find_in_path(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path) {
        let p = dir.join(name);
        if p.is_file() {
            return Some(p);
        }
    }
    None
}

pub struct ProbeAudio {
    pub codec: String,
    pub profile: String,
    pub sample_rate: u64,
    pub channels: u64,
    pub duration_s: f64,
    pub bit_rate_kbps: f64,
}

pub fn probe_audio(path: &Path) -> Result<ProbeAudio, String> {
    let out = Command::new("ffprobe")
        .args([
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name,profile,sample_rate,channels,bit_rate:format=duration,bit_rate",
            "-of",
            "json",
        ])
        .arg(path)
        .output()
        .map_err(|e| format!("ffprobe {}: {}", path.display(), e))?;
    if !out.status.success() {
        return Err(format!(
            "ffprobe failed for {}: {}",
            path.display(),
            String::from_utf8_lossy(&out.stderr).trim()
        ));
    }
    let v: Value = serde_json::from_slice(&out.stdout)
        .map_err(|e| format!("ffprobe json {}: {}", path.display(), e))?;
    let st = v.pointer("/streams/0").cloned().unwrap_or(Value::Null);
    let fmt = v.get("format").cloned().unwrap_or(Value::Null);
    let codec = st
        .get("codec_name")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    let profile = st
        .get("profile")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    let sample_rate = st
        .get("sample_rate")
        .and_then(|x| x.as_str().and_then(|s| s.parse().ok()).or_else(|| x.as_u64()))
        .unwrap_or(0);
    let channels = st.get("channels").and_then(Value::as_u64).unwrap_or(0);
    let duration_s = st
        .get("duration")
        .and_then(|x| x.as_str().and_then(|s| s.parse().ok()))
        .or_else(|| fmt.get("duration").and_then(|x| x.as_str().and_then(|s| s.parse().ok())))
        .unwrap_or(0.0);
    let bitrate = st
        .get("bit_rate")
        .and_then(|x| x.as_str().and_then(|s| s.parse::<f64>().ok()))
        .or_else(|| {
            fmt.get("bit_rate")
                .and_then(|x| x.as_str().and_then(|s| s.parse::<f64>().ok()))
        })
        .unwrap_or(0.0);
    let bit_rate_kbps = if bitrate > 0.0 {
        bitrate / 1000.0
    } else if duration_s > 0.0 {
        (fs::metadata(path).map(|m| m.len()).unwrap_or(0) as f64 * 8.0) / (duration_s * 1000.0)
    } else {
        0.0
    };
    Ok(ProbeAudio {
        codec,
        profile,
        sample_rate,
        channels,
        duration_s,
        bit_rate_kbps,
    })
}

pub fn format_family(acodec: &str) -> String {
    let a = acodec.to_ascii_lowercase();
    if a.starts_with("mp4a") || a.starts_with("aac") {
        "aac".to_string()
    } else if a.starts_with("opus") {
        "opus".to_string()
    } else if a.starts_with("mp3") {
        "mp3".to_string()
    } else if a.starts_with("vorbis") {
        "vorbis".to_string()
    } else {
        a.split('.').next().unwrap_or("unknown").to_string()
    }
}

pub struct IngestOpts {
    pub id: Option<String>,
    pub url: String,
    pub reference: PathBuf,
    pub out_root: PathBuf,
    pub yt_dlp: PathBuf,
    pub max_formats: usize,
    pub title: Option<String>,
}

fn parse_ingest(args: &[String]) -> Result<IngestOpts, String> {
    let root = std::env::current_dir().map_err(|e| e.to_string())?;
    let mut opts = IngestOpts {
        id: None,
        url: String::new(),
        reference: PathBuf::new(),
        out_root: root.join(DEFAULT_OUT_ROOT),
        yt_dlp: root.join("bin").join("yt-dlp"),
        max_formats: 8,
        title: None,
    };
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let next = |i: &mut usize, flag: &str| -> Result<String, String> {
            *i += 1;
            args.get(*i)
                .cloned()
                .ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--id" {
            opts.id = Some(next(&mut i, "--id")?);
        } else if let Some(v) = a.strip_prefix("--id=") {
            opts.id = Some(v.to_string());
        } else if a == "--url" {
            opts.url = next(&mut i, "--url")?;
        } else if let Some(v) = a.strip_prefix("--url=") {
            opts.url = v.to_string();
        } else if a == "--reference" {
            opts.reference = PathBuf::from(next(&mut i, "--reference")?);
        } else if let Some(v) = a.strip_prefix("--reference=") {
            opts.reference = PathBuf::from(v);
        } else if a == "--out-root" {
            opts.out_root = PathBuf::from(next(&mut i, "--out-root")?);
        } else if let Some(v) = a.strip_prefix("--out-root=") {
            opts.out_root = PathBuf::from(v);
        } else if a == "--yt-dlp" {
            opts.yt_dlp = PathBuf::from(next(&mut i, "--yt-dlp")?);
        } else if let Some(v) = a.strip_prefix("--yt-dlp=") {
            opts.yt_dlp = PathBuf::from(v);
        } else if a == "--max-formats" {
            let v = next(&mut i, "--max-formats")?;
            opts.max_formats = v.parse().map_err(|_| format!("bad --max-formats '{}'", v))?;
        } else if let Some(v) = a.strip_prefix("--max-formats=") {
            opts.max_formats = v.parse().map_err(|_| format!("bad --max-formats '{}'", v))?;
        } else if a == "--title" {
            opts.title = Some(next(&mut i, "--title")?);
        } else if let Some(v) = a.strip_prefix("--title=") {
            opts.title = Some(v.to_string());
        } else {
            return Err(format!("unknown ingest option '{}'", a));
        }
        i += 1;
    }
    if opts.url.is_empty() {
        return Err("ingest needs --url URL".into());
    }
    if opts.reference.as_os_str().is_empty() {
        return Err("ingest needs --reference PATH".into());
    }
    Ok(opts)
}

fn yt_dlp_extra_args() -> Vec<String> {
    let mut extra = Vec::new();
    if let Some(node) = find_in_path("node") {
        extra.push("--js-runtimes".to_string());
        extra.push(format!("node:{}", node.display()));
    }
    extra
}

fn extract_existing(out_dir: &Path, yt_id: &str, fid: &str) -> Option<PathBuf> {
    let prefix = format!("{}.fmt{}.", yt_id, fid);
    fs::read_dir(out_dir)
        .ok()?
        .filter_map(|e| e.ok())
        .map(|e| e.path())
        .find(|p| {
            p.file_name()
                .map(|n| {
                    let n = n.to_string_lossy();
                    n.starts_with(&prefix) && !n.ends_with(".part") && p.is_file()
                })
                .unwrap_or(false)
        })
}

struct DownloadResult {
    format_id: String,
    ok: bool,
    error: Option<String>,
}

pub fn run_ingest(args: &[String]) -> Result<(), String> {
    let ingest_started = Instant::now();
    let opts = parse_ingest(args)?;
    if !opts.yt_dlp.exists() {
        return Err(format!("yt-dlp not found at {}", opts.yt_dlp.display()));
    }
    if !opts.reference.is_file() {
        return Err(format!("reference file not found: {}", opts.reference.display()));
    }
    let extra = yt_dlp_extra_args();
    let meta_out = Command::new(&opts.yt_dlp)
        .args(["--no-playlist", "--skip-download", "-J"])
        .args(&extra)
        .arg(&opts.url)
        .output()
        .map_err(|e| format!("could not run yt-dlp: {}", e))?;
    if !meta_out.status.success() {
        return Err(format!(
            "yt-dlp metadata failed: {}",
            String::from_utf8_lossy(&meta_out.stderr).trim()
        ));
    }
    let meta: Value = serde_json::from_slice(&meta_out.stdout)
        .map_err(|e| format!("could not parse yt-dlp metadata: {}", e))?;
    let metadata_s = ingest_started.elapsed().as_secs_f64();
    let yt_id = meta
        .get("id")
        .and_then(Value::as_str)
        .ok_or_else(|| "yt-dlp metadata has no id".to_string())?
        .to_string();
    let song_id = opts.id.clone().unwrap_or_else(|| yt_id.clone());
    let title = opts.title.clone().unwrap_or_else(|| {
        meta.get("title")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string()
    });
    let uploader = meta
        .get("uploader")
        .or_else(|| meta.get("channel"))
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();

    #[derive(Clone)]
    struct Fmt {
        id: String,
        family: String,
        acodec: String,
        ext: String,
        abr: f64,
        note: String,
    }
    let mut formats: Vec<Fmt> = Vec::new();
    let mut seen: HashSet<(String, String, i64, bool)> = HashSet::new();
    if let Some(list) = meta.get("formats").and_then(Value::as_array) {
        for f in list {
            let acodec = f.get("acodec").and_then(Value::as_str).unwrap_or("none");
            let vcodec = f.get("vcodec").and_then(Value::as_str).unwrap_or("none");
            if acodec == "none" {
                continue;
            }
            let fid = match f.get("format_id").and_then(Value::as_str) {
                Some(x) if !x.is_empty() => x.to_string(),
                _ => continue,
            };
            let ext = f.get("ext").and_then(Value::as_str).unwrap_or("").to_string();
            let abr = f
                .get("abr")
                .and_then(|x| x.as_f64().or_else(|| x.as_str().and_then(|s| s.parse().ok())))
                .or_else(|| f.get("tbr").and_then(Value::as_f64))
                .unwrap_or(0.0);
            let audio_only = vcodec == "none";
            let family = format_family(acodec);
            let key = (family.clone(), ext.clone(), abr.round() as i64, audio_only);
            if !seen.insert(key) {
                continue;
            }
            formats.push(Fmt {
                id: fid,
                family,
                acodec: acodec.to_string(),
                ext,
                abr,
                note: f
                    .get("format_note")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
            });
        }
    }
    let has_audio_only = formats.iter().any(|f| {
        // audio_only was used only for dedupe; recover from no-video entries in yt metadata is not stored.
        // If a muxed stream slipped in, it has a video extension like mp4; prefer non-mp4.
        f.ext != "mp4"
    });
    if has_audio_only {
        formats.retain(|f| f.ext != "mp4");
    }
    formats.sort_by(|a, b| b.abr.partial_cmp(&a.abr).unwrap_or(std::cmp::Ordering::Equal));
    formats.truncate(opts.max_formats);
    if formats.is_empty() {
        return Err("no audio formats were found for this URL".into());
    }

    let song_dir = opts.out_root.join(&song_id);
    let copies_dir = song_dir.join("copies");
    fs::create_dir_all(&copies_dir)
        .map_err(|e| format!("could not create {}: {}", copies_dir.display(), e))?;
    let ref_dest = song_dir.join("reference.flac");
    let src_hash = sha256_file(&opts.reference)?;
    if ref_dest.exists() {
        let old = sha256_file(&ref_dest)?;
        if old != src_hash {
            return Err(format!(
                "{} already exists with different content; refusing to overwrite",
                ref_dest.display()
            ));
        }
    } else {
        fs::copy(&opts.reference, &ref_dest)
            .map_err(|e| format!("could not copy reference: {}", e))?;
    }
    let ref_probe = probe_audio(&ref_dest)?;
    println!("song {} | {} | {} copies", song_id, title, formats.len());

    // Download missing formats in parallel (up to 4 yt-dlp processes).
    let pending: Vec<Fmt> = formats
        .iter()
        .filter(|f| extract_existing(&copies_dir, &yt_id, &f.id).is_none())
        .cloned()
        .collect();
    let results = std::sync::Mutex::new(Vec::<DownloadResult>::new());
    let workers = 4usize.min(pending.len().max(1));
    let next_idx = std::sync::atomic::AtomicUsize::new(0);
    std::thread::scope(|scope| {
        for _ in 0..workers {
            scope.spawn(|| loop {
                let idx = next_idx.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                if idx >= pending.len() {
                    break;
                }
                let f = &pending[idx];
                let template = copies_dir.join(format!("{}.fmt{}.%(ext)s", yt_id, f.id));
                println!("downloading format {} ({}, {}, ~{:.0} kbps)", f.id, f.family, f.ext, f.abr);
                let out = Command::new(&opts.yt_dlp)
                    .args(["--no-playlist", "--no-progress", "-f", &f.id, "-o"])
                    .arg(&template)
                    .args(&extra)
                    .arg(&opts.url)
                    .output();
                let res = match out {
                    Ok(o) if o.status.success() => DownloadResult {
                        format_id: f.id.clone(),
                        ok: true,
                        error: None,
                    },
                    Ok(o) => DownloadResult {
                        format_id: f.id.clone(),
                        ok: false,
                        error: Some(format!(
                            "exit {}: {}",
                            o.status.code().unwrap_or(-1),
                            String::from_utf8_lossy(&o.stderr).trim()
                        )),
                    },
                    Err(e) => DownloadResult {
                        format_id: f.id.clone(),
                        ok: false,
                        error: Some(e.to_string()),
                    },
                };
                if !res.ok {
                    eprintln!("warning: format {} failed: {}", f.id, res.error.clone().unwrap_or_default());
                }
                results.lock().unwrap().push(res);
            });
        }
    });

    let download_s = ingest_started.elapsed().as_secs_f64() - metadata_s;
    let mut failed_ids: HashSet<String> = HashSet::new();
    let mut failed_formats = Vec::new();
    for r in results.into_inner().unwrap() {
        if !r.ok {
            failed_ids.insert(r.format_id.clone());
            failed_formats.push(json!({"format_id": r.format_id, "error": r.error}));
        }
    }
    let mut copy_docs = Vec::new();
    for f in &formats {
        let existing = extract_existing(&copies_dir, &yt_id, &f.id);
        if failed_ids.contains(&f.id) && existing.is_none() {
            continue;
        }
        let path = match existing {
            Some(p) => p,
            None => {
                eprintln!("warning: no output file for format {}", f.id);
                continue;
            }
        };
        let pr = probe_audio(&path).unwrap_or(ProbeAudio {
            codec: f.acodec.clone(),
            profile: String::new(),
            sample_rate: 0,
            channels: 0,
            duration_s: 0.0,
            bit_rate_kbps: 0.0,
        });
        // Prefer the audio-only codec family from yt-dlp; ffprobe codec_name for m4a may say aac.
        let family = if f.family == "aac" {
            "aac".to_string()
        } else {
            f.family.clone()
        };
        let file_name = path
            .file_name()
            .map(|s| s.to_string_lossy().to_string())
            .unwrap_or_default();
        copy_docs.push(json!({
            "format_id": f.id,
            "file": format!("copies/{}", file_name),
            "family": family,
            "acodec": f.acodec,
            "codec": pr.codec,
            "profile": pr.profile,
            "ext": f.ext,
            "declared_abr_kbps": (f.abr * 10.0).round() / 10.0,
            "file_bitrate_kbps": (pr.bit_rate_kbps * 100.0).round() / 100.0,
            "sample_rate_hz": pr.sample_rate,
            "channels": pr.channels,
            "duration_s": (pr.duration_s * 1000.0).round() / 1000.0,
            "format_note": f.note,
            "reused_existing": !pending.iter().any(|p| p.id == f.id),
        }));
        println!(
            "  fmt{} {} {:.1} kbps {} Hz {} ch",
            f.id, family, pr.bit_rate_kbps, pr.sample_rate, pr.channels
        );
    }
    let mut ref_checks: Vec<(String, f64, f64)> = Vec::new();
    if !copy_docs.is_empty() {
        let ref_audio = decode(&ref_dest, None)?;
        for c in &copy_docs {
            let rel = c["file"].as_str().unwrap_or("");
            let path = song_dir.join(rel);
            match decode(&path, None).and_then(|a| evaluate(&ref_audio, &a, None)) {
                Ok(m) => ref_checks.push((
                    c["format_id"].as_str().unwrap_or("").to_string(),
                    m.snr_gain_db,
                    m.lsd_ew20_db,
                )),
                Err(e) => eprintln!("warning: reference check failed for {}: {}", rel, e),
            }
        }
    }
    let reference_check = check_reference_leak(&ref_checks);
    let check_and_total_before_manifest = ingest_started.elapsed().as_secs_f64();
    let reference_check_s = check_and_total_before_manifest - metadata_s - download_s;
    let manifest = json!({
        "song": song_id,
        "reference_valid": reference_check.valid,
        "reference_check": reference_check,
        "video_id": yt_id,
        "url": opts.url,
        "title": title,
        "uploader": uploader,
        "collected_at": now_iso(),
        "reference": {
            "file": "reference.flac",
            "original_path": opts.reference.display().to_string(),
            "sha256": src_hash,
            "codec": ref_probe.codec,
            "sample_rate_hz": ref_probe.sample_rate,
            "channels": ref_probe.channels,
            "duration_s": (ref_probe.duration_s * 1000.0).round() / 1000.0,
            "file_bitrate_kbps": (ref_probe.bit_rate_kbps * 100.0).round() / 100.0,
        },
        "copies": copy_docs,
        "failed_formats": failed_formats,
    });
    let manifest_path = song_dir.join("manifest.json");
    fs::write(&manifest_path, serde_json::to_string_pretty(&manifest).unwrap() + "\n")
        .map_err(|e| format!("write {}: {}", manifest_path.display(), e))?;
    let mut final_dir = song_dir.clone();
    if !manifest["reference_valid"].as_bool().unwrap_or(true) {
        let rej_root = rejected_root_for(&opts.out_root);
        fs::create_dir_all(&rej_root).map_err(|e| format!("create {}: {}", rej_root.display(), e))?;
        let dest = rej_root.join(&song_id);
        if dest != song_dir {
            if dest.exists() {
                fs::remove_dir_all(&dest).map_err(|e| format!("replace old rejected {}: {}", dest.display(), e))?;
            }
            fs::rename(&song_dir, &dest).map_err(|e| format!("move rejected {} -> {}: {}", song_dir.display(), dest.display(), e))?;
        }
        final_dir = dest;
        println!(
            "REFERENCE REJECTED for {}: {}",
            song_id,
            manifest.pointer("/reference_check/reason").and_then(Value::as_str).unwrap_or("bad reference")
        );
    }
    let final_manifest = final_dir.join("manifest.json");
    println!(
        "wrote {} ({} copies, {} failed, reference_valid={})",
        final_manifest.display(),
        manifest["copies"].as_array().map(|a| a.len()).unwrap_or(0),
        manifest["failed_formats"].as_array().map(|a| a.len()).unwrap_or(0),
        manifest["reference_valid"]
    );
    let total_s = ingest_started.elapsed().as_secs_f64();
    println!(
        "timings: yt_dlp_metadata {:.2}s, yt_dlp_download {:.2}s, reference_check {:.2}s, total {:.2}s",
        metadata_s, download_s, reference_check_s, total_s
    );
    Ok(())
}
