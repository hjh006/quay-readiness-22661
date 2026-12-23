"""功能正确的全扫描起点。仅用注入的设备服务获取缓冲状态。"""


class Kernel:
    def __init__(self, devices):
        self.devices = devices
        self.epochs = {}
        self.opened = {}
        self.queues = {}

    def apply(self, op):
        kind, *args = op
        if kind == "write":
            return self.devices.push(*args)
        pid = args[0]
        slot = pid, args[1]
        if kind == "open":
            gen = self.epochs.get(slot, 0) + 1
            self.epochs[slot] = gen
            self.opened[slot] = args[2], gen
            return gen
        if kind == "read":
            dev, _ = self.opened[slot]
            return self.devices.drain(dev, args[2])
        if kind == "close":
            del self.opened[slot]
            for (owner, _), watches in self.queues.items():
                if owner == pid:
                    watches.pop(slot[1], None)
            return None

        if kind == "watch":
            _, _, fd, low, tag = args
            self.queues.setdefault(slot, {})[fd] = low, tag
            return None
        watches = self.queues.get(slot, {})
        if kind == "unwatch":
            return watches.pop(args[2], None) is not None
        if kind == "wait":
            limit = args[2]
            ready = []
            for fd, (low, tag) in watches.items():
                if len(ready) == limit:
                    break
                dev, gen = self.opened[pid, fd]
                amount = self.devices.peek(dev)
                if amount >= low:
                    ready.append([fd, gen, tag, amount])
            return ready
        raise ValueError(kind)
