"""Install the locked Android SDK and a candidate NDK in a fresh verification tree."""

from importlib import import_module
import os
from pathlib import Path
import sys


def main(work: Path, archive: Path) -> None:
    # Load the SDK's inputs module separately from the NDK's module of the same name.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk/scripts"))
    inputs = import_module("inputs")
    native = import_module("native_feed")
    install = import_module("install_sdk").install
    lock = inputs.release()
    components = lock["components"]
    cache = work.parent / "verify-inputs"
    prepared = os.environ.get("SDK_INPUTS") if sys.platform == "win32" else None
    tools = Path(prepared).resolve(strict=True) if prepared else work
    archives = {key: cache / entry["name"] for key, entry in components.items()}
    inputs.fetch_all(
        [
            (archives[key], entry)
            for key, entry in components.items()
            if "package" in entry or (not prepared and key in ("gradle", "jdk"))
        ]
    )
    if prepared:
        if (tools / "jdk/.archive-sha256").read_text().strip() != components["jdk"][
            "sha256"
        ]:
            raise ValueError(f"Expected the locked JDK in {tools}")
    else:
        inputs.unpack(archives["jdk"], tools / "jdk")
        inputs.unpack(archives["cmdline-tools"], tools / "manager", "cmdline-tools")
        inputs.unpack(
            archives["gradle"],
            tools / "gradle",
            archives["gradle"].stem.removesuffix("-bin"),
        )

    feed = work / "feed"
    feed.mkdir()
    for key, entry in components.items():
        if "package" in entry:
            (feed / entry["name"]).hardlink_to(archives[key])
    sdk = work / "installed"
    packages = lock["default_packages"]
    ndk = native.component_package(archive, lock["host"])
    if sys.platform == "win32":
        # Bound peak disk usage by installing one set of archives at a time.
        native.write_indexes(feed, lock)
        install(sdk, feed, None, tools / "manager", packages, jdk=tools / "jdk")
        for path in feed.glob("*.zip"):
            path.unlink()
        components.clear()
        packages = []
    components["ndk"] = ndk
    (feed / archive.name).hardlink_to(archive)
    native.write_indexes(feed, lock)
    destination = work / "ndk-install" if sys.platform == "win32" else sdk
    install(
        destination,
        feed,
        None,
        tools / "manager",
        [*packages, ndk["package"]],
        jdk=tools / "jdk",
    )
    if destination != sdk:
        (destination / "ndk").rename(sdk / "ndk")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
