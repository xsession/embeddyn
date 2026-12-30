#!/usr/bin/env bash
# embeddyn installer for Linux.
#
#   ./install-linux.sh                    install this checkout for your user (no sudo): `embeddyn`, `embeddyn-lab`
#                                         and a menu entry that opens the Lab
#   ./install-linux.sh --modules LIST     the same with only these modules and their tools (firmware, harness,rf, ...; the
#                                         list: python3 installer.py --list; to choose in a page: ./install.sh)
#   ./install-linux.sh --desktop          build the desktop app (Electron) here and install it as a package
#   ./install-linux.sh --release [vX.Y.Z] download the desktop app from a GitHub release (latest if no tag)
#   ./install-linux.sh --file <package>   install a .deb, .rpm or .AppImage you already have
#   ./install-linux.sh --user             with --desktop/--release/--file: per-user AppImage, no sudo, any distro
#   ./install-linux.sh --service          also run the Lab as a systemd user service (installers/server/)
#   ./install-linux.sh --uninstall        remove what this script installed (projects and settings are kept)
#
# The checkout install keeps a virtual environment in ~/.local/share/embeddyn-app/venv with this checkout installed in
# editable mode (a `git pull` updates it; run the script again when dependencies change). The desktop packages:
# Debian/Ubuntu .deb through apt, Fedora/SUSE .rpm through dnf/zypper (both -> /opt/Embeddyn, asks for sudo once),
# anything else an AppImage in ~/.local/opt/embeddyn.
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd -P)"

REPO="xsession/embeddyn"
PKG_NAME="embeddyn-studio"   # package name inside the .deb/.rpm (packaging/electron/package.json "name")
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}"
app_home="$data_dir/embeddyn-app"   # not $data_dir/embeddyn: that is the Studio data folder
venv="$app_home/venv"
opt_dir="$HOME/.local/opt/embeddyn"
bin_dir="$HOME/.local/bin"

source="checkout"   # checkout | desktop | release | file
tag=""
file=""
mode="auto"         # auto | user
service=0
uninstall=0
modules=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --modules) modules="${2:?--modules needs a list}"; shift 2 ;;
    --modules=*) modules="${1#--modules=}"; shift ;;
    --desktop) source="desktop"; shift ;;
    --release) source="release"; if [ "${2:-}" ] && [ "${2#-}" = "$2" ]; then tag="$2"; shift; fi; shift ;;
    --file) source="file"; file="${2:?--file needs a path}"; shift 2 ;;
    --user) mode="user"; shift ;;
    --service) service=1; shift ;;
    --uninstall) uninstall=1; shift ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done

step() { printf '\n== %s ==\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
die() { echo "error: $*" >&2; exit 1; }
sudo_cmd() { if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi; }

if [ -n "$modules" ] && [ "$source" != checkout ]; then
  die "--modules is for installing this checkout. The desktop app asks for the modules when it is first opened"
fi

case "$(uname -m)" in
  x86_64|amd64) deb_arch=amd64; rpm_arch=x86_64; app_arch=x86_64 ;;
  aarch64|arm64) deb_arch=arm64; rpm_arch=aarch64; app_arch=arm64 ;;
  *) die "unsupported CPU: $(uname -m)" ;;
esac

. packaging/linux-packages.sh
if [ "$mode" = "user" ]; then kind="appimage"
elif have pacman && ! have apt-get; then kind="appimage"      # Arch and its relatives, also with dpkg or rpm tools on them
elif have apt-get && have dpkg; then kind="deb"
elif have dnf || have zypper; then kind="rpm"
else kind="appimage"
fi

write_desktop_entry() {    # name, exec, comment
  mkdir -p "$data_dir/applications" "$data_dir/icons/hicolor/512x512/apps" "$data_dir/icons/hicolor/scalable/apps"
  cp "$here/packaging/icons/512x512.png" "$data_dir/icons/hicolor/512x512/apps/embeddyn.png" 2>/dev/null || true
  cp "$here/packaging/icons/embeddyn.svg" "$data_dir/icons/hicolor/scalable/apps/embeddyn.svg" 2>/dev/null || true
  cat > "$data_dir/applications/$1.desktop" <<DESKTOP
[Desktop Entry]
Name=Embeddyn Lab
Comment=$3
Exec=$2
Icon=embeddyn
Terminal=false
Type=Application
Categories=Development;Electronics;Engineering;
StartupWMClass=embeddyn-desktop
DESKTOP
  have update-desktop-database && update-desktop-database -q "$data_dir/applications" 2>/dev/null || true
}

remove_checkout_install() {
  rm -f "$bin_dir/embeddyn" "$bin_dir/embeddyn-lab" "$data_dir/applications/embeddyn-lab.desktop"
  rm -rf "$app_home" "$data_dir/embeddyn/window"
}

remove_appimage_install() {
  rm -f "$bin_dir/embeddyn-desktop" "$data_dir/applications/embeddyn-desktop.desktop"
  rm -rf "$opt_dir"
}

if [ "$uninstall" -eq 1 ]; then
  step "Removing embeddyn"
  removed=0
  if [ -e "$app_home" ] || [ -e "$bin_dir/embeddyn-lab" ]; then remove_checkout_install; echo "removed the checkout install"; removed=1; fi
  if [ -e "$opt_dir" ]; then remove_appimage_install; echo "removed the per-user desktop app"; removed=1; fi
  if have dpkg && dpkg -s "$PKG_NAME" >/dev/null 2>&1; then sudo_cmd apt-get remove -y "$PKG_NAME"; removed=1
  elif have rpm && rpm -q "$PKG_NAME" >/dev/null 2>&1; then
    if have dnf; then sudo_cmd dnf remove -y "$PKG_NAME"; else sudo_cmd zypper --non-interactive remove "$PKG_NAME"; fi
    removed=1
  fi
  if [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/embeddyn-lab.service" ]; then
    sh "$here/installers/server/install-linux-service.sh" --uninstall; removed=1
  fi
  for icon in "$data_dir/icons/hicolor/512x512/apps/embeddyn.png" "$data_dir/icons/hicolor/scalable/apps/embeddyn.svg"; do rm -f "$icon"; done
  [ "$removed" -eq 1 ] || echo "embeddyn is not installed."
  echo "Projects, parts and data are kept: $data_dir/embeddyn (Studio), ${XDG_CONFIG_HOME:-$HOME/.config}/Embeddyn (desktop app)."
  exit 0
fi

# --- the checkout install -------------------------------------------------------------------------------------
if [ "$source" = "checkout" ]; then
  [ -f pyproject.toml ] && [ -d embeddyn/mechatronics/gui ] || die "run this from an embeddyn checkout, or use --release / --file"
  python=""
  for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
    if have "$candidate" && "$candidate" -c 'import sys, venv; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then python="$candidate"; break; fi
  done
  [ -n "$python" ] || die "Python 3.10+ with venv is required ($(how_to_get python))"
  extras="studio,pins,boards"
  if [ -n "$modules" ]; then
    extras="$("$python" -m embeddyn.modules "$modules")" || exit 2
  elif [ -d .git ] || [ -f .git ]; then
    [ -f externals/pin_configurator/run.py ] || git submodule update --init externals/pin_configurator || true
  fi
  step "Creating $venv ($("$python" --version))"
  mkdir -p "$app_home" "$bin_dir"
  [ -x "$venv/bin/python" ] || "$python" -m venv "$venv"
  "$venv/bin/python" -m pip install --upgrade pip >/dev/null
  step "Installing this checkout (${extras//,/ + })"
  # The build reads git metadata (setuptools-scm, which drops GIT_* variables): trust this checkout for that step even
  # when its folder belongs to another user, e.g. an external drive. Git also reads $XDG_CONFIG_HOME/git/config as
  # global configuration, next to ~/.gitconfig; the user's pip settings stay reachable through a link.
  build_config="$(mktemp -d)"
  mkdir -p "$build_config/git"
  printf '[safe]\n\tdirectory = %s\n' "$here" > "$build_config/git/config"
  user_config="${XDG_CONFIG_HOME:-$HOME/.config}"
  [ -d "$user_config/pip" ] && ln -s "$user_config/pip" "$build_config/pip"
  XDG_CONFIG_HOME="$build_config" "$venv/bin/python" -m pip install -e "${here}[$extras]" || { rm -rf "$build_config"; exit 1; }
  rm -rf "$build_config"
  # the launchers load this user's tool paths (Renode, toolchains: `embeddyn ... devboards user-env`)
  load='e="${XDG_CONFIG_HOME:-$HOME/.config}/embeddyn/env.sh"; [ -f "$e" ] && . "$e"'
  printf '#!/bin/sh\n%s\nexec "%s" -m embeddyn "$@"\n' "$load" "$venv/bin/python" > "$bin_dir/embeddyn"
  printf '#!/bin/sh\n%s\nexec "%s" -m embeddyn lab --open "$@"\n' "$load" "$venv/bin/python" > "$bin_dir/embeddyn-lab"
  chmod 0755 "$bin_dir/embeddyn" "$bin_dir/embeddyn-lab"
  # the Lab in a window of its own: Electron. Without it (no network) the menu entry opens the Lab in the browser
  step "Getting the window of the Lab (Electron)"
  if window="$("$venv/bin/python" -m embeddyn.desktopwindow)" && [ -x "$window" ]; then
    write_desktop_entry embeddyn-lab "$window $bin_dir/embeddyn-lab" "Mechatronic co-simulation and embedded emulation lab"
  else
    echo "note: no window of its own: the Lab opens in the browser. Run this again to try once more." >&2
    write_desktop_entry embeddyn-lab "$bin_dir/embeddyn-lab" "Mechatronic co-simulation and embedded emulation lab (opens in the browser)"
  fi
  version="$("$venv/bin/python" -c 'from importlib.metadata import version; print(version("embeddyn"))')"
  incomplete=0
  if [ -n "$modules" ]; then
    step "Getting the tools of the modules"
    "$venv/bin/python" -m embeddyn modules install "$modules" --only || incomplete=1
  fi
  if [ "$service" -eq 1 ]; then EMBEDDYN_PYTHON="$venv/bin/python" sh "$here/installers/server/install-linux-service.sh"; fi
  echo
  echo "embeddyn $version installed for $(id -un): $venv (editable: $here)"
  echo "Start the Lab: Embeddyn Lab in the menu, or embeddyn-lab for the browser    CLI: embeddyn --help"
  case ":$PATH:" in *":$bin_dir:"*) ;; *) echo "note: add $bin_dir to PATH to run them from a terminal." ;; esac
  if [ "$incomplete" -eq 1 ]; then
    echo "Some tools could not be installed (see above). Try again in the Lab under Modules, or: embeddyn modules install $modules" >&2
    exit 1
  fi
  exit 0
fi

# --- the desktop app: get a package ---------------------------------------------------------------------------
pkg=""
case "$source" in
  file)
    [ -f "$file" ] || die "no such file: $file"
    pkg="$(cd "$(dirname "$file")" && pwd -P)/$(basename "$file")"
    case "$pkg" in
      *.deb) kind="deb" ;; *.rpm) kind="rpm" ;; *.AppImage) kind="appimage" ;;
      *) die "expected a .deb, .rpm or .AppImage file" ;;
    esac ;;

  release)
    have curl || die "curl is required to download a release"
    step "Looking up the ${tag:-latest} release of $REPO"
    if [ -n "$tag" ]; then api="https://api.github.com/repos/$REPO/releases/tags/$tag"; else api="https://api.github.com/repos/$REPO/releases/latest"; fi
    case "$kind" in
      deb) pattern="linux-$deb_arch\\.deb" ;;
      rpm) pattern="linux-$rpm_arch\\.rpm" ;;
      *) pattern="linux-$app_arch\\.AppImage" ;;
    esac
    url="$(curl -fsSL "$api" | grep -o '"browser_download_url": *"[^"]*"' | sed 's/.*"\(http[^"]*\)"/\1/' | grep -E "$pattern\$" | head -n1 || true)"
    [ -n "$url" ] || die "no $kind package for $(uname -m) in the ${tag:-latest} release (build it here: ./install-linux.sh --desktop)"
    tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
    pkg="$tmp/$(basename "$url")"
    echo "downloading $(basename "$url")"
    curl -fL --progress-bar -o "$pkg" "$url" ;;

  desktop)
    [ -d packaging/electron ] || die "run this from an embeddyn checkout, or use --release / --file"
    if [ "$kind" = "rpm" ] && ! have rpmbuild; then
      echo "rpmbuild is missing, so this machine gets the AppImage (install rpm-build to get an .rpm)."; kind="appimage"
    fi
    case "$kind" in deb) target=deb ;; rpm) target=rpm ;; *) target=AppImage ;; esac
    version="$(node -p 'require("./packaging/electron/package.json").version' 2>/dev/null || sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)"
    rm -f dist/electron/Embeddyn-"$version"-linux-*."$target"
    ./starter-electron.sh --packager "$target"
    case "$kind" in
      deb) pkg="$here/dist/electron/Embeddyn-$version-linux-$deb_arch.deb" ;;
      rpm) pkg="$here/dist/electron/Embeddyn-$version-linux-$rpm_arch.rpm" ;;
      *) pkg="$here/dist/electron/Embeddyn-$version-linux-$app_arch.AppImage" ;;
    esac
    [ -f "$pkg" ] || die "packaging finished but $pkg is missing (see dist/electron/)" ;;
esac

# --- the desktop app: install it ------------------------------------------------------------------------------
if pgrep -x embeddyn-desktop >/dev/null 2>&1; then
  echo "note: the embeddyn desktop app is running; restart it after the install to get the new version."
fi
step "Installing $(basename "$pkg")"
case "$kind" in
  deb)
    sudo_cmd apt-get install -y --allow-downgrades "$pkg"
    [ -e "$opt_dir" ] && { remove_appimage_install; echo "removed the older per-user AppImage"; }
    installed="$(dpkg-query -W -f '${Version}' "$PKG_NAME" 2>/dev/null || true)"
    where="/opt/Embeddyn (run: embeddyn-desktop)" ;;
  rpm)
    if have dnf; then sudo_cmd dnf install -y --allowerasing "$pkg"; else sudo_cmd zypper --non-interactive install --allow-unsigned-rpm --oldpackage "$pkg"; fi
    [ -e "$opt_dir" ] && { remove_appimage_install; echo "removed the older per-user AppImage"; }
    installed="$(rpm -q --qf '%{VERSION}' "$PKG_NAME" 2>/dev/null || true)"
    where="/opt/Embeddyn (run: embeddyn-desktop)" ;;
  appimage)
    mkdir -p "$opt_dir" "$bin_dir"
    install -m 0755 "$pkg" "$opt_dir/Embeddyn.AppImage.new"
    mv -f "$opt_dir/Embeddyn.AppImage.new" "$opt_dir/Embeddyn.AppImage"
    ln -sf "$opt_dir/Embeddyn.AppImage" "$bin_dir/embeddyn-desktop"
    write_desktop_entry embeddyn-desktop "\"$opt_dir/Embeddyn.AppImage\" %U" "Mechatronic co-simulation and embedded emulation lab"
    if ! grep -q 'libfuse\.so\.2' <<< "$(ldconfig -p 2>/dev/null)"; then
      echo "note: AppImages need libfuse2 ($(how_to_get fuse))."
    fi
    case ":$PATH:" in *":$bin_dir:"*) ;; *) echo "note: add $bin_dir to PATH to run 'embeddyn-desktop' from a terminal." ;; esac
    installed="$(basename "$pkg" | sed -n 's/^Embeddyn-\([0-9][^-]*\(-[a-z][0-9A-Za-z.]*\)\{0,1\}\)-linux-.*/\1/p')"
    where="$opt_dir/Embeddyn.AppImage (run: embeddyn-desktop)" ;;
esac
echo
echo "embeddyn desktop ${installed:-?} installed: $where"
echo "The Pins workspace runs the pin configurator with a system Python that has Flask and pdfplumber"
echo "(or set PIN_CONFIGURATOR_PYTHON)."
