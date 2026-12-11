# 工作台接口

各入口都收一个 JSON 对象。CLI 返回 stdout JSON，业务失败退出 2 并在 stderr 回 JSON。HTTP 在 `/actions/<action>` 接收同样的对象，健康检查 `GET /healthz`，以 `GET /routes` 查询当前动作列表。

| 工序 | 动作及主要字段 |
|---|---|
| 清册 | `declare` 用 `run,blocks,workers,cap,base,parent`；后继提供已关闭的 `parent`，令 `base` 为 null |
| 工人数据 | `submit` 用 `run,packet,rows`，每行含 `block,revision,worker,value`；`shares` 用 `run,block,revision`；`parcel` 用 `run,packet` |
| 选择采用卡 | `adopt` 用 `run,block,revision,workers`；`scope` 用 `run`；`history` 用 `run,block,after,limit` |
| 计算 | `inspect,prepare,intensity` 用 `run`；`saved,difference` 用 `run,stamp`；`details` 用 `run,block` |
| 实际安装 | `apply` 用 `run,block,basis,request`；`state` 用 `run`；`receipt-lookup` 用 `run,request`；`composition` 用 `run` |
| 检查点 | `close,checkpoint,effective,reconcile,close-status` 用 `run`；`certificate` 用 `run,block`；`checkpoint-diff` 用 `from,to` |
| 台账 | `timeline` 用 `run,after,limit`；`inventory,event-counts` 用 `run` |

首个日志游标为 0。全量块从 1 至 256 个，运输包最多 8192 行，HTTP 单个请求最多 1 MiB。域余数位于 `0..65536`，工人坐标范围 `1..65536`，两者均为 JSON 整数。工人名与坐标都唯一。`cap` 为正整数。

## 缺源班次的归约与安装相容

同一 `(block, revision)` 的全部已采用份额必须来自同一个模 65537 一次仿射编码
`f(x)=a·x+b`；用当前采用卡中至少两个不同坐标的份额重建并逐点核验，块贡献为
`signed(f(1))`（`-32768..32768`）。只使用当前采用卡所指工人；矛盾份额在
`adopt` 时以 `encoding-conflict`（409）回滚。不同块、不同修订的份额身份为
`block/revision/worker`，互不串用。

整步所有块共用 `factor = cap / max(|贡献|)`（精确分数，峰值不超过 cap 时为
1），有效变化量以整数或既约分数字符串输出。`prepare` 材料含每块的
`raw` 贡献、`deltas`、`sources`（采用卡戳记）与 `encodings`（斜率、截距、
贡献、见证工人）。

`composition` 返回现行材料与全部已消费票的逐块比对：`compatible` 为真当且仅当
每张已装块票的精确 delta 都等于现行材料对该块的 delta。`apply` 在写票前执行
同一闸门，不相容返回 `basis-composition`（409，payload 含 `conflicts`），
事务回滚、不产生新票。`close` 在写 checkpoint 前执行同样的封步证据校验，
不一致返回 `seal-evidence`（409）且不写 checkpoint；checkpoint 额外记录
`seal_basis`、`factor` 与封步时的 `sources`。
