#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from typing import TypedDict
from zipfile import ZipFile, ZipInfo

from inputs import (
    CACHE,
    CASE_INSENSITIVE_EXCLUDED_HEADERS,
    ROOT,
    fetch,
    linux_runtime,
    read_lock,
)

WORK = Path(os.environ["NDK_WORK"])
STAGE = WORK / "stage"
SOURCE = WORK / "source/ndk"
LOCK = read_lock()
REVISION = LOCK["revision"]
NDK_HOST = os.environ["NDK_HOST"]
HOST = "darwin-x86_64" if NDK_HOST.endswith("-macos") else LOCK["host"]
WINDOWS_TOOLCHAIN = PurePosixPath("toolchains/llvm/prebuilt/windows-x86_64")


def stack_app(tag: str) -> PurePosixPath:
    # ndkstack.py derives the LLVM toolchain host tag from its own path.
    return PurePosixPath("prebuilt", tag, "bin", "ndk-stack.pyz")


class AbiInfo(TypedDict):
    bitness: int
    default: bool
    deprecated: bool
    proc: str
    arch: str
    triple: str
    llvm_triple: str
    min_os_version: int


def install_metadata(
    ndk: Path, abis: dict[str, AbiInfo], platforms: dict[str, int | dict[str, int]]
) -> None:
    meta = ndk / "meta"
    meta.mkdir()
    (meta / "abis.json").write_text(json.dumps(abis, indent=2) + "\n")
    shutil.copyfile(SOURCE / "meta/platforms.json", meta / "platforms.json")
    first_api: dict[str, int] = {}
    sysroot = ndk / "toolchains/llvm/prebuilt" / HOST / "sysroot/usr/lib"
    for library in sorted(sysroot.glob("*/*/*.so")):
        if library.name != "libc++.so":
            api = int(library.parent.name)
            first_api[library.name] = min(first_api.get(library.name, api), api)
    (meta / "system_libs.json").write_text(json.dumps(first_api, indent=2) + "\n")
    aliases = platforms["aliases"]
    assert isinstance(aliases, dict)

    variables: dict[str, dict[str, str | int]] = {
        "abis": {
            "NDK_DEFAULT_ABIS": " ".join(
                a for a, info in abis.items() if info["default"]
            ),
            "NDK_DEPRECATED_ABIS": " ".join(
                a for a, info in abis.items() if info["deprecated"]
            ),
            "NDK_KNOWN_DEVICE_ABI32S": " ".join(
                a for a, info in abis.items() if info["bitness"] == 32
            ),
            "NDK_KNOWN_DEVICE_ABI64S": " ".join(
                a for a, info in abis.items() if info["bitness"] == 64
            ),
            "NDK_KNOWN_DEVICE_ABIS": " ".join(abis),
        },
        "platforms": {
            "NDK_MIN_PLATFORM_LEVEL": str(platforms["min"]),
            "NDK_MAX_PLATFORM_LEVEL": str(platforms["max"]),
            **{
                f"NDK_PLATFORM_ALIAS_{alias}": f"android-{api}"
                for alias, api in aliases.items()
            },
        },
        "system_libs": {"NDK_SYSTEM_LIBS": " ".join(sorted(first_api))},
    }
    for abi, info in abis.items():
        for field in ("proc", "arch", "triple", "llvm_triple", "min_os_version"):
            variables["abis"][f"NDK_ABI_{abi}_{field.upper()}"] = str(info[field])
        variables["abis"][f"NDK_PROC_{info['proc']}_ABI"] = abi
        variables["abis"][f"NDK_ARCH_{info['arch']}_ABI"] = abi

    for name, values in variables.items():
        (ndk / "build/core" / f"{name}.mk").write_text(
            "".join(f"{key} := {value}\n" for key, value in values.items())
        )
        (ndk / "build/cmake" / f"{name}.cmake").write_text(
            "".join(
                f'set({key} "{str(value).replace(" ", ";")}")\n'
                for key, value in values.items()
            )
        )


def install_unix_wrapper(ndk: Path) -> None:
    wrapper = ndk / "ndk-build"
    make_environment = (
        'export GNUMAKE="${GNUMAKE:-gmake}"\n' if HOST == "darwin-x86_64" else ""
    )
    wrapper.write_text(
        f'#!/bin/sh\n{make_environment}exec "$(dirname "$0")/build/ndk-build" "$@"\n'
    )
    wrapper.chmod(0o755)
    launcher = ndk / "ndk-stack"
    launcher.write_text(
        "#!/bin/sh\n"
        f'exec "${{NDK_HOST_PYTHON:-python3}}" "$(dirname "$0")/{stack_app(HOST)}" "$@"\n'
    )
    launcher.chmod(0o755)


def check_compiler(compiler: Path) -> None:
    version = subprocess.check_output([compiler, "--version"], text=True)
    clang_match = re.search(r"clang version (\d+\.\d+\.\d+)", version)
    if clang_match is None or clang_match[1] != LOCK["llvm_version"]:
        raise ValueError(f"Unexpected Clang version for NDK {REVISION}: {version}")


def assemble(ndk: Path, requested: list[str]) -> None:
    source_abis: dict[str, AbiInfo] = json.loads(
        (SOURCE / "meta/abis.json").read_text()
    )
    platforms = json.loads((SOURCE / "meta/platforms.json").read_text())
    abis = {abi: source_abis[abi] for abi in sorted(set(requested))}
    for abi, info in abis.items():
        info["min_os_version"] = (
            platforms["max"] if abi == "riscv64" else platforms["min"]
        )

    host = STAGE / "host-llvm"
    check_compiler(host / "bin/clang")
    ndk.mkdir(parents=True, exist_ok=False)
    toolchain = ndk / "toolchains/llvm/prebuilt" / HOST
    shutil.copytree(host, toolchain)
    resource = Path(
        subprocess.check_output(
            [toolchain / "bin/clang", "--print-resource-dir"], text=True
        ).strip()
    )
    shutil.copytree(STAGE / "sysroot/usr/include", toolchain / "sysroot/usr/include")
    headers = toolchain / "sysroot/usr/include/c++/v1"
    shutil.copytree(WORK / "source/libcxx-headers", headers)
    runtimes = WORK / "intake/runtimes_ndk_cxx"
    clang_lib = resource / "lib/linux"

    for abi, info in abis.items():
        runtime_arch = {"arm64": "aarch64", "x86": "i386"}.get(
            info["arch"], info["arch"]
        )
        triple = info["triple"]
        builtins = f"libclang_rt.builtins-{triple.partition('-')[0]}-android.a"
        (clang_lib / runtime_arch).mkdir(parents=True)
        shutil.copy2(runtimes / builtins, clang_lib)
        shutil.copy2(runtimes / runtime_arch / "libunwind.a", clang_lib / runtime_arch)
        (clang_lib / runtime_arch / "libatomic.a").write_text(
            "/* The atomic operations are provided by compiler-rt builtins. */\n"
        )
        library = toolchain / "sysroot/usr/lib" / triple
        shutil.copytree(STAGE / "sysroot/usr/lib" / triple, library)
        runtime = WORK / "source/android-libcxx" / runtime_arch
        config = runtime / "include/c++/v1/__config_site"
        if not (headers / "__config_site").exists():
            shutil.copy2(config, headers)
        elif config.read_bytes() != (headers / "__config_site").read_bytes():
            raise ValueError(f"libc++ configuration differs for {abi}")
        for name in (
            "libc++abi.a",
            "libc++_static.a",
            "libc++_shared.so",
            "libc++experimental.a",
        ):
            shutil.copy2(runtime / "lib" / name, library / name)
        for api in range(info["min_os_version"], platforms["max"] + 1):
            (library / str(api) / "libc++.a").write_text(
                "INPUT(-lc++_static -lc++abi)\n"
            )
            (library / str(api) / "libc++.so").write_text("INPUT(-lc++_shared)\n")
            target = "armv7a-linux-androideabi" if abi == "armeabi-v7a" else triple
            for clang in ("clang", "clang++"):
                wrapper = toolchain / "bin" / f"{target}{api}-{clang}"
                flag = " -mstackrealign" if abi == "x86" and api < 24 else ""
                wrapper.write_text(
                    "#!/bin/sh\n"
                    f'if [ "${{1-}}" = -cc1 ]; then exec "$(dirname "$0")/{clang}" "$@"; fi\n'
                    f'exec "$(dirname "$0")/{clang}" --target={target}{api}{flag} "$@"\n'
                )
                wrapper.chmod(0o755)

    shutil.copytree(SOURCE / "build", ndk / "build")
    app = ndk / stack_app(HOST)
    app.parent.mkdir(parents=True)
    with ZipFile(app, "w") as package:
        package.writestr(ZipInfo("__main__.py"), (SOURCE / "ndkstack.py").read_bytes())
    install_unix_wrapper(ndk)
    major, minor, _ = REVISION.split(".")
    (ndk / "build/core/version.mk").write_text(
        f"NDK_MAJOR := {major}\nNDK_MINOR := {minor}\nNDK_BETA := 0\nNDK_CANARY := false\n"
    )
    (ndk / "build/cmake/compiler_id.cmake").write_text(
        "".join(
            f"set(CMAKE_{lang}_COMPILER_VERSION {LOCK['llvm_version']})\n"
            for lang in ("ASM", "C", "CXX")
        )
    )
    # The upstream CMake toolchain uses this exact prefix to parse the revision.
    (ndk / "source.properties").write_text(
        "Pkg.Desc = Android NDK\n"
        f"Pkg.Revision = {REVISION}\n"
        f"Pkg.BaseRevision = {REVISION}\n"
        f"Pkg.ReleaseName = {LOCK['release_name']}\n"
    )
    install_metadata(ndk, abis, platforms)
    notices = ndk / "licenses"
    notices.mkdir()
    for name, notice_path in {
        "ndk": SOURCE / "NOTICE",
        "bionic": WORK / "source/bionic/libc/NOTICE",
        "sysroot": WORK / "intake/sysroot-NOTICE",
        "llvm": WORK / "source/llvm-project/llvm/LICENSE.TXT",
        "clang-runtimes": WORK / "intake/clang-NOTICE",
        "compiler-rt": WORK / "source/llvm-project/compiler-rt/LICENSE.TXT",
        "libcxx": WORK / "source/llvm-project/libcxx/LICENSE.TXT",
        "libcxxabi": WORK / "source/llvm-project/libcxxabi/LICENSE.TXT",
        "libunwind": WORK / "source/llvm-project/libunwind/LICENSE.TXT",
        "liblog": WORK / "intake/liblog-NOTICE",
        "libnativehelper": WORK / "intake/nativehelper-NOTICE",
    }.items():
        shutil.copyfile(notice_path, notices / f"{name}.txt")


def install_windows_wrappers(ndk: Path) -> None:
    old = ndk / "toolchains/llvm/prebuilt" / LOCK["host"] / "bin"
    tools = ndk / WINDOWS_TOOLCHAIN / "bin"
    for wrapper in sorted(old.iterdir()):
        match = re.fullmatch(
            r"(.+-android(?:eabi)?)(\d+)-(clang(?:\+\+)?)", wrapper.name
        )
        if match is None:
            raise ValueError(f"Unexpected Android compiler wrapper: {wrapper}")
        triple, api, clang = match.groups()
        flag = " -mstackrealign" if triple.startswith("i686-") and int(api) < 24 else ""
        (tools / f"{wrapper.name}.cmd").write_text(
            "@echo off\n"
            'if "%~1"=="-cc1" goto cc1\n'
            f'"%~dp0{clang}.exe" --target={triple}{api}{flag} %*\n'
            "exit /b %errorlevel%\n"
            ":cc1\n"
            f'"%~dp0{clang}.exe" %*\n'
            "exit /b %errorlevel%\n",
            encoding="ascii",
            newline="\r\n",
        )
    shutil.rmtree(ndk / "toolchains/llvm/prebuilt" / LOCK["host"])
    (ndk / "ndk-build.cmd").write_bytes(b'@"%~dp0build\\ndk-build.cmd" %*\r\n')
    (ndk / "ndk-stack.cmd").write_text(
        "@echo off\nsetlocal\n"
        'if not defined NDK_HOST_PYTHON set "NDK_HOST_PYTHON=python"\n'
        f'"%NDK_HOST_PYTHON%" "%~dp0{stack_app(WINDOWS_TOOLCHAIN.name)}" %*\n',
        encoding="ascii",
        newline="\r\n",
    )


def copy_windows_tool(source: str, destination: str) -> str:
    try:
        os.link(source, destination)
    except OSError:
        shutil.copyfile(source, destination)
    return destination


def assemble_from_base(ndk: Path, base: Path, host: Path) -> None:
    windows = NDK_HOST.endswith("-windows")
    source_toolchain = PurePosixPath("toolchains/llvm/prebuilt") / LOCK["host"]
    toolchain = WINDOWS_TOOLCHAIN if windows else source_toolchain.parent / HOST
    prefix = PurePosixPath(f"ndk-{REVISION}")
    ndk.mkdir(parents=True)
    if windows:
        check_compiler(host / "bin/clang.exe")
        shutil.copytree(host, ndk / toolchain, copy_function=copy_windows_tool)
    else:
        shutil.copytree(host, ndk / toolchain)
    with ZipFile(base) as archive:
        for entry in archive.infolist():
            name = PurePosixPath(entry.filename)
            if entry.is_dir():
                continue
            if (
                not name.is_relative_to(prefix)
                or ".." in name.parts
                or "\\" in entry.filename
            ):
                raise ValueError(f"Unexpected base NDK entry: {entry.filename}")
            path = name.relative_to(prefix)
            if path.is_relative_to(source_toolchain):
                component = path.relative_to(source_toolchain)
                if (
                    windows or NDK_HOST.endswith("-macos")
                ) and component.as_posix().removeprefix(
                    "sysroot/usr/include/"
                ) in CASE_INSENSITIVE_EXCLUDED_HEADERS:
                    continue
                if component.parts[:1] == ("sysroot",) or (
                    component.parts[:2] == ("lib", "clang")
                    and component.parts[3:5] == ("lib", "linux")
                ):
                    path = toolchain / component
                elif component.parts[:1] == ("bin",) and re.fullmatch(
                    r".+-android(?:eabi)?\d+-clang(?:\+\+)?", path.name
                ):
                    if not windows:
                        path = toolchain / component
                else:
                    continue
            elif path == stack_app(LOCK["host"]):
                path = stack_app(toolchain.name)
            elif path.as_posix() in {"ndk-build", "ndk-stack"}:
                continue
            target = ndk / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            if not windows and (entry.external_attr >> 16) & 0o111:
                target.chmod(0o755)
    if not windows:
        install_unix_wrapper(ndk)
        return
    arch = NDK_HOST.removesuffix("-windows")
    triple = subprocess.check_output(
        [host / "bin/clang.exe", "-dumpmachine"], text=True
    ).strip()
    if triple != f"{arch}-w64-windows-gnu":
        raise ValueError(f"Unexpected Windows host Clang target: {triple}")
    install_windows_wrappers(ndk)
    subprocess.run(
        [
            "patch",
            "--batch",
            "--forward",
            "--fuzz=0",
            "-p1",
            "-i",
            ROOT / "patches/windows-ndk-build.patch",
        ],
        cwd=ndk,
        check=True,
    )
    batch = ndk / "build/ndk-build.cmd"
    batch.write_text(
        batch.read_text(encoding="ascii"), encoding="ascii", newline="\r\n"
    )
    license_file = CACHE / "files/zlib-1.4-LICENSE"
    fetch(license_file, LOCK["windows_zlib_license"])
    shutil.copyfile(license_file, ndk / "licenses/zlib.txt")
    compiler = shutil.which(os.environ.get("CC", "clang.exe"))
    if compiler is None:
        raise FileNotFoundError(
            "LLVM-MinGW clang.exe is required for its runtime notices"
        )
    mingw = Path(compiler).resolve().parents[1] / f"{arch}-w64-mingw32/share/mingw32"
    for notice in (
        "COPYING.MinGW-w64.txt",
        "COPYING.MinGW-w64-runtime.txt",
        "COPYING.winpthreads.txt",
    ):
        shutil.copyfile(mingw / notice, ndk / "licenses" / notice)


def install_linux_runtime(toolchain: Path) -> None:
    # Keep host libraries outside the Android sysroot and the reusable target payload.
    stage = WORK / "linux-runtime"
    stage.mkdir()
    notices = toolchain / "licenses/linux-runtime"
    notices.mkdir(parents=True)
    packages = linux_runtime(NDK_HOST)
    for archive in packages:
        if archive.suffix == ".deb":
            subprocess.run(["dpkg-deb", "-x", archive, stage], check=True)
        elif archive.suffix == ".apk":
            with tarfile.open(archive, ignore_zeros=True) as apk:
                apk.extractall(
                    stage,
                    members=(m for m in apk if m.name.startswith("usr/lib/")),
                    filter="data",
                )
        else:
            shutil.copyfile(archive, notices / archive.name)
    source = stage / "usr/lib"
    if NDK_HOST.endswith("-gnu"):
        source /= NDK_HOST
        for name in ("gcc-14-base", "zlib1g", "libzstd1"):
            shutil.copyfile(
                stage / "usr/share/doc" / name / "copyright", notices / name
            )
        shutil.copyfile("/usr/share/common-licenses/GPL-3", notices / "GPL-3")
    lib = toolchain / "lib"
    for name in ("libgcc_s.so.1", "libstdc++.so.6", "libz.so.1", "libzstd.so.1"):
        shutil.copyfile(source / name, lib / name)
    # DT_RUNPATH on the executables does not cover libstdc++'s own imports.
    subprocess.run(
        ["patchelf", "--set-rpath", "$ORIGIN", lib / "libstdc++.so.6"], check=True
    )
    (notices / "README.txt").write_text(
        "AOSStudio adjusted the libstdc++ search path for relocation.\n"
        + "".join(f"{info['url']} {info['sha256']}\n" for info in packages.values())
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble the source-built NDK.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-package", type=Path)
    parser.add_argument("--host-llvm", type=Path)
    parser.add_argument("abis", nargs="*")
    args = parser.parse_args()
    if args.base_package is not None and args.host_llvm is not None:
        assemble_from_base(args.output, args.base_package, args.host_llvm)
    elif args.abis:
        assemble(args.output, args.abis)
    else:
        parser.error("Specify target ABIs or a base package with native host LLVM")
    host = WINDOWS_TOOLCHAIN.name if NDK_HOST.endswith("-windows") else HOST
    toolchain = args.output / "toolchains/llvm/prebuilt" / host
    header = (toolchain / "sysroot/usr/include/android/ndk-version.h").read_text()
    for field, value in zip(
        ("MAJOR", "MINOR", "BUILD"), REVISION.split("."), strict=True
    ):
        if f"#define __NDK_{field}__ {value}" not in header.splitlines():
            raise ValueError(f"Unexpected {field} in ndk-version.h for NDK {REVISION}")
    if "-linux-" in NDK_HOST:
        install_linux_runtime(toolchain)


if __name__ == "__main__":
    main()
