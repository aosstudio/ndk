# AOSStudio NDK

AOSStudio NDK provides source-built Clang and LLD, Android sysroots and AOSP target runtimes for CMake and ndk-build. The [build instructions](docs/build.md) cover r28c (the default) and r28.

| Release | SDK package | Clang and LLD |
| --- | --- | --- |
| r28c | `ndk;28.2.13676358` | 19.0.1 |
| r28 | `ndk;28.0.13004108` | 19.0.0 |

You can install both revisions under the same SDK root. Set `ndkVersion = "28.0.13004108"` in the app module’s `android` block to select r28, or use `"28.2.13676358"` for r28c.

Android ELF files carry the selected release’s compiler identification in `.comment` for reproducible builds. Its optimization tags describe the reference compiler. Use `clang --version` to identify the installed host compiler.

## Host targets

- `x86_64-linux-gnu` (glibc 2.38 or later)
- `x86_64-linux-musl`
- `aarch64-linux-gnu` (glibc 2.38 or later)
- `aarch64-linux-musl`
- `aarch64-macos`
- `x86_64-macos`
- `x86_64-windows`
- `aarch64-windows`

The macOS packages support macOS 12 or later.

## Symbolize an Android native crash

Use the unstripped libraries from the exact build and device ABI that produced the crash. Keep the line of asterisks that starts the Android crash dump. For an AGP CMake build, the symbols are usually under `build/intermediates/cxx/<variant>/<hash>/obj/<abi>` in the app module.

```sh
"$ANDROID_NDK_HOME/ndk-stack" -sym "$SYMBOL_DIR" -dump crash.txt
```

Set `SYMBOL_DIR` to the directory containing the unstripped `.so` files. Omit `-dump` to read from standard input. On Windows, use `ndk-stack.cmd`. The launcher uses `python3` on Linux and macOS and `python` on Windows. Set `NDK_HOST_PYTHON` to the path of a Python 3 interpreter to override this choice.

The NDK supplies `llvm-symbolizer` and `llvm-readelf`. If a frame reports a mismatched build ID, retrieve the symbols from the matching build before relying on source locations.

[LICENSE](LICENSE) covers this repository's code and verification fixtures. The toolchain and sysroot retain their upstream licenses and notices.
