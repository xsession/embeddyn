"""The Lab's page keeps two promises (embeddyn/mechatronics/gui/static):

* every button does something: each workspace tab has its workspace, each control with an id is wired up by a
  script, each id-less button carries a data-* attribute that a script listens for;
* every field that takes a file or folder on this computer has a Browse button (``data-browse``, browse.js and
  ``GET /api/fs``), and no script asks for a path through a bare ``prompt()``.

New fields and buttons are checked too: the scan reads index.html and every script, not a fixed list.
"""
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui.filebrowse import listing
from embeddyn.mechatronics.gui.server import serve

STATIC = Path(__file__).resolve().parents[2] / "embeddyn/mechatronics/gui/static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
SCRIPTS = {p.name: p.read_text(encoding="utf-8") for p in sorted(STATIC.glob("*.js"))}
JS = "\n".join(SCRIPTS.values())
CSS = (STATIC / "style.css").read_text(encoding="utf-8")

# What a path field looks like: its placeholder, title or id speaks of a path, folder or a file type.
PATHLIKE = re.compile(r"/path\b|\bpath\b|folder|directory|\.(elf|hex|yaml|json|cir|ioc|kicad_pcb|wav|pdf|png|jpe?g|zpinproj|sc|step|pcap)\b"
                      r"|^/|^~/|[A-Z]:\\\\", re.I)
# Not a path although it reads like one: URLs, search boxes, names, topics.
NOT_A_PATH = re.compile(r"search|https?://|topic|\bname\b|e\.g\. can|filter", re.I)


def _tags(tag):
    return [m.group(0) for m in re.finditer(rf"<{tag}\b[^>]*>", HTML, re.S)]


def _label_of(tag):
    """The opening <label ...> tag and text right before ``tag`` when it sits inside a label (its title counts too)."""
    at = HTML.find(tag)
    before = HTML[max(0, at - 400):at]
    start = before.rfind("<label")
    return "" if start < 0 or "</label>" in before[start:] else re.sub(r"<(?!label)[^>]*>", " ", before[start:])


def _attr(tag, name):
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return m.group(1) if m else None


def _referenced(identifier):
    """True when a script reaches the element: by its id literally, or through a template such as `${key}-start`."""
    if re.search(rf"""['"`#]{re.escape(identifier)}['"`\s\],.:)]""", JS):
        return True
    for prefix, suffix in re.findall(r"`([\w-]*)\$\{[^}`]+\}([\w-]*)`", JS):
        if (prefix or suffix) and identifier.startswith(prefix) and identifier.endswith(suffix) \
                and len(identifier) > len(prefix) + len(suffix):
            return True
    return False


# --- buttons ---------------------------------------------------------------------------------------------------

def test_every_workspace_tab_has_its_workspace_and_back():
    tabs = {_attr(t, "data-ws") for t in _tags("button") if _attr(t, "data-ws")}
    panes = {m.group(1) for m in re.finditer(r'<\w+\b[^>]*\bid="ws-([\w-]+)"[^>]*>', HTML) if "workspace" in m.group(0)}
    assert tabs, "no workspace tabs found"
    assert tabs == panes, f"tabs without a workspace: {tabs - panes}; workspaces without a tab: {panes - tabs}"


@pytest.mark.parametrize("kind", ["button", "input", "select", "textarea"])
def test_every_control_with_an_id_is_wired_up(kind):
    unwired = [i for t in _tags(kind) if (i := _attr(t, "id")) and not _referenced(i)
               and "data-browse" not in t and "onclick" not in t]
    assert not unwired, f"{kind}s no script uses (dead controls): {unwired}"


def test_buttons_without_an_id_are_handled_by_their_data_attribute():
    lost = []
    for tag in _tags("button"):
        if _attr(tag, "id") or "onclick" in tag or 'type="submit"' in tag:
            continue
        data = re.findall(r"\bdata-([\w-]+)=", tag)
        camel = [re.sub(r"-(\w)", lambda m: m.group(1).upper(), d) for d in data]
        if not any(f"[data-{d}" in JS or f"dataset.{c}" in JS for d, c in zip(data, camel)):
            lost.append(tag[:90])
    assert not lost, f"buttons nothing listens to: {lost}"


def test_every_script_of_the_page_exists():
    for src in re.findall(r'<script[^>]+src="/([^"]+)"', HTML):
        assert (STATIC / src).is_file(), src
    for name, text in SCRIPTS.items():
        for module in re.findall(r"""from\s+['"]\./([\w.-]+)['"]""", text):
            assert (STATIC / module).is_file(), f"{name} imports missing {module}"


# --- Browse buttons ---------------------------------------------------------------------------------------------

def test_browse_js_loads_before_the_scripts_that_use_it():
    sources = re.findall(r'<script[^>]+src="/([^"]+)"', HTML)
    assert "browse.js" in sources and sources.index("browse.js") < sources.index("app.js")
    for name, text in SCRIPTS.items():
        if "pickPath(" in text and name != "browse.js":
            assert "from './browse.js'" in text, f"{name} calls pickPath without importing it"


def _page_path_fields():
    for tag in _tags("input"):
        kind = (_attr(tag, "type") or "text").lower()
        if kind not in ("text", "search", "") or "data-nobrowse" in tag:
            continue
        words = " ".join(filter(None, (_attr(tag, "placeholder"), _attr(tag, "title"), _attr(tag, "id"), _label_of(tag))))
        if PATHLIKE.search(words) and not NOT_A_PATH.search(_attr(tag, "placeholder") or ""):
            yield tag


def test_the_path_scan_still_sees_the_known_fields():
    """Guards the heuristic itself: if it stopped matching these, the Browse checks would pass on nothing."""
    seen = {_attr(t, "id") for t in _page_path_fields()}
    assert {"open-path", "wokwi-path", "sc-path", "sc-out", "sc-fw", "emu-project", "emu-elf", "emu-pinout"} <= seen, seen


def test_page_path_fields_have_a_browse_button():
    missing = [_attr(tag, "id") or tag[:60] for tag in _page_path_fields() if "data-browse" not in tag]
    assert not missing, f"path fields without data-browse in index.html: {missing}"


def test_script_made_path_fields_have_a_browse_button():
    """An input a script builds whose placeholder asks for a path gets data-browse (in the same statement)."""
    missing = []
    for name, text in SCRIPTS.items():
        if name == "browse.js":
            continue
        for m in re.finditer(r"""\(\s*['"]input['"]\s*,\s*\{""", text):
            statement = text[m.start(): text.find(";", m.end()) + 200]
            placeholder = re.search(r"""placeholder:\s*(['"`])(.*?)\1""", statement[:600])
            if not placeholder:
                continue
            words = placeholder.group(2)
            if PATHLIKE.search(words) and not NOT_A_PATH.search(words) and "browse" not in statement[:800] \
                    and "nobrowse" not in statement[:800]:
                missing.append(f"{name}:{text.count(chr(10), 0, m.start()) + 1} {words[:50]}")
    assert not missing, f"script-made path fields without data-browse: {missing}"


def test_no_script_asks_for_a_path_with_prompt():
    asked = []
    for name, text in SCRIPTS.items():
        for m in re.finditer(r"\bprompt\(\s*(['\"`])(.*?)\1", text):
            if PATHLIKE.search(m.group(2)) and not NOT_A_PATH.search(m.group(2)):
                asked.append(f"{name}:{text.count(chr(10), 0, m.start()) + 1} {m.group(2)[:60]}")
    assert not asked, f"paths asked through prompt(); use pickPath from browse.js: {asked}"


def test_no_script_calls_prompt():
    """The desktop app is Electron, where window.prompt() throws; text comes from askText/askFields (browse.js)."""
    calls = []
    for name, text in SCRIPTS.items():
        code = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)
        for m in re.finditer(r"(?<![\w.])(?:window\.)?prompt\(", code):
            calls.append(f"{name}: {code[m.start():m.start() + 50]}")
    assert not calls, f"prompt() does not exist in the desktop app; use askText/askFields from browse.js: {calls}"


def test_open_menu_starts_with_the_project_file_and_scrolls():
    """Many examples made the Open menu taller than the window, with the project-file field out of reach."""
    menu = HTML[HTML.index('id="open-menu"'):]
    assert menu.index('id="btn-open-file"') < menu.index('id="example-list"')
    assert menu.index('id="open-path"') < menu.index('id="example-list"')
    assert re.search(r"#open-menu\s*\{[^}]*overflow-y:\s*auto", CSS), "the Open menu must scroll"


def test_browse_modes_are_known():
    modes = {_attr(t, "data-browse") for t in _tags("input") if _attr(t, "data-browse")}
    modes |= set(re.findall(r"""['"]data-browse['"]\s*:\s*['"](\w+)['"]""", JS))
    modes |= set(re.findall(r"""\bbrowse:\s*['"](\w+)['"]""", JS))
    assert modes and modes <= {"file", "dir", "save", "any"}, modes


# --- the folder listing behind them -----------------------------------------------------------------------------

@pytest.fixture
def tree(tmp_path):
    (tmp_path / "b-dir").mkdir()
    (tmp_path / "a-dir").mkdir()
    (tmp_path / ".hidden").write_text("x")
    (tmp_path / "fw.elf").write_bytes(b"\x7fELF" + bytes(60))
    (tmp_path / "Notes.TXT").write_text("n")
    (tmp_path / "board.HEX").write_text(":00")
    return tmp_path


def test_listing_puts_folders_first_and_hides_dot_files(tree):
    found = listing(str(tree))
    assert [e["name"] for e in found["entries"]] == ["a-dir", "b-dir", "board.HEX", "fw.elf", "Notes.TXT"]
    assert found["path"] == str(tree.resolve()) and found["parent"] == str(tree.resolve().parent)
    assert next(e for e in found["entries"] if e["name"] == "fw.elf")["size"] == 64
    assert ".hidden" in [e["name"] for e in listing(str(tree), hidden=True)["entries"]]
    assert found["roots"] and found["home"] and not found["error"]


def test_listing_filters_by_ending_and_kind(tree):
    assert [e["name"] for e in listing(str(tree), ext=".elf,hex")["entries"]] == ["a-dir", "b-dir", "board.HEX", "fw.elf"]
    assert [e["name"] for e in listing(str(tree), kind="dir")["entries"]] == ["a-dir", "b-dir"]


def test_listing_of_a_file_opens_its_folder_with_it_selected(tree):
    found = listing(str(tree / "fw.elf"))
    assert found["path"] == str(tree.resolve()) and found["selected"] == "fw.elf"


def test_listing_of_a_missing_folder_falls_back_to_a_parent(tree):
    found = listing(str(tree / "gone" / "deeper"))
    assert found["error"] and found["path"] == str(tree.resolve())


def test_listing_without_a_path_is_the_home_folder():
    assert listing("")["path"] == str(Path.home().resolve())


@pytest.fixture
def lab():
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.lab_state.stop_all()
    server.server_close()


def test_fs_endpoint_lists_and_refuses_other_sites(lab, tree):
    query = urllib.parse.urlencode({"path": str(tree), "kind": "dir"})
    with urllib.request.urlopen(f"{lab}/api/fs?{query}", timeout=10) as response:
        found = json.loads(response.read())
    assert [e["name"] for e in found["entries"]] == ["a-dir", "b-dir"]
    request = urllib.request.Request(f"{lab}/api/fs?{query}", headers={"Origin": "http://evil.example"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=10)
    assert error.value.code == 403


def test_page_serves_browse_js(lab):
    with urllib.request.urlopen(f"{lab}/browse.js", timeout=10) as response:
        text = response.read().decode()
    assert "export function pickPath" in text and "/api/fs" in text
