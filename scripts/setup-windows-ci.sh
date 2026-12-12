#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
stage=$1
tools="$root/out/windows-tools"
mkdir -p "$tools/bin"
jobs=$(nproc)
host=$(python.exe scripts/host.py)

download() {
    local key=$1 digest url filename
    read -r digest url < <(awk -v key="$key" '$1 == key { print $2, $3 }' locks/windows-inputs.tsv) || return
    filename="$tools/${url##*/}"
    curl --disable --fail --silent --show-error --location --retry 3 \
        --proto '=https' --proto-redir '=https' --output "$filename" "$url" || return
    printf '%s  %s\n' "$digest" "$filename" | sha256sum --check --strict >&2 || return
    printf '%s\n' "$filename"
}

llvm_archive=$(download "$host")
unzip -q "$llvm_archive" -d "$tools"
llvm=${llvm_archive%.zip}
export PATH="$llvm/bin:$PATH"
test "$(clang.exe -dumpmachine)" = "${host%-windows}-w64-windows-gnu"
make_archive=$(download make)
tar -xf "$make_archive" -C "$tools"
(
    cd "$tools/make-4.4.1"
    CC=clang.exe CFLAGS='-O2 -g0' LDFLAGS='-static -Wl,--no-insert-timestamp' \
        ./configure --host="${host%-windows}-w64-mingw32" --disable-nls --disable-load --without-guile
    make -j"$jobs"
    install -m 0755 make.exe "$tools/bin/mingw32-make.exe"
)
"$tools/bin/mingw32-make.exe" --version

printf '%s\n' "$(cygpath -aw "$llvm/bin")" "$(cygpath -aw "$tools/bin")" >> "$GITHUB_PATH"
if [[ $stage == build ]]; then
    base=$(download base-ndk)
    zlib_archive=$(download zlib)
    tar -xf "$zlib_archive" -C "$tools"
    zlib=$(cygpath -am "$tools/zlib")
    cmake -S "$tools/zlib-1.4" -B "$tools/zlib-build" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release "-DCMAKE_C_COMPILER=$(cygpath -am "$llvm/bin/clang.exe")" \
        "-DCMAKE_INSTALL_PREFIX=$zlib" -DBUILD_SHARED_LIBS=OFF \
        -DZLIB_BUILD_SHARED=OFF -DZLIB_BUILD_TESTING=OFF
    cmake --build "$tools/zlib-build" --parallel "$jobs"
    cmake --install "$tools/zlib-build"
    printf 'ZLIB_ROOT=%s\nBASE_PACKAGE=%s\n' "$zlib" "$(cygpath -am "$base")" >> "$GITHUB_ENV"
fi
