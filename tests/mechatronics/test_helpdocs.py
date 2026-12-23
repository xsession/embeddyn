"""The documentation inside the Lab (gui/helpdocs.py) and the static parts of the Lab's navigation: the groups of the
activity bar, the search and the Help menu."""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import helpdocs

STATIC = Path(helpdocs.__file__).resolve().parent / "static"


@pytest.fixture
def docs(tmp_path, monkeypatch):
    root = tmp_path / "docs"
    (root / "lab").mkdir(parents=True)
    (root / "images").mkdir()
    (root / "index.md").write_text("---\ntitle: x\n---\n# Welcome\n\nSee [pins](lab/pins.md).\n", encoding="utf-8")
    (root / "lab" / "pins.md").write_text(
        "# Pins\n\n## Clock tree {#clocks}\n\n```\n## not a heading\n```\n\n### The `PLL` and *more*\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n![shot](../images/shot.png)\n", encoding="utf-8")
    (root / "lab" / "orphan.md").write_text("# Not in the nav\n", encoding="utf-8")
    (root / "images" / "shot.png").write_bytes(b"\x89PNG")
    (root / "secret.txt").write_text("no", encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text(
        "site_url: https://example.org/docs\nnav:\n  - Home: index.md\n  - The Lab:\n      - Describe:\n          - Pins: lab/pins.md\n"
        "markdown_extensions:\n  - pymdownx.emoji:\n      emoji_index: !!python/name:material.extensions.emoji.twemoji\n", encoding="utf-8")
    monkeypatch.setenv("EMBEDDYN_DOCS_DIR", str(root))
    helpdocs._cache.clear()
    yield root
    helpdocs._cache.clear()


def test_index_follows_the_nav_and_reads_headings(docs):
    index = helpdocs.index()
    assert index["available"] and index["site"] == "https://example.org/docs/"
    assert [(p["path"], p["title"], p["section"]) for p in index["pages"]] == [("index.md", "Home", ""), ("lab/pins.md", "Pins", "The Lab › Describe")]
    assert index["pages"][1]["headings"] == [{"text": "Clock tree", "anchor": "clock-tree"}, {"text": "The PLL and more", "anchor": "the-pll-and-more"}]
    assert helpdocs.site_url("lab/pins.md") == "https://example.org/docs/lab/pins/"
    assert helpdocs.site_url("index.md") == "https://example.org/docs/"


def test_without_a_nav_every_page_is_listed(docs):
    (docs.parent / "mkdocs.yml").unlink()
    paths = [p["path"] for p in helpdocs.index(refresh=True)["pages"]]
    assert set(paths) == {"index.md", "lab/pins.md", "lab/orphan.md"}


def test_without_a_docs_folder_the_site_is_named(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_DOCS_DIR", str(tmp_path / "nowhere"))
    helpdocs._cache.clear()
    index = helpdocs.index()
    assert index["available"] is False and index["pages"] == [] and index["site"].startswith("https://")
    helpdocs._cache.clear()


def test_page_is_rendered(docs):
    page = helpdocs.page("lab/pins.md")
    assert page["title"] == "Pins" and page["url"].endswith("/lab/pins/")
    if page["rendered"]:
        assert "<table>" in page["html"] and 'src="../images/shot.png"' in page["html"] and "<h2" in page["html"]
    else:
        assert "Clock tree" in page["html"]
    assert "title: x" not in helpdocs.page("index.md")["html"]          # the front matter is not shown


@pytest.mark.parametrize("path", ["../mkdocs.yml", "/etc/passwd", "lab/../../mkdocs.yml", "secret.txt", "", "lab\\pins.md"])
def test_only_pages_and_pictures_of_the_docs_are_served(docs, path):
    with pytest.raises(ValueError):
        helpdocs.page(path)
    with pytest.raises(ValueError):
        helpdocs.asset(path)


def test_assets(docs):
    assert helpdocs.asset("images/shot.png") == (b"\x89PNG", "image/png")
    with pytest.raises(FileNotFoundError):
        helpdocs.asset("images/none.png")
    with pytest.raises(FileNotFoundError):
        helpdocs.page("lab/none.md")


def test_the_lab_serves_the_documentation(docs):
    from embeddyn.mechatronics.gui.server import serve

    server = serve(port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        index = json.load(urllib.request.urlopen(f"{base}/api/help/index", timeout=20))
        assert [p["path"] for p in index["pages"]] == ["index.md", "lab/pins.md"]
        assert json.load(urllib.request.urlopen(f"{base}/api/help/page?path=lab/pins.md", timeout=20))["title"] == "Pins"
        picture = urllib.request.urlopen(f"{base}/help/files/images/shot.png", timeout=20)
        assert picture.read() == b"\x89PNG" and picture.headers["Content-Type"] == "image/png"
        for bad, status in (("/api/help/page?path=../mkdocs.yml", 400), ("/api/help/page?path=lab/none.md", 404), ("/help/files/secret.txt", 400)):
            with pytest.raises(urllib.error.HTTPError) as refused:
                urllib.request.urlopen(base + bad, timeout=20)
            assert refused.value.code == status
    finally:
        server.shutdown()
        server.server_close()


def test_every_workspace_is_in_a_group_and_has_what_the_navigation_needs():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    buttons = re.findall(r'<button data-ws="(\w+)" title="([^"]+)"', html)
    workspaces = [ws for ws, _ in buttons]
    assert len(workspaces) == len(set(workspaces)) and "sdr" in workspaces
    for ws in workspaces:
        assert f'id="ws-{ws}"' in html, ws
    script = (STATIC / "workspaces.js").read_text(encoding="utf-8")
    groups = re.search(r"export const GROUPS = \[(.*?)\n\];", script, re.S).group(1)
    grouped = re.findall(r"'(\w+)'", " ".join(re.findall(r"\[('[\w', ]+)\]\]", groups)))
    assert sorted(grouped) == sorted(ws for ws in workspaces if ws != "settings")       # each once, none forgotten
    presets = re.search(r"export const PRESETS = \[(.*?)\n\];", script, re.S).group(1)
    assert set(re.findall(r"'([a-z]+)'", " ".join(re.findall(r", \[([^\]]+)\]\]", presets)))) <= set(workspaces)
    listed = re.search(r"const WORKSPACES = \[(.*?)\];", (STATIC / "studio.js").read_text(encoding="utf-8")).group(1)
    assert set(re.findall(r"'(\w+)'", listed)) == set(workspaces)
    about = re.search(r"const ABOUT = \{(.*?)\n\};", script, re.S).group(1)
    for ws, title in buttons:                                   # every workspace says what it is for, in the bar or here
        assert ":" in re.sub(r" \(Alt\+\d\)$", "", title) or re.search(rf"\b{ws}:", about), ws
    for name in ("workspaces.js", "help.js", "search.js", "sdr.js"):
        assert f'src="/{name}"' in html
    for control in ('id="btn-search"', 'id="btn-help"', 'id="help-menu"'):
        assert control in html
