# Iometer without the old GUI — prototype bridge

Drives an **unmodified Dynamo** (Iometer's load generator) from Python, replacing the
Windows-only MFC GUI's networking. This is the backend a new UI would sit on.

## Files

| File | What it is |
|---|---|
| `dynamo_bridge.py` | The bridge: login, list drives, add workers, set workloads and targets, prepare test files, start/stop, live and final results |
| `run_benchmark.py` | Command-line runner for one test, printing per-second numbers (what the Live run screen would show) |
| `layout.cpp` | Prints the exact byte layout of Dynamo's protocol structs as JSON, from Dynamo's own headers |
| `layout-linux-x86_64.json` | Output of `layout.cpp` for the Linux x86-64 Dynamo build |

## Quick start (Linux)

```sh
# build Dynamo (needs libaio-dev), from the repository root
make -C src -f Makefile-Linux.x86_64 dynamo

# generate the layout for that build (same flags as the Makefile)
cd bridge
g++ -D_GNU_SOURCE -DIOMTR_OSFAMILY_UNIX -DIOMTR_OS_LINUX -DIOMTR_CPU_X86_64 \
    -DIOMTR_SETTING_GCC_M64 -D_FILE_OFFSET_BITS=64 -DNOMINMAX \
    -DUSE_NEW_DISCOVERY_MECHANISM -DFORCE_STRUCT_ALIGN -DIOMTR_SETTING_LINUX_LIBAIO \
    -I ../src layout.cpp -o layout && ./layout > layout-linux-x86_64.json

# terminal 1
python3 run_benchmark.py --mount / --size-mb 256 --block 4096 --reads 70 --random 100 --qd 8
# terminal 2
../src/dynamo -i 127.0.0.1 -m 127.0.0.1
```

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

Windows builds of Dynamo don't define `FORCE_STRUCT_ALIGN`, which adds padding bytes to
`Data_Message`, `Target_Results` and others. Don't hard-code offsets: compile `layout.cpp`
with the Windows build's flags (MSVC) to get `layout-windows-x64.json`, and pick the file
by the `Data_Message` size seen at login.

## Known gaps

- With the "fresh random data" write pattern (the default here), an unpatched Dynamo
  crashes on shutdown after reporting results. The fix is on the
  `fix/full-random-write-buffer-free` branch; or use `--pattern reused`.

- Disk targets only; network (TCP) workers need the client/server pairing that
  `Worker::SetTargets` does.
- One Dynamo at a time; the old GUI's "cycling" test types (sweeps) aren't implemented.
- No version check yet: the real GUI refuses a Dynamo whose version code doesn't match.
