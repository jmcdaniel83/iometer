# Build system

This fork builds Dynamo with **CMake** on Linux and Windows. On Windows, CMake generates
a Visual Studio solution, so Visual Studio stays the Windows compiler and IDE; CMake is
just the one place the build rules live.

The older build files are still in the tree. Nothing uses them any more except the
classic Iometer GUI and its installer (see [Legacy build files](#legacy-build-files)).
This page records what each one is and what has to happen before it can be deleted.

## Building

Requirements:

- **Linux:** a C++ compiler, CMake 3.16+, and `libaio-dev` (`sudo apt install libaio-dev`).
- **Windows:** Visual Studio 2022 or later with the "Desktop development with C++"
  workload **and the MFC component** (Dynamo still includes MFC headers; see
  [Known follow-ups](#known-follow-ups)).

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
```

Binaries go to `build/bin` (`build/bin/Release` with Visual Studio):

| Target | What it is |
|---|---|
| `dynamo` / `dynamo.exe` | The load generator, built from `src/` |
| `iometer-layout` | Prints the byte layout of Dynamo's protocol structs as JSON for the Python bridge (`bridge/layout.cpp`) |

In Visual Studio you can also open the repository folder directly (File › Open › Folder);
it reads `CMakeLists.txt` without generating a solution first.

### Options

| Option | Default | Meaning |
|---|---|---|
| `DYNAMO_REQUIRE_ADMIN` | `ON` | Windows only: embed a manifest that asks for administrator rights when `dynamo.exe` starts. Needed to test raw disks; turn off to test files on drives you can already write to. |

### Platform settings

All `IOMTR_*` defines and compiler settings are in the `iometer_platform` interface
target in `CMakeLists.txt`. Both `dynamo` and `iometer-layout` use it, which is what
keeps the bridge's layout file in step with Dynamo. Change settings there, never on one
target only.

Differences from the old build files, on purpose:

- **Windows minimum version** is Windows 7 (`_WIN32_WINNT=0x0601`); the old project used
  `WINVER=0x0502` (XP / Server 2003). Only `_WIN32_WINNT` is set; `SDKDDKVer.h` derives
  `WINVER` from it. Setting both separately made MFC define some structs twice.
- **Linux** builds with `-fno-strict-aliasing`. `src/IOCommon.h` type-puns pointers,
  which the old makefile's `-O` tolerated but `-O2`/`-O3` may miscompile.
- **`Pulsar.rc`** (version info and icon in `dynamo.exe`) is not compiled yet, because it
  includes MFC's `afxres.h`.

## Continuous integration

`.github/workflows/build.yml` runs on every push and pull request:

| Job | Steps |
|---|---|
| Linux x86-64 | Build → generate `bridge/layout-linux-x86_64.json` → fail if it differs from the committed file → 5-second benchmark through the bridge (`bridge/ci_smoke.py`) → upload `dynamo` and the layout |
| Windows x64 | Build with Visual Studio → generate `bridge/layout-windows-x64.json` and print it in the log → 5-second benchmark on `C:` → upload `dynamo.exe` and the layout |

If a change alters a protocol struct, the Linux job fails until the regenerated
`bridge/layout-linux-x86_64.json` is committed. Regenerate it with:

```sh
./build/bin/iometer-layout > bridge/layout-linux-x86_64.json
```

As of the first green run, the Windows and Linux layouts are identical.

## Legacy build files

None of these are used by the CMake build or CI.

| Path | Builds | Still needed by | Safe to remove when |
|---|---|---|---|
| `src/Makefile-Linux.x86_64`, `src/Makefile-Linux.i386` | Dynamo on Linux | Nothing | Now. CMake covers both CPUs. |
| `src/Makefile-Linux.ia64`, `.ppc`, `.xscale` | Dynamo on Itanium, PowerPC, XScale Linux | Nothing that is tested | Now, unless one of those CPUs should be supported again. CMake stops with an error on them; the per-CPU defines are in these files if they are ever needed. |
| `src/Makefile-OSX.i386`, `src/Makefile-OSX.ppc` | Dynamo on macOS (Intel and PowerPC) | Nothing | When macOS is added to `CMakeLists.txt` (it needs `IOManagerOSX.cpp` and `IOPerformanceOSX.cpp` and the OSX defines from these files), or if macOS is dropped. |
| `src/Makefile-Solaris.i386`, `src/Makefile-Solaris.sparc` | Dynamo on Solaris | Nothing | Now, unless Solaris support is wanted. |
| `src/Makefile-NetWare.i386` | Dynamo on NetWare | Nothing | Now. NetWare is discontinued. |
| `src/msvs11/Dynamo.vcxproj`, `Dynamo.sln`, `Dynamo.vcxproj.filters` | Dynamo with Visual Studio 2012 | Nothing | Now. CMake replaces it. |
| `src/msvs11/Iometer.vcxproj`, `Iometer.sln`, `Iometer.vcxproj.filters`, `Combined.sln` | **The classic Iometer GUI** (MFC) | The old GUI; `misc/Installer/Iometer.nsi` | When the new UI replaces the old GUI, or when the GUI is added to CMake as a Windows-only target. Update the installer first (next row). |
| `misc/Installer/Iometer.nsi` | Windows installer (NSIS) | Releases of the old GUI | Not removable: it **packages files from `src/msvs11/Release/...`**. Point it at `build/bin/Release/` before deleting `src/msvs11`, or replace it when the new UI has its own installer. |
| `src/msvc9/` | Both programs with Visual Studio 2008 | Nothing | Now. Superseded by `src/msvs11`, then CMake. |
| `src/dirs`, `src/Galileo/sources` + `makefile`, `src/Pulsar/sources` + `makefile` | Both programs with the old Windows DDK (`build.exe`) | Nothing | Now. The DDK build system is long retired. |
| `src/iomtr_kstat/` | Optional Linux kernel module for CPU and network counters | Only Linux 2.4/2.6 kernels | Now for modern systems: Dynamo uses it only if `/dev/iomtr_kstat` exists, and otherwise reads `/proc`. Not a build file, but it builds with its own makefiles against 2.4/2.6 kernel headers. |
| `docs/Docbook/Makefile` | The user guide from DocBook sources | The PDF/HTML manual | Keep. Not part of the program build. |

Text that still describes the old build: `INSTALL.txt` and section 2.1 of `DEVGUIDE.txt`.
Update or trim them when the matching files above are removed.

## Known follow-ups

- **Remove MFC from Dynamo.** `src/StdAfx.h` pulls MFC headers into every file, but Dynamo
  uses only one MFC class: a `CString` in the network-share code in `src/IOManagerWin.cpp`.
  Replacing it with a plain `char` buffer lets Windows builds work without Visual Studio's
  MFC component, and is a step toward a MinGW build if that is ever wanted.
- **Build `Pulsar.rc`.** Replace `afxres.h` with `winres.h`, then add it to the Windows
  sources in `CMakeLists.txt` so `dynamo.exe` gets its version info and icon.
- **macOS.** Add it to `CMakeLists.txt` (see the OSX makefiles) and a macOS CI job.
