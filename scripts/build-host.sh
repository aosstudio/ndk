#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "${NDK_WORK:?Run make build from the repository root}"
pilot=$PWD
if [[ $NDK_HOST == *-linux-* ]]; then
    case "$(findmnt --noheadings --output FSTYPE --target "$pilot")" in
        tmpfs | ramfs)
            printf 'Use a disk-backed directory for the NDK build.\n' >&2
            exit 1
            ;;
    esac
fi

mkdir -p "$pilot/tmp" "$pilot/home" "$pilot/logs"
export TMPDIR="$pilot/tmp"
jobs=${JOBS:-10}
build="$pilot/build/host-llvm"
prefix="$pilot/stage/host-llvm"
host_flags="-ffile-prefix-map=$pilot=/usr/src/aosstudio-ndk"
platform_args=()
build_type=Release
if [[ $NDK_HOST == *-macos ]]; then
    host_arch=${NDK_HOST%-macos}
    if [[ $host_arch == aarch64 ]]; then
        host_arch=arm64
    fi
    host_triple="$host_arch-apple-darwin"
    cc=${CC:-$(xcrun --find clang)}
    cxx=${CXX:-$(xcrun --find clang++)}
    mac_sdk=$(xcrun --sdk macosx --show-sdk-path)
    platform_args=(
        "-DCMAKE_OSX_ARCHITECTURES=$host_arch"
        "-DCMAKE_OSX_SYSROOT=$mac_sdk"
        -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0
        -DLLVM_ENABLE_ZSTD=OFF
    )
    if [[ $host_arch != "$(uname -m)" ]]; then
        # Mark this as cross compilation so LLVM builds native TableGen tools.
        platform_args+=(-DCMAKE_SYSTEM_NAME=Darwin "-DCMAKE_SYSTEM_PROCESSOR=$host_arch")
    fi
elif [[ $NDK_HOST == *-windows ]]; then
    host_arch=${NDK_HOST%-windows}
    host_triple="$host_arch-w64-windows-gnu"
    cc=${CC:-clang.exe}
    cxx=${CXX:-clang++.exe}
    build_type=MinSizeRel
    host_flags="-ffile-prefix-map=$(cygpath -m "$pilot")=/usr/src/aosstudio-ndk"
    zlib=$(cygpath -m "${ZLIB_ROOT:?Set ZLIB_ROOT to the native static zlib installation}")
    platform_args=(
        -DCMAKE_EXE_LINKER_FLAGS='-static -Wl,--no-insert-timestamp'
        "-DZLIB_INCLUDE_DIR=$zlib/include"
        "-DZLIB_LIBRARY=$zlib/lib/libzs.a"
        -DLLVM_ENABLE_ZSTD=OFF
        -DLLVM_ENABLE_DIA_SDK=OFF
    )
else
    cc=${CC:-/usr/bin/clang-21}
    cxx=${CXX:-/usr/bin/clang++-21}
    case $NDK_HOST in
        x86_64-linux-*) host_arch=x86-64 ;;
        aarch64-linux-*) host_arch=armv8-a ;;
    esac
    host_flags="-march=$host_arch $host_flags"
    host_triple=${NDK_HOST/-linux-/-unknown-linux-}
    platform_args=(-DLLVM_ENABLE_ZSTD=FORCE_ON)
fi

cmake -S "$pilot/source/llvm-project/llvm" -B "$build" -G Ninja \
    -DCMAKE_BUILD_TYPE="$build_type" \
    -DCMAKE_C_COMPILER="$cc" \
    -DCMAKE_CXX_COMPILER="$cxx" \
    -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DCMAKE_BUILD_RPATH_USE_ORIGIN=ON \
    "-DLLVM_HOST_TRIPLE=$host_triple" \
    "${platform_args[@]}" \
    -DLLVM_VERSION_PATCH="$LLVM_VERSION_PATCH" \
    -DLLVM_VERSION_SUFFIX= \
    -DCLANG_VENDOR=AOSStudio \
    -DLLVM_APPEND_VC_REV=OFF \
    -DLLVM_ENABLE_PROJECTS='clang;lld' \
    -DLLVM_TARGETS_TO_BUILD='AArch64;ARM;BPF;RISCV;WebAssembly;X86' \
    -DLLVM_PARALLEL_LINK_JOBS=1 \
    -DLLVM_INCLUDE_TESTS=OFF \
    -DLLVM_INCLUDE_EXAMPLES=OFF \
    -DLLVM_INCLUDE_BENCHMARKS=OFF \
    -DLLVM_INCLUDE_DOCS=OFF \
    -DLLVM_ENABLE_TERMINFO=OFF \
    -DLLVM_ENABLE_LIBEDIT=OFF \
    -DLLVM_ENABLE_LIBXML2=OFF \
    -DLLVM_ENABLE_ZLIB=FORCE_ON \
    -DLLVM_ENABLE_CURL=OFF \
    -DCLANG_INCLUDE_TESTS=OFF \
    -DCLANG_ENABLE_ARCMT=OFF \
    -DCLANG_ENABLE_STATIC_ANALYZER=OFF \
    -DCLANG_DEFAULT_LINKER=lld \
    -DLLVM_INSTALL_TOOLCHAIN_ONLY=ON \
    -DCMAKE_CXX_FLAGS="-include cstdint $host_flags" \
    -DCMAKE_C_FLAGS="$host_flags" \
    -DCMAKE_ASM_FLAGS="$host_flags"

cmake --build "$build" --parallel "$jobs" --target \
    clang lld llvm-ar llvm-cov llvm-dwp llvm-nm llvm-objcopy llvm-objdump \
    llvm-profdata llvm-readobj llvm-size llvm-strings llvm-symbolizer \
    clang-resource-headers

for component in \
    clang lld llvm-ar llvm-cov llvm-dwp llvm-nm llvm-objcopy llvm-objdump \
    llvm-profdata llvm-readobj llvm-size llvm-strings llvm-symbolizer \
    llvm-ranlib llvm-strip clang-resource-headers; do
    cmake --install "$build" --strip --component "$component"
done
if [[ $NDK_HOST == *-windows ]]; then
    for pair in clang:clang++ llvm-readobj:llvm-readelf llvm-symbolizer:llvm-addr2line ld.lld:ld; do
        alias="$prefix/bin/${pair#*:}.exe"
        rm -f -- "$alias"
        ln "$prefix/bin/${pair%:*}.exe" "$alias"
    done
else
    for pair in llvm-readobj:llvm-readelf llvm-symbolizer:llvm-addr2line ld.lld:ld; do
        ln -sfn "${pair%:*}" "$prefix/bin/${pair#*:}"
    done
fi
if [[ $NDK_HOST == *-macos ]]; then
    for executable in "$prefix/bin/"*; do
        if [[ -f $executable && ! -L $executable ]]; then
            codesign --force --sign - --timestamp=none "$executable"
        fi
    done
    bash "$root/build-common/scripts/check-macho.sh" "$host_arch" 12.0 \
        "$prefix/bin/clang" "$prefix/bin/ld.lld" "$prefix/bin/llvm-readobj"
elif [[ $NDK_HOST == *-windows ]]; then
    "$prefix/bin/clang.exe" --version
    "$prefix/bin/ld.lld.exe" --version
else
    "$prefix/bin/clang" --version
    "$prefix/bin/ld.lld" --version
fi
