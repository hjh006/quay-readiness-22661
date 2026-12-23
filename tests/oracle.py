"""小轨迹判定器。按观察点重放流水，独立于选手工程和性能计数。"""

from collections import Counter
from typing import NamedTuple


class Change(NamedTuple):
    pid: int
    queue: int
    fd: int
    generation: int
    low: int | None  # None 表示撤销
    tag: int


def _snapshot(log, live, pid, queue):
    """只回放当前代次的登记。重写值保持原位，删除后再登记排到末尾。"""
    ordered = {}
    for change in log:
        if (change.pid, change.queue) != (pid, queue):
            continue
        binding = live.get((pid, change.fd))
        if binding is None or binding[0] != change.generation:
            continue
        if change.low is None:
            ordered.pop(change.fd, None)
        else:
            ordered[change.fd] = change
    return ordered


def evaluate(ops: list[list]) -> list:
    """对合法操作逐条返回 JSON 值。每次调用都从空系统开始。"""
    opens = Counter()
    live = {}  # (进程，槽号) -> (代次，设备)
    transfers = []  # 有符号的实际变动，关闭槽不清除设备流水
    log = []
    results = []

    def amount(device):
        return sum(delta for dev, delta in transfers if dev == device)

    for index, op in enumerate(ops):
        kind, *args = op
        if any(type(value) is not int or value < 0 for value in args):
            raise ValueError(f"invalid integer at operation {index}")
        result = None
        match kind:
            case "open":
                pid, fd, device = args
                key = (pid, fd)
                if key in live:
                    raise ValueError(f"open slot in use at operation {index}")
                opens[key] += 1
                result = opens[key]
                live[key] = (result, device)
            case "close":
                pid, fd = args
                del live[pid, fd]  # 下次快照自动排除本代，别名的生命期独立
            case "write":
                device, count = args
                transfers.append((device, count))
                result = amount(device)
            case "read":
                pid, fd, count = args
                _, device = live[pid, fd]
                result = min(count, amount(device))
                transfers.append((device, -result))
            case "watch":
                pid, queue, fd, low, tag = args
                if low < 1:
                    raise ValueError(f"invalid low water mark at operation {index}")
                generation, _ = live[pid, fd]
                log.append(Change(pid, queue, fd, generation, low, tag))
            case "unwatch":
                pid, queue, fd = args
                result = fd in _snapshot(log, live, pid, queue)
                if result:
                    generation, _ = live[pid, fd]
                    log.append(Change(pid, queue, fd, generation, None, 0))
            case "wait":
                pid, queue, limit = args
                ready = []
                for entry in _snapshot(log, live, pid, queue).values():
                    _, device = live[pid, entry.fd]
                    size = amount(device)
                    if size >= entry.low:
                        ready.append([entry.fd, entry.generation, entry.tag, size])
                result = ready[:limit]
            case _:
                raise ValueError(f"unknown action at operation {index}")
        results.append(result)
    return results


def _self_check():
    assert evaluate([]) == []
    assert evaluate([
        ["write", 7, 2], ["open", 1, 4, 7], ["watch", 1, 0, 4, 1, 5],
        ["wait", 1, 0, 1], ["wait", 1, 0, 1], ["read", 1, 4, 3],
        ["wait", 1, 0, 1],
    ]) == [2, 1, None, [[4, 1, 5, 2]], [[4, 1, 5, 2]], 2, []]
    ops = [
        ["open", 3, 5, 9], ["open", 3, 2, 9], ["write", 9, 4],
        ["watch", 3, 1, 5, 5, 7], ["watch", 3, 1, 2, 1, 8],
        ["watch", 3, 1, 5, 4, 6], ["wait", 3, 1, 1],
        ["unwatch", 3, 1, 5], ["unwatch", 3, 1, 5],
        ["watch", 3, 1, 5, 1, 9], ["wait", 3, 1, 2],
        ["close", 3, 2], ["open", 3, 2, 9], ["wait", 3, 1, 2],
        ["watch", 3, 1, 2, 1, 0], ["wait", 3, 1, 2],
    ]
    out = evaluate(ops)
    assert out[6] == [[5, 1, 6, 4]]
    assert out[7] is True and out[8] is False
    assert out[10] == [[2, 1, 8, 4], [5, 1, 9, 4]]
    assert out[13] == [[5, 1, 9, 4]]
    assert out[-1] == [[5, 1, 9, 4], [2, 2, 0, 4]]
    assert evaluate(ops) == out


if __name__ == "__main__":
    _self_check()
    print("oracle: OK")
