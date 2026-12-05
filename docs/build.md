# Build the Linux x86-64 NDK

Use Debian 13 x86-64 with a disk-backed checkout and initialize `build-common` with `git submodule update --init`. Enable Debian Backports for Clang 21. The build needs Python 3.13 or later, the host C/C++ development files, CMake, Ninja, curl, jq, patch, and the zlib and zstd development packages. Allow about 12 GiB of free disk space for the build and separate space for verification.

```sh
sudo apt-get install build-essential clang-21/trixie-backports cmake curl jq libzstd-dev ninja-build patch zlib1g-dev
make build JOBS="$(nproc)"
```

The build downloads its pinned inputs to `out/inputs/`. Run `make fetch` to cache them independently. The source lock records SHA-256 for files and stable archives. For Gitiles generated archives it records a digest over file paths, permissions, contents and symlink targets. The compiler, linker, runtime libraries and link stubs are built locally. The public sysroot headers come from the pinned upstream header tree. The release manifest commit supplies the build and ZIP timestamp. The build remaps local compiler paths, and the ZIP gives executable files mode `0755` and all other files mode `0644`. The ZIP includes upstream notices. The source lock is recorded in the repository revision linked from the release.

The output is `out/dist/aosstudio-ndk-28.2.13676358-x86_64-linux-gnu.zip`. Nightly publishes it under the same filename. The compiler remains in the SDK layout's `toolchains/llvm/prebuilt/linux-x86_64` directory. Intermediate files stay in the work directory printed by the build.

## Reuse a host LLVM build

Install `zstd` to build the host compiler separately and pass its archive to the NDK build.

```sh
make host-llvm JOBS="$(nproc)"
make build HOST_LLVM=out/host-llvm-x86_64-linux-gnu.tar.zst JOBS="$(nproc)"
```

The archive contains the installed host tools and Clang resource headers. The NDK build checks the recorded LLVM source, patch and build-script inputs before building the sysroot and Android runtimes. A branch can reuse the archive from its draft Release across builds. Remove its `host-llvm-x86_64-linux-gnu.tar.zst` asset to rebuild after changing the host toolchain, LLVM sources or build options.

If a completed Build uploaded the LLVM artifact before its branch cache write failed, dispatch Build with that run ID in `host_llvm_run` to recover the artifact on the same branch.

## Verify the ZIP

Install Bubblewrap with user namespaces available, along with CMake, Ninja and GNU Make. Run:

```sh
make verify
```

Verification adds the ZIP to a scratch SDK repository and installs it in the standard side-by-side NDK directory. It checks the host tools' x86-64 ELF baseline, builds CMake fixtures for all packaged ABIs with both shared and static libc++, then builds an x86-64 JNI APK with AGP and `ndk-build` inside a network-isolated sandbox. The APK check covers its v2 signature, JNI symbol, C++ runtime, and 16 KiB page alignment. The verification lock pins the AOSStudio SDK, JDK and AGP Nightlies by SHA-256.

## Package coverage

The supported native API range is 21–35 for `armeabi-v7a`, `arm64-v8a`, `x86` and `x86_64`. Experimental `riscv64` targets API 35. The `ndk-build` launcher uses the host's GNU Make and Python 3. Set `NDK_HOST_PYTHON=python3` when the host provides Python only as `python3`. This package focuses on C/C++ application builds and excludes LLDB, sanitizer runtimes and the API-specific static platform archives.
