"""同一进程交替运行，计时区间不含输入生成、追踪内存和输出核对。"""
import argparse
import gc
import importlib.util
import json
from pathlib import Path
import statistics
import sys
from time import perf_counter_ns
import tracemalloc

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
from common import ROOT, different, frozen
from workload import PROFILE, workload


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def invoke(kernel, device_type, ops):
    devices = device_type()
    instance = kernel(devices)
    return [instance.apply(op) for op in ops]


def checked(out, expected, ops, saved):
    difference = different(expected, out)
    if difference or different(saved, ops):
        raise ValueError(f"invalid workload result or input: {difference}")


def counts(kernel, device_type, ops, expected, saved):
    class Measured(device_type):
        def peek(self, device):
            if type(device) is not int:
                raise ValueError("invalid device type")
            if device == self.target:
                self.seen = True
            return super().peek(device)

        def push(self, device, n):
            if self.expected_update != ("push", device, n):
                raise ValueError("incorrect push")
            self.expected_update = None
            return super().push(device, n)

        def drain(self, device, n):
            if self.expected_update != ("drain", device, n):
                raise ValueError("incorrect drain")
            self.expected_update = None
            return super().drain(device, n)

    devices = Measured()
    instance = kernel(devices)
    cost = {"register": 0, "notify": 0, "collect": 0}
    out = []
    for op, want in zip(ops, expected):
        devices.seen = False
        devices.target = want[0][2] if op[0] == "wait" and want else None
        devices.expected_update = None
        if op[0] == "write":
            devices.expected_update = ("push", op[1], op[2])
        elif op[0] == "read":
            dev = op[1] * PROFILE["descriptors"] + op[2]
            devices.expected_update = ("drain", dev, op[3])
        before = devices.calls
        out.append(instance.apply(op))
        if devices.expected_update is not None or (devices.target is not None and not devices.seen):
            raise ValueError("missing device call")
        part = ("collect" if op[0] == "wait" else
                "notify" if op[0] in ("write", "read") else "register")
        cost[part] += devices.calls - before
    checked(out, expected, ops, saved)
    if (devices.writes, devices.reads) != (PROFILE["periods"], PROFILE["periods"] * 2):
        raise ValueError("device update counts")
    cost["total"] = sum(cost.values())
    return cost


def benchmark(candidate=None, skip_trial=False):
    frozen()
    if Path.cwd().resolve() == (ROOT / "evidence").resolve():
        raise ValueError("use a separate working directory")
    names = ["starter", "solution"] + ([] if skip_trial else ["trial"])
    sys.path.insert(0, str(ROOT / "starter"))
    device_type = load("devices", ROOT / "starter/devices.py").Devices
    engines = {n: load("engine_" + n, ROOT / n / "engine.py").Kernel for n in names}
    if candidate is not None:
        engines["candidate"] = load("engine_candidate", candidate / "engine.py").Kernel
        names.append("candidate")
    ops, expected = workload()
    saved, _ = workload()
    results = {}
    for n, engine in engines.items():
        results[n] = {"touches": counts(engine, device_type, ops, expected, saved),
                      "warmup_ns": [], "times_ns": []}
    order = []
    for phase, number in (("warmup_ns", PROFILE["warmups_per_engine"]),
                          ("times_ns", PROFILE["pairs"])):
        for i in range(number):
            seq = names if i % 2 == 0 else names[::-1]
            order.append({"phase": phase, "round": i + 1, "order": list(seq)})
            for n in seq:
                gc.collect()
                start = perf_counter_ns()
                out = invoke(engines[n], device_type, ops)
                elapsed = perf_counter_ns() - start
                checked(out, expected, ops, saved)
                results[n][phase].append(elapsed)
                del out
    for n, engine in engines.items():
        gc.collect()
        tracemalloc.start()
        try:
            out = invoke(engine, device_type, ops)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        checked(out, expected, ops, saved)
        results[n]["peak_bytes"] = peak
        results[n]["median_ns"] = statistics.median(results[n]["times_ns"])
    base = results["starter"]
    for n, result in results.items():
        cost = result["touches"]
        result["speedup"] = base["median_ns"] / result["median_ns"]
        result["ratios"] = {k: base["touches"][k] / max(1, cost[k])
                            for k in ("total", "collect")}
        result["points"] = {
            "total": 6 if result["ratios"]["total"] >= PROFILE["min_total_ratio"] else 0,
            "collect": 4 if result["ratios"]["collect"] >= PROFILE["min_collect_ratio"] else 0,
            "time": 6 if result["speedup"] >= PROFILE["min_median_speedup"] else 0,
            "space": 4 if result["peak_bytes"] <= PROFILE["peak_bytes_limit"] else 0}
        result["score"] = sum(result["points"].values())
    frozen()
    return {"profile": PROFILE, "steps": len(ops), "order": order, "engines": results}


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser()
        parser.add_argument("--candidate", type=Path)
        parser.add_argument("--skip-trial", action="store_true")
        args = parser.parse_args()
        data = benchmark(args.candidate, args.skip_trial)
        Path("benchmark.json").write_text(json.dumps(data, indent=2) + "\n")
        for name, row in data["engines"].items():
            print(name, "ns", *row["times_ns"])
            print(name, "median_ns", row["median_ns"], "peak_bytes", row["peak_bytes"],
                  "touches", row["touches"]["total"], "speedup", f'{row["speedup"]:.2f}',
                  "points", row["score"])
        print("benchmark.json")
        sys.exit(0 if data["engines"]["solution"]["score"] == 20 else 1)
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
