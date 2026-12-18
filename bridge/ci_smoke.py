"""End-to-end smoke test: run a short benchmark through the bridge against a real Dynamo.

Used by CI on Linux and Windows. It starts run_benchmark.py (which listens for Dynamo),
then starts Dynamo pointed at it, and checks that a real run produced I/O.

    python ci_smoke.py --dynamo ../build/bin/dynamo --layout layout-linux-x86_64.json --mount /
    python ci_smoke.py --dynamo ..\\build\\bin\\Release\\dynamo.exe --layout layout-windows-x64.json --mount C:
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dynamo", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--mount", required=True)
    ap.add_argument("--duration", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=240)
    a = ap.parse_args()

    out_json = os.path.join(tempfile.mkdtemp(), "result.json")
    bench = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "run_benchmark.py"),
         "--layout", a.layout, "--mount", a.mount, "--size-mb", "64",
         "--duration", str(a.duration), "--ramp", "1", "--json", out_json],
        cwd=HERE)
    time.sleep(2)  # let it start listening on port 1066
    dynamo = subprocess.Popen([os.path.abspath(a.dynamo), "-i", "127.0.0.1", "-m", "127.0.0.1"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        bench_rc = bench.wait(timeout=a.timeout)
    except subprocess.TimeoutExpired:
        bench.kill()
        bench_rc = "timeout"
    try:
        dyn_out, _ = dynamo.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        dynamo.kill()
        dyn_out, _ = dynamo.communicate()
    print("----- Dynamo output (last 40 lines) -----")
    print("\n".join(dyn_out.splitlines()[-40:]))
    print(f"----- run_benchmark exit: {bench_rc}, Dynamo exit: {dynamo.returncode} -----")

    if bench_rc != 0 or not os.path.exists(out_json):
        print("FAIL: the benchmark did not complete")
        return 1
    with open(out_json) as f:
        res = json.load(f)["results"]
    print(json.dumps(res, indent=2))
    if res["iops"] <= 0 or res["errors"]:
        print("FAIL: no I/O was measured, or Dynamo reported errors")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
