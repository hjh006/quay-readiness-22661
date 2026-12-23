import unittest

from run import run


class Behavior(unittest.TestCase):
    def test_level(self):
        w = ["wait", 3, 0, 1]
        self.assertEqual(run([["open", 3, 5, 8], ["watch", 3, 0, 5, 1, 7],
                              ["write", 8, 2], w, w, ["read", 3, 5, 3], w]),
                         [1, None, 2, [[5, 1, 7, 2]], [[5, 1, 7, 2]], 2, []])

    def test_empty(self):
        self.assertEqual(run([["unwatch", 7, 4, 9], ["wait", 7, 4, 1]]), [False, []])

    def test_close(self):
        ops = [["open", 1, 4, 2], ["watch", 1, 0, 4, 2, 9], ["write", 2, 7],
               ["close", 1, 4], ["open", 1, 4, 2], ["wait", 1, 0, 2]]
        self.assertEqual(run(ops), [1, None, 7, None, 2, []])

    def test_alias(self):
        ops = [["open", 0, 1, 2], ["open", 1, 1, 2], ["watch", 0, 1, 1, 2, 5],
               ["write", 2, 4], ["read", 1, 1, 3], ["wait", 0, 1, 5]]
        self.assertEqual(run(ops), [1, 1, None, 4, 3, []])

    def test_no_rotation(self):
        w = ["wait", 1, 3, 1]
        ops = [["open", 1, 9, 2], ["open", 1, 6, 2], ["write", 2, 4],
               ["watch", 1, 3, 9, 2, 1], ["watch", 1, 3, 6, 2, 2], w, w]
        self.assertEqual(run(ops)[-2:], [[[9, 1, 1, 4]], [[9, 1, 1, 4]]])

    def test_reconfigure(self):
        w = ["wait", 1, 3, 1]
        ops = [["open", 1, 9, 2], ["write", 2, 4], ["watch", 1, 3, 9, 5, 7],
               w, ["watch", 1, 3, 9, 3, 6], w]
        self.assertEqual(run(ops)[-3:], [[], None, [[9, 1, 6, 4]]])


if __name__ == "__main__":
    unittest.main()
