"""单线程教学内核。所有可读量都从注入的 devices 获取。"""


class _Node:
    """同一种 AVL 节点用于两个索引。节点不属于注册项本身。"""

    __slots__ = ("key", "watch", "left", "right", "height")

    def __init__(self, key, watch):
        self.key = key
        self.watch = watch
        self.left = self.right = None
        self.height = 1


def _height(n):
    return n.height if n is not None else 0


def _update(n):
    n.height = 1 + max(_height(n.left), _height(n.right))
    return n


def _left(n):
    top = n.right
    n.right = top.left
    top.left = _update(n)
    return _update(top)


def _right(n):
    top = n.left
    n.left = top.right
    top.right = _update(n)
    return _update(top)


def _balance(n):
    gap = _height(n.left) - _height(n.right)
    if gap > 1:
        if _height(n.left.left) < _height(n.left.right):
            n.left = _left(n.left)
        return _right(n)
    if gap < -1:
        if _height(n.right.right) < _height(n.right.left):
            n.right = _right(n.right)
        return _left(n)
    return _update(n)


def _insert(n, key, watch):
    if n is None:
        return _Node(key, watch)
    if key < n.key:
        n.left = _insert(n.left, key, watch)
    elif key > n.key:
        n.right = _insert(n.right, key, watch)
    else:
        raise AssertionError("duplicate index key")
    return _balance(n)


def _erase(n, key):
    if n is None:
        raise AssertionError("missing index key")
    if key < n.key:
        n.left = _erase(n.left, key)
    elif key > n.key:
        n.right = _erase(n.right, key)
    elif n.left is None:
        return n.right
    elif n.right is None:
        return n.left
    else:
        successor = n.right
        while successor.left is not None:
            successor = successor.left
        n.key, n.watch = successor.key, successor.watch
        n.right = _erase(n.right, successor.key)
    return _balance(n)


def _discard(index, group, key):
    root = _erase(index[group], key)
    if root is None:
        del index[group]
    else:
        index[group] = root


def _crossed(root, lower, upper):
    """按 (low, ticket) 中序枚举 lower < low <= upper，跳过不相交子树。"""
    stack = []
    n = root
    while n is not None or stack:
        while n is not None:
            if n.key[0] <= lower:
                n = n.right
            else:
                stack.append(n)
                n = n.left
        if not stack:
            return
        n = stack.pop()
        if n.key[0] > upper:
            return
        yield n.watch
        n = n.right


class _Slot:
    __slots__ = ("device", "generation", "watches")

    def __init__(self, device, generation):
        self.device = device
        self.generation = generation
        self.watches = {}  # 队列编号 -> 注册


class _Watch:
    __slots__ = ("queue", "fd", "generation", "ticket", "low", "tag", "ready")

    def __init__(self, queue, fd, generation, ticket, low, tag):
        self.queue = queue
        self.fd = fd
        self.generation = generation
        self.ticket = ticket
        self.low = low
        self.tag = tag
        self.ready = False


class Kernel:
    def __init__(self, devices):
        self._devices = devices
        self._generations = {}  # 关闭后仍需保留槽位代次
        self._slots = {}        # (pid, fd) -> 当前槽位
        self._by_device = {}    # device -> 按 (low, ticket) 排列的注册树
        self._ready = {}        # (pid, q) -> 按 ticket 排列的就绪树
        self._ticket = 0

    def _set_ready(self, watch, amount):
        now = amount >= watch.low
        if now == watch.ready:
            return
        queue = watch.queue
        if now:
            self._ready[queue] = _insert(self._ready.get(queue), watch.ticket, watch)
        else:
            _discard(self._ready, queue, watch.ticket)
        watch.ready = now

    def _notify(self, device, before, after):
        lower, upper = min(before, after), max(before, after)
        # 遍历期间只改就绪树，不改设备索引。
        for watch in _crossed(self._by_device.get(device), lower, upper):
            self._set_ready(watch, after)

    def _watch(self, pid, q, fd, low, tag):
        slot = self._slots[pid, fd]
        device = slot.device
        root = self._by_device.get(device)
        watch = slot.watches.get(q)
        if watch is None:
            self._ticket += 1
            watch = _Watch((pid, q), fd, slot.generation, self._ticket, low, tag)
            slot.watches[q] = watch
        else:
            watch.tag = tag
            if watch.low == low:
                return
            root = _erase(root, (watch.low, watch.ticket))
            watch.low = low
        self._by_device[device] = _insert(root, (low, watch.ticket), watch)
        self._set_ready(watch, self._devices.peek(device))

    def _detach(self, slot, watch):
        _discard(self._by_device, slot.device, (watch.low, watch.ticket))
        if watch.ready:
            _discard(self._ready, watch.queue, watch.ticket)

    def _wait(self, pid, q, limit):
        node = self._ready.get((pid, q))
        if node is None or limit == 0:
            return []
        stack = []
        out = []
        while len(out) < limit and (node is not None or stack):
            while node is not None:
                stack.append(node)
                node = node.left
            node = stack.pop()
            watch = node.watch
            slot = self._slots[pid, watch.fd]
            if slot.generation != watch.generation or slot.watches[q] is not watch:
                raise AssertionError("stale registration")
            amount = self._devices.peek(slot.device)
            out.append([watch.fd, watch.generation, watch.tag, amount])
            node = node.right
        return out

    def apply(self, op):
        kind = op[0]
        if kind == "wait":
            return self._wait(op[1], op[2], op[3])
        if kind == "write":
            _, device, count = op
            after = self._devices.push(device, count)
            if count and device in self._by_device:
                self._notify(device, after - count, after)
            return after
        if kind == "read":
            _, pid, fd, count = op
            device = self._slots[pid, fd].device
            taken = self._devices.drain(device, count)
            if taken and device in self._by_device:
                after = self._devices.peek(device)
                self._notify(device, after + taken, after)
            return taken
        if kind == "open":
            _, pid, fd, device = op
            key = pid, fd
            generation = self._generations.get(key, 0) + 1
            self._generations[key] = generation
            self._slots[key] = _Slot(device, generation)
            return generation
        if kind == "watch":
            _, pid, q, fd, low, tag = op
            self._watch(pid, q, fd, low, tag)
            return None
        if kind == "unwatch":
            _, pid, q, fd = op
            slot = self._slots.get((pid, fd))
            if slot is None or q not in slot.watches:
                return False
            self._detach(slot, slot.watches.pop(q))
            return True
        if kind == "close":
            _, pid, fd = op
            slot = self._slots.pop((pid, fd))
            for watch in slot.watches.values():
                self._detach(slot, watch)
            return None
        raise ValueError("unknown operation")
