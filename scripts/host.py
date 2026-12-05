"""Identify the native Linux ABI that builds and runs this NDK."""

import os


def host_triplet() -> str:
    host = os.uname()
    if host.sysname != "Linux" or host.machine not in {"x86_64", "aarch64"}:
        raise ValueError(f"Unsupported NDK host: {host.sysname} {host.machine}")
    try:
        glibc = os.confstr("CS_GNU_LIBC_VERSION")
    except (OSError, ValueError):
        glibc = None
    triplet = f"{host.machine}-linux-{'gnu' if glibc else 'musl'}"
    requested = os.environ.get("NDK_HOST", triplet)
    if requested != triplet:
        raise ValueError(
            f"NDK host {requested} requires a matching environment, got {triplet}"
        )
    return triplet


if __name__ == "__main__":
    print(host_triplet())
