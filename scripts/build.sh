#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
umask 022
mode=$1
host_archive=${2:-}
python=${PYTHON:-python3}
export LC_ALL=C TZ=UTC

host_inputs() {
    printf '%s\n' "$NDK_HOST"
    jq -cS '{source_date_epoch, llvm: .archives["llvm-project.tar.gz"], patches}' locks/sources.json
    if [[ $NDK_HOST == *-macos ]]; then
        shasum -a 256 scripts/build-host.sh
        xcodebuild -version
    else
        sha256sum scripts/build-host.sh
    fi
}

extract_host_archive() {
    local flags=$1
    shift
    if [[ $NDK_HOST == *-macos ]]; then
        zstd --quiet --decompress --stdout "$host_archive" | tar "$flags" -f - "$@"
    else
        tar "$flags" --zstd -f "$host_archive" "$@"
    fi
}

check_host_inputs() {
    if ! cmp -s "$1" <(host_inputs); then
        printf 'Host LLVM inputs differ from %s. Rebuild the archive or remove the stale branch draft asset.\n' \
            "$host_archive" >&2
        return 1
    fi
}

if [[ $mode == host-llvm-inputs ]]; then
    host_inputs
    exit
fi
if [[ $mode == check-host-llvm ]]; then
    NDK_HOST=${NDK_HOST:-$("$python" scripts/host.py)}
    extract_host_archive -xO host-llvm.inputs | check_host_inputs -
    exit
fi

NDK_HOST=$("$python" scripts/host.py)
SOURCE_DATE_EPOCH=$("$python" scripts/inputs.py --source-epoch)
export NDK_HOST SOURCE_DATE_EPOCH

if [[ $mode == build && $NDK_HOST != x86_64-linux-gnu ]]; then
    : "${BASE_PACKAGE:?Set BASE_PACKAGE to the matching Debian x86-64 NDK ZIP}"
    test -s "$BASE_PACKAGE"
fi

if [[ $NDK_HOST == *-linux-* ]]; then
    case "$(findmnt -n -o FSTYPE -T out)" in
        tmpfs | ramfs) printf 'Use a disk-backed NDK build directory.\n' >&2; exit 1 ;;
    esac
fi
export NDK_WORK
NDK_WORK=$(mktemp -d "$root/out/build.XXXXXXXX")
printf 'Work directory: %s\n' "$NDK_WORK"
mkdir -p "$NDK_WORK/tmp"
export TMPDIR="$NDK_WORK/tmp"

if [[ $NDK_HOST == *-windows ]]; then
    if [[ $mode == host-llvm || -z $host_archive ]]; then
        mkdir -p "$NDK_WORK/source"
        tar --no-same-owner -xf "${WINDOWS_LLVM_SOURCE:?Set WINDOWS_LLVM_SOURCE to the prepared LLVM sources}" \
            -C "$NDK_WORK/source"
        bash scripts/build-host.sh
        host_dir="$NDK_WORK/stage/host-llvm"
    else
        host_dir=$host_archive
    fi
    if [[ $mode == host-llvm ]]; then
        destination=${host_archive:-out/host-llvm-$NDK_HOST}
        if [[ -e $destination ]]; then
            printf 'Host LLVM destination already exists: %s\n' "$destination" >&2
            exit 1
        fi
        mv -- "$host_dir" "$destination"
        printf '%s\n' "$destination"
        exit
    fi
elif [[ $mode == host-llvm ]]; then
    host_archive=${host_archive:-out/host-llvm-$NDK_HOST.tar.zst}
    "$python" scripts/inputs.py --stage "$NDK_WORK" --host-llvm
    bash scripts/build-host.sh
    host_inputs > "$NDK_WORK/stage/host-llvm.inputs"
    if [[ $NDK_HOST == *-macos ]]; then
        "$python" scripts/host-llvm-archive.py "$NDK_WORK/stage" "$NDK_WORK/host-llvm.tar.zst"
    else
        tar --zstd --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --format=gnu \
            -cf "$NDK_WORK/host-llvm.tar.zst" -C "$NDK_WORK/stage" host-llvm.inputs host-llvm
    fi
    mv -- "$NDK_WORK/host-llvm.tar.zst" "$host_archive"
    exit
elif [[ -n $host_archive ]]; then
    mkdir -p "$NDK_WORK/stage"
    extract_host_archive -x --no-same-owner -C "$NDK_WORK/stage"
    check_host_inputs "$NDK_WORK/stage/host-llvm.inputs"
    host_dir="$NDK_WORK/stage/host-llvm"
elif [[ $NDK_HOST != x86_64-linux-gnu ]]; then
    "$python" scripts/inputs.py --stage "$NDK_WORK" --host-llvm
    bash scripts/build-host.sh
    host_dir="$NDK_WORK/stage/host-llvm"
fi

ndk="$NDK_WORK/stage/ndk"
if [[ $NDK_HOST != x86_64-linux-gnu ]]; then
    "$python" scripts/assemble-ndk.py --output "$ndk" \
        --base-package "$BASE_PACKAGE" --host-llvm "$host_dir"
    if [[ $NDK_HOST == aarch64-linux-* ]]; then
        patch --batch --forward --fuzz=0 -p1 -d "$ndk" < patches/linux-arm64-ndk-build.patch
    fi
    "$python" scripts/package.py "$ndk"
    exit
fi

"$python" scripts/inputs.py --stage "$NDK_WORK"
if [[ -z $host_archive ]]; then
    bash scripts/build-host.sh
fi
"$python" scripts/build-sysroot.py
"$python" scripts/build-sysroot.py --llvm "$NDK_WORK/stage/host-llvm"
abis=()
while IFS= read -r abi; do
    abis+=("$abi")
done < <(jq -r '.abis[]' locks/sources.json)
for abi in "${abis[@]}"; do
    bash scripts/build-runtimes.sh "$abi"
done
"$python" scripts/assemble-ndk.py --output "$ndk" "${abis[@]}"
"$python" scripts/package.py "$ndk"
