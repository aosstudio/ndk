"""Restore host LLVM from the branch or main, and store only on the branch."""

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
    repo = os.environ["GITHUB_REPOSITORY"]
    cache = ReleaseCache(repo, ref.removeprefix("refs/heads/"), project="NDK")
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
    if args.operation == "store":
        release = cache.find()
        if release is None:
            raise ValueError(f"Cache draft {cache.tag} was not prepared")
        cache.store(release, asset_name, archive)
        return

    sources = [cache]
    if cache.branch != "main":
        sources.append(ReleaseCache(repo, "main", project="NDK"))
    for source in sources:
        receipt = source.lookup(source.find(), asset_name)
        if receipt is None:
            continue
        archive.parent.mkdir(parents=True, exist_ok=True)
        try:
            source.fetch(receipt, archive)
            subprocess.run(
                ["bash", "scripts/build.sh", "check-host-llvm", archive], check=True
            )
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            archive.unlink(missing_ok=True)
            print(
                f"Ignoring unusable LLVM cache asset {asset_name}: {error}", flush=True
            )
            continue
        print(f"Restored {asset_name} from {source.tag}")
        hit = True
        break
    else:
        print(f"Cache miss for {asset_name}")
        hit = False
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"hit={str(hit).lower()}", file=output)


if __name__ == "__main__":
    main()
