"""The documentation inside the Lab: the Help menu, the help window and the documentation hits of the search.

The pages are the Markdown files of ``docs/`` (those the documentation site is built from), in the order of
``mkdocs.yml``. They are rendered here with the ``markdown`` package when it is installed; without it a page is shown
as its plain text. Where there is no ``docs/`` folder (an installation without the sources) the Help menu links to
the site instead: :func:`index` says so with ``available: false``.

``$EMBEDDYN_DOCS_DIR`` names another folder.
"""
from __future__ import annotations

import html
import os
import re
import threading
from pathlib import Path
from typing import Any

SITE = "https://xsession.github.io/embeddyn/"
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".svg": "image/svg+xml",
          ".webp": "image/webp"}
_EXTENSIONS = ["tables", "fenced_code", "admonition", "attr_list", "def_list", "footnotes", "md_in_html", "abbr", "toc"]
_OPTIONAL = ["pymdownx.details", "pymdownx.superfences", "pymdownx.tabbed", "pymdownx.tasklist", "pymdownx.tilde"]

_lock = threading.Lock()
_cache: dict[str, Any] = {}


def docs_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_DOCS_DIR")
    return Path(configured).expanduser() if configured else Path(__file__).resolve().parents[3] / "docs"


def _inside(relative: str) -> Path:
    """The file of *relative* below the docs folder; raises :class:`ValueError` for anything that is not."""
    root = docs_dir().resolve()
    if not relative or relative.startswith(("/", "\\")) or "\\" in relative or "\x00" in relative:
        raise ValueError("a documentation path is relative, with forward slashes")
    file = (root / relative).resolve()
    if root != file and root not in file.parents:
        raise ValueError("that path is not in the documentation")
    return file


def slug(text: str) -> str:
    """The anchor of a heading, as the ``toc`` extension of ``markdown`` makes it."""
    text = re.sub(r"[`*_]|\{[^}]*\}\s*$", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[-\s]+", "-", re.sub(r"[^\w\s-]", "", text).strip().lower())


def _site_config() -> dict[str, Any]:
    """``mkdocs.yml`` beside the docs folder; its Python tags (emoji, fences) are read as nothing."""
    try:
        import yaml

        class Loader(yaml.SafeLoader):
            pass

        Loader.add_multi_constructor("", lambda loader, suffix, node: None)
        data = yaml.load((docs_dir().parent / "mkdocs.yml").read_text(encoding="utf-8"), Loader=Loader)  # noqa: S506
        return data if isinstance(data, dict) else {}
    except Exception:                                          # no file, no PyYAML, a broken file: the folder is scanned
        return {}


def _flatten(nav: Any, section: tuple[str, ...] = ()) -> list[tuple[str, str | None, tuple[str, ...]]]:
    """``nav`` of mkdocs as ``(file, title or None, sections)`` in reading order."""
    out: list[tuple[str, str | None, tuple[str, ...]]] = []
    for item in nav if isinstance(nav, list) else []:
        if isinstance(item, str):
            out.append((item, None, section))
        elif isinstance(item, dict):
            for title, value in item.items():
                if isinstance(value, str):
                    out.append((value, str(title), section))
                else:
                    out.extend(_flatten(value, section + (str(title),)))
    return out


def _read_headings(file: Path) -> tuple[str | None, list[dict[str, str]]]:
    """The title (first ``#`` heading) and the ``##`` / ``###`` headings of a page, code blocks left out."""
    title, headings, fenced = None, [], False
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, []
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        found = None if fenced else re.match(r"(#{1,3})\s+(.+?)\s*#*\s*$", line)
        if not found:
            continue
        words = re.sub(r"\s*\{[^}]*\}\s*$", "", found.group(2))
        plain = re.sub(r"[`*_]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", words))
        if len(found.group(1)) == 1:
            title = title or plain
        else:
            headings.append({"text": plain, "anchor": slug(words)})
    return title, headings


def index(refresh: bool = False) -> dict[str, Any]:
    """Every page with its title, section and headings: for the Help menu, the help window and the search."""
    root = docs_dir()
    with _lock:
        if not refresh and _cache.get("root") == str(root):
            return _cache["index"]
        config = _site_config()
        site = str(config.get("site_url") or SITE).rstrip("/") + "/"
        if not root.is_dir():
            result: dict[str, Any] = {"available": False, "site": site, "pages": []}
        else:
            listed = [(path, title, section) for path, title, section in _flatten(config.get("nav")) if path.endswith(".md")]
            if not listed:                                     # no nav: every page, by folder
                listed = [(p.relative_to(root).as_posix(), None, tuple(p.relative_to(root).parts[:-1]))
                          for p in sorted(root.rglob("*.md"))]
            pages = []
            for path, title, section in listed:
                file = root / path
                if not file.is_file():
                    continue
                first, headings = _read_headings(file)
                pages.append({"path": path, "title": title or first or Path(path).stem.replace("-", " ").title(),
                              "section": " › ".join(section), "headings": headings})
            result = {"available": True, "site": site, "pages": pages}
        _cache.update(root=str(root), index=result)
        return result


def site_url(path: str) -> str:
    """Where the documentation site has the page *path*."""
    site = index()["site"]
    stem = path[:-3] if path.endswith(".md") else path
    if stem == "index" or stem.endswith("/index"):
        stem = stem[:-5]
    return site + (stem.rstrip("/") + "/" if stem else "")


def page(path: str) -> dict[str, Any]:
    """One page as HTML. Raises :class:`ValueError` for a path that is not a page, :class:`FileNotFoundError` if it is
    not there."""
    if not path.endswith(".md"):
        raise ValueError("a documentation page is a .md file")
    file = _inside(path)
    if not file.is_file():
        raise FileNotFoundError(f"there is no documentation page {path!r}")
    text = file.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)       # front matter
    title = next((p["title"] for p in index()["pages"] if p["path"] == path), None) or _read_headings(file)[0] or path
    try:
        import markdown

        extensions = list(_EXTENSIONS)
        for name in _OPTIONAL:
            try:
                __import__(name)
                extensions.append(name)
            except ImportError:
                pass
        body = markdown.markdown(text, extensions=extensions, extension_configs={"toc": {"permalink": False}})
        rendered = True
    except ImportError:
        body = f"<pre class=\"help-plain\">{html.escape(text)}</pre>"
        rendered = False
    return {"path": path, "title": title, "html": body, "rendered": rendered, "url": site_url(path)}


def asset(path: str) -> tuple[bytes, str]:
    """A picture of the documentation: its bytes and content type."""
    file = _inside(path)
    kind = IMAGES.get(file.suffix.lower())
    if kind is None:
        raise ValueError("only pictures are served from the documentation")
    if not file.is_file():
        raise FileNotFoundError(f"there is no picture {path!r}")
    return file.read_bytes(), kind
