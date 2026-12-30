# Install guide

From the download to the first run, step by step. If you only want the commands, see [Installation](installation.md).

## Which way is yours

| You have | You want | Take |
|---|---|---|
| Windows 10 or 11 | to use embeddyn | [the Windows setup program](#windows-the-setup-program) |
| Windows without the right to install, or a USB stick | to use it without installing | the Windows `.zip`: unpack it and start `embeddyn.exe` |
| Linux (glibc 2.35 or newer, such as Arch, or Ubuntu 22.04) | to use embeddyn | [the Linux archive](#linux-the-archive) |
| macOS | anything | [the source](#from-the-source-linux-macos-windows) |
| any of them | to change embeddyn itself, or use FMI and clusters | [the source](#from-the-source-linux-macos-windows) |

The files are on the [releases page](https://github.com/xsession/embeddyn/releases). None of these ways needs an
administrator, with one exception: *Moving mechanisms* on Windows, installed from the source.

**Room on the disk.** The program alone takes about 0.6 GB on Windows and 1.2 GB on Linux. The tools come on top. The large ones are the FPGA build
tools (about 1.5 GB), the Arm compiler, 3-D CAD and the test bench. With everything, plan for 8 GB. If you are not
sure, take the recommended modules: you can add the others at any time.

## Windows: the setup program

1. **Start** `embeddyn-<version>-windows-x64-setup.exe`. Windows may say that it does not know the program, because the
   file carries no paid signature. Compare its SHA-256 with the one in the release's `SHA256SUMS` before you go on:

    ```powershell
    Get-FileHash .\embeddyn-<version>-windows-x64-setup.exe
    ```

2. **Accept the licence** and choose the folder. The usual one is in your own user folder and needs no administrator.

3. **Choose the modules.** Take a set from the list at the top, or tick single ones. *Recommended modules* is right for
   most people; *Everything* also takes the FPGA tools, 3-D CAD and the test bench.

    ![The Select Components page of the setup program](../images/install-windows-components.png)

4. **Install.** After the program is copied, a console window downloads the tools of your modules and shows how far it
   is. Leave it open: with everything it runs for a quarter of an hour, because Windows checks each of the many files. If a tool cannot be downloaded, the others are still installed, and the window says which one is
   missing.

5. **Open the Lab** on the last page, or later from the Start menu: **Embeddyn Lab**. The Lab has a window of its own;
   closing it ends the Lab. **Embeddyn Lab in the browser** shows the same Lab in your browser instead, beside a console
   window that you leave open as long as you use it.

    ![The Lab in Windows after the installation](../images/install-windows-lab.png)

You need neither Python nor Microsoft's Visual C++ runtime: the program carries what it needs.

### Without the internet

Put the tools' archives and `SHA256SUMS` of the same release into a folder named `services` beside the setup program:

```text
embeddyn-<version>-windows-x64-setup.exe
services\
    SHA256SUMS
    embeddyn-service-renode-<version>-windows-x86_64.zip
    …
```

The setup program then takes them from there and downloads nothing.

### Without questions

```powershell
.\embeddyn-<version>-windows-x64-setup.exe /VERYSILENT /TYPE=full
```

`/TYPE` takes `full` (recommended), `everything` or `compact` (only the Lab). It waits for no key: `embeddyn modules list` says
afterwards whether a tool is missing.

## Linux: the archive

```bash
tar xzf embeddyn-<version>-linux-x86_64.tar.gz
cd embeddyn-<version>-linux-x86_64
./install.sh                      # asks which modules you want
./install.sh --modules firmware   # or without asking
```

It goes to `~/.local/opt/embeddyn`. **Embeddyn Lab** in the menu opens the Lab in a window of its own; the command `embeddyn`
in `~/.local/bin` opens it in the browser.

A few things come from your distribution. Most desktops have those of the window already:

| | Arch, Manjaro, EndeavourOS | Debian, Ubuntu, Mint | Fedora |
|---|---|---|---|
| Analog circuits | `sudo pacman -S --needed ngspice` | `sudo apt install libngspice0` | `sudo dnf install libngspice` |
| The window | `sudo pacman -S --needed gtk3 nss alsa-lib libxss libxtst mesa at-spi2-core` | `sudo apt install libgtk-3-0 libnss3 libasound2 libxss1 libxtst6 libgbm1` | `sudo dnf install gtk3 nss alsa-lib libXScrnSaver libXtst mesa-libgbm` |
| The `.AppImage` | `sudo pacman -S --needed fuse2` | `sudo apt install libfuse2` | `sudo dnf install fuse-libs` |

If something is missing, the installer and the window say which command to type on your system, and the Lab opens in the
browser until then.

## From the source: Linux, macOS, Windows

You need Git and Python 3.10 or newer (3.11 or newer for *Moving mechanisms*). On Arch: `sudo pacman -S --needed git python`.

```bash
git clone https://github.com/xsession/embeddyn.git
cd embeddyn
./install.sh                      # Windows: double-click install.cmd; macOS: Install embeddyn.command
```

A page opens in your browser. Tick what you want to do and press **Install**. [Choose what you
install](modules.md) explains the modules, the terminal version and how to change the choice later.

## Check that it works

1. Open **Embeddyn Lab**. The left bar shows a tab for each module you took.
2. Press the grid button at the foot of the bar, then **Modules…**. Each module says **ready**, or what it still needs.
3. Open an example and press **Run**. [Your first simulation](first-simulation.md) takes you through one.

In a terminal, `embeddyn modules list` shows the same list as step 2.

## Update

Install the new version over the old one, in the same way. Your projects, parts and settings stay, because they are not in
the program's folder. The setup program also renews the tools of the modules you tick. From the source: `git pull`, then
the installer again.

## Remove

| Installed with | Remove with |
|---|---|
| the Windows setup program | Settings ▸ Apps ▸ Embeddyn, or right-click **Embeddyn Lab** in the Start menu ▸ **Uninstall** |
| the Linux archive | `~/.local/opt/embeddyn/install.sh --uninstall` |
| the source | `./install.sh --remove` (Windows: `install.cmd --remove`) |

Close the Lab first. The downloaded tools go too, except with the source installation. Your projects and settings stay in the data folder: `~/.local/share/embeddyn` on Linux,
`%LOCALAPPDATA%\CodeLayer\embeddyn` on Windows. Delete that folder too if you want nothing to remain.

## When something goes wrong

| What you see | What to do |
|---|---|
| *release … has no ready-made copy to download*, or *not there for this system in this release* | That tool is not in this release. The rest works; try again after the next release. |
| *CERTIFICATE_VERIFY_FAILED* on a new Windows | Versions up to 0.0.5 did not have all certificates there. Take a newer version, or open github.com once in Edge and try again. |
| The Lab's window stops answering on Windows | Versions up to 0.0.5 could hang when a workspace loaded a large library. Take a newer version. |
| Buttons or colours are missing in the Lab | Versions up to 0.0.5 lost files on a busy Windows. Press F5, and take a newer version. |
| A module says that it **needs** something | **Modules…** in the Lab, tick it again and press **Install**. |
| *MuJoCo is installed but does not start here* | Source installs on Windows only: Microsoft's runtime is missing. Run the installer again and answer yes, or `winget install Microsoft.VCRedist.2015+.x64`. |
| **Embeddyn Lab in the browser** opens no page | Open the address that the console window shows, usually `http://127.0.0.1:8710`. |
| The program cannot be removed or updated | A Lab is still running. Close its window. |
| Not enough room | **Modules…** ▸ **Remove the downloaded tools of the others**, or install fewer modules. |
