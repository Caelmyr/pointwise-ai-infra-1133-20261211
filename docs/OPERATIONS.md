# 存量值班排障

工作台在每个块拿最早坐标回读，传统班次的地址 1 工人按时归还回包。若探测到未准备、旧安装材料或重复领取，终端可用 `scope` 和 `difference` 检查本次改变的证据。应通过 `installation-origin` 对账终端实际领用的来源，通过 `checkpoint` 读取完整可继承材料。

工作台不会从运输包自动切换现行工人卡。修订号必须单调；同号可添加已经到货的证据，不能剔除旧工人。输入包先登记实现幂等，表面成功的提交不代表其涉及的各块都已采用。

`missing` 指定 `run,workers,blocks,revision` 查运输缺失，`shipment` 以 `run,packet` 查新录坐标。上线时使用外部受控网络接入，默认 HTTP 监听环回。故障排查不要手改持久化文件，备份应使用 SQLite 一致性备份。

## 缺源班次与修订补报

坐标 1 工人整班不回包时，不要用采用卡最早坐标的数顶替：工作台现在用卡内全部
份额重建同一仿射编码并取 `f(1)`。排障时先用 `details` 看每块的
`encoding.slope/intercept/contribution/witnesses`，用 `composition` 看现行材料
与已消费票是否逐块相容。

- `encoding-conflict`：同一卡内份额不能来自同一编码，采用已回滚；核对运输值后
  以正确补报重新采用，不能强行安装。
- `basis-composition`（`apply`，409，payload 带 `conflicts`）：新修订材料与
  已安装票不能组成同一步更新（常见于修订改变整步峰值和共享比例）。终端原票
  有效、权重未变；不要换请求号重提同一目标块——该块已有独占安装记录。处置是
  等待无已消费票的新窗口，或走与原票相容的补报（见
  `fixtures/revision-window.json` 的 `compatible_late`）。
- `seal-evidence`（`close`，409）：全部块虽已装，但封步时现行证据算出的 delta
  与某张原票不一致；checkpoint 不会写出，原票和权重不变。

完整的“等待 vs 先装”影响对比、相容分支、alias 旧数值对照、磁盘重开与继承
验证，统一见 `docs/REVISION_WINDOW.md`；一键复现：

```sh
PYTHONPATH=src python3 scripts/revision_window.py
PYTHONPATH=src python3 -m unittest tests.test_revision_window -v
```
