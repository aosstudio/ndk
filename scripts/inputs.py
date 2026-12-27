import argparse
from concurrent.futures import ThreadPoolExecutor
from base64 import b64decode
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from typing import TypedDict

from build_common.fetch import fetch_verified, sha256_file

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "out/inputs"
SOURCES = ROOT / "locks/sources.json"
# Match r28c's Darwin and Windows sysroot installs.
# https://android.googlesource.com/platform/ndk/+/805836ef53231ef86dd5fcc5652a1c28d74f4bc4/ndk/checkbuild.py
CASE_INSENSITIVE_EXCLUDED_HEADERS = {
    "linux/netfilter/xt_CONNMARK.h",
    "linux/netfilter/xt_DSCP.h",
    "linux/netfilter/xt_MARK.h",
    "linux/netfilter/xt_RATEEST.h",
    "linux/netfilter/xt_TCPMSS.h",
    "linux/netfilter_ipv4/ipt_ECN.h",
    "linux/netfilter_ipv4/ipt_TTL.h",
    "linux/netfilter_ipv6/ip6t_HL.h",
}


class Input(TypedDict, total=False):
    url: str
    sha256: str
    tree_sha256: str
    license: str
    encoding: str


class ReleaseAsset(Input):
    name: str


class SourceLock(TypedDict):
    revision: str
    release_name: str
    host: str
    abis: list[str]
    release_manifest: str
    source_date_epoch: int
    llvm_android_revision: str
    archives: dict[str, Input]
    patches: dict[str, Input]
    files: dict[str, Input]
    windows_zlib_license: Input


def read_lock() -> SourceLock:
    result: SourceLock = json.loads(SOURCES.read_text(encoding="utf-8"))
    return result


def tree_sha256(path: Path) -> str:
    # Gitiles repacks archives with variable tar and gzip metadata.
    members: dict[str, tuple[str, int, str]] = {}
    with tarfile.open(path) as archive:
        for member in archive:
            if member.isdir():
                continue
            name = member.name.removeprefix("./")
            if name in members:
                raise ValueError(f"Repeated path in {path.name}: {name}")
            if member.isfile():
                source = archive.extractfile(member)
                if source is None:
                    raise ValueError(f"Unreadable member: {name}")
                with source:
                    content = hashlib.sha256(source.read()).hexdigest()
            elif member.issym():
                content = member.linkname
            else:
                raise ValueError(f"Unexpected source archive member: {name}")
            members[name] = (member.type.decode("ascii"), member.mode & 0o777, content)
    return hashlib.sha256(
        json.dumps(members, sort_keys=True).encode("utf-8")
    ).hexdigest()


def fetch(destination: Path, entry: Input) -> None:
    if "tree_sha256" in entry:
        digest, expected = tree_sha256, entry["tree_sha256"]
    else:
        digest, expected = sha256_file, entry["sha256"]
    fetch_verified(
        destination,
        entry["url"],
        expected,
        checksum=digest,
        transform=b64decode if entry.get("encoding") == "base64" else None,
    )


def fetch_all(downloads: list[tuple[Path, Input]]) -> None:
    with ThreadPoolExecutor(max_workers=8) as executor:
        for job in [executor.submit(fetch, dest, spec) for dest, spec in downloads]:
            job.result()


def source_member(member: tarfile.TarInfo, target: str) -> tarfile.TarInfo | None:
    # The generic libc++ archive links to the host configuration. Use Android's.
    if member.name == "__config_site" and member.issym():
        return None
    # Bionic's formatting configuration references a separate AOSP project.
    if (
        member.name == ".clang-format"
        and member.linkname == "../system/core/.clang-format-2"
    ):
        return None
    if (
        sys.platform == "darwin"
        and member.name.removeprefix("./") in CASE_INSENSITIVE_EXCLUDED_HEADERS
    ):
        return None
    return tarfile.data_filter(member, target)


def linux_runtime(host: str) -> dict[Path, Input]:
    lock: dict[str, dict[str, Input]] = json.loads(
        (ROOT / "locks/linux-runtime.json").read_bytes()
    )
    directory = CACHE / "linux-runtime"
    files = {directory / host / name: info for name, info in lock[host].items()}
    if host.endswith("-musl"):
        files.update({directory / name: info for name, info in lock["musl"].items()})
    fetch_all(list(files.items()))
    return files


def sources(directory: Path | None, *, host_llvm: bool) -> None:
    lock = read_lock()
    archives = lock["archives"]
    files = lock["files"]
    if host_llvm:
        archives = {"llvm-project.tar.gz": archives["llvm-project.tar.gz"]}
        files = {}
    fetch_all(
        [
            (CACHE / group / name, entry)
            for group, entries in (
                ("archives", archives),
                ("patches", lock["patches"]),
                ("files", files),
            )
            for name, entry in entries.items()
        ]
    )
    if directory is None:
        return
    source = directory / "source"
    source.mkdir()
    for filename, target in (
        ("llvm-project.tar.gz", source),
        ("ndk.tar.gz", source / "ndk"),
        ("bionic.tar.gz", source / "bionic"),
        ("r28c-headers.tar.gz", source / "r28c-public-headers"),
        ("android-libcxx.tar.gz", source / "android-libcxx"),
        ("libcxx-headers.tar.gz", source / "libcxx-headers"),
    ):
        if filename in archives:
            with tarfile.open(CACHE / "archives" / filename) as archive:
                archive.extractall(target, filter=source_member)
    (llvm,) = source.glob("llvm-project-*")
    llvm.rename(source / "llvm-project")
    if files:
        shutil.copytree(
            CACHE / "files",
            directory / "intake",
            ignore=shutil.ignore_patterns(".fetch-*"),
        )
    patches = [CACHE / "patches" / filename for filename in lock["patches"]]
    patches.append(ROOT / "patches/clang-android-ident.patch")
    for patch in patches:
        print(f"Applying {patch.name}", flush=True)
        subprocess.run(
            [
                "patch",
                "-t",
                "-N",
                "-p1",
                "-i",
                str(patch),
            ],
            cwd=source / "llvm-project",
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch and stage the pinned r28c sources."
    )
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--host-llvm", action="store_true")
    parser.add_argument("--source-epoch", action="store_true")
    args = parser.parse_args()
    if args.source_epoch:
        print(read_lock()["source_date_epoch"])
    else:
        if sys.platform == "linux" and args.stage is None and not args.host_llvm:
            from host import host_triplet

            linux_runtime(host_triplet())
        sources(args.stage, host_llvm=args.host_llvm)


if __name__ == "__main__":
    main()
