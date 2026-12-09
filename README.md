# 纹深（syncfifo）

同步队列器件观测台：波形仿真通过 ∧ 综合无锁存器 ∧ 读写对拍与满空灯位一致
∧ **间隙写入水位权威两档可翻面且逐拍相反、全套核对通过**。

## 目录

- `rtl/` 器件与参数头（存储体、指针、灯位、顶层；新增 `water_ledger.v` 记账权威与 `gap_water.v` 双权威观测仪器，原 `sync_fifo` 栈一行未改）
- `tb/` 主激励 + 水位刻度激励 + `tb_gap_level.v` 间隙权威双队列节拍 TB（`+AUTH=` / `+GAP=` / `+VCD=`）
- `scripts/` 仿真 / 综合 / 刻度 / `run_gap.sh` 间隙权威脚本
- `harness/` 合取门禁、日志解析、`gap_engine.py` 节拍真值与 `gap_check.py` 机器核对、`policy.py` + `policies/` 权威选择
- `backend/` 控制面（只回摘要字段；`GET /api/gap`、`GET/POST /api/policy`）
- `frontend/` 中文观测页（导航「间隙权威」页 + 认入体/认接受开关）
- `data/fixtures/` 水位真值、用例名与 `gap_trajectory.txt` 间隙节拍真值
- `data/runs/` 运行日志（挂载卷；`gap_*.log`、`gap_check.log`、`gap_report.json`、VCD）

## 起栈

```bash
docker compose up -d --build
```

- 观测页 http://127.0.0.1:9800
- 控制面 http://127.0.0.1:14800/api/health

## 间隙写入水位权威（本题）

上游已握手接受、字节却还没落进存储体的那几拍，对外水位有两条可切换权威：

| 权威 | 规则 | 同一间隙轨迹 ord10/11（从空起） |
| --- | --- | --- |
| `credit_commit` 认入体（缺省，原规则） | `level = body`，体可见后才加 | `0 / 0`，空灯亮 |
| `credit_accept` 认接受 | `level = body + pending`，接受当拍即加 | `1 / 1`，空灯灭 |

同一条轨迹、同一编译产物（仅 plusarg 翻面），间隙每拍两档差恰好 1、读数两档
相反；入体沿汇合。核对还覆盖：无间隙样本两档相同（原规则不动）、间隙中途
插入弹出的净水位序列、AE=4 阈值两侧灯位对调、乙队列独立实例不被串改、
`+GAP=6` 与 G=1..8 扫描不变量、四份 VCD 中 `acc_edge`/`cmt_edge` 可分开看、
`gap_water` 综合无锁存。

```bash
bash scripts/run_sim.sh          # 原六组对拍 + 刻度 + 间隙全套（两档 + G=6 + gap_check）
bash scripts/run_gap.sh all      # 等价的间隙全套门禁
bash scripts/run_gap.sh commit   # 只重跑认入体
bash scripts/run_gap.sh accept   # 只重跑认接受
bash scripts/run_gap.sh extend   # 两档 +GAP=6
python3 -m harness.gap_check     # 只读日志做全量核对（写 data/runs/gap_report.json）

# 翻面后按活动标记只重跑活动档（环境变量优先于 harness/policies/active）
echo credit_accept > harness/policies/active
WATER_AUTHORITY=credit_accept bash scripts/run_gap.sh active
echo credit_commit > harness/policies/active
bash scripts/run_gap.sh active
```

机器核对任一不符时 `harness/gap_check.py` 返回非零，`harness/suite.py` 的
「间隙权威」门禁与合取总评一并判否；页面、刻度表、对拍解释与总评共用
`harness/gap_engine.py` 同一份节拍/灯位真值。

## 导航

器件一览 · 波形节选 · 读写对拍 · 满空灯位 · 水位刻度 · **间隙权威** · 综合体检 · 合取总评 · 对照说明
