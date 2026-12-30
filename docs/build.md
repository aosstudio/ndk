# Build the NDK

## Select a revision

By default the build uses r28c. Set `NDK_VERSION` for the entire build, including fetch, host LLVM, Windows source preparation and verification. For example, on Debian x86-64 with the dependencies below, build and verify r28 with these commands.

```sh
export NDK_VERSION=28.0.13004108
make fetch
make build JOBS="$(nproc)"
make verify
```

Use `unset NDK_VERSION` to return to r28c. Both ZIPs can coexist in `out/dist/`. The build shares the LLVM source archive, 50 identical patches, Bionic and platform symbol maps from [the common lock](../locks/common.json). The same lock also pins Linux runtimes, Windows build tools and AGP verification inputs. Each release pins its NDK sources, headers, runtimes, LLVM version and additional patches separately.

| Release | Revision and lock | Clang sources and patches | LLVM version |
| --- | --- | --- | --- |
| [r28c](https://android.googlesource.com/platform/manifest/+/12d7cc5b3c9a1b0e66ad7781a7a0898d65e7961a/default.xml) | [28.2.13676358](../locks/28.2.13676358.json) | [r530567e](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+/bcc4cf4001bbf1b4a1c21a67d0bb6438d3a43d1e/clang-r530567e/clang_source_info.md) | 19.0.1 |
| [r28](https://android.googlesource.com/platform/manifest/+/50b1463b22f4ddde16f63dd0f6e8e81655ce5278/default.xml) | [28.0.13004108](../locks/28.0.13004108.json) | [r530567c](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+/866b00f239c959dc9d67c007dcd4cfd0af968a6b/clang-r530567c/clang_source_info.md) | 19.0.0 |

## Shared Android files

Build the Debian x86-64 NDK first. It builds the Android sysroot stubs and startup objects and packages AOSP target runtimes for all five device ABIs. Each other host combines those files with its own LLVM tools. Use the Debian ZIP from the same source revision for `BASE_PACKAGE`.

The [upstream NDK build](https://android.googlesource.com/platform/ndk/+/805836ef53231ef86dd5fcc5652a1c28d74f4bc4/ndk/checkbuild.py) uses compiler-rt builtins and libunwind from `runtimes_ndk_cxx` and C++ libraries and configuration from `android_libc++/ndk`. Building libc++ against r28c's own startup objects changes the library shipped in APKs. The upstream runtime was linked with an earlier sysroot.

The compiler and linker use the sources and patches for the selected revision. Android targets use the corresponding reference build's `llvm.ident` string in ELF `.comment`. The host build does not enable PGO, BOLT, LTO or MLGO. The driver version, predefined version macro and DWARF producer retain the AOSStudio identity.

## Linux

Use a disk-backed checkout in Debian 13 for glibc or Alpine 3.24 for musl. Both support native builds on x86-64 and ARM64. Initialize `build-common` and `sdk` with `git submodule update --init`. The following commands build the Debian x86-64 package. Run the dependency installer as root inside the build container. Allow about 12 GiB of free disk space for the build and separate space for verification.

```sh
sh scripts/install-host-deps.sh host-llvm
sh scripts/install-host-deps.sh build
make build JOBS="$(nproc)"
```

For ARM64 or musl, install the host dependencies in the corresponding container and pass the Debian archive to the build.

```sh
make build BASE_PACKAGE=/path/to/aosstudio-ndk-28.2.13676358-x86_64-linux-gnu.zip JOBS="$(nproc)"
```

Linux assembly uses `patchelf` and the distribution packages pinned in the `linux_runtime` section of [the common lock](../locks/common.json). The host LLVM tools load libgcc, libstdc++, zlib and Zstandard from the adjacent `lib` directory. Their notices live under the host toolchain’s `licenses/linux-runtime`. Only the target sysroot, Android runtimes and selected wrappers are reused from the base toolchain, so its Linux libraries are never copied to another host.

The build downloads its pinned inputs to `out/inputs/`. Run `make fetch` to cache them independently. The source lock records SHA-256 for files and stable archives. For Gitiles generated archives it records a digest over file paths, permissions, contents and symlink targets. Each host builds its compiler and linker. Debian assembles the shared Android files. The public sysroot headers come from the pinned upstream header tree. The release manifest commit supplies the build and ZIP timestamp. The build remaps local compiler paths, and the ZIP gives executable files mode `0755` and all other files mode `0644`. The ZIP includes upstream notices. The source lock is recorded in the repository revision linked from the release.

The output is `out/dist/aosstudio-ndk-<revision>-<host-triplet>.zip`. The host triplet comes from the build environment. Set `NDK_HOST` to assert the ABI when using a container. Nightly publishes each ZIP under its original filename. All four Linux packages use the r28 SDK layout's `toolchains/llvm/prebuilt/linux-x86_64` path for CMake and AGP compatibility. The binaries in that path are native to the host named in the ZIP filename. Intermediate files stay in the work directory printed by the build.

## macOS

Use Xcode 27.2, Python 3.13 or later, CMake, Ninja, GNU Make (`gmake`), jq and Zstandard. Run the build from a disk-backed checkout. On Apple Silicon, setting `NDK_HOST=x86_64-macos` cross-compiles host LLVM with native TableGen tools. Verification of the Intel package uses Rosetta.

```sh
export BASE_PACKAGE=/path/to/aosstudio-ndk-28.2.13676358-x86_64-linux-gnu.zip
gmake build JOBS="$(sysctl -n hw.logicalcpu)"
gmake host-llvm NDK_HOST=x86_64-macos JOBS="$(sysctl -n hw.logicalcpu)"
gmake build NDK_HOST=x86_64-macos HOST_LLVM=out/host-llvm-x86_64-macos.tar.zst
```

Both macOS packages use `toolchains/llvm/prebuilt/darwin-x86_64`, the path expected by r28 CMake, AGP and ndk-build. Each archive contains LLVM executables for the architecture identified by its filename. The deployment target is macOS 12. The build uses the SDK's zlib for host LLVM on macOS. Zstandard compresses the separate host LLVM cache archive.

## Select GitHub Actions build targets

Run **Build** manually to choose an NDK version and host ABIs. It selects `28.2.13676358` and `x86_64-linux-gnu` by default. To build another subset, change the selected ABIs or choose `all` to build all eight. By default, Build prepares one Debian base for the selected hosts. Windows verification retries reuse the uploaded ZIPs and skip the base build when no Unix hosts are selected. The two Windows jobs share the LLVM source archive prepared on Debian and build the host compiler on their respective native runners. A run on `main` updates the Nightly ZIPs for the selected version and ABIs once all of them pass verification. ZIPs for other ABIs and versions stay available on Nightly.

For a macOS-only run, enter the ID of a Build that uploaded the Debian x86-64 ZIP in `base_run`. The workflow checks the repository, branch, commit and NDK version before reusing the ZIP. Each macOS target builds LLVM, packages the NDK and verifies it on a single runner.

## Publish a versioned release

Run **Release** on `main` with the desired NDK `version` and a positive `build_revision`, starting at `1`. The workflow reads `locks/<version>.json`, checks the package metadata and version header in each of the eight Nightly ZIPs and publishes those files unchanged under `v<version>-<build_revision>`. For example, the first r28 release uses `v28.0.13004108-1`. Use a new build revision for changed contents.

## Reuse a host LLVM build

Install `zstd` to build the host compiler separately and pass its archive to the NDK build. This example runs on Debian x86-64. Other Unix hosts also require `BASE_PACKAGE`.

```sh
make host-llvm JOBS="$(nproc)"
make build HOST_LLVM=out/host-llvm-x86_64-linux-gnu.tar.zst JOBS="$(nproc)"
```

The archive contains the installed host tools and Clang resource headers. Builds look for a matching archive in the current branch’s draft Release first, then in the `main` draft. The workflow verifies the SHA-256 digest and checks the recorded host triplet, LLVM source, patches and build script before using an archive. If neither copy is usable, the workflow builds LLVM and saves it only to the current branch’s draft.

If a completed Build uploaded the LLVM artifact before its branch cache write failed, dispatch Build with that run ID in `host_llvm_run` to recover the artifact on the same branch. For a selected Windows ABI, the same input reruns verification of its uploaded NDK ZIP on the same branch. Windows verification retries do not publish Nightly assets.

## Windows

Use native LLVM-MinGW, CMake, Ninja and Python 3.13 or later, plus a Bash environment with GNU Make, patch, tar and flock. Set `ZLIB_ROOT` to a native static zlib installation containing `include/zlib.h` and `lib/libzs.a`. Run `make windows-llvm-source` on Debian to fetch and patch the locked LLVM sources and prepare the common source archive.

Transfer that archive to the Windows build machine. Run the following commands with Windows-native Python and the corresponding LLVM-MinGW binaries on `PATH`.

```sh
make host-llvm PYTHON=python.exe WINDOWS_LLVM_SOURCE=/path/to/windows-llvm-source.tar.gz
make build PYTHON=python.exe HOST_LLVM=out/host-llvm-x86_64-windows \
  BASE_PACKAGE=/path/to/aosstudio-ndk-28.2.13676358-x86_64-linux-gnu.zip
```

Use `out/host-llvm-aarch64-windows` on ARM64. Both Windows packages retain the `toolchains/llvm/prebuilt/windows-x86_64` path for CMake and AGP compatibility. Their compiler binaries match the architecture in the archive name. The Debian base supplies the Android headers and runtimes for the five device ABIs.

Use `ndk-build.cmd` from an NDK directory without spaces. It requires native GNU Make as `mingw32-make.exe` and Python on `PATH`. Set `NDK_HOST_MAKE` and `NDK_HOST_PYTHON` to select the executables.

## Verify the ZIP

On Linux, use a verification container with Bubblewrap user namespaces available. Run the dependency installer as root inside it:

```sh
sh scripts/install-host-deps.sh verify
make verify
```

On macOS, run `gmake verify` with Python matching the NDK architecture. CI uses Xcode 27.2 on the `xcode-27` runner. macOS verification uses the system sandbox and checks the Mach-O architecture and minimum deployment version.

On Windows, run `make verify PYTHON=python.exe` with native GNU Make and Ninja on `PATH`. To reuse prepared tools, set `SDK_INPUTS` to the SDK input directory containing `jdk`, `manager` and `gradle`. Windows verification checks the host executable architecture and installs the SDK and NDK in separate steps to limit peak disk usage.

Initialize the submodules with `git submodule update --init` before verification. The SDK submodule supplies the installer and the locks for individual SDK packages, JDK, Gradle and AGP. The verifier builds a local repository from the four SDK ZIPs and the candidate NDK ZIP, then uses SDK Manager to install the NDK in its standard side-by-side directory. Linux verification checks the host toolchain's ELF architecture and loader and applies the x86-64 ISA baseline check on x86-64. CMake builds all five Android target ABIs with both shared and static libc++. AGP and `ndk-build` build an x86-64 JNI APK in a network-isolated sandbox. The APK check covers its v2 signature, JNI symbol, C++ runtime, and 16 KiB page alignment. All hosts use the Maven dependencies from the pinned AGP build and strict Gradle dependency verification.

The CMake verification also feeds a native crash frame to the installed `ndk-stack` launcher. It checks that a matching ELF build ID resolves to the JNI function and source line and that a stale build ID produces a warning without a second symbolized frame. This check uses the x86-64 debug library and requires no emulator.

## Package coverage

The [upstream r28c ndk-stack implementation](https://android.googlesource.com/platform/ndk/+/805836ef53231ef86dd5fcc5652a1c28d74f4bc4/ndkstack.py) ships as a Python application under `prebuilt/<host>/bin`. The launcher uses the host Python interpreter. The application locates the matching LLVM tools inside the NDK, independently of the system LLVM installation.

The supported native API range is 21–35 for `armeabi-v7a`, `arm64-v8a`, `x86` and `x86_64`. Experimental `riscv64` targets API 35. The `ndk-build` launcher uses the host's GNU Make and Python 3. Set `NDK_HOST_PYTHON=python3` when the host provides Python only as `python3`. This package focuses on C/C++ application builds and excludes LLDB, sanitizer runtimes and the API-specific static platform archives.
