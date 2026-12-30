"""Microsoft's Visual C++ runtime, which a new Windows lacks and MuJoCo cannot load without.

It is downloaded from Microsoft, must carry Microsoft's valid signature, and is installed for the whole computer by its own
setup program: Windows asks for an administrator. It stays when embeddyn is removed, because other programs use it too.
Only the standard library is used, because the installer needs this before anything is installed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

TITLE = "Microsoft Visual C++ runtime"
URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
LICENCE = "The Visual C++ runtime (24 MB) comes under Microsoft's licence terms, which you accept by installing it. Windows asks for an administrator"
BY_HAND = f"get the {TITLE} from {URL}"
DONE = {0: "", 1638: "", 3010: "Restart Windows to finish the installation of the runtime"}      # 1638: a newer one is there
CANCELLED = 1602

# The path comes in the environment, so that nothing in it is read as a command.
SCRIPT = """
$ErrorActionPreference = 'Stop'
$setup = $env:EMBEDDYN_RUNTIME_SETUP
$signed = Get-AuthenticodeSignature -LiteralPath $setup
if ($signed.Status -ne 'Valid' -or $signed.SignerCertificate.Subject -notmatch '(^|, )O=Microsoft Corporation(,|$)') { exit 9001 }
try { $run = Start-Process -FilePath $setup -ArgumentList '/install', '/passive', '/norestart' -Verb RunAs -Wait -PassThru }
catch { exit 1602 }
exit $run.ExitCode
"""


class RuntimeProblem(RuntimeError):
    pass


def missing() -> bool:
    return os.name == "nt" and not (Path(os.environ.get("SYSTEMROOT") or r"C:\Windows") / "System32" / "msvcp140.dll").is_file()


def install(note: Callable[[str], None] = print) -> None:
    """Download it, check who made it, and run its setup."""
    from .services import _fetch
    note(f"Getting the {TITLE}. {LICENCE}")
    folder = Path(tempfile.mkdtemp(prefix="embeddyn-runtime-"))
    try:
        setup = folder / "vc_redist.x64.exe"
        try:
            _fetch(URL, setup, note)
        except OSError as error:
            raise RuntimeProblem(f"{TITLE}: the download failed ({error}). Or {BY_HAND}") from error
        note("Its setup starts now. Answer yes when Windows asks")
        try:
            code = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT], timeout=1200,
                                  env={**os.environ, "EMBEDDYN_RUNTIME_SETUP": str(setup)}, stdin=subprocess.DEVNULL).returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeProblem(f"{TITLE}: its setup did not finish ({error}). Or {BY_HAND}") from error
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if code == 9001:
        raise RuntimeProblem(f"{TITLE}: the downloaded file is not signed by Microsoft, so it was not started")
    if code == CANCELLED:
        raise RuntimeProblem(f"{TITLE}: it was not allowed. Install these modules again and answer yes, or {BY_HAND}")
    if code not in DONE:
        raise RuntimeProblem(f"{TITLE}: its setup ended with code {code}. Try again, or {BY_HAND}")
    note(DONE[code] or f"The {TITLE} is installed")
