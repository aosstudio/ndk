import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from host import host_triplet
from inputs import ROOT, SourceLock, read_lock


def package_name(lock: SourceLock, host: str) -> str:
    return f"aosstudio-ndk-{lock['revision']}-{host}.zip"


def package(ndk: Path) -> Path:
    lock = read_lock()
    revision = lock["revision"]
    if (
        f"Pkg.Revision = {revision}"
        not in (ndk / "source.properties").read_text().splitlines()
    ):
        raise ValueError(f"Expected NDK {revision} at {ndk}")
    dist = ROOT / "out/dist"
    dist.mkdir(exist_ok=True)
    host = host_triplet(cross_compile=True)
    filename = package_name(lock, host)
    windows = host.endswith("-windows")
    instant = datetime.fromtimestamp(lock["source_date_epoch"], timezone.utc)
    timestamp = (
        instant.year,
        instant.month,
        instant.day,
        instant.hour,
        instant.minute,
        instant.second,
    )
    with TemporaryDirectory(prefix=".package-", dir=dist) as directory:
        archive = Path(directory) / filename
        with ZipFile(archive, "x") as bundle:
            for entry in sorted(ndk.rglob("*")):
                mode = entry.lstat().st_mode
                if stat.S_ISDIR(mode):
                    continue
                if not stat.S_ISREG(mode):
                    raise ValueError(f"Expected a regular SDK ZIP member: {entry}")
                info = ZipInfo(
                    (Path(f"ndk-{revision}") / entry.relative_to(ndk)).as_posix(),
                    date_time=timestamp,
                )
                info.compress_type = ZIP_DEFLATED
                info.compress_level = 4
                if windows:
                    info.create_system = 3
                    executable = entry.suffix in {".exe", ".cmd"}
                else:
                    executable = bool(mode & 0o111)
                info.external_attr = (
                    stat.S_IFREG | (0o755 if executable else 0o644)
                ) << 16
                info.file_size = entry.stat().st_size
                with bundle.open(info, "w") as dest, entry.open("rb") as src:
                    shutil.copyfileobj(src, dest, 1024 * 1024)
        return archive.replace(dist / filename)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Package the assembled NDK for SDK Manager."
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("ndk", type=Path, nargs="?")
    action.add_argument("--name", action="store_true")
    args = parser.parse_args()
    if args.name:
        print(package_name(read_lock(), host_triplet(cross_compile=True)))
    else:
        print(package(args.ndk))


if __name__ == "__main__":
    main()
