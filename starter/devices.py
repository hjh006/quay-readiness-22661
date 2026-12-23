"""由验证方持有的内存设备。仅三个操作属于 Kernel 可用的接口。"""


class Devices:
    def __init__(self):
        self._data = {}
        self.calls = 0
        self.writes = 0
        self.reads = 0

    def peek(self, device):
        self.calls += 1
        return self._data.get(device, 0)

    def push(self, device, n):
        self.calls += 1
        self.writes += 1
        self._data[device] = self._data.get(device, 0) + n
        return self._data[device]

    def drain(self, device, n):
        self.calls += 1
        self.reads += 1
        have = self._data.get(device, 0)
        used = min(n, have)
        self._data[device] = have - used
        return used
