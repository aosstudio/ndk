"""Archive macOS host LLVM with stable metadata and entry ordering."""

import argparse
import os
from pathlib import Path
import subprocess
import tarfile


def pack(stage: Path, output: Path, epoch: int) -> None:
    def normalize(member: tarfile.TarInfo) -> tarfile.TarInfo:
        member.uid = member.gid = 0
        member.uname = member.gname = ""
        member.mtime = epoch
        return member

    with subprocess.Popen(
        ["zstd", "--quiet", "--threads=1", "-o", output], stdin=subprocess.PIPE
    ) as compressor:
        assert compressor.stdin is not None
        with tarfile.open(
            fileobj=compressor.stdin, mode="w|", format=tarfile.GNU_FORMAT
        ) as archive:
            for name in ("host-llvm", "host-llvm.inputs"):
                archive.add(stage / name, arcname=name, filter=normalize)
        compressor.stdin.close()
        if status := compressor.wait():
            raise subprocess.CalledProcessError(status, compressor.args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pack(args.stage, args.output, int(os.environ["SOURCE_DATE_EPOCH"]))


if __name__ == "__main__":
    main()
