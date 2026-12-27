#!/bin/sh
set -eu

# The runner invokes this inside the pinned build or verification container.
# shellcheck source=/dev/null
. /etc/os-release
mode=$1
case $ID in
    debian)
        if [ "$mode" = host-llvm ]; then
            # The slim image needs the system CA bundle before it can use HTTPS.
            if [ ! -s /etc/ssl/certs/ca-certificates.crt ]; then
                apt-get update
                apt-get install --yes --no-install-recommends ca-certificates
            fi
            printf '%s\n' 'deb https://deb.debian.org/debian trixie-backports main' \
                > /etc/apt/sources.list.d/trixie-backports.list
        fi
        apt-get update
        set -- bash ca-certificates curl git jq make patch python3 util-linux zstd
        case $mode in
            host-llvm)
                set -- "$@" build-essential clang-21/trixie-backports cmake libzstd-dev ninja-build zlib1g-dev ;;
            build)
                set -- "$@" cmake libgcc-s1 libstdc++6 libzstd1 ninja-build patchelf zlib1g ;;
            verify)
                set -- "$@" binutils bubblewrap cmake debianutils file libzstd1 ninja-build zlib1g ;;
            check-host-llvm) ;;
            *) printf 'Unknown job phase: %s\n' "$mode" >&2; exit 2 ;;
        esac
        apt-get install --yes --no-install-recommends "$@"
        ;;
    alpine)
        set -- bash ca-certificates coreutils curl git jq make patch python3 tar util-linux zstd
        case $mode in
            host-llvm)
                set -- "$@" build-base clang21 cmake linux-headers ninja zlib-dev zstd-dev ;;
            build)
                set -- "$@" cmake libgcc libstdc++ ninja patchelf zlib ;;
            verify)
                set -- "$@" binutils bubblewrap cmake file libgcc libstdc++ ninja zlib ;;
            check-host-llvm) ;;
            *) printf 'Unknown job phase: %s\n' "$mode" >&2; exit 2 ;;
        esac
        apk add --no-cache "$@"
        ;;
    *) printf 'Unsupported CI distribution: %s\n' "$ID" >&2; exit 2 ;;
esac
