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
    sha256sum scripts/build-host.sh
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
    tar --zstd -xOf "$host_archive" host-llvm.inputs | check_host_inputs -
    exit
fi

NDK_HOST=$("$python" scripts/host.py)
SOURCE_DATE_EPOCH=$(jq -er '.source_date_epoch' locks/sources.json)
export NDK_HOST SOURCE_DATE_EPOCH

case "$(findmnt -n -o FSTYPE -T out)" in
    tmpfs | ramfs) printf 'Use a disk-backed NDK build directory.\n' >&2; exit 1 ;;
esac
export NDK_WORK
NDK_WORK=$(mktemp -d "$root/out/build.XXXXXXXX")
printf 'Work directory: %s\n' "$NDK_WORK"
mkdir -p "$NDK_WORK/tmp"
export TMPDIR="$NDK_WORK/tmp"

if [[ $mode == host-llvm ]]; then
    host_archive=${host_archive:-out/host-llvm-$NDK_HOST.tar.zst}
    "$python" scripts/inputs.py --stage "$NDK_WORK" --host-llvm
    bash scripts/build-host.sh
    host_inputs > "$NDK_WORK/stage/host-llvm.inputs"
    tar --zstd --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --format=gnu \
        -cf "$NDK_WORK/host-llvm.tar.zst" -C "$NDK_WORK/stage" host-llvm.inputs host-llvm
    mv -- "$NDK_WORK/host-llvm.tar.zst" "$host_archive"
    exit
fi

if [[ -n $host_archive ]]; then
    mkdir -p "$NDK_WORK/stage"
    tar --zstd --no-same-owner -xf "$host_archive" -C "$NDK_WORK/stage"
    check_host_inputs "$NDK_WORK/stage/host-llvm.inputs"
fi
"$python" scripts/inputs.py --stage "$NDK_WORK"
if [[ $NDK_HOST == aarch64-* ]]; then
    patch --batch --forward --fuzz=0 -p1 -d "$NDK_WORK/source/ndk" \
        < patches/linux-arm64-ndk-build.patch
fi
if [[ -z $host_archive ]]; then
    bash scripts/build-host.sh
fi
"$python" scripts/build-sysroot.py
"$python" scripts/build-sysroot.py --llvm "$NDK_WORK/stage/host-llvm"
readarray -t abis < <(jq -r '.abis[]' locks/sources.json)
for abi in "${abis[@]}"; do
    bash scripts/build-runtimes.sh "$abi"
done
ndk="$NDK_WORK/stage/ndk"
"$python" scripts/assemble-ndk.py --output "$ndk" "${abis[@]}"
"$python" scripts/package.py "$ndk"
