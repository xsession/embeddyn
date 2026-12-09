#!/usr/bin/env bash
# Build GDB and objdump/nm for dsPIC30F/33F (target pic30-elf) from upstream
# binutils-gdb plus the patches in externals/patches/binutils-gdb.
#
#   tools/gdb-dspic/build.sh [WORK_DIR]
#
# WORK_DIR (default /dev/shm/gdb-dspic) receives the source tree, the build
# directories and the installed tools (WORK_DIR/inst/bin/pic30-elf-gdb, ...).
#
# Environment:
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
WORK="${1:-/dev/shm/gdb-dspic}"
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
if ! git -C "$SRC" rev-parse -q --verify refs/heads/dspic >/dev/null; then
	git -C "$SRC" checkout -q -b dspic "$BASE"
	git -C "$SRC" -c user.name=build -c user.email=build@localhost am -q "$PATCHES"/*.patch
else
	git -C "$SRC" checkout -q dspic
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

COMMON=(--target=pic30-elf --prefix="$WORK/inst" --disable-nls --disable-werror
	--without-zstd --disable-sim --disable-gdbserver --disable-gas --disable-ld
	--disable-gold --disable-gprof --disable-gprofng --disable-libctf)

mkdir -p "$WORK/build-bu" "$WORK/build-gdb"
( cd "$WORK/build-bu"
  [ -f Makefile ] || "$SRC/configure" "${COMMON[@]}" --disable-gdb MAKEINFO=true
  make -j"$JOBS" MAKEINFO=true all-binutils
  make MAKEINFO=true install-binutils )
( cd "$WORK/build-gdb"
  [ -f Makefile ] || "$SRC/configure" "${COMMON[@]}" "${MPFR_OPT[@]}" --disable-binutils \
	--without-python --without-guile --disable-source-highlight --without-debuginfod \
	--without-babeltrace --with-expat MAKEINFO=true
  make -j"$JOBS" MAKEINFO=true all-gdb
  make MAKEINFO=true install-gdb )

echo "installed: $WORK/inst/bin/pic30-elf-gdb, pic30-elf-objdump, pic30-elf-nm"
