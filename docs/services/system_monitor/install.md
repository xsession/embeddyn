# Install

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/install.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/install.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/install.md). To change it, change it there.


Installers are on the [releases page](https://github.com/xsession/system_monitor/releases). `SHA256SUMS` lists their checksums.

=== "Windows"

    Run `system-monitor-<version>-windows-x64-setup.exe`. It installs for your user account and needs no administrator rights.

    The installer is not signed, so SmartScreen may warn about it. Choose **More info**, then **Run anyway**, if the checksum matches.

    To see motherboard and CPU temperatures, also set up [LibreHardwareMonitor](sensors.md#windows).

=== "Linux"

    Debian, Ubuntu and relatives:

    ```sh
    sudo apt install ./system-monitor_<version>_amd64.deb
    ```

    Fedora, openSUSE and relatives:

    ```sh
    sudo dnf install ./system-monitor-<version>.x86_64.rpm
    ```

    Anywhere else, unpack the `.tar.gz` and run `./system-monitor`.

=== "macOS"

    Unpack the `.tar.gz` for your processor and run `./system-monitor`. The program is not notarized. If macOS blocks it, allow it in **System Settings > Privacy & Security**.

=== "Android"

    Open `system-monitor-<version>-android.apk` on the phone and allow your browser or file manager to install apps. Android 10 or newer is needed. See [Android app](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/android.md).

## First start

Start **System Monitor** from the menu, or run:

```sh
system-monitor
```

Your browser opens the dashboard. Close the terminal window, or press Ctrl+C in it, to stop. The [tutorial](tutorial-first-look.md) shows you around.

## Build it yourself

You need [Rust](https://rustup.rs) 1.94.1 or newer and a C compiler. Without the compiler, add `--no-default-features --features gpu-stress`, which leaves out [Claude](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/assistant.md#claude).

```sh
git clone https://github.com/xsession/system_monitor
cd system_monitor
cargo install --path .
```

To leave out both Claude and the GPU tests, which bring most of the dependencies, add `--no-default-features`.

## In its own window

From a copy of the source code, a starter script opens the dashboard as a desktop window instead of a browser tab. It uses [Electron](https://www.electronjs.org/).

=== "Windows"

    ```bat
    starter-electron.bat
    ```

=== "Linux and macOS"

    ```sh
    ./starter-electron.sh
    ```

You need [Node.js](https://nodejs.org) 22.12 or newer. The first start builds System Monitor and downloads Electron (about 120 MB), so it takes some minutes. `--check` does only this preparation.

- If a monitor is already running, the window shows that one, and it goes on when you close the window.
- Otherwise the script starts one, and closing the window stops it, together with a running test.
- Without Rust, the script uses an installed `system-monitor`. To use another one, set `SYSTEM_MONITOR_PROGRAM` to its path.

## Start with the PC

```sh
system-monitor autostart on
```

The monitor then starts in the background when you sign in, without opening the browser. It keeps recording the [history](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md#history) and sending [alerts](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md). It runs with your own rights, so readings that need an administrator stay hidden. `system-monitor autostart off` undoes it.

On a Linux server, where nobody signs in, create `/etc/systemd/system/system-monitor.service` instead. It runs as root and can read everything:

```ini
[Unit]
Description=System Monitor

[Service]
ExecStart=/usr/bin/system-monitor serve --no-open
Restart=on-failure
Environment=HOME=/root

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl enable --now system-monitor
```

## Use it like an app

Open the dashboard in Chrome or Edge and choose **Install** in the address bar, or in Safari on a Mac **File > Add to Dock**. It then has its own window and icon. The monitor itself must be running.
