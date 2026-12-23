# 运行与独立复验

## 环境

实测为 Linux x86_64，Debian GNU/Linux 13 (trixie)，CPython 3.12.16。主入口只用 Python 3.12 标准库。使用默认断言，禁用 -O 和 -OO。运行不需要网络、真实设备、账号、容器镜像或第三方包。建议使用干净的可写工作目录、可写临时目录及 UTF-8 区域设置。Linux 的 sha256sum 只用于校验归档，patch 和 POSIX shell 只用于下方额外复验与证据采集。无需安装 Harbor。本题按目录独立运行，未验证 Harbor 导入或其他解释器。

在解压根目录执行，正常复测不会更新 evidence/。每次全量验证会在当前目录写入 report.json、poll.tsv 以及成功测量时的 benchmark.json。单独跑基准会覆盖当前目录的 benchmark.json，单例会覆盖 report.json 与 poll.tsv。若需要保留结果，请分开运行或先复制输出。禁止在 evidence/ 内启动。

```sh
set -eu
sha256sum -c SHA256SUMS
sha256sum -c evidence/pretrial.sha256
python3 --version
python3 verify.py --all
python3 bench.py
```

verify.py 的全量模式会自动运行一轮完整基准。第二个命令用于独立复测，按本机的实际输出判定。单个子进程超时上限为 180 秒。CPU 繁忙时可参考原始命令、独立计数和超时记录，先排查运行环境，再在空闲环境中从完整副本复跑。不同轮次的计时不应逐字节比较。

## 从一个失败定位到一次操作

```sh
python3 verify.py --list
python3 verify.py --case alias_fanout
python3 -B -c 'import json; c=json.load(open("report.json"))["cases"][0]; print(c["mutant"]["first_diff"]); print(c["ops"][8], c["expected"][8], c["mutant"]["actual"][8])'
python3 verify.py --case level_twice
python3 verify.py --case reuse
```

位置从 0 开始。单例用于查看输入和分歧，不产生完整性能分或总分。验收结束后若要恢复全量报告，再运行一次全量命令或查阅 evidence/report.json。跨工作目录使用解压根下脚本的绝对路径，程序会按脚本位置读取题包。在报告中 $ROOT 表示题包根，$WORK 表示该次创建的临时工作区。标准入口和测试的输出在 runs 中，批量驱动器成功返回的 JSON 解码后按用例存入 cases。

## 还原补丁及复测独立答卷

以下命令对两个空目录分别执行。先检查补丁还原的文件与答卷原件，再从题目给定的启动方式跑基础测试、样例及新增测试。没有 patch 时可将每份答卷的三个同名文件覆盖到不同的 starter 副本来复跑。

```sh
set -eu
for answer in solution trial
do
    dest=$(mktemp -d)
    cp -R starter/. "$dest/"
    patch -d "$dest" -p1 < "$answer/answer.patch"
    for file in engine.py test.py notes.md
    do
        cmp "$dest/$file" "$answer/$file"
    done
    (cd "$dest" && python3 -B test_base.py && python3 -B run.py < sample.json && python3 -B test.py)
done
```

新答卷先进行来源和代码审查。若需给第三方作答，只分发 task.md 与 starter/，其余目录是评测侧资料。将审查过的 engine.py、test.py 和 notes.md 单独放进一个空目录，或只用这三份文件覆盖干净的 starter 副本。保留题包原件，另用以下命令，替换最后的相对路径。

```sh
python3 verify.py --all --candidate ../answer
```

候选目录不要放补丁、审阅表、链接、子目录或缓存。验证器直接执行受测 Python 代码，临时目录和超时并不提供操作系统级隔离。仅运行可信代码。对未知答卷请先用独立、无机密且无网络的环境复核。查看 summary.candidate、checks.candidate_automatic 与 benchmark_attempts。新答卷只给出实测 60 分和 review_required，余下 40 分按 RUBRIC.md 与具体代码逐项审阅。不要沿用内置答卷的审阅分。

## 退出码及记录

- verify.py 全量退出 0 表示冻结检查、基线、参考解、故障抓取通过。指定候选目录时另要求候选无自动阻断且实测满 60 分。模型试做允许如实失败，独立看 summary.trial。单例退出 0 仅说明基线、参考解和冻结检查通过。
- bench.py 的 0/1 反映参考解是否达到四项性能门槛。每份答卷实际表现见 engines。次数和峰值取自独立的计数、内存运行。退出 1 表示相应入口未通过，受控的参数、环境或冻结错误退出 2。其他未捕获的执行异常也应视为失败。
- evidence/commands.txt 为实测时执行的 shell 脚本，完整保留采集命令。它会覆盖证据，只应在另外一份副本根目录执行 sh evidence/commands.txt。常规复测请只使用上文入口。空的 stderr 或 stdout 按原始零字节保存，unittest 默认将进度写入 stderr。
