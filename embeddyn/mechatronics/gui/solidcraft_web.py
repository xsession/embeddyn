"""SolidCraft's browser edition, for the Mechanical workspace: the whole program inside the tab.

SolidCraft compiles to WebAssembly (``externals/solidcraft/apps/solidcraft-web``). Its own build uses ``trunk``; the
Lab needs less, so this module does it with what is there: ``cargo`` compiles it, ``wasm-bindgen`` writes the
JavaScript around it, and :func:`bundle` puts the page, fonts and icons beside them as ``index.html`` asks. The result
is a folder of the Lab's tool builds (``provision.builds_dir()/solidcraft-web``), served by the Lab under ``/cad/``.

``wasm-bindgen`` has to be the exact version of the library in SolidCraft's ``Cargo.lock``. One on the path of that
version is used, else its release for this computer is fetched once into the same folder and checked against the
SHA-256 published with it (for the version below, against the one written here).

``$SOLIDCRAFT_WEB`` names a finished build (a folder with ``index.html``) instead.

As a program (``python -m embeddyn.mechatronics.gui.solidcraft_web tool|bundle <solidcraft> <folder>``) it does one
step; the Lab's set-up runs it that way so that its output is in the workspace's log.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import mimetypes
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path
from typing import Any

KEY = "solidcraft-web"
TARGET = "wasm32-unknown-unknown"
PROFILE = "web-release"
# The fast settings: SolidCraft's own (one unit, link-time optimisation) save a third of the size, for an hour and
# 16 GB of memory; on one computer the size does not matter.
CARGO_ENV = {"CARGO_PROFILE_WEB_RELEASE_LTO": "off", "CARGO_PROFILE_WEB_RELEASE_CODEGEN_UNITS": "16"}
FEATURES = "profile,mesh-convert,cadir,solidcore"            # the default ones without usage-stats: nothing is sent
RELEASES = "https://github.com/wasm-bindgen/wasm-bindgen/releases/download"
SHA256 = {"wasm-bindgen-0.2.129-x86_64-unknown-linux-musl.tar.gz": "82d12bb940e2d4e72e0d5605387fc1b8ca179044e012b620f0ce4e7440e8320e"}
EXE = ".exe" if os.name == "nt" else ""
NOTE = ".embeddyn-web.json"

_START = """<script type="module">
import init, * as bindings from './solidcraft-web.js';
const wasm = await init({ module_or_path: './solidcraft-web_bg.wasm' });
window.wasmBindings = bindings;
dispatchEvent(new CustomEvent('TrunkApplicationStarted', { detail: { wasm } }));
</script>"""


# -- what is there -------------------------------------------------------------------------------------------------------
def folder() -> Path:
    from . import provision
    return provision.built(KEY)


def site() -> Path | None:
    """The folder with the finished page, if there is one."""
    configured = os.environ.get("SOLIDCRAFT_WEB")
    path = Path(configured).expanduser() if configured else folder() / "site"
    return path.resolve() if (path / "index.html").is_file() else None


def wasm(source: Path) -> Path:
    return source / "target" / TARGET / PROFILE / "solidcraft-web.wasm"


def state_of(source: Path) -> str:
    """Changes when the browser edition has to be built again: another version, or a change in its own folder."""
    from . import provision
    from .mechanical import version
    return f"{version(source)} {provision.fingerprint(source / 'apps' / 'solidcraft-web')}"


def current(source: Path | None) -> bool:
    if site() is None:
        return False
    if source is None or os.environ.get("SOLIDCRAFT_WEB"):
        return True
    try:
        return json.loads((folder() / NOTE).read_text(encoding="utf-8")).get("source") == state_of(source)
    except (OSError, ValueError, AttributeError):
        return False


def steps(source: Path) -> list[Any]:
    """The set-up's steps (provision.run); none when there is no Rust here or no browser edition in the source."""
    from . import provision
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / f"cargo{EXE}")
    if not Path(cargo).is_file() or not (source / "apps" / "solidcraft-web" / "Cargo.toml").is_file():
        return []
    me = (sys.executable, "-m", __name__ if __name__ != "__main__" else "embeddyn.mechatronics.gui.solidcraft_web")
    env = {"PYTHONPATH": os.pathsep.join(filter(None, [str(provision.ROOT), os.environ.get("PYTHONPATH", "")]))}
    where = (str(source), str(folder()))
    return [provision.Step("get wasm-bindgen for the browser edition", (*me, "tool", *where), provision.ROOT, env),
            provision.Step("build SolidCraft for the tab (Rust: the first time takes many minutes)",
                           (cargo, "build", "--profile", PROFILE, "--target", TARGET, "-p", "solidcraft-web", "--bin", "solidcraft-web",
                            "--no-default-features", "--features", FEATURES), source, CARGO_ENV),
            provision.Step("put the tab's page together", (*me, "bundle", *where), provision.ROOT, env)]


# -- wasm-bindgen --------------------------------------------------------------------------------------------------------
def bindgen_version(source: Path) -> str:
    text = (source / "Cargo.lock").read_text(encoding="utf-8")
    found = re.search(r'name = "wasm-bindgen"\r?\nversion = "([0-9.]+)"', text)
    if not found:
        raise RuntimeError("SolidCraft's Cargo.lock names no wasm-bindgen")
    return found.group(1)


def _archive(version: str) -> str:
    machine = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}.get(platform.machine().lower(), "")
    system = {"linux": "unknown-linux-musl", "darwin": "apple-darwin", "win32": "pc-windows-msvc"}.get(sys.platform, "")
    if not machine or not system:
        raise RuntimeError(f"there is no ready wasm-bindgen for this computer: cargo install wasm-bindgen-cli --version {version}")
    return f"wasm-bindgen-{version}-{machine}-{system}.tar.gz"


def bindgen(source: Path, into: Path) -> str:
    """The wasm-bindgen program of the right version; fetched when it is not here."""
    version = bindgen_version(source)
    kept = into / "wasm-bindgen" / version / f"wasm-bindgen{EXE}"
    for program in (str(kept) if kept.is_file() else None, shutil.which("wasm-bindgen")):
        if program:
            said = subprocess.run([program, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.split()
            if said[-1:] == [version] or version in said:
                return program
    name = _archive(version)
    print(f"fetching {name}", flush=True)
    data = _get(f"{RELEASES}/{version}/{name}")
    unpack(data, SHA256.get(name) or _get(f"{RELEASES}/{version}/{name}.sha256sum").decode().split()[0], kept)
    return str(kept)


def _get(url: str) -> bytes:
    from embeddyn.services import web_trust
    with urllib.request.urlopen(url, timeout=60, context=web_trust()) as answer:
        return answer.read()


def unpack(data: bytes, expected: str, target: Path) -> None:
    """The one program out of the archive, once its checksum is right."""
    found = hashlib.sha256(data).hexdigest()
    if found != expected.strip().lower():
        raise RuntimeError(f"the download is not what was published (SHA-256 {found}, expected {expected}): nothing was kept")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        member = next((m for m in archive.getmembers() if m.isfile() and Path(m.name).name == target.name), None)
        content = archive.extractfile(member) if member else None
        if content is None:
            raise RuntimeError(f"the archive holds no {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        part.write_bytes(content.read())
    part.chmod(0o755)
    os.replace(part, target)


# -- the page ------------------------------------------------------------------------------------------------------------
def page(text: str) -> tuple[str, list[tuple[str, str]]]:
    """SolidCraft's ``index.html`` made ready to serve, and the files (from, to) it asks to have beside it."""
    copies: list[tuple[str, str]] = []

    def link(found: re.Match[str]) -> str:
        fields = {k: html.unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', found.group(0))}
        kind, href = fields.get("rel"), fields.get("href", "")
        if kind == "rust":
            return _START
        name = href.rsplit("/", 1)[-1]
        target = f"{fields['data-target-path']}/{name}" if fields.get("data-target-path") else name
        copies.append((href, target))
        return f'<link rel="stylesheet" href="{html.escape(target)}">' if kind == "css" else ""

    text = re.sub(r"<link data-trunk[^>]*>", link, text)
    # no offline copy: the Lab serves the page itself, and a service worker would go on showing an older build
    return text.replace('"serviceWorker" in navigator', "false"), copies


def bundle(source: Path, into: Path) -> Path:
    """Put the page together beside the finished one, then swap them."""
    program, compiled = bindgen(source, into), wasm(source)
    web = source / "apps" / "solidcraft-web"
    fresh, done, old = into / "site.new", into / "site", into / "site.old"
    for path in (fresh, old):
        shutil.rmtree(path, ignore_errors=True)
    fresh.mkdir(parents=True)
    print(f"wasm-bindgen on {compiled.stat().st_size / 1e6:.0f} MB", flush=True)
    subprocess.run([program, "--target", "web", "--no-typescript", "--weak-refs", "--remove-name-section",
                    "--remove-producers-section", "--out-name", "solidcraft-web", "--out-dir", str(fresh),
                    str(compiled)], check=True, stdin=subprocess.DEVNULL)
    text, copies = page((web / "index.html").read_text(encoding="utf-8"))
    for start, end in copies:
        target = fresh / end
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(web / start, target)
    (fresh / "index.html").write_text(text, encoding="utf-8")
    if done.exists():
        done.rename(old)
    fresh.rename(done)
    shutil.rmtree(old, ignore_errors=True)
    (into / NOTE).write_text(json.dumps({"source": state_of(source), "from": str(source)}), encoding="utf-8")
    print(f"written: {done} ({sum(f.stat().st_size for f in done.rglob('*') if f.is_file()) / 1e6:.0f} MB)", flush=True)
    return done


# -- serving -------------------------------------------------------------------------------------------------------------
def asset(path: str) -> tuple[Path, str, str]:
    """A file of the page: where it is, its type and its version (ETag)."""
    base = site()
    if base is None:
        raise FileNotFoundError("SolidCraft's browser edition is not built yet")
    file = (base / (path or "index.html")).resolve()
    if base not in file.parents or not file.is_file():
        raise FileNotFoundError(f"no {path} in SolidCraft's browser edition")
    kind = {".wasm": "application/wasm", ".js": "text/javascript; charset=utf-8", ".html": "text/html; charset=utf-8",
            ".webmanifest": "application/manifest+json"}.get(file.suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    info = file.stat()
    return file, kind, f'"{info.st_mtime_ns:x}-{info.st_size:x}"'


def main(arguments: list[str]) -> int:
    action, source, into = arguments[0], Path(arguments[1]), Path(arguments[2])
    if action == "tool":
        print(bindgen(source, into))
    elif action == "bundle":
        bundle(source, into)
    else:
        raise SystemExit(f"unknown step {action!r}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"error: {error}") from error
