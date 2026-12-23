"""Incremental level-triggered waits over an injected, synchronous device service."""

from typing import NamedTuple


class _Watch(NamedTuple):
    order: int
    queue: tuple[int, int]
    fd: int
    low: int
    tag: int


class _Slot(NamedTuple):
    device: int
    generation: int
    watches: dict[int, _Watch]


# Both ordered indexes use AVL trees. Each individual tree has a single key type.
class _Node:
    __slots__ = ("key", "watch", "height", "left", "right")

    def __init__(self, key, watch):
        self.key = key
        self.watch = watch
        self.height = 1
        self.left = self.right = None


def _height(node):
    return node.height if node else 0


def _update(node):
    node.height = 1 + max(_height(node.left), _height(node.right))
    return node


def _left(root):
    pivot = root.right
    root.right = pivot.left
    pivot.left = _update(root)
    return _update(pivot)


def _right(root):
    pivot = root.left
    root.left = pivot.right
    pivot.right = _update(root)
    return _update(pivot)


def _balance(root):
    skew = _height(root.left) - _height(root.right)
    if skew > 1:
        child = root.left
        if _height(child.right) > _height(child.left):
            root.left = _left(child)
        return _right(root)
    if skew < -1:
        child = root.right
        if _height(child.left) > _height(child.right):
            root.right = _right(child)
        return _left(root)
    return _update(root)


def _put(root, key, watch):
    if root is None:
        return _Node(key, watch)
    if key < root.key:
        root.left = _put(root.left, key, watch)
    elif key > root.key:
        root.right = _put(root.right, key, watch)
    else:
        root.watch = watch
        return root
    return _balance(root)


def _discard(root, key):
    if root is None:
        return None
    if key < root.key:
        root.left = _discard(root.left, key)
    elif key > root.key:
        root.right = _discard(root.right, key)
    else:
        if root.left is None:
            return root.right
        if root.right is None:
            return root.left
        # Replace by the successor without changing any watch identity.
        successor = root.right
        while successor.left:
            successor = successor.left
        root.key, root.watch = successor.key, successor.watch
        root.right = _discard(root.right, successor.key)
    return _balance(root)


def _erase(index, group, key):
    root = _discard(index.get(group), key)
    if root is None:
        index.pop(group, None)
    else:
        index[group] = root


def _ordered(root, start=None, stop=None):
    """Yield watches in [start, stop), skipping whole subtrees below start."""
    stack = []
    while root or stack:
        while root:
            if start is not None and root.key < start:
                root = root.right
            else:
                stack.append(root)
                root = root.left
        if not stack:
            return
        root = stack.pop()
        if stop is not None and root.key >= stop:
            return
        yield root.watch
        root = root.right


class Kernel:
    def __init__(self, devices):
        self.devices = devices
        self._epochs = {}
        self._opened = {}
        self._thresholds = {}  # device -> AVL keyed by (low, order)
        self._ready = {}       # (pid, queue) -> AVL keyed by order
        self._serial = 0

    def _set_ready(self, watch, ready):
        queue = watch.queue
        if ready:
            self._ready[queue] = _put(self._ready.get(queue), watch.order, watch)
        else:
            _erase(self._ready, queue, watch.order)

    def _notify(self, device, before, after):
        """Only (smaller amount, larger amount] can change readiness."""
        root = self._thresholds.get(device)
        if root is None or before == after:
            return
        low, high = min(before, after), max(before, after)
        # Orders are positive. These bounds include every tie at high.
        for watch in _ordered(root, (low + 1, 0), (high + 1, 0)):
            self._set_ready(watch, after > before)

    def _unlink(self, device, watch):
        _erase(self._thresholds, device, (watch.low, watch.order))
        self._set_ready(watch, False)

    def _watch(self, pid, q, fd, low, tag):
        slot = self._opened[pid, fd]
        previous = slot.watches.get(q)
        if previous is None:
            self._serial += 1
            order = self._serial
        else:
            order = previous.order
            self._unlink(slot.device, previous)
        watch = _Watch(order, (pid, q), fd, low, tag)
        slot.watches[q] = watch
        root = self._thresholds.get(slot.device)
        self._thresholds[slot.device] = _put(root, (low, order), watch)
        if self.devices.peek(slot.device) >= low:
            self._set_ready(watch, True)

    def _wait(self, pid, q, limit):
        result = []
        if limit == 0:
            return result
        for watch in _ordered(self._ready.get((pid, q))):
            slot = self._opened[pid, watch.fd]
            amount = self.devices.peek(slot.device)
            result.append([watch.fd, slot.generation, watch.tag, amount])
            if len(result) == limit:
                break
        return result

    def apply(self, op):
        kind, *args = op
        if kind == "write":
            device, n = args
            after = self.devices.push(device, n)
            self._notify(device, after - n, after)
            return after
        if kind == "watch":
            return self._watch(*args)
        if kind == "wait":
            return self._wait(*args)
        if kind == "unwatch":
            pid, q, fd = args
            slot = self._opened.get((pid, fd))
            watch = slot.watches.pop(q, None) if slot else None
            if watch is None:
                return False
            self._unlink(slot.device, watch)
            return True

        key = args[0], args[1]
        if kind == "open":
            generation = self._epochs.get(key, 0) + 1
            self._epochs[key] = generation
            self._opened[key] = _Slot(args[2], generation, {})
            return generation
        if kind == "close":
            slot = self._opened.pop(key)
            for watch in slot.watches.values():
                self._unlink(slot.device, watch)
            return None
        if kind == "read":
            device = self._opened[key].device
            removed = self.devices.drain(device, args[2])
            if removed and device in self._thresholds:
                after = self.devices.peek(device)
                self._notify(device, after + removed, after)
            return removed
        raise ValueError(kind)
