"""A model run by embeddyn itself: llama.cpp's llama-server with a GGUF file, so that nothing leaves this computer.

The program can be one's own build, one on the PATH, or a published build that is downloaded from llama.cpp's releases on
GitHub. Models are ``.gguf`` files in a folder (LM Studio's own folder works too); one can be downloaded into it. Downloads begin
only when the user asks for one, go on where they stopped, and are checked against the published checksum where there is one.
"""
from __future__ import annotations

import atexit
import hashlib
import http.client
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections import deque
from pathlib import Path
from typing import Any

from embeddyn.services import web_trust

from .llm import ModelError

RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5"
EXE = "llama-server.exe" if os.name == "nt" else "llama-server"
PRESETS = (
    {"name": "Qwen3.8 27B", "about": "the one the skills were tried with; a graphics card with 24 GB", "file": "Qwen3.8-27B-Q4_K_M.gguf", "size": 16810714336,
     "url": "https://huggingface.co/lmstudio-community/Qwen3.8-27B-GGUF/resolve/main/Qwen3.8-27B-Q4_K_M.gguf"},
    {"name": "Qwen3.5 9B", "about": "for a graphics card with 8 to 12 GB; not tried, expect more mistakes", "file": "Qwen3.5-9B-Q4_K_M.gguf", "size": 5627044256,
     "url": "https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf"},
)
_NOTES = (("cuda", "NVIDIA graphics card"), ("vulkan", "graphics card of any maker, through Vulkan"), ("rocm", "AMD graphics card"), ("sycl", "Intel graphics card"),
          ("openvino", "Intel processor and graphics"), ("metal", "Apple graphics"), ("cpu", "processor only: works everywhere, slow with a large model"))


# files ----------------------------------------------------------------------------------------------------------------
def models_dir(use: dict[str, Any]) -> Path:
    from .llm import settings_file
    return Path(use["models_dir"]) if use.get("models_dir") else settings_file().parent / "models"


def engines_dir(use: dict[str, Any]) -> Path:
    return models_dir(use) / "llama.cpp"


def model_files(use: dict[str, Any]) -> list[dict[str, Any]]:
    """The models in the folder and up to three folders below it, as paths from it. Vision parts and later pieces of a split file are none."""
    base, found = models_dir(use), []
    for folder, names, files in os.walk(base) if base.is_dir() else ():
        depth = len(Path(folder).relative_to(base).parts)
        names[:] = [] if depth >= 3 else sorted(n for n in names if not n.startswith(".") and n != "llama.cpp")
        for name in sorted(files):
            piece = re.search(r"-(\d{5})-of-\d{5}\.gguf$", name, re.I)
            if name.lower().endswith(".gguf") and not name.lower().startswith("mmproj") and not (piece and int(piece.group(1)) != 1):
                file = Path(folder) / name
                try:
                    found.append({"name": file.relative_to(base).as_posix(), "size": file.stat().st_size})
                except OSError:
                    continue
    return found


def engines(use: dict[str, Any]) -> list[dict[str, str]]:
    """The builds that were downloaded, the newest first."""
    found = []
    for note in engines_dir(use).glob("*/engine.json"):
        try:
            held = json.loads(note.read_text(encoding="utf-8"))
            if (note.parent / held["server"]).is_file():
                found.append({"id": note.parent.name, "build": held["build"], "variant": held["variant"], "server": str(note.parent / held["server"])})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(found, key=lambda e: -int(re.sub(r"\D", "", e["build"]) or 0))


def binary(use: dict[str, Any]) -> str:
    """The llama-server to start: the one in the settings, else a downloaded one, else the one on the PATH."""
    if use.get("llama_binary"):
        return use["llama_binary"]
    held = engines(use)
    return held[0]["server"] if held else shutil.which("llama-server") or ""


# downloads ------------------------------------------------------------------------------------------------------------
class Download:
    """One download at a time, in the background."""

    def __init__(self) -> None:
        self.job: dict[str, Any] | None = None
        self._stop, self._lock = threading.Event(), threading.Lock()

    def status(self) -> dict[str, Any] | None:
        return dict(self.job) if self.job else None

    def cancel(self) -> None:
        self._stop.set()

    def start(self, label: str, work: Any) -> dict[str, Any]:
        with self._lock:
            if self.job and self.job["state"] == "running":
                raise ValueError(f"{self.job['label']} is being downloaded: wait for it, or cancel it")
            self._stop.clear()
            self.job = {"label": label, "state": "running", "got": 0, "size": 0, "problem": ""}

        def go() -> None:
            job = self.job
            assert job is not None
            try:
                work(job)
                job["state"] = "done"
            except Exception as error:                   # noqa: BLE001 - shown on the page
                job["state"], job["problem"] = ("cancelled", "") if self._stop.is_set() else ("failed", str(error) or type(error).__name__)
        threading.Thread(target=go, name="llama-download", daemon=True).start()
        return self.status() or {}

    def fetch(self, job: dict[str, Any], url: str, target: Path, size: int = 0, digest: str = "") -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url, headers={"User-Agent": "llama-download", **({"Range": f"bytes={have}-"} if have else {})})
        try:
            answer = urllib.request.urlopen(request, timeout=60, context=web_trust())      # noqa: S310 - https only, checked by the callers
        except urllib.error.HTTPError as error:
            if error.code != 416:
                raise RuntimeError(f"the server answered HTTP {error.code}") from None
            answer = None                                             # everything is here already
        if answer is not None:
            with answer:
                if have and answer.status != 206:
                    have = 0
                length = int(answer.headers.get("Content-Length") or 0)
                job["size"], job["got"] = (have + length if length else size), have
                free = shutil.disk_usage(target.parent).free
                if length and free < length + 200_000_000:
                    raise RuntimeError(f"not enough space in {target.parent}: {length / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free. Choose another folder for the models")
                with open(part, "ab" if have else "wb") as out:
                    while chunk := answer.read(1 << 20):
                        if self._stop.is_set():
                            raise RuntimeError("cancelled")
                        out.write(chunk)
                        job["got"] += len(chunk)
            if length and job["got"] != job["size"]:
                raise RuntimeError("the connection broke off: start it again, it goes on where it stopped")
        if digest.startswith("sha256:"):
            job["label"] += ": checking"
            sha = hashlib.sha256()
            with open(part, "rb") as held:
                while chunk := held.read(1 << 22):
                    sha.update(chunk)
            if sha.hexdigest() != digest[7:]:
                part.unlink()
                raise RuntimeError("the file is damaged (its checksum is wrong): it was removed, start again")
        os.replace(part, target)


download = Download()


def get_model(use: dict[str, Any], url: str) -> dict[str, Any]:
    """Download a .gguf from an https address into the models folder."""
    name = url.split("?")[0].rsplit("/", 1)[-1]
    if not url.startswith("https://") or not re.fullmatch(r"[\w.+-]+\.gguf", name, re.I):
        raise ValueError("give the https address of one .gguf file")
    target = models_dir(use) / name
    if target.exists():
        raise ValueError(f"{name} is there already")
    known = next((p["size"] for p in PRESETS if p["url"] == url), 0)
    return download.start(name, lambda job: download.fetch(job, url, target, known))


def builds() -> dict[str, Any]:
    """The builds of the newest llama.cpp release for this computer."""
    system = {"Linux": "ubuntu", "Darwin": "macos", "Windows": "win"}.get(platform.system())
    arch = {"x86_64": "x64", "AMD64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine())
    if not system or not arch:
        return {"build": "", "assets": []}
    request = urllib.request.Request(RELEASES, headers={"Accept": "application/vnd.github+json", "User-Agent": "llama-download"})
    try:
        with urllib.request.urlopen(request, timeout=20, context=web_trust()) as answer:   # noqa: S310
            releases = json.load(answer)
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise ValueError(f"GitHub cannot be asked for llama.cpp's builds: {error}") from None
    for release in releases:
        assets, tag = [], release["tag_name"]
        for asset in release.get("assets") or []:
            match = re.fullmatch(rf"(cudart-)?llama-{re.escape(tag)}-bin-{system}-(?:(.+)-)?{arch}\.(zip|tar\.gz)", asset["name"])
            if match and asset["browser_download_url"].startswith("https://github.com/ggml-org/llama.cpp/"):
                variant = match.group(2) or ("metal" if system == "macos" else "cpu")
                assets.append({"name": asset["name"], "variant": variant + (" with CUDA's own files" if match.group(1) else ""), "size": asset["size"], "digest": asset.get("digest") or "",
                               "url": asset["browser_download_url"], "about": next((t for k, t in _NOTES if k in variant), variant)})
        if assets:
            runtimes = {a["name"]: a for a in release["assets"] if a["name"].startswith("cudart-llama-bin-win-")}
            return {"build": tag, "assets": assets, "runtimes": runtimes}
    return {"build": "", "assets": []}


def get_engine(use: dict[str, Any], name: str) -> dict[str, Any]:
    offered = builds()
    asset = next((a for a in offered["assets"] if a["name"] == name), None)
    if asset is None:
        raise ValueError("this build is not offered for this computer")
    home = engines_dir(use) / f"{offered['build']}-{re.sub(r'[^A-Za-z0-9.]+', '_', asset['variant'])}"
    wanted = [(asset["url"], asset["name"], asset["size"], asset["digest"])]
    windows = re.fullmatch(r"llama-.*-bin-win-(cuda-[\d.]+)-(\w+)\.zip", name)
    runtime = offered["runtimes"].get(f"cudart-llama-bin-win-{windows.group(1)}-{windows.group(2)}.zip") if windows else None
    if runtime:                                          # on Windows CUDA's own files are an archive of their own
        wanted.append((runtime["browser_download_url"], runtime["name"], runtime["size"], runtime.get("digest") or ""))

    def work(job: dict[str, Any]) -> None:
        fresh = home.with_name(home.name + ".new")
        shutil.rmtree(fresh, ignore_errors=True)
        fresh.mkdir(parents=True)
        for url, file, size, digest in wanted:
            archive = home.parent / file
            download.fetch(job, url, archive, size, digest)
            unpack(archive, fresh)
            archive.unlink()
        server = next(iter(sorted(fresh.rglob(EXE), key=lambda p: len(p.parts))), None)
        if server is None:
            raise RuntimeError(f"there is no {EXE} in the archive")
        if os.name != "nt":
            server.chmod(server.stat().st_mode | 0o755)
        (fresh / "engine.json").write_text(json.dumps({"build": offered["build"], "variant": asset["variant"], "server": server.relative_to(fresh).as_posix()}), encoding="utf-8")
        shutil.rmtree(home, ignore_errors=True)
        fresh.rename(home)
    return download.start(f"llama.cpp {offered['build']} ({asset['variant']})", work)


def unpack(archive: Path, into: Path) -> None:
    """Unpack an archive; nothing in it may land outside the folder."""
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as held:
            for name in held.namelist():
                if into.resolve() not in (into / name).resolve().parents and (into / name).resolve() != into.resolve():
                    raise RuntimeError(f"the archive has a file outside its folder: {name}")
            held.extractall(into)
    else:
        with tarfile.open(archive) as held:
            held.extractall(into, filter="data")


# the server -----------------------------------------------------------------------------------------------------------
class Server:
    """The llama-server that this process runs: at most one."""

    def __init__(self) -> None:
        self.log: deque[str] = deque(maxlen=300)
        self.problem = ""
        self._process: subprocess.Popen[str] | None = None
        self._with: tuple[Any, ...] = ()
        self._ready = False
        self._lock = threading.Lock()
        atexit.register(self.stop)

    def status(self) -> dict[str, Any]:
        process = self._process
        alive = process is not None and process.poll() is None
        return {"state": ("ready" if self._ready else "loading") if alive else "stopped", "pid": process.pid if alive and process else None,
                "model": Path(self._with[1]).name if alive else "", "port": self._with[2] if alive else None, "problem": "" if alive else self.problem}

    @staticmethod
    def _healthy(port: int) -> bool:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            connection.request("GET", "/health")
            return connection.getresponse().status == 200
        except (OSError, http.client.HTTPException):
            return False
        finally:
            connection.close()

    def ensure(self, use: dict[str, Any], wait: float = 600, stopped: Any = lambda: False) -> None:
        """Start it with these settings, or keep the one that has them already; back when its model is loaded."""
        with self._lock:
            program, model = binary(use), models_dir(use) / (use.get("llama_model") or "")
            if not program or not Path(program).is_file():
                raise ModelError("there is no llama-server: download a build in Settings › AI assistant, or give the path of your own")
            if not use.get("llama_model") or not model.is_file():
                raise ModelError("no model file is chosen: Settings › AI assistant")
            wanted = (program, str(model), use["llama_port"], use["context"], use["llama_gpu_layers"], use["llama_args"])
            if self._process is not None and self._process.poll() is None:
                if self._with != wanted:
                    self._end()
            if self._process is None or self._process.poll() is not None:
                self._launch(use, wanted)
        until, process = time.monotonic() + wait, self._process
        while process is not None and time.monotonic() < until and not stopped():
            if process.poll() is not None:
                raise ModelError(f"llama-server ended: {self.problem}")
            if self._healthy(use["llama_port"]):
                self._ready = True
                return
            time.sleep(0.3)
        raise ModelError("stopped" if stopped() else "the model was not loaded in time")

    def _launch(self, use: dict[str, Any], wanted: tuple[Any, ...]) -> None:
        port = use["llama_port"]
        if self._healthy(port):
            raise ModelError(f"port {port} is used by another server: choose another one in Settings › AI assistant")
        # --jinja: the model's own template, without which llama-server takes no tools
        command = [wanted[0], "-m", wanted[1], "--host", "127.0.0.1", "--port", str(port), "-c", str(use["context"]), "--jinja", "-np", "1", "--alias", "local"]
        if use["llama_gpu_layers"] is not None:
            command += ["-ngl", str(use["llama_gpu_layers"])]
        command += shlex.split(use["llama_args"] or "")
        folder, env = str(Path(wanted[0]).parent), dict(os.environ)
        if os.name != "nt":                              # the libraries of a build lie beside it
            name = "DYLD_LIBRARY_PATH" if platform.system() == "Darwin" else "LD_LIBRARY_PATH"
            env[name] = os.pathsep.join(filter(None, [folder, env.get(name)]))
        self.log.clear()
        self._ready, self.problem = False, ""
        try:
            self._process = subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, errors="replace", start_new_session=os.name != "nt")
        except OSError as error:
            raise ModelError(f"llama-server cannot be started: {error}") from None
        self._with = wanted
        threading.Thread(target=self._read, args=(self._process,), name="llama-log", daemon=True).start()

    def _read(self, process: subprocess.Popen[str]) -> None:
        for line in process.stdout or ():
            self.log.append(line.rstrip()[:400])
        code = process.wait()
        if process is self._process and code:
            said = [line for line in self.log if re.search(r"error|fail|unable|invalid", line, re.I)]
            self.problem = f"exit code {code}. " + " | ".join(said[-3:] or list(self.log)[-2:])

    def _end(self) -> None:
        process, self._process, self._ready = self._process, None, False
        if process is not None and process.poll() is None:
            from ..proctree import terminate_tree
            terminate_tree(process.pid)

    def stop(self) -> None:
        with self._lock:
            self._end()


server = Server()
