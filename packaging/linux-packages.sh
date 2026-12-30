# What a system package is called here: `. packaging/linux-packages.sh; how_to_get ngspice` prints the command to type.
# Read by install.sh, install-linux.sh and the finished program's install.sh and window; plain sh.
how_to_get() {
  family=""
  if [ -r "${EMBEDDYN_OS_RELEASE:-/etc/os-release}" ]; then
    family="$(. "${EMBEDDYN_OS_RELEASE:-/etc/os-release}"; echo " ${ID:-} ${ID_LIKE:-} ")"
  fi
  case "$family" in
    *" arch "*)                  get="sudo pacman -S --needed"
      case "$1" in python) names="python" ;; ngspice) names="ngspice" ;; fuse) names="fuse2" ;;
        window) names="gtk3 nss alsa-lib libxss libxtst mesa at-spi2-core xdg-utils" ;; esac ;;
    *" fedora "*|*" rhel "*)     get="sudo dnf install"
      case "$1" in python) names="python3" ;; ngspice) names="libngspice" ;; fuse) names="fuse-libs" ;;
        window) names="gtk3 nss alsa-lib libXScrnSaver libXtst mesa-libgbm at-spi2-core xdg-utils" ;; esac ;;
    *" debian "*|*" ubuntu "*)   get="sudo apt install"
      case "$1" in python) names="python3 python3-venv" ;; ngspice) names="libngspice0" ;; fuse) names="libfuse2" ;;
        window) names="libgtk-3-0 libnss3 libasound2 libxss1 libxtst6 libgbm1 libatspi2.0-0 xdg-utils" ;; esac ;;
    *) case "$1" in python) names="Python 3.10 or newer with venv" ;; ngspice) names="ngspice with its shared library" ;; fuse) names="FUSE 2 (libfuse.so.2)" ;;
         window) names="GTK 3, NSS, ALSA, libXss, libXtst and Mesa's libgbm" ;; esac
       echo "with your distribution's packages: $names"; return ;;
  esac
  echo "$get $names"
}
