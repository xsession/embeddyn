# Deployment

## Native development

```bash
pip install -r packaging/requirements-studio.txt pytest httpx pytest-asyncio
pip install --no-deps -e .
pytest -q tests/local
embeddyn studio run
```

## Start Local Studio from a checkout

After installing the Studio dependencies above or running the Studio bootstrap
profile, run `sh ./start.sh` on Linux or macOS, or `.\start.bat` on Windows. The
launcher uses the checkout's `.venv` if present and opens Local Studio in your
browser. Set `EMBEDDYN_PYTHON` to use a specific Python executable.

The launchers forward Studio options, for example
`sh ./start.sh --port 9020 --no-open-browser` or `.\start.bat --workspace "C:\Projects"`.

## Docker

```bash
docker compose build
docker compose up -d
```

Persistent paths:

- `./local-data` -> `/data`
- `./workspace` -> `/workspace`
- `./toolchains` -> `/toolchains` (read-only)

The default host binding is `127.0.0.1:9010`. Renode is mounted as a local toolchain instead of downloaded at container startup. This keeps runtime deployment deterministic and permits a custom Renode build.

## Desktop executable

```bash
pip install -r packaging/requirements-studio.txt pyinstaller
pip install --no-deps -e .
python packaging/build_desktop.py --clean
```

PyInstaller must run on each target operating system and architecture. The
executable contains the static UI and component catalog. External emulators and
debuggers are discovered from the host PATH or variables such as `RENODE_BIN`
and `OPENOCD_BIN`.

## Electron desktop app

Use Node.js 24 and Python with the Studio dependencies installed. The app
uses the launcher's Python selection, including an activated virtual environment.
Install the pinned desktop dependencies and open the app from the repository root.

```bash
npm --prefix packaging/electron ci
npm --prefix packaging/electron start
```

For distribution, run the following on each target operating system with
matching Python and Node.js architectures:

```bash
python -m pip install -r packaging/requirements-studio.txt pyinstaller
python packaging/build_desktop.py --clean --onedir --name embeddyn-studio-backend
npm --prefix packaging/electron ci
npm --prefix packaging/electron run dist
```

The build writes a Windows NSIS installer, macOS DMG, or Linux AppImage for the
current platform under `dist/electron/`. The app bundles the Studio backend and
its Python runtime. It starts a private loopback server and shuts it down when
you close the window. It uses the same Studio data directory as the browser
launcher. The installed app defaults to the user's home directory as its
workspace. Set `EMBEDDYN_WORKSPACE` to use a different workspace.

### GitHub Actions

The [Electron installers workflow](../.github/workflows/electron-installers.yml)
builds the Windows x64 NSIS installer, macOS DMGs for Intel and Apple Silicon,
and the Linux x64 AppImage. Push a version tag such as `v1.2.3` or
`studio-v1.2.3` on a commit containing the workflow to build all four installers
with that version. After all four builds pass, the workflow verifies the
uploaded installers and publishes them as direct downloads on the GitHub
release for the tag. A suffix such as `-rc.1` publishes a prerelease.

Pushes to `codex/electron-installers`, relevant pull requests, and manual runs
produce downloadable **Artifacts** on the workflow run. Manual runs are
available from the **Actions** tab once the workflow is on the default branch.

## Multi-architecture container

The release workflow builds an OCI archive for Linux `amd64` and `arm64` using Buildx/QEMU. It does not publish automatically; registry credentials and an explicit push policy can be added by the repository owner.
