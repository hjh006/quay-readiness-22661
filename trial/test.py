"""Public-interface checks with synthetic devices and an independent list model."""

import random
import unittest

from engine import Kernel


class RecordingDevice:
    """Test double. Record only public method calls, never inspect the kernel."""

    def __init__(self):
        self.log = []
        self._amounts = {}

    def peek(self, d):
        self.log.append(("peek", d))
        return self._amounts.get(d, 0)

    def push(self, d, n):
        self.log.append(("push", d, n))
        self._amounts[d] = self._amounts.get(d, 0) + n
        return self._amounts[d]

    def drain(self, d, n):
        self.log.append(("drain", d, n))
        have = self._amounts.get(d, 0)
        used = min(n, have)
        self._amounts[d] = have - used
        return used


class WaitChecks(unittest.TestCase):
    def setUp(self):
        self.service = RecordingDevice()
        self.apply = Kernel(self.service).apply

    def test_zero_and_repeated_alias_observations(self):
        self.assertEqual(self.apply(["write", 5, 0]), 0)
        self.assertEqual(self.apply(["write", 5, 8]), 8)
        for fd in (8, 1, 4):
            self.apply(["open", 2, fd, 5])
            self.apply(["watch", 2, 3, fd, 8, fd + 1])
        self.assertEqual(self.apply(["read", 2, 4, 0]), 0)
        writes = [entry for entry in self.service.log if entry[0] != "peek"]
        self.assertEqual(writes, [("push", 5, 0), ("push", 5, 8), ("drain", 5, 0)])
        self.service.log.clear()
        self.assertEqual(self.apply(["wait", 2, 3, 0]), [])
        w = ["wait", 2, 3, 2]
        first = self.apply(w)
        self.assertEqual(first, [[8, 1, 9, 8], [1, 1, 2, 8]])
        first[0][2] = 88  # A caller may modify its own copy.
        second = self.apply(w)
        self.assertEqual(second, [[8, 1, 9, 8], [1, 1, 2, 8]])
        self.assertEqual(self.service.log, [("peek", 5)] * 4)
        self.apply(["write", 5, 9])
        self.assertEqual(second[0], [8, 1, 9, 8])
        self.assertEqual(self.apply(w)[0], [8, 1, 9, 17])
        self.assertEqual(w, ["wait", 2, 3, 2])

    def test_order_after_reversal_updates_and_reinsertion(self):
        w = ["wait", 4, 7, 5]
        for fd in (12, 0, 8):
            self.apply(["open", 4, fd, fd])
            self.apply(["watch", 4, 7, fd, 2, 9])
        for fd in (8, 0, 12):
            self.apply(["write", fd, 2])
        self.assertEqual([row[0] for row in self.apply(w)], [12, 0, 8])
        self.apply(["watch", 4, 7, 12, 3, 2])
        self.assertEqual([row[0] for row in self.apply(w)], [0, 8])
        self.apply(["write", 12, 1])
        self.assertEqual(self.apply(w)[0], [12, 1, 2, 3])
        self.assertIs(self.apply(["unwatch", 4, 7, 12]), True)
        self.assertIs(self.apply(["unwatch", 4, 7, 12]), False)
        self.apply(["watch", 4, 7, 12, 1, 7])
        self.assertEqual(self.apply(w)[-1], [12, 1, 7, 3])

    def test_cross_process_thresholds_and_reopen(self):
        big = 1 << 90
        for p in (0, big):
            self.apply(["open", p, 5, big])
            self.apply(["watch", p, 1, 5, p + 1, p])
            self.apply(["watch", p, 2, 5, big, big])
        self.apply(["write", big, big + 1])
        self.assertEqual(self.apply(["read", 0, 5, 1]), 1)
        self.assertEqual(self.apply(["wait", big, 1, 1]), [])
        self.assertEqual(self.apply(["wait", big, 2, big]), [[5, 1, big, big]])
        self.apply(["close", 0, 5])
        self.assertIs(self.apply(["unwatch", 0, 2, 5]), False)
        self.assertEqual(self.apply(["open", 0, 5, 2]), 2)
        self.apply(["write", 2, big + 1])
        for q in (1, 2):
            self.assertEqual(self.apply(["wait", 0, q, 1]), [])
        self.apply(["close", 0, 5])
        self.assertEqual(self.apply(["open", 0, 5, big]), 3)
        self.apply(["watch", 0, 1, 5, big, 11])
        self.assertEqual(self.apply(["wait", 0, 1, 1]), [[5, 3, 11, big]])
        self.assertEqual(self.apply(["read", big, 5, big + 1]), big)
        self.assertEqual(self.apply(["wait", 0, 1, 1]), [])
        self.assertEqual(self.apply(["wait", big, 2, 1]), [])

    def test_tied_thresholds_and_nonsequential_deletions(self):
        fds = list(range(512))
        random.Random(831).shuffle(fds)
        for fd in fds:
            self.apply(["open", 9, fd, 0])
            self.apply(["watch", 9, 0, fd, fd % 7 + 1, fd])
        self.apply(["write", 0, 7])
        for fd in fds[1::3]:
            self.apply(["close", 9, fd])
        keep = [f for i, f in enumerate(fds) if i % 3 != 1]
        for have in range(7, -1, -1):
            actual = self.apply(["wait", 9, 0, 1024])
            self.assertEqual(actual, [[f, 1, f, have] for f in keep if f % 7 < have])
            self.apply(["read", 9, keep[0], 1])

    def test_sparse_trace_including_setup(self):
        width = 1536
        for p in range(4):
            for f in range(width):
                self.apply(["open", p, f, p * width + f])
                self.apply(["watch", p, 0, f, 1, 7])
        for cycle in range(480):
            p, f = cycle % 4, width - 1 - cycle // 4
            d = p * width + f
            self.assertEqual(self.apply(["write", d, 3]), 3)
            wait = ["wait", p, 0, 4]
            for have in (3, 3, 2, 0):
                if have in (2, 0):
                    n = 1 if have == 2 else 2
                    self.assertEqual(self.apply(["read", p, f, n]), n)
                start = len(self.service.log)
                self.assertEqual(self.apply(wait), [[f, 1, 7, have]] if have else [])
                self.assertEqual(self.service.log[start:], [("peek", d)] if have else [])
        # Setup peeks, one push, two drain+peek pairs and three delivered peeks.
        self.assertEqual(len(self.service.log), 4 * width + 480 * 8)

    def test_differential_online(self):
        rng = random.Random(3364)
        # Simple oracle with explicit registration lists and no ready index.
        amount = [0] * 5
        live, generations, queues = {}, {}, {}
        for step in range(12000):
            p, f, q = rng.randrange(3), rng.randrange(8), rng.randrange(3)
            key = p, f
            queue = queues.setdefault((p, q), [])
            choices = ["write", "unwatch", "wait", "wait"]
            choices += ["read", "watch", "watch", "close"] if key in live else ["open"]
            kind = rng.choice(choices)
            n = rng.randrange(10)
            expected = None
            if kind == "write":
                d = rng.randrange(5)
                op = [kind, d, n]
                amount[d] += n
                expected = amount[d]
            elif kind == "open":
                d = rng.randrange(5)
                op = [kind, p, f, d]
                live[key] = d
                expected = generations[key] = generations.get(key, 0) + 1
            elif kind == "close":
                op = [kind, p, f]
                del live[key]
                for (owner, _), entries in queues.items():
                    if owner == p:
                        entries[:] = [e for e in entries if e[0] != f]
            elif kind == "read":
                op = [kind, p, f, n]
                d = live[key]
                expected = min(amount[d], n)
                amount[d] -= expected
            elif kind == "watch":
                op = [kind, p, q, f, n + 1, step]
                pos = next((i for i, e in enumerate(queue) if e[0] == f), len(queue))
                queue[pos:pos + 1] = [(f, n + 1, step)]
            elif kind == "unwatch":
                op = [kind, p, q, f]
                expected = any(e[0] == f for e in queue)
                queue[:] = [e for e in queue if e[0] != f]
            else:
                op = [kind, p, q, n]
                expected = [
                    [fd, generations[p, fd], tag, amount[live[p, fd]]]
                    for fd, low, tag in queue if amount[live[p, fd]] >= low
                ][:n]
            actual = self.apply(op.copy())
            self.assertIs(type(actual), type(expected), (step, op))
            self.assertEqual(actual, expected, (step, op))


if __name__ == "__main__":
    unittest.main()
