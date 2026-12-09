# 间隙写入水位权威（credit authority）

本题只解决一件事：**上游侧口已握手接受、字节却还没落进存储体的那几拍，
对外水位听哪条记账权威。** 阈值数字（`rtl/fifo_params.vh` 的
`DEPTH=16 / AF=12 / AE=4`）与 `data/fixtures/level_truth.txt` 刻度真值不改；
“粘灯回落”（`syncfifo-04`）与“侧口阈值钉锁”（`syncfifo-08`）是另外两题，
本实现不并题。

| 档位 | 目录/标记 | 规则 | 同一间隙轨迹 ord10/11 的对外水位（从空起单笔 GAP=2） | 空灯 |
| --- | --- | --- | --- | --- |
| 认入体（缺省，原规则） | [`credit_commit/`](credit_commit/policy.txt) | `level = body`，体写入可见后才加 | `0 / 0`（旧值） | `1 / 1` |
| 认接受 | [`credit_accept/`](credit_accept/policy.txt) | `level = body + pending`，侧口一接受就加 | `1 / 1`（新档） | `0 / 0` |

同一条带间隙写入轨迹、同一编译产物（仅 plusarg 翻面），间隙那几拍两档水位
**逐拍差 1、读数两档相反**，灯位按同一份刻度真值各自自洽；入体沿两权威
汇合。无间隙（acc 与 cmt 同拍）样本两档完全相同，原水位规则不动。

## 轨迹里必须同时成立的核对

1. **核心间隙（sc=2，ord 10/11/12）**：commit 档间隙读 `0,0`、accept 档读
   `1,1`，ord12 入体后都为 `1`；空灯在间隙两拍 `1↔0` 对调。
2. **阈值边界（sc=4，起点 body=4，ord 34/35/36）**：commit 档读 `4`
   （将空灯 ae=1），accept 档读 `5`（ae=0）——灯位在 AE=4 阈值两侧相反；
   ord36 汇合到 `5`。
3. **间隙中途弹出（sc=3，ord 22..25）**：弹出只作用于已入体字节，净水位
   序列 commit 档 `2→1→1→2`、accept 档 `3→2→2→2`，每拍都与所选权威一致；
   弹出数据按在体顺序对拍。
4. **乙队列隔离（q=B，ord 1000+Aord 保持点）**：乙全程 body=8，甲乙是
   独立 `gap_water` 实例（各自 ledger 计数器与灯组），甲翻面/间隙纪律不
   串改乙的水位灯位；乙自己另有一条间隙轨迹（ord 200..202）。
5. **拉长间隙（sc=5，`+GAP=N`，N=1..8 扫描 + G=6 仿真）**：每个间隙拍
   accept 读数恒为 commit +1，入体后汇合；水位与合取总评对外结论同源。

机器核对：`harness/gap_check.py` 重放两份日志的全部 `GAP_BEAT` 行、
对照 `harness/gap_engine.py` 节拍真值与 `data/fixtures/gap_trajectory.txt`，
并做跨日志逐档对调与乙隔离比对；任一不符 `ok=False`，合取总评不得绿。

## 翻面 / 重跑

```bash
# 一次把两档 + 拉长间隙都跑出来，并自动跑 gap_check 全量核对
bash scripts/run_sim.sh          # 含原六组对拍 + 刻度 + 间隙权威全套
bash scripts/run_gap.sh all      # 等价于 both + extend

# 单档重跑（日志分别写 data/runs/gap_credit_<authority>.log）
bash scripts/run_gap.sh commit   # +AUTH=credit_commit
bash scripts/run_gap.sh accept    # +AUTH=credit_accept

# 翻面后按活动标记只重跑活动档（标记文件 / 环境变量优先级见 harness/policy.py）
echo credit_accept > harness/policies/active
WATER_AUTHORITY=credit_accept bash scripts/run_gap.sh active
echo credit_commit > harness/policies/active
bash scripts/run_gap.sh active

# 拉长间隙
bash scripts/run_gap.sh extend    # 两档各跑 +GAP=6 -> gap_extend_credit_*.log

# 只跑机器核对（读已有日志；也可 python3 -m harness.gap_check）
python3 -m harness.gap_check
```

页面：导航「间隙权威」页展示逐拍对照表、两档对调序列、中途弹出净水位与
乙队隔离表，并用「认入体 / 认接受」开关翻面（`POST /api/policy`）；
「合取总评」把“间隙水位权威”作为独立门禁，刻度页真值表不变。
