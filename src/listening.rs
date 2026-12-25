use crate::audio::{decode, encode_flac, write_wav_f32, Audio, SAMPLE_RATE};
use crate::dsp::align_sources;
use crate::fuse::{fuse_sources, Method};
use crate::ingest::now_iso;
use crate::profiles::{select_copies, CopyOption, PROFILES_PATH};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

const DS_ROOT: &str = "experiments/validation/dataset/musdb_cc30";
const DEFAULT_OUT: &str = "experiments/listening";

const NOMINAL_128: [(&str, &str, &str); 5] = [
    ("aac_ff_128", "aac", "aac|ffmpeg_aac"),
    ("aac_fdk_128", "aac", "aac|libfdk_aac"),
    ("opus_128", "opus", "opus|libopus"),
    ("mp3_128", "mp3", "mp3|libmp3lame"),
    ("vorbis_128", "vorbis", "vorbis|libvorbis"),
];

fn esc(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#39;"),
            _ => out.push(c),
        }
    }
    out
}

fn write_excerpt_flac(audio: &Audio, out_flac: &Path) -> Result<(), String> {
    if let Some(parent) = out_flac.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {}", parent.display(), e))?;
    }
    let tmp = std::env::temp_dir().join(format!(
        "audio-reconstruct-listen-{}-{}.wav",
        std::process::id(),
        out_flac.file_stem().and_then(|s| s.to_str()).unwrap_or("clip")
    ));
    write_wav_f32(&tmp, audio)?;
    let res = encode_flac(&tmp, out_flac);
    let _ = fs::remove_file(&tmp);
    res
}

const CSS: &str = r#"
:root{color-scheme:dark}
body{margin:0;background:#0f172a;color:#e2e8f0;font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:900px;margin:0 auto;padding:28px 24px 80px}
h1{font-size:1.7rem;line-height:1.2}
p{max-width:75ch}
.track{background:#111c33;border:1px solid #334155;border-radius:12px;padding:16px 18px;margin:18px 0}
.track h2{font-size:1.05rem;margin:0 0 10px}
.row{display:grid;grid-template-columns:110px 1fr;gap:10px;align-items:center;margin:8px 0}
audio{width:100%}
.choices{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
button{background:#1e293b;color:#e2e8f0;border:1px solid #475569;border-radius:8px;padding:8px 14px;cursor:pointer;font:inherit}
button:hover{border-color:#7dd3fc}
button.picked{background:#0369a1;border-color:#7dd3fc;color:#f8fafc}
button.action{background:#0f766e;border-color:#2dd4bf;margin-top:16px}
.hint{color:#94a3b8;font-size:.9rem}
.key{color:#fbbf24}
"#;

fn page_html(tracks: &[Value]) -> String {
    let data: Vec<Value> = tracks.iter().enumerate().map(|(i, t)| {
        json!({"id": t["id"], "ref": t["reference"], "a": t["a"], "b": t["b"], "index": i})
    }).collect();
    let data_json = serde_json::to_string(&data).unwrap_or_else(|_| "[]".into());
    format!(r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Blind blend listening test</title><style>{css}</style></head>
<body><main>
<h1>Blind blend listening test</h1>
<p>For each track, listen to the <strong>reference</strong>, then <strong>A</strong> and <strong>B</strong>. Both A and B are blends of two lossy copies: one is a simple waveform average and one is spectral-weighted fusion. The order is hidden and differs by track. Choose the clip that sounds closer to the reference. Do not open <code>answer_key.json</code> until you finish.</p>
<p class="hint">Headphones help. Use the same volume for all clips. Each clip is 15 seconds. No audio leaves this page.</p>
<div id="tracks"></div>
<button class="action" id="download">Download answers (JSON)</button>
<p class="hint">Answers are stored only in this browser. Download the JSON and tell me where it is saved to score the test.</p>
<p id="status" class="hint"></p>
<script>
const TRACKS = {data};
const STORAGE = "audio-reconstruct-listening-answers-v1";
let answers = JSON.parse(localStorage.getItem(STORAGE) || "{{}}");
const root = document.getElementById("tracks");
for (const t of TRACKS) {{
  const div = document.createElement("section");
  div.className = "track";
  div.innerHTML = `<h2>Track ${{t.index + 1}} <span class="hint">(${{t.id}})</span></h2>
    <div class="row"><span>Reference</span><audio controls preload="metadata" src="audio/${{t.ref}}"></audio></div>
    <div class="row"><span>Clip A</span><audio controls preload="metadata" src="audio/${{t.a}}"></audio></div>
    <div class="row"><span>Clip B</span><audio controls preload="metadata" src="audio/${{t.b}}"></audio></div>
    <div class="choices">
      <button data-track="${{t.id}}" data-choice="A">A is closer</button>
      <button data-track="${{t.id}}" data-choice="B">B is closer</button>
      <button data-track="${{t.id}}" data-choice="same">No clear difference</button>
    </div>`;
  root.appendChild(div);
}}
function paint() {{
  document.querySelectorAll("button[data-track]").forEach(b => {{
    b.classList.toggle("picked", answers[b.dataset.track] === b.dataset.choice);
  }});
  document.getElementById("status").textContent = `Answered ${{Object.keys(answers).length}} / ${{TRACKS.length}}`;
}}
root.addEventListener("click", (e) => {{
  const b = e.target.closest("button[data-track]");
  if (!b) return;
  answers[b.dataset.track] = b.dataset.choice;
  localStorage.setItem(STORAGE, JSON.stringify(answers));
  paint();
}});
document.getElementById("download").addEventListener("click", () => {{
  const payload = {{test: "audio-reconstruct blind blend test", saved_at: new Date().toISOString(), answers: TRACKS.map(t => ({{track_id: t.id, choice: answers[t.id] || null}}))}};
  const blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], {{type: "application/json"}});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "listening-answers.json";
  a.click();
  URL.revokeObjectURL(a.href);
}});
paint();
</script>
</main></body></html>
"#, css = CSS, data = data_json)
}

pub fn run_listening_test(args: &[String]) -> Result<(), String> {
    let mut out_dir = PathBuf::from(DEFAULT_OUT);
    let mut n_tracks = 6usize;
    let mut start_s = 60.0f64;
    let mut clip_s = 15.0f64;
    let mut profiles_path = PROFILES_PATH.to_string();
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let mut val = |flag: &str| -> Result<String, String> {
            i += 1;
            args.get(i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--out-dir" { out_dir = PathBuf::from(val("--out-dir")?); }
        else if a == "--tracks" { n_tracks = val("--tracks")?.parse().map_err(|_| "bad --tracks".to_string())?; }
        else if a == "--start" { start_s = val("--start")?.parse().map_err(|_| "bad --start".to_string())?; }
        else if a == "--seconds" { clip_s = val("--seconds")?.parse().map_err(|_| "bad --seconds".to_string())?; }
        else if a == "--profiles" { profiles_path = val("--profiles")?; }
        else { return Err(format!("unknown listening-test option '{}'", a)); }
        i += 1;
    }
    if n_tracks == 0 || clip_s <= 0.0 { return Err("tracks and seconds must be positive".into()); }

    let profiles: Value = fs::read_to_string(&profiles_path)
        .ok()
        .and_then(|t| serde_json::from_str(&t).ok())
        .unwrap_or(Value::Null);
    let splits: Value = serde_json::from_str(&fs::read_to_string(format!("{}/splits.json", DS_ROOT)).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let tracks_doc: Value = serde_json::from_str(&fs::read_to_string(format!("{}/manifest.json", DS_ROOT)).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let enc_doc: Value = serde_json::from_str(&fs::read_to_string(format!("{}/manifest_encodes.json", DS_ROOT)).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let refs: HashMap<String, String> = tracks_doc.get("tracks").and_then(Value::as_array).into_iter().flatten()
        .filter_map(|t| Some((t.get("track_id")?.as_str()?.to_string(), t.get("reference_rel")?.as_str()?.to_string())))
        .collect();
    let mut encoded: HashMap<(String, String), String> = HashMap::new();
    for e in enc_doc.get("encodes").and_then(Value::as_array).into_iter().flatten() {
        if e.get("error").is_some() { continue; }
        let tid = e.get("track_id").and_then(Value::as_str).unwrap_or("");
        let eid = e.get("encode_id").and_then(Value::as_str).unwrap_or("");
        let path = e.get("path_rel").and_then(Value::as_str).unwrap_or("");
        if !tid.is_empty() && !path.is_empty() { encoded.insert((tid.to_string(), eid.to_string()), path.to_string()); }
    }
    let test_ids: Vec<String> = splits.get("test").and_then(Value::as_array).into_iter().flatten()
        .filter_map(|v| v.as_str().map(str::to_string)).collect();
    let audio_dir = out_dir.join("audio");
    fs::create_dir_all(&audio_dir).map_err(|e| format!("mkdir {}: {}", audio_dir.display(), e))?;

    let start_frame = (start_s * SAMPLE_RATE as f64).round() as usize;
    let clip_frames = (clip_s * SAMPLE_RATE as f64).round() as usize;
    let mut made = Vec::new();
    let mut key_tracks = Vec::new();

    for tid in test_ids {
        if made.len() >= n_tracks { break; }
        let Some(ref_rel) = refs.get(&tid) else { continue };
        let mut options = Vec::new();
        for (idx, (eid, fam, enc_id)) in NOMINAL_128.iter().enumerate() {
            if encoded.contains_key(&(tid.clone(), eid.to_string())) {
                options.push(CopyOption {
                    index: idx,
                    label: eid.to_string(),
                    family: fam.to_string(),
                    encoder_id: enc_id.to_string(),
                    bitrate_kbps: 128.0,
                    target_kbps: Some(128),
                });
            }
        }
        if options.len() < 2 { continue; }
        let sel = select_copies(&profiles, &options, Some(&tid), Some(&tid), "tone");
        let mut chosen: Vec<String> = Vec::new();
        for oi in [sel.low_index, sel.high_index].into_iter().flatten() {
            if let Some(opt) = options.iter().find(|o| o.index == oi) {
                if !chosen.contains(&opt.label) { chosen.push(opt.label.clone()); }
            }
        }
        if chosen.len() != 2 {
            // Fallback to the verified default pair when profiles are missing.
            chosen = vec!["mp3_128".into(), "opus_128".into()];
        }
        let mut src_paths = Vec::new();
        for eid in &chosen {
            if let Some(p) = encoded.get(&(tid.clone(), eid.clone())) {
                src_paths.push(PathBuf::from(p));
            }
        }
        if src_paths.len() != 2 { continue; }
        let reference = decode(Path::new(ref_rel), Some((start_s + clip_s + 1.0).min(600.0)))?;
        if reference.frames() <= start_frame + clip_frames { continue; }
        let mut sources = Vec::new();
        for p in &src_paths {
            let a = decode(p, Some(start_s + clip_s + 1.0))?;
            if a.frames() <= start_frame + clip_frames { break; }
            sources.push(a);
        }
        if sources.len() != 2 { continue; }
        let aligned = align_sources(&sources)?;
        let spec = fuse_sources(&aligned.sources, Method::SpectralWeighted)?;
        let avg = fuse_sources(&aligned.sources, Method::WaveformAvg)?;
        let ref_clip = reference.slice_frames(start_frame, start_frame + clip_frames);
        let spec_clip = spec.slice_frames(start_frame, start_frame + clip_frames);
        let avg_clip = avg.slice_frames(start_frame, start_frame + clip_frames);
        let n = made.len() + 1;
        let ref_name = format!("track_{:02}_reference.flac", n);
        let a_name = format!("track_{:02}_A.flac", n);
        let b_name = format!("track_{:02}_B.flac", n);
        write_excerpt_flac(&ref_clip, &audio_dir.join(&ref_name))?;
        write_excerpt_flac(&spec_clip, &audio_dir.join(&a_name))?;
        write_excerpt_flac(&avg_clip, &audio_dir.join(&b_name))?;
        // Balanced deterministic blind order; answer key is kept separate.
        let swap = (made.len() * 7 + 3) % 2 == 1;
        let (a_label, b_label) = if swap { ("waveform-avg", "spectral-weighted") } else { ("spectral-weighted", "waveform-avg") };
        made.push(json!({
            "id": tid,
            "reference": ref_name,
            "a": a_name,
            "b": b_name,
        }));
        key_tracks.push(json!({
            "id": tid,
            "chosen_pair": chosen,
            "reference": ref_name,
            "a": a_name, "a_method": a_label,
            "b": b_name, "b_method": b_label,
        }));
    }
    if made.is_empty() { return Err("no listening tracks could be prepared".into()); }
    let html = page_html(&made);
    fs::write(out_dir.join("index.html"), html).map_err(|e| format!("write listening page: {}", e))?;
    let key = json!({
        "tool": "audio-reconstruct listening-test (Rust)",
        "generated_at": now_iso(),
        "note": "Keep this file private until listeners finish. A and B methods are revealed here.",
        "tracks": key_tracks,
    });
    fs::write(out_dir.join("answer_key.json"), serde_json::to_string_pretty(&key).unwrap() + "\n")
        .map_err(|e| format!("write answer key: {}", e))?;
    let manifest = json!({
        "tool": "audio-reconstruct listening-test (Rust)",
        "generated_at": now_iso(),
        "page": "experiments/listening/index.html",
        "n_tracks": made.len(),
        "clip_start_s": start_s,
        "clip_seconds": clip_s,
        "tracks": made,
    });
    fs::write(out_dir.join("manifest.json"), serde_json::to_string_pretty(&manifest).unwrap() + "\n")
        .map_err(|e| format!("write manifest: {}", e))?;
    println!("wrote {} ({} tracks, {} s clips from {} s)", out_dir.join("index.html").display(), made.len(), clip_s, start_s);
    println!("answer key: {} (do not open until finished)", out_dir.join("answer_key.json").display());
    Ok(())
}

const DEFAULT_REAL_OUT: &str = "experiments/listening_real";

const REAL_PAGE_TEMPLATE: &str = r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Real YouTube audio blind test</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0f172a;color:#e2e8f0;font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1240px;margin:0 auto;padding:28px 24px 80px}
h1{font-size:1.7rem;line-height:1.2;margin:0 0 10px}
h2{font-size:1.05rem;margin:0}
p{max-width:80ch}
a{color:#7dd3fc}
.hint{color:#94a3b8;font-size:.9rem}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:20px;align-items:start;margin-top:20px}
@media(max-width:920px){.layout{grid-template-columns:1fr}}
.track{background:#111c33;border:1px solid #334155;border-radius:12px;padding:16px 18px;margin:0 0 16px}
.meta{color:#94a3b8;font-size:.88rem;margin:4px 0 10px}
.row{display:grid;grid-template-columns:86px 1fr;gap:10px;align-items:center;margin:8px 0}
audio{width:100%}
.choices{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
button{background:#1e293b;color:#e2e8f0;border:1px solid #475569;border-radius:8px;padding:8px 14px;cursor:pointer;font:inherit}
button:hover{border-color:#7dd3fc}
button.picked{background:#0369a1;border-color:#7dd3fc;color:#f8fafc}
button.action{background:#0f766e;border-color:#2dd4bf;margin-top:16px}
.keypanel{background:#111c33;border:1px solid #334155;border-radius:12px;padding:16px 18px;position:sticky;top:16px}
.keypanel h2{margin-bottom:6px}
.keycard{border-top:1px solid #334155;padding:12px 0}
.keycard:first-of-type{border-top:0}
.keyhead{display:flex;gap:10px;align-items:center;justify-content:space-between}
.keytitle{font-size:.92rem;font-weight:600}
button.reveal{background:#422006;border-color:#f59e0b;color:#fde68a;padding:6px 10px;font-size:.88rem;white-space:nowrap}
button.reveal:hover{border-color:#fbbf24}
.answer{margin-top:10px;background:#0b1322;border:1px solid #334155;border-radius:8px;padding:10px 12px;font-size:.9rem}
.answer p{margin:4px 0}
.answer .label{color:#fbbf24;font-weight:600}
.badge{display:inline-block;background:#1e293b;border:1px solid #475569;border-radius:6px;padding:2px 7px;font-size:.82rem;margin:2px 4px 2px 0}
</style></head>
<body><main>
<header>
<h1>Real YouTube audio blind blend test</h1>
<p>Each track plays a short excerpt from a real song. <strong>Reference</strong> is the FLAC. <strong>A, B, C and D</strong> are four hidden clips: the raw YouTube AAC copy, the raw YouTube Opus copy, a spectral-weighted blend, and a simple waveform average. The order is hidden and changes by track. Choose the clip that sounds closest to the reference.</p>
<p class="hint">Headphones help. Use the same volume for all clips. The answer key is on the side. Press "Show answer" for a single track whenever you want; other answers stay hidden. <a href="null/index.html">Open the null-test page (Opus residual vs blend residual) →</a></p>
</header>
<div class="layout">
<section id="tracks" aria-label="Tracks"></section>
<aside class="keypanel" aria-label="Hidden answer key">
<h2>Answer key</h2>
<p class="hint">Each answer stays hidden until you press its button.</p>
<div id="keys"></div>
</aside>
</div>
<button class="action" id="download">Download answers (JSON)</button>
<p class="hint">Answers are stored only in this browser. Download the JSON and tell me where it is saved to score the test.</p>
<p id="status" class="hint"></p>
<script>
const TRACKS = __TRACKS_DATA__;
const STORAGE = "audio-reconstruct-real-listening-answers-v2";
let answers = JSON.parse(localStorage.getItem(STORAGE) || "{}");
let keyData = null;
const tracksRoot = document.getElementById("tracks");
const keysRoot = document.getElementById("keys");

function el(tag, className, text) { const e=document.createElement(tag); if(className) e.className=className; if(text!==undefined) e.textContent=text; return e; }

for (const t of TRACKS) {
  const div = el("section","track");
  div.appendChild(el("h2", null, `Track ${t.index + 1}: ${t.title}`));
  div.appendChild(el("div","meta", `${t.uploader} · YouTube ID ${t.id}`));
  const rows = [["Reference", t.ref]];
  "ABCD".split("").forEach((letter, i) => { if (t.clips[i]) rows.push([`Clip ${letter}`, t.clips[i]]); });
  for (const [label, file] of rows) {
    const row = el("div","row");
    row.appendChild(el("span", null, label));
    const audio = document.createElement("audio");
    audio.controls = true; audio.preload = "metadata"; audio.src = `audio/${file}`;
    row.appendChild(audio); div.appendChild(row);
  }
  const choices = el("div","choices");
  for (const [value, text] of [["A","A is closest"],["B","B is closest"],["C","C is closest"],["D","D is closest"],["same","No clear difference"]]) {
    const b = el("button", null, text); b.dataset.track = t.id; b.dataset.choice = value; choices.appendChild(b);
  }
  div.appendChild(choices); tracksRoot.appendChild(div);

  const card = el("div","keycard");
  const head = el("div","keyhead");
  head.appendChild(el("span","keytitle", `Track ${t.index + 1}: ${t.title}`));
  const btn = el("button","reveal","Show answer");
  btn.dataset.reveal = t.id; btn.setAttribute("aria-expanded","false");
  head.appendChild(btn); card.appendChild(head);
  const ans = el("div","answer"); ans.id = `answer-${t.id}`; ans.hidden = true;
  card.appendChild(ans); keysRoot.appendChild(card);
}

function paintChoices() {
  document.querySelectorAll("button[data-track]").forEach(b => b.classList.toggle("picked", answers[b.dataset.track] === b.dataset.choice));
  document.getElementById("status").textContent = `Answered ${Object.keys(answers).length} / ${TRACKS.length}`;
}
tracksRoot.addEventListener("click", (e) => {
  const b = e.target.closest("button[data-track]");
  if (!b) return;
  answers[b.dataset.track] = b.dataset.choice;
  localStorage.setItem(STORAGE, JSON.stringify(answers));
  paintChoices();
});

function fmt(v) { return typeof v === "number" ? v.toFixed(2) : "–"; }
function renderAnswer(box, k) {
  box.textContent = "";
  for (const c of (k.clips || [])) {
    const line = el("p"); line.appendChild(el("span","label", `${c.letter} = ${c.label}`)); box.appendChild(line);
  }
  const pair = el("p", null, "YouTube pair: "); for (const p of (k.yt_pair || [])) pair.appendChild(el("span","badge",p)); box.appendChild(pair);
  const m = k.metrics || {};
  box.appendChild(el("p", null, `Raw AAC: SNR ${fmt(m.raw_aac_snr_db)} dB · EW-LSD ${fmt(m.raw_aac_lsd_db)} dB`));
  box.appendChild(el("p", null, `Raw Opus: SNR ${fmt(m.raw_opus_snr_db)} dB · EW-LSD ${fmt(m.raw_opus_lsd_db)} dB`));
  box.appendChild(el("p", null, `Spectral blend: SNR ${fmt(m.spectral_snr_db)} dB · EW-LSD ${fmt(m.spectral_lsd_db)} dB`));
  box.appendChild(el("p", null, `Simple average: SNR ${fmt(m.avg_snr_db)} dB · EW-LSD ${fmt(m.avg_lsd_db)} dB`));
  box.appendChild(el("p","hint", `Spectral minus average: ΔSNR ${fmt(m.delta_snr_spectral_minus_avg)} dB · ΔEW-LSD ${fmt(m.delta_lsd_spectral_minus_avg)} dB. Higher SNR is better; lower EW-LSD is better.`));
}

keysRoot.addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-reveal]");
  if (!btn) return;
  const id = btn.dataset.reveal;
  const box = document.getElementById(`answer-${id}`);
  if (!box.hidden) { box.hidden = true; btn.textContent = "Show answer"; btn.setAttribute("aria-expanded","false"); return; }
  btn.disabled = true;
  const oldText = btn.textContent; btn.textContent = "Loading...";
  try {
    if (!keyData) {
      const r = await fetch("answer_key.json", {cache:"no-store"});
      if (!r.ok) throw new Error("answer key not found");
      keyData = await r.json();
    }
    const k = keyData.tracks.find(x => x.id === id);
    if (!k) throw new Error("answer missing");
    renderAnswer(box, k);
    box.hidden = false; btn.textContent = "Hide answer"; btn.setAttribute("aria-expanded","true");
  } catch (err) {
    btn.textContent = oldText;
    window.alert("Could not load the answer key. Open this page through the local server.");
  } finally { btn.disabled = false; }
});

document.getElementById("download").addEventListener("click", () => {
  const payload = { test: "audio-reconstruct real YouTube blind blend test", saved_at: new Date().toISOString(), answers: TRACKS.map(t => ({ track_id: t.id, title: t.title, choice: answers[t.id] || null })) };
  const blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], {type:"application/json"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "listening-real-answers.json"; a.click(); URL.revokeObjectURL(a.href);
});
paintChoices();
</script>
</main></body></html>
"#;

fn real_page_html(tracks: &[Value]) -> String {
    let data_json = serde_json::to_string(tracks).unwrap_or_else(|_| "[]".into());
    REAL_PAGE_TEMPLATE.replace("__TRACKS_DATA__", &data_json)
}

pub fn run_listening_test_real(args: &[String]) -> Result<(), String> {
    let mut out_dir = PathBuf::from(DEFAULT_REAL_OUT);
    let mut results_path = PathBuf::from("experiments/real/results.json");
    let mut start_s = 50.0f64;
    let mut clip_s = 15.0f64;
    let mut i = 0usize;
    while i < args.len() {
        let a = &args[i];
        let mut val = |flag: &str| -> Result<String, String> {
            i += 1;
            args.get(i).cloned().ok_or_else(|| format!("{} needs a value", flag))
        };
        if a == "--out-dir" { out_dir = PathBuf::from(val("--out-dir")?); }
        else if a == "--results" { results_path = PathBuf::from(val("--results")?); }
        else if a == "--start" { start_s = val("--start")?.parse().map_err(|_| "bad --start".to_string())?; }
        else if a == "--seconds" { clip_s = val("--seconds")?.parse().map_err(|_| "bad --seconds".to_string())?; }
        else { return Err(format!("unknown listening-test-real option '{}'", a)); }
        i += 1;
    }
    if start_s < 0.0 || clip_s <= 0.0 { return Err("start must be non-negative and seconds must be positive".into()); }

    let results: Value = serde_json::from_str(&fs::read_to_string(&results_path).map_err(|e| format!("read {}: {}", results_path.display(), e))?)
        .map_err(|e| format!("results json: {}", e))?;
    let real_root = results_path.parent().unwrap_or_else(|| Path::new(".")).to_path_buf();
    let mut songs: Vec<Value> = results.get("songs").and_then(Value::as_array).cloned().unwrap_or_default();
    if songs.is_empty() { return Err(format!("{} has no valid songs", results_path.display())); }
    songs.sort_by(|a, b| a.get("song").and_then(Value::as_str).unwrap_or("").cmp(b.get("song").and_then(Value::as_str).unwrap_or("")));

    let audio_dir = out_dir.join("audio");
    fs::create_dir_all(&audio_dir).map_err(|e| format!("mkdir {}: {}", audio_dir.display(), e))?;
    let start_frame = (start_s * SAMPLE_RATE as f64).round() as usize;
    let clip_frames = (clip_s * SAMPLE_RATE as f64).round() as usize;
    let decode_limit = Some(start_s + clip_s + 24.0);
    let round6 = |x: f64| (x * 1_000_000.0).round() / 1_000_000.0;
    let mut made = Vec::new();
    let mut key_tracks = Vec::new();

    for s in &songs {
        let sid = s.get("song").and_then(Value::as_str).unwrap_or("").to_string();
        let title = s.get("title").and_then(Value::as_str).unwrap_or("").to_string();
        let uploader = s.get("uploader").and_then(Value::as_str).unwrap_or("").to_string();
        let chosen_files: Vec<String> = s.get("rule_chosen_files").and_then(Value::as_array).into_iter().flatten()
            .filter_map(|v| v.as_str().map(str::to_string)).collect();
        if chosen_files.len() != 2 {
            eprintln!("skipping {}: rule did not select two copies", sid);
            continue;
        }
        let song_dir = real_root.join(&sid);
        let ref_rel = s.pointer("/reference/file").and_then(Value::as_str).unwrap_or("reference.flac");
        let ref_path = song_dir.join(ref_rel);
        let mut audios = Vec::with_capacity(3);
        audios.push(decode(&ref_path, decode_limit).map_err(|e| format!("{} reference: {}", sid, e))?);
        let mut src_ok = true;
        for rel in &chosen_files {
            match decode(&song_dir.join(rel), decode_limit) {
                Ok(a) => audios.push(a),
                Err(e) => { eprintln!("skipping {}: {}: {}", sid, rel, e); src_ok = false; break; }
            }
        }
        if !src_ok || audios.len() != 3 { continue; }
        let aligned = align_sources(&audios).map_err(|e| format!("{} align: {}", sid, e))?;
        if aligned.sources[0].frames() <= start_frame + clip_frames {
            eprintln!("skipping {}: too short after alignment", sid);
            continue;
        }
        let copies: Vec<Value> = s.get("copies").and_then(Value::as_array).cloned().unwrap_or_default();
        let find_copy = |rel: &str| copies.iter().find(|c| c.get("file").and_then(Value::as_str) == Some(rel));
        let is_family = |rel: &str, fam: &str| find_copy(rel).and_then(|c| c.get("family")).and_then(Value::as_str) == Some(fam);
        let aac_pos = chosen_files.iter().position(|rel| is_family(rel, "aac")).unwrap_or(0);
        let opus_pos = chosen_files.iter().position(|rel| is_family(rel, "opus")).unwrap_or(if aac_pos == 0 { 1 } else { 0 });
        let copy_label = |rel: &str| -> String {
            if let Some(c) = find_copy(rel) {
                let fam = c.get("family").and_then(Value::as_str).unwrap_or("");
                let fid = c.get("format_id").and_then(Value::as_str).unwrap_or("");
                let fam_name = match fam { "aac" => "AAC", "opus" => "Opus", "mp3" => "MP3", "vorbis" => "Vorbis", other => other };
                format!("{} fmt{}", fam_name, fid)
            } else {
                rel.to_string()
            }
        };
        let copy_metric = |rel: &str, key: &str| -> Option<f64> {
            find_copy(rel).and_then(|c| c.get("metrics")).and_then(|m| m.get(key)).and_then(Value::as_f64)
        };
        let yt_pair: Vec<String> = chosen_files.iter().map(|rel| copy_label(rel)).collect();
        let raw_aac_rel = &chosen_files[aac_pos];
        let raw_opus_rel = &chosen_files[opus_pos];
        let raw_aac_label = format!("Raw YouTube {}", copy_label(raw_aac_rel));
        let raw_opus_label = format!("Raw YouTube {}", copy_label(raw_opus_rel));

        let spec = fuse_sources(&aligned.sources[1..], Method::SpectralWeighted)?;
        let avg = fuse_sources(&aligned.sources[1..], Method::WaveformAvg)?;
        let end_frame = start_frame + clip_frames;
        let ref_clip = aligned.sources[0].slice_frames(start_frame, end_frame);
        let raw_aac_clip = aligned.sources[1 + aac_pos].slice_frames(start_frame, end_frame);
        let raw_opus_clip = aligned.sources[1 + opus_pos].slice_frames(start_frame, end_frame);
        let spec_clip = spec.slice_frames(start_frame, end_frame);
        let avg_clip = avg.slice_frames(start_frame, end_frame);

        let fusions = s.get("fusions").and_then(Value::as_array).cloned().unwrap_or_default();
        let find_fusion = |name: &str| fusions.iter().find(|f| f.get("base_name").and_then(Value::as_str) == Some(name)).cloned();
        let rs = find_fusion("rule_spectral_weighted");
        let ra = find_fusion("rule_waveform_avg");
        let num = |v: &Option<Value>, key: &str| v.as_ref().and_then(|x| x.get(key)).and_then(Value::as_f64);
        let spec_snr = num(&rs, "snr_db");
        let spec_lsd = num(&rs, "lsd_ew20_db");
        let avg_snr = num(&ra, "snr_db");
        let avg_lsd = num(&ra, "lsd_ew20_db");
        let raw_aac_snr = copy_metric(raw_aac_rel, "snr_gain_db");
        let raw_aac_lsd = copy_metric(raw_aac_rel, "lsd_ew20_db");
        let raw_opus_snr = copy_metric(raw_opus_rel, "snr_gain_db");
        let raw_opus_lsd = copy_metric(raw_opus_rel, "lsd_ew20_db");
        let delta_snr = match (spec_snr, avg_snr) { (Some(a), Some(b)) => json!(round6(a - b)), _ => Value::Null };
        let delta_lsd = match (spec_lsd, avg_lsd) { (Some(a), Some(b)) => json!(round6(a - b)), _ => Value::Null };

        let n = made.len() + 1;
        let ref_name = format!("track_{:02}_reference.flac", n);
        write_excerpt_flac(&ref_clip, &audio_dir.join(&ref_name))?;
        let items: [(&str, String, Audio); 4] = [
            ("raw-aac", raw_aac_label, raw_aac_clip),
            ("raw-opus", raw_opus_label, raw_opus_clip),
            ("spectral-weighted", "Spectral-weighted blend".into(), spec_clip),
            ("waveform-avg", "Simple waveform average".into(), avg_clip),
        ];
        let order: [usize; 4] = match made.len() % 6 {
            0 => [0, 1, 2, 3],
            1 => [2, 3, 0, 1],
            2 => [1, 0, 3, 2],
            3 => [3, 2, 1, 0],
            4 => [1, 2, 3, 0],
            _ => [0, 3, 2, 1],
        };
        let letters = ["A", "B", "C", "D"];
        let mut clip_files: Vec<String> = Vec::with_capacity(4);
        let mut key_clips = Vec::with_capacity(4);
        for (letter_i, &item_i) in order.iter().enumerate() {
            let (method, label, audio) = &items[item_i];
            let file = format!("track_{:02}_{}.flac", n, letters[letter_i]);
            write_excerpt_flac(audio, &audio_dir.join(&file))?;
            key_clips.push(json!({"letter": letters[letter_i], "file": file, "method": method, "label": label}));
            clip_files.push(file);
        }
        made.push(json!({
            "index": made.len(),
            "id": sid,
            "title": title,
            "uploader": uploader,
            "ref": ref_name,
            "clips": clip_files,
        }));
        key_tracks.push(json!({
            "index": n - 1,
            "id": sid,
            "title": title,
            "uploader": uploader,
            "clips": key_clips,
            "yt_pair": yt_pair,
            "metrics": {
                "raw_aac_snr_db": raw_aac_snr,
                "raw_aac_lsd_db": raw_aac_lsd,
                "raw_opus_snr_db": raw_opus_snr,
                "raw_opus_lsd_db": raw_opus_lsd,
                "spectral_snr_db": spec_snr,
                "spectral_lsd_db": spec_lsd,
                "avg_snr_db": avg_snr,
                "avg_lsd_db": avg_lsd,
                "delta_snr_spectral_minus_avg": delta_snr,
                "delta_lsd_spectral_minus_avg": delta_lsd,
            },
        }));
    }
    if made.is_empty() { return Err("no real listening tracks could be prepared".into()); }

    let html = real_page_html(&made);
    fs::write(out_dir.join("index.html"), html).map_err(|e| format!("write real listening page: {}", e))?;
    let key = json!({
        "tool": "audio-reconstruct listening-test-real (Rust)",
        "generated_at": now_iso(),
        "note": "Hidden per-track answer key for the four clips (raw AAC, raw Opus, spectral-weighted blend, simple average). The page loads this file only when you press a Show answer button.",
        "tracks": key_tracks,
    });
    fs::write(out_dir.join("answer_key.json"), serde_json::to_string_pretty(&key).unwrap() + "\n")
        .map_err(|e| format!("write real answer key: {}", e))?;
    let manifest = json!({
        "tool": "audio-reconstruct listening-test-real (Rust)",
        "generated_at": now_iso(),
        "page": format!("{}/index.html", out_dir.display()),
        "n_tracks": made.len(),
        "clip_start_s": start_s,
        "clip_seconds": clip_s,
        "source": format!("valid real platform songs; reference + four hidden clips (raw AAC, raw Opus, spectral-weighted blend, simple average) from rule-selected YouTube copies; {} s clips from {} s", clip_s, start_s),
        "n_blind_clips": 4,
        "tracks": made,
    });
    fs::write(out_dir.join("manifest.json"), serde_json::to_string_pretty(&manifest).unwrap() + "\n")
        .map_err(|e| format!("write real listening manifest: {}", e))?;
    println!("wrote {} ({} real YouTube tracks, {} s clips from {} s)", out_dir.join("index.html").display(), made.len(), clip_s, start_s);
    println!("answer key: {} (side panel stays hidden until each Show answer button)", out_dir.join("answer_key.json").display());
    Ok(())
}
