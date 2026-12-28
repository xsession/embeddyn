#!/usr/bin/env python3
"""Fetch the services' own documentation into this site.

Every integrated tool (a submodule under ``externals/``) documents itself in its own repository. This script copies
the pages named in ``tools/docs/services.yml`` to ``docs/services/<id>/`` so that the embeddyn site shows them, and
writes the *Tools* part of the navigation in ``mkdocs.yml``. The copies are committed, so the site builds without the
submodules; never edit them: edit the page in the service's repository and run this script again.

    python tools/docs/fetch_service_docs.py            # fetch every service whose submodule is checked out
    python tools/docs/fetch_service_docs.py --check    # exit 1 when a committed copy differs from its source

A link from a fetched page to another fetched page stays a link inside the site; a picture is copied beside the
page; every other link becomes a link to the file in the service's repository at the fetched revision.
"""
from __future__ import annotations

import argparse
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tools" / "docs" / "services.yml"
OUT = ROOT / "docs" / "services"
MKDOCS = ROOT / "mkdocs.yml"
BEGIN, END = "      # BEGIN services (tools/docs/fetch_service_docs.py)\n", "      # END services\n"
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".mp4", ".webm", ".vtt"}      # copied beside the page
LINK = re.compile(r"(!?)\[((?:[^\]\\]|\\.|\](?!\())*)\]\(\s*<?([^)\s>]+)>?(\s+\"[^\"]*\")?\s*\)")
NESTED = re.compile(r"\[(!\[[^\]]*\]\([^)]+\)(?:\{[^}]*\})?)\]\(\s*<?([^)\s>]+)>?\s*\)")
HTML_SRC = re.compile(r"(<(?:img|source|video|track|a)\b[^>]*?\b(?:src|href|poster)=)([\"'])([^\"']+)\2", re.I)
FENCE = re.compile(r"^(\s*)(```+|~~~+)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def slug(text: str) -> str:
    """The anchor MkDocs gives a heading."""
    try:
        from markdown.extensions.toc import slugify
        return slugify(re.sub(r"[`*_]|\{[^}]*\}$", "", text).strip(), "-")
    except ImportError:                                           # close enough for the check
        return re.sub(r"[\s]+", "-", re.sub(r"[^\w\s-]", "", text.lower()).strip())


def revision(path: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=False).stdout.strip()
    return git("rev-parse", "HEAD")


def flat(src: str) -> str:
    """``docs/guide/install.md`` → ``guide-install.md``; the README becomes ``index.md``, another README an overview."""
    if src.lower() == "readme.md":
        return "index.md"
    name = re.sub(r"(?i)(^|/)readme\.md$", r"\1overview.md", re.sub(r"^docs/", "", src))
    return re.sub(r"[^A-Za-z0-9.]+", "-", name[:-3]).strip("-").lower() + ".md"


def outside_code(text: str):
    """Lines with a flag: is this line inside a fenced code block?"""
    fence = None
    for line in text.splitlines(keepends=True):
        m = FENCE.match(line)
        if m and fence is None:
            fence = m[2][0] * 3
            yield line, True
        elif m and fence and m[2].startswith(fence):
            fence = None
            yield line, True
        else:
            yield line, fence is not None


def fetch(key: str, service: dict, check: bool) -> tuple[list[tuple[str, str]], list[str]]:
    """Returns the navigation rows (title, file) and what differs (for ``--check``)."""
    base = ROOT / service["path"]
    pages = service.get("pages") or []
    target = OUT / key
    rows = [(str(p["title"]), f"services/{key}/{flat(p['src'])}") for p in pages]
    if not (base / pages[0]["src"]).is_file():
        print(f"  {key}: {service['path']} is not checked out; its committed copy stays", file=sys.stderr)
        return rows, []
    rev = revision(base)
    repo = str(service["repo"]).rstrip("/")
    names = {p["src"]: flat(p["src"]) for p in pages}
    made: dict[str, bytes] = {}

    for page in pages:
        src = page["src"]
        text = (base / src).read_text(encoding="utf-8")
        here = posixpath.dirname(src)
        anchors = {slug(m[2]) for line, code in outside_code(text) if not code and (m := HEADING.match(line))}

        def resolve(url: str, picture: bool) -> str:
            if re.match(r"^[a-z][a-z0-9+.-]*:|^//|^mailto:", url, re.I):
                return url
            if url.startswith("#"):
                return url if url[1:] in anchors else ""
            path, _, anchor = url.partition("#")
            path = path.partition("?")[0]
            full = posixpath.normpath(posixpath.join(here, path)) if not path.startswith("/") else path.lstrip("/")
            if full in names and not picture:
                return names[full] + (f"#{anchor}" if anchor else "")
            file = base / full
            if file.is_file() and file.suffix.lower() in PICTURES:
                name = "assets/" + re.sub(r"[^A-Za-z0-9.]+", "-", full)
                made[name] = file.read_bytes()
                return name
            kind = "tree" if file.is_dir() else "blob"
            return f"{repo}/{kind}/{rev}/{full}" + (f"#{anchor}" if anchor else "")

        def link(m: re.Match) -> str:
            url = resolve(m[3], bool(m[1]))
            return m[2] if not url else f"{m[1]}[{m[2]}]({url}{m[4] or ''})"

        def nested(m: re.Match) -> str:                       # a picture that is a link: [![alt](picture)](target)
            picture, url = LINK.sub(link, m[1]), resolve(m[2], True)
            return f"[{picture}]({url})" if url else picture

        def rewrite(line: str) -> str:
            kept: list[str] = []

            def keep(m: re.Match) -> str:
                kept.append(nested(m))
                return f"\x00{len(kept) - 1}\x00"
            line = LINK.sub(link, NESTED.sub(keep, line))
            line = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], line)
            return HTML_SRC.sub(lambda m: f"{m[1]}{m[2]}{resolve(m[3], True)}{m[2]}", line)

        body = "".join(line if code else rewrite(line) for line, code in outside_code(text))
        front = ""
        if body.startswith("---\n") and "\n---\n" in body[4:]:
            end = body.index("\n---\n", 4) + 5
            front, body = body[:end], body[end:]
        note = (f"<!-- Fetched by tools/docs/fetch_service_docs.py from {service['path']}/{src}. Do not edit here. -->\n"
                f"!!! info \"This page belongs to {service['title']}\"\n"
                f"    It is the tool's own documentation, shown here as it is in its repository: "
                f"[`{src}`]({repo}/blob/{rev}/{src}). To change it, change it there.\n\n")
        # the note goes below the first heading, so that the page keeps its title
        lines = body.split("\n")
        first = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
        body = note + body if first is None else "\n".join(lines[: first + 1]) + "\n\n" + note + "\n".join(lines[first + 1:])
        made[names[src]] = (front + body).encode("utf-8")

    old = {str(p.relative_to(target)).replace("\\", "/"): p.read_bytes() for p in target.rglob("*") if p.is_file()} if target.is_dir() else {}
    differs = sorted(f"docs/services/{key}/{n}" for n in set(old) | set(made) if old.get(n) != made.get(n))
    if not check and differs:
        shutil.rmtree(target, ignore_errors=True)
        for name, data in made.items():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes(data)
    print(f"  {key}: {len(pages)} pages, {len(made) - len(pages)} pictures, {rev[:10]}" + (f", {len(differs)} changed" if differs else ""))
    return rows, differs


def navigation(manifest: dict, rows: dict[str, list[tuple[str, str]]]) -> str:
    q = lambda s: '"' + s.replace('"', "'") + '"'                # noqa: E731
    out = [BEGIN]
    for group in manifest["groups"]:
        out.append(f"      - {q(group['title'])}:\n")
        for key in group["services"]:
            service = manifest["services"][key]
            out.append(f"          - {q(service['title'])}:\n")
            for title, file in [*((e["title"], e["file"]) for e in service["embeddyn"]), *rows[key]]:
                out.append(f"              - {q(title)}: {file}\n")
    return "".join([*out, END])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 when a copy or the navigation is out of date")
    parser.add_argument("only", nargs="*", help="service ids (default: all)")
    args = parser.parse_args()
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    rows, differs = {}, []
    for key, service in manifest["services"].items():
        if args.only and key not in args.only:
            rows[key] = [(str(p["title"]), f"services/{key}/{flat(p['src'])}") for p in service.get("pages") or []]
            continue
        rows[key], changed = fetch(key, service, args.check)
        differs += changed
    text = MKDOCS.read_text(encoding="utf-8")
    if BEGIN not in text or END not in text:
        print(f"mkdocs.yml has no '{BEGIN.strip()}' … '{END.strip()}' block", file=sys.stderr)
        return 2
    fresh = text[: text.index(BEGIN)] + navigation(manifest, rows) + text[text.index(END) + len(END):]
    if fresh != text:
        differs.append("mkdocs.yml (Tools navigation)")
        if not args.check:
            MKDOCS.write_text(fresh, encoding="utf-8")
    if args.check and differs:
        print("Out of date (run tools/docs/fetch_service_docs.py):\n  " + "\n  ".join(differs), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
