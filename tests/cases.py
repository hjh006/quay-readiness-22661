"""固定行为轨迹和可复验的多进程轨迹。无外部数据或共享随机状态。"""

from random import Random


FIRST_SEED = 61001
MIX_COUNT = 12
MIX_LENGTH = 144


def _mixed(seed):
    """只跟踪开槽合法性，不生成答案。固定顺序的候选池避免依赖哈希顺序。"""
    rng = Random(seed)
    slots = [(pid, fd) for pid in range(3) for fd in range(4)]
    live = set()
    ops = []

    def issue(action, *args):
        if action == "open":
            live.add(args[:2])
        elif action == "close":
            live.remove(args[:2])
        ops.append([action, *args])

    # 三个进程共用一台设备，穿插关闭、撤销与重开，之后随机交错。
    shared = rng.randrange(3)
    for pid in range(3):
        issue("open", pid, 0, shared)
        issue("watch", pid, 0, 0, pid + 1, pid)
    issue("write", shared, 3)
    issue("wait", 2, 0, 1)
    issue("read", 0, 0, 1)
    issue("wait", 2, 0, 1)
    issue("close", 1, 0)
    issue("unwatch", 1, 0, 0)
    issue("open", 1, 0, rng.randrange(3))
    issue("wait", 1, 0, 3)

    while len(ops) < MIX_LENGTH - 6:
        action = rng.choices(
            ["open", "close", "watch", "unwatch", "write", "read", "wait"],
            weights=[12, 8, 23, 9, 14, 12, 22],
        )[0]
        if not live:
            action = "open"
        if action == "open" and len(live) == len(slots):
            action = "watch"
        if action == "open":
            pid, fd = rng.choice([s for s in slots if s not in live])
            issue(action, pid, fd, rng.randrange(3))
        elif action == "write":
            issue(action, rng.randrange(3), rng.randrange(6))
        elif action == "wait":
            issue(action, rng.randrange(3), rng.randrange(2), rng.randrange(5))
        elif action == "unwatch":
            pid, fd = rng.choice(slots)
            issue(action, pid, rng.randrange(2), fd)
        else:
            pid, fd = rng.choice(sorted(live))
            if action == "close":
                issue(action, pid, fd)
            elif action == "read":
                issue(action, pid, fd, rng.randrange(12))
            else:
                issue(action, pid, rng.randrange(2), fd, rng.randrange(1, 7), rng.randrange(9))
    for pid in range(3):
        for queue in range(2):
            issue("wait", pid, queue, 4)
    return ops


def cases() -> list[dict]:
    """每次构造新列表。每个案例都从空系统启动。"""
    rows = []

    def core(name, *ops):
        rows.append({"id": name, "group": "core", "ops": list(ops)})

    def edge(name, *ops):
        rows.append({"id": name, "group": "edge", "ops": list(ops)})

    core("level_twice",
         ["open", 0, 8, 2], ["watch", 0, 4, 8, 1, 6], ["write", 2, 3],
         ["wait", 0, 4, 1], ["wait", 0, 4, 1], ["read", 0, 8, 3], ["wait", 0, 4, 1])
    core("reuse",
         ["open", 0, 3, 7], ["watch", 0, 1, 3, 1, 6], ["write", 7, 2],
         ["close", 0, 3], ["open", 0, 3, 8], ["write", 7, 1], ["wait", 0, 1, 4],
         ["watch", 0, 1, 3, 1, 9], ["wait", 0, 1, 4], ["write", 8, 5], ["wait", 0, 1, 4])
    core("alias_fanout",
         ["open", 1, 4, 9], ["open", 2, 4, 9], ["open", 1, 3, 9],
         ["watch", 1, 0, 4, 1, 2], ["watch", 2, 0, 4, 4, 8], ["watch", 1, 0, 3, 2, 6],
         ["write", 9, 4], ["wait", 1, 0, 3], ["wait", 2, 0, 3],
         ["read", 1, 3, 3], ["wait", 2, 0, 3], ["wait", 1, 0, 3])
    core("capped_order",
         ["open", 0, 9, 1], ["open", 0, 7, 2], ["open", 0, 2, 3],
         ["watch", 0, 0, 9, 1, 7], ["watch", 0, 0, 7, 1, 3], ["watch", 0, 0, 2, 1, 3],
         ["write", 3, 1], ["write", 2, 1], ["write", 1, 1],
         ["wait", 0, 0, 2], ["wait", 0, 0, 2], ["wait", 0, 0, 4])
    core("partial_read",
         ["open", 2, 4, 6], ["watch", 2, 1, 4, 2, 0], ["write", 6, 7],
         ["read", 2, 4, 2], ["wait", 2, 1, 1], ["read", 2, 4, 3],
         ["wait", 2, 1, 1], ["read", 2, 4, 1], ["wait", 2, 1, 1])
    core("threshold_cycle",
         ["open", 1, 7, 5], ["watch", 1, 2, 7, 3, 4], ["write", 5, 2],
         ["wait", 1, 2, 2], ["write", 5, 1], ["wait", 1, 2, 2],
         ["read", 1, 7, 1], ["wait", 1, 2, 2], ["write", 5, 2], ["wait", 1, 2, 2])
    core("watch_update_keeps_rank",
         ["open", 0, 2, 1], ["open", 0, 1, 1], ["write", 1, 4],
         ["watch", 0, 9, 2, 5, 1], ["watch", 0, 9, 1, 2, 2], ["wait", 0, 9, 1],
         ["watch", 0, 9, 2, 4, 8], ["wait", 0, 9, 1], ["watch", 0, 9, 2, 9, 4],
         ["wait", 0, 9, 2])
    core("readd_goes_last",
         ["write", 4, 1], ["open", 0, 2, 4], ["open", 0, 8, 4],
         ["watch", 0, 0, 2, 1, 2], ["watch", 0, 0, 8, 1, 8], ["unwatch", 0, 0, 2],
         ["unwatch", 0, 0, 2], ["watch", 0, 0, 2, 1, 2], ["wait", 0, 0, 2])
    core("close_all_queues",
         ["open", 0, 1, 3], ["watch", 0, 1, 1, 1, 1], ["watch", 0, 2, 1, 1, 2],
         ["write", 3, 6], ["close", 0, 1], ["open", 0, 1, 3],
         ["wait", 0, 1, 1], ["wait", 0, 2, 1], ["unwatch", 0, 1, 1],
         ["watch", 0, 2, 1, 1, 8], ["wait", 0, 2, 1])
    core("cancel_local_only",
         ["open", 0, 1, 4], ["open", 1, 1, 4], ["watch", 0, 0, 1, 1, 0],
         ["watch", 0, 1, 1, 1, 2], ["watch", 1, 0, 1, 1, 3], ["unwatch", 0, 0, 1],
         ["write", 4, 1], ["wait", 0, 0, 1], ["wait", 0, 1, 1], ["wait", 1, 0, 1])
    core("deduplicate_writes",
         ["open", 0, 0, 0], ["watch", 0, 0, 0, 1, 0],
         ["write", 0, 1], ["write", 0, 1], ["write", 0, 7], ["wait", 0, 0, 8])
    core("register_after_write",
         ["write", 4, 8], ["open", 1, 3, 4], ["watch", 1, 2, 3, 8, 9], ["wait", 1, 2, 4])
    core("alias_close_keeps_peer",
         ["open", 0, 3, 5], ["open", 1, 3, 5], ["watch", 0, 7, 3, 1, 3],
         ["watch", 1, 7, 3, 1, 6], ["write", 5, 1], ["close", 0, 3],
         ["write", 5, 1], ["wait", 0, 7, 1], ["wait", 1, 7, 1])
    core("multi_queue_thresholds",
         ["open", 3, 7, 2], ["watch", 3, 0, 7, 1, 5], ["watch", 3, 1, 7, 5, 6],
         ["write", 2, 4], ["wait", 3, 0, 4], ["wait", 3, 1, 4], ["write", 2, 1],
         ["wait", 3, 1, 4], ["wait", 3, 0, 4])
    core("same_numbers_distinct_process",
         ["open", 2, 4, 5], ["open", 1, 4, 6], ["watch", 2, 0, 4, 1, 7],
         ["watch", 1, 0, 4, 1, 7], ["write", 6, 2], ["wait", 2, 0, 2],
         ["wait", 1, 0, 2], ["close", 1, 4], ["write", 5, 1], ["wait", 2, 0, 2])
    core("skip_unready",
         ["open", 0, 9, 8], ["open", 0, 1, 2], ["watch", 0, 3, 9, 1, 1],
         ["watch", 0, 3, 1, 1, 2], ["write", 2, 1], ["wait", 0, 3, 1],
         ["write", 8, 1], ["wait", 0, 3, 1])

    edge("empty")
    edge("unused_queue", ["wait", 5, 9, 7], ["unwatch", 5, 9, 4], ["wait", 5, 9, 0])
    edge("zero_limit",
         ["open", 0, 1, 2], ["watch", 0, 0, 1, 1, 3], ["write", 2, 1],
         ["wait", 0, 0, 0], ["wait", 0, 0, 1])
    edge("zero_transfers",
         ["open", 0, 0, 0], ["watch", 0, 0, 0, 1, 0], ["write", 0, 0],
         ["read", 0, 0, 0], ["wait", 0, 0, 3], ["write", 0, 1],
         ["read", 0, 0, 0], ["write", 0, 0], ["wait", 0, 0, 3])
    edge("read_beyond_end",
         ["open", 8, 3, 4], ["read", 8, 3, 9], ["write", 4, 2],
         ["read", 8, 3, 9], ["read", 8, 3, 1], ["write", 4, 1])
    edge("detached_device",
         ["write", 2, 7], ["open", 1, 3, 2], ["read", 1, 3, 4], ["close", 1, 3],
         ["write", 2, 2], ["open", 0, 1, 2], ["read", 0, 1, 9])
    edge("generation_is_local",
         ["open", 1, 5, 7], ["close", 1, 5], ["open", 2, 5, 7],
         ["open", 1, 6, 7], ["open", 1, 5, 8], ["close", 1, 5], ["open", 1, 5, 7])
    edge("unwatch_absent",
         ["unwatch", 2, 0, 3], ["open", 2, 3, 0], ["unwatch", 2, 0, 3],
         ["watch", 2, 0, 3, 1, 0], ["close", 2, 3], ["unwatch", 2, 0, 3])
    edge("retag_ready",
         ["open", 0, 3, 4], ["watch", 0, 0, 3, 1, 8], ["write", 4, 2],
         ["wait", 0, 0, 1], ["watch", 0, 0, 3, 1, 9], ["wait", 0, 0, 1])
    edge("identical_watch",
         ["open", 0, 1, 7], ["watch", 0, 2, 1, 2, 8], ["watch", 0, 2, 1, 2, 8],
         ["write", 7, 3], ["watch", 0, 2, 1, 2, 8], ["wait", 0, 2, 7],
         ["unwatch", 0, 2, 1], ["wait", 0, 2, 7])
    edge("identical_tags",
         ["open", 0, 3, 4], ["open", 0, 2, 4], ["watch", 0, 0, 3, 1, 0],
         ["watch", 0, 0, 2, 1, 0], ["write", 4, 1], ["wait", 0, 0, 3])
    edge("close_pending",
         ["open", 2, 3, 4], ["watch", 2, 0, 3, 5, 6], ["write", 4, 1],
         ["close", 2, 3], ["write", 4, 7], ["open", 2, 3, 4], ["wait", 2, 0, 4])
    edge("different_device_after_close",
         ["open", 1, 2, 6], ["watch", 1, 7, 2, 2, 2], ["close", 1, 2],
         ["open", 1, 2, 3], ["watch", 1, 7, 2, 1, 2], ["write", 6, 8],
         ["wait", 1, 7, 1], ["write", 3, 4], ["wait", 1, 7, 1])
    edge("alias_without_watch",
         ["open", 2, 8, 3], ["open", 2, 9, 3], ["watch", 2, 1, 9, 4, 5],
         ["write", 3, 4], ["wait", 2, 1, 9], ["read", 2, 8, 1], ["wait", 2, 1, 9])
    huge = (1 << 83) + 23
    edge("sparse_large_integers",
         ["open", huge, huge, huge], ["watch", huge, huge, huge, huge, huge + 1],
         ["write", huge, huge - 1], ["wait", huge, huge, huge], ["write", huge, 1],
         ["wait", huge, huge, huge], ["read", huge, huge, huge + 1], ["wait", huge, huge, 1])
    edge("invisible_churn",
         ["open", 3, 7, 1], ["watch", 3, 5, 7, 3, 1], ["write", 1, 4],
         ["read", 3, 7, 4], ["write", 1, 1], ["wait", 3, 5, 5])
    edge("first_becomes_ready_again",
         ["open", 1, 9, 0], ["open", 1, 3, 2], ["watch", 1, 7, 9, 1, 4],
         ["watch", 1, 7, 3, 1, 6], ["write", 0, 1], ["write", 2, 1], ["read", 1, 9, 1],
         ["wait", 1, 7, 1], ["write", 0, 1], ["wait", 1, 7, 1])
    edge("closed_head_does_not_starve",
         ["open", 1, 9, 7], ["open", 1, 3, 7], ["watch", 1, 8, 9, 1, 4],
         ["watch", 1, 8, 3, 1, 6], ["write", 7, 1], ["close", 1, 9], ["wait", 1, 8, 1])

    # 保留一个旧登记，反复让其对手取消重排与复用槽，最后检查两个仍存活的登记。
    churn = [["open", 0, 7, 0], ["watch", 0, 0, 7, 1, 6], ["write", 0, 1]]
    for cycle in range(31):
        churn.extend([
            ["open", 0, 3, 0], ["watch", 0, 0, 3, 1, cycle],
            ["unwatch", 0, 0, 3], ["watch", 0, 0, 3, 1, cycle + 1],
            ["wait", 0, 0, 2], ["close", 0, 3], ["wait", 0, 0, 2],
        ])
    churn.extend([["open", 0, 3, 0], ["watch", 0, 0, 3, 1, 0], ["wait", 0, 0, 2]])
    edge("repeated_reuse", *churn)
    dense = []
    for fd in reversed(range(61)):
        dense.extend([["open", 1, fd, 5], ["watch", 1, 0, fd, fd % 3 + 1, fd % 5]])
    dense.extend([
        ["write", 5, 2], ["wait", 1, 0, 7], ["wait", 1, 0, 61],
        ["read", 1, 0, 1], ["wait", 1, 0, 61], ["write", 5, 2], ["wait", 1, 0, 65],
    ])
    edge("dense_fanout", *dense)

    for seed in range(FIRST_SEED, FIRST_SEED + MIX_COUNT):
        edge(f"mix_{seed}", *_mixed(seed))
    return rows


if __name__ == "__main__":
    data = cases()
    assert data == cases()
    assert len(data) == len({row["id"] for row in data}) == 48
    assert sum(row["group"] == "core" for row in data) == 16
    assert all(row["id"].isascii() and len(row["ops"]) <= 230 for row in data)
    mixed = [row["ops"] for row in data if row["id"].startswith("mix_")]
    assert len(mixed) == MIX_COUNT
    assert all(len(ops) == MIX_LENGTH and len({op[0] for op in ops}) == 7 for ops in mixed)
    print("cases: 16 core + 32 edge, 12 generated")
