"""Identify the host ABI of an NDK build or verification run."""

import os


def host_triplet(*, cross_compile: bool = False) -> str:
    host = os.uname()
    if host.sysname == "Darwin" and host.machine in {"arm64", "x86_64"}:
        arch = "aarch64" if host.machine == "arm64" else host.machine
        triplet = f"{arch}-macos"
    elif host.sysname == "Linux" and host.machine in {"x86_64", "aarch64"}:
        try:
            glibc = os.confstr("CS_GNU_LIBC_VERSION")
        except (OSError, ValueError):
            glibc = None
        triplet = f"{host.machine}-linux-{'gnu' if glibc else 'musl'}"
    else:
        raise ValueError(f"Unsupported NDK host: {host.sysname} {host.machine}")

    requested = os.environ.get("NDK_HOST", triplet)
    if requested == triplet or (
        cross_compile and triplet == "aarch64-macos" and requested == "x86_64-macos"
    ):
        return requested
    raise ValueError(
        f"NDK host {requested} requires a matching environment, got {triplet}"
    )


if __name__ == "__main__":
    print(host_triplet(cross_compile=True))
