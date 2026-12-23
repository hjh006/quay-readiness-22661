"""共享的只读运行约束。"""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def frozen():
    if sys.version_info[:2] != (3, 12) or not sys.platform.startswith("linux") or not __debug__:
        raise ValueError("B0: Linux, Python 3.12 and assertions required")
    files = json.loads((ROOT / "tests/frozen.json").read_text())
    if len(files) != 27:
        raise ValueError("B0: unexpected frozen file count")
    for path, digest in files.items():
        source = ROOT / path
        if not source.is_file() or source.is_symlink() or sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError("B0: frozen input changed: " + path)
    return len(files)


def different(a, b, path="$"):
    if type(a) is not type(b):
        return {"path": path, "expected_type": type(a).__name__,
                "actual_type": type(b).__name__}
    if isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            mismatch = different(x, y, path + f"[{i}]")
            if mismatch:
                return mismatch
        if len(a) != len(b):
            return {"path": path + ".length", "expected": len(a), "actual": len(b)}
    elif a != b:
        return {"path": path, "expected": a, "actual": b}
    return None
