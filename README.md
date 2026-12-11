# CodeSettle 权重安装工作台

## 本机验证

在项目根使用 Python 3.11 和标准库即可运行。

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py' -v
PYTHONPATH=src python3 -m codesettle demo
PYTHONPATH=src python3 -m codesettle bench --count 128 --runs 5
PYTHONPATH=src python3 -m codesettle fuzz --seed 731 --rounds 30
```

如果环境已安装 pytest，也可以运行 `PYTHONPATH=src pytest -q`。

## 实际落账

有源地址回包是存量班次的常规路径。`demo` 会在完全隔离的内存柜里收包、采用分块修订、准备安装量、分块落账并生成 checkpoint。持久化流程可用 `fixtures/` 自带普通班次输入。

```sh
export PYTHONPATH=src
python3 -m codesettle --db /tmp/codesettle.sqlite declare @fixtures/step.json
python3 -m codesettle --db /tmp/codesettle.sqlite submit @fixtures/packet.json
python3 -m codesettle --db /tmp/codesettle.sqlite adopt @fixtures/embed.json
python3 -m codesettle --db /tmp/codesettle.sqlite adopt @fixtures/head.json
python3 -m codesettle --db /tmp/codesettle.sqlite prepare '{"run":"morning"}'
```

将准备返回的 `stamp` 填入 `apply` 的 `basis`，为两个块分别提交独立 `request`，再调用 `close`。所有动作都接受 JSON 字面量、`@文件` 或标准输入 `-`。用 `state` 查当前权重，用 `receipt-lookup` 查原安装票，用 `checkpoint` 查已关闭快照。

```sh
python3 -m codesettle --db /tmp/codesettle.sqlite serve --port 23131
curl -s http://127.0.0.1:23131/healthz
curl -s http://127.0.0.1:23131/actions/state -H 'Content-Type: application/json' -d '{"run":"morning"}'
```

HTTP 使用与 CLI 相同的动作和输入。接口表见 `docs/SPEC.md`，数据和事务边界见 `docs/DESIGN.md`。现有地址 1 班次的历史行为见 `docs/OPERATIONS.md`。

## 缺源班次与修订窗口

坐标 1 的工人整班不回包时，工作台不再拿采用卡最早坐标的数顶替，而是用当前
采用卡的全部份额在模 65537 下重建同一个一次仿射编码，取坐标 1 的有符号值作为
块贡献，并逐点核验一致性；整步仍共用一个精确比例，峰值不超过 `cap` 不缩放。
新准备材料只有与已消费安装票逐块精确相容时才允许续装，封步 checkpoint 必须
符合封步时采用的证据。

`fixtures/revision-window.json` 的完整主流程（先装先头 `embed`、`late` 补报
后的不相容拒绝、`compatible_late` 相容续装封步、`alias-window.json` 右案
正确贡献 5 的旧数值对照、磁盘重开与子步继承）可用真实 CLI 子进程一键复现：

```sh
PYTHONPATH=src python3 scripts/revision_window.py
PYTHONPATH=src python3 -m unittest tests.test_revision_window -v
```

操作步骤、等待与先装的交付影响、预期权重（等待 `{embed:13,head:26}`、先装
`embed=14` 后续装被拒、相容分支 `{embed:14,head:25}`、alias 右案 embed=15）
见 `docs/REVISION_WINDOW.md`。

## 可选部署

可选容器服务 `docker compose up --build`，单容器数据卷持久化，无外部中间件。
