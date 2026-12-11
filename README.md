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

## 可选部署

可选容器服务 `docker compose up --build`，单容器数据卷持久化，无外部中间件。
