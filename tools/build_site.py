#!/usr/bin/env python3
"""Build the static WaveLoom site under docs/ from sanitized data JSON and paper.md.

Safety rules enforced here:
- <audio> elements are emitted only on audio.html.
- No real-song audio files are referenced.
- No external network assets (fonts, scripts, styles) are referenced.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
GH = "https://github.com/AlecMcCutcheon/waveloom/blob/main/"
README_URL = "https://github.com/AlecMcCutcheon/waveloom"

NAV = [
    ("index.html", "Home"),
    ("paper.html", "Paper"),
    ("experiments.html", "Experiments"),
    ("spectrograms.html", "Spectrograms"),
    ("data.html", "Data"),
    ("audio.html", "Audio"),
    ("reviews.html", "Agent reviews"),
    ("open-questions.html", "Open questions"),
]

SONG_ORDER = ["9f0iRfOBb6A", "OrhLn2XjMa8", "RJzS9DuzalA", "U0jcdVHbgcM", "V2uscv1zIds", "Y9CSY2Yu94Q"]


def load(rel: str):
    return json.loads((DOCS / rel).read_text(encoding="utf-8"))


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt(value, digits=2, dash="—") -> str:
    if value is None:
        return dash
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return dash


def signed(value, digits=3, dash="—") -> str:
    if value is None:
        return dash
    try:
        v = float(value)
    except (TypeError, ValueError):
        return dash
    return f"{v:+.{digits}f}"


def pct_num(p: float) -> str:
    return f"{p:.0f}" if p >= 10 else f"{p:.1f}"


def pct_phrase(change) -> str:
    if not change or change.get("pct") is None:
        return "—"
    p = float(change["pct"])
    direction = change.get("direction", "")
    if p < 0.05 or direction == "same":
        return "about the same"
    return f"{pct_num(p)}% {direction}"


def pct_badge(change) -> str:
    text = pct_phrase(change)
    if text in ("—", "about the same"):
        return f'<span class="muted">{esc(text)}</span>'
    cls = "kept" if change.get("direction") == "less" else "negative"
    return f'<span class="badge {cls} no-dot">{esc(text)}</span>'


def badge(text: str, cls: str | None = None) -> str:
    c = cls if cls is not None else status_class(text)
    return f'<span class="badge {esc(c)}">{esc(text)}</span>'


def status_class(text: str) -> str:
    t = (text or "").lower()
    if t.startswith("addressed") or t.startswith("kept") or t.startswith("shipped") or t.startswith("measured") or t == "addressed":
        return "kept"
    if t.startswith("partly"):
        return "partly"
    if t.startswith("open"):
        return "open"
    if t.startswith("noted") or t.startswith("acknowledged") or t.startswith("shelved"):
        return "shelved"
    if t.startswith("study") or t.startswith("baseline") or t.startswith("measurement"):
        return "study"
    if t.startswith("exploratory") or t.startswith("planned"):
        return "exploratory"
    if t.startswith("negative") or t.startswith("raw"):
        return "negative"
    return ""


def sev_badge(sev: str) -> str:
    s = (sev or "").lower()
    cls = {"high": "sev-high", "medium": "sev-medium", "low": "sev-low"}.get(s, "")
    return f'<span class="badge {cls}">{esc(s or "n/a")}</span>'


def details(summary: str, body: str, open_: bool = False) -> str:
    op = " open" if open_ else ""
    return f'<details{op}><summary>{esc(summary)}</summary><div class="details-body">{body}</div></details>'


def table(headers, rows, cls="", caption=None, numeric_from=1) -> str:
    """headers: list of (label, is_numeric). rows: list of lists of already-safe HTML strings."""
    cap = f"<caption>{caption}</caption>" if caption else ""
    num_attr = ' class="num"'
    th = "".join(
        f'<th scope="col"{num_attr if is_num else ""}>{label}</th>'
        for label, is_num in headers
    )
    body = []
    for row in rows:
        cells = []
        for i, cell in enumerate(row):
            is_num = headers[i][1] if i < len(headers) else False
            cells.append(f'<td{num_attr if is_num else ""}>{cell}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="table-wrap"><table class="{cls}">{cap}<thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def fix_link(href: str) -> str:
    if not href:
        return "#"
    if href.endswith(".html") or ".html#" in href or href.startswith("#") or href.startswith("http://") or href.startswith("https://"):
        return href
    if href.startswith("../"):
        return GH + href[3:]
    return GH + href


def slugify(text: str) -> str:
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return text or "section"


# --------------------------------------------------------------- markdown
def md_inline(text: str) -> str:
    # preserve inline code spans first
    codes: list[str] = []

    def stash(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash, text)
    text = esc(text)
    text = re.sub(r"&lt;(https?://[^\s&]+)&gt;", r'<a href="\1">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{esc(m.group(2))}">{m.group(1)}</a>', text)
    for i, code in enumerate(codes):
        text = text.replace(f"\x00{i}\x00", f"<code>{esc(code)}</code>")
    return text


def md_to_html(md: str):
    lines = md.replace("\r\n", "\n").split("\n")
    out = []
    toc = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        # code fence
        if line.strip().startswith("```"):
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + esc("\n".join(buf)) + "</code></pre>")
            continue
        # heading with optional {#id}
        m = re.match(r"^(#{1,4})\s+(.*?)(?:\s+\{#([A-Za-z0-9_-]+)\})?\s*$", line)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            hid = m.group(3) or slugify(text)
            if level == 1:
                # title is rendered by the page header; skip it in the body
                i += 1
                continue
            anchor = f'<a class="anchor-link" href="#{hid}" aria-label="Link to this section">#</a>'
            out.append(f"<h{level} id=\"{hid}\">{md_inline(text)}{anchor}</h{level}>")
            if level in (2, 3):
                toc.append((level, hid, re.sub(r"`([^`]*)`", r"\1", text)))
            i += 1
            continue
        # horizontal rule
        if re.match(r"^\s*---+\s*$", line):
            out.append("<hr>")
            i += 1
            continue
        # table
        if line.strip().startswith("|") and i + 1 < n and re.match(r"^\s*\|?[\s:|-]+\|?\s*$", lines[i + 1]) and "-" in lines[i + 1]:
            def cells(row):
                row = row.strip()
                if row.startswith("|"):
                    row = row[1:]
                if row.endswith("|"):
                    row = row[:-1]
                return [c.strip() for c in re.split(r"(?<!\\)\|", row)]
            headers = cells(line)
            aligns = cells(lines[i + 1])
            numeric = [a.strip().endswith(":") for a in aligns]
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                row = cells(lines[i])
                row += [""] * (len(headers) - len(row))
                rows.append(row[: len(headers)])
                i += 1
            out.append(table(list(zip([md_inline(h) for h in headers], numeric)),
                             [[md_inline(c) for c in r] for r in rows]))
            continue
        # blockquote
        if line.startswith(">"):
            buf = []
            while i < n and lines[i].startswith(">"):
                buf.append(re.sub(r"^>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote><p>" + md_inline(" ".join(buf)) + "</p></blockquote>")
            continue
        # lists
        m_ul = re.match(r"^\s*[-*]\s+(.*)$", line)
        m_ol = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if m_ul or m_ol:
            ordered = bool(m_ol)
            items = []
            while i < n:
                mm = re.match(r"^\s*\d+\.\s+(.*)$", lines[i]) if ordered else re.match(r"^\s*[-*]\s+(.*)$", lines[i])
                if mm:
                    items.append(mm.group(1).strip())
                    i += 1
                elif lines[i].startswith("  ") and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip()
                    i += 1
                else:
                    break
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{md_inline(it)}</li>" for it in items) + f"</{tag}>")
            continue
        # paragraph
        buf = []
        while i < n and lines[i].strip() and not lines[i].strip().startswith("```") \
                and not re.match(r"^#{1,4}\s", lines[i]) and not lines[i].strip().startswith("|") \
                and not re.match(r"^\s*[-*]\s+", lines[i]) and not re.match(r"^\s*\d+\.\s+", lines[i]) \
                and not lines[i].startswith(">") and not re.match(r"^\s*---+\s*$", lines[i]):
            buf.append(lines[i].strip())
            i += 1
        if buf:
            out.append("<p>" + md_inline(" ".join(buf)) + "</p>")
        else:
            i += 1
    return "\n".join(out), toc


# ----------------------------------------------------------------- layout
BRAND_SVG = (
    '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
    '<path d="M1.5 12c2.4-6.2 4.6-6.2 7 0s4.6 6.2 7 0 4.6-6.2 7 0" fill="none" stroke="#7ef0c4" stroke-width="2.1" stroke-linecap="round"/>'
    '<path d="M1.5 17.2c2.4-3.8 4.6-3.8 7 0s4.6 3.8 7 0 4.6-3.8 7 0" fill="none" stroke="#7fb8ff" stroke-width="1.6" stroke-linecap="round" opacity=".75"/>'
    "</svg>"
)
FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='7' fill='%23070b12'/%3E"
    "%3Cpath d='M4 16c3-8 6-8 9 0s6 8 9 0 6-8 6 0' fill='none' stroke='%2334d399' stroke-width='2.5' stroke-linecap='round'/%3E"
    "%3C/svg%3E"
)


def layout(page: str, title: str, description: str, body: str) -> str:
    current_attr = ' aria-current="page"'
    nav = "".join(
        f'<a href="{href}"{current_attr if href == page else ""}>{label}</a>'
        for href, label in NAV
    )
    full_title = "WaveLoom · " + title if page != "index.html" else "WaveLoom · " + title
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="theme-color" content="#070b12">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website">
<link rel="icon" href="{FAVICON}">
<link rel="stylesheet" href="assets/style.css">
<script src="assets/charts.js" defer></script>
<script src="assets/app.js" defer></script>
</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="index.html" aria-label="WaveLoom home">
      <span class="brand-mark">{BRAND_SVG}</span>
      <span>WaveLoom</span><span class="brand-sub">research atlas</span>
    </a>
    <nav class="site-nav" aria-label="Main navigation">{nav}</nav>
  </div>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
  <div class="wrap">
    <div class="footer-grid">
      <div>
        <h4>WaveLoom</h4>
        <p>Open research on algorithmic audio reconstruction: can several lossy copies of the same audio become closer to the original? We publish the wins, the failures and the data.</p>
        <p class="no-audio-notice"><span class="dot" aria-hidden="true"></span>No copyrighted audio is hosted on this site.</p>
      </div>
      <div>
        <h4>Explore</h4>
        <ul>
          <li><a href="paper.html">Research paper</a></li>
          <li><a href="experiments.html">Experiment timeline</a></li>
          <li><a href="spectrograms.html">Spectrogram gallery</a></li>
          <li><a href="data.html">Data and definitions</a></li>
          <li><a href="audio.html">Synthetic audio only</a></li>
          <li><a href="reviews.html">Agent reviews</a></li>
          <li><a href="open-questions.html">Limits and retests</a></li>
        </ul>
      </div>
      <div>
        <h4>Licenses and source</h4>
        <ul>
          <li>Code: <a href="{GH}LICENSE">MIT</a></li>
          <li>Text, charts, data: <a href="{GH}LICENSE-CONTENT">CC BY 4.0</a></li>
          <li>Synthetic audio: <a href="{GH}LICENSE-AUDIO">CC0 1.0</a></li>
          <li><a href="{README_URL}">github.com/AlecMcCutcheon/waveloom</a></li>
          <li><a href="{GH}research/paper.md">Paper source (Markdown)</a></li>
        </ul>
      </div>
    </div>
    <div class="footer-bottom">
      <span>© 2026 Alec McCutcheon · WaveLoom</span>
      <span>Derived images and numbers only for real songs · synthetic audio only</span>
    </div>
  </div>
</footer>
</body>
</html>
"""


# --------------------------------------------------------------- helpers
def progression_table_rows(prog):
    rows = []
    for p in prog:
        rows.append([
            esc(p["short"]), badge(p["status"]), esc(p["window"]),
            fmt(p["snr_db"]), fmt(p["lsd_ew20_db"], 3),
            signed(p["delta_snr_db"], 3), signed(p["delta_lsd_db"], 4),
        ])
    return rows


def progression_details():
    prog = SUMMARY["progression"]
    rows = progression_table_rows(prog)
    tbl = table(
        [("Method", False), ("Status", False), ("Window", False), ("Mean SNR dB", True),
         ("Mean EW-LSD dB", True), ("Δ SNR vs rule", True), ("Δ EW-LSD vs rule", True)],
        rows, cls="table-compact",
        caption="All rows are means over the six real songs unless the window says 30 s clip. The refblend row uses its own 30 s rule baseline (20.986 / 0.465 dB).",
    )
    return details("Data table for the progression chart", tbl)


def lowband_sweep_rows(lb):
    rows = []
    for v in lb["variants"]:
        vid = v["id"]
        if vid == "base":
            label = "Rule blend (baseline)"
            desc = "Frozen rule blend, no raw-AAC low band."
        elif vid.startswith("rawlow_") and vid.count("_") == 1:
            label = f"Raw AAC below {vid.split('_')[1]} Hz"
            desc = "Rule blend everywhere except below the cutoff, where the raw AAC copy is used."
        elif vid == "rawlow_500_w25":
            label = "Raw AAC below 500 Hz, weight 25%"
            desc = "75% rule blend / 25% raw AAC below 500 Hz."
        elif vid == "rawlow_500_w50":
            label = "Raw AAC below 500 Hz, weight 50%"
            desc = "50% rule blend / 50% raw AAC below 500 Hz."
        else:
            label, desc = vid, esc(v.get("description") or "")
        lab = f"<strong>{esc(label)}</strong>" if vid == "rawlow_1000" else esc(label)
        rows.append([
            lab, fmt(v["mean_snr_gain_db"]), fmt(v["mean_lsd_ew20_db"], 3),
            signed(v["delta_snr_db"], 3), signed(v["delta_lsd_db"], 4),
            signed(v["median_delta_snr_db"], 3), signed(v["median_delta_lsd_db"], 4),
            f'{v["both_metric_wins"]}/6',
        ])
    return rows


def paper_toc_html(toc):
    items = []
    for level, hid, text in toc:
        items.append(f'<li><a class="lvl{level}" href="#{hid}">{esc(text)}</a></li>')
    return (
        '<details class="paper-toc" open><summary>Contents</summary>'
        f'<nav aria-label="Paper contents"><ol>{"".join(items)}</ol></nav></details>'
    )


# ------------------------------------------------------------------ pages
def build_index():
    s = SUMMARY
    cards = "".join(
        f'<article class="card metric-card"><span class="kicker">{esc(c["kicker"])}</span>'
        f'<span class="value">{esc(c["value"])}</span><span class="unit">{esc(c["unit"])}</span>'
        f'<p class="detail">{esc(c["detail"])}</p><a class="more" href="{esc(fix_link(c["href"]))}">See the evidence →</a></article>'
        for c in s["cards"]
    )
    findings = "".join(
        f'<article class="card"><h3>{esc(f["title"])}</h3><p>{esc(f["text"])}</p>'
        f'<a class="more" href="{esc(fix_link(f["href"]))}">Read more →</a></article>'
        for f in s["findings"]
    )
    prog_legend = (
        '<div class="chart-legend">'
        '<span><i class="swatch round" style="background:#34d399"></i>Kept baseline</span>'
        '<span><i class="swatch round" style="background:#60a5fa"></i>Raw copy / study</span>'
        '<span><i class="swatch round" style="background:#fbbf24"></i>Exploratory</span>'
        '<span><i class="swatch round" style="background:#c084fc"></i>Shelved model</span>'
        '<span><i class="swatch round" style="background:#f87171"></i>Negative</span>'
        '<span><i class="swatch hollow" style="border-radius:1px;transform:rotate(45deg)"></i>Hollow diamond: 30 s clips, not full songs</span>'
        '</div>'
    )
    dg = s.get("digest") or {}
    digest_html = ""
    if dg:
        comp = dg["comparisons"]
        c_real, c_ctrl_rule, c_ctrl_pair, c_open_pair, c_open_rule, c_ctrl_lb, c_open_lb = comp

        comparison_rows = []
        for row in comp:
            comparison_rows.append([
                f'<strong>{esc(row["dataset"])}</strong>',
                esc(row["comparison"]),
                pct_badge(row["waveform"]),
                pct_badge(row["tone"]),
                f'<strong>{esc(row["wins_both"]["text"])}</strong>',
            ])
        comparison_tbl = table(
            [("Test set", False), ("Comparison", False), ("Waveform error", True), ("Tone error", True), ("Won both metrics", True)],
            comparison_rows, cls="table-compact",
            caption="Average change from the stated baseline. Green = less error (better); red = more error (worse). Percentages are converted from mean dB differences; see the method note below.",
        )

        codec_rows = []
        for key, ds_label in [("real", "6 real songs"), ("controlled", "30 controlled tracks"), ("open", f'{s["open_set"]["n_tracks"]} open-license tracks')]:
            c = dg["codecs"][key]
            for row in c["rows"]:
                wf = '<span class="badge kept no-dot">best (baseline)</span>' if row["best_waveform"] else f'{pct_badge(row["waveform_vs_best"])} <span class="small muted">than {esc(c["best_waveform"])}</span>'
                tone = '<span class="badge kept no-dot">best (baseline)</span>' if row["best_tone"] else f'{pct_badge(row["tone_vs_best"])} <span class="small muted">than {esc(c["best_tone"])}</span>'
                codec_rows.append([
                    f'<strong>{esc(ds_label)}</strong> · {esc(row["label"])}',
                    fmt(row["snr_db"], 2),
                    wf,
                    fmt(row["lsd_ew20_db"], 3),
                    tone,
                ])
        codec_tbl = table(
            [("Raw copy", False), ("Mean SNR dB", True), ("Waveform error vs best raw copy", False), ("Mean EW-LSD dB", True), ("Tone error vs best raw copy", False)],
            codec_rows, cls="table-compact",
            caption="Compare raw copies within each test set, not across rows. Values are the study means. Green = lower error than the best raw copy in that column; red = higher error. The waveform baseline is FDK AAC in every set; the tone baseline is Opus for real/controlled and Vorbis for open. Real-song copies are platform AAC and Opus streams; controlled and open copies are direct 128k encodes.",
        )

        ex = dg["extras"]
        wf_vals = [c_real["waveform"]["pct"], c_ctrl_pair["waveform"]["pct"], c_open_pair["waveform"]["pct"]]
        tone_vals = [c_real["tone"]["pct"], c_ctrl_pair["tone"]["pct"], c_open_pair["tone"]["pct"]]
        wf_range = f"{pct_num(min(wf_vals))}–{pct_num(max(wf_vals))}%"
        tone_range = f"{pct_num(min(tone_vals))}–{pct_num(max(tone_vals))}%"
        open_groups = s["open_set"].get("recording_groups", {})
        top3_groups = sum(sorted(open_groups.values(), reverse=True)[:3])
        single_groups = sum(1 for v in open_groups.values() if v == 1)
        open_variants = s["open_set"].get("variants") or {}
        open_fdk_snr = fmt(open_variants["aac_fdk_128"]["snr_db_mean"], 2)
        open_opus_snr = fmt(open_variants["opus_128"]["snr_db_mean"], 2)
        open_vorbis_lsd = fmt(open_variants["vorbis_128"]["lsd_ew20_db_mean"], 3)
        open_opus_lsd = fmt(open_variants["opus_128"]["lsd_ew20_db_mean"], 3)
        yt = dg.get("yt_dlp") or {}
        yt_html = ""
        if yt:
            yt_fmt_rows = []
            for f in yt.get("formats", []):
                yt_fmt_rows.append([
                    f'<strong>{esc(f["group"])}</strong>',
                    f'<code>{esc(f["ids"])}</code>',
                    f'{esc(f["ext"])}; {esc(f["codec"])}',
                    esc(f["bitrate"]),
                    esc(f["note"]),
                ])
            yt_fmt_tbl = table(
                [("Format group", False), ("IDs", False), ("Codec / container", False), ("Typical bitrate", False), ("Note", False)],
                yt_fmt_rows, cls="table-compact",
                caption=f"Native audio formats seen with yt-dlp {yt.get('version', '')} (checked {yt.get('checked_on', '')}). Format IDs and availability vary by video and can change; run yt-dlp -F before downloading.",
            )
            yt_raw_rows = []
            for row in yt.get("raw_single", []):
                yt_raw_rows.append([
                    f'<strong>{esc(row["label"])}</strong>',
                    fmt(row["snr_db"]),
                    fmt(row["lsd_ew20_db"], 3),
                    pct_badge(row["waveform_vs_rule"]),
                    pct_badge(row["tone_vs_rule"]),
                ])
            yt_raw_tbl = table(
                [("Copy", False), ("SNR dB", True), ("EW-LSD dB", True), ("Waveform error vs rule", False), ("Tone error vs rule", False)],
                yt_raw_rows, cls="table-compact",
                caption="Mean over the six real-song tests, full songs. Higher SNR is better; lower EW-LSD is better. Percentages compare average mean error with the frozen rule blend. These are native platform streams, not 128k test encodes.",
            )
            yt_exp_rows = []
            for row in yt.get("expected", []):
                has_blend = row["wins_both"]["n"] > 0
                yt_exp_rows.append([
                    f'<strong>{esc(row["situation"])}</strong>',
                    esc(row["dataset"]),
                    signed(row["snr_db"], 2) if has_blend else "0.00",
                    signed(row["lsd_db"], 3) if has_blend else "0.000",
                    pct_badge(row["waveform"]),
                    pct_badge(row["tone"]),
                    f'<strong>{esc(row["wins_both"]["text"])}</strong>',
                ])
            yt_exp_tbl = table(
                [("Situation", False), ("Test set", False), ("Waveform ΔSNR dB", True), ("Tone ΔEW-LSD dB", True), ("Waveform error", False), ("Tone error", False), ("Won both", False)],
                yt_exp_rows, cls="table-compact",
                caption="Gain of the stated blend over the best single member per metric; positive ΔSNR and negative ΔEW-LSD are better. One copy gives no gain. Controlled and open rows are matched 128k AAC + Opus proxies; the real-song row uses native 140 and 251 streams.",
            )
            batch_bits = []
            for b in dg.get("open_batches", []):
                bp = b["pair"]
                batch_bits.append(
                    f'<li><strong>{esc(b["label"])} ({b["n_groups"]} groups):</strong> AAC + Opus won both on {esc(bp["wins_both"]["text"])}; waveform {pct_phrase(bp["waveform"])} and tone {pct_phrase(bp["tone"])} error than the best member (mean ΔSNR {signed(bp["snr_db"], 2)} dB, mean ΔEW-LSD {signed(bp["lsd_db"], 3)} dB).</li>'
                )
            batch_html = f'<ul class="mb-0">{"".join(batch_bits)}</ul>' if batch_bits else ""
            yt_html = f'''
    <h3 class="mt-2" id="yt-dlp">Using WaveLoom with yt-dlp downloads: what to expect</h3>
    <p>Most people reach WaveLoom with copies they already downloaded. yt-dlp (checked here with version {esc(yt.get("version", ""))}) lists native audio-only streams for most YouTube videos. The useful pair is format <code>140</code> (AAC in M4A, about 128k, 44.1 kHz) and format <code>251</code> (Opus in WebM, about 106–146k, 48 kHz). They are independent encodes from the same upload, so they are the codec pair WaveLoom was built for. Download both as separate files, then pass AAC first and Opus second:</p>
    <pre><code>yt-dlp -f 140 -o "song.fmt140.m4a" "URL"
yt-dlp -f 251 -o "song.fmt251.webm" "URL"
audio-reconstruct blend --config presets/rule-v1.json song.fmt140.m4a song.fmt251.webm --out song.rule.wav</code></pre>
    <p class="table-note">You can also use <code>audio-reconstruct ingest</code>, which downloads several yt-dlp formats and builds a rule report. Only download audio you have the right to use, and follow the platform's terms.</p>
    <h4>Native formats yt-dlp listed</h4>
    {yt_fmt_tbl}
    <p class="table-note">Two test videos showed format IDs <code>139</code>, <code>249</code>, <code>250</code>, <code>140</code>, <code>251</code>, plus DRC copies and muxed video format <code>18</code>. One video also offered 6-channel streams <code>256</code>, <code>258</code>, <code>380</code> and <code>328</code>. Native streams for the six real songs used IDs 139 (48–49k), 140 (128–130k), 249 (47–57k), 250 (63–75k) and 251 (127–146k), so bitrate varies by upload. {esc(yt.get("js_runtime_note", ""))} {esc(yt.get("conversion_note", ""))}</p>
    <h4>Raw yt-dlp copies vs the frozen rule (six real songs)</h4>
    {yt_raw_tbl}
    <h4>Expected gain when you blend two copies</h4>
    {yt_exp_tbl}
    <p class="table-note">The frozen rule uses AAC for the low band and Opus for the upper band. A single copy cannot be blended, so the gain is 0 dB and 0% by definition. WaveLoom is not a general upscaler: if you have only one copy, download the other native format instead of transcoding one copy with <code>-x</code> or <code>--audio-format</code>. Transcoding does not create an independent second encode.</p>
    {batch_html}
    <div class="callout warn">
      <span class="label">Before you rely on a yt-dlp result</span>
      <p>Format lists differ between videos and change over time, so run <code>yt-dlp -F URL</code> first. Prefer plain <code>140</code> and <code>251</code>; DRC rows change dynamics and have not been tested, and high-bitrate 6-channel rows are outside the stereo test setup. Real-song gains are small and come from six songs on one platform. On the {s["open_set"]["n_tracks"]} open-license tracks the AAC + Opus tone gain is confirmed under recording-group clustering, but the waveform gain is not; no blind listening test has checked whether any gain is audible.</p>
    </div>
'''
        extras_html = f'''<div class="card"><ul class="mb-0">
      <li><strong>All five copies vs the frozen pair (six real songs):</strong> {pct_phrase(ex["all_five_vs_rule"]["waveform"])} waveform error and {pct_phrase(ex["all_five_vs_rule"]["tone"])} tone error. More copies pulled the blend down.</li>
      <li><strong>Plain average vs the frozen rule (six real songs):</strong> {pct_phrase(ex["plain_average_vs_rule"]["waveform"])} waveform error but {pct_phrase(ex["plain_average_vs_rule"]["tone"])} tone error. Average favors waveform; the rule favors tone.</li>
      <li><strong>UnCodec best mean variant vs the frozen rule (six real songs):</strong> {pct_phrase(ex["uncodec_best_vs_rule"]["waveform"])} waveform error but {pct_phrase(ex["uncodec_best_vs_rule"]["tone"])} tone error. It did not beat the rule on both metrics and is shelved.</li>
    </ul></div>'''

        digest_html = f'''
<section class="section" id="digest" aria-labelledby="digest-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Plain-language digest</p>
      <h2 id="digest-h">What this is, what we found, and whether it helps</h2>
      <p>Most people read dB slowly, so this section uses percentages. Waveform error measures sample-by-sample closeness to the original; tone error measures closeness of the frequency balance up to 20 kHz. Lower is better for both. Percentages show how each error changes against a named baseline; the full dB tables, confidence intervals and per-track data are linked below.</p>
    </div>
    <div class="callout good">
      <span class="label">Short answer: is it worth using?</span>
      <p><strong>Yes, as a small improvement, when you have an AAC copy and an Opus copy of the same recording.</strong> The frozen rule beat the best single copy on {c_real["wins_both"]["text"]} real songs: {pct_phrase(c_real["waveform"])} waveform error and {pct_phrase(c_real["tone"])} tone error. An AAC + Opus pair like the frozen rule won on {c_ctrl_pair["wins_both"]["text"]} controlled tracks and {c_open_pair["wins_both"]["text"]} open-license tracks (tested as matched 128k copies), with {pct_phrase(c_ctrl_pair["waveform"])} and {pct_phrase(c_open_pair["waveform"])} mean waveform error than the best single member. On the open tracks the tone gain holds under performer grouping, but the mean waveform gain is not confirmed. Do not expect a big jump or a guaranteed win: the generic rule that picks MP3 + Opus did not hold up on open tracks, adding more copies made results worse, and no listening test has checked whether the gain is audible.</p>
    </div>
    <div class="grid grid-3">
      <article class="card metric-card"><span class="kicker">Frozen rule · six real songs</span><span class="value">{pct_phrase(c_real["waveform"])}</span><span class="unit">waveform error vs best copy</span><p class="detail">Tone error {pct_phrase(c_real["tone"])}; won both metrics on {c_real["wins_both"]["text"]}. Six songs from one platform.</p></article>
      <article class="card metric-card"><span class="kicker">AAC + Opus pair · open tracks</span><span class="value">{c_open_pair["wins_both"]["pct"]:.0f}%</span><span class="unit">of open tracks won on both metrics</span><p class="detail">{c_open_pair["wins_both"]["wins"]}/{c_open_pair["wins_both"]["n"]} tracks; {pct_phrase(c_open_pair["waveform"])} waveform error and {pct_phrase(c_open_pair["tone"])} tone error vs the best member. The generic MP3 + Opus rule won both on {c_open_rule["wins_both"]["pct"]:.0f}%.</p></article>
      <article class="card metric-card"><span class="kicker">Raw-AAC low band · failed</span><span class="value">{c_open_lb["wins_both"]["pct"]:.0f}%</span><span class="unit">of open tracks won on both metrics</span><p class="detail">{c_open_lb["wins_both"]["wins"]}/{c_open_lb["wins_both"]["n"]} open tracks and {c_ctrl_lb["wins_both"]["wins"]}/{c_ctrl_lb["wins_both"]["n"]} controlled tracks. On the open set at 1000 Hz it gave {pct_phrase(c_open_lb["waveform"])} waveform error and {pct_phrase(c_open_lb["tone"])} tone error vs the AAC + Opus rule. Not promoted.</p></article>
    </div>

    <h3 class="mt-2">What it is</h3>
    <p>Sometimes you have two saved copies of the same song, compressed by different tools such as AAC and Opus. WaveLoom tests a simple idea: line up the copies, use the stronger parts of each, and blend them into one file. It never sees the lossless original while it blends.</p>
    <p>The production version is the frozen rule: it mixes an AAC copy and an Opus copy. The output is a normal WAV or FLAC file. Everything here is measured against the lossless original; the project does not host copyrighted audio.</p>

    <h3 class="mt-2">What seems true about the reconstruction</h3>
    <div class="grid grid-3">
      <article class="card"><div class="pill-row">{badge("Supported", "kept")}</div><h3>AAC + Opus helps modestly</h3><p>The frozen rule won both metrics on {c_real["wins_both"]["text"]} real songs. The AAC + Opus pair won both on {c_ctrl_pair["wins_both"]["text"]} controlled tracks and {c_open_pair["wins_both"]["text"]} open-license tracks. On average they had {wf_range} less waveform error and {tone_range} less tone error than the best single copy. On the open set, only the tone gain holds under recording-group clustering; the waveform gain does not.</p></article>
      <article class="card"><div class="pill-row">{badge("Supported", "kept")}</div><h3>Codecs fail in different ways</h3><p>No raw codec was best at both. FDK AAC led on mean waveform error in every test set. Opus led mean tone error on the real songs and controlled tracks; on the {s["open_set"]["n_tracks"]} open-license tracks, Vorbis was narrowly lowest ({open_vorbis_lsd} vs {open_opus_lsd} dB EW-LSD for Opus), and these means are outlier-sensitive. Band data from controlled and real songs shows AAC is strong at low frequencies and Opus at high-frequency tone. That gap is what makes blending useful.</p></article>
      <article class="card"><div class="pill-row">{badge("Supported", "kept")}</div><h3>More or bigger is not better</h3><p>On the six real songs, blending all five copies gave {pct_phrase(ex["all_five_vs_rule"]["waveform"])} waveform error than the frozen pair. Plain average trades tone for waveform. The neural model did not beat the rule on both metrics and is shelved.</p></article>
    </div>

    <h3 class="mt-2">Average change in error, across all test sets</h3>
    {comparison_tbl}
    <p class="table-note">Green means less error (better); red means more error (worse). For rule rows, “Won both” means beating the best copy on each metric (the best waveform copy and best tone copy can differ). For low-band rows, it means beating the named rule baseline on both metrics. The six-song low-band result is not in this table: its cutoff was tuned on those same six songs, so it is not fair evidence. Source: <code>docs/data/summary.json</code>.</p>

    <h3 class="mt-2">More results in plain numbers</h3>
    {extras_html}
    <p>The raw-AAC low-band splice failed its fair tests: {c_ctrl_lb["wins_both"]["text"]} both-metric wins on controlled tracks and {c_open_lb["wins_both"]["text"]} on open-license tracks, with {pct_phrase(c_ctrl_lb["waveform"])} waveform error on controlled tracks and {pct_phrase(c_open_lb["waveform"])} on open tracks. It stays out of production.</p>

    <h3 class="mt-2" id="codec-differences">Encoding differences: no codec is best at both</h3>
    <p>Different codecs fail in different ways. FDK AAC has the lowest mean waveform error in every test set. On mean tone error, Opus is best on the six real songs and 30 controlled tracks, while Vorbis is narrowly best on the {s["open_set"]["n_tracks"]} open-license tracks ({open_vorbis_lsd} dB vs {open_opus_lsd} dB EW-LSD for Opus). The encoder matters too: FDK AAC and ffmpeg AAC behave differently. These differences are what give blending something to work with, and no single copy is best at both.</p>
    {codec_tbl}
    <p class="table-note">Green = best raw copy in that test set; red = more error than the best raw copy. Compare copies within a test set, not across rows, and do not compare percentages across test sets. Each percentage converts the dB gap between that copy's mean and the best mean in the same column and test set (waveform: 10^(SNR gap/10) − 1; tone: 10^(EW-LSD gap/20) − 1). Waveform percentages are energy ratios from SNR: a 3 dB SNR gap is about 100% more waveform error, and an 8 dB gap is about 530% more. That is why the open-set waveform gaps look large: FDK AAC mean SNR is {open_fdk_snr} dB while Opus is {open_opus_snr} dB, and a few sparse tracks have very low Opus SNR. Tone percentages are spectral-error ratios from EW-LSD: EW-LSD near 0.3 dB is about 3.5% spectral-amplitude error, so a 0.06 dB gap is about 0.7%. The open-set tone ranking is close and outlier-sensitive: Vorbis mean EW-LSD is {open_vorbis_lsd} dB and Opus is {open_opus_lsd} dB, but both means are pulled by a few tracks. These rows describe raw-copy means, not a typical result for one song.</p>
{yt_html}
    <div class="callout warn">
      <span class="label">What is not proven</span>
      <p>These are metric results, not listening results. No blind listening test has run, so we cannot say whether the change is audible. The six real songs come from one platform. The {s["open_set"]["n_tracks"]} open-license tracks form {s["open_set"].get("n_groups", 0)} recording groups, with {top3_groups} tracks from three groups and {single_groups} groups contributing one track. On that set, the AAC + Opus tone gain holds under recording-group clustering, but its mean waveform gain is not confirmed (the group interval includes zero). The generic MP3 + Opus rule won both metrics on {c_open_rule["wins_both"]["text"]}; its mean SNR gain is not confirmed, and its small mean tone gain is not robust once tracks from the same performer are grouped. A few sparse tracks where one copy is much weaker than the best copy pull the mean down; median track SNR still gains. Treat the gains as modest, and test on your own files before relying on them.</p>
    </div>

    <details>
      <summary>How the percentages are calculated</summary>
      <div class="details-body">
        <p>Waveform error is the energy left after matching gain, so it tracks sample-level closeness. SNR in dB compares that error energy with the reference. Percent change = 1 − 10^(ΔSNR/10) for a gain, or the ratio minus 1 for a loss. A +1 dB SNR gain is about 21% less waveform error energy.</p>
        <p>Tone error is EW-LSD up to 20 kHz, an energy-weighted spectral distance. Percent change = 1 − 10^(ΔEW-LSD/20) for a drop, or the ratio minus 1 for a rise. It is the change in the spectral-error scale implied by EW-LSD, not a new ear-based score.</p>
        <p>All percentages here convert the reported mean dB differences. They are not averages of per-track percentages. dB values, confidence intervals and per-track rows remain in the tables and JSON.</p>
      </div>
    </details>
    <p><a class="btn btn-ghost" href="experiments.html#open-set">Open-set tables</a> <a class="btn btn-ghost" href="experiments.html#low-band">Low-band tables</a> <a class="btn btn-ghost" href="paper.html">Read the paper</a></p>
  </div>
</section>'''

    body = f"""
<section class="hero">
  <div class="wrap">
    <p class="eyebrow">WaveLoom · research atlas of algorithmic audio reconstruction</p>
    <h1>Several lossy copies. <span class="grad">One closer signal.</span></h1>
    <p class="lead">Can copies encoded by different codecs be combined into something closer to the lost original? We test that idea, show where it fails, and publish the data. This site shows metrics, charts and spectrograms for copyrighted test songs; it does not host their audio.</p>
    <div class="hero-actions">
      <a class="btn btn-primary" href="#digest">Read the short version in %</a>
      <a class="btn btn-ghost" href="paper.html">Read the paper</a>
      <a class="btn btn-ghost" href="experiments.html">See the experiments</a>
      <a class="btn btn-ghost" href="spectrograms.html">View spectrograms</a>
    </div>
    <div class="hero-meta">
      <span><i class="dot" aria-hidden="true"></i>6 real songs · 30 controlled tracks · {s["open_set"]["n_tracks"]} open-license tracks</span>
      <span><i class="dot blue" aria-hidden="true"></i>Frozen rule blend in production</span>
      <span><i class="dot violet" aria-hidden="true"></i>Neural model shelved</span>
      <span><i class="dot amber" aria-hidden="true"></i>Raw-AAC low band: failed held-out and open tests</span>
    </div>
  </div>
</section>

{digest_html}

<section class="section" aria-labelledby="numbers">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Technical headline numbers</p>
      <h2 id="numbers">What the evidence says now</h2>
      <p>The plain-language digest above uses percentages. These cards keep the raw dB numbers for readers who want them. Every number links to its table. Most results are a mean over six real songs from one platform, so treat them as a small sample, not a law.</p>
    </div>
    <div class="grid grid-4">{cards}</div>
  </div>
</section>

<section class="section" aria-labelledby="progression">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Progression</p>
      <h2 id="progression">From raw copies to band hybrids</h2>
      <p>Each point is a method generation. The story is not a straight line: simple averaging wins SNR, the frozen rule wins tone, a neural model lost, and the best lead came from mixing the raw AAC copy, not the model.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">Mean SNR gain vs tone error, six real songs</p>
        <p class="figure-sub">Full-song rows · dashed cross = rule baseline · up and right is better</p>
      </div>
      <div class="chart" data-chart="progression" data-src="data/summary.json">
        <p class="chart-fallback">Chart needs JavaScript. The data table below lists every method, status and metric.</p>
      </div>
      {prog_legend}
      <figcaption><strong>How to read it:</strong> x is waveform accuracy (SNR, higher is better); y is tone error (EW-LSD ≤20 kHz, logarithmic, lower is better, so low values sit at the top). The log axis spreads the tight cluster near 0.55 dB so methods that differ by hundredths of a dB stay visible. The hollow diamond is the reference-free <code>refblend</code> selector, which used 30 s clips from 30 s instead of full songs and is not directly comparable. Values in the <a href="data.html">data files</a>; source: <code>experiments/real/results.json</code>, <code>experiments/studies/</code>, <code>research/experiments/low-band-results.json</code>.</figcaption>
    </figure>
    {progression_details()}
  </div>
</section>

<section class="section" aria-labelledby="latest">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Latest finding · held-out test</p>
      <h2 id="latest">Raw AAC lows failed the held-out test</h2>
      <p>On the six real songs, replacing the rule blend below 1000 Hz with raw AAC gave +{fmt(s["low_band"]["delta_snr_db"], 3)} dB SNR and {fmt(s["low_band"]["delta_lsd_db"], 4)} dB EW-LSD, with {s["low_band"]["wins_both"]}/6 songs winning both. That cutoff was tuned on the same six songs. On 30 controlled tracks the predeclared 1000 Hz variant lost on both metrics: ΔSNR {fmt(s["low_band_heldout"]["delta_snr_db"], 2)} dB (track-clustered 95% CI {fmt(s["low_band_heldout"]["delta_snr_ci95"][0], 2)} to {fmt(s["low_band_heldout"]["delta_snr_ci95"][1], 2)}), ΔEW-LSD +{fmt(s["low_band_heldout"]["delta_lsd_db"], 3)} dB, {s["low_band_heldout"]["wins_both"]}/30 both-metric wins. The frozen rule stays in production. The independent {s["open_set"]["n_tracks"]}-track open-license test agrees on the low band (ΔSNR {fmt(s["open_set"]["lowband_primary"]["delta_snr_db_mean"], 2)} dB, {s["open_set"]["lowband_primary"]["both_wins"]}/{s["open_set"]["n_tracks"]} both wins) and gives a mixed rule result: mean tone error is lower at track level (the {s["open_set"]["n_groups"]}-group CI includes zero) and both metrics win on {s["open_set"]["rule_all_128"]["both_metrics_win_vs_best"]}/{s["open_set"]["n_tracks"]} tracks, but mean SNR gain does not hold.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">Cutoff sweep: raw AAC low band versus the rule blend</p>
        <p class="figure-sub">Six real songs, full song · all variants archived, including the 2000 Hz failure</p>
      </div>
      <div class="chart" data-chart="sweep" data-src="data/lowband.json">
        <p class="chart-fallback">Chart needs JavaScript. The full cutoff table is on the <a href="experiments.html#low-band">experiments page</a>.</p>
      </div>
      <figcaption><strong>Caveats:</strong> the cutoff was chosen on the same six songs; <code>RJzS9DuzalA</code> loses SNR at every cutoff (−0.27 to −0.32 dB); all songs come from one platform. The held-out test on 30 controlled tracks then lost on both metrics at 1000 Hz (ΔSNR −0.95 dB, 0/30 both-metric wins). Bottom panel flips the sign so that up is better in both panels (tone improvement = −Δ EW-LSD).</figcaption>
    </figure>
    <div class="grid grid-3">
      <article class="card"><h3>What changed in the pipeline</h3><p>Band-weighted mixing did not gain-match its inputs. After the fix in <code>src/blend.rs</code>, inputs are matched to source 0 with one least-squares gain, and a unit test covers it. That fix is what made direct low-band mixing score above the rule.</p></article>
      <article class="card"><h3>Why raw AAC, not the model</h3><p>UnCodec's AAC checkpoint made the low band worse on tone error. The raw AAC copy carries the useful low-frequency waveform. Model output was only mildly useful in the 16–20 kHz air band.</p></article>
      <article class="card"><h3>What the held-out test showed</h3><p>At the predeclared 1000 Hz cutoff, 30 controlled tracks (15 dev / 15 test) got worse on both metrics: ΔSNR −0.95 dB (CI −1.26 to −0.65), ΔEW-LSD +0.059 dB (CI 0.048 to 0.072), 0/30 both-metric wins; test split ΔSNR −1.01 dB. Every cutoff hurt tone error. The 50-track open-license test also failed on tone error (ΔEW-LSD +0.039 dB, 6/50 both wins). No promotion; the low-band branch is closed.</p></article>
    </div>
    <p class="mt-1"><a class="btn btn-ghost" href="experiments.html#low-band">Full low-band tables and per-song results</a></p>
  </div>
</section>

<section class="section" aria-labelledby="learned">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow violet">What we learned</p>
      <h2 id="learned">Findings, including the failures</h2>
    </div>
    <div class="grid grid-2">{findings}</div>
  </div>
</section>

<section class="section" aria-labelledby="explore">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow amber">Explore</p>
      <h2 id="explore">Inspect the evidence yourself</h2>
    </div>
    <div class="grid grid-3">
      <a class="card card-link" href="paper.html"><h3>Research paper</h3><p class="muted">The full narrative: datasets, methods, progression of findings, tables, threats to validity and open questions.</p></a>
      <a class="card card-link" href="experiments.html"><h3>Experiments and timeline</h3><p class="muted">Every stage with question, change and result, from the low-band sweep to RuleNet, TVLocal-38, codec-damage maps and residual diagnostics.</p></a>
      <a class="card card-link" href="spectrograms.html"><h3>Spectrogram gallery</h3><p class="muted">Reference, raw AAC, raw Opus and rule blend images plus gain-matched residual panels for each song. Same scale and color map. Images only; no real-song audio.</p></a>
      <a class="card card-link" href="data.html"><h3>Data and definitions</h3><p class="muted">Sanitized JSON downloads, metric definitions, codec matrices and every per-song table. No raw audio paths.</p></a>
      <a class="card card-link" href="audio.html"><h3>Cleared audio only</h3><p class="muted">Listen to the 12 s synthetic reference, four lossy copies and two blends. CC0. Real songs are never playable here.</p></a>
      <a class="card card-link" href="reviews.html"><h3>Agent reviews and open questions</h3><p class="muted">Eight agent review passes with fixes, unresolved issues, limits and planned retests.</p></a>
    </div>
  </div>
</section>
"""
    return layout(
        "index.html", "Algorithmic audio reconstruction from lossy copies",
        "WaveLoom tests whether multiple lossy copies of the same audio can be combined closer to the original. Charts, spectrograms and data; no copyrighted audio hosted.",
        body,
    )


def build_paper():
    md_path = ROOT / "research" / "paper.md"
    md = md_path.read_text(encoding="utf-8")
    title_m = re.search(r"^#\s+(.*)$", md, re.M)
    paper_title = title_m.group(1).strip() if title_m else "WaveLoom paper"
    html_body, toc = md_to_html(md)
    toc_html = paper_toc_html(toc)
    s = SUMMARY
    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Research paper · public snapshot</p>
    <h1>{esc(paper_title)}</h1>
    <p class="lead">A reference-free algorithm that blends lossy copies, tested on six real songs, 30 controlled tracks and {s["open_set"]["n_tracks"]} open-license tracks. The frozen rule stays in production; UnCodec, RuleNet, TVLocal-38 and the raw-AAC low-band lead did not beat it on real songs. Residual, stereo and extra-metric studies are exploratory.</p>
    <div class="paper-meta">
      <span>Alec McCutcheon</span><span>Updated 2026-12-28</span>
      <span>Base: snapshot <code>ff93fec</code> + review PRs #1–#8 + CLI split</span>
      <span><a href="{GH}research/paper.md">Markdown source</a></span>
      <span><a href="{GH}research/codec-literature.md">Codec literature</a></span>
      <span><a href="data.html">Data files</a></span>
    </div>
  </div>
</section>
<div class="wrap paper-layout">
  {toc_html}
  <article class="prose paper-body">
    {html_body}
  </article>
</div>
"""
    return layout(
        "paper.html", paper_title,
        "WaveLoom research paper: combining multiple lossy audio copies, the frozen rule blend baseline, shelved UnCodec model results, raw AAC low-band sweep and open limits.",
        body,
    )


def build_experiments():
    methods = load("data/methods.json")
    lb = load("data/lowband.json")
    studies = load("data/studies.json")
    bands = load("data/bands.json")
    at = load("data/audio-tests.json")

    group_map = {
        "kept baseline": "kept", "shipped": "kept",
        "study tool": "study", "baseline method": "study", "measurement only": "study", "negative": "study",
        "shelved": "shelved", "exploratory": "exploratory", "planned": "planned",
    }
    tl = []
    for item in methods["timeline"]:
        status = item["status"]
        grp = group_map.get(status, "")
        m = item.get("metrics") or {}
        pills = []
        if m.get("snr_db") is not None and m.get("lsd_ew20_db") is not None:
            pills.append(f'<span class="badge no-dot">SNR {fmt(m["snr_db"])} dB</span>')
            pills.append(f'<span class="badge no-dot">EW-LSD {fmt(m["lsd_ew20_db"], 3)} dB</span>')
        if m.get("note"):
            pills.append(f'<span class="small muted">{esc(m["note"])}</span>')
        links = "".join(f'<a href="{esc(fix_link(l["href"]))}">{esc(l["label"])} →</a>' for l in item.get("links", []))
        tl.append(f"""
<li class="timeline-item" data-status-group="{grp}" id="stage-{esc(item['id'])}">
  <span class="timeline-dot" aria-hidden="true"></span>
  <div class="timeline-card">
    <div class="timeline-meta"><span>{esc(item['stage'])} · {esc(item['when'])}</span>{badge(status)}</div>
    <h3>{esc(item['title'])}</h3>
    <p class="timeline-q">“{esc(item['question'])}”</p>
    <p><strong>What changed:</strong> {esc(item['change'])}</p>
    <p class="timeline-result"><strong>Result:</strong> {esc(item['result'])}</p>
    <div class="pill-row mt-1">{''.join(pills)}</div>
    <div class="timeline-links">{links}<span class="faint small">Source: <code>{esc(item['source'])}</code></span></div>
  </div>
</li>""")

    # low-band tables
    sweep_tbl = table(
        [("Variant", False), ("Mean SNR dB", True), ("Mean EW-LSD dB", True), ("Δ SNR", True), ("Δ EW-LSD", True),
         ("Median Δ SNR", True), ("Median Δ EW-LSD", True), ("Both wins", True)],
        lowband_sweep_rows(lb), cls="table-compact",
        caption="All 12 low-band variants on six full real songs. Mean SNR is dB gain over the reference; EW-LSD is ≤20 kHz. Negative Δ EW-LSD is better.",
    )
    loso = lb["leave_one_song_out"]
    loso_rows = []
    for row in loso["results"]:
        loso_rows.append([
            f'<code>{esc(row["held_out_song"])}</code>', esc(row["chosen_variant"]),
            signed(row["train_delta_snr_db"], 3), signed(row["train_delta_lsd_db"], 4),
            signed(row["held_out_delta_snr_db"], 3), signed(row["held_out_delta_lsd_db"], 4),
            "yes" if row.get("held_out_both_metric_win") else "no",
        ])
    loso_tbl = table(
        [("Held-out song", False), ("Chosen cutoff", False), ("Train Δ SNR", True), ("Train Δ EW-LSD", True),
         ("Held-out Δ SNR", True), ("Held-out Δ EW-LSD", True), ("Both win", False)],
        loso_rows, cls="table-compact",
        caption="Selection uses the other five songs only; the cutoff choice is still drawn from the same six-song pool. Objective: highest mean SNR delta with mean EW-LSD delta ≤ 0.",
    )
    findings_lb = "".join(f"<li>{esc(x)}</li>" for x in lb["findings"])
    lowband_json = '<a href="data/lowband.json">data/lowband.json</a> · <a href="' + GH + 'research/experiments/low-band-results.json">sweep JSON</a> · <a href="' + GH + 'research/experiments/lowband-heldout-results.json">held-out JSON</a> · <a href="' + GH + 'research/reviews/low-band-experiments.md">R3 report</a>'

    ho = lb.get("heldout") or {}
    ho_primary = ho.get("primary") or {}
    ho_rows = []
    for row in ho.get("results", []):
        a, t = row["all"], row["test"]
        def ci(pair, nd=3):
            return f"[{signed(pair[0], nd)}, {signed(pair[1], nd)}]" if pair else "–"
        ho_rows.append([
            f'<strong>{row["cutoff_hz"]:.0f} Hz</strong>' + (' · predeclared' if row["cutoff_hz"] == ho.get("predeclared_primary_cutoff_hz") else ""),
            fmt(a["snr_db_mean"], 2), fmt(a["lsd_ew20_db_mean"], 3), fmt(a.get("snr_20k_db_mean"), 2),
            signed(a["delta_snr_db_mean"], 3), ci(a.get("delta_snr_ci95_track_clustered")),
            signed(a["delta_lsd_db_mean"], 4), ci(a.get("delta_lsd_ci95_track_clustered"), 4),
            f'{a["snr_wins_vs_base"]} · {a["lsd_wins_vs_base"]}',
            f'{a["both_beats_base"]}/{a["n_tracks"]}',
            f'{signed(t["delta_snr_db_mean"], 3)} / {t["both_beats_base"]}/{t["n_tracks"]}',
        ])
    heldout_tbl = table(
        [("Cutoff", False), ("Variant SNR", True), ("Variant EW-LSD", True), ("SNR ≤20k", True),
         ("ΔSNR", True), ("ΔSNR 95% CI (track-clustered)", True), ("ΔEW-LSD", True), ("ΔEW-LSD 95% CI", True),
         ("Wins SNR · LSD /30", True), ("Both wins", True), ("Test ΔSNR / both wins", True)],
        ho_rows, cls="table-compact",
        caption="Raw AAC below cutoff vs frozen rule baseline; 30 controlled tracks (15 dev / 15 test), first 20 s. Positive ΔSNR is better; negative ΔEW-LSD is better. CIs resample tracks (2000 resamples).",
    )
    if ho_primary:
        pa, pt = ho_primary["all"], ho_primary["test"]
        heldout_html = f'''
    <div class="callout warn">
      <span class="label">Negative held-out result</span>
      <p>At the predeclared 1000 Hz cutoff the raw-AAC low band lost on both metrics against the frozen rule: ΔSNR {fmt(pa["delta_snr_db_mean"], 3)} dB (track-clustered 95% CI {fmt(pa["delta_snr_ci95_track_clustered"][0], 3)} to {fmt(pa["delta_snr_ci95_track_clustered"][1], 3)}), ΔEW-LSD {signed(pa["delta_lsd_db_mean"], 4)} dB (positive is worse; CI {fmt(pa["delta_lsd_ci95_track_clustered"][0], 3)} to {fmt(pa["delta_lsd_ci95_track_clustered"][1], 3)}), {pa["both_beats_base"]}/{pa["n_tracks"]} both-metric wins. Test split: ΔSNR {fmt(pt["delta_snr_db_mean"], 3)} dB, {pt["both_beats_base"]}/{pt["n_tracks"]} both wins. Every cutoff hurt tone error; 250 Hz was near-neutral on SNR but still worse on EW-LSD. Not promoted.</p>
    </div>
    {heldout_tbl}
    <p class="table-note">Source: <a href="{GH}research/experiments/lowband-heldout-results.json">lowband-heldout-results.json</a> · data: <a href="data/lowband.json">data/lowband.json</a>. The rule baseline matched the mix-study rule set (25.201 dB SNR / 0.297 dB EW-LSD) to three decimals. Raw outputs peaked at {fmt(ho.get("max_true_peak_dbfs"), 2)} dBFS true peak with no samples above 0.99. <code>SNR ≤20k</code> is the STFT SNR limited to 20 kHz, paired with EW-LSD ≤20 kHz; it shares the f32 STFT roundoff floor.</p>
'''
    else:
        heldout_html = ""

    os = studies.get("open_set") or {}
    if os.get("n_tracks"):
        or_all = os["rule_all_128"]
        or_aac = os["rules"]["rule_aac_ff_opus_128"]
        lbp = os["lowband_primary"]

        def _ci(pair, nd=2):
            return f"[{signed(pair[0], nd)}, {signed(pair[1], nd)}]"

        orule_rows = []
        for sid, rlab in [
            ("rule_all_128", "MP3+Opus (fixed profiles; all five families)"),
            ("rule_aac_ff_opus_128", "AAC ffmpeg + Opus (rule-v1 pair)"),
            ("rule_aac_fdk_opus_128", "AAC FDK + Opus"),
            ("rule_no_opus", "MP3 + Vorbis (no Opus)"),
        ]:
            rr = os["rules"].get(sid)
            if not rr:
                continue
            ch = ", ".join(f"{k} ×{v}" for k, v in rr.get("chosen_counts", {}).items())
            orule_rows.append([rlab, esc(ch), fmt(rr["snr_db_mean"], 2), signed(rr["delta_snr_vs_best_mean"], 2), _ci(rr["delta_snr_ci95"], 2), f"{rr['snr_wins_vs_best']}/{rr['n']}", fmt(rr["lsd_ew20_db_mean"], 3), signed(rr["delta_lsd_vs_best_mean"], 3), _ci(rr["delta_lsd_ci95"], 3), f"{rr['lsd_wins_vs_best']}/{rr['n']}", f"{rr['both_metrics_win_vs_best']}/{rr['n']}"])
        orule_tbl = table([("Rule set", False), ("Chosen copies", False), ("SNR", True), ("ΔSNR vs best member", True), ("ΔSNR 95% CI (track)", True), ("SNR wins", True), ("EW-LSD", True), ("ΔLSD vs best member", True), ("ΔLSD 95% CI (track)", True), ("LSD wins", True), ("Both wins", True)], orule_rows, cls="table-compact", caption=f"Independent open-license corpus, {os['n_tracks']} tracks in {os.get('n_groups', 0)} recording groups, first 20 s; 128k direct encodes. Δ is against the best member per metric; both-win counts beat both members. Track-clustered CIs (2000 resamples); recording-group CIs are in the text and JSON. Positive ΔSNR and negative ΔLSD are better.")
        olb_rows = []
        for row in os["lowband_results"]:
            olb_rows.append([f"{row['cutoff_hz']:.0f} Hz" + (" · predeclared" if row["cutoff_hz"] == 1000 else ""), fmt(row["delta_snr_db_mean"], 2), _ci(row["delta_snr_ci95"], 2), signed(row["delta_lsd_db_mean"], 3), _ci(row["delta_lsd_ci95"], 3), f"{row['snr_wins']}/{row['n']}", f"{row['lsd_wins']}/{row['n']}", f"{row['both_wins']}/{row['n']}", fmt(row.get("max_true_peak_dbfs"), 2)])
        olb_tbl = table([("Cutoff", False), ("ΔSNR", True), ("ΔSNR 95% CI", True), ("ΔEW-LSD", True), ("ΔEW-LSD 95% CI", True), ("SNR wins", True), ("EW-LSD wins", True), ("Both wins", True), ("Max true peak dBFS", True)], olb_rows, cls="table-compact", caption=f"Raw AAC below cutoff vs the AAC ffmpeg + Opus rule baseline (SNR {fmt(os['lowband_baseline']['snr_db_mean'], 2)} dB, EW-LSD {fmt(os['lowband_baseline']['lsd_ew20_db_mean'], 3)} dB); {os['n_tracks']} open-license tracks, first 20 s. Positive ΔSNR and negative ΔEW-LSD are better.")
        ocat_rows = []
        for c in os["categories"]:
            ocat_rows.append([c["category"], str(c["n"]), signed(c["delta_snr_vs_best_mean"], 2), signed(c["delta_lsd_vs_best_mean"], 3), f"{c['both_wins']}/{c['n']}", signed(c["lowband_1000_delta_snr_mean"], 2), signed(c["lowband_1000_delta_lsd_mean"], 3), f"{c['lowband_1000_both_wins']}/{c['n']}"])
        ocat_tbl = table([("Category", False), ("Tracks", True), ("Rule ΔSNR", True), ("Rule ΔEW-LSD", True), ("Rule both wins", True), ("Low-band 1000 ΔSNR", True), ("Low-band 1000 ΔEW-LSD", True), ("Low-band 1000 both wins", True)], ocat_rows, cls="table-compact", caption="Category means for the fixed-profile MP3+Opus rule and the 1000 Hz raw-AAC low-band variant. Most categories have 1–5 tracks, so category rows are descriptive only.")
        def _gci(pair, nd=3):
            return f"[{fmt(pair[0], nd)}, {fmt(pair[1], nd)}]" if pair else "—"
        ob_rows = []
        for bkey, blabel in [("initial", "Initial"), ("expansion", "Expansion")]:
            bb = (os.get("batches") or {}).get(bkey)
            if not bb:
                continue
            br = bb["rule_all_128"]
            bpa = bb["rule_aac_ff_opus_128"]
            blb = bb["lowband_primary"]
            ob_rows.append([
                f'<strong>{blabel}</strong>', f'{bb["n_tracks"]} / {bb.get("n_groups", 0)}',
                f'{br["both_metrics_win_vs_best"]}/{bb["n_tracks"]}',
                signed(br["delta_snr_vs_best_mean"], 2), signed(br["delta_lsd_vs_best_mean"], 3), _gci(br["delta_lsd_ci95_group"], 3),
                f'{bpa["both_metrics_win_vs_best"]}/{bb["n_tracks"]}',
                signed(bpa["delta_snr_vs_best_mean"], 2), signed(bpa["delta_lsd_vs_best_mean"], 3), _gci(bpa["delta_lsd_ci95_group"], 3),
                f'{blb["both_wins"]}/{bb["n_tracks"]}', signed(blb["delta_lsd_db_mean"], 3),
            ])
        ob_tbl = table(
            [("Batch", False), ("Tracks / groups", True), ("MP3+Opus both wins", True), ("Rule ΔSNR", True), ("Rule ΔLSD", True), ("Rule ΔLSD group CI", True), ("AAC+Opus both wins", True), ("Pair ΔSNR", True), ("Pair ΔLSD", True), ("Pair ΔLSD group CI", True), ("Low-band 1000 both", True), ("Low-band 1000 ΔLSD", True)],
            ob_rows, cls="table-compact",
            caption="Per-batch results. The initial 24 tracks were predeclared for the first open test; the expansion adds 26 tracks from 22 new recording groups. Δ is against the best member per metric; positive ΔSNR and negative ΔLSD are better. Track-clustered CIs are in the JSON.",
        )
        lic_bits = [f"{v} {k}" for k, v in sorted(os["licenses"].items(), key=lambda kv: (-kv[1], kv[0]))]
        lic_note = ", ".join(lic_bits)
        src_note = "; ".join(f'{sr["tracks"]} {sr["name"]} — {sr["license"]}' for sr in (os.get("sources") or []))
        group_items = sorted((os.get("recording_groups") or {}).items(), key=lambda kv: (-kv[1], kv[0]))
        top3_items = group_items[:3]
        top3_n = sum(v for _, v in top3_items)
        top3_desc = ", ".join(f"{k} {v}" for k, v in top3_items)
        single_group_n = sum(1 for _, v in group_items if v == 1)
        open_set_html = f'''
    <div class="callout warn">
      <span class="label">Independent open-license test: mixed SNR, small average tone gain for the AAC + Opus pair, low-band tone loss</span>
      <p>On {os["n_tracks"]} independent open-license tracks in {os.get("n_groups", 0)} recording groups (24 initial plus 26 expansion tracks from 22 new groups; 20 s clips, fixed 30-track profiles), the rule selected MP3+Opus on {os["n_tracks"]}/{os["n_tracks"]} tracks. It beat the best member per metric on {or_all["both_metrics_win_vs_best"]}/{os["n_tracks"]} tracks. Mean tone error was lower (ΔEW-LSD {signed(or_all["delta_lsd_vs_best_mean"], 3)} dB; track CI {fmt(or_all["delta_lsd_ci95"][0], 3)} to {fmt(or_all["delta_lsd_ci95"][1], 3)}, but recording-group CI {fmt(or_all["delta_lsd_ci95_group"][0], 3)} to {fmt(or_all["delta_lsd_ci95_group"][1], 3)} includes zero), and mean ΔSNR was {signed(or_all["delta_snr_vs_best_mean"], 2)} dB (track CI {fmt(or_all["delta_snr_ci95"][0], 2)} to {fmt(or_all["delta_snr_ci95"][1], 2)}; group CI {fmt(or_all["delta_snr_ci95_group"][0], 2)} to {fmt(or_all["delta_snr_ci95_group"][1], 2)}; median {signed(or_all.get("delta_snr_vs_best_median"), 2)} dB), so the generic MP3+Opus rule's mean SNR gain is not confirmed and its mean tone gain is not confirmed at group level; a few tracks where the Opus copy is much weaker than the best copy pull the mean SNR down. The AAC ffmpeg + Opus pair (same codec pairing as rule-v1, on 128k proxies) won both metrics on {or_aac["both_metrics_win_vs_best"]}/{os["n_tracks"]} tracks (ΔSNR {signed(or_aac["delta_snr_vs_best_mean"], 2)} dB, track CI {fmt(or_aac["delta_snr_ci95"][0], 2)} to {fmt(or_aac["delta_snr_ci95"][1], 2)}, group CI {fmt(or_aac["delta_snr_ci95_group"][0], 2)} to {fmt(or_aac["delta_snr_ci95_group"][1], 2)}; ΔEW-LSD {signed(or_aac["delta_lsd_vs_best_mean"], 3)} dB, group CI {fmt(or_aac["delta_lsd_ci95_group"][0], 3)} to {fmt(or_aac["delta_lsd_ci95_group"][1], 3)}, so its tone gain holds at group level while its SNR gain is mixed). The predeclared 1000 Hz raw-AAC low band also failed on tone error: ΔSNR {signed(lbp["delta_snr_db_mean"], 2)} dB (track CI {fmt(lbp["delta_snr_ci95"][0], 2)} to {fmt(lbp["delta_snr_ci95"][1], 2)}; group CI {fmt(lbp["delta_snr_ci95_group"][0], 2)} to {fmt(lbp["delta_snr_ci95_group"][1], 2)}), ΔEW-LSD {signed(lbp["delta_lsd_db_mean"], 3)} dB (track CI {fmt(lbp["delta_lsd_ci95"][0], 3)} to {fmt(lbp["delta_lsd_ci95"][1], 3)}; group CI {fmt(lbp["delta_lsd_ci95_group"][0], 3)} to {fmt(lbp["delta_lsd_ci95_group"][1], 3)}), {lbp["both_wins"]}/{os["n_tracks"]} both-metric wins. Mean SNR change is near zero (both CIs include zero), while mean tone error is worse with both CIs excluding zero. The 26 new tracks alone gave the AAC + Opus pair {os["batches"]["expansion"]["rule_aac_ff_opus_128"]["both_metrics_win_vs_best"] if os.get("batches") and os["batches"].get("expansion") else "—"}/{os["batches"]["expansion"]["n_tracks"] if os.get("batches") and os["batches"].get("expansion") else "—"} both-metric wins. Not promoted.</p>
    </div>
    {ob_tbl}
    {orule_tbl}
    {olb_tbl}
    {ocat_tbl}
    <p class="table-note">Corpus: {os["n_tracks"]} FLAC tracks in {os.get("n_groups", 0)} recording groups — {src_note}. Licenses: {lic_note}. Source URLs, creators, license URLs and SHA-256 hashes: <a href="{GH}research/open/open-corpus.json">open-corpus.json</a> · results: <a href="{GH}research/experiments/open-set-results.json">open-set-results.json</a>. No corpus audio is in the repo. The sample is skewed: {top3_n}/{os["n_tracks"]} tracks come from three groups ({top3_desc}), and {single_group_n} of {os.get("n_groups", 0)} groups have one track, so track-level CIs understate dependence; recording-group CIs are in the callout and JSON. One initial track (Red Wing, dobro) and three expansion tracks (Circulatory System, Yukiga Futte Uresii, Lezet) have an Opus copy that is much weaker than the best copy and pull down the mean rule SNR; median track ΔSNR is still positive. Results are reported for the combined set and separately for the initial 24-track and expansion 26-track batches.</p>
'''
    else:
        open_set_html = ""

    rulenet_html = f'''
    <h3 id="rulenet">Follow-up RuleNet model: trained with metric feedback, good on 128k proxies, fails real songs</h3>
    <div class="callout warn">
      <span class="label">Trained rule-set model, not promoted</span>
      <p>A small PyTorch model (247 copy-only features -> 32 band AAC/Opus weights) was trained with a loss of SNR plus tone error. Every output sample is a weighted combination of the two input copies; no reference or generation path is used at inference. It improved both metrics on held-out 128k clips, but lost on all six full real platform songs on both metrics, so <code>rule-v1</code> stays in production. Code: <a href="{GH}research/models/rulenet/README.md">research/models/rulenet</a> · report: <a href="{GH}research/experiments/rulenet.md">rulenet.md</a> · results: <a href="{GH}research/experiments/rulenet-results.json">rulenet-results.json</a>.</p>
    </div>
    <div class="table-wrap"><table class="table-compact"><caption>RuleNet vs the frozen rule on the same audio. Δ is RuleNet minus frozen; positive ΔSNR and negative ΔEW-LSD are better. Training used 10 controlled-dev and 20 open-initial tracks; tests were untouched. Real songs are full length.</caption><thead><tr><th scope="col">Model</th><th scope="col">Set</th><th scope="col">n</th><th scope="col">ΔSNR dB [95% CI]</th><th scope="col">ΔEW-LSD dB [95% CI]</th><th scope="col">Both wins</th></tr></thead><tbody>
<tr><td>RuleNet joint SNR+tone</td><td>Controlled test</td><td>15</td><td>+0.392 [+0.162, +0.629]</td><td>−0.0080 [−0.0143, −0.0023]</td><td>12/15</td></tr>
<tr><td>RuleNet joint SNR+tone</td><td>Open expansion</td><td>26</td><td>+1.646 [+0.654, +3.154]</td><td>−0.0337 [−0.0806, −0.0055]</td><td>22/26</td></tr>
<tr><td>RuleNet joint SNR+tone</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>−0.954 [−1.333, −0.565]</strong></td><td><strong>+0.0618 [+0.0334, +0.0943]</strong></td><td><strong>0/6</strong></td></tr>
<tr><td>RuleNet SNR-only</td><td>Controlled test</td><td>15</td><td>+0.447 [+0.200, +0.694]</td><td>−0.0079 [−0.0143, −0.0023]</td><td>11/15</td></tr>
<tr><td>RuleNet SNR-only</td><td>Open expansion</td><td>26</td><td>+1.831 [+0.825, +3.306]</td><td>−0.0333 [−0.0798, −0.0042]</td><td>21/26</td></tr>
<tr><td>RuleNet SNR-only</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>−0.709 [−1.043, −0.408]</strong></td><td><strong>+0.0520 [+0.0265, +0.0808]</strong></td><td><strong>0/6</strong></td></tr>
</tbody></table></div>
    <p class="table-note">The open-expansion mean gain is outlier-driven: three tracks where the Opus copy is much weaker than the best copy carry it; median ΔSNR is +0.632 dB and median ΔEW-LSD is −0.0120 dB. On real songs the predicted weights saturate. Post-hoc chunk-averaging, first-20 s features, clipping, and shrinking log-ratios by 0.25–0.5 did not fix real-song transfer (even 0.25 gave −0.055 dB SNR / +0.0050 dB EW-LSD, 0/6 both wins). Weights and real audio are not tracked.</p>
'''

    rulenet_large_html = f'''
    <h3 id="rulenet-large">Larger-data RuleNet runs: more controls improve proxies, the real-platform gap remains</h3>
    <div class="callout warn">
      <span class="label">More data and three model designs; frozen rule still kept</span>
      <p>The first RuleNet run trained on 30 tracks. This follow-up adds 115 public-domain Musopen clips (first 60 s; 30 tracks by Musopen Symphony/Musopen String Quartet excluded to keep held-out open-corpus groups out of training), giving 290 training examples from 163 tracks with a 20 s feature context. All models use copy-only features and keep the no-generation safety rule: every output STFT bin is a bounded combination of the two input copies. The UnCodec repository, full history and Hugging Face account contain no training-track archive, list or download link. No model beats the frozen rule on the six real songs, so <code>rule-v1</code> stays in production. A follow-up then tripled the examples from the same 115 clips (three non-overlapping 20 s windows each; 750 examples, 12 epochs): validation loss improved slightly (−16.99 vs −16.80), combined held-out clips stayed flat (+0.834 dB SNR / −0.0204 dB EW-LSD, 34/41 both), and real songs became slightly worse (−0.208 dB SNR / +0.0055 dB EW-LSD, 1/6 both). More of the same direct-encode data does not close the domain gap. A multi-level follow-up (RuleNetMulti: local 0.5 s band weights, spectral-weighted/spectral-average mode gate, trust gate and reference-guided local fusion teacher; 750 examples, 10 epochs, best epoch 6) raised combined held-out clips to <strong>+1.214 dB SNR / −0.0296 dB EW-LSD (36/41 both)</strong>, partly driven by three known outlier tracks (without them +0.721 / −0.0172 dB, 33/38 both), but stayed near-neutral on real songs (+0.001 dB SNR / +0.0029 dB EW-LSD worse, 2/6 both; both CIs include zero). Its mode gate and trust gate barely moved (mean mode ≤0.034; gate ≈0.99). An audit found open validation was track-held-out only (one recording-group overlap with training; the 41-clip test is clean), teacher labels were overstated (the "only" candidates reach about 92.4% weight; the low-band one uses the earlier real-song 1 kHz cutoff), and post-hoc diagnostics showed the local weights hurt real-song tone: disabling them gave +0.075 dB SNR / −0.0014 dB EW-LSD on real songs (5/6 both; CIs include zero) and kept +0.863 / −0.0220 dB on held-out clips. Oracle tests showed only modest headroom from finer time/frequency control. The trust gate is a learned gate, not a hard "never worse than rule" clamp. A follow-up trained on 259 extra real recordings (115 Musopen + 144 netlabel) with an initial split later found to leak 32 Kimiko Ishizaka clips from the extra corpus, residual bound ±0.25 and six teacher candidates: combined held-out clips reached +1.067 dB SNR / −0.0256 dB EW-LSD (37/41 both; 34/38 without three outliers), open validation was 4/4 both, but real songs still lost tone (+0.016 dB SNR / +0.0052 dB EW-LSD worse, 1/6 both). A post-hoc 0.25× output shrink, chosen after seeing the real songs, gave +0.090 dB SNR / −0.0027 dB EW-LSD on real songs (5/6 both; both CIs exclude zero) and 40/41 held-out both; it is exploratory only. A wider network (hidden 384; 69,735 parameters vs 31,431) improved validation (−17.112 vs −17.075) and held-out both-metric wins to 38/41 (35/38 without outliers; +1.055 dB SNR / −0.0260 dB EW-LSD), but full-model real songs still lost tone (+0.004 dB SNR / +0.0054 dB EW-LSD worse, 1/6 both). The same post-hoc 0.25× shrink gave 5/6 both on real songs (+0.079 / −0.0025 dB) and 40/41 held-out both; it remains exploratory. Metadata for the 144 open-license netlabel tracks is in <a href="{GH}research/open/netlabels-extra-manifest.json">netlabels-extra-manifest.json</a> (audio local-only). An audit then found the earlier split leaked 32 Musopen Bach Goldberg clips by Kimiko Ishizaka (a validation group) into extra training. A corrected group-clean split (25 validation entries from 19 groups; all 50 held-out extra clips excluded from training) and a predeclared test of shrink, encoder/platform augmentation and stronger regularization selected the clean baseline at scale 1.0 on validation only; augmentation and stronger regularization scored worse on validation and had more bad per-track regressions. On locked tests the selected candidate reached +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both; 32/38 without outliers) and still lost real-song tone (+0.051 dB SNR / +0.0035 dB EW-LSD worse, 1/6 both; EW-LSD CI includes zero), so no model is promoted. Protocol: <a href="{GH}research/experiments/rulenet-predeclared-20261227.md">rulenet-predeclared-20261227.md</a>. Code: <a href="{GH}research/models/rulenet/README.md">research/models/rulenet</a> · report: <a href="{GH}research/experiments/rulenet-large.md">rulenet-large.md</a> · results: <a href="{GH}research/experiments/rulenet-large-results.json">rulenet-large-results.json</a> · training manifest: <a href="{GH}research/open/musopen-training-manifest.json">musopen-training-manifest.json</a>.</p>
    </div>
    <div class="table-wrap"><table class="table-compact"><caption>Larger RuleNet models vs the frozen rule on the same audio. Δ is model minus frozen; positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% track-level bootstraps. Real songs are full length.</caption><thead><tr><th scope="col">Model</th><th scope="col">Set</th><th scope="col">n</th><th scope="col">ΔSNR dB [95% CI]</th><th scope="col">ΔEW-LSD dB [95% CI]</th><th scope="col">Both wins</th></tr></thead><tbody>
<tr><td>RuleNet-Large (MLP)</td><td>Controlled test</td><td>15</td><td>+0.422 [+0.170, +0.664]</td><td>−0.0059 [−0.0140, +0.0038]</td><td>12/15</td></tr>
<tr><td>RuleNet-Large (MLP)</td><td>Open expansion</td><td>26</td><td>+1.856 [+0.789, +3.356]</td><td>−0.0385 [−0.0840, −0.0138]</td><td>23/26</td></tr>
<tr><td>RuleNet-Large (MLP)</td><td>Combined held-out clips</td><td>41</td><td>+1.332 [+0.632, +2.301]</td><td>−0.0266 [−0.0533, −0.0098]</td><td>35/41</td></tr>
<tr><td>RuleNet-Large (MLP)</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>−0.520 [−0.901, −0.135]</strong></td><td><strong>+0.0484 [+0.0173, +0.0842]</strong></td><td><strong>0/6</strong></td></tr>
<tr><td>RuleNet-Basis (bounded smooth mixture)</td><td>Controlled test</td><td>15</td><td>+0.303 [+0.108, +0.489]</td><td>−0.0072 [−0.0126, −0.0024]</td><td>12/15</td></tr>
<tr><td>RuleNet-Basis</td><td>Open expansion</td><td>26</td><td>+1.115 [+0.491, +2.098]</td><td>−0.0291 [−0.0648, −0.0097]</td><td>23/26</td></tr>
<tr><td>RuleNet-Basis</td><td>Combined held-out clips</td><td>41</td><td>+0.818 [+0.392, +1.411]</td><td>−0.0211 [−0.0423, −0.0082]</td><td>35/41</td></tr>
<tr><td>RuleNet-Basis</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.036 [−0.078, +0.153]</strong></td><td><strong>+0.0024 [−0.0014, +0.0057]</strong></td><td><strong>2/6</strong></td></tr>
<tr><td>RuleNet-Basis (750 examples, 3 windows)</td><td>Controlled test</td><td>15</td><td>+0.291 [+0.105, +0.473]</td><td>−0.0067 [−0.0118, −0.0019]</td><td>13/15</td></tr>
<tr><td>RuleNet-Basis (750 examples, 3 windows)</td><td>Open expansion</td><td>26</td><td>+1.147 [+0.519, +2.159]</td><td>−0.0282 [−0.0642, −0.0087]</td><td>21/26</td></tr>
<tr><td>RuleNet-Basis (750 examples, 3 windows)</td><td>Combined held-out clips</td><td>41</td><td>+0.834 [+0.403, +1.438]</td><td>−0.0204 [−0.0421, −0.0073]</td><td>34/41</td></tr>
<tr><td>RuleNet-Basis (750 examples, 3 windows)</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>−0.208 [−0.421, −0.016]</strong></td><td><strong>+0.0055 [−0.0008, +0.0113]</strong></td><td><strong>1/6</strong></td></tr>
<tr><td>RuleNetMulti (750 examples; local weights + mode/trust gates + teacher)</td><td>Controlled test</td><td>15</td><td>+0.433 [+0.235, +0.649]</td><td>−0.0120 [−0.0180, −0.0066]</td><td>12/15</td></tr>
<tr><td>RuleNetMulti</td><td>Open expansion</td><td>26</td><td>+1.665 [+0.873, +2.947]</td><td>−0.0397 [−0.0857, −0.0149]</td><td>24/26</td></tr>
<tr><td>RuleNetMulti</td><td>Open validation (track-held-out)</td><td>4</td><td>+0.701 [+0.353, +1.157]</td><td>−0.0221 [−0.0352, −0.0083]</td><td>4/4</td></tr>
<tr><td>RuleNetMulti</td><td>Combined held-out clips</td><td>41</td><td>+1.214 [+0.670, +2.019]</td><td>−0.0296 [−0.0562, −0.0133]</td><td>36/41</td></tr>
<tr><td>RuleNetMulti</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.001 [−0.141, +0.144]</strong></td><td><strong>+0.0029 [−0.0003, +0.0062]</strong></td><td><strong>2/6</strong></td></tr>
<tr><td>RuleNetMulti-net259 (259 extra recordings; residual ±0.25; 6 teacher candidates)</td><td>Controlled test</td><td>15</td><td>+0.417 [+0.208, +0.642]</td><td>−0.0098 [−0.0156, −0.0048]</td><td>13/15</td></tr>
<tr><td>RuleNetMulti-net259</td><td>Open expansion</td><td>26</td><td>+1.442 [+0.779, +2.471]</td><td>−0.0347 [−0.0747, −0.0129]</td><td>24/26</td></tr>
<tr><td>RuleNetMulti-net259</td><td>Open validation (4 tracks, later found not group-clean)</td><td>4</td><td>+0.477 [+0.299, +0.669]</td><td>−0.0157 [−0.0269, −0.0055]</td><td>4/4</td></tr>
<tr><td>RuleNetMulti-net259</td><td>Combined held-out clips</td><td>41</td><td>+1.067 [+0.611, +1.714]</td><td>−0.0256 [−0.0487, −0.0113]</td><td>37/41</td></tr>
<tr><td>RuleNetMulti-net259</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.016 [−0.179, +0.220]</strong></td><td><strong>+0.0052 [+0.0005, +0.0104]</strong></td><td><strong>1/6</strong></td></tr>
<tr><td>RuleNetMulti-net259, post-hoc 0.25× shrink (exploratory)</td><td>Combined held-out clips</td><td>41</td><td>+0.361 [+0.234, +0.531]</td><td>−0.0110 [−0.0193, −0.0058]</td><td>40/41</td></tr>
<tr><td>RuleNetMulti-net259, post-hoc 0.25× shrink (exploratory)</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.090 [+0.013, +0.164]</strong></td><td><strong>−0.0027 [−0.0037, −0.0010]</strong></td><td><strong>5/6</strong></td></tr>
<tr><td>RuleNetMulti-net259 wide (hidden 384, 69,735 params)</td><td>Controlled test</td><td>15</td><td>+0.403 [+0.179, +0.635]</td><td>−0.0095 [−0.0156, −0.0039]</td><td>13/15</td></tr>
<tr><td>RuleNetMulti-net259 wide</td><td>Open expansion</td><td>26</td><td>+1.431 [+0.752, +2.509]</td><td>−0.0355 [−0.0769, −0.0130]</td><td>25/26</td></tr>
<tr><td>RuleNetMulti-net259 wide</td><td>Open validation (4 tracks, later found not group-clean)</td><td>4</td><td>+0.493 [+0.303, +0.684]</td><td>−0.0175 [−0.0288, −0.0061]</td><td>4/4</td></tr>
<tr><td>RuleNetMulti-net259 wide</td><td>Combined held-out clips</td><td>41</td><td>+1.055 [+0.589, +1.726]</td><td>−0.0260 [−0.0500, −0.0112]</td><td>38/41</td></tr>
<tr><td>RuleNetMulti-net259 wide</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.004 [−0.174, +0.188]</strong></td><td><strong>+0.0054 [+0.0012, +0.0100]</strong></td><td><strong>1/6</strong></td></tr>
<tr><td>RuleNetMulti-net259 wide, post-hoc 0.25× shrink (exploratory)</td><td>Combined held-out clips</td><td>41</td><td>+0.356 [+0.226, +0.532]</td><td>−0.0113 [−0.0200, −0.0059]</td><td>40/41</td></tr>
<tr><td>RuleNetMulti-net259 wide, post-hoc 0.25× shrink (exploratory)</td><td>Open validation (4 tracks, later found not group-clean)</td><td>4</td><td>+0.176 [+0.124, +0.242]</td><td>−0.0076 [−0.0133, −0.0019]</td><td>4/4</td></tr>
<tr><td>RuleNetMulti-net259 wide, post-hoc 0.25× shrink (exploratory)</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.079 [+0.008, +0.151]</strong></td><td><strong>−0.0025 [−0.0032, −0.0013]</strong></td><td><strong>5/6</strong></td></tr>
<tr><td>RuleNetMulti predeclared clean base (no aug; scale 1.0; 25-entry group-clean validation)</td><td>Controlled test</td><td>15</td><td>+0.421 [+0.219, +0.643]</td><td>−0.0102 [−0.0160, −0.0053]</td><td>13/15</td></tr>
<tr><td>RuleNetMulti predeclared clean base</td><td>Open expansion</td><td>26</td><td>+1.437 [+0.742, +2.504]</td><td>−0.0349 [−0.0766, −0.0126]</td><td>22/26</td></tr>
<tr><td>RuleNetMulti predeclared clean base</td><td>Combined held-out clips</td><td>41</td><td>+1.065 [+0.591, +1.739]</td><td>−0.0259 [−0.0500, −0.0112]</td><td>35/41</td></tr>
<tr><td>RuleNetMulti predeclared clean base</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>+0.051 [−0.146, +0.273]</strong></td><td><strong>+0.0035 [−0.0008, +0.0079]</strong></td><td><strong>1/6</strong></td></tr>
<tr><td>RuleNet-Conv (per-band convolution)</td><td>Controlled test</td><td>15</td><td>+0.150 [−0.040, +0.356]</td><td>−0.0046 [−0.0099, +0.0001]</td><td>9/15</td></tr>
<tr><td>RuleNet-Conv</td><td>Open expansion</td><td>26</td><td>+1.172 [+0.295, +2.584]</td><td>−0.0295 [−0.0743, −0.0046]</td><td>15/26</td></tr>
<tr><td>RuleNet-Conv</td><td>Combined held-out clips</td><td>41</td><td>+0.798 [+0.212, +1.674]</td><td>−0.0204 [−0.0469, −0.0043]</td><td>24/41</td></tr>
<tr><td>RuleNet-Conv</td><td><strong>Real full songs</strong></td><td>6</td><td><strong>−0.379 [−0.905, +0.114]</strong></td><td><strong>+0.0550 [+0.0137, +0.1063]</strong></td><td><strong>0/6</strong></td></tr>
</tbody></table></div>
    <p class="table-note">The larger MLP improved the combined held-out clip mean from +1.187 dB SNR / −0.0243 dB EW-LSD (34/41 both) to +1.332 dB / −0.0266 dB (35/41 both) and cut the real-song loss from −0.954 dB / +0.0618 dB to −0.520 dB / +0.0484 dB, but still lost on every real song. The bounded RuleNet-Basis is the best generalising design in this round: both metrics are confirmed on controlled test, it wins both on 35/41 held-out clips, and its real-song change is near zero (CIs include zero), so it is a candidate for a future platform-copy test, not a promotion. RuleNet-Conv was weaker. On real songs the large model still saturates near ±3 in the low bands; shrinking its log-ratios by 0.25 gives +0.075 dB SNR / +0.0023 dB EW-LSD (2/6 both wins), so the error is a domain gap. Tripling the Basis examples from the same clips (750 examples, three 20 s windows; best epoch 4 of 12) left held-out clips flat and made real songs slightly worse (−0.208 dB SNR, 1/6 both), so more of the same data does not close the gap. RuleNetMulti added half-second local residual band weights (bounded ±0.75), a per-band/block spectral-weighted/spectral-average mode gate, a global trust gate, and a reference-guided local fusion teacher over seven fixed fusion levels from earlier work (training only). With the same 750 examples it reached best epoch 6 of 10 (validation loss −17.235) and raised combined held-out clips to +1.214 dB SNR / −0.0296 dB EW-LSD (36/41 both; open expansion 26/26 SNR wins), but real songs stayed near-neutral (+0.001 dB SNR / +0.0029 dB EW-LSD worse, 2/6 both; both CIs include zero; worst −0.223 dB SNR / +0.0096 dB EW-LSD). The mode gate (mean 0.007–0.034) and trust gate (mean ≈0.99) barely moved. Post-hoc diagnostics showed the local weights drove the extra proxy gain but hurt real-song tone: disabling local on the saved model gave +0.863 / −0.0220 dB on held-out clips (36/41 both) and +0.075 dB SNR / −0.0014 dB EW-LSD on real songs (5/6 both; CIs include zero). An oracle on real songs gave only modest headroom from finer time/frequency control. The 259-track run with 144 open-license netlabel recordings and an initial split later found not group-clean (32 Kimiko Ishizaka clips leaked into extra training) raised held-out both-metric wins to 37/41 (34/38 without outliers; mean +1.067 / −0.0256 dB) but still lost real-song tone (+0.016 / +0.0052 dB worse, 1/6 both). A post-hoc 0.25× output shrink, chosen after seeing the real songs, gave +0.090 dB SNR / −0.0027 dB EW-LSD on real songs (5/6 both; both CIs exclude zero) and 40/41 held-out both; it is exploratory only. A wider network (hidden 384; 69,735 parameters vs 31,431) improved validation (−17.112 vs −17.075) and held-out both-metric wins to 38/41 (35/38 without outliers; +1.055 / −0.0260 dB), but full-model real songs still lost tone (+0.004 / +0.0054 dB worse, 1/6 both; worst −0.256 dB SNR / +0.0151 dB EW-LSD). Global-only gave 37/41 held-out both and 2/6 real-song both; the same post-hoc 0.25× shrink gave 40/41 held-out both (37/38 without outliers) and 5/6 real-song both (+0.079 / −0.0025 dB; worst −0.047 dB SNR / +0.0002 dB EW-LSD). More capacity helped validation and consistency, not real-song tone; the shrink remains exploratory. The trust gate is learned, not a hard safety clamp. The model is still not promoted. An audit then found the earlier split leaked 32 Musopen Bach Goldberg clips by Kimiko Ishizaka (a validation group) into extra training. A corrected group-clean split (25 validation entries from 19 groups; all 50 held-out extra clips excluded from training) and a predeclared test of shrink, encoder/platform augmentation and stronger regularization selected the clean baseline at scale 1.0 on validation only; augmentation and stronger regularization scored worse on validation and had more bad per-track regressions. On locked tests the selected candidate reached +1.065 dB SNR / −0.0259 dB EW-LSD on 41 combined held-out clips (35/41 both; 32/38 without outliers) and still lost real-song tone (+0.051 dB SNR / +0.0035 dB EW-LSD worse, 1/6 both; EW-LSD CI includes zero), so no model is promoted. Protocol: <a href="{GH}research/experiments/rulenet-predeclared-20261227.md">rulenet-predeclared-20261227.md</a>. Weights and audio are not tracked.</p>
'''

    # band heatmap fallback tables
    def band_table(group_key, label):
        source = bands[group_key]
        names = [b["name"] for b in next(iter(source.values()))["bands"]]
        row_labels = {
            "raw_aac_fmt140": "Raw AAC fmt140", "raw_opus_fmt251": "Raw Opus fmt251",
            "rule_blend": "Rule blend", "rule_average": "Rule blend, plain average",
            "raw_aac_low1000": "Raw AAC <1000 Hz blend",
            "aac_ff_128": "AAC ffmpeg 128", "aac_fdk_128": "AAC FDK 128", "mp3_128": "MP3 128",
            "opus_128": "Opus 128", "vorbis_128": "Vorbis 128",
        }
        rows_snr, rows_lsd = [], []
        for k, v in source.items():
            by = {b["name"]: b for b in v["bands"]}
            rows_snr.append([esc(row_labels.get(k, k))] + [fmt(by[n]["snr_db"]) if n in by else "—" for n in names])
            rows_lsd.append([esc(row_labels.get(k, k))] + [fmt(by[n]["lsd_ew_db"], 3) if n in by else "—" for n in names])
        hdr = [("Source", False)] + [(n, True) for n in names]
        return (
            f"<h4>{esc(label)}: SNR (dB)</h4>" + table(hdr, rows_snr, cls="table-compact") +
            f"<h4>{esc(label)}: EW-LSD (dB)</h4>" + table(hdr, rows_lsd, cls="table-compact")
        )
    bands_fallback = band_table("real", "Six real songs, full-song means") + band_table("controlled_128", "30 controlled tracks, 128 kbps, 20 s clips")

    # UnCodec tables
    unc_rows = []
    for v in studies["uncodec"]["variants"]:
        unc_rows.append([
            f'<code>{esc(v["id"])}</code><br><span class="small muted">{esc(v["description"])}</span>',
            fmt(v["mean_snr_gain_db"]), fmt(v["mean_lsd_ew20_db"], 3),
            signed(v["delta_snr_db"], 3), signed(v["delta_lsd_db"], 4),
            f'{v["wins_both"]}/6', fmt(v["mean_cutoff_hz"], 0),
            f'{fmt(v["min_cutoff_hz"], 0)}–{fmt(v["max_cutoff_hz"], 0)}',
        ])
    unc_tbl = table(
        [("Variant", False), ("Mean SNR dB", True), ("Mean EW-LSD dB", True), ("Δ SNR vs rule", True),
         ("Δ EW-LSD vs rule", True), ("Both wins", True), ("Mean cutoff Hz", True), ("Cutoff range Hz", True)],
        unc_rows, cls="table-compact",
        caption="UnCodec study on six full real songs, frozen rule baseline (20.295 dB SNR / 0.565 dB EW-LSD). Cutoff above 20 kHz is not scored by EW-LSD ≤20 kHz.",
    )
    filt_rows = []
    for v in studies["filtered"]["variants"]:
        filt_rows.append([
            f'<code>{esc(v["id"])}</code>',
            f'<span class="small">{esc(v["description"])}</span>',
            fmt(v["mean_snr_gain_db"]), fmt(v["mean_lsd_ew20_db"], 3),
            signed(v["delta_snr_db"], 3), signed(v["delta_lsd_db"], 4), f'{v["both_metric_wins"]}/6',
        ])
    filt_tbl = table(
        [("Variant", False), ("What it does", False), ("Mean SNR dB", True), ("Mean EW-LSD dB", True),
         ("Δ SNR vs rule", True), ("Δ EW-LSD vs rule", True), ("Both wins", True)],
        filt_rows, cls="table-compact",
        caption="Filtered band-hybrid study on six full real songs. Cutoffs were chosen on these same songs; exploratory only.",
    )

    # refblend + mix
    rb_rows = []
    for g in studies["refblend"]["groups"]:
        rb_rows.append([
            esc(g["label"]), str(g["n"]),
            f'{fmt(g["rule"]["snr_db"])} / {fmt(g["rule"]["lsd_ew20_db"], 3)}',
            f'{fmt(g["selected"]["snr_db"])} / {fmt(g["selected"]["lsd_ew20_db"], 3)}',
            f'{signed(g["delta"]["snr_db"], 3)} / {signed(g["delta"]["lsd_ew20_db"], 4)}',
            f'{g["wins"]["snr"]} / {g["wins"]["lsd"]} / {g["wins"]["both"]}',
        ])
    rb_tbl = table(
        [("Dataset", False), ("n", True), ("Rule SNR / LSD", True), ("Selected SNR / LSD", True),
         ("Δ SNR / Δ LSD", True), ("Wins SNR / LSD / both", True)],
        rb_rows, cls="table-compact",
        caption="refblend selected blends vs the rule pair. Real rows use 30 s clips from 30 s, not full songs.",
    )
    rb_song_rows = []
    for r in studies["refblend"]["real_per_song"]:
        rb_song_rows.append([
            f'<code>{esc(r["id"])}</code> {esc(r["title"])}', esc(r["selected_blend"]),
            f'{fmt(r["selected_snr_db"])} / {fmt(r["selected_lsd_db"], 3)}',
            f'{fmt(r["rule_snr_db"])} / {fmt(r["rule_lsd_db"], 3)}',
        ])
    rb_song_tbl = table(
        [("Song", False), ("Selected blend", False), ("Selected SNR / LSD", True), ("Rule SNR / LSD", True)],
        rb_song_rows, cls="table-compact",
        caption="Real songs, 30 s clips from 30 s. Per-song values from the README table; the 9f0iRfOBb6A and RJzS9DuzalA clips lose on at least one metric.",
    )
    # mix summary rows
    def mix_rows(only_ids=None):
        out = []
        for st in studies["mix"]["sets"]:
            if only_ids is not None and st["id"] not in only_ids:
                continue
            for mname, mlabel in [("spectral-weighted", "spectral"), ("waveform-avg", "average")]:
                mm = st.get(mname)
                if not mm:
                    continue
                chosen = ", ".join(f'{k} ×{v}' for k, v in (mm.get("chosen_counts") or {}).items())
                out.append([
                    f'<code>{esc(st["id"])}</code>', esc(mlabel),
                    f'<span class="small muted">{esc(st.get("description") or "")}</span>',
                    f'<span class="small">{esc(chosen)}</span>',
                    fmt(mm["snr_db_mean"]), fmt(mm["lsd_ew20_db_mean"], 3),
                    signed(mm["delta_snr_vs_best"], 2), signed(mm["delta_lsd_vs_best"], 3),
                    f'{mm["snr_wins"]}/30 · {mm["lsd_wins"]}/30',
                ])
        return out
    mix_headers = [("Set", False), ("Method", False), ("What is available", False), ("Chosen copies", False),
                   ("Mean SNR dB", True), ("Mean EW-LSD dB", True), ("Δ SNR vs best", True), ("Δ EW-LSD vs best", True), ("Wins SNR · LSD", True)]
    key_sets = ["rule_all_128", "rule_aac_ff_opus_128", "rule_aac_fdk_opus_128", "rule_no_opus", "rule_mp3_opus",
                "all_five_128", "triple_aacff_opus_mp3", "mix_aacff64_128", "mix_aacff64_opus128"]
    available_ids = {st["id"] for st in studies["mix"]["sets"]}
    key_sets = [k for k in key_sets if k in available_ids]
    mix_tbl = table(mix_headers, mix_rows(key_sets), cls="table-compact",
                    caption="Selected controlled sets (30 tracks, 20 s clips). SNR and EW-LSD are song-level means; wins count tracks beating the best single member.")
    mix_all_tbl = table(mix_headers, mix_rows(), cls="table-compact",
                        caption="All 25 controlled availability sets × 2 fusion methods. In-sample for family ordering (MB-01).")

    paired = studies["mix"]["paired_spectral_minus_waveform"]
    paired_bits = []
    if "delta_snr_spectral_minus_avg" in paired:
        p = paired["delta_snr_spectral_minus_avg"]
        ci = p.get("ci95", [None, None])
        tci = p.get("ci95_track_clustered", ci)
        paired_bits.append(f'<li><strong>SNR:</strong> spectral minus average = {fmt(p.get("mean"), 2)} dB '
                           f'(track-clustered 95% CI {fmt(tci[0], 2)} to {fmt(tci[1], 2)}; row-level CI {fmt(ci[0], 2)} to {fmt(ci[1], 2)}); average wins {p.get("avg_wins")}, spectral wins {p.get("spectral_wins")} of {p.get("n_pairs") or 750} pairs.</li>')
    if "delta_lsd_spectral_minus_avg" in paired:
        p = paired["delta_lsd_spectral_minus_avg"]
        ci = p.get("ci95", [None, None])
        tci = p.get("ci95_track_clustered", ci)
        paired_bits.append(f'<li><strong>EW-LSD ≤20 kHz:</strong> spectral minus average = {fmt(p.get("mean"), 3)} dB '
                           f'(track-clustered 95% CI {fmt(tci[0], 3)} to {fmt(tci[1], 3)}; row-level CI {fmt(ci[0], 3)} to {fmt(ci[1], 3)}); spectral wins {p.get("spectral_wins")}, average wins {p.get("avg_wins")} of {p.get("n_pairs") or 750} pairs.</li>')
    paired_html = "<ul>" + "".join(paired_bits) + "</ul>"
    loto = studies["mix"].get("rule_loto_audit") or {}
    loto_html = ""
    if loto.get("rule_rows_checked"):
        low_orders = ", ".join(f"{k} ({v}/30 folds)" for k, v in (loto.get("low_band_order_counts") or {}).items())
        dev_rep = loto.get("dev_only_profile_test_replay") or {}
        dev_txt = ""
        if dev_rep.get("test_rule_rows_checked"):
            dev_txt = (f' Dev-only profiles ({dev_rep.get("dev_tracks")} tracks, {dev_rep.get("dev_profile_entries")} entries) '
                       f'reproduce {dev_rep.get("test_rule_rows_matched")}/{dev_rep.get("test_rule_rows_checked")} locked test-track choices '
                       f'(dev-only low-band order: {esc(str(dev_rep.get("low_band_order") or "-"))}).')
        loto_html = (f'<p class="small muted mt-1">Leave-one-track-out replay: {loto.get("rule_rows_matched")}/{loto.get("rule_rows_checked")} rule rows match '
                     f'<code>select_copies</code> with the target track removed from family profiles ({loto.get("folds")} folds). '
                     f'Low-band family order: {esc(low_orders)}.{dev_txt}</p>')

    # validation tables
    nt = studies["null_tests"]
    null_rows = []
    for t in nt["tracks"]:
        null_rows.append([
            f'<code>{esc(t["id"])}</code> {esc(t["title"])}',
            fmt(t["opus_snr_db"]), fmt(t["blend_snr_db"]), fmt(t["avg_snr_db"]),
            signed(t["blend_gain_db"], 2), signed(t["avg_gain_db"], 2),
            fmt(t["spec_blend_improve_pct"], 1) + "%", fmt(t["spec_blend_remaining_mean_pct"], 1) + "%",
            fmt(t["spec_avg_improve_pct"], 1) + "%", fmt(t["spec_avg_remaining_mean_pct"], 1) + "%",
        ])
    null_tbl = table(
        [("Song", False), ("Raw Opus SNR", True), ("Spectral SNR", True), ("Average SNR", True),
         ("Spectral gain", True), ("Average gain", True), ("Spectral mean −Δ%", True), ("Spectral remaining", True),
         ("Average mean −Δ%", True), ("Average remaining", True)],
        null_rows, cls="table-compact",
        caption="30 s clips from 30 s, aligned and level-matched to the FLAC reference. “Improve” and “remaining” compare mean absolute spectral error against the raw Opus baseline (100% = raw Opus, 0% = reference). Negative improvement = worse than raw Opus. This is spectral magnitude only, not a listening score.",
    )
    vq = studies["visqol"]["entries"]
    vq_rows = [[esc(e["group"]), f'<code>{esc(e["label"])}</code>', str(e["n"]), fmt(e["mos_mean"], 2)] for e in vq]
    vq_tbl = table([("Group", False), ("Version", False), ("n", True), ("ViSQOL MOS", True)], vq_rows, cls="table-compact",
                    caption="ViSQOL v3 is an external perceptual estimate, not a listening test. Real subset has 4 songs; it predates the restored Y9CSY2Yu94Q and 9f0iRfOBb6A tracks.")

    # synthetic table
    syn_rows_sorted = sorted(at["rows"], key=lambda r: (-(r["snr_db"] or -99)))[:10]
    syn_rows = [[esc(r["set_id"]), esc(r["method"]), fmt(r["snr_db"]), fmt(r["lsd_ew20_db"], 3),
                 signed(r["delta_snr_vs_best"], 2), signed(r["delta_lsd_vs_best"], 3),
                 ", ".join(r["chosen_members"] or [])] for r in syn_rows_sorted]
    syn_tbl = table([("Set", False), ("Method", False), ("SNR dB", True), ("EW-LSD dB", True),
                     ("Δ SNR vs best", True), ("Δ EW-LSD vs best", True), ("Chosen copies", False)],
                    syn_rows, cls="table-compact",
                    caption="Top 10 of 50 synthetic-sample rows by SNR (one 12 s track, not population evidence).")

    tvlocal_section = f"""
<section class="section" id="tvlocal" aria-labelledby="tvlocal-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow teal">TVLocal-38 predeclared test</p>
      <h2 id="tvlocal-h">Time-varying weights gain on direct copies, but fail one group tone limit</h2>
      <p>TVLocal-38 predicts one bounded AAC/Opus log-weight per 0.5 s time block and frequency band from 38 copy-only features. It passed the predeclared validation gate (mean +0.7637 dB SNR / −0.01671 dB EW-LSD, 24/25 both wins) and then ran once on the locked 30-track, 20-group direct-128k test set.</p>
    </div>
    <div class="callout warn">
      <span class="label">Failed automatic failure margin; not promoted</span>
      <p>On <code>U_direct</code> the candidate met all mean and CI thresholds (+0.9813 dB SNR, group CI +0.598 to +1.398; −0.02757 dB EW-LSD, CI −0.0508 to −0.0124; 24/30 both wins), but one group (Jared Sagar, 1 track) had mean ΔEW-LSD +0.01088 dB, above the +0.010 dB limit. No <code>U_platform</code> stratum exists, so it cannot promote. Production stays on <code>rule-v1</code>. Report: <a href="{GH}research/experiments/rulenet-timevarying.md">rulenet-timevarying.md</a> · results: <a href="{GH}research/experiments/rulenet-timevarying-results.json">rulenet-timevarying-results.json</a> · data: <a href="data/tvlocal.json">data/tvlocal.json</a>.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">3D map of 30 locked U_direct test tracks</p>
        <p class="figure-sub">Drag to rotate · choose a method · color shows whether the track beats the frozen rule on both metrics</p>
      </div>
      <div class="chart" data-chart="tvlocal-scatter" data-src="data/tvlocal.json">
        <p class="chart-fallback">Chart needs JavaScript. Per-track rows are in <a href="data/tvlocal.json">data/tvlocal.json</a>.</p>
      </div>
      <div class="chart-legend">
        <span><i class="dot3d both"></i>both metrics win vs rule</span>
        <span><i class="dot3d snr"></i>SNR only</span>
        <span><i class="dot3d lsd"></i>EW-LSD only</span>
        <span><i class="dot3d none"></i>neither</span>
      </div>
      <figcaption>Each dot is one locked test track for the selected method. X is the track's frozen-rule SNR, Y is its SNR change against the rule, and Z is its EW-LSD change (lower is better). The two tinted planes mark zero change. Switch methods to compare TVLocal-38 with the existing <code>pre_base</code> model, the 7-feature control, the shuffled-feature control and the fixed 5-band curve. Mean and CI values come from the tracked results JSON.</figcaption>
    </figure>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">3D surface of local improvement through a validation clip</p>
        <p class="figure-sub">Drag to rotate · choose method and metric · validation clips only (not the locked test)</p>
      </div>
      <div class="chart" data-chart="tvlocal-surface" data-src="data/tvlocal.json">
        <p class="chart-fallback">Chart needs JavaScript. The surface grids are in <a href="data/tvlocal.json">data/tvlocal.json</a>.</p>
      </div>
      <figcaption>Reference-informed local diagnostic averaged over the 25 validation clips (19 groups). X is time in the 20 s clip, Y is the 32 log frequency bands from 20 Hz to 20 kHz, and height/color is improvement over the frozen rule in dB (positive better). This is a diagnostic view, never used for selection or promotion; the locked test audio was not used for this surface.</figcaption>
    </figure>
    <div class="table-wrap"><table class="table-compact"><caption>TVLocal-38 and controls vs the frozen rule on the same audio. Δ is method minus rule; positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% recording-group percentile bootstraps (2000 resamples, seed 20261228).</caption><thead><tr><th scope="col">Method</th><th scope="col">Set</th><th scope="col" class="num">Mean ΔSNR dB [group CI]</th><th scope="col" class="num">Mean ΔEW-LSD dB [group CI]</th><th scope="col" class="num">Both wins</th></tr></thead><tbody>
<tr><td><strong>TVLocal-38 candidate</strong></td><td>Validation (25)</td><td class="num"><strong>+0.7637 [+0.494, +1.216]</strong></td><td class="num"><strong>−0.01671 [−0.0252, −0.0106]</strong></td><td class="num"><strong>24/25</strong></td></tr>
<tr><td><strong>TVLocal-38 candidate</strong></td><td><strong>U_direct test (30)</strong></td><td class="num"><strong>+0.9813 [+0.598, +1.398]</strong></td><td class="num"><strong>−0.02757 [−0.0508, −0.0124]</strong></td><td class="num"><strong>24/30</strong></td></tr>
<tr><td>B9 <code>pre_base</code> (existing model, not predeclared candidate)</td><td>U_direct test (30)</td><td class="num">+1.5414 [+0.869, +2.397]</td><td class="num">−0.03975 [−0.0815, −0.0148]</td><td class="num">27/30</td></tr>
<tr><td>C1 <code>ctrl_tv7</code> (7 local features)</td><td>U_direct test (30)</td><td class="num">+0.7591 [+0.430, +1.121]</td><td class="num">−0.02438 [−0.0471, −0.0086]</td><td class="num">25/30</td></tr>
<tr><td>C2 <code>ctrl_tv14</code> (block/packet features)</td><td>U_direct test (30)</td><td class="num">+0.6175 [+0.296, +0.991]</td><td class="num">−0.02201 [−0.0444, −0.0077]</td><td class="num">19/30</td></tr>
<tr><td>C3 <code>ctrl_null</code> (shuffled features)</td><td>U_direct test (30)</td><td class="num">+0.7990 [+0.477, +1.180]</td><td class="num">−0.02101 [−0.0443, −0.0056]</td><td class="num">23/30</td></tr>
<tr><td>C4 <code>ctrl_block_shuffle</code></td><td>U_direct test (30)</td><td class="num">+0.8608 [+0.430, +1.303]</td><td class="num">−0.02258 [−0.0465, −0.0058]</td><td class="num">19/30</td></tr>
<tr><td>C5 <code>ctrl_time_mean</code></td><td>U_direct test (30)</td><td class="num">+0.9145 [+0.511, +1.340]</td><td class="num">−0.02505 [−0.0487, −0.0092]</td><td class="num">21/30</td></tr>
<tr><td>C6 <code>ctrl_swap</code></td><td>U_direct test (30)</td><td class="num">+0.8122 [+0.363, +1.294]</td><td class="num">−0.02080 [−0.0452, −0.0042]</td><td class="num">21/30</td></tr>
</tbody></table></div>
    <p class="table-note">Report-only per-cell oracles on U_direct: SNR oracle +2.8391 dB / −0.06723 dB (30/30 both), EW-LSD oracle +2.5475 dB / −0.07246 dB (30/30 both). They never enter selection, success or promotion. Full per-track rows and baselines B0–B11 are in <a href="data/tvlocal.json">data/tvlocal.json</a> and the <a href="{GH}research/experiments/rulenet-timevarying-results.json">results JSON</a>.</p>
    <div class="callout">
      <span class="label">Post-test code audit</span>
      <p>A block-count bug in the locked test loop truncated inferred weight maps to the first 22 of 40 time blocks and repeated the last block for later frames. The locked protocol forbids a re-run after seeing test results, so the recorded numbers stand; the candidate already failed the automatic failure margin. The loop is fixed for future runs. B0–B4, B7–B11, the oracles and constant-time baselines are unaffected; candidate and C1–C6 are affected.</p>
    </div>
    <p class="table-note">Follow-up: <a href="{GH}research/reviews/tvlocal-review.md">R7 agent review</a> · <a href="{GH}research/reviews/research-direction-review.md">R8 research-direction review</a> · validation-only <a href="#validation-diagnostics">diagnostics and safe ladder</a> (ran; no promotion) · predeclared <a href="{GH}research/experiments/listening-blind-predeclared-20261228.md">blind listening protocol</a> (not run).</p>
  </div>
</section>
"""

    diagnostics_section = f"""
<section class="section" id="diagnostics" aria-labelledby="diagnostics-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow teal">Exploratory diagnostics · 2026-12-28</p>
      <h2 id="diagnostics-h">Residuals, stereo, extra metrics and an external codec-damage check</h2>
      <p>Four exploratory studies ask why blending helps and where it fails. None is a listening test and none promotes a model; production stays on <code>rule-v1</code>.</p>
    </div>
    <div class="grid grid-2">
      <article class="card"><h3>Residual correlation (H2-H4)</h3>
        <p>On 50 open clips the complex AAC-Opus residual correlation is +0.0229 overall (CI +0.0151 to +0.0347) and +0.0417 per band (CI +0.0379 to +0.0474), positive in every non-empty band. It is lowest below 500 Hz (+0.015), higher above 4 kHz (+0.085) and +0.377 in 16-20 kHz, the reverse of H3 as stated. The equal-power bound is +2.90 dB; the constrained scalar optimum is +1.88 dB [1.58, 2.09]. Transient-minus-steady correlation is -0.0016 (CI -0.0073 to +0.0033, includes zero). Six real songs give a descriptive mean of +0.229, driven by two songs. Reference-informed diagnostic only.</p>
        <p class="small"><a href="{GH}research/experiments/residual-correlation.md">Report</a> · <a href="{GH}research/experiments/residual-correlation-results.json">Results JSON</a></p></article>
      <article class="card"><h3>Mid/Side fusion (H5)</h3>
        <p>Applying the same frozen rule independently to Mid and Side channels does not beat Left/Right. Real songs (n=6): delta SNR -0.057 dB, delta EW-LSD -0.0060 dB, 0/6 both-metric wins. Open clips (n=50, 29 groups): delta SNR -0.084 dB (group CI -0.155 to -0.044), delta EW-LSD -0.0074 dB (CI -0.0115 to -0.0047), 13/50 both, 48/50 tone wins. Simple M/S is not supported; the L/R baseline reproduced tracked metrics to 1e-6 dB.</p>
        <p class="small"><a href="{GH}research/experiments/midside-blend.md">Report</a> · <a href="{GH}research/experiments/midside-blend-results.json">Results JSON</a></p></article>
      <article class="card"><h3>Extra objective metrics</h3>
        <p>SI-SDR agrees with SNR. Rule gains are larger on transient frames than steady frames (+1.39 vs +0.95 dB on real songs versus raw AAC; +1.88 vs +1.24 dB on open clips). Stereo is the weakest dimension: raw Opus has lower L/R correlation and side/mid error on 41/50 open clips. Raw rule output exceeds full scale on 6/6 real songs (worst true peak +2.92 dBFS) and 14/50 open clips; the production 0.98 guard removes clipping with SNR and EW-LSD unchanged. One open clip differs slightly from tracked values (disclosed).</p>
        <p class="small"><a href="{GH}research/experiments/extra-metrics.md">Report</a> · <a href="{GH}research/experiments/extra-metrics-results.json">Results JSON</a></p></article>
      <article class="card"><h3>Codec-damage map external check</h3>
        <p>A fixed ridge map trained on the 50 open clips was scored on the 30 already-open U_direct tracks (20 groups), using the diagnostic STFT-domain metric, not the production time-domain metric. At k=0.5, cap=0.75 it gained +0.4487 dB SNR [0.3069, 0.6136] / -0.0306 dB EW-LSD [-0.0572, -0.0113], 29/30 both; a sign-flipped map won 0/30 both and the zero control equals B0. The diagnostic B0 is 24.1800 / 0.4346 versus tracked time-domain 24.5569 / 0.3569. These tracks were already open from TVLocal, so this is not a clean held-out test.</p>
        <p class="small"><a href="{GH}research/experiments/codec-damage-external.md">Report</a> · <a href="{GH}research/experiments/codec-damage-external-results.json">Results JSON</a></p></article>
    </div>
    <p class="table-note">See <a href="open-questions.html#hypotheses">hypotheses H2-H5</a>, <a href="spectrograms.html">residual spectrogram panels</a> and the <a href="{GH}research/experiments/residual-spectrograms.md">residual spectrogram report</a>. None of these studies is promotion evidence or a listening test.</p>
  </div>
</section>
"""

    validation_diagnostics_section = f"""
<section class="section" id="validation-diagnostics" aria-labelledby="validation-diagnostics-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow teal">TVLocal-38 validation-only follow-ups · 2026-12-28</p>
      <h2 id="validation-diagnostics-h">Diagnostics and safe ladder: no arm promotes; listening is predeclared</h2>
      <p>Three predeclared follow-ups used only the 25 validation entries (19 groups). Validation was already exposed during TVLocal-38 design, so these are exploratory and not blind confirmation. The closed <code>U_direct</code> test was not re-run; production stays on <code>rule-v1</code>.</p>
    </div>
    <div class="grid grid-3">
      <article class="card"><h3>Feature, block and smoothness diagnostics</h3>
        <p>All checks D1–D7 passed at code commit <code>e751cf9</code>; 11 trained arms (CPU PyTorch, seed 20261226, 12 epochs) and 2 inference arms ran once, with no arm dropped. Removing spectral features lowered mean ΔSNR by 0.1136 dB (group CI +0.0556 to +0.2050) and removing block/packet features by 0.1232 dB (CI +0.0496 to +0.2259): both <strong>contributing</strong>. Removing local features lowered it by 0.0821 dB (CI +0.0314 to +0.1429), below the predeclared 0.10 dB / 0.005 dB thresholds: <strong>not established</strong>. No block duration met its rule (BF=12 was best descriptively at +0.8359 dB / −0.01865 dB, 25/25 both, but its gain over BF=47 was +0.0722 dB, below 0.10 dB; <strong>not supported</strong>); BF=47 stays. No smoothing setting met its rule (<strong>no benefit</strong>); inference kernels lowered map roughness (mean 0.1066 to 0.0552) without a metric gain.</p>
        <p class="small"><a href="{GH}research/experiments/rulenet-timevarying-diagnostics.md">Report</a> · <a href="{GH}research/experiments/rulenet-timevarying-diagnostics-results.json">Results JSON</a> · <a href="{GH}research/experiments/rulenet-timevarying-diagnostics-predeclared-20261228.md">Protocol</a></p></article>
      <article class="card"><h3>Conservative fallback and safe ladder</h3>
        <p>The predeclared primary <code>L0_gate_three</code> (frozen rule default; fixed <code>fc4000</code> for 1.0 ≤ S &lt; 3.0 dB; fixed <code>meta5</code> for S ≥ 3.0 dB) is <strong>not supported</strong>: mean ΔSNR +0.0201 dB (group CI +0.0000 to +0.0681), mean ΔEW-LSD −0.00042 dB (CI −0.00125 to +0.00000), 2/25 both-metric wins; it selected the rule on 23/25 tracks. Selection adds value over fixed rungs is <strong>not established</strong>. Fixed <code>fc4000</code> is descriptive only (+0.1124 dB / −0.00548 dB, 22/25 both). C7 and C8 safety checks pass.</p>
        <p class="small"><a href="{GH}research/experiments/safe-ladder.md">Report</a> · <a href="{GH}research/experiments/safe-ladder-results.json">Results JSON</a> · <a href="{GH}research/experiments/safe-ladder-predeclared-20261228.md">Protocol</a></p></article>
      <article class="card"><h3>Blind listening study (predeclared)</h3>
        <p>The protocol fixes six seen real songs, FFmpeg <code>ebur128</code> loudness matching to −23 LUFS, the frozen rule versus the higher-SNR single copy (AAC fmt140 for all six), balanced blind A/B preference and ABX trials, a 24-listener target and the analysis rules. The stimulus generator self-check passes on synthetic signals. <strong>Not run; no listener responses exist.</strong></p>
        <p class="small"><a href="{GH}research/experiments/listening-blind-predeclared-20261228.md">Protocol</a> · <a href="{GH}research/scripts/listening_study.py">Generator</a></p></article>
    </div>
    <p class="table-note">The corrected TVLocal loop is still not validated on locked or fresh data; <code>U_platform</code> is empty; no human listening result exists. Paper: <a href="paper.html#validation-diagnostics">Section 3.19</a>.</p>
  </div>
</section>
"""

    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Experiments</p>
    <h1>The full timeline, including what failed</h1>
    <p class="lead">From raw copies to RuleNet, TVLocal-38, codec-damage maps, residual diagnostics and validation-only TVLocal follow-ups. Each card states the question, what changed and what the numbers showed. Negative, shelved and exploratory work stays in the record.</p>
    <div class="pill-row">
      <a class="btn btn-ghost" href="#low-band">Low-band sweep</a>
      <a class="btn btn-ghost" href="#bands">Band profiles</a>
      <a class="btn btn-ghost" href="#uncodec">UnCodec</a>
      <a class="btn btn-ghost" href="#refblend">refblend and mix study</a>
      <a class="btn btn-ghost" href="#rulenet">RuleNet</a>
      <a class="btn btn-ghost" href="#tvlocal">TVLocal-38</a>
      <a class="btn btn-ghost" href="#validation-diagnostics">TVLocal validation diagnostics</a>
      <a class="btn btn-ghost" href="#diagnostics">Residual and stereo diagnostics</a>
    </div>
  </div>
</section>

<section class="section-tight" aria-labelledby="timeline">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Timeline</p>
      <h2 id="timeline">Progression of findings</h2>
    </div>
    <div class="filter-row" role="group" aria-label="Filter stages by status (needs JavaScript)">
      <button type="button" data-filter="all" aria-pressed="true">All</button>
      <button type="button" data-filter="kept" aria-pressed="false">Kept / shipped</button>
      <button type="button" data-filter="study" aria-pressed="false">Study / negative</button>
      <button type="button" data-filter="shelved" aria-pressed="false">Shelved</button>
      <button type="button" data-filter="exploratory" aria-pressed="false">Exploratory</button>
      <button type="button" data-filter="planned" aria-pressed="false">Planned</button>
      <span class="small muted" id="filter-count" aria-live="polite">All stages shown</span>
    </div>
    <ol class="timeline">{''.join(tl)}</ol>
  </div>
</section>

<section class="section" id="low-band" aria-labelledby="low-band-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Deep dive · exploratory</p>
      <h2 id="low-band-h">Raw AAC low-band cutoff sweep</h2>
      <p>{esc(lb['hypothesis'])}</p>
    </div>
    <div class="callout warn">
      <span class="label">Read this first</span>
      <p>The sweep below is exploratory evidence from the same six single-platform songs, and its cutoffs were tuned on them. A follow-up held-out test on 30 controlled tracks at the predeclared 1000 Hz cutoff lost on both metrics (<a href="#low-band-heldout">jump to result</a>). The frozen rule stays in production. See <a href="open-questions.html">open questions</a>.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">Cutoff sweep, all archived variants</p>
        <p class="figure-sub">Top: Δ SNR vs rule. Bottom: tone improvement (−Δ EW-LSD), so up is better in both.</p>
      </div>
      <div class="chart" data-chart="sweep" data-src="data/lowband.json">
        <p class="chart-fallback">Chart needs JavaScript. The table below has every cutoff and metric.</p>
      </div>
    </figure>
    {sweep_tbl}
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">Per-song change at the best mean cutoff (1000 Hz)</p>
        <p class="figure-sub">Positive bars are improvements; red bars are regressions</p>
      </div>
      <div class="chart" data-chart="song-deltas" data-src="data/lowband.json">
        <p class="chart-fallback">Chart needs JavaScript. Per-song values are inside <a href="data/lowband.json">lowband.json</a>.</p>
      </div>
      <figcaption><strong>RJzS9DuzalA</strong> loses SNR at every cutoff (−0.27 to −0.32 dB) while its tone error is nearly flat. The mean gain is carried by five songs, led by 9f0iRfOBb6A (+1.28 dB) and V2uscv1zIds (+1.20 dB). The other five songs improve on both metrics at 1000 Hz.</figcaption>
    </figure>
    <h3>Leave-one-song-out selection</h3>
    <p class="muted">For each held-out song, pick the cutoff with the best mean SNR delta on the other five songs, subject to mean EW-LSD delta ≤ 0. Partial weights are excluded.</p>
    {loso_tbl}
    <h3 id="low-band-heldout">Held-out test on 30 controlled tracks: the cutoff did not transfer</h3>
{heldout_html}
    <h3 id="open-set">Independent open-license test on {os["n_tracks"]} tracks: mixed SNR, small tone gain for the AAC + Opus pair, low band fails</h3>
{open_set_html}
{rulenet_html}
{rulenet_large_html}
    <div class="callout good">
      <span class="label">Gain-matching fix</span>
      <p>{esc(lb['gain_match_note'])}</p>
    </div>
    <h3>What the sweep showed</h3>
    <ul>{findings_lb}</ul>
    <p class="table-note">Machine-readable data: {lowband_json}.</p>
  </div>
</section>
{tvlocal_section}
{diagnostics_section}
{validation_diagnostics_section}
<section class="section" id="bands" aria-labelledby="bands-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Band profiles</p>
      <h2 id="bands-h">Where each codec is strong</h2>
      <p>Mean SNR per frequency band. Numbers are printed in every cell, so the color is a second cue, not the only one. Rows within a group are comparable; real-song rows and controlled rows are not comparable with each other.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">Six real songs, mean per-band SNR (dB)</p>
        <p class="figure-sub">Full song · raw AAC is strongest below 500 Hz · raw Opus is stronger in the top bands</p>
      </div>
      <div class="chart" data-chart="heatmap" data-group="real" data-metric="snr" data-src="data/bands.json">
        <p class="chart-fallback">Chart needs JavaScript. Full SNR and EW-LSD tables are below.</p>
      </div>
      <figcaption><strong>AAC vs Opus:</strong> below 500 Hz the raw AAC copy has higher SNR (Sub, Bass, Low-mid); from 6 kHz up, raw Opus holds more waveform detail in the comparison. The rule blend takes the AAC low band and the Opus upper band, so it beats raw AAC on air-band tone error and raw Opus on lows. The raw AAC &lt;1000 Hz blend changes the lowest three bands.</figcaption>
    </figure>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">30 controlled tracks at nominal 128 kbps, mean per-band SNR (dB)</p>
        <p class="figure-sub">First 20 s · direct encodes · rule rows use leave-one-track-out profiles (MB-01)</p>
      </div>
      <div class="chart" data-chart="heatmap" data-group="controlled" data-metric="snr" data-src="data/bands.json">
        <p class="chart-fallback">Chart needs JavaScript. Full SNR and EW-LSD tables are below.</p>
      </div>
      <figcaption><strong>FDK AAC</strong> leads the low bands by a wide margin; <strong>Opus</strong> keeps content to ~19.5 kHz but has low low-band SNR; <strong>Vorbis</strong> is comparatively strong in 16–20 kHz relative to its cutoff. At 16–20 kHz SNR is low for every codec: the air band is hard for all of them.</figcaption>
    </figure>
    {details("Per-band SNR and EW-LSD tables (real songs and controlled 128 kbps)", bands_fallback)}
  </div>
</section>

<section class="section" id="uncodec" aria-labelledby="uncodec-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow violet">Shelved · neural restoration</p>
      <h2 id="uncodec-h">UnCodec did not beat the rule blend</h2>
      <p>UnCodec is an external PyTorch restoration model with checkpoints for YouTube Opus 251 and AAC 140. We tested it on the six real songs with the blend frozen, seed 1234, RTX 3080, FP16, 4 s chunks. No variant beats the rule on both mean metrics.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">UnCodec variants vs the frozen rule</p>
        <p class="figure-sub">Full song · mean over six real songs · dashed zero = rule blend</p>
      </div>
      <div class="chart" data-chart="uncodec" data-src="data/studies.json">
        <p class="chart-fallback">Chart needs JavaScript. All ten variants are in the table below.</p>
      </div>
      <figcaption><strong>Best mean-SNR variant:</strong> model Opus + raw AAC → blend (amber bar) beats the rule on SNR by +0.149 dB and on tone by −0.013 dB (4/6 songs both), but loses on <code>RJzS9DuzalA</code> and <code>U0jcdVHbgcM</code>. Running the model after the blend loses SNR. Model outputs raise cutoff above 20 kHz, which EW-LSD ≤20 kHz cannot score.</figcaption>
    </figure>
    {unc_tbl}
    <div class="callout violet">
      <span class="label">Status: shelved / archived evidence</span>
      <p>The result JSON stays in the repo, but no model code, checkpoints or runtime are part of the product. These numbers cannot be regenerated from this repo without the external model. Source: <a href="{GH}experiments/studies/uncodec.json">uncodec.json</a>.</p>
    </div>
    <h3 class="mt-2">Filtered band hybrid: the model loses to raw AAC in the low band</h3>
    <p>Starting from the rule blend, we added model or raw-copy pieces only in chosen bands. Model air (16–20 kHz) gave a small SNR gain but worse mean tone error. The model's AAC low band was worse on tone error than the base blend. Raw AAC in the low band was the real signal.</p>
    {filt_tbl}
    <p class="table-note">Source: <a href="{GH}experiments/studies/uncodec_filtered.json">uncodec_filtered.json</a>. These rows predate the full cutoff sweep and agree with it within 0.01 dB for raw AAC &lt;1000 Hz. Cutoffs were chosen on the same six songs.</p>
  </div>
</section>

<section class="section" id="refblend" aria-labelledby="refblend-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Reference-free selection and controlled mixes</p>
      <h2 id="refblend-h">refblend: complexity that did not transfer</h2>
      <p><code>refblend</code> chooses among 48–57 candidate blends per song using only features from the copies. It tuned {studies['refblend']['tuning']['grid_size']} configs on the controlled dev split and evaluated {studies['refblend']['cases']['dataset_song_cases']} dataset-song cases across {studies['refblend']['cases']['unique_tracks']} unique tracks ({studies['refblend']['candidate_counts']['total_evaluated']:,} candidates).</p>
    </div>
    {rb_tbl}
    <p>The controlled gains are large; the real gain is tiny (+0.032 dB SNR, −0.005 dB EW-LSD, 3/6 both-metric wins on 30 s clips). Decision: keep the simple rule for real songs and keep <code>refblend</code> as a study tool.</p>
    {details("Per-song refblend results on real songs (30 s clips)", rb_song_tbl, open_=True)}
    <h3 class="mt-2">Controlled 30-track mix study</h3>
          <p>Twenty-five availability sets × two fusion methods on 30 controlled tracks (first 20 s). Rule rows now use leave-one-track-out family profiles and dev-only profiles reproduce 75/75 locked test-track choices (MB-01); the 30 tracks remain the same corpus.</p>
    <div class="callout">
      <span class="label">Spectral-weighted vs plain average across 750 set/track pairs (30 tracks)</span>
      {paired_html}
      {loto_html}
      <p class="small muted">The track-clustered 95% CI resamples the 30 tracks and is the primary interval (MB-03). The row-level CI treats 750 correlated rows as independent and is kept for comparison.</p>
    </div>
    {mix_tbl}
    {details("All 25 controlled availability sets, both methods", mix_all_tbl)}
  </div>
</section>

<section class="section" id="validation" aria-labelledby="validation-h">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Validation measurements</p>
      <h2 id="validation-h">Null tests, ViSQOL and the synthetic sample</h2>
      <p>These check the direction of the effect; they are not listening tests. No listener responses have been collected.</p>
    </div>
    <h3>Residual null tests</h3>
    <p>The identical-file control passed (lag 0, zero nonzero samples). Both blends beat raw Opus on SNR for 6/6 30 s clips. Spectral blending is closer to the reference on mean absolute spectral error for 6/6 songs; plain average is closer on 5/6.</p>
    {null_tbl}
    <p class="table-note">Source: <a href="{GH}experiments/listening_real/null/manifest.json">null-test manifest</a>. The residual audio pages are local-only because they contain real-song material.</p>
    <h3 class="mt-2">ViSQOL v3 (external measurement)</h3>
    {vq_tbl}
    <p>Differences are small: spectral vs average is +0.02 MOS on controlled test tracks and +0.05 MOS on the four real songs. ViSQOL does not replace blind listening.</p>
    <h3 class="mt-2">Synthetic sample (playable)</h3>
    <p>One project-generated 12 s track (chords, noise, drums) with four lossy copies and two blends. These rows test the code path and give a <a href="audio.html">lawful demo</a>. They are not population evidence and are never pooled with real-song results.</p>
    {syn_tbl}
    <p class="table-note">All 50 rows: <a href="data/audio-tests.json">data/audio-tests.json</a>.</p>
  </div>
</section>
"""
    return layout(
        "experiments.html", "Experiment timeline and deep dives",
        "WaveLoom experiment timeline: single-copy baselines, simple average, rule blend, refblend, UnCodec (shelved), filtered band hybrid and raw AAC low-band sweep, with tables and charts.",
        body,
    )


def build_spectrograms():
    real = {s["id"]: s for s in load("data/real.json")["songs"]}
    caveats = load("data/real.json")["caveats"]
    panels = [
        ("reference", "Reference FLAC", None),
        ("raw-aac", "Raw AAC fmt140", "140"),
        ("raw-opus", "Raw Opus fmt251", "251"),
        ("rule-blend", "Rule blend (frozen)", None),
    ]
    cards = []
    for sid in SONG_ORDER:
        s = real[sid]
        copies = {c["format_id"]: c for c in s["copies"]}
        rule = s["fusions"]["rule_spectral_weighted"]
        figs = []
        for slug, label, fmt_id in panels:
            if slug == "reference":
                cap = f'{s["reference_sample_rate_hz"] / 1000:.1f} kHz source, decoded to 48 kHz'
            elif fmt_id:
                c = copies[fmt_id]
                cap = f'SNR {fmt(c["snr_db"])} dB · EW-LSD {fmt(c["lsd_ew20_db"], 2)} dB · cutoff {c["cutoff_hz"] / 1000:.1f} kHz'
            else:
                cap = f'SNR {fmt(rule["snr_db"])} dB · EW-LSD {fmt(rule["lsd_ew20_db"], 3)} dB · lag {rule["lag_samples"]} samples'
            alt = f'Spectrogram of {s["title"]} ({sid}): {label}, frequency 0 to 22 kHz over {s["duration_s"]:.0f} seconds, brighter means stronger energy.'
            figs.append(
                f'<figure class="spec-panel"><img src="assets/spectrograms/{sid}-{slug}.webp" '
                f'alt="{esc(alt)}" width="1244" height="528" loading="lazy" decoding="async">'
                f'<figcaption><strong>{esc(label)}</strong><span>{esc(cap)}</span></figcaption></figure>'
            )
        res_title = s["title"]
        res_figs = "".join(
            f'<figure class="spec-panel"><img src="assets/spectrograms/{sid}-residual-{slug}.webp" '
            f'alt="Residual magnitude spectrogram for {esc(res_title)} ({sid}): {esc(label)}, fixed 0 to -100 dBFS scale." '
            f'width="1244" height="528" loading="lazy" decoding="async">'
            f'<figcaption><strong>{esc(label)}</strong><span>Gain-matched · fixed 0 to −100 dBFS</span></figcaption></figure>'
            for slug, label in [
                ("aac", "Residual: raw AAC − reference"),
                ("opus", "Residual: raw Opus − reference"),
                ("rule", "Residual: rule blend − reference"),
            ]
        )
        cav = caveats.get(sid)
        cav_html = f'<p class="small" style="color:var(--amber)"><strong>Known caveat:</strong> {esc(cav)}</p>' if cav else ""
        cards.append(f"""
<article class="card spec-song" id="song-{sid}">
  <div class="spec-song-head">
    <h3>{esc(s["title"])} · <code>{sid}</code></h3>
    <span class="small muted">{esc(s["uploader"])} · {s["duration_s"]:.0f} s · {s["n_copies"]} copies · rule pair {esc(", ".join(s["rule_pair_formats"] or []))}</span>
  </div>
  {cav_html}
  <div class="spec-grid">{''.join(figs)}</div>
  <h4 class="mt-1">Residual magnitude (copy − reference)</h4>
  <p class="small muted">Gain-matched residual spectrograms on the same fixed 0 to −100 dBFS scale. Brighter means more remaining error energy. This is magnitude only, not signed error phase; it does not show which copy contributed.</p>
  <div class="spec-grid">{res_figs}</div>
  {details("What to look for in " + s["title"], "<ul>"
           "<li><strong>Raw AAC (fmt140):</strong> the top of the image ends near its measured cutoff; content above is gone, not just quieter.</li>"
           "<li><strong>Raw Opus (fmt251):</strong> energy continues higher, but the top band is partly rebuilt by the codec, so a filled-in spectrogram does not mean the waveform is exact.</li>"
           "<li><strong>Rule blend:</strong> low and mid detail comes from AAC, upper bands from Opus. The blend cannot recover what neither copy contains.</li>"
           "<li>Brightness shows energy at a time and frequency. It does not measure whether the result sounds closer; that needs metrics and listening.</li>"
           "</ul>")}
</article>""")

    synth = [
        ("reference", "Reference (synthetic)", "Clean 12 s project-generated reference"),
        ("raw-aac", "Raw AAC copy", "AAC 128 kbps copy"),
        ("raw-opus", "Raw Opus copy", "Opus copy"),
        ("rule-blend", "Spectral-weighted blend", "Spectral-weighted fusion of the synthetic copies"),
    ]
    syn_figs = "".join(
        f'<figure class="spec-panel"><img src="assets/spectrograms/synthetic-{slug}.webp" '
        f'alt="Spectrogram of the synthetic 12 second reference: {esc(label)}, frequency 0 to 22 kHz." '
        f'width="1244" height="528" loading="lazy" decoding="async">'
        f'<figcaption><strong>{esc(label)}</strong><span>{esc(cap)}</span></figcaption></figure>'
        for slug, label, cap in synth
    )

    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Spectrogram gallery · images only</p>
    <h1>Seeing where codecs differ</h1>
    <p class="lead">Each song shows the lossless reference, the raw AAC copy, the raw Opus copy and the frozen rule blend on the same frequency scale, color map and dynamic range, plus gain-matched residual magnitude panels (copy minus reference). These are derived images. <strong>Real-song audio is not hosted.</strong></p>
    <div class="callout warn">
      <span class="label">Publication rule</span>
      <p>No <code>&lt;audio&gt;</code> element, download link or clip exists on this page for any real song. Playable audio is limited to the project-generated synthetic sample on <a href="audio.html">the audio page</a>.</p>
    </div>
    <div class="spec-legend">
      <span class="spec-scale"><span>Quiet (−100 dBFS)</span><span class="grad" aria-hidden="true"></span><span>Loud (0 dBFS)</span></span>
      <span>Hann window · linear 0–22 kHz · log display scale · 100 dB range · magma colormap</span>
      <span>48 kHz stereo mixdown · same settings for every panel · residual panels: gain-matched copy − reference, fixed 0 to −100 dBFS magnitude</span>
    </div>
  </div>
</section>
<section class="section-tight">
  <div class="wrap">
    {''.join(cards)}
  </div>
</section>
<section class="section" aria-labelledby="synth-spec">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Synthetic comparison · playable audio allowed</p>
      <h2 id="synth-spec">The 12 s project-generated sample</h2>
      <p>The same four views for the cleared synthetic reference. You can listen to these files on <a href="audio.html">the audio page</a> because the project generated them (CC0 1.0).</p>
    </div>
    <div class="spec-grid four">{syn_figs}</div>
    <p class="table-note">How these images were made: <code>ffmpeg</code> <code>showspectrumpic</code>, plot size 960×400 (1244×528 px output including axes and legend), <code>aresample=48000</code>, <code>color=magma</code>, <code>scale=log</code>, <code>fscale=lin</code>, <code>win_func=hann</code>, <code>start=0</code>, <code>stop=22000</code>, <code>drange=100</code>. Rule-blend WAVs were generated with <code>audio-reconstruct blend --config presets/rule-v1.json</code> and then rendered to images; the audio files were deleted after rendering and never committed. Residual panels use the same aligned, gain-matched items minus the reference on a fixed magnitude scale; method and checks: <a href="{GH}research/experiments/residual-spectrograms.md">residual spectrograms report</a>.</p>
  </div>
</section>
"""
    return layout(
        "spectrograms.html", "Spectrogram gallery",
        "Spectrograms of six real songs: reference FLAC, raw AAC, raw Opus, the WaveLoom rule blend and gain-matched residual magnitude panels. Images only; no real-song audio is hosted.",
        body,
    )


def build_data():
    cp = load("data/codec-profiles.json")
    real = load("data/real.json")
    at = load("data/audio-tests.json")
    s = SUMMARY
    sizes = {
        "summary.json": ("Headline numbers, dataset counts, progression points and findings", "charts and cards"),
        "real.json": ("Six real songs: raw copies, fusions, per-song wins, rejected reference, caveats", "full-song real results"),
        "lowband.json": ("Raw AAC cutoff sweep: 12 variants, per-song values, bands, leave-one-song-out selection, plus the 30-track held-out test", "low-band experiment"),
        "tvlocal.json": ("TVLocal-38 locked test per-track rows for candidate, controls and baselines; validation-only local time–frequency improvement grids", "3D experiment charts"),
        "methods.json": ("Experiment timeline: questions, changes, statuses, links", "experiments page"),
        "bands.json": ("Per-band SNR and EW-LSD means: real songs and controlled 128 kbps codecs", "heatmaps"),
        "codec-profiles.json": ("Controlled codec matrix (19 lossy variants + 10 FLAC anchors) and family profiles", "codec charts and tables"),
        "studies.json": ("UnCodec variants, filtered hybrids, refblend, mix study, ViSQOL, null tests", "studies and validation"),
        "reviews.json": ("Eight agent review passes with issue lists and site update status", "reviews page"),
        "audio-tests.json": ("50 synthetic-sample rows (one 12 s track, 25 sets × 2 methods)", "synthetic sample"),
    }
    data_rows = []
    for name, (desc, usage) in sizes.items():
        p = DOCS / "data" / name
        kb = p.stat().st_size / 1024
        data_rows.append([f'<a href="data/{name}"><code>{name}</code></a>', esc(desc), f"{kb:.0f} KB", esc(usage)])
    data_tbl = table([("File", False), ("Contents", False), ("Size", True), ("Used by", False)], data_rows, cls="table-compact")

    # 128 kbps table
    key128 = [c for c in cp["controlled"] if c["target_kbps"] == 128 and not c["anchor"]]
    order = ["aac_ff_128", "aac_fdk_128", "mp3_128", "opus_128", "vorbis_128"]
    key128.sort(key=lambda c: order.index(c["encode_id"]) if c["encode_id"] in order else 99)
    rows128 = [[
        f'<code>{esc(c["encode_id"])}</code>', esc(c["codec"]), esc(c["encoder"]),
        fmt(c["file_bitrate_kbps"], 1), fmt(c["snr_db"]), fmt(c["lsd_ew20_db"]),
        fmt(c["lsd_ew16_db"]), fmt(c["cutoff_hz"], 0), fmt(c["true_peak_dbfs"]),
    ] for c in key128]
    tbl128 = table([("Variant", False), ("Codec", False), ("Encoder", False), ("Actual kbps", True), ("SNR dB", True),
                    ("EW-LSD ≤20k", True), ("EW-LSD ≤16k", True), ("Cutoff Hz", True), ("True peak dBFS", True)],
                   rows128, cls="table-compact",
                   caption="Controlled matrix, 30 tracks, 20 s clips, direct encodes. Spread at 128 kbps: SNR 4.98 dB, EW-LSD ≤20k 0.77 dB, cutoff 3,999 Hz.")
    all_rows = [[
        f'<code>{esc(c["encode_id"])}</code>', "anchor" if c["anchor"] else "lossy", esc(c["codec"]),
        fmt(c["file_bitrate_kbps"], 1), fmt(c["snr_db"]), fmt(c["lsd_ew20_db"]),
        fmt(c["lsd_ew16_db"]), fmt(c["cutoff_hz"], 0), fmt(c["true_peak_dbfs"]), fmt(c["side_snr_db"]),
    ] for c in cp["controlled"]]
    all_tbl = table([("Variant", False), ("Kind", False), ("Codec", False), ("Actual kbps", True), ("SNR dB", True),
                     ("EW-LSD ≤20k", True), ("EW-LSD ≤16k", True), ("Cutoff Hz", True), ("True peak dBFS", True), ("Side SNR dB", True)],
                    all_rows, cls="table-compact",
                    caption="All 19 lossy variants and 10 downsampled FLAC anchors. MUSDB18-HQ source audio is academic/non-commercial and not hosted.")

    fam_rows = []
    for key, label in [("family_profiles_128", "Controlled 128 kbps family means (30 tracks)"), ("real_family_profiles", "Real platform copies (6 songs, all available copies)")]:
        src = cp.get(key) or {}
        for fam, v in src.items():
            fam_rows.append([
                esc(label), esc(fam), str(v.get("n_songs", "")), str(v.get("n_entries", "")),
                fmt(v.get("bitrate_kbps_mean"), 1), fmt(v.get("snr_db_mean")), fmt(v.get("lsd_ew20_db_mean")),
                fmt(v.get("low_band_snr_db")), fmt(v.get("high_band_snr_db")), fmt(v.get("cutoff_hz_mean"), 0),
            ])
    fam_tbl = table([("Group", False), ("Family", False), ("Songs", True), ("Entries", True), ("kbps", True),
                     ("SNR dB", True), ("EW-LSD dB", True), ("Low-band SNR", True), ("High-band SNR", True), ("Cutoff Hz", True)],
                    fam_rows, cls="table-compact",
                    caption="Family profiles pool both AAC encoders in the controlled 128 set (60 entries) and all AAC/Opus copies in the real set. The real family table pools different bitrates.")

    # real per-song table
    rs_rows = []
    for song in real["songs"]:
        copies = {c["format_id"]: c for c in song["copies"]}
        rule = song["fusions"]["rule_spectral_weighted"]
        aac = copies.get("140", {})
        opus = copies.get("251", {})
        rs_rows.append([
            f'<a href="spectrograms.html#song-{song["id"]}"><code>{song["id"]}</code></a><br><span class="small muted">{esc(song["title"])} · {esc(song["uploader"])}</span>',
            fmt(song["duration_s"], 0),
            f'{fmt(aac.get("snr_db"))} / {fmt(aac.get("lsd_ew20_db"), 2)}',
            f'{fmt(opus.get("snr_db"))} / {fmt(opus.get("lsd_ew20_db"), 2)}',
            f'<strong>{fmt(rule["snr_db"])} / {fmt(rule["lsd_ew20_db"], 3)}</strong>',
            f'{fmt(aac.get("cutoff_hz"), 0)} / {fmt(opus.get("cutoff_hz"), 0)}',
        ])
    rs_tbl = table([("Song", False), ("Seconds", True), ("Raw AAC SNR / LSD", True), ("Raw Opus SNR / LSD", True),
                    ("Rule blend SNR / LSD", True), ("Cutoffs AAC / Opus Hz", True)],
                   rs_rows, cls="table-compact",
                   caption="Six real songs, full-song metrics after alignment and one least-squares gain. Rule blend means: 20.295 dB SNR / 0.565 dB EW-LSD. All values from experiments/real/results.json.")

    # all copies
    copy_rows = []
    for song in real["songs"]:
        for c in song["copies"]:
            copy_rows.append([f'<code>{song["id"]}</code>', f'fmt{c["format_id"]}', esc(c["family"]), fmt(c["file_bitrate_kbps"], 1),
                              fmt(c["snr_db"]), fmt(c["lsd_ew20_db"], 3), fmt(c["cutoff_hz"], 0), str(c["lag_samples"])])
    copies_tbl = table([("Song", False), ("Format", False), ("Family", False), ("kbps", True), ("SNR dB", True),
                        ("EW-LSD dB", True), ("Cutoff Hz", True), ("Lag samples", True)], copy_rows, cls="table-compact",
                       caption="All 30 raw platform copies across six songs (AAC fmt139/140, Opus fmt249/250/251). A positive lag means the copy is behind the reference in the aligned overlap.")

    # synthetic rows
    syn_rows = [[esc(r["set_id"]), esc(r["method"]), esc(", ".join(r["chosen_members"] or [])), fmt(r["snr_db"]),
                 fmt(r["lsd_ew20_db"], 3), signed(r["delta_snr_vs_best"], 2), signed(r["delta_lsd_vs_best"], 3),
                 "yes" if r["beats_best_snr"] else "no", "yes" if r["beats_best_lsd"] else "no"] for r in at["rows"]]
    syn_tbl = table([("Set", False), ("Method", False), ("Chosen", False), ("SNR dB", True), ("EW-LSD dB", True),
                     ("Δ SNR vs best", True), ("Δ EW-LSD vs best", True), ("Beats best SNR", False), ("Beats best LSD", False)],
                    syn_rows, cls="table-compact", caption="All 50 rows for the one 12 s synthetic track.")

    defs = [
        ("SNR gain (dB)", "Waveform accuracy against the lossless reference after alignment and one overall least-squares gain. Higher is better."),
        ("EW-LSD ≤20 kHz (dB)", "Energy-weighted log-spectral distance from 0 to 20 kHz after the same alignment and gain. Lower is better. It does not score content above 20 kHz."),
        ("Per-band SNR / EW-LSD", "The same measures inside nine bands: Sub &lt;60, Bass 60–250, Low-mid 250–500, Mid 500–2k, Upper-mid 2k–6k, Presence 6k–10k, Brilliance 10k–16k, Air 16k–20k, Air 20k–24k."),
        ("Cutoff (Hz)", "Highest frequency within 60 dB of the strongest spectral bin. A bandwidth check, not a quality score; the active rule does not use it."),
        ("Alignment lag", "Sample offset found by FFT cross-correlation on a high-energy probe (12 s, search up to ±8 s), then crop to overlap. Frames are 48 kHz stereo."),
        ("Gain matching", "One least-squares gain per comparison; band-weighted blends match every input to source 0 before mixing (fixed after R3)."),
        ("Both-metric win", "A song where the candidate beats the baseline on SNR and EW-LSD at the same time. A mean gain alone does not imply both-metric wins."),
        ("Best single copy", "Per song, the copy with the highest SNR for the SNR comparison and the copy with the lowest EW-LSD for the tone comparison (they can differ)."),
        ("Rule baseline (full song)", "Frozen rule blend of fmt140 AAC + fmt251 Opus (spectral-weighted), six full songs: 20.295 dB SNR / 0.565 dB EW-LSD."),
        ("Rule baseline (30 s clip)", "The same rule on 30 s clips from 30 s: 20.986 dB SNR / 0.465 dB EW-LSD. Do not mix it with full-song baselines."),
        ("Controlled matrix", "30 MUSDB18-HQ tracks, first 20 s, direct encodes at 64–160 kbps (570 lossy rows) + 300 downsampled FLAC anchor rows. Not comparable to real platform copies."),
        ("Recovered / improved %", "Used only in null-test spectral tables: (raw Opus error − version error) ÷ raw Opus error × 100 on one fixed error metric. Relative to raw Opus, not a percent of sound quality; negative means worse than raw Opus."),
        ("Δ vs rule", "Candidate mean minus rule-blend mean on the same songs and window. For EW-LSD, negative is better."),
        ("Mean over six songs", "Arithmetic mean of per-song values. Six songs from one platform: a small, tuned sample. Per-song wins and medians are reported next to means."),
    ]
    defs_rows = [[f"<strong>{esc(k)}</strong>", v if k == "Per-band SNR / EW-LSD" else esc(v)] for k, v in defs]
    defs_tbl = table([("Term", False), ("Meaning", False)], defs_rows, cls="table-compact")

    lic_rows = [
        ["Code (<code>src/</code>, <code>tools/</code>)", "MIT", '<a href="' + GH + 'LICENSE">LICENSE</a>', "Use, change and share with credit."],
        ["Research text, charts, tables, JSON data", "CC BY 4.0", '<a href="' + GH + 'LICENSE-CONTENT">LICENSE-CONTENT</a>', "Credit WaveLoom / Alec McCutcheon and link the license."],
        ["Project-generated synthetic audio", "CC0 1.0", '<a href="' + GH + 'LICENSE-AUDIO">LICENSE-AUDIO</a>', "Public-domain dedication; credit is still given."],
        ["Real-song audio (six test songs)", "Not hosted", "—", "Never committed or served. Only derived numbers, charts and spectrogram images appear."],
        ["MUSDB18-HQ controlled audio", "Academic / non-commercial; some tracks CC BY-NC-SA", "—", "Local-only source audio. Only metrics, profiles and tables are published."],
        ["UnCodec model results", "Archived evidence", '<a href="' + GH + 'experiments/studies/uncodec.json">uncodec.json</a>', "No model code or checkpoints in the repo or product."],
    ]
    lic_tbl = table([("Material", False), ("License / status", False), ("File", False), ("Notes", False)], lic_rows, cls="table-compact")

    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Data · sanitized downloads and definitions</p>
    <h1>Every number has a source file</h1>
    <p class="lead">The JSON files under <code>docs/data/</code> are built from the tracked result files. Local filesystem paths and raw audio path fields are removed; numeric values are unchanged. No audio is in these files.</p>
    <div class="pill-row">
      <a class="btn btn-primary" href="data/summary.json">summary.json</a>
      <a class="btn btn-ghost" href="data/real.json">real.json</a>
      <a class="btn btn-ghost" href="data/lowband.json">lowband.json</a>
      <a class="btn btn-ghost" href="audio/manifest.json">audio manifest</a>
    </div>
  </div>
</section>

<section class="section" aria-labelledby="downloads">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Downloads</p>
      <h2 id="downloads">Site data files</h2>
    </div>
    {data_tbl}
    <p class="table-note">Built by <code>tools/build_site_data.py</code> from <code>experiments/real/results.json</code>, <code>experiments/profiles/profiles.json</code>, <code>experiments/studies/*.json</code>, <code>experiments/validation/results/*</code>, <code>experiments/listening_real/null/manifest.json</code> and <code>research/experiments/low-band-results.json</code>. What changed from the raw archive: local paths, raw audio path fields and presentation-only detail were removed; all reported metrics are the same. Raw archive files live on <a href="{README_URL}">GitHub</a>. <code>docs/data/tvlocal.json</code> is written by <code>research/models/rulenet/tvlocal.py viz-data</code> from the tracked TVLocal results plus a validation-only local diagnostic.</p>
  </div>
</section>

<section class="section" aria-labelledby="definitions">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Definitions</p>
      <h2 id="definitions">What the numbers mean</h2>
    </div>
    {defs_tbl}
  </div>
</section>

<section class="section" aria-labelledby="real-table">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Real songs</p>
      <h2 id="real-table">Six full songs: raw copies and rule blend</h2>
      <p>Known caveats: <code>OrhLn2XjMa8</code> reference decode error near 71.9 s; <code>RJzS9DuzalA</code> streams start 2.34 s before the reference; <code>U0jcdVHbgcM</code> rejects model air and plain-average tone changes. One rejected song (<code>zbcwKVOpeKM</code>) is excluded because its FLAC reference matched fmt251 at 50.34 dB SNR.</p>
    </div>
    {rs_tbl}
    {details("All 30 raw copies (fmt139/140 AAC, fmt249/250/251 Opus)", copies_tbl)}
  </div>
</section>

<section class="section" aria-labelledby="codec-data">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Controlled codec matrix</p>
      <h2 id="codec-data">Codecs at 128 kbps: no family wins everything</h2>
      <p>30 MUSDB18-HQ tracks, first 20 s, direct encodes from a lossless reference. At the same nominal bitrate the codec means spread by 4.98 dB SNR, 0.77 dB EW-LSD ≤20 kHz and 3,999 Hz cutoff. FDK AAC has the best SNR; Opus has the lowest tone error and widest cutoff; AAC is strongest in the low bands.</p>
    </div>
    <figure class="figure">
      <div class="figure-head">
        <p class="figure-title">Five codec families at nominal 128 kbps</p>
        <p class="figure-sub">30 controlled tracks · mean over tracks · teal bar = best in panel</p>
      </div>
      <div class="chart" data-chart="codec-bars" data-src="data/codec-profiles.json">
        <p class="chart-fallback">Chart needs JavaScript. The table below has the same values.</p>
      </div>
      <figcaption>Actual file bitrates differ slightly from nominal (AAC ffmpeg 131.6 kbps, FDK 129.5, Opus 131.7, MP3 128.0, Vorbis 118.1). Absolute values are not comparable to the six real platform songs.</figcaption>
    </figure>
    {tbl128}
    {details("All 19 lossy variants and 10 FLAC anchors", all_tbl)}
    <h3 class="mt-2">Family profiles</h3>
    {fam_tbl}
  </div>
</section>

<section class="section" aria-labelledby="synth-data">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Synthetic sample</p>
      <h2 id="synth-data">One 12 s track, 25 sets × 2 methods</h2>
      <p>Project-generated audio (CC0). Playable on the <a href="audio.html">audio page</a>. These rows test the code path and are never pooled with real-song results.</p>
    </div>
    {details("All 50 synthetic-sample rows", syn_tbl, open_=True)}
  </div>
</section>

<section class="section" aria-labelledby="licenses">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Licenses</p>
      <h2 id="licenses">What you may reuse</h2>
    </div>
    {lic_tbl}
  </div>
</section>
"""
    return layout(
        "data.html", "Data and definitions",
        "Sanitized WaveLoom data downloads, metric definitions, real-song and controlled codec tables, synthetic rows and licenses.",
        body,
    )


def build_audio():
    manifest = load("audio/manifest.json")
    cards = []
    for m in manifest["files"]:
        role_cls = {"reference": "role-reference", "lossy copy": "role-lossy", "blend": "role-blend"}.get(m["role"], "")
        role_label = {"reference": "Reference", "lossy copy": "Lossy copy", "blend": "Blend"}.get(m["role"], m["role"])
        cards.append(f"""
<article class="card clip-card {role_cls}">
  <div class="pill-row">{badge(role_label, 'no-dot ' + ('kept' if m['role'] == 'reference' else 'study' if m['role'] == 'lossy copy' else 'kept'))}{badge('CC0 1.0', 'no-dot shelved')}</div>
  <h3>{esc(m["title"])}</h3>
  <audio controls preload="none" src="{esc(m["url"])}">
    Your browser cannot play this file. <a href="{esc(m['url'])}">Download the synthetic clip</a>.
  </audio>
  <p class="small">{esc(m["description"])}</p>
  <p class="small muted"><strong>What it shows:</strong> {esc(m["demonstrates"])}</p>
  <p class="clip-meta">{m["duration_s"]:.2f} s · {esc(m["codec"])} · {m["sample_rate_hz"] / 1000:.1f} kHz · {m["channels"]} channels · {m["bytes"] / 1024:.0f} KB</p>
  <p class="hash" title="SHA-256: {esc(m['sha256'])}">sha256 {esc(m['sha256'][:24])}…</p>
</article>""")
    mrows = []
    for m in manifest["files"]:
        mrows.append([
            f'<a href="{esc(m["url"])}"><code>{esc(m["file"])}</code></a>', esc(m["title"]),
            esc(m["license"]), "WaveLoom project" if "WaveLoom" in m["author"] else esc(m["author"]),
            f'{m["duration_s"]:.2f} s', f'{m["bytes"] / 1024:.0f} KB',
            f'<span class="hash">{esc(m["sha256"][:16])}…</span>',
        ])
    mtbl = table([("File", False), ("Title", False), ("License", False), ("Author", False), ("Length", True), ("Size", True), ("SHA-256", False)],
                 mrows, cls="table-compact", caption="Manifest entries. Full hashes, dates, sources and descriptions: docs/audio/manifest.json. All audio here is project-generated synthetic audio under CC0 1.0.")

    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Audio · cleared clips only</p>
    <h1>Synthetic and cleared lossless test audio only</h1>
    <p class="lead">A 12-second synthetic mix made by this project: chords, noise and drums. Four lossy copies and two blends let you hear what the codecs do. <strong>No real-song audio is hosted anywhere on this site.</strong></p>
    <div class="callout good">
      <span class="label">Why these files are allowed</span>
      <p>The WaveLoom project generated the reference, so it can publish the copies and blends under <strong>CC0 1.0</strong> (<a href="{GH}LICENSE-AUDIO">LICENSE-AUDIO</a>). Every file is listed in <a href="audio/manifest.json">the audio manifest</a> with its SHA-256 hash. Nothing from the six real test songs appears here.</p>
    </div>
    <div class="callout warn">
      <span class="label">Listening is not a controlled test</span>
      <p>These clips are a demo and a sanity check. The page uses no loudness matching beyond the files themselves, and no listener responses have been collected. A blend sounding “cleaner” is not proof that it is closer to the reference. A predeclared loudness-matched blind listening protocol exists at <a href="{GH}research/experiments/listening-blind-predeclared-20261228.md">listening-blind-predeclared-20261228.md</a>; it has not been run and no responses are collected here.</p>
    </div>
  </div>
</section>

<section class="section-tight" aria-labelledby="clips">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Players</p>
      <h2 id="clips">Reference, four lossy copies, two blends</h2>
      <p>All seven clips are 48 kHz stereo FLAC or the lossy copy format. Players do not autoplay. The reference is first; then AAC, Opus, MP3 and Vorbis copies; then the spectral-weighted and plain-average blends.</p>
    </div>
    <div class="audio-clips">{''.join(cards)}</div>
  </div>
</section>

<section class="section" aria-labelledby="third-party">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Third-party audio</p>
      <h2 id="third-party">None yet</h2>
      <p>Third-party public-domain or CC0 lossless music is planned for a held-out retest. If it is added, it will appear in its own section with full attribution, source link, license and hash, kept separate from the synthetic sample. The controlled MUSDB18-HQ audio and the real platform copies stay local-only forever.</p>
    </div>
  </div>
</section>

<section class="section" aria-labelledby="manifest">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Manifest</p>
      <h2 id="manifest">Hashes and licenses</h2>
    </div>
    {mtbl}
    <p class="table-note">Machine-readable manifest: <a href="audio/manifest.json">audio/manifest.json</a>. CI checks that every audio file under <code>docs/audio/</code> is listed in the manifest with a matching SHA-256, and that no <code>&lt;audio&gt;</code> element appears outside this page.</p>
  </div>
</section>
"""
    return layout(
        "audio.html", "Cleared audio (synthetic only)",
        "Playable audio on WaveLoom: seven project-generated synthetic clips under CC0 1.0. No real-song audio is hosted.",
        body,
    )


def build_reviews():
    rv = load("data/reviews.json")
    cards = []
    total = 0
    addressed = 0
    openish = 0
    for r in rv["reviewers"]:
        issues = r["issues"]
        total += len(issues)
        for i in issues:
            st = (i.get("status") or "").lower()
            if st.startswith("addressed"):
                addressed += 1
            elif st.startswith("open") or st.startswith("partly") or st.startswith("acknowledged"):
                openish += 1
        rows = []
        for i in issues:
            status = i.get("status", "")
            rows.append([
                f'<div><span class="mono small muted">{esc(i["id"])}</span> {sev_badge(i.get("severity", ""))}</div>'
                f'<div><strong>{esc(i["title"])}</strong></div>'
                f'<div class="small muted">{esc((i.get("detail") or "")[:340])}{"…" if len(i.get("detail") or "") > 340 else ""}</div>',
                badge(status),
                f'<span class="small">{esc(i.get("note") or "")}</span>',
            ])
        itbl = table([("Issue", False), ("Status", False), ("What changed / what is open", False)], rows, cls="table-compact")
        cards.append(f"""
<article class="card reviewer" id="{esc(r['id'].lower())}">
  <div class="reviewer-head">
    <span class="badge no-dot kept">{esc(r['id'])}</span>
    <h2>{esc(r['name'])}</h2>
    <a class="small" href="{GH}{esc(r['report'])}">Full report (Markdown) →</a>
  </div>
  <p class="reviewer-summary">{esc(r['summary'])}</p>
  {itbl}
</article>""")
    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Reviews</p>
    <h1>Eight agent reviews, including the uncomfortable findings</h1>
    <p class="lead">Eight agent review passes checked arithmetic, leakage, tuning bias, architecture, publication risk, reproducibility, the TVLocal-38 follow-up and the full research direction of the public atlas. <strong>All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review.</strong> Status notes say what changed for this site and what is still open. Nothing is hidden because it is negative.</p>
    <div class="grid grid-3 mt-1">
      <div class="card metric-card"><span class="kicker">Issues recorded</span><span class="value">{total}</span><span class="unit">across eight agent reports</span></div>
      <div class="card metric-card"><span class="kicker">Addressed for the public site</span><span class="value">{addressed}</span><span class="unit">documented, fixed or clarified</span></div>
      <div class="card metric-card"><span class="kicker">Open or partly open</span><span class="value">{openish}</span><span class="unit">mostly tests, listening and tooling</span></div>
    </div>
    <p class="small muted mt-1">Statuses were assigned after the public-site fixes. <strong>All review passes R1–R8 are agent reviews (AI sub-agents), not human peer review.</strong> R1/R2/R4/R6/R7/R8 issue lists come from their JSON files; R3 comes from the low-band report; R5 comes from the audio inventory. R7 is the 2026-12-28 TVLocal-38 follow-up; R8 is the 2026-12-28 research-direction and full-atlas review. “Addressed” means the public docs/site handle the issue — it does not mean a held-out experiment has run.</p>
  </div>
</section>
<section class="section-tight">
  <div class="wrap">
    {''.join(cards)}
    <div class="callout">
      <span class="label">Reports on GitHub</span>
      <p><a href="{GH}research/reviews/data-integrity.md">R1 data integrity</a> · <a href="{GH}research/reviews/methods-bias.md">R2 methods and bias</a> · <a href="{GH}research/reviews/low-band-experiments.md">R3 low-band experiment</a> · <a href="{GH}research/reviews/architecture.md">R4 architecture</a> · <a href="{GH}research/reviews/publication-audio.md">R5 publication and audio</a> · <a href="{GH}research/reviews/reproducibility.md">R6 reproducibility</a> · <a href="{GH}research/reviews/tvlocal-review.md">R7 TVLocal-38 follow-up</a> · <a href="{GH}research/reviews/research-direction-review.md">R8 research direction and full atlas</a> · <a href="{GH}research/reviews/site-outline.md">R5 site outline</a>.</p>
    </div>
  </div>
</section>
"""
    return layout(
        "reviews.html", "Agent reviews",
        "WaveLoom agent reviews: eight agent review passes (R1-R8) covering data integrity, methods and bias, low-band experiments, architecture, publication/audio, reproducibility, the TVLocal-38 follow-up and the full research direction. Not human peer review.",
        body,
    )


def build_open_questions():
    limits = [
        ("Six real songs from one platform", "Every real-song mean is over six songs from one platform and often derived from the same platform master. Do not treat it as a population estimate. Soft limits: one genre mix, one master chain, one source of copies."),
        ("The low-band cutoff failed held-out and open tests", "The six-song sweep picked 1000 Hz (+0.537 dB SNR), tuned on the same six songs. On 30 controlled tracks the predeclared 1000 Hz variant lost on both metrics: ΔSNR −0.95 dB (CI −1.26 to −0.65), ΔEW-LSD +0.059 dB (CI 0.048 to 0.072), 0/30 both-metric wins; test split −1.01 dB. On 50 independent open-license tracks it also failed: mean ΔSNR was near zero at −0.13 dB (CI −0.97 to +0.97; group CI −1.02 to +1.35), mean ΔEW-LSD was worse at +0.039 dB (CI 0.012 to 0.059; group CI 0.005 to 0.062), and it won both metrics on 6/50 tracks. The frozen rule stays in production."),
        ("No listening test", "No listener responses exist. A loudness-matched blind listening protocol is predeclared in research/experiments/listening-blind-predeclared-20261228.md (six seen real songs, FFmpeg ebur128 loudness match to -23 LUFS, frozen rule vs higher-SNR single copy, blind A/B and ABX, 24-listener target; generator self-check passes; not run). ViSQOL is an estimate (differences of 0.01–0.05 MOS are small); SNR, EW-LSD, SI-SDR and other objective metrics are not audibility scores. A metric gain can be inaudible or unpleasant."),
        ("Metric scope and headroom (MB-06)", "Rerunnable result files record SNR ≤20 kHz beside EW-LSD ≤20 kHz, sample peak, 4x true peak and share of samples above 0.99. An extra-metrics study adds SI-SDR, transient vs steady frame SNR and stereo preservation: SI-SDR agrees with SNR, rule gains are larger on transient frames than steady frames, and stereo is the weakest dimension. Raw real-song rule blends exceed full scale (worst true peak 2.92 dBFS; 6/6 real and 14/50 open clips) and rely on the production 0.98 peak guard, which removes clipping without changing SNR or EW-LSD. Orh carries a reference-glitch flag. Archived model rows cannot be rerun and still lack these fields."),
        ("Learned weights have a domain gap (RuleNet and TVLocal-38)", "RuleNet variants improved held-out 128k clips but did not beat the frozen rule on real songs. The predeclared TVLocal-38 model passed validation and all locked U_direct mean thresholds (+0.9813 dB SNR, group CI +0.598 to +1.398; −0.02757 dB EW-LSD, CI −0.0508 to −0.0124; 24/30 both), but failed the automatic failure margin on one group (Jared Sagar: ΔEW-LSD +0.01088 dB above the +0.010 dB limit). A post-test audit found a block-count bug in the locked test loop; it is fixed in main and the locked test is not re-run. Validation-only follow-ups ran once: D1–D7 checks passed at code commit e751cf9; removing spectral or block/packet features met the predeclared loss rule, removing local features did not; no block duration or weight smoothing setting met its rule (BF=47 stays); the safe-ladder primary gate was not supported (+0.0201 dB SNR, 2/25 both, selected the rule 23/25). The corrected loop is still not validated on locked or fresh data, U_platform is empty, no listener responses exist and production stays on rule-v1."),
        ("Residual and stereo diagnostics are exploratory", "On 50 open clips the complex AAC–Opus residual correlation is +0.0229 overall and +0.0417 per band, but +0.377 in 16–20 kHz, the reverse of H3 as stated. The H2 equal-power bound is +2.90 dB and the constrained scalar optimum is +1.88 dB. H4 transient-minus-steady correlation includes zero. Simple Mid/Side blending lost to L/R on both metrics on the open set (ΔSNR −0.084 dB, 13/50 both) and on real songs (0/6 both). A codec-damage external check on 30 already-open U_direct tracks is exploratory (STFT-domain diagnostic metric, not clean held-out). These are reference-informed or exploratory diagnostics, not promotion evidence."),
        ("Alignment is sample-level only", "The aligner crops to overlap after integer/FFT lag search. Small clock drift, resampling differences and edits inside a song are not modelled. <code>RJzS9DuzalA</code> has a 2.34 s start offset."),
        ("Reference quality varies", "<code>OrhLn2XjMa8</code> has a FLAC decode error near 71.9 s. One song (<code>zbcwKVOpeKM</code>) was rejected because its reference looked derived from fmt251. Other references are assumed independent but not proven masters."),
        ("Rule gains and family ordering are only partly confirmed outside the 30 tracks", "Rule choices replay with the target track removed from matched-128 family profiles: 150/150 rows match, family order is unchanged in 30/30 folds, and dev-only profiles reproduce 75/75 locked test-track choices. On 50 independent open-license tracks in 29 recording groups (24 initial plus 26 expansion from 22 new groups), fixed profiles still picked MP3+Opus on 50/50, but the rule's mean SNR gain is not confirmed (ΔSNR −1.17 dB, track CI −2.86 to +0.21, group CI −3.40 to +0.37; median +0.44 dB; both-metric wins 30/50). Mean tone error was lower at track level (ΔEW-LSD −0.038 dB, track CI −0.070 to −0.001) but not at group level (group CI −0.078 to +0.005 includes zero). The AAC ffmpeg + Opus pair (same pairing as rule-v1, on 128k proxies) won both on 41/50; its tone gain holds at group level (ΔEW-LSD −0.050 dB, group CI −0.081 to −0.014) while its SNR gain is mixed (ΔSNR +0.51 dB, group CI −1.01 to +1.43). The set is skewed (20/50 tracks from three groups; 24/29 groups have one track) and a few tracks where the Opus copy is much weaker than the best copy pull the mean SNR down; external confirmation remains partial."),
        ("Confidence intervals cluster by track", "Overall paired CIs now resample the 30 tracks: ΔSNR −0.31 dB (CI −0.35 to −0.27) and ΔEW-LSD −0.040 dB (CI −0.056 to −0.026) over 750 correlated pairs. Row-level CIs stay in JSON, labelled; per-set CIs are descriptive."),
        ("refblend windows differ from the main results", "The reference-free selector was evaluated on 30 s clips from 30 s (rule clip baseline 20.986 / 0.465 dB), not full songs. Keep those rows separate."),
        ("UnCodec evidence is archive-only", "One seed, an external model, four-second chunks, and no way to regenerate from this repo. No model code or checkpoints are part of the product, so the archived numbers can only be audited, not rerun, here."),
    ]
    limit_cards = "".join(
        f'<div class="q-item"><div class="pill-row">{badge("Limit", "no-dot open")}</div><h3>{esc(t)}</h3><p>{d}</p></div>'
        for t, d in limits
    )
    negative = [
        "Blending all five real copies was worse than blending the best pair (all-5 spectral 17.54 dB SNR / 0.690 EW-LSD vs rule 20.30 / 0.565).",
        "Adding a weak low-bitrate copy hurt both metrics on 30/30 controlled tracks (e.g. AAC ffmpeg 64k + 128k: −3.26 dB SNR, +0.13 dB EW-LSD).",
        "Running UnCodec after the rule blend lost SNR with both checkpoints (Opus −0.127 dB, AAC −0.261 dB) and won both metrics on 0/6 songs.",
        "UnCodec's AAC low band was worse than the base blend on tone error (+0.010 dB EW-LSD, 1/6 both wins).",
        "Raw AAC below 2000 Hz loses mean tone quality (+0.0071 dB) and only wins both metrics on 2/6 songs; RJzS9DuzalA loses SNR at every cutoff.",
        "When FDK AAC is available, the controlled rule loses waveform SNR on 21/30 tracks even though tone error improves on 28/30.",
        "refblend's real-song gain was tiny (+0.032 dB SNR, −0.005 dB EW-LSD, 3/6 both).",
        "ViSQOL differences between spectral and average were +0.02 MOS (controlled) and +0.05 MOS (real subset) — close to noise for 4–15 tracks.",
        "Plain average beats spectral weighting on SNR in 734/750 controlled pairs; spectral only wins tone error. There is no single metric winner.",
        "Raw AAC below the predeclared 1000 Hz cutoff failed on 30 controlled tracks: ΔSNR −0.95 dB, ΔEW-LSD +0.059 dB, 0/30 both-metric wins (test split −1.01 dB). The six-song gain did not transfer. On 50 open-license tracks it failed on tone error (ΔEW-LSD +0.039 dB, group CI 0.005 to 0.062), while mean SNR was near zero (ΔSNR −0.13 dB, group CI −1.02 to +1.35), 6/50 both wins.",
        "Fixed-profile MP3+Opus rule did not keep a mean SNR gain on 50 open-license tracks (ΔSNR −1.17 dB, track CI −2.86 to +0.21, group CI −3.40 to +0.37; median +0.44 dB; 30/50 both wins). Mean tone error was lower at track level only (ΔEW-LSD −0.038 dB; track CI −0.070 to −0.001, 29-group CI −0.078 to +0.005 includes zero). The AAC ffmpeg + Opus pair (same pairing as rule-v1, on 128k proxies) won both metrics on 41/50: its tone gain holds at group level (ΔEW-LSD −0.050 dB, group CI −0.081 to −0.014) but its SNR gain is mixed (ΔSNR +0.51 dB, group CI −1.01 to +1.43). One initial dobro track and three expansion tracks where the Opus copy is much weaker than the best copy pull down the mean rule SNR; the expansion batch alone gave the pair 20/26 both wins with ΔEW-LSD −0.055 dB (group CI includes zero).",
        "TVLocal-38 failed the automatic group tone failure margin on the locked U_direct test (Jared Sagar: ΔEW-LSD +0.01088 dB above +0.010 dB) and is not promoted. A post-test audit found a locked-test block-count bug; the test is not re-run, and shuffled-feature controls keep much of the gain, so the 38 features are not shown responsible.",
        "The predeclared safe candidate ladder was not supported on validation: primary gate_three gave +0.0201 dB SNR (CI +0.0000 to +0.0681) and −0.00042 dB EW-LSD (CI −0.00125 to +0.00000) with 2/25 both-metric wins, and selected the frozen rule on 23/25 tracks; selection added no value over fixed rungs. Fixed fc4000 (+0.1124 dB / −0.00548 dB, 22/25 both) is descriptive only.",
        "RuleNet and its larger, bounded and multi-level variants did not beat the frozen rule on real platform songs; the final predeclared clean baseline lost real-song tone (+0.0035 dB EW-LSD, 1/6 both). RuleNetMulti's local weights hurt real-song tone, and its mode and trust gates were barely used.",
        "Simple Mid/Side fusion lost to Left/Right on both metrics: open delta SNR −0.084 dB (group CI −0.155 to −0.044), 13/50 both; real delta SNR −0.057 dB, 0/6 both. H3's predicted residual-correlation direction was reversed (+0.377 in 16–20 kHz), and H4 transient-minus-steady correlation includes zero.",
        "A reference-informed codec-damage oracle reached +2.146 dB SNR / −0.0603 dB EW-LSD on 50 open clips, but the best blind map captured only +0.211 dB / −0.0109 dB; the same 50 clips chose features and scored it, so it is not independent validation.",
    ]
    neg_items = "".join(f"<li>{esc(x)}</li>" for x in negative)
    retests = [
        ("Open / cleared lossless test set", "50-track set in 29 recording groups from public-domain, CC0, CC BY and CC BY-SA archives is tested: 24 initial tracks plus 26 expansion tracks from 22 new groups (jazz, electronic, ambient, rock, hip-hop, pop, chamber, baroque and folk). Audio stays hashed and out of git. Next: independent real copies, more genres and listener responses.", "open"),
        ("Held-out rule confirmation on new tracks", "Combined open check is mixed: AAC+Opus wins both on 41/50 and fixed-profile MP3+Opus wins both on 30/50 with no confirmed mean SNR gain and only a track-level tone gain (group CI includes zero). The 26 new tracks alone gave AAC+Opus 20/26 and MP3+Opus 15/26. Re-test on independent real copies and a larger, less skewed corpus; the controlled LOTO replay (150/150 rows) and dev-only replay (75/75 choices) cover only the same 30 tracks.", "open"),
        ("Blind listening study", "Protocol predeclared in research/experiments/listening-blind-predeclared-20261228.md; not run and no listener responses exist. Run loudness-matched A/B and ABX comparisons in randomized blind order across genres, with separate bass, transient, vocal and stereo-imaging questions, and test whether listeners can distinguish the frozen rule from the higher-SNR single copy. Metrics alone do not show audible benefit.", "planned"),
        ("Fresh platform copies, fresh TVLocal validation and a fallback that adds value", "Validation-only TVLocal diagnostics and the safe-ladder study have run; no diagnostic arm or the primary gate promoted or added value on validation (spectral and block/packet feature removal meet the loss rule, local removal does not; BF=47 stays; no smoothing gain; gate_three +0.0201 dB SNR / −0.00042 dB EW-LSD, 2/25 both). Build fresh untouched platform-copy records with independent masters and re-check the corrected loop on fresh data; any new candidate or fallback needs a new predeclared protocol and must beat fixed rungs before it is useful.", "open"),
        ("Independent real copies", "Test CD rips, different uploads, remasters and genres; check start-offset and clip-window sensitivity.", "planned"),
        ("Promotion rule", "Promote a config to production only if it beats the frozen rule on both metrics on held-out data with no song losing badly on tone or waveform. Otherwise keep it as a study result.", "open"),
    ]
    retest_cards = "".join(
        f'<div class="q-item"><div class="pill-row">{badge(st, "no-dot " + st)}</div><h3>{esc(t)}</h3><p>{esc(d)}</p></div>'
        for t, d, st in retests
    )
    hypotheses = [
        ("H1 — Bandwidth complementarity", "Most gain should appear above the AAC cutoff. Opus 16–20 kHz is largely folded or noise-filled, so lower EW-LSD there may mean plausible content, not exact recovery. Status: untested directly."),
        ("H2 — Residual correlation sets the SNR bound", "Averaging equal-power uncorrelated errors can give at most +3 dB. Measured on 50 open clips: mean complex residual correlation +0.0229 overall (group CI +0.0151 to +0.0347), per-band +0.0417 (+0.0379 to +0.0474), positive in every non-empty band. The equal-power bound is +2.90 dB; the constrained scalar optimum is +1.88 dB [1.58, 2.09]. Status: reference-informed diagnostic done; correlation is small and positive, so headroom is below +3 dB."),
        ("H3 — Optimal weights depend on frequency", "ρ should be high where both codecs are transparent (low bands) and lower where AAC makes holes and Opus folds spectra (high bands). Measured mean ρ: +0.015 below 500 Hz, +0.013 at 500 Hz–4 kHz, +0.085 above 4 kHz, +0.377 at 16–20 kHz. Status: direction not supported; the top band has the highest correlation, the reverse of the prediction."),
        ("H4 — Transients are the hard case", "Pre-echo is window-shaped and correlated. Test per-frame weighting and compare steady versus transient frames. Measured transient-minus-steady residual correlation −0.0016 (CI −0.0073 to +0.0033, includes zero); extra metrics show rule gains are larger on transient frames than steady frames (+1.39 vs +0.95 dB real vs raw AAC; +1.88 vs +1.24 dB open). Status: no evidence that transient errors are more correlated; transients still benefit more from the rule."),
        ("H5 — Mid/Side domain", "Stereo side channels are starved differently by AAC and Opus; L/R blending risks phase cancellation. Compare L/R with M/S blending. Same frozen rule in M/S lost to L/R: open ΔSNR −0.084 dB (group CI −0.155 to −0.044), ΔEW-LSD −0.0074 dB, 13/50 both; real ΔSNR −0.057 dB, 0/6 both. Status: simple M/S not supported; not promoted."),
    ]
    hyp_cards = "".join(
        f'<div class="q-item"><div class="pill-row">{badge("Hypothesis", "no-dot study")}</div><h3>{esc(t)}</h3><p>{esc(d)}</p></div>'
        for t, d in hypotheses
    )
    body = f"""
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">Trust page</p>
    <h1>Limits, failed ideas and retests</h1>
    <p class="lead">This page is not marketing. It lists what the evidence cannot support yet, what lost, and what would change our mind.</p>
    <div class="callout good">
      <span class="label">Current decision</span>
      <p>Production stays on the <strong>frozen rule blend</strong> (<code>presets/rule-v1.json</code>). UnCodec is shelved. The raw-AAC low-band branch failed held-out tests on 30 controlled tracks and 50 open-license tracks, and is closed. RuleNet and TVLocal-38 are not promoted; exploratory residual, Mid/Side and extra-metric studies, validation-only TVLocal diagnostics and the safe-ladder study enter no promotion decision. A clear “no” with numbers is still a result.</p>
    </div>
  </div>
</section>

<section class="section" aria-labelledby="limits">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow amber">Limits</p>
      <h2 id="limits">What the evidence cannot prove yet</h2>
    </div>
    <div class="q-list">{limit_cards}</div>
  </div>
</section>

<section class="section" aria-labelledby="negative">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Negative and failed results</p>
      <h2 id="negative">Things that did not work</h2>
      <p>Keeping failures is part of the method. These rows are archived in the data files, not removed.</p>
    </div>
    <div class="card"><ul class="mb-0">{neg_items}</ul></div>
  </div>
</section>

<section class="section" aria-labelledby="retests">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow blue">Next</p>
      <h2 id="retests">Planned retests</h2>
      <p>In rough order. The open-corpus expansion, exploratory residual, Mid/Side, extra-metric and codec-damage diagnostics, TVLocal validation-only diagnostics and the safe-ladder study have run. Blind listening, fresh platform copies and fresh TVLocal validation remain open.</p>
    </div>
    <div class="q-list">{retest_cards}</div>
  </div>
</section>

<section class="section" aria-labelledby="hypotheses">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow violet">Codec hypotheses</p>
      <h2 id="hypotheses">Five testable explanations from the literature</h2>
      <p>From the companion <a href="{GH}research/codec-literature.md">codec literature review</a>. Each has a source and a confidence label there. H2–H5 now have exploratory diagnostics; H1 is still untested directly. None is promotion evidence.</p>
    </div>
    <div class="q-list">{hyp_cards}</div>
  </div>
</section>

<section class="section" aria-labelledby="refs">
  <div class="wrap">
    <div class="section-head">
      <p class="eyebrow">Sources and related pages</p>
      <h2 id="refs">Go deeper</h2>
    </div>
    <div class="grid grid-3">
      <a class="card card-link" href="paper.html#open-questions"><h3>Paper: open questions</h3><p class="muted">The same limits in the paper's own words, with method details.</p></a>
      <a class="card card-link" href="{GH}research/reviews/methods-bias.md"><h3>R2 methods and bias report</h3><p class="muted">Selection leakage, tuning bias, CI problems and wording fixes.</p></a>
      <a class="card card-link" href="{GH}research/reviews/low-band-experiments.md"><h3>R3 low-band report</h3><p class="muted">The cutoff sweep method, gain bug and leave-one-song-out analysis.</p></a>
      <a class="card card-link" href="{GH}research/codec-literature.md"><h3>Codec literature review</h3><p class="muted">AAC, Opus, MP3 and Vorbis artifacts with citations, source quality labels and hypotheses H1–H5.</p></a>
      <a class="card card-link" href="{GH}PLAN.md"><h3>Project plan</h3><p class="muted">Reviewer roles, site rules, licenses and the promotion decision rule.</p></a>
      <a class="card card-link" href="reviews.html"><h3>All agent reviews</h3><p class="muted">Eight agent reviews with issue lists, fixes applied and open items. Not human peer review.</p></a>
    </div>
  </div>
</section>
"""
    return layout(
        "open-questions.html", "Limits, failed ideas and retests",
        "WaveLoom limits, negative results and planned retests: six-song sample, tuning risk, no listening test, learned-weight domain gap, exploratory residual and stereo diagnostics, and held-out validation plans.",
        body,
    )


def main():
    DOCS.mkdir(exist_ok=True)
    SUMMARY.clear()
    SUMMARY.update(load("data/summary.json"))
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    pages = {
        "index.html": build_index(),
        "paper.html": build_paper(),
        "experiments.html": build_experiments(),
        "spectrograms.html": build_spectrograms(),
        "data.html": build_data(),
        "audio.html": build_audio(),
        "reviews.html": build_reviews(),
        "open-questions.html": build_open_questions(),
    }
    for name, text in pages.items():
        (DOCS / name).write_text(text, encoding="utf-8")
        print(f"wrote docs/{name} ({len(text) / 1024:.1f} KB)")


SUMMARY: dict = {}

if __name__ == "__main__":
    main()
