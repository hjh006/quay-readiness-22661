# 岬湾教学内核 · 降低多进程事件就绪扫描开销

一道专家级操作系统性能优化题。四个模拟进程共有 6,144 个等待登记，绝大部分时间没有设备可读。目标是让等待的工作量随返回项数增长，同时保留跨进程别名、重复等待、电平触发、关闭重开和登记顺序。

**快速验收**　解压至空目录，在目录根使用 Linux 和 CPython 3.12。无需联网或安装第三方包。

```sh
set -eu
sha256sum -c SHA256SUMS
python3 verify.py --all
python3 bench.py
```

先看完整命令的退出码和 report.json 的 checks，再看 summary.solution、summary.trial 和每个用例的 first_diff。单独执行基准会产生新的一轮 benchmark.json。随包实录始终保存在 evidence/。给答题者分发时只给 task.md 与 starter/，请勿把含参考解的整包当作试题输入。

## 四项验收导航

| 验收点 | 从哪里查 | 怎么验 |
|---|---|---|
| 一道可复现的完整性能优化题 | task.md、ENVIRONMENT.md、starter/、solution/、tests/ | 按上方入口复测。题面固定 API 和压力门槛，补丁可在起始工程独立还原。solution/notes.md 给出不变量及代价 |
| 可执行评分和阻断 | RUBRIC.md、BLOCKING.md、verify.py、bench.py | 查看 60 分实测结果，另核对代码、测试、修改范围和规范共 40 分的逐项证据。故障对照应当被拦截 |
| 独立模型实际答题和判分 | trial/ATTEMPT.md、trial/answer.patch、trial/review.json、evidence/report.json | 对照答卷原件、重放自测，逐条比较实际结果，按同一标准评分 |
| 来源、使用范围与交付完整性 | SOURCES.md、SHA256SUMS、evidence/pretrial.sha256 | 对照合成来源和适用条件。核对完整包与试做前固定的 11 份输入 |

## 如何判断优化正确

1. **语义独立判定。** 小轨迹用历史登记流水和带符号的设备收支计算每个观察点的结果。判定器不导入基线或任一答卷。48 个编号包含 16 个核心和 32 个边界用例，共 2,344 步、601 次等待，每条轨迹独立重放两遍。探针检查设备写读、对返回项逐条 peek、返回类型、先前结果及输入是否被改变。
2. **对照真实错误。** 基线、参考解、试做各 48/48。参考解基础 6 项、新增 9 项通过，试做基础 6 项、新增 6 项通过。将参考解跨阈值更新的 ≥ 改成 >，故障版仅通过 15/48，触发 B1、B2。运行 `python3 verify.py --case alias_fanout`，零基第 8 步的结果长度应为 1，故障版为 0。完整包退出 0 包含这一故障被抓住的检查。
3. **看连续结果。** level_twice 两次等待均得到 `[[8,1,6,3]]`，读尽后返回 `[]`。reuse 在关闭并重新登记后仅返回新代次 `[[3,2,9,5]]`。可用 `python3 verify.py --case reuse` 单独重放。更多编号见 evidence/cases.txt。
4. **把开销分开。** 参考解让设备阈值索引只通知实际跨越的登记，队列就绪树按注册顺序返回前 k 项。每次返回前校验槽的代次与登记身份。等待不会消耗就绪状态。密集扇出或大量注册后很少等待时，维护索引未必划算。

## 固定压力实测

四进程各 1,536 个登记。480 轮从尾部区域选择槽，每轮写入、连续等待、部分读取、再等、读尽、再等。总计 15,648 步、1,920 次等待。压力真值按每轮从空到空的已知状态独立构造。下表采用单独执行 python3 bench.py 的实录，原始七次纳秒数在 evidence/bench.stdout。

| 实现 | 注册触达 | 通知触达 | 等待触达 | 总触达 | 七次中位 ms | 加速比 | 跟踪峰值字节 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 全扫描 | 0 | 1,440 | 2,949,120 | 2,950,560 | 3139.105 | 1.00× | 2,354,264 |
| 参考解 | 6,144 | 2,400 | 1,440 | 9,984 | 72.586 | 43.25× | 5,245,616 |
| 独立试做 | 6,144 | 2,400 | 1,440 | 9,984 | 74.602 | 42.08× | 5,344,424 |

触达指 peek、push、drain 的调用次数，同一设备多次访问分别计数。参考解总触达压缩约 295.53 倍，等待触达压缩 2,048 倍，代价是注册访问与索引内存上升。每个实现交替预热两遍，七轮交替正逆顺序。计时包含内核构造、登记、运行和输出收集，不含输入生成、验值与跟踪分配。tracemalloc 另跑一次统计 Python 分配峰值，不能等同常驻内存。评分轮的参考解和试做分别为 26.39 倍、25.95 倍，两者在该轮均达到四项性能门槛。墙钟波动明显，请同时核对操作计数。所有数字限于此合成负载，不能代表真实操作系统调度或并发 I/O 延迟。

## 文件索引

| 相对目录 | 内容 |
|---|---|
| 根目录 | README.md、task.md、ENVIRONMENT.md、RUBRIC.md、BLOCKING.md、SOURCES.md、verify.py、bench.py、SHA256SUMS |
| starter/ | engine.py、devices.py、run.py、sample.json、test_base.py、SEED.txt |
| solution/ | engine.py、test.py、notes.md、answer.patch、review.json |
| tests/ | oracle.py、cases.py、driver.py、common.py、workload.py、profile.json、frozen.json |
| trial/ | ATTEMPT.md、engine.py、test.py、notes.md、answer.patch、review.json、replay.stdout、replay.stderr、replay.exit |
| evidence/ | commands.txt、environment.txt、pretrial.sha256、cases.txt、report.json、poll.tsv、verify-benchmark.json、benchmark.json、verify.stdout、verify.stderr、verify.exit、bench.stdout、bench.stderr、bench.exit |

共 50 个文件。SHA256SUMS 覆盖除其自身以外的 49 个文件。tests/frozen.json 校验 27 个固定输入和判分文件。完整性校验用于检测内容变化，不代替可信来源验证。
