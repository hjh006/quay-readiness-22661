"""固定稀疏压力轨迹。所有请求在计时区间外生成。"""
import json
from pathlib import Path

PROFILE = json.loads(Path(__file__).with_name("profile.json").read_text())


def workload():
    """仅本轨迹使用构造真值。每一周期以空缓冲开始并以空缓冲结束。"""
    c = PROFILE
    rows, expected = [], []
    size = c["descriptors"]
    for pid in range(c["processes"]):
        for fd in range(size):
            dev = pid * size + fd
            rows.extend([["open", pid, fd, dev], ["watch", pid, 0, fd, 2, dev]])
            expected.extend([1, None])
    for i in range(c["periods"]):
        pid = i % c["processes"]
        fd = size - 1 - ((i // c["processes"]) * 17 + 7 * pid) % c["sweep_tail"]
        dev = pid * size + fd
        w = ["wait", pid, 0, 4]
        rows.extend([["write", dev, 3], w, w.copy(), ["read", pid, fd, 1],
                     w.copy(), ["read", pid, fd, 3], w.copy()])
        expected.extend([3, [[fd, 1, dev, 3]], [[fd, 1, dev, 3]], 1,
                         [[fd, 1, dev, 2]], 2, []])
    return rows, expected
