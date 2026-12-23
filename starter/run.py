"""python3 -B run.py < sample.json"""
import json
import sys

from devices import Devices
from engine import Kernel


def run(ops):
    kernel = Kernel(Devices())
    return [kernel.apply(op) for op in ops]


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, separators=(",", ":"))
    print()
