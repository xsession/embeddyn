# Embeddyn Lab VS Code Extension

Open embeddyn Lab inside VS Code and load `.yaml` / `.yml` Lab projects directly from the filesystem.

## Features

- starts a local embeddyn Lab backend from VS Code
- embeds the Lab in an editor webview
- **Embeddyn: Open Lab Project…** opens a file picker for any project on disk
- YAML files have an explorer context-menu entry for opening them in the Lab
- restart, stop, output, and external-browser commands for backend lifecycle control

## Requirements

Python 3.10+ with this repository's `studio` dependencies installed. In a source checkout, run:

```powershell
.\bootstrap.cmd
```

or use another Python environment and set `embeddyn.pythonPath` / `EMBEDDYN_PYTHON`.

## Commands

- `Embeddyn: Open Lab`
- `Embeddyn: Open Lab Project…`
- `Embeddyn: Restart Lab Backend`
- `Embeddyn: Stop Lab Backend`
- `Embeddyn: Open Lab in Browser`
- `Embeddyn: Show Lab Output`

## Build

```bash
bash build-vscode-extension.sh     # Windows: .\build-vscode-extension.bat
```

from the repository root. The package is written to `packaging/vscode/dist/embeddyn-vscode.vsix`.
