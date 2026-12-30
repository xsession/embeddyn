"""The lecture series' slides: ``docs/lectures/NN-name/slides.md`` → ``slides.html`` (one self-contained file, arrow
keys or a click to step, ``#7`` opens slide 7, ``?print`` lays them out for a PDF) and ``slides.pdf``.

A deck is Markdown: a front matter, then slides separated by a line ``---``. A slide's ``Note:`` paragraph (to its end)
is the speaker's notes and the narration of the lecture's video; ``N`` toggles them on screen. A slide whose first
line is ``<!-- .section -->`` is a section divider; ``<!-- .two -->`` puts its blocks in two columns.

    ---
    lecture: 3
    title: Motors and actuators
    subtitle: From datasheet to model
    ---
    # Why model the motor?
    - the firmware sees currents and edges, not "speed"
    Note: In this lecture we ...

    python tools/lectures/slides.py docs/lectures/03-motors            # slides.html
    python tools/lectures/slides.py --all --pdf                        # every deck, with PDFs (Firefox, else $CHROME)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown
import yaml

ROOT = Path(__file__).resolve().parents[2]
LECTURES = ROOT / "docs" / "lectures"


def parse(path: Path) -> dict:
    """The deck: its front matter and its slides, each {"md", "notes", "classes"}."""
    text = path.read_text(encoding="utf-8")
    meta: dict = {}
    if text.startswith("---\n"):
        head, _, text = text[4:].partition("\n---\n")
        meta = yaml.safe_load(head) or {}
    slides = []
    for chunk in re.split(r"^---[ \t]*$", text, flags=re.M):
        chunk = chunk.strip("\n")
        if not chunk.strip():
            continue
        classes = re.findall(r"^<!--\s*\.([\w-]+)\s*-->\s*$", chunk, flags=re.M)
        chunk = re.sub(r"^<!--\s*\.[\w-]+\s*-->\s*\n?", "", chunk, flags=re.M)
        body, _, notes = chunk.partition("\nNote:")
        if chunk.startswith("Note:"):
            body, notes = "", chunk[5:]
        slides.append({"md": body.strip("\n"), "notes": " ".join(notes.split()), "classes": classes})
    return {"meta": meta, "slides": slides, "path": path}


_MD = markdown.Markdown(extensions=["tables", "fenced_code", "attr_list", "md_in_html", "sane_lists"])


def render_md(text: str) -> str:
    _MD.reset()
    return _MD.convert(text)


def _inline_images(html_text: str, folder: Path) -> str:
    """Images next to the deck go into the page (data URLs), so the file works on its own."""
    import base64
    import mimetypes

    def swap(match: re.Match) -> str:
        src = match.group(2)
        if re.match(r"^(https?:|data:)", src):
            return match.group(0)
        file = (folder / src).resolve()
        if not file.is_file():
            return match.group(0)
        kind = mimetypes.guess_type(file.name)[0] or "image/png"
        return f'{match.group(1)}data:{kind};base64,{base64.b64encode(file.read_bytes()).decode()}"'
    return re.sub(r'(<img[^>]*?src=")([^"]+)"', swap, html_text)


SITE = "https://xsession.github.io/embeddyn/"   # mkdocs.yml site_url


def _site_links(html_text: str, folder: Path) -> str:
    """Links to other docs pages (``../../guides/x.md#a``) point at the docs site: relative ones would become
    file:// links to this computer's checkout in the PDF, and .md pages are served as folders on the site."""
    docs = LECTURES.parent

    def swap(match: re.Match) -> str:
        href = match.group(2)
        if re.match(r"^([a-z]+:|#|/)", href):
            return match.group(0)
        path, _, anchor = href.partition("#")
        target = (folder / path).resolve()
        try:
            page = target.relative_to(docs.resolve()).as_posix()
        except ValueError:
            return match.group(0)
        if page.endswith(".md"):
            page = page[:-3]
            page = "" if page == "index" else (page[:-5] if page.endswith("/index") else page + "/")
        return f'{match.group(1)}{SITE}{page}{"#" + anchor if anchor else ""}"'
    return re.sub(r'(<a[^>]*?href=")([^"]+)"', swap, html_text)


STYLE = """
:root{--bg:#131518;--panel:#1a1d21;--panel2:#22262b;--line:#2f343b;--text:#d5d9de;--muted:#858d97;--accent:#e3a12f;
--accent2:#3fa7d6;--fw:#8e5bd6;--el:#e67e22;--me:#2f80d1;--env:#27ae60}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:#08090a;color:var(--text);
font:400 26px/1.45 Inter,"Segoe UI",system-ui,sans-serif}
.deck{position:relative;width:100vw;height:100vh;overflow:hidden}
.slide{position:absolute;left:50%;top:50%;width:1600px;height:900px;transform-origin:center;display:none;
background:var(--bg);border:1px solid var(--line);padding:70px 96px 64px;overflow:hidden}
.slide.on{display:flex;flex-direction:column}
.slide::before{content:"";position:absolute;left:0;top:0;right:0;height:6px;
background:linear-gradient(90deg,var(--fw) 0 25%,var(--el) 25% 50%,var(--me) 50% 75%,var(--env) 75%)}
.slide .foot{position:absolute;left:96px;right:96px;bottom:22px;display:flex;justify-content:space-between;
font-size:16px;color:var(--muted)}
.slide h1{font-size:56px;line-height:1.12;margin:0 0 30px;color:#fff;font-weight:650;letter-spacing:-.5px}
.slide h2{font-size:38px;margin:0 0 20px;color:var(--accent);font-weight:600}
.slide h3{font-size:30px;margin:18px 0 8px;color:var(--accent2);font-weight:600}
.slide p{margin:0 0 18px}.slide ul,.slide ol{margin:0 0 18px;padding-left:1.2em}.slide li{margin:6px 0}
.slide li::marker{color:var(--accent)}
.slide code{font:500 .86em/1.4 "JetBrains Mono",ui-monospace,monospace;background:var(--panel2);padding:1px 6px;border-radius:3px}
.slide pre{background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--accent);padding:18px 22px;
margin:0 0 18px;overflow:hidden;font-size:21px;line-height:1.45}
.slide pre code{background:none;padding:0;font-size:inherit}
.slide table{border-collapse:collapse;margin:0 0 18px;font-size:22px}
.slide th,.slide td{border-bottom:1px solid var(--line);padding:8px 16px;text-align:left;vertical-align:top}
.slide th{color:var(--accent);font-weight:600}
.slide .body{flex:1 1 auto;min-height:0;display:flex;flex-direction:column}
.slide .body>*{flex:0 0 auto}
.slide .body>p:has(>img){flex:1 1 0;min-height:120px;display:flex;justify-content:center;align-items:flex-start}
.slide img{max-width:100%;max-height:100%;object-fit:contain;border:1px solid var(--line);border-radius:4px;display:block;margin:0 auto 12px}
.slide pre{white-space:pre-wrap;word-break:break-all}
.slide strong{color:#fff}.slide a{color:var(--accent2)}
.slide blockquote{margin:0 0 18px;padding:14px 22px;background:var(--panel);border-left:4px solid var(--accent2);color:#c9d1d9}
.slide.two .body{display:grid;flex:1 1 auto;grid-template-columns:1fr 1fr;gap:48px;align-items:start}
.slide.two .body>h1,.slide.two .body>h2{grid-column:1/-1}
.slide.section{justify-content:center}.slide.section .body,.slide.title .body{flex:0 0 auto}.slide.section h1{font-size:72px}
.slide.title{justify-content:center}
.slide.title .kicker{color:var(--accent);font-size:26px;letter-spacing:3px;text-transform:uppercase;margin-bottom:18px}
.slide.title h1{font-size:76px;margin-bottom:18px}.slide.title .sub{font-size:34px;color:var(--muted)}
.slide.title .meta{margin-top:48px;font-size:22px;color:var(--muted)}
.notes{display:none;position:fixed;left:0;right:0;bottom:0;max-height:32vh;overflow:auto;background:#000d;color:#cfd6dd;
font-size:18px;padding:14px 24px;border-top:1px solid var(--line);z-index:5}.show-notes .notes{display:block}
.bar{position:fixed;left:0;bottom:0;height:3px;background:var(--accent);z-index:6;transition:width .2s}
@media print{@page{size:1600px 900px;margin:0}html,body{background:var(--bg)}
.deck{width:auto;height:auto;overflow:visible}.slide{position:relative;left:0;top:0;transform:none!important;display:flex!important;
flex-direction:column;page-break-after:always;break-after:page;border:0}.notes,.bar{display:none!important}}
body.print .deck{width:auto;height:auto;overflow:visible}
body.print .slide{position:relative;left:0;top:0;transform:none!important;display:flex;flex-direction:column;margin:0 0 20px}
"""

SCRIPT = """
const slides=[...document.querySelectorAll('.slide')],notes=JSON.parse(document.getElementById('notes').textContent);
const box=document.querySelector('.notes'),bar=document.querySelector('.bar');let k=0;
const printing=location.search.includes('print');if(printing)document.body.classList.add('print');
function fit(){if(printing)return;const s=Math.min(innerWidth/1600,innerHeight/900);
for(const el of slides)el.style.transform=`translate(-50%,-50%) scale(${s})`}
function go(n){k=Math.max(0,Math.min(slides.length-1,n));slides.forEach((el,i)=>el.classList.toggle('on',i===k));
box.textContent=notes[k]||'';bar.style.width=`${(k+1)/slides.length*100}%`;history.replaceState(null,'',`#${k+1}`)}
addEventListener('resize',fit);addEventListener('hashchange',()=>go((parseInt(location.hash.slice(1))||1)-1));
addEventListener('keydown',(e)=>{if(['ArrowRight','PageDown',' '].includes(e.key))go(k+1);
else if(['ArrowLeft','PageUp','Backspace'].includes(e.key))go(k-1);else if(e.key==='Home')go(0);
else if(e.key==='End')go(slides.length-1);else if(e.key==='n'||e.key==='N')document.body.classList.toggle('show-notes');
else if(e.key==='f'||e.key==='F')document.documentElement.requestFullscreen?.()});
document.querySelector('.deck').addEventListener('click',(e)=>{if(e.target.closest('a'))return;go(k+(e.clientX<innerWidth/4?-1:1))});
window.deck={go,count:slides.length,get index(){return k}};
if(!printing){fit();go((parseInt(location.hash.slice(1))||1)-1)}
"""


def build(folder: Path) -> Path:
    deck = parse(folder / "slides.md")
    meta = deck["meta"]
    number, title = meta.get("lecture"), meta.get("title", folder.name)
    series = meta.get("series", "Mechatronics co-simulation with embeddyn")
    pages, notes = [], []
    first = {"md": "", "notes": meta.get("intro", ""), "classes": ["title"]}
    for i, slide in enumerate([first, *deck["slides"]]):
        if "title" in slide["classes"] and not slide["md"]:
            inner = (f'<div class="kicker">Lecture {number} · {html.escape(series)}</div>'
                     f'<h1>{html.escape(title)}</h1><div class="sub">{html.escape(meta.get("subtitle", ""))}</div>'
                     f'<div class="meta">{html.escape(meta.get("meta", "embeddyn · lecture notes, video, example and homework in docs/lectures"))}</div>')
        else:
            inner = f'<div class="body">{render_md(slide["md"])}</div>'
        classes = " ".join(["slide", *slide["classes"]])
        foot = f'<div class="foot"><span>Lecture {number} · {html.escape(title)}</span><span>{i + 1}</span></div>'
        pages.append(f'<section class="{classes}">{inner}{foot}</section>')
        notes.append(slide["notes"])
    body = _site_links(_inline_images("\n".join(pages), folder), folder)
    said = json.dumps(notes).replace("</", "<\\/")
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>Lecture {number}: {html.escape(title)}</title><style>{STYLE}</style></head><body>'
            f'<div class="deck">{body}</div><div class="notes"></div><div class="bar"></div>'
            f'<script id="notes" type="application/json">{said}</script>'
            f'<script>{SCRIPT}</script></body></html>')
    out = folder / "slides.html"
    out.write_text(page, encoding="utf-8")
    return out


def narration(folder: Path) -> list[str]:
    """The notes of each slide, the title slide's first: what the video says over it."""
    deck = parse(folder / "slides.md")
    return [deck["meta"].get("intro", ""), *[s["notes"] for s in deck["slides"]]]


def chrome() -> str:
    found = os.environ.get("CHROME") or next((shutil.which(n) for n in ("chromium", "chromium-browser", "google-chrome", "chrome")
                                              if shutil.which(n)), None)
    if not found:
        raise SystemExit("PDF needs Chrome or Chromium: set CHROME")
    return found


def pdf(folder: Path) -> Path:
    """slides.pdf: printed by a headless Firefox (geckodriver, as video.py), else by Chrome ($CHROME)."""
    try:
        import video
        driver = video.browser()
    except Exception:                                   # no Selenium or geckodriver: Chrome
        html_file = build(folder)
        out = folder / "slides.pdf"
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as profile:
            subprocess.run([chrome(), "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={profile}",
                            "--no-pdf-header-footer", f"--print-to-pdf={out}", f"{html_file.as_uri()}?print"],
                           check=True, capture_output=True, timeout=180)
        return out
    try:
        return video.print_pdf(folder, driver)
    finally:
        driver.quit()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folders", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every lecture in docs/lectures")
    ap.add_argument("--pdf", action="store_true", help="also slides.pdf (headless Firefox, else Chrome)")
    args = ap.parse_args(argv)
    folders = sorted(p.parent for p in LECTURES.glob("*/slides.md")) if args.all else args.folders
    if not folders:
        ap.error("name a lecture folder or --all")
    for folder in folders:
        out = pdf(folder) if args.pdf else build(folder)
        print(out.relative_to(ROOT) if out.is_relative_to(ROOT) else out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
