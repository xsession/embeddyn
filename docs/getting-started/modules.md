# Choose what you install

embeddyn is large, and few people need all of it. A **module** is one thing you want to do, for example *Emulate boards*,
*Wiring harness* or *Measure real boards*, with everything that it takes: the tabs of the Lab, the Python packages and the
outside tools. Only the modules you choose are downloaded, and the Lab shows only their tabs.

## Install from the source

| System | Start |
|---|---|
| Linux | `./install.sh` |
| macOS | double-click `Install embeddyn.command`, or `./install.sh` |
| Windows | double-click `install.cmd` |

It needs Python 3.10 or newer. A page opens in your browser, on this computer only. Tick modules, or press a set
such as **Firmware** or **Electronics**, then **Install**. The page shows what is downloaded and how much room is left,
and at the end it opens the Lab.

Without a browser:

```bash
./install.sh --terminal                      # choose in the terminal
./install.sh --modules firmware,harness      # no questions
./install.sh --list                          # the modules and sets
./install.sh --modules all --dry-run         # say what would be done, change nothing
./install.sh --remove                        # remove embeddyn; projects and settings stay
```

`install-linux.sh`, `install-macos.sh` and `install-windows.ps1` do the work and take the list too (`--modules LIST`,
on Windows `-Modules LIST`).

A new Windows lacks Microsoft's Visual C++ runtime, which **Moving mechanisms** needs. The finished programs of a release
carry it inside. When you install from the source, the installer downloads it from
Microsoft, checks Microsoft's signature and starts its setup. Windows asks for an administrator: answer yes. Installing it
accepts Microsoft's licence terms, as the list of modules says beside the module. It stays when you remove embeddyn, because
other programs use it too. If you answer no, the rest is installed, and you can install the module again later.

On Windows and Linux the installer also downloads Electron (120 to 150 MB), which gives the Lab a window of its own, and
checks it against Electron's published SHA-256. Without it, the menu entry opens the Lab in the browser.

`installer.py --remove` also stops a Lab that is still running, so save your projects first.

## Install from a release

- **Windows setup program**: the **Select components** page shows the modules.
- **Linux archive** (`.tar.gz`): `./install.sh` asks in the terminal; `./install.sh --modules LIST` does not ask.
- **Desktop app and AppImage**: the Lab asks once, when it is first opened.

A finished program has its Python packages inside, so it cannot add *Exchange models (FMI)*,
*One run on several computers*, *Large recordings* and *Read LoRaWAN*. Install from the source to have them. The releases
have no packages for macOS: install from the source there. Some tools for macOS come from Homebrew; the list says which.

## Change the choice later

In the Lab, press the grid button at the foot of the left bar (++ctrl+shift+k++), then **Modules…**. Modules that need
something are downloaded in the background; you can go on working. **Remove the downloaded tools of the others** frees
the room of what you no longer want. Your projects and the Python packages stay.

In a terminal:

```bash
embeddyn modules list                        # which are chosen, and what is missing
embeddyn modules choose                      # tick them in a list
embeddyn modules install harness rf          # add some
embeddyn modules install firmware --only     # exactly these, and remove the tools of the others
embeddyn modules remove bench
embeddyn modules reset                       # forget the choice: every module is in use
```

The choice is in `modules.json` in the data folder. As long as nobody chose, every module is in use.
