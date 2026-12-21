#!/usr/bin/env bash
# Build GDB and the binutils (objdump, nm, ...) for the MCU cores Microchip and
# TI ship no usable GDB for, from upstream binutils-gdb plus the patches in
# externals/patches/binutils-gdb:
#
#   pic30-elf  dsPIC30F/33F (XC16 -omf=elf files)
#   c28x-elf   TI TMS320C28x / C2000 (ELF from openocd's c28x_coff_to_elf.py)
#
#   tools/gdb-mcu/build.sh [WORK_DIR]
#
# WORK_DIR (default /dev/shm/gdb-mcu) receives the source tree, the build
# directories and the installed tools (WORK_DIR/inst/bin/pic30-elf-gdb,
# c28x-elf-gdb, ...).
#
# Environment:
#   TARGETS            targets to build (default: "pic30-elf c28x-elf").
#   BINUTILS_GDB_REPO  local clone to borrow objects from (git --reference) or a
#                      URL; default: upstream sourceware.
#   JOBS               parallel make jobs (default: nproc).
#
# GDB needs the MPFR headers. Without libmpfr-dev, but with the libmpfr.so.6
# runtime installed, the declaration shim in mpfr-shim/ is used.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PATCHES="$ROOT/externals/patches/binutils-gdb"
WORK="${1:-/dev/shm/gdb-mcu}"
TARGETS="${TARGETS:-pic30-elf c28x-elf}"
REPO="${BINUTILS_GDB_REPO:-https://sourceware.org/git/binutils-gdb.git}"
BASE=4ad25f3bed6	# upstream master, 2024-04-13 (GDB 15 development)
JOBS="${JOBS:-$(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 4)}"

mkdir -p "$WORK"
SRC="$WORK/src"
if [ ! -d "$SRC/.git" ]; then
	if [ -d "$REPO/.git" ]; then
		# a clone on a foreign-owned drive (NTFS) needs safe.directory, which
		# git reads only from the global or system configuration
		printf '[include]\n\tpath = %s\n[safe]\n\tdirectory = %s\n\tdirectory = %s/.git\n' \
			"$HOME/.gitconfig" "$REPO" "$REPO" > "$WORK/gitconfig"
		GIT_CONFIG_GLOBAL="$WORK/gitconfig" \
			git clone --no-checkout --reference "$REPO" "$REPO" "$SRC"
	else
		git clone --no-checkout "$REPO" "$SRC"
	fi
fi
# one branch per patch set, so a changed patch set gets a fresh branch
SET="$(cat "$PATCHES"/*.patch | git hash-object --stdin | cut -c1-10)"
BRANCH="patched-$SET"
if ! git -C "$SRC" rev-parse -q --verify "refs/heads/$BRANCH" >/dev/null; then
	git -C "$SRC" checkout -q -b "$BRANCH" "$BASE"
	git -C "$SRC" -c user.name=build -c user.email=build@localhost am -q "$PATCHES"/*.patch
else
	git -C "$SRC" checkout -q "$BRANCH"
fi

MPFR_OPT=()
if command -v brew >/dev/null 2>&1 && [ -f "$(brew --prefix)/include/mpfr.h" ]; then
	# macOS: Homebrew's gmp and mpfr (brew install gmp mpfr)
	MPFR_OPT=(--with-mpfr="$(brew --prefix mpfr)" --with-gmp="$(brew --prefix gmp)")
elif ! echo '#include <mpfr.h>' | cc -E - >/dev/null 2>&1; then
	LIBMPFR="$( (ldconfig -p 2>/dev/null || true) | awk '/libmpfr\.so\.6 /{p = $NF} END {print p}')"
	if [ -z "$LIBMPFR" ]; then
		echo "error: neither mpfr.h nor libmpfr.so.6 found (install libmpfr-dev)" >&2
		exit 1
	fi
	mkdir -p "$WORK/mpfr/include" "$WORK/mpfr/lib"
	cp "$HERE/mpfr-shim/mpfr.h" "$WORK/mpfr/include/mpfr.h"
	ln -sf "$LIBMPFR" "$WORK/mpfr/lib/libmpfr.so"
	MPFR_OPT=(--with-mpfr="$WORK/mpfr")
fi

READLINE_OPT=()
case "$(uname -s)" in
MINGW*|MSYS*)
	# bfd's _bfd_real_fopen calls PathIsNetworkPathA (shlwapi); MinGW GCC 16 no longer links it by itself
	# Use UCRT64 readline with the current MinGW signal-handler ABI.
	READLINE_OPT=(--with-system-readline)
	export LIBS="${LIBS:+$LIBS }-lshlwapi" ;;
esac

for TARGET in $TARGETS; do
	COMMON=(--target="$TARGET" --prefix="$WORK/inst" --disable-nls --disable-werror
		--without-zstd --disable-sim --disable-gdbserver --disable-gas --disable-ld
		--disable-gold --disable-gprof --disable-gprofng --disable-libctf)
	BU="$WORK/build-$TARGET-$SET-bu"
	GDB="$WORK/build-$TARGET-$SET-gdb"
	mkdir -p "$BU" "$GDB"
	( cd "$BU"
	  [ -f Makefile ] || "$SRC/configure" "${COMMON[@]}" --disable-gdb MAKEINFO=true
	  make -j"$JOBS" MAKEINFO=true all-binutils
	  make MAKEINFO=true install-binutils )
	( cd "$GDB"
	  [ -f Makefile ] || "$SRC/configure" "${COMMON[@]}" "${MPFR_OPT[@]}" "${READLINE_OPT[@]}" --disable-binutils \
		--without-python --without-guile --disable-source-highlight --without-debuginfod \
		--without-babeltrace --with-expat MAKEINFO=true
	  make -j"$JOBS" MAKEINFO=true all-gdb
	  make MAKEINFO=true install-gdb )
	echo "installed: $WORK/inst/bin/$TARGET-gdb, $TARGET-objdump, $TARGET-nm"
done
