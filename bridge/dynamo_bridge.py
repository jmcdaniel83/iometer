"""Talk to an unmodified Iometer Dynamo agent from Python.

This replaces the old Windows GUI's networking (Galileo's Manager/Worker classes).
Struct offsets come from a layout JSON produced by layout.cpp, compiled with the same
flags as the Dynamo build, so Linux and Windows builds each get the right layout.

Typical use:
    bridge = DynamoBridge.listen(layout_path)      # blocks until Dynamo logs in
    disks, _, _ = bridge.report_targets()
    bridge.add_workers(1)
    ...see run_benchmark.py for the full test sequence.
"""
from __future__ import annotations

import json
import socket
import struct
from dataclasses import dataclass, field


class Layout:
    def __init__(self, path: str):
        with open(path) as f:
            d = json.load(f)
        self.s = d["structs"]
        self.c = d["constants"]
        # Target type codes have the top bit set; older layouts from MSVC builds
        # stored them as negative numbers. Targets are read as unsigned, so match.
        for k, v in self.c.items():
            if k.endswith("Type"):
                self.c[k] = v & 0xFFFFFFFF

    def size(self, struct_name: str) -> int:
        return self.s[struct_name]["_size"]

    def off(self, struct_name: str, field_name: str) -> int:
        return self.s[struct_name][field_name]


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(min(1 << 20, n - len(buf)))
        if not chunk:
            raise ConnectionError("Dynamo closed the connection")
        buf += chunk
    return bytes(buf)


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode(errors="replace")


def _put_cstr(buf: bytearray, offset: int, text: str, max_len: int) -> None:
    raw = text.encode()[: max_len - 1]
    buf[offset: offset + max_len] = raw + b"\0" * (max_len - len(raw))


@dataclass
class Target:
    """A target as Dynamo reported it. `raw` is the exact Target_Spec bytes, echoed back
    when assigning it to a worker (the old GUI does the same)."""
    name: str
    type: int
    ready: bool
    sector_size: int
    raw: bytes = field(repr=False)


@dataclass
class AccessLine:
    """One line of a workload ("access specification")."""
    size: int            # bytes per I/O
    reads: int           # percent reads, 0-100
    random: int          # percent random, 0-100
    share: int = 100     # percent of all I/Os that use this line
    delay_ms: int = 0
    burst: int = 1
    align: int = 0       # 0 = align on the I/O size
    reply: int = 0       # network only


@dataclass
class TargetResult:
    name: str
    seconds: float
    reads: int
    writes: int
    bytes_read: int
    bytes_written: int
    errors: int
    avg_read_ms: float
    avg_write_ms: float
    max_read_ms: float
    max_write_ms: float

    @property
    def iops(self) -> float:
        return (self.reads + self.writes) / self.seconds if self.seconds else 0.0

    @property
    def mb_per_s(self) -> float:
        return (self.bytes_read + self.bytes_written) / self.seconds / 1e6 if self.seconds else 0.0

    @property
    def avg_ms(self) -> float:
        n = self.reads + self.writes
        if not n:
            return 0.0
        return (self.avg_read_ms * self.reads + self.avg_write_ms * self.writes) / n


@dataclass
class Snapshot:
    cpu_percent: float
    workers: list[list[TargetResult]]

    def totals(self) -> dict:
        all_t = [t for w in self.workers for t in w]
        secs = max((t.seconds for t in all_t), default=0.0)
        reads = sum(t.reads for t in all_t)
        writes = sum(t.writes for t in all_t)
        n = reads + writes
        return {
            "seconds": secs,
            "iops": n / secs if secs else 0.0,
            "read_iops": reads / secs if secs else 0.0,
            "write_iops": writes / secs if secs else 0.0,
            "mb_per_s": sum(t.bytes_read + t.bytes_written for t in all_t) / secs / 1e6 if secs else 0.0,
            "avg_ms": sum(t.avg_ms * (t.reads + t.writes) for t in all_t) / n if n else 0.0,
            "max_ms": max((max(t.max_read_ms, t.max_write_ms) for t in all_t), default=0.0),
            "errors": sum(t.errors for t in all_t),
            "cpu_percent": self.cpu_percent,
        }


class DynamoBridge:
    def __init__(self, layout: Layout, sock: socket.socket, info: dict):
        self.L = layout
        self.sock = sock
        self.info = info
        self.worker_count = 0
        self.active_workers: set[int] = set()

    # ---------- connection ----------
    @classmethod
    def listen(cls, layout_path: str, host: str = "127.0.0.1", port: int = 1066,
               timeout: float = 60.0) -> "DynamoBridge":
        L = Layout(layout_path)
        c = L.c
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(1)
        srv.settimeout(timeout)
        conn, _ = srv.accept()
        srv.close()
        conn.settimeout(timeout)

        purpose, version_code = struct.unpack("<ii", _recv_exact(conn, L.size("Message")))
        if purpose != c["LOGIN"]:
            raise RuntimeError(f"expected LOGIN, got {purpose:#x}")
        dm = _recv_exact(conn, L.size("Data_Message"))
        mi = L.off("Data_Message", "data")
        vlen, nlen = c["MAX_VERSION_LENGTH"], c["MAX_NETWORK_NAME"]
        names_off = mi + L.off("Manager_Info", "names")
        info = {
            "version": _cstr(dm[mi: mi + vlen]),
            "version_code": version_code,
            "name": _cstr(dm[names_off: names_off + nlen]),
            "callback_host": _cstr(dm[names_off + nlen: names_off + 2 * nlen]),
            "callback_port": struct.unpack_from("<H", dm, mi + L.off("Manager_Info", "port_number"))[0],
            "cpus": struct.unpack_from("<i", dm, mi + L.off("Manager_Info", "processors"))[0],
            "timer_resolution": struct.unpack_from("<d", dm, mi + L.off("Manager_Info", "timer_resolution"))[0],
        }
        conn.sendall(struct.pack("<ii", c["LOGIN"], c["LOGIN_OK"]))
        conn.close()

        sock = socket.create_connection((info["callback_host"], info["callback_port"]), timeout=timeout)
        return cls(L, sock, info)

    def close(self) -> None:
        try:
            self._send(self.L.c["EXIT"], self.L.c["MANAGER"])
        finally:
            self.sock.close()

    # ---------- low level ----------
    def _send(self, purpose: int, data: int) -> None:
        self.sock.sendall(struct.pack("<ii", purpose, data))

    def _recv(self) -> tuple[int, int]:
        return struct.unpack("<ii", _recv_exact(self.sock, self.L.size("Message")))

    def _new_data_msg(self, count: int = 0) -> bytearray:
        buf = bytearray(self.L.size("Data_Message"))
        struct.pack_into("<ii", buf, 0, len(buf), count)
        return buf

    def _recv_data(self) -> bytes:
        return _recv_exact(self.sock, self.L.size("Data_Message"))

    def _command(self, purpose: int, data: int | None = None) -> int:
        """Send a command that expects a one-message reply; return the reply's data field."""
        self._send(purpose, self.L.c["ALL_WORKERS"] if data is None else data)
        return self._recv()[1]

    # ---------- discovery ----------
    def report_targets(self) -> tuple[list[Target], list[Target], list[Target]]:
        """Return (disks, tcp_interfaces, vi_nics)."""
        L = self.L
        self._send(L.c["REPORT_TARGETS"], L.c["MANAGER"])
        groups = []
        ts = L.size("Target_Spec")
        base = L.off("Data_Message", "data")
        di = L.off("Target_Spec", "disk_info")
        for _ in range(3):
            dm = self._recv_data()
            count = struct.unpack_from("<i", dm, L.off("Data_Message", "count"))[0]
            items = []
            for i in range(count):
                raw = dm[base + i * ts: base + (i + 1) * ts]
                items.append(Target(
                    name=_cstr(raw[: L.c["MAX_NAME"]]),
                    type=struct.unpack_from("<I", raw, L.off("Target_Spec", "type"))[0],
                    ready=bool(struct.unpack_from("<i", raw, di + L.off("Disk_Spec", "ready"))[0]),
                    sector_size=struct.unpack_from("<i", raw, di + L.off("Disk_Spec", "sector_size"))[0],
                    raw=raw,
                ))
            groups.append(items)
        return groups[0], groups[1], groups[2]

    # ---------- setup ----------
    def add_workers(self, count: int) -> None:
        added = self._command(self.L.c["ADD_WORKERS"], count)
        if added != count:
            raise RuntimeError(f"Dynamo added {added} of {count} workers")
        self.worker_count += count

    def set_access(self, worker: int, lines: list[AccessLine], name: str = "workload") -> None:
        L = self.L
        if sum(l.share for l in lines) != 100:
            raise ValueError("access line shares must add up to 100")
        dm = self._new_data_msg(1)
        spec = L.off("Data_Message", "data")
        _put_cstr(dm, spec + L.off("Test_Spec", "name"), name, L.c["MAX_WORKER_NAME"])
        acc = spec + L.off("Test_Spec", "access")
        asz = L.size("Access_Spec")
        for i, l in enumerate(lines):
            struct.pack_into("<iiiiiIII", dm, acc + i * asz,
                             l.share, l.reads, l.random, l.delay_ms, l.burst, l.align, l.reply, l.size)
        if len(lines) < L.c["MAX_ACCESS_SPECS"]:
            struct.pack_into("<i", dm, acc + len(lines) * asz, L.c["IOERROR"])  # end marker
        self._send(L.c["SET_ACCESS"], worker)
        self.sock.sendall(dm)
        if not self._recv()[1]:
            raise RuntimeError(f"Dynamo rejected the workload for worker {worker}")

    def set_targets(self, worker: int, targets: list[Target], *, queue_depth: int = 1,
                    test_size_mb: int = 0, data_pattern: int | None = None, seed: int = 1) -> None:
        """Assign targets to a worker. test_size_mb caps the test area (0 = whole target!)."""
        L = self.L
        dm = self._new_data_msg(len(targets))
        base = L.off("Data_Message", "data")
        ts = L.size("Target_Spec")
        di = L.off("Target_Spec", "disk_info")
        pattern = L.c["DATA_PATTERN_FULL_RANDOM"] if data_pattern is None else data_pattern
        for i, t in enumerate(targets):
            o = base + i * ts
            dm[o: o + ts] = t.raw
            sectors = (test_size_mb * 1024 * 1024) // max(t.sector_size, 1)
            struct.pack_into("<Q", dm, o + di + L.off("Disk_Spec", "maximum_size"), sectors)
            struct.pack_into("<Q", dm, o + di + L.off("Disk_Spec", "starting_sector"), 0)
            struct.pack_into("<i", dm, o + L.off("Target_Spec", "queue_depth"), queue_depth)
            struct.pack_into("<i", dm, o + L.off("Target_Spec", "DataPattern"), pattern)
            struct.pack_into("<i", dm, o + L.off("Target_Spec", "test_connection_rate"), 0)
            struct.pack_into("<Q", dm, o + L.off("Target_Spec", "random"), seed + i)
        self._send(L.c["SET_TARGETS"], worker)
        self.sock.sendall(dm)
        ok = self._recv()[1]
        self._recv_data()  # Dynamo echoes the targets back
        if not ok:
            raise RuntimeError(f"Dynamo rejected the targets for worker {worker}")
        if targets:
            self.active_workers.add(worker)
        else:
            self.active_workers.discard(worker)

    def prepare_disks(self, timeout: float = 600.0) -> None:
        """Create test files on targets that are not ready yet (can take a while)."""
        old = self.sock.gettimeout()
        self.sock.settimeout(timeout)
        try:
            if not self._command(self.L.c["PREP_DISKS"]):
                raise RuntimeError("Dynamo failed to prepare the drives")
        finally:
            self.sock.settimeout(old)

    # ---------- running ----------
    def start(self) -> None:
        c = self.L.c
        if not self._command(c["START"]):
            raise RuntimeError("START failed")
        if not self._command(c["BEGIN_IO"]):
            raise RuntimeError("BEGIN_IO failed")

    def record_on(self) -> None:
        self._send(self.L.c["RECORD_ON"], self.L.c["ALL_WORKERS"])  # no reply

    def record_off(self) -> None:
        self._command(self.L.c["RECORD_OFF"])

    def stop(self) -> None:
        self._command(self.L.c["STOP"])

    def update(self) -> Snapshot:
        """Results since the previous update (what the live view shows)."""
        return self._results(self.L.c["REPORT_UPDATE"])

    def results(self) -> Snapshot:
        """Results for the whole recorded period."""
        return self._results(self.L.c["REPORT_RESULTS"])

    def _results(self, purpose: int) -> Snapshot:
        L, c = self.L, self.L.c
        res = self.info["timer_resolution"]
        self._send(purpose, c["MANAGER"])
        mgr = self._recv_data()
        base = L.off("Data_Message", "data")
        cpu = base + L.off("Manager_Results", "cpu_results")
        ncpu = max(self.info["cpus"], 1)
        util_off = cpu + L.off("CPU_Results", "CPU_utilization")
        cpu_total = sum(struct.unpack_from("<d", mgr, util_off + (i * c["CPU_RESULTS"] + c["CPU_TOTAL_UTILIZATION"]) * 8)[0]
                        for i in range(ncpu)) / ncpu

        workers = []
        rr = L.size("Raw_Result")
        tr = base + L.off("Worker_Results", "target_results")
        for _ in sorted(self.active_workers):
            dm = self._recv_data()
            t0, t1 = struct.unpack_from("<QQ", dm, base + L.off("Worker_Results", "time"))
            secs = (t1 - t0) / res if res else 0.0
            count = struct.unpack_from("<i", dm, tr + L.off("Target_Results", "count"))[0]
            targets = []
            for i in range(count):
                o = tr + L.off("Target_Results", "result") + i * rr
                g = lambda f, fmt="<Q": struct.unpack_from(fmt, dm, o + L.off("Raw_Result", f))[0]
                reads, writes = g("read_count"), g("write_count")
                targets.append(TargetResult(
                    name=f"target {i}", seconds=secs, reads=reads, writes=writes,
                    bytes_read=g("bytes_read"), bytes_written=g("bytes_written"),
                    errors=g("read_errors", "<I") + g("write_errors", "<I"),
                    avg_read_ms=g("read_latency_sum") / reads * 1000 / res if reads else 0.0,
                    avg_write_ms=g("write_latency_sum") / writes * 1000 / res if writes else 0.0,
                    max_read_ms=g("max_raw_read_latency") * 1000 / res,
                    max_write_ms=g("max_raw_write_latency") * 1000 / res,
                ))
            workers.append(targets)
        return Snapshot(cpu_percent=cpu_total, workers=workers)
