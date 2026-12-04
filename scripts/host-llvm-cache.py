"""Restore or store the host LLVM archive in the branch draft Release."""

from argparse import ArgumentParser
import os
from pathlib import Path
from time import sleep

from build_common.release_cache import ReleaseCache


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("restore", "store"))
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    ref = os.environ["GITHUB_REF"]
    if not ref.startswith("refs/heads/"):
        raise ValueError(f"Expected a branch ref: {ref}")
    cache = ReleaseCache(
        os.environ["GITHUB_REPOSITORY"], ref.removeprefix("refs/heads/"), project="NDK"
    )
    archive: Path = args.archive
    if args.operation == "store":
        release_id = cache.ensure()
        # A newly created draft can take a few seconds to appear in the list.
        for delay in (1, 2, 4, 8):
            if cache.find() == release_id:
                break
            sleep(delay)
        cache.store(release_id, archive.name, archive)
        return

    release = cache.find()
    receipt = cache.lookup(release, archive.name) if release is not None else None
    if receipt is not None:
        archive.parent.mkdir(parents=True, exist_ok=True)
        cache.fetch(receipt, archive)
    hit = receipt is not None
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"hit={str(hit).lower()}", file=output)
    print(f"{'Restored' if hit else 'Cache miss for'} {archive.name} in {cache.tag}")


if __name__ == "__main__":
    main()
