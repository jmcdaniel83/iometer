# Iometer without the old GUI — prototype bridge

Drives an **unmodified Dynamo** (Iometer's load generator) from Python, replacing the
Windows-only MFC GUI's networking. This is the backend a new UI would sit on.

## Files

| File | What it is |
|---|---|
| `dynamo_bridge.py` | The bridge: login, list drives, add workers, set workloads and targets, prepare test files, start/stop, live and final results |
| `run_benchmark.py` | Command-line runner for one test, printing per-second numbers (what the Live run screen would show) |
| `ci_smoke.py` | Runs a 5-second benchmark end to end (bridge + real Dynamo); used by CI |
| `layout.cpp` | Prints the exact byte layout of Dynamo's protocol structs as JSON, from Dynamo's own headers |
| `layout-linux-x86_64.json` | Output of `layout.cpp` for the Linux x86-64 Dynamo build |

## Quick start

Build Dynamo and the layout generator with CMake (Linux needs `libaio-dev`;
Windows needs Visual Studio 2022 with the C++ workload):

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
```

Binaries land in `build/bin` (`build/bin/Release` with Visual Studio). Generate the
layout for that build, then run a test:

```sh
cd bridge
../build/bin/iometer-layout > layout-linux-x86_64.json   # Windows: layout-windows-x64.json

# terminal 1
python3 run_benchmark.py --mount / --size-mb 256 --block 4096 --reads 70 --random 100 --qd 8
# terminal 2
../build/bin/dynamo -i 127.0.0.1 -m 127.0.0.1
```

On Windows use `--mount C:` (or any drive letter) and `dynamo.exe`, which asks for
administrator rights when it starts. `ci_smoke.py` does both steps in one go; CI runs it
on Linux and Windows for every push.

`run_benchmark.py` only tests filesystems: Dynamo writes a test file called `iobw.tst`
at the root of that filesystem and does not touch anything else. Delete it afterwards
if you want the space back. Raw drives are refused on purpose.

## Protocol in one screen

Dynamo connects to the GUI on TCP 1066 and sends `LOGIN` + a `Data_Message` holding
`Manager_Info` (name, version, CPU count, timer resolution, callback address). The GUI
replies `LOGIN_OK` and connects back to the callback address; everything else uses that
connection.

Commands are an 8-byte `Message {int purpose; int data;}`. Data travels as a
`Data_Message`, which is always the full struct size (888,840 bytes on Linux x86-64)
however little it holds. Structs are packed and little-endian.

The test sequence the old GUI uses (`GalileoView::Go`, `StartTest`, `StopTest`):

1. `ADD_WORKERS n` → reply
2. per worker: `SET_ACCESS w` + Test_Spec → reply; `SET_TARGETS w` + Target_Specs → reply + echo
3. if any target isn't ready: `PREP_DISKS` → reply once test files exist
4. `START` → reply, `BEGIN_IO` → reply
5. wait for the warm-up, then `RECORD_ON` (no reply)
6. every update: `REPORT_UPDATE` → manager results + one Worker_Results per active worker
7. `RECORD_OFF` → reply, `STOP` → reply, `REPORT_RESULTS` → same shape as step 6
8. `EXIT MANAGER`

## Layout differs between builds

Struct sizes can differ between platforms and compilers (for example `long` is 4 bytes on
Windows and 8 on Linux). Don't hard-code offsets: CMake builds `iometer-layout` with
exactly the same settings as Dynamo, so its JSON always matches the Dynamo next to it.

## Known gaps

- With the "fresh random data" write pattern (the default here), an unpatched Dynamo
  crashes on shutdown after reporting results. The fix is on the
  `fix/full-random-write-buffer-free` branch; or use `--pattern reused`.

- Disk targets only; network (TCP) workers need the client/server pairing that
  `Worker::SetTargets` does.
- One Dynamo at a time; the old GUI's "cycling" test types (sweeps) aren't implemented.
- No version check yet: the real GUI refuses a Dynamo whose version code doesn't match.
