#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

RTL="rtl/fifo_mem.v rtl/fifo_ptr.v rtl/fifo_flags.v rtl/sync_fifo.v"

# 1) 主激励：六组读写对拍场景（原 sync_fifo 规则一行未改）
iverilog -g2012 -I rtl -o "$OUT/tb_sync_fifo.vvp" \
  $RTL tb/tb_sync_fifo.v
vvp "$OUT/tb_sync_fifo.vvp" | tee "$OUT/sim.log"
grep -q "TB_PASS" "$OUT/sim.log"

# 2) 水位刻度激励：0..DEPTH 逐档核对空/将空/将满/满真值
iverilog -g2012 -I rtl -o "$OUT/tb_level_marks.vvp" \
  $RTL tb/tb_level_marks.v
vvp "$OUT/tb_level_marks.vvp" | tee "$OUT/marks.log"
grep -q "MARKS_PASS" "$OUT/marks.log"

# 3) 间隙写入水位权威：同一轨迹两档翻面（+GAP=4）+ 拉长 G=6 + gap_check 全量核对
sh "$ROOT/scripts/run_gap.sh" all

# 把两档间隙的头条节拍节选并入波形日志，页面与外部解析都能在 sim.log 里复现
# “间隙那几拍两档相反、入体汇合、中途弹出净水位一致”的过程。
{
  echo "==== GAP_TRACE credit_commit（认入体：体可见前水位保持旧值）===="
  grep -E 'GAP_(POLICY|PASS|FAIL)' "$OUT/gap_credit_commit.log" || true
  grep -E 'GAP_BEAT' "$OUT/gap_credit_commit.log" \
    | grep -E 'ord=(10|11|12|22|23|24|25|34|35|36) ' || true
  echo "==== GAP_TRACE credit_accept（认接受：侧口一接受水位即加）===="
  grep -E 'GAP_(POLICY|PASS|FAIL)' "$OUT/gap_credit_accept.log" || true
  grep -E 'GAP_BEAT' "$OUT/gap_credit_accept.log" \
    | grep -E 'ord=(10|11|12|22|23|24|25|34|35|36) ' || true
  echo "==== GAP_CHECK ===="
  grep -E 'GAP_CHECK_(PASS|FAIL)' "$OUT/gap_check.log" || true
} >> "$OUT/sim.log"

echo "SIM_SUITE_PASS" | tee -a "$OUT/sim.log"
