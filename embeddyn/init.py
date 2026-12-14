# Copyright (c) 2022-2024 Antmicro <www.antmicro.com>
# SPDX-License-Identifier: Apache-2.0

import logging
import os
import subprocess
import sys
import typer
import yaml

if sys.version_info >= (3, 11):
    from enum import StrEnum
else:
    from enum import Enum
    class StrEnum(str, Enum):
        pass
from pathlib import Path
from dataclasses import replace
from typing import Optional, Annotated
from subprocess import CalledProcessError

from embeddyn import env
from embeddyn.mechatronics.devboards import renode_executable
from embeddyn.utils import git_command, git_commit_sha
from embeddyn.dependency_manager import (
    DEFAULT_LOCK,
    DEFAULT_MANIFEST,
    DependencyError,
    load_lock,
    load_manifest,
    projects_from_manifest,
    save_lock,
    sync_projects,
)


def search_for_zephyr_base(workspace):
    # When zephyr is initialized in workspace, use it.
    workspace_zephyr = workspace / "zephyr"
    if workspace_zephyr.exists():
        return workspace_zephyr.resolve()

    if "ZEPHYR_BASE" in os.environ:
        logging.warning(
            f"Detected existing Zephyr workspace because ZEPHYR_BASE is set to {os.environ['ZEPHYR_BASE']}.\n"
            "If you don't want to use it unset ZEPHYR_BASE variable."
        )
        return Path(os.environ["ZEPHYR_BASE"])

    # Search for '.west' directory in all directories above.
    d = workspace
    while d != d.parent:
        if d.exists() and ".west" in os.listdir(d):
            logging.warning(
                f"Detected existing Zephyr workspace because {d}/.west directory exists.\n"
            )
            return d / "zephyr"
        d = d.parent
    return None


def _managed_resources_context(workspace):
    """Return manifest/lock context for resources when running from a source tree.

    Wheels do not necessarily contain the repository-level bootstrap manifest, so
    installed-package use retains the legacy clone fallback. In a source checkout
    (the normal developer workflow) the frozen dependency lock is authoritative.
    """
    root = Path(__file__).resolve().parents[1]
    manifest_path = root / DEFAULT_MANIFEST
    if not manifest_path.exists():
        return None
    data = load_manifest(manifest_path)
    projects = projects_from_manifest(data, root=root, names=["embeddyn-resources"])
    if not projects:
        return None
    project = replace(projects[0], path=(Path(workspace) / "embeddyn-resources").resolve())
    lock_path = root / DEFAULT_LOCK
    return root, project, lock_path, load_lock(lock_path)


def _sync_managed_resources(workspace, *, update=False):
    context = _managed_resources_context(workspace)
    if context is None:
        return False
    root, project, lock_path, lock_data = context
    try:
        lock_data, _ = sync_projects(
            [project],
            root=root,
            lock_data=lock_data,
            use_lock=True,
            update=update,
            force=False,
            allow_bundled=True,
        )
        save_lock(lock_data, lock_path)
    except DependencyError as error:
        logging.error("Embeddyn resources dependency sync failed: %s", error)
        sys.exit(1)
    return True


def get_embeddyn_resources(workspace):
    if _sync_managed_resources(workspace, update=False):
        return

    url = "https://github.com/antmicro/visual-system-designer-resources.git"
    dest = workspace / "embeddyn-resources"

    if dest.exists():
        logging.info("embeddyn-resources repo exists")
        return

    logging.info(f"Cloning {url}")
    git_command(["clone", "-q", url, dest], error_msg="Cloning Embeddyn resources failed")


def check_for_modified_files(repo):
    git_command(["diff-files", "--quiet"], repo=repo, error_msg=f"Some files in {repo} are modified. Please stash the changes before updating the repo.")

def update_embeddyn_resources(workspace):
    # In a source checkout, explicit update advances the manifest revision and
    # rewrites embeddyn.lock.json. Normal init/sync never follows a moving branch.
    if _sync_managed_resources(workspace, update=True):
        return

    resources_repo = workspace / "embeddyn-resources"
    if not resources_repo.exists():
        get_embeddyn_resources(workspace)
        return

    logging.info("Trying to update embeddyn-resources repo. ")
    check_for_modified_files(resources_repo)
    git_command(["checkout", "main"], repo=resources_repo, error_msg="Failed to update embeddyn-resources repository")
    git_command(["pull", "origin", "main"], repo=resources_repo, error_msg="Failed to update embeddyn-resources repository")


def install_zephyr_requirements(zephyr_base):
    zephyr_requirements = str(zephyr_base / "scripts/requirements.txt")
    logging.info(f"Installing Zephyr requirements from: {zephyr_requirements}")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "-q", "install", "-r", zephyr_requirements])
    except CalledProcessError as e:
        logging.error(f"Installing Zephyr Python requirements failed. (exitcode: {e.returncode})")
        sys.exit(e.returncode)


def init_zephyr(workspace):
    with open(workspace / "embeddyn-resources/zephyr-data/zephyr.version") as f:
        zephyr_version = f.read().strip()

    logging.info(f"Initializing Zephyr workspace in {workspace}")

    try:
        _init_zephyr_checkout(Path(workspace), zephyr_version)
    except CalledProcessError as e:
        logging.error(f"Zephyr initialization failed. (exitcode: {e.returncode})")
        sys.exit(e.returncode)

    return workspace / "zephyr"


def _init_zephyr_checkout(workspace: Path, version: str) -> None:
    """A shallow Zephyr checkout at ``version`` plus its west workspace (any OS; was init_zephyr.sh)."""
    zephyr_dir = workspace / "zephyr"
    if not zephyr_dir.is_dir():
        zephyr_dir.mkdir(parents=True)
        subprocess.check_call(["git", "-C", str(zephyr_dir), "init", "-q"])
        subprocess.check_call(["git", "-C", str(zephyr_dir), "remote", "add", "origin",
                               "https://github.com/zephyrproject-rtos/zephyr"])
    current = subprocess.run(["git", "-C", str(zephyr_dir), "rev-parse", "HEAD"], capture_output=True, text=True)
    if current.returncode != 0 or current.stdout.strip() != version:
        subprocess.check_call(["git", "-C", str(zephyr_dir), "fetch", "-q", "--depth", "1", "origin", version])
        subprocess.check_call(["git", "-C", str(zephyr_dir), "checkout", "-q", "FETCH_HEAD"])
    if not (workspace / ".west").is_dir():
        subprocess.check_call(["west", "init", "-l", "zephyr"], cwd=workspace)
    subprocess.check_call(["west", "update"], cwd=workspace)      # the Zephyr revision may have changed
    subprocess.check_call(["west", "zephyr-export"], cwd=workspace)


def update_zephyr(zephyr_dir, zephyr_version):
    current_zephyr_version = git_command(["rev-parse", "HEAD"], repo=zephyr_dir, output=True)

    if current_zephyr_version == zephyr_version:
        return

    logging.info(f"Updating Zephyr to {zephyr_version}")
    check_for_modified_files(zephyr_dir)
    git_command(["fetch", "--depth=1", "origin", zephyr_version], repo=zephyr_dir, error_msg="Failed to update Zephyr repository")
    git_command(["checkout", "FETCH_HEAD"], repo=zephyr_dir, error_msg="Failed to update Zephyr repository")

    logging.info("Updating west workspace")
    try:
        subprocess.check_call(["west", "update"], cwd=zephyr_dir)
    except CalledProcessError as e:
        logging.error(f"Failed to update west workspace. (exitcode: {e.returncode})")
        sys.exit(e.returncode)


def zephyr_sdk_asset(sdk_version: str, system: Optional[str] = None, machine: Optional[str] = None) -> str:
    """The minimal Zephyr SDK archive for this host, as named on the sdk-ng releases page."""
    import platform
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    arch = "aarch64" if machine in {"arm64", "aarch64"} else "x86_64"
    if system == "windows":
        return f"zephyr-sdk-{sdk_version}_windows-x86_64_minimal.7z"
    host = "macos" if system == "darwin" else "linux"
    return f"zephyr-sdk-{sdk_version}_{host}-{arch}_minimal.tar.xz"


def _install_zephyr_sdk(sdk_version: str, install_dir: Path) -> None:
    """Download, unpack and set up the Zephyr SDK (any OS; was get_zephyr_sdk.sh)."""
    import shutil
    import tempfile
    import urllib.request
    asset = zephyr_sdk_asset(sdk_version)
    url = f"https://github.com/zephyrproject-rtos/sdk-ng/releases/download/v{sdk_version}/{asset}"
    install_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="zephyr-sdk-") as tmp:
        archive = Path(tmp) / asset
        with urllib.request.urlopen(url) as response, open(archive, "wb") as out:
            shutil.copyfileobj(response, out)
        unpacked = Path(tmp) / "unpacked"
        unpacked.mkdir()
        # tar unpacks .tar.xz everywhere and .7z with the bsdtar that Windows 10+ ships
        subprocess.check_call(["tar", "-xf", str(archive), "-C", str(unpacked)])
        top = [p for p in unpacked.iterdir()]
        source = top[0] if len(top) == 1 and top[0].is_dir() else unpacked
        for item in source.iterdir():
            shutil.move(str(item), str(install_dir / item.name))
    if os.name == "nt":
        subprocess.check_call(["cmd", "/c", "setup.cmd", "/t", "all", "/h", "/c"], cwd=install_dir)
    else:
        subprocess.check_call(["./setup.sh", "-t", "all", "-h", "-c"], cwd=install_dir)


def get_zephyr_sdk(sdk_version):
    home = Path.home()
    sdk_install_dir = Path(os.environ.get("ZEPHYR_SDK_INSTALL_DIR", home / f"zephyr-sdk-{sdk_version}"))

    def read_sdk_version(dir):
        return (dir / "sdk_version").read_text().strip()

    # If we have correct SDK version we don't need to install it again
    if sdk_install_dir.exists() and (sdk_install_dir / "sdk_version").is_file() and sdk_version == read_sdk_version(sdk_install_dir):
        logging.info(f"Found Zephyr SDK v{sdk_version} in {sdk_install_dir}")
        return sdk_install_dir

    # Change install directory to install expected SDK version
    if sdk_install_dir.exists():
        sdk_install_dir = sdk_install_dir.parent / f"zephyr-sdk-{sdk_version}"

    logging.info(f"Installing Zephyr SDK v{sdk_version} in {sdk_install_dir}")
    os.makedirs(sdk_install_dir, exist_ok=True)

    try:
        _install_zephyr_sdk(str(sdk_version), sdk_install_dir)
    except CalledProcessError as e:
        logging.error(f"Installing Zephyr SDK failed. (exitcode: {e.returncode})")
        sys.exit(e.returncode)
    return sdk_install_dir


def build_pipeline_manager(workspace):
    pipeline_manager_build_cmd = (
        "pipeline_manager", "build", "server-app",
        "--editor-title", "Embeddyn",
        "--workspace-directory", workspace / ".pipeline_manager/workspace",
        "--output-directory", workspace / ".pipeline_manager/frontend",
        "--assets-directory", workspace / "embeddyn-resources/assets",
        "--favicon-path", workspace / "embeddyn-resources/assets/embeddyn.svg",
    )
    try:
        subprocess.check_call(pipeline_manager_build_cmd)
    except CalledProcessError as e:
        logging.error(f"Pipeline manager frontend build failed. (exitcode: {e.returncode})")
        sys.exit(e.returncode)


def renode_portable_assets(version: str, system: Optional[str] = None,
                           machine: Optional[str] = None) -> list[tuple[str, str]]:
    """Candidate (filename, kind) portable archives on builds.renode.io for this host.

    kind is "tar.gz", "zip" or "dmg". The pinned version predates the Windows and
    macOS portables, so those fall back to the moving ``renode-latest`` alias; on
    Linux the self-contained ``-dotnet`` package is tried before the plain one."""
    import platform
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    if system == "windows":
        return [(f"renode-{version}.windows-portable.zip", "zip"),
                ("renode-latest.windows-portable.zip", "zip")]
    if system == "darwin":
        if machine in {"arm64", "aarch64"}:
            return [(f"renode-{version}.osx-arm64-portable.dmg", "dmg"),
                    ("renode-latest.osx-arm64-portable.dmg", "dmg")]
        return []
    arch = "-arm64" if machine in {"arm64", "aarch64"} else ""
    base = f"renode-{version}.linux{arch}-portable"
    return [(f"{base}-dotnet.tar.gz", "tar.gz"), (f"{base}.tar.gz", "tar.gz")]


def _system_renode() -> Optional[Path]:
    """A Renode already usable on this machine: env vars, PATH, the official
    installers, or the embeddyn fork build in externals/renode."""
    found = renode_executable()
    return Path(found) if found else None


def _extract_renode_archive(archive: Path, kind: str, portable_dir: Path) -> Path:
    """Unpack a portable archive into ``portable_dir`` and return the executable."""
    if kind == "zip":
        import zipfile
        portable_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(portable_dir)
    elif kind == "dmg":
        # macOS: mount read-only, copy the .app out, unmount again
        import shutil
        import tempfile
        mount = Path(tempfile.mkdtemp(prefix="renode-dmg-")) / "mnt"
        mount.mkdir(parents=True)
        try:
            subprocess.check_call(["hdiutil", "attach", "-nobrowse", "-readonly",
                                   "-mountpoint", str(mount), str(archive)])
            apps = [p for p in mount.iterdir() if p.suffix == ".app" and p.is_dir()]
            if not apps:
                raise RuntimeError("the Renode disk image has no .app inside")
            shutil.copytree(apps[0], portable_dir / apps[0].name)
        finally:
            subprocess.run(["hdiutil", "detach", str(mount), "-quiet"],
                           capture_output=True)
            shutil.rmtree(mount.parent, ignore_errors=True)
    else:
        portable_dir.mkdir(parents=True, exist_ok=True)
        subprocess.check_call(["tar", "xzf", str(archive), "--strip-components=1",
                               "-C", str(portable_dir)])
    for candidate in sorted(portable_dir.rglob("*"), key=lambda p: len(p.parts)):
        if candidate.is_file() and candidate.name.lower() in {"renode", "renode.exe"}:
            return candidate
    raise RuntimeError("Renode archive has no renode executable inside")


def get_renode_portable(workspace):
    # NOTE: When updating the Renode version here, check if dts2repl shouldn't be updated as well.
    #       dts2repl version is recorded in pyproject.toml.
    import platform
    renode_version = "1.15.0+20240414gitf47548cef"

    portable_dir = workspace / "renode-portable"
    exe_name = "renode.exe" if os.name == "nt" else "renode"
    renode_portable = portable_dir / exe_name
    if renode_portable.exists():
        return renode_portable

    system = platform.system().lower()
    if system != "linux":
        # The pinned portable was only ever published for Linux; on other hosts an
        # installed Renode (the embeddyn fork build counts) is the better choice.
        found = _system_renode()
        if found is not None:
            logging.info(f"Using Renode at {found}")
            return found

    assets = renode_portable_assets(renode_version)
    if not assets:
        logging.error("No Renode portable exists for this host; install Renode and set RENODE_BIN.")
        sys.exit(1)

    portable_dir.mkdir(parents=True, exist_ok=True)
    last_error: Optional[Exception] = None
    for filename, kind in assets:
        url = f"https://builds.renode.io/{filename}"
        logging.info(f"Downloading {url} and extracting into {portable_dir}")
        archive = portable_dir / f".renode-download-{os.getpid()}{Path(filename).suffix}"
        try:
            try:
                subprocess.check_call([
                    "curl", "--fail", "--silent", "--show-error", "--location",
                    url, "--output", str(archive),
                ])
            except CalledProcessError as e:
                last_error = e
                continue                        # this host's portable is not published for this version
            renode_portable = _extract_renode_archive(archive, kind, portable_dir)
            return renode_portable
        finally:
            archive.unlink(missing_ok=True)
    logging.error(f"Renode portable wasn't downloaded. ({last_error})")
    sys.exit(1)


def init(dir: Annotated[Path, typer.Argument()] = ".",
         zephyr_base: Optional[Path] = None,
         zephyr_sdk: str = "0.16.3"):
    """
    Initialize Embeddyn workspace.
    """
    if "EMBEDDYN_WORKSPACE" in os.environ or "VSD_WORKSPACE" in os.environ:
        env_ws = Path(os.environ.get("EMBEDDYN_WORKSPACE") or os.environ.get("VSD_WORKSPACE")).resolve()
        if env_ws != dir.resolve():
            logging.error(
                f"The Embeddyn workspace is already initialized in {env_ws}.\n"
                "If you want to initialize new workspace please unset EMBEDDYN_WORKSPACE variable."
            )
            sys.exit(1)

    workspace = dir.resolve()
    zephyr_base = zephyr_base or search_for_zephyr_base(workspace)

    print(f"Init Embeddyn workspace in {workspace}")
    os.makedirs(workspace, exist_ok=True)

    get_embeddyn_resources(workspace)

    # Initialize Zephyr if it wasn't detected
    if not zephyr_base:
        zephyr_base = init_zephyr(workspace)
    else:
        logging.warning(
            f"Detected Zephyr workspace in {zephyr_base.parent}.\n"
            "If you want to specify different location please provide path to initialized Zephyr "
            "workspace using `--zephyr-base` option."
        )

    install_zephyr_requirements(zephyr_base)
    build_pipeline_manager(workspace)

    zephyr_sdk_install_dir = get_zephyr_sdk(zephyr_sdk)
    renode_portable_path = get_renode_portable(workspace)

    # Save paths that will be used later by embeddyn app
    vars = {}
    vars["PYRENODE_BIN"] = str(renode_portable_path.resolve())
    vars["PYRENODE_RUNTIME"] = "coreclr"
    vars["ZEPHYR_SDK_INSTALL_DIR"] = str(zephyr_sdk_install_dir.resolve())
    vars["ZEPHYR_BASE"] = str(zephyr_base.resolve())
    with open(workspace / "embeddyn-env.yml", "w") as f:
        yaml.dump(vars, f)

    os.environ["EMBEDDYN_WORKSPACE"] = str(workspace)
    embeddyn_workspace_info()

    if workspace != Path.cwd():
        logging.warning(
            "Embeddyn workspace initialized in directory which is not cwd.\n"
            "To make sure that proper directory will be used as Embeddyn workspace please export following variable:\n"
            f"\texport EMBEDDYN_WORKSPACE={workspace}"
        )


@env.setup_env
def embeddyn_workspace_info():
    """
    Display info about initialized components of Embeddyn workspace.
    """
    workspace = Path(env.get_workspace())
    print(f"Workspace: {workspace}")
    print("-----------------------")

    max_len = max(len(x) for x in env.get_env().keys())
    for k,v in env.get_env().items():
        print(f"{k:<{max_len}}: {v}")

    print("-----------------------")
    print(f"       Zephyr commit: {git_commit_sha(env.get_var('ZEPHYR_BASE'))}")
    print(f"Embeddyn resources commit: {git_commit_sha(workspace / 'embeddyn-resources')}")

    try:
        renode_version = subprocess.check_output([env.get_var("PYRENODE_BIN"), "--version"])
    except CalledProcessError as e:
        logging.error(f"Failed to get Renode version (exitcode: {e.returncode})")
        sys.exit(e.returncode)
    except Exception as e:
        logging.error(f"Failed to run `renode --version` command: {e}")
        sys.exit(1)

    print("-----------------------")
    print(renode_version.decode().strip())


class UpdateChoices(StrEnum):
    ALL = "all"
    ZEPHYR = "zephyr"
    RESOURCES = "resources"


@env.setup_env
def embeddyn_update_workspace(component: Annotated[UpdateChoices, typer.Argument()] = UpdateChoices.ALL,
                         zephyr_base: Optional[Path] = None,
                         zephyr_sdk: str = "0.16.3"):
    workspace = Path(env.get_workspace())

    if component in [UpdateChoices.ALL, UpdateChoices.RESOURCES]:
        update_embeddyn_resources(workspace)

    if component in [UpdateChoices.ALL, UpdateChoices.ZEPHYR]:
        zephyr_version = (workspace / "embeddyn-resources/zephyr-data/zephyr.version").read_text().strip()
        zephyr_dir = Path(env.get_var("ZEPHYR_BASE"))
        update_zephyr(zephyr_dir, zephyr_version)


# Backward-compatible API aliases for pre-Embeddyn integrations.
vsd_workspace_info = embeddyn_workspace_info
vsd_update_workspace = embeddyn_update_workspace

get_vsd_resources = get_embeddyn_resources
update_vsd_resources = update_embeddyn_resources
