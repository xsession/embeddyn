"""The desktop app's spell checker: several languages at once (packaging/electron/spelling.cjs, Settings › Writing)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import labsettings

ELECTRON = Path(__file__).resolve().parents[2] / "packaging" / "electron"
NODE = shutil.which("node") or next((str(p) for p in [Path.home() / "tools/node/bin/node"] if p.exists()), None)
needs_node = pytest.mark.skipif(NODE is None, reason="needs Node.js")

FAKE = """
const spelling = require(process.argv[1]);
const listeners = {}, calls = [];
let active = ['en-US'], words = ['nucleo'], handler;
const session = {
  availableSpellCheckerLanguages: ['de', 'de-DE', 'en', 'en-GB', 'en-US', 'hu', 'pt', 'pt-BR', 'pt-PT'],
  on: (name, run) => { listeners[name] = run; },
  getSpellCheckerLanguages: () => active,
  setSpellCheckerLanguages: list => { calls.push(list); active = list; },
  removeWordFromSpellCheckerDictionary: word => { words = words.filter(w => w !== word); },
  listWordsInSpellCheckerDictionary: async () => words,
};
const start = platform => spelling.install({ app: { getPreferredSystemLanguages: () => ['hu-HU', 'en'] }, session, platform,
  ipcMain: { handle: (_name, run) => { handler = run; } }, trusted: event => event.lab });
const ask = asked => handler({ lab: true }, asked);
"""


def node(script: str):
    done = subprocess.run([NODE, "-e", FAKE + "(async () => {" + script + "})().then(r => console.log(JSON.stringify(r)))",
                           str(ELECTRON / "spelling.cjs")], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-600:]
    return json.loads(done.stdout)


@needs_node
def test_languages_are_matched_and_offered_once():
    got = node("const a = session.availableSpellCheckerLanguages; return [spelling.offered(a),"
               "spelling.known(['hu_HU', 'en', 'pt', 'de-DE', 'en-GB', 'xx', 'hu'], a), spelling.known(null, a)];")
    assert got == [["de", "en-GB", "en-US", "hu", "pt-BR", "pt-PT"], ["hu", "en-US", "pt-BR", "de", "en-GB"], []]


@needs_node
def test_without_a_choice_the_systems_languages_and_english():
    got = node("start('linux'); const a = await ask({ languages: [] }); const b = await ask({ languages: ['de', 'hu'] }); return [a.active, b.active];")
    assert got == [["hu", "en-US"], ["de", "hu"]]


@needs_node
def test_a_dictionary_that_failed_is_asked_for_again():
    got = node("start('linux'); await ask({ languages: ['hu'] }); listeners['spellcheck-dictionary-download-failure']({}, 'hu');"
               "const a = await ask({}); calls.length = 0; const b = await ask({ languages: ['hu'] }); return [a.dictionaries, calls, b.dictionaries];")
    assert got == [{"hu": "failed"}, [[], ["hu"]], {}]


@needs_node
def test_words_are_forgotten_and_macos_chooses_by_itself():
    got = node("start('darwin'); const a = await ask({ languages: ['hu'], forget: 'nucleo' }); return [a.automatic, a.active, a.words, calls];")
    assert got == [True, [], [], []]


@needs_node
def test_only_the_labs_page_may_ask():
    assert node("start('linux'); return handler({ lab: false }, {}).then(() => 'answered', e => e.message);") == "not for this page"


@needs_node
def test_the_text_menu():
    got = node("""const flags = { canCut: true, canCopy: true, canPaste: true, canSelectAll: true };
      const labels = p => spelling.textMenu({ editFlags: flags, dictionarySuggestions: [], ...p }, {}, () => {}).map(i => i.label ?? i.role).filter(Boolean);
      return [labels({ misspelledWord: '' }), labels({ misspelledWord: 'kutyaa', dictionarySuggestions: ['kutya'] })[0], labels({ misspelledWord: 'zzz' })[0]];""")
    assert got == [["cut", "copy", "paste", "selectAll", "Spelling languages…"], "kutya", "No suggestions"]


def test_the_installer_packs_every_file_the_app_loads():
    packed = (ELECTRON / "electron-builder.cjs").read_text(encoding="utf-8")
    main = (ELECTRON / "main.cjs").read_text(encoding="utf-8")
    for name in {*re.findall(r"require\('\./([\w.]+)'\)", main), *re.findall(r"__dirname, '([\w]+\.cjs)'", main)}:
        assert (ELECTRON / name).is_file() and f"'{name}'" in packed, name


def test_the_choice_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path))
    kept = labsettings.save({"spelling": " hu, en-US,hu "})
    assert kept["values"]["spelling"] == "hu, en-US"
    assert labsettings.stored() == {"spelling": "hu, en-US"}
    with pytest.raises(labsettings.SettingsError):
        labsettings.save({"spelling": "../x"})
    assert labsettings.save({"spelling": ""})["values"]["spelling"] == ""
