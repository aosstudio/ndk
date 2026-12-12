"""Identify the host ABI of an NDK build or verification run."""

import os
import platform
import sys


def host_triplet(*, cross_compile: bool = False) -> str:
    system = platform.system()
    machine = platform.machine()
    if sys.platform == "win32":
        machine = os.environ.get("PROCESSOR_ARCHITEW6432", machine)
        arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(machine.lower())
        if arch is None:
            raise ValueError(f"Unsupported Windows NDK host: {machine}")
        triplet = f"{arch}-windows"
    elif system == "Darwin" and machine in {"arm64", "x86_64"}:
        arch = "aarch64" if machine == "arm64" else machine
        triplet = f"{arch}-macos"
    elif system == "Linux" and machine in {"x86_64", "aarch64"}:
        try:
            glibc = os.confstr("CS_GNU_LIBC_VERSION")
        except (OSError, ValueError):
            glibc = None
        triplet = f"{machine}-linux-{'gnu' if glibc else 'musl'}"
    else:
        raise ValueError(f"Unsupported NDK host: {system} {machine}")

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
