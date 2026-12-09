#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

# 1) 原始同步队列栈：top=sync_fifo（原有综合门禁契约不变）
yosys -Q -p "
  read_verilog -I rtl rtl/fifo_mem.v rtl/fifo_ptr.v rtl/fifo_flags.v rtl/sync_fifo.v
  hierarchy -check -top sync_fifo
  proc; opt; fsm; opt; memory; opt
  check -assert
  stat
" 2>&1 | tee "$OUT/synth.log"

if grep -E "\\$_DLATCH|\\$dlatch" "$OUT/synth.log" >/dev/null 2>&1; then
  echo "SYNTH_FAIL latch_markers_present" | tee -a "$OUT/synth.log"
  exit 1
fi

# Positive latch wording without an explicit zero-latch excuse.
if grep -Ei "inferred latch|latches were inferred" "$OUT/synth.log" >/dev/null 2>&1; then
  echo "SYNTH_FAIL inferred_latch_wording" | tee -a "$OUT/synth.log"
  exit 1
fi

echo "SYNTH_PASS no_latch_markers" | tee -a "$OUT/synth.log"

# 2) 间隙水位权威仪器 gap_water（原栈 + water_ledger + 双灯组）：
#    全部时序逻辑都是同步 DFF，灯位纯组合，必须同样无锁存。
yosys -Q -p "
  read_verilog -I rtl rtl/fifo_mem.v rtl/fifo_ptr.v rtl/fifo_flags.v rtl/sync_fifo.v rtl/water_ledger.v rtl/gap_water.v
  hierarchy -check -top gap_water
  proc; opt; fsm; opt; memory; opt
  check -assert
  stat
" 2>&1 | tee "$OUT/synth_gap.log"

if grep -E "\\$_DLATCH|\\$dlatch" "$OUT/synth_gap.log" >/dev/null 2>&1; then
  echo "SYNTH_GAP_FAIL latch_markers_present" | tee -a "$OUT/synth_gap.log"
  exit 1
fi

if grep -Ei "inferred latch|latches were inferred" "$OUT/synth_gap.log" >/dev/null 2>&1; then
  echo "SYNTH_GAP_FAIL inferred_latch_wording" | tee -a "$OUT/synth_gap.log"
  exit 1
fi

echo "SYNTH_GAP_PASS no_latch_markers gap_water" | tee -a "$OUT/synth_gap.log"
echo "SYNTH_ALL_PASS sync_fifo+gap_water"
