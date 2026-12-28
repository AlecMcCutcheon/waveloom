#!/usr/bin/env python3
"""Static checks for the WaveLoom Pages site (docs/).

Checks:
- audio gate: only manifest-listed synthetic audio under docs/audio/; hashes match
- <audio> elements exist only on audio.html and point to manifest-listed files
- no local filesystem paths, local usernames or file:// URLs in docs/
- no external scripts/styles/fonts/images; no network asset URLs
- internal links, anchors, images, data files and JSON all resolve
- no duplicate element ids per page; required footer and license notices present
- page weight budget
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

PAGES = [
    "index.html", "paper.html", "experiments.html", "spectrograms.html",
    "data.html", "audio.html", "reviews.html", "open-questions.html",
]
AUDIO_EXTS = {".wav", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".webm", ".aac"}
TEXT_EXTS = {".html", ".css", ".js", ".json", ".txt", ".md", ".svg"}
BAD_PATTERNS = [
    (re.compile(r"/var/mnt\b"), "/var/mnt path"),
    (re.compile(r"/home/[A-Za-z0-9_.-]+"), "/home/<user> path"),
    (re.compile(r"/var/home/"), "/var/home/<user> path"),
    (re.compile(r"/Users/[A-Za-z0-9_.-]+"), "/Users/<user> path"),
    (re.compile(r"/tmp/"), "/tmp/ path"),
    (re.compile(r"file://"), "file:// URL"),
    (re.compile(r"<repo>"), "<repo> placeholder"),
    (re.compile(r"<local[- >]"), "<local> placeholder"),
    (re.compile(r"https?://(?:localhost|127\.0\.0\.1)"), "localhost URL"),
]

errors: list[str] = []
warnings: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.links: list[tuple[str, str, str]] = []  # tag, attr, value
        self.audio: list[dict] = []
        self.scripts: list[dict] = []
        self.links_tags: list[dict] = []
        self.imgs: list[dict] = []
        self.has_viewport = False
        self.lang = None

    def handle_starttag(self, tag, attrs):
        ad = dict(attrs)
        if "id" in ad and ad["id"]:
            self.ids.append(ad["id"])
        if tag == "html":
            self.lang = ad.get("lang")
        if tag == "meta" and ad.get("name") == "viewport":
            self.has_viewport = True
        for attr in ("href", "src"):
            if attr in ad and ad[attr] is not None:
                self.links.append((tag, attr, ad[attr]))
        if tag == "audio":
            self.audio.append(ad)
        if tag == "script":
            self.scripts.append(ad)
        if tag == "link":
            self.links_tags.append(ad)
        if tag == "img":
            self.imgs.append(ad)
        if tag == "a" and "download" in ad and ad.get("href"):
            self.links.append(("a-download", "href", ad["href"]))


def parse_page(path: Path) -> PageParser:
    p = PageParser()
    p.feed(path.read_text(encoding="utf-8"))
    return p


def main() -> int:
    # 1. required files
    for name in PAGES + ["assets/style.css", "assets/charts.js", "assets/app.js",
                         "audio/manifest.json", ".nojekyll"]:
        if not (DOCS / name).is_file():
            err(f"missing required file: docs/{name}")

    # 2. JSON validity
    for jp in sorted((DOCS / "data").glob("*.json")) + [DOCS / "audio" / "manifest.json"]:
        try:
            json.loads(jp.read_text(encoding="utf-8"))
        except Exception as exc:
            err(f"invalid JSON {jp.relative_to(ROOT)}: {exc}")
    expected_data = ["summary.json", "real.json", "lowband.json", "tvlocal.json", "methods.json", "bands.json",
                     "codec-profiles.json", "studies.json", "reviews.json", "audio-tests.json"]
    for name in expected_data:
        if not (DOCS / "data" / name).is_file():
            err(f"missing data file: docs/data/{name}")

    # 3. audio gate
    manifest = json.loads((DOCS / "audio" / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest.get("files", [])
    listed = {}
    required_fields = ["file", "url", "title", "role", "description", "demonstrates",
                       "source_type", "author", "source_url", "license", "license_url",
                       "sha256", "bytes", "duration_s", "date"]
    third_party = set()
    for cp in manifest.get("cleared_third_party", []):
        third_party.add(cp.get("file"))
    for e in entries:
        rel = e.get("file", "")
        for f in required_fields:
            if f not in e or e[f] in (None, ""):
                err(f"audio manifest entry {rel or '?'} missing field: {f}")
        if ".." in Path(rel).parts or rel.startswith("/"):
            err(f"audio manifest path escapes docs/audio: {rel}")
            continue
        if not rel.startswith("synthetic/") and f"synthetic/{rel}" not in third_party and rel not in third_party:
            err(f"audio file outside synth/cleared list: {rel}")
        if e.get("source_type") != "synthetic_project_generated" and rel not in third_party:
            err(f"audio entry {rel} is not synthetic_project_generated and not in cleared_third_party")
        if e.get("license") != "CC0-1.0" and rel not in third_party:
            err(f"audio entry {rel} has unexpected license: {e.get('license')}")
        path = (DOCS / "audio" / rel).resolve()
        if not str(path).startswith(str((DOCS / "audio").resolve())):
            err(f"audio path resolves outside docs/audio: {rel}")
            continue
        if not path.is_file():
            err(f"audio manifest entry missing on disk: {rel}")
            continue
        if sha256(path) != e.get("sha256"):
            err(f"audio sha256 mismatch: {rel}")
        if path.stat().st_size != e.get("bytes"):
            err(f"audio byte size mismatch: {rel}")
        if e.get("url") != f"audio/{rel}":
            err(f"audio url field does not match file: {rel}")
        listed[rel] = e

    audio_on_disk = sorted(
        p for p in (DOCS / "audio").rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_EXTS
    )
    for p in audio_on_disk:
        rel = p.relative_to(DOCS / "audio").as_posix()
        if rel not in listed:
            err(f"audio file not in manifest: docs/audio/{rel}")
    for rel in listed:
        if not (DOCS / "audio" / rel).is_file():
            err(f"manifest lists missing audio file: {rel}")

    audio_elsewhere = [
        p for p in DOCS.rglob("*")
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not str(p.resolve()).startswith(str((DOCS / "audio").resolve()))
    ]
    for p in audio_elsewhere:
        err(f"audio file outside docs/audio: {p.relative_to(ROOT)}")

    # 4. text checks: bad paths, external assets
    for p in sorted(DOCS.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in TEXT_EXTS:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        rel = p.relative_to(ROOT)
        for rx, label in BAD_PATTERNS:
            for m in rx.finditer(text):
                err(f"{label} in {rel}: {text[max(0, m.start()-30):m.end()+30]!r}")
        if p.suffix.lower() == ".css":
            if re.search(r"url\(\s*['\"]?https?://", text) or "@import" in text:
                err(f"external asset reference in {rel}")
        if p.suffix.lower() == ".js":
            for m in re.finditer(r"https?://[^\s'\"<>]+", text):
                if "www.w3.org/2000/svg" not in m.group(0):
                    err(f"external URL in JS {rel}: {m.group(0)}")

    # 5. page checks
    pages = {}
    for name in PAGES:
        path = DOCS / name
        if not path.is_file():
            continue
        html = path.read_text(encoding="utf-8")
        p = parse_page(path)
        pages[name] = (p, html)
        rel = f"docs/{name}"

        # duplicates ids
        seen = set()
        for i in p.ids:
            if i in seen:
                err(f"duplicate id in {rel}: #{i}")
            seen.add(i)

        if p.lang != "en":
            err(f"{rel}: <html lang=\"en\"> missing")
        if not p.has_viewport:
            err(f"{rel}: viewport meta missing")
        if 'class="skip-link"' not in html or 'id="main"' not in html:
            err(f"{rel}: skip link or #main missing")
        if "No copyrighted audio is hosted on this site." not in html:
            err(f"{rel}: missing no-copyright-audio notice")
        for lic in ("LICENSE", "LICENSE-CONTENT", "LICENSE-AUDIO"):
            if lic not in html:
                err(f"{rel}: missing license link {lic}")

        # external scripts / styles / images
        for s in p.scripts:
            src = s.get("src")
            if src and re.match(r"^(https?:)?//", src):
                err(f"{rel}: external script {src}")
        for l in p.links_tags:
            href = l.get("href", "")
            if l.get("rel") == "stylesheet" and (re.match(r"^(https?:)?//", href) or href.startswith("data:") is False and not href.startswith("assets/")):
                err(f"{rel}: unexpected stylesheet href {href}")
            if re.match(r"^(https?:)?//", href):
                err(f"{rel}: external link tag {href}")
        for im in p.imgs:
            src = im.get("src", "")
            if re.match(r"^(https?:)?//", src):
                err(f"{rel}: external image {src}")
            if "alt" not in im or not im.get("alt", "").strip():
                err(f"{rel}: image missing alt text: {src}")
            if im.get("loading") != "lazy":
                warnings.append(f"{rel}: image not lazy-loaded: {src}")

        # audio placement
        if name == "audio.html":
            tag_count = len(re.findall(r"<audio\b", html))
            if tag_count != len(entries):
                err(f"audio.html: {tag_count} <audio> elements but manifest has {len(entries)} entries")
            for a in p.audio:
                src = a.get("src", "")
                if not src.startswith("audio/"):
                    err(f"audio.html: audio src not under audio/: {src}")
                    continue
                rel_audio = src[len("audio/"):]
                if rel_audio not in listed:
                    err(f"audio.html: audio src not in manifest: {src}")
                if "autoplay" in a:
                    err(f"audio.html: autoplay is not allowed: {src}")
                if a.get("preload") != "none":
                    warnings.append(f"audio.html: audio preload is not none: {src}")
        else:
            if re.search(r"<audio\b", html):
                err(f"{rel}: <audio> element outside audio.html")
            if p.audio:
                err(f"{rel}: audio element parsed outside audio.html")
        # no download links to audio outside audio.html
        if name != "audio.html":
            for href in re.findall(r'href="([^"]+)"', html):
                if Path(href.split("#")[0]).suffix.lower() in AUDIO_EXTS:
                    err(f"{rel}: link to audio file outside audio.html: {href}")

        # internal links, assets, anchors
        href_count = 0
        for tag, attr, val in p.links:
            if val is None or val == "":
                continue
            if re.match(r"^(https?:|mailto:|tel:|data:|javascript:)", val):
                continue
            if val.startswith("//"):
                err(f"{rel}: protocol-relative link {val}")
                continue
            href_count += 1
            target, _, frag = val.partition("#")
            target = target.split("?")[0]
            if target == "":
                tpath = path
            else:
                tpath = (DOCS / target.lstrip("/")).resolve()
                if not str(tpath).startswith(str(DOCS.resolve())):
                    err(f"{rel}: link escapes docs/: {val}")
                    continue
                if not tpath.is_file():
                    err(f"{rel}: broken link {val}")
                    continue
            if frag and tpath.suffix.lower() == ".html":
                tp, _ = pages.get(tpath.name, (parse_page(tpath) if tpath.is_file() else None, ""))
                if tp is None or frag not in tp.ids:
                    err(f"{rel}: broken anchor {val}")
        if href_count == 0:
            err(f"{rel}: no internal links found")

        if len(html.encode("utf-8")) > 300 * 1024:
            err(f"{rel}: page weight {len(html)/1024:.0f} KB exceeds 300 KB budget")

    # 6. spectrogram gallery
    spec_dir = DOCS / "assets" / "spectrograms"
    spec_files = sorted(spec_dir.glob("*.webp")) if spec_dir.is_dir() else []
    if len(spec_files) < 28:
        err(f"expected at least 28 spectrogram images, found {len(spec_files)}")
    for f in spec_files:
        if f.stat().st_size > 250 * 1024:
            warnings.append(f"large spectrogram image: {f.name} ({f.stat().st_size/1024:.0f} KB)")

    # 7. page weight budget (initial load of home)
    core = ["index.html", "assets/style.css", "assets/charts.js", "assets/app.js"]
    core_bytes = sum((DOCS / f).stat().st_size for f in core if (DOCS / f).is_file())
    if core_bytes > 400 * 1024:
        err(f"home initial page weight {core_bytes/1024:.0f} KB exceeds 400 KB budget")

    # 8. data spot checks
    try:
        summary = json.loads((DOCS / "data" / "summary.json").read_text(encoding="utf-8"))
        base = summary["baseline"]
        if abs(base["snr_db"] - 20.2953) > 1e-3 or abs(base["lsd_ew20_db"] - 0.5645) > 1e-3:
            err(f"summary baseline drifted: {base}")
        lb = summary["low_band"]
        if lb["cutoff_hz"] != 1000 or abs(lb["delta_snr_db"] - 0.5369) > 1e-3 or abs(lb["delta_lsd_db"] + 0.0140) > 1e-4:
            err(f"summary low-band highlight drifted: {lb}")
        if len(summary["progression"]) < 10:
            err("summary progression has too few rows")
    except Exception as exc:
        err(f"summary data spot check failed: {exc}")

    total = sum(p.stat().st_size for p in DOCS.rglob("*") if p.is_file())
    print(f"checked {len(PAGES)} pages, {len(list((DOCS / 'data').glob('*.json')))} data files, "
          f"{len(audio_on_disk)} audio files, {len(spec_files)} spectrograms")
    print(f"home initial load: {core_bytes/1024:.0f} KB; docs total: {total/1024/1024:.2f} MB")
    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        print(f"FAILED with {len(errors)} error(s):")
        for e in errors:
            print(" -", e)
        return 1
    print("PASS: site checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
