# 缺源班次与修订窗口复现手册

本手册复现 `fixtures/revision-window.json` 描述的同一窗口：清册有四名工人
（坐标 `w1=1 … w4=4`），`cap=6`，底重 `embed=10、head=20`。初始回包只有
坐标 2、3 的 `w2、w3`（坐标 1 的 `w1` 整班不回包），随后 `late` 是一次合法
补报：为 `embed` 同版修订 1 增补 `w4`，并把 `head` 推进到修订 2。

## 编码与落账规则

- 一个块在同一修订下只有一个一次仿射编码 `f(x)=a·x+b (mod 65537)`；工人
  份额是 `f(x_worker)`，块贡献是 `f(1)` 的有符号表示（余数 > 32768 时减
  65537，落在 `-32768..32768`）。
- 归约只使用该块**当前采用卡**列出的份额；至少两个不同坐标即可唯一重建
  直线，卡内全部份额必须与同一编码一致，否则采用事务以 `encoding-conflict`
  回滚，矛盾材料不会进入准备或安装。
- 整步所有块共用同一个精确比例：`peak=max(|贡献|)`，`factor = cap/peak`
  （精确分数），仅当 `peak > cap` 才缩放；`peak ≤ cap` 时 `factor=1`。
  有效变化量以整数或既约分数字符串保留，采用卡戳记作为来源。
- 安装票按请求号一次性消费，不可改写；新准备材料只能在与已消费票**逐块
  精确相容**时续装：每张已装块票的实际 `delta` 必须等于新材料对该块的
  `delta`。检查覆盖全部已实装块，而不只是当前目标块。不相容时 `apply`
  返回 `basis-composition`（HTTP 409 / CLI 退出 2，payload 带 `conflicts`），
  不写新票、不改权重；`close` 同样校验 checkpoint 必须符合封步时的现行证据，
  否则返回 `seal-evidence` 且不写 checkpoint。

## 一键复现（推荐）

```sh
cd /workspace
PYTHONPATH=src python3 scripts/revision_window.py
```

脚本只用标准库，通过**真实 CLI 子进程**操作磁盘 SQLite 柜
（`var/revision-window/*.sqlite`，每次运行先清空重建），每个动作都是新进程，
因此“磁盘重开”是真实重启。全部检查通过时退出码为 0，并写出
`var/revision-window/report.json`。加 `--workdir <dir>` 可换柜目录。

四个柜与核对结果：

| 柜 | 策略与事实 | 关键结果 |
|---|---|---|
| `wait` | 等同一窗口的 `initial+late` 全部到齐、采用最终卡后再装 | B2 `raw={embed:4,head:8}`，`factor=3/4`，`deltas={embed:3,head:6}`；实装 `embed=13`、`head=26`；checkpoint `{embed:13,head:26}`，子步 `batch-child` 继承同一底重 |
| `first` | **选定的正常投放策略：证据足够即先装先头 `embed`**，再收 `late` | 先装 B1（`raw={4,6}`，不缩放）：`embed` 票 `delta=4, weight=14`；`late` 后 B2 对 embed 的现行 delta 变成 3，与已消费票 4 冲突；`head` 续装被 `basis-composition` 拒绝；`late-head` 票不存在；`state` 仍为 `{embed:14,head:20}`，原票 `early-embed` 重启后按原号返回；`close` 因缺 head 为 `unfinished` |
| `compatible` | 同样先装 embed，补报改用 `compatible_late` | head 修订 2 为 `f(x)=4x+1`，贡献 5；峰值 `max(4,5)=5 ≤ 6` 不缩放，`deltas={embed:4,head:5}`，与 embed 原票相容；续装 `head delta=5 weight=25`；封步 checkpoint `{embed:14,head:25}`，`reconcile` 通过，子步继承 `{embed:14,head:25}` |
| `alias` | 新柜用 `fixtures/alias-window.json` 的 `right` 替代 `initial` | 旧最早坐标规则对 `initial` 与 `right` 给出**完全相同**的旧汇总 `raw={embed:6,head:9}, factor=2/3, deltas={embed:4,head:6}`（旧 embed 权重 14）；精确仿射重建得 `right` 的 embed 编码 `f(x)=x+4`、正确贡献 **5**，不缩放，正确 embed 权重 **15**；完整 checkpoint `{embed:15,head:26}` |

同一窗口里两种现场交付的影响（`late` 事实）：

- **等待独立复核（`wait`）**：窗口闭合后一次性取得自洽材料，两块在同一
  `3/4` 比例下落账，交付 `embed=13、head=26` 和可继承 checkpoint。
- **凭现行证据先装（`first`，本程序接入的策略）**：先头 embed 提前交付
  `14`；迟到的 head 修订 2 把整步峰值推到 8，共享比例变为 `3/4`，embed 的
  现行有效变化随之变为 3，而终端已按原票消费 `+4`，不可改写。程序拒绝用新
  材料续装 head、拒绝封步，避免把两种比例拼成“同一步”；现场保留真实的
  embed 14 与完整审计链，等待人工/后续窗口处置。若补报保持相容
  （`compatible_late`），先装策略可以无损续装并封步为 `{14,25}`。

脚本可重复运行，领域戳记与安装票 token 逐次一致（report 中可比对）。

## 手工 CLI 主流程（`late` 不相容分支）

```sh
export PYTHONPATH=src
DB=/tmp/revision-window.sqlite
rm -f "$DB" "$DB"-wal "$DB"-shm

python3 - "$DB" <<'PY'
import json, subprocess, sys
fx = json.load(open("fixtures/revision-window.json"))
db = sys.argv[1]
def call(action, body):
    p = subprocess.run([sys.executable, "-m", "codesettle", "--db", db,
                        action, json.dumps(body)], text=True,
                       capture_output=True)
    if p.returncode != 0:
        print("EXPECTED-FAULT", action, p.stderr.strip()); return json.loads(p.stderr)
    return json.loads(p.stdout)
call("declare", fx["step"])
call("submit", {"run":"batch","packet":"initial","rows":fx["initial"]})
call("adopt", {"run":"batch","block":"embed","revision":1,"workers":["w2","w3"]})
call("adopt", {"run":"batch","block":"head","revision":1,"workers":["w2","w3"]})
b1 = call("prepare", {"run":"batch"})
print("B1", b1["raw"], b1["factor"], b1["deltas"])
call("apply", {"run":"batch","block":"embed","basis":b1["stamp"],
               "request":"early-embed"})
call("submit", {"run":"batch","packet":"late","rows":fx["late"]})
call("adopt", {"run":"batch","block":"embed","revision":1,"workers":["w2","w3","w4"]})
call("adopt", {"run":"batch","block":"head","revision":2,"workers":["w2","w3","w4"]})
b2 = call("prepare", {"run":"batch"})
print("B2", b2["raw"], b2["factor"], b2["deltas"])
print("composition", call("composition", {"run":"batch"})["compatible"])
call("apply", {"run":"batch","block":"head","basis":b2["stamp"],
               "request":"late-head"})          # -> error basis-composition, rc=2
print("state", call("state", {"run":"batch"}))  # embed 14 / head 20
call("receipt-lookup", {"run":"batch","request":"late-head"})  # no-installation
call("receipt-lookup", {"run":"batch","request":"early-embed"})# 原票
call("close", {"run":"batch"})                  # unfinished
PY
```

相容分支只需把 `fx["late"]` 换成 `fx["compatible_late"]`，并在拒绝点改为
正常 `apply head` 后 `close`，预期 checkpoint 权重 `{"embed":14,"head":25}`。

## HTTP 等价操作

```sh
PYTHONPATH=src python3 -m codesettle --db /tmp/rw-http.sqlite serve --port 23132
curl -s http://127.0.0.1:23132/healthz
curl -s -X POST http://127.0.0.1:23132/actions/composition \
  -H 'Content-Type: application/json' -d '{"run":"batch"}'
```

HTTP 与 CLI 共用同一 `Station.dispatch` 和事务边界；冲突时 HTTP 返回
`409` 与同一 `error=basis-composition` / `conflicts` JSON。

## 回归测试

```sh
PYTHONPATH=src python3 -m unittest tests.test_revision_window -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py'
```

`tests/test_revision_window.py` 覆盖：无坐标 1 工人的仿射重建与边界表示、
矛盾采用回滚、任意切分/乱序/精确重送的材料一致性、`late` 不相容续装拒绝且
不留票不改权、`compatible_late` 续装封步与子步继承、全块安装后封步前修订
的封步证据一致性（相容可封 / 不相容 `seal-evidence` 拒绝）、磁盘重开与 CLI
子进程按原号取回票和 checkpoint、alias 右案贡献 5 与旧汇总等价、HTTP 闸门，
以及脚本本身的端到端复现。
