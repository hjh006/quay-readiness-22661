"""只在受信的包内代码或人工审查过的隔离副本上运行。"""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from devices import Devices
from engine import Kernel


class Traced(Devices):
    """与实现分离的接口探针。每步保留方法、设备和写读参数。"""
    def __init__(self):
        super().__init__()
        self.log = []

    def peek(self, device):
        self.log.append(("peek", device))
        return super().peek(device)

    def push(self, device, n):
        self.log.append(("push", device, n))
        return super().push(device, n)

    def drain(self, device, n):
        self.log.append(("drain", device, n))
        return super().drain(device, n)


def check_ops(ops):
    service = Traced()
    kernel = Kernel(service)
    live, outputs, errors = {}, [], []
    snapshots, original = [], deepcopy(ops)
    work = {"register": 0, "notify": 0, "collect": 0}
    for step, op in enumerate(ops):
        kind = op[0]
        before = deepcopy(op)
        service.log.clear()
        output = kernel.apply(op)
        if op != before or repr(op) != repr(before):
            errors.append([step, "input modified"])
        kind, *args = before
        mutating = []
        if kind == "open":
            live[args[0], args[1]] = args[2]
        elif kind == "close":
            del live[args[0], args[1]]
        elif kind == "write":
            mutating = [("push", *args)]
        elif kind == "read":
            mutating = [("drain", live[args[0], args[1]], args[2])]
        observed = [a for a in service.log if a[0] != "peek"]
        if observed != mutating or any(type(i) is not int for a in service.log for i in a[1:]):
            errors.append([step, "device mutation contract"])
        if kind == "wait" and type(output) is not list:
            errors.append([step, "wait must return a list"])
        if kind == "wait" and type(output) is list:
            peeks = Counter(a[1] for a in service.log if a[0] == "peek")
            for item in output:
                if type(item) is not list or len(item) != 4 or any(type(x) is not int for x in item):
                    errors.append([step, "invalid wait row"])
                    continue
                device = live.get((args[0], item[0]))
                peeks[device] -= 1
                if peeks[device] < 0:
                    errors.append([step, "missing per-entry peek"])
        part = ("collect" if kind == "wait" else
                "notify" if kind in ("read", "write") else "register")
        work[part] += len(service.log)
        outputs.append(output)
        snapshots.append(deepcopy(output))
    # 逐步判定依据是当时的返回值，另查后续操作是否改写先前交给调用者的列表。
    for step, (saved, current) in enumerate(zip(snapshots, outputs)):
        if repr(saved) != repr(current):
            errors.append([step, "prior return modified"])
        if repr(ops[step]) != repr(original[step]):
            errors.append([step, "prior input modified"])
    return {"values": snapshots, "errors": errors, "work": work}


if __name__ == "__main__":
    cases = json.load(sys.stdin)
    answers = []
    for ops in cases:
        a = check_ops(deepcopy(ops))
        b = check_ops(deepcopy(ops))
        a["stable"] = json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
        answers.append(a)
    json.dump(answers, sys.stdout, allow_nan=False, separators=(",", ":"))
