"""离线评测。从任意可写目录调用，本文件的相对位置用于查找冻结输入。"""
import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
from common import ROOT, different, frozen
from cases import cases
from oracle import evaluate
from workload import PROFILE

NEW = ("engine.py", "test.py", "notes.md")
CONTROL = ("starter", "mutant")


def execute(args, cwd, data="", hide=False):
    cmd = [sys.executable, "-B", *args]
    logical = ["python3", "-B"]
    for arg in args:
        if Path(arg).is_absolute():
            if Path(arg).is_relative_to(ROOT):
                arg = "$ROOT/" + str(Path(arg).relative_to(ROOT))
            else:
                arg = "$WORK/" + Path(arg).name
        logical.append(arg)
    where = "$WORK/" + cwd.name
    try:
        p = subprocess.run(cmd, cwd=cwd, input=data, text=True, capture_output=True,
                           timeout=PROFILE["max_process_seconds"])
        return {"command": logical, "cwd": where,
                "exit": p.returncode, "stderr": p.stderr,
                "stdout": p.stdout if not hide or p.returncode else "(decoded in cases)"}, p.stdout
    except subprocess.TimeoutExpired:
        return {"command": logical, "cwd": where,
                "exit": None, "stderr": "timeout", "stdout": ""}, ""


def materialize(name, work, candidate):
    target = work / name
    shutil.copytree(ROOT / "starter", target)
    if name == "starter":
        return target
    source = candidate if name == "candidate" else ROOT / ("solution" if name == "mutant" else name)
    if name == "candidate":
        allowed = set(NEW) | {p.name for p in target.iterdir()}
        for path in source.iterdir():
            if path.name not in allowed or path.is_symlink() or not path.is_file():
                raise ValueError("B4: unexpected entry in candidate")
            if path.name not in NEW and path.read_bytes() != (target / path.name).read_bytes():
                raise ValueError("B4: changed starter input " + path.name)
    for f in NEW:
        if not (source / f).is_file():
            raise ValueError("B4: missing answer file " + f)
        shutil.copyfile(source / f, target / f)
    if name == "mutant":
        engine = target / "engine.py"
        text = engine.read_text()
        old = "now = amount >= watch.low"
        if text.count(old) != 1:
            raise ValueError("B0: invalid fault injection site")
        engine.write_text(text.replace(old, "now = amount > watch.low"))
    return target


def execute_answer(name, folder, pool):
    sample = (folder / "sample.json").read_text()
    cli, stdout = execute(["run.py"], folder, sample)
    try:
        cli["ok"] = cli["exit"] == 0 and different(evaluate(json.loads(sample)), json.loads(stdout)) is None
    except ValueError:
        cli["ok"] = False
    # 负对照仅观察对外语义与入口，避免将故意失败的测试堆栈写入交付。
    basic = extra = None
    if name != "mutant":
        basic, _ = execute(["test_base.py"], folder)
    if name not in CONTROL:
        extra, _ = execute(["test.py"], folder)
    incoming = json.dumps([c["ops"] for c in pool])
    batch, data = execute(["-I", str(ROOT / "tests/driver.py")], folder, incoming, True)
    try:
        rows = json.loads(data) if batch["exit"] == 0 else []
        if not isinstance(rows, list) or len(rows) != len(pool):
            rows = []
    except ValueError:
        rows = []
    process = {"cli": cli, "base": basic, "added": extra, "batch": batch}
    return process, rows


def compare(pool, name, run, rows):
    blockers = set()
    if not run["cli"]["ok"] or not rows or (run["base"] and run["base"]["exit"] != 0):
        blockers.add("B1")
    if run["added"] and run["added"]["exit"] != 0:
        blockers.add("B1")
    hits = {"core": 0, "edge": 0}
    first = None
    for i, c in enumerate(pool):
        r = rows[i] if rows else {"values": None, "errors": [], "stable": False, "work": None}
        mismatch = different(c["expected"], r["values"])
        if mismatch is not None or not r["stable"]:
            blockers.add("B1")
            if c["group"] == "core":
                blockers.add("B2")
        if r["errors"]:
            blockers.add("B3")
        passed = mismatch is None and r["stable"] and not r["errors"]
        if passed:
            hits[c["group"]] += 1
        elif first is None:
            first = c["id"]
        c[name] = {"actual": r["values"], "first_diff": mismatch, "passed": passed,
                   "contract_errors": r["errors"], "stable": r["stable"], "touches": r["work"]}
    return {"passed": sum(hits.values()), "by_group": hits, "blockers": sorted(blockers),
            "first_failed_case": first}


def score(name, item, pool, benchmark, run):
    sizes = {g: sum(c["group"] == g for c in pool) for g in ("core", "edge")}
    semantic = sum(Fraction(points * item["by_group"][group], sizes[group])
                   for group, points in (("core", 30), ("edge", 10)))
    performance = 0
    if not item["blockers"] and name in benchmark:
        performance = benchmark[name]["score"]
    item["performance_measured"] = name in benchmark
    item.update(behavior_40=float(semantic), performance_20=performance,
                measured_60=float(semantic + performance))
    if name in CONTROL:
        return
    if name == "candidate":
        item["review_required"] = True
        return
    review = json.loads((ROOT / name / "review.json").read_text())
    marks = review["marks"]
    if set(marks) != {"Q1", "Q2", "Q3", "T1", "T2", "T3", "S", "F"}:
        raise ValueError("B0: incomplete review")
    for m in marks.values():
        if m["points"] not in (0, 3, 5) or not m["evidence"]:
            raise ValueError("B0: invalid mark")
    item["recorded_review_40"] = sum(m["points"] for m in marks.values())
    tested = run["added"] and run["added"]["exit"] == 0
    manual = sum(m["points"] for k, m in marks.items() if tested or not k.startswith("T"))
    item["blockers"] = sorted(set(item["blockers"] + review["blockers"]))
    item["review_40"] = manual
    item["review"] = name + "/review.json"
    item["total_100"] = round(float(semantic + performance + manual), 2)
    item["accepted_by_rubric"] = (not item["blockers"] and semantic == 40
                                  and performance == 20 and item["total_100"] >= 85)


def table(report):
    with Path("poll.tsv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["case", "engine", "register", "notify", "collect", "total"])
        for c in report["cases"]:
            for name in report["runs"]:
                v = c[name]["touches"]
                if v:
                    writer.writerow([c["id"], name, v["register"], v["notify"], v["collect"], sum(v.values())])
        for name, row in report["benchmark"].get("engines", {}).items():
            v = row["touches"]
            writer.writerow(["@pressure", name, v["register"], v["notify"], v["collect"], v["total"]])


def timing_groups(trial_ok, candidate_ok):
    """优先同组对比。若共同计时异常，保留单独对照的机会。"""
    yield trial_ok, candidate_ok
    if trial_ok and candidate_ok:
        yield True, False
        yield False, True
    if trial_ok or candidate_ok:
        yield False, False


def main():
    parser = argparse.ArgumentParser()
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--all", action="store_true")
    choice.add_argument("--list", action="store_true")
    choice.add_argument("--case", metavar="ID")
    parser.add_argument("--candidate", type=Path, help="trusted local answer, --all only")
    args = parser.parse_args()
    n = frozen()
    if Path.cwd().resolve() == (ROOT / "evidence").resolve():
        raise ValueError("use a separate working directory")
    pool = cases()
    if len({c["id"] for c in pool}) != len(pool):
        raise ValueError("B0: duplicate case id")
    if args.candidate and not args.all:
        raise ValueError("candidate requires --all")
    if args.list:
        for c in pool:
            print(c["id"], c["group"], len(c["ops"]))
        return 0
    if args.case is not None:
        pool = [c for c in pool if c["id"] == args.case]
        if not pool:
            raise ValueError("unknown case id")
    print("Linux / Python", sys.version.split()[0], "| frozen", n, "| cases", len(pool))
    for c in pool:
        c["expected"] = evaluate(c["ops"])
    report = {"cases": pool, "runs": {}, "summary": {}, "benchmark": {}}
    summary = report["summary"]
    names = ["starter", "solution", "mutant", "trial"] + (["candidate"] if args.candidate else [])
    with TemporaryDirectory(prefix="readiness-") as temp:
        work = Path(temp)
        for name in names:
            folder = materialize(name, work, args.candidate)
            run, rows = execute_answer(name, folder, pool)
            report["runs"][name] = run
            summary[name] = compare(pool, name, run, rows)
        if args.all and not summary["starter"]["blockers"] and not summary["solution"]["blockers"]:
            # 保留失败记录。附加答卷不能拖累已经正确的对照组。
            include_trial = not summary["trial"]["blockers"]
            include_candidate = bool(args.candidate and not summary["candidate"]["blockers"])
            report["benchmark_attempts"] = []
            for include_trial, include_candidate in timing_groups(include_trial, include_candidate):
                cmd = [str(ROOT / "bench.py")]
                if not include_trial:
                    cmd += ["--skip-trial"]
                if include_candidate:
                    cmd += ["--candidate", str(work / "candidate")]
                dest = work / ("timing-" + str(len(report["benchmark_attempts"])))
                dest.mkdir()
                status, _ = execute(cmd, dest)
                report["benchmark_attempts"].append(status)
                if status["exit"] in (0, 1) and (dest / "benchmark.json").is_file():
                    report["benchmark"] = json.loads((dest / "benchmark.json").read_text())
                    shutil.copyfile(dest / "benchmark.json", "benchmark.json")
                    break
    if args.all:
        for name in names:
            score(name, summary[name], pool, report["benchmark"].get("engines", {}),
                  report["runs"][name])
    for name, row in summary.items():
        print(f"{name}: {row['passed']}/{len(pool)}",
              "first=" + str(row["first_failed_case"] or "-"),
              "blockers=" + (",".join(row["blockers"]) or "-"),
              "total=" + str(row.get("total_100", "n/a")))
    checks = {"baseline": not summary["starter"]["blockers"],
              "reference": not summary["solution"]["blockers"],
              "frozen": frozen() == n}
    if args.all:
        checks["reference"] = summary["solution"]["accepted_by_rubric"]
        checks["mutant_detected"] = summary["mutant"]["passed"] < len(pool)
        if args.candidate:
            row = summary["candidate"]
            checks["candidate_automatic"] = not row["blockers"] and row["measured_60"] == 60
    report["checks"] = checks
    table(report)
    Path("report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print("checks:", json.dumps(checks, sort_keys=True))
    code = 0 if all(checks.values()) else 1
    print("report.json poll.tsv | exit", code)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as exc:
        print("Verification aborted:", exc, file=sys.stderr)
        sys.exit(2)
