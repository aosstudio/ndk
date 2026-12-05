# Build the Linux NDK

Use a disk-backed checkout in Debian 13 for glibc or Alpine 3.24 for musl. Both support native builds on x86-64 and ARM64. Initialize `build-common` with `git submodule update --init`. Run the dependency installer as root inside the build container. Allow about 12 GiB of free disk space for the build and separate space for verification.

```sh
sh scripts/install-host-deps.sh host-llvm
make build JOBS="$(nproc)"
```

The build downloads its pinned inputs to `out/inputs/`. Run `make fetch` to cache them independently. The source lock records SHA-256 for files and stable archives. For Gitiles generated archives it records a digest over file paths, permissions, contents and symlink targets. The compiler, linker, runtime libraries and link stubs are built locally. The public sysroot headers come from the pinned upstream header tree. The release manifest commit supplies the build and ZIP timestamp. The build remaps local compiler paths, and the ZIP gives executable files mode `0755` and all other files mode `0644`. The ZIP includes upstream notices. The source lock is recorded in the repository revision linked from the release.

The output is `out/dist/aosstudio-ndk-28.2.13676358-<host-triplet>.zip`. The host triplet comes from the build environment. Set `NDK_HOST` to assert the ABI when using a container. Nightly publishes each ZIP under its original filename. All four Linux packages use the r28 SDK layout's `toolchains/llvm/prebuilt/linux-x86_64` path for CMake and AGP compatibility. The binaries in that path are native to the host named in the ZIP filename. Intermediate files stay in the work directory printed by the build.

## Reuse a host LLVM build

Install `zstd` to build the host compiler separately and pass its archive to the NDK build.

```sh
make host-llvm JOBS="$(nproc)"
make build HOST_LLVM=out/host-llvm-x86_64-linux-gnu.tar.zst JOBS="$(nproc)"
```

The archive contains the installed host tools and Clang resource headers. The NDK build checks the recorded host triplet, LLVM source, patch and build-script inputs before building the sysroot and Android runtimes. A branch can reuse each host archive from its draft Release across builds. Remove the matching `host-llvm-<host-triplet>.tar.zst` asset to rebuild after changing the host toolchain, LLVM sources or build options.

If a completed Build uploaded the LLVM artifact before its branch cache write failed, dispatch Build with that run ID in `host_llvm_run` to recover the artifact on the same branch.

## Verify the ZIP

Use a verification container with Bubblewrap user namespaces available. Run the dependency installer as root inside it:

```sh
sh scripts/install-host-deps.sh verify
make verify
```

Verification selects the SDK and JDK for the native host. It adds the ZIP to a scratch SDK repository and installs it in the standard side-by-side NDK directory. It checks the host toolchain's ELF architecture and loader and applies the x86-64 ISA baseline check on x86-64. CMake builds all five Android target ABIs with both shared and static libc++. AGP and `ndk-build` build an x86-64 JNI APK in a network-isolated sandbox. The APK check covers its v2 signature, JNI symbol, C++ runtime, and 16 KiB page alignment. The verification lock pins the SDK, JDK and AGP Nightlies by SHA-256.

## Package coverage

The supported native API range is 21–35 for `armeabi-v7a`, `arm64-v8a`, `x86` and `x86_64`. Experimental `riscv64` targets API 35. The `ndk-build` launcher uses the host's GNU Make and Python 3. Set `NDK_HOST_PYTHON=python3` when the host provides Python only as `python3`. This package focuses on C/C++ application builds and excludes LLDB, sanitizer runtimes and the API-specific static platform archives.
