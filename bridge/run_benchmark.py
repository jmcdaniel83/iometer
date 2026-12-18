"""Run one Iometer benchmark through an unmodified Dynamo, with no Windows GUI.

Start this first, then start Dynamo pointing at this machine:
    python3 run_benchmark.py --mount / --size-mb 256 --block 4096 --reads 70 --random 100
    ./dynamo -i 127.0.0.1 -m 127.0.0.1

Only filesystem targets are allowed: Dynamo writes a test file (iobw.tst) at the root
of that filesystem and leaves the rest of it alone. Raw drives are refused on purpose,
because testing one overwrites everything on it.
"""
import argparse
import json
import sys
import time

from dynamo_bridge import AccessLine, DynamoBridge


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layout", default="layout-linux-x86_64.json")
    ap.add_argument("--mount", default="/", help="filesystem to test, as Dynamo lists it (e.g. / or D:\\)")
    ap.add_argument("--size-mb", type=int, default=256, help="size of the test file")
    ap.add_argument("--block", type=int, default=4096, help="bytes per I/O")
    ap.add_argument("--reads", type=int, default=70, help="percent reads")
    ap.add_argument("--random", type=int, default=100, help="percent random")
    ap.add_argument("--qd", type=int, default=8, help="queue depth per worker")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--ramp", type=int, default=3, help="warm-up seconds (not counted)")
    ap.add_argument("--duration", type=int, default=10, help="measured seconds")
    ap.add_argument("--pattern", choices=["repeating", "reused", "fresh"], default="fresh",
                    help="data written: repeating bytes, a reused random buffer, or fresh random data")
    ap.add_argument("--json", help="write the final results to this file")
    a = ap.parse_args()
    if a.size_mb <= 0:
        ap.error("--size-mb must be positive (0 would mean 'fill the whole filesystem')")

    print("Waiting for Dynamo to log in on port 1066...", flush=True)
    b = DynamoBridge.listen(a.layout)
    i = b.info
    print(f"Connected: {i['name']} (Dynamo {i['version']}, {i['cpus']} CPUs)")
    try:
        disks, _, _ = b.report_targets()
        # Linux names look like '/mnt/data [ext4]'; Windows ones start with the drive
        # letter, e.g. 'C: "Windows"'. Match the part before the decoration.
        def base_name(n: str) -> str:
            return n.split(" [")[0].split(' "')[0].strip()
        want = a.mount.rstrip("\\") if len(a.mount) > 1 else a.mount
        fs = [d for d in disks if base_name(d.name).rstrip("\\") == want]
        if not fs:
            print("No filesystem called", a.mount, "- Dynamo sees:")
            for d in disks:
                print("   ", d.name)
            return 1
        target = fs[0]
        if target.type != b.L.c["LogicalDiskType"]:
            print("Refusing to test", target.name, "- it is not a filesystem")
            return 1
        print(f"Target: {target.name}  (test file {a.size_mb} MB)")

        b.add_workers(a.workers)
        workload = [AccessLine(size=a.block, reads=a.reads, random=a.random)]
        for w in range(a.workers):
            b.set_access(w, workload, name=f"{a.block}B {a.reads}%R {a.random}%rand")
            b.set_targets(w, [target], queue_depth=a.qd, test_size_mb=a.size_mb, seed=1000 + w,
                          data_pattern={"repeating": 0, "reused": 1, "fresh": 2}[a.pattern])

        if not target.ready:
            print("Creating the test file...", flush=True)
            t0 = time.time()
            b.prepare_disks()
            print(f"  done in {time.time() - t0:.1f} s")

        b.start()
        print(f"Warming up for {a.ramp} s...", flush=True)
        time.sleep(a.ramp)
        b.record_on()
        b.update()  # start the per-second deltas from here
        print(f"Measuring for {a.duration} s")
        print(f"  {'t':>3}  {'IOPS':>10}  {'MB/s':>8}  {'avg ms':>7}  {'max ms':>7}  {'CPU':>5}")
        for sec in range(1, a.duration + 1):
            time.sleep(1)
            t = b.update().totals()
            print(f"  {sec:>3}  {t['iops']:>10,.0f}  {t['mb_per_s']:>8.1f}  {t['avg_ms']:>7.3f}  "
                  f"{t['max_ms']:>7.2f}  {t['cpu_percent']:>4.0f}%", flush=True)
        b.record_off()
        b.stop()
        final = b.results().totals()
        print("\nWhole run:")
        print(f"  {final['iops']:,.0f} IOPS ({final['read_iops']:,.0f} read / {final['write_iops']:,.0f} write)")
        print(f"  {final['mb_per_s']:.1f} MB/s")
        print(f"  {final['avg_ms']:.3f} ms average latency, {final['max_ms']:.2f} ms worst")
        print(f"  {final['cpu_percent']:.0f}% CPU, {final['errors']} errors, {final['seconds']:.1f} s measured")
        if a.json:
            with open(a.json, "w") as f:
                json.dump({"settings": vars(a), "dynamo": i, "results": final}, f, indent=2)
        return 0
    finally:
        b.close()


if __name__ == "__main__":
    sys.exit(main())
