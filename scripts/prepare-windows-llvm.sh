#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
umask 022
case "$(findmnt -n -o FSTYPE -T out)" in
    tmpfs | ramfs)
        printf 'Use a disk-backed NDK build directory.\n' >&2
        exit 1
        ;;
esac

work=$(mktemp -d "$root/out/windows-llvm.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
python=${PYTHON:-python3}
lock=$("$python" scripts/inputs.py --lock)
epoch=$(jq -er '.source_date_epoch' <<< "$lock")
"$python" scripts/inputs.py --stage "$work" --host-llvm
jq -er '.revision' <<< "$lock" > "$work/source/ndk-version"
patch --batch --forward --fuzz=0 -p1 -d "$work/source/llvm-project" \
    -i "$root/patches/windows-llvm-installapi-vector.patch"

excludes=()
for project in llvm clang lld; do
    for directory in test unittests benchmarks; do
        excludes+=("--exclude=llvm-project/$project/$directory")
    done
done
tar --sort=name --mtime="@$epoch" --owner=0 --group=0 --numeric-owner \
    "${excludes[@]}" --exclude=llvm-project/llvm/docs --exclude=llvm-project/clang/docs \
    --exclude=llvm-project/llvm/examples --exclude=llvm-project/lld/examples \
    -C "$work/source" -czf "$work/windows-llvm-source.tar.gz" ndk-version \
    llvm-project/llvm llvm-project/clang llvm-project/lld llvm-project/cmake \
    llvm-project/third-party llvm-project/utils
mv -- "$work/windows-llvm-source.tar.gz" out/
printf '%s\n' out/windows-llvm-source.tar.gz
