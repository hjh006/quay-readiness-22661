"""独立自测。运行 python3 -B test.py。"""

from collections import Counter
from copy import deepcopy
from random import Random
import unittest

from engine import Kernel


class Devices:
    def __init__(self):
        self.levels = Counter()
        self.calls = []

    def peek(self, device):
        self.calls.append(("peek", device))
        return self.levels[device]

    def push(self, device, n):
        self.calls.append(("push", device, n))
        self.levels[device] += n
        return self.levels[device]

    def drain(self, device, n):
        self.calls.append(("drain", device, n))
        taken = min(n, self.levels[device])
        self.levels[device] -= taken
        return taken


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.dev = Devices()
        self.kernel = Kernel(self.dev)

    def op(self, *args):
        return self.kernel.apply(list(args))

    def test_level_and_output_lifetime(self):
        self.assertEqual(self.op("write", 9, 2), 2)
        self.assertEqual(self.op("open", 3, 4, 9), 1)
        self.assertIsNone(self.op("watch", 3, 8, 4, 1, 6))
        original = self.op("wait", 3, 8, 5)
        self.assertEqual(original, [[4, 1, 6, 2]])
        self.assertEqual(self.op("wait", 3, 8, 5), original)
        self.assertEqual(self.op("read", 3, 4, 1), 1)
        self.assertEqual(self.op("wait", 3, 8, 5), [[4, 1, 6, 1]])
        self.assertEqual(self.op("read", 3, 4, 99), 1)
        self.assertEqual(self.op("wait", 3, 8, 5), [])
        self.assertEqual(original, [[4, 1, 6, 2]])

    def test_rewatch_retains_order_but_rejoin_does_not(self):
        for fd in (7, 2):
            self.op("open", 0, fd, fd)
            self.op("watch", 0, 5, fd, 1, fd)
        self.op("write", 2, 8)
        self.op("write", 7, 1)
        self.op("watch", 0, 5, 7, 2, 19)
        self.assertEqual(self.op("wait", 0, 5, 1), [[2, 1, 2, 8]])
        self.op("watch", 0, 5, 7, 1, 20)
        self.op("watch", 0, 5, 7, 1, 21)
        self.assertEqual(self.op("wait", 0, 5, 1), [[7, 1, 21, 1]])
        self.assertIs(self.op("unwatch", 0, 5, 7), True)
        self.assertIs(self.op("unwatch", 0, 5, 7), False)
        self.op("watch", 0, 5, 7, 1, 22)
        self.assertEqual(self.op("wait", 0, 5, 2), [[2, 1, 2, 8], [7, 1, 22, 1]])

    def test_read_from_unwatched_alias(self):
        for p in (2, 3, 4):
            self.op("open", p, 0, 6)
        for p, q, low in [(2, 0, 2), (2, 7, 4), (3, 0, 4)]:
            self.op("watch", p, q, 0, low, q)
        self.op("write", 6, 4)
        self.assertEqual(self.op("wait", 3, 0, 1), [[0, 1, 0, 4]])
        self.assertEqual(self.op("wait", 2, 7, 1), [[0, 1, 7, 4]])
        self.op("read", 4, 0, 2)
        self.assertEqual(self.op("wait", 2, 0, 1), [[0, 1, 0, 2]])
        self.assertEqual(self.op("wait", 2, 7, 1), [])
        self.assertEqual(self.op("wait", 3, 0, 1), [])
        self.op("write", 6, 2)
        self.assertEqual(self.op("wait", 2, 7, 1), [[0, 1, 7, 4]])

    def test_reuse_in_two_queues(self):
        self.assertIs(self.op("unwatch", 0, 0, 3), False)
        for fd in (3, 4):
            self.op("open", 0, fd, 9)
            for q in (0, 1):
                self.op("watch", 0, q, fd, 1, 5)
        self.op("write", 9, 7)
        self.assertIsNone(self.op("close", 0, 3))
        self.assertEqual(self.op("open", 0, 3, 1), 2)
        self.op("write", 1, 5)
        self.op("write", 9, 6)
        for q in (0, 1):
            self.assertEqual(self.op("wait", 0, q, 9), [[4, 1, 5, 13]])
        self.op("watch", 0, 1, 3, 1, 2)
        self.op("close", 0, 3)
        self.assertEqual(self.op("open", 0, 3, 1), 3)
        self.assertEqual(self.op("wait", 0, 1, 9), [[4, 1, 5, 13]])
        self.op("watch", 0, 0, 3, 1, 2)
        self.assertEqual(self.op("wait", 0, 0, 9)[-1], [3, 3, 2, 5])

    def test_large_numbers_zero_and_independent_peeks(self):
        n = 10 ** 70
        self.assertEqual(self.op("wait", n, n, n), [])
        for fd in (n, 0):
            self.op("open", n, fd, n)
            self.op("watch", n, n, fd, n, n)
        self.op("write", n, n)
        self.dev.calls.clear()
        self.op("write", n, 0)
        self.op("read", n, n, 0)
        self.assertEqual(self.op("wait", n, n, 0), [])
        self.assertEqual(self.op("wait", n, n, n), [[n, 1, n, n], [0, 1, n, n]])
        self.assertEqual(self.dev.calls, [
            ("push", n, 0), ("drain", n, 0), ("peek", n), ("peek", n)
        ])

    def test_sparse_and_idle_wait_cost(self):
        for fd in range(1536):
            self.op("open", 0, fd, fd)
            self.op("watch", 0, 0, fd, 1, 0)
        self.dev.calls.clear()
        for _ in range(25):
            self.assertEqual(self.op("wait", 0, 0, 4), [])
        self.assertEqual(self.dev.calls, [])
        self.op("write", 1535, 3)
        self.op("write", 1500, 4)
        self.dev.calls.clear()
        for _ in range(25):
            self.assertEqual(self.op("wait", 0, 0, 1), [[1500, 1, 0, 4]])
        self.assertEqual(self.dev.calls, [("peek", 1500)] * 25)

    def test_equal_thresholds_and_capped_dense_wait(self):
        for fd in range(512):
            self.op("open", 7, fd, 0)
            self.op("watch", 7, 1, fd, 2, fd)
        self.op("write", 0, 2)
        self.dev.calls.clear()
        self.assertEqual(self.op("wait", 7, 1, 2), [[0, 1, 0, 2], [1, 1, 1, 2]])
        self.assertEqual(self.dev.calls, [("peek", 0), ("peek", 0)])
        self.op("read", 7, 511, 1)
        self.assertEqual(self.op("wait", 7, 1, 512), [])
        self.op("write", 0, 1)
        self.assertEqual(len(self.op("wait", 7, 1, 512)), 512)

    def test_input_and_return_are_not_shared(self):
        ops = [["open", 0, 1, 2], ["watch", 0, 3, 1, 1, 4], ["write", 2, 5]]
        original = deepcopy(ops)
        for op in ops:
            self.kernel.apply(op)
        self.assertEqual(ops, original)
        ops[1][-1] = 100
        first = self.op("wait", 0, 3, 1)
        first[0][2] = 900
        self.assertEqual(self.op("wait", 0, 3, 1), [[1, 1, 4, 5]])

    def check_tree(self, root, pairs):
        if root is None:
            return 0
        left = self.check_tree(root.left, pairs)
        pairs.append((root.key, root.watch))
        right = self.check_tree(root.right, pairs)
        self.assertLessEqual(abs(left - right), 1)
        self.assertEqual(root.height, 1 + max(left, right))
        return root.height

    def check_indexes(self):
        reverse, ready = {}, {}
        for (pid, fd), slot in self.kernel._slots.items():
            for q, item in slot.watches.items():
                self.assertEqual((item.fd, item.generation), (fd, slot.generation))
                self.assertEqual(item.queue, (pid, q))
                self.assertEqual(item.ready, self.dev.levels[slot.device] >= item.low)
                reverse.setdefault(slot.device, []).append(((item.low, item.ticket), item))
                if item.ready:
                    ready.setdefault((pid, q), []).append((item.ticket, item))
        for index, expected in [(self.kernel._by_device, reverse), (self.kernel._ready, ready)]:
            self.assertEqual(index.keys(), expected.keys())
            for group, root in index.items():
                pairs = []
                self.check_tree(root, pairs)
                self.assertEqual(pairs, sorted(expected[group], key=lambda pair: pair[0]))
                self.assertEqual(len(pairs), len({key for key, _ in pairs}))

    def test_churn_keeps_both_indexes_exact(self):
        rng = Random(41629)
        for fd in range(96):
            self.op("open", 1, fd, fd % 3)
            self.op("watch", 1, 0, fd, 1, fd)
        for i in range(3000):
            fd, q = rng.randrange(96), rng.randrange(3)
            kind = rng.randrange(7)
            if kind == 0:
                self.op("close", 1, fd)
                self.op("open", 1, fd, rng.randrange(3))
            elif kind == 1:
                self.op("unwatch", 1, q, fd)
            elif kind == 2:
                self.op("read", 1, fd, rng.randrange(18))
            elif kind == 3:
                self.op("write", rng.randrange(3), rng.randrange(16))
            else:
                self.op("watch", 1, q, fd, rng.randrange(1, 12), i)
            if i % 17 == 0:
                self.check_indexes()
        self.check_indexes()
        for fd in range(96):
            self.op("close", 1, fd)
        self.check_indexes()
        self.assertEqual(self.kernel._ready, {})
        self.assertEqual(self.kernel._by_device, {})


if __name__ == "__main__":
    unittest.main()
