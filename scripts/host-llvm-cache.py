"""Restore or store the host LLVM archive in the branch draft Release."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from time import sleep

from build_common.release_cache import ReleaseCache


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "restore", "store"))
    parser.add_argument("archive", type=Path, nargs="?")
    args = parser.parse_args()
    if (args.archive is None) != (args.operation == "prepare"):
        parser.error("Specify an archive for restore or store only")
    ref = os.environ["GITHUB_REF"]
    if not ref.startswith("refs/heads/"):
        raise ValueError(f"Expected a branch ref: {ref}")
    cache = ReleaseCache(
        os.environ["GITHUB_REPOSITORY"], ref.removeprefix("refs/heads/"), project="NDK"
    )
    if args.operation == "prepare":
        release_id = cache.ensure()
        # A newly created draft can take a few seconds to appear in the list.
        for delay in (1, 2, 4, 8):
            if cache.find() == release_id:
                return
            sleep(delay)
        if cache.find() != release_id:
            raise ValueError(f"Cache draft {release_id} is not visible")
        return

    archive: Path = args.archive
    inputs = subprocess.check_output(["bash", "scripts/build.sh", "host-llvm-inputs"])
    name = archive.name.removesuffix(".tar.zst")
    asset_name = f"{name}-{sha256(inputs).hexdigest()}.tar.zst"
    release = cache.find()
    if args.operation == "store":
        if release is None:
            raise ValueError(f"Cache draft {cache.tag} was not prepared")
        cache.store(release, asset_name, archive)
        return

    receipt = cache.lookup(release, asset_name) if release is not None else None
    hit = False
    if receipt is not None:
        archive.parent.mkdir(parents=True, exist_ok=True)
        try:
            cache.fetch(receipt, archive)
            subprocess.run(
                ["bash", "scripts/build.sh", "check-host-llvm", archive], check=True
            )
            hit = True
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            archive.unlink(missing_ok=True)
            print(
                f"Ignoring unusable LLVM cache asset {asset_name}: {error}", flush=True
            )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"hit={str(hit).lower()}", file=output)
    print(f"{'Restored' if hit else 'Cache miss for'} {asset_name} in {cache.tag}")


if __name__ == "__main__":
    main()
