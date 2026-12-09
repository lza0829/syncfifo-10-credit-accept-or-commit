#!/bin/sh
# 间隙水位权威（credit authority）核对：编译一次 tb_gap_level，用 plusarg
# 在同一条带间隙写入轨迹上翻面两档权威，并跑 G=6 拉长间隙，最后由
# harness/gap_check.py 对四份日志 + fixture + VCD 做全量机器核对。
#
# 用法：
#   scripts/run_gap.sh both      # 两档 +GAP=4  canonical 日志/VCD（默认）
#   scripts/run_gap.sh commit    # 只跑认入体 +AUTH=credit_commit
#   scripts/run_gap.sh accept    # 只跑认接受 +AUTH=credit_accept
#   scripts/run_gap.sh extend    # 两档各跑 +GAP=6 拉长间隙
#   scripts/run_gap.sh active    # 按 WATER_AUTHORITY 等环境变量或
#                                # harness/policies/active 标记只跑活动档（G=4）
#   scripts/run_gap.sh all       # both + extend + gap_check 全量门禁
#
# 翻面示例（与 harness/policy.py 同一优先级）：
#   echo credit_accept > harness/policies/active
#   WATER_AUTHORITY=credit_accept scripts/run_gap.sh active
set -e

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

RTL="rtl/fifo_mem.v rtl/fifo_ptr.v rtl/fifo_flags.v rtl/sync_fifo.v \
rtl/water_ledger.v rtl/gap_water.v"
VVP="$OUT/tb_gap_level.vvp"

iverilog -g2012 -I rtl -o "$VVP" $RTL tb/tb_gap_level.v

# run_one <tag> <auth_name> <auth_id> <gap> <log_basename> <vcd_basename>
run_one() {
    tag="$1"; auth_name="$2"; auth_id="$3"; gap="$4"; log_base="$5"; vcd_base="$6"
    log="$OUT/${log_base}.log"
    vcd="data/runs/${vcd_base}.vcd"
    echo "== gap authority: ${tag} (AUTH=${auth_name} id=${auth_id} GAP=${gap}) =="
    vvp "$VVP" "+AUTH=${auth_name}" "+GAP=${gap}" "+VCD=${vcd}" 2>&1 | tee "$log"
    grep -q "GAP_PASS auth=${auth_id} errors=0" "$log"
}

run_canonical_pair() {
    run_one credit_commit credit_commit 0 4 gap_credit_commit gap_credit_commit
    run_one credit_accept  credit_accept  1 4 gap_credit_accept  gap_credit_accept
}

run_extend_pair() {
    run_one extend_credit_commit credit_commit 0 6 gap_extend_credit_commit gap_extend_credit_commit
    run_one extend_credit_accept  credit_accept  1 6 gap_extend_credit_accept  gap_extend_credit_accept
}

resolve_active() {
    # 直接复用 Python 选择器，保证环境变量/标记/缺省约定与后端、suite 完全一致。
    python3 -c 'from harness import policy; print(policy.active_policy())'
}

run_check() {
    python3 -m harness.gap_check > "$OUT/gap_check.log" 2>&1 || {
        cat "$OUT/gap_check.log"
        echo "GAP_SUITE_FAIL gap_check"
        exit 1
    }
    cat "$OUT/gap_check.log"
    grep -q "GAP_CHECK_PASS" "$OUT/gap_check.log"
    echo "GAP_CHECK_OK"
}

case "${1:-both}" in
    both|"")
        run_canonical_pair
        echo "GAP_RUN_PASS both"
        ;;
    commit|credit_commit)
        run_one credit_commit credit_commit 0 4 gap_credit_commit gap_credit_commit
        echo "GAP_RUN_PASS commit"
        ;;
    accept|credit_accept)
        run_one credit_accept credit_accept 1 4 gap_credit_accept gap_credit_accept
        echo "GAP_RUN_PASS accept"
        ;;
    extend)
        run_extend_pair
        echo "GAP_RUN_PASS extend"
        ;;
    active)
        active_pol="$(resolve_active)"
        case "$active_pol" in
            credit_commit|commit)
                run_one credit_commit credit_commit 0 4 gap_credit_commit gap_credit_commit
                ;;
            credit_accept|accept)
                run_one credit_accept credit_accept 1 4 gap_credit_accept gap_credit_accept
                ;;
            *)
                echo "unknown active authority: ${active_pol}" >&2
                exit 2
                ;;
        esac
        echo "GAP_RUN_PASS active=${active_pol}"
        ;;
    all)
        run_canonical_pair
        run_extend_pair
        run_check
        echo "GAP_SUITE_PASS"
        ;;
    check)
        run_check
        ;;
    *)
        echo "usage: $0 [both|commit|accept|extend|active|all|check]" >&2
        exit 2
        ;;
esac
