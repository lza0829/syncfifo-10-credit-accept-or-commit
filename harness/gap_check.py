"""间隙水位权威（credit authority）机器核对与页面视图。

输入（由 ``scripts/run_gap.sh all`` 生成）：
  data/runs/gap_credit_commit.log         +AUTH=credit_commit +GAP=4
  data/runs/gap_credit_accept.log         +AUTH=credit_accept +GAP=4
  data/runs/gap_extend_credit_commit.log  +AUTH=credit_commit +GAP=6
  data/runs/gap_extend_credit_accept.log  +AUTH=credit_accept +GAP=6
  以及对应的四份 .vcd（acc_edge / cmt_edge 波形可分开看）。

核对原则：日志里每一行 ``GAP_BEAT`` 都必须能在 ``harness/gap_engine.py``
的节拍真值（或 ``data/fixtures/gap_trajectory.txt``）中按 (q, ord) 找到，
且事件、body/pend、两档水位、三组灯位、TB 参考值全部一致；随后做跨日志
逐档对调、中途弹出净水位、乙队隔离、拉长间隙不变量与 fixture 完整性检查。
任一不符 ``ok=False``，``harness.suite.run_suite`` 的合取门禁不得绿。

CLI：``python3 -m harness.gap_check``（退出码即门禁结果，末尾打印
``GAP_CHECK_PASS`` / ``GAP_CHECK_FAIL`` 标记供 run_gap.sh  grep）。
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # 允许 python3 /workspace/harness/gap_check.py 直接跑
    sys.path.insert(0, str(ROOT))

from harness import policy  # noqa: E402
from harness.gap_engine import (  # noqa: E402
    AUTH_ACCEPT,
    AUTH_COMMIT,
    canonical_beats,
    extend_sweep,
    lamps,
    load_fixture,
)

RUNS = ROOT / "data" / "runs"
REPORT = RUNS / "gap_report.json"

KV_RE = re.compile(r"([A-Za-z_]+)=([^\s]+)")
INT_KEYS = {
    "auth", "sc", "ord", "cyc", "gap", "acc", "cmt", "pop",
    "body", "pend", "lacc", "lcmt", "lvl",
    "e", "ae", "af", "full",
    "eacc", "aeacc", "afacc", "facc",
    "ecmt", "aecmt", "afcmt", "fcmt",
    "exp_lvl", "exp_e", "exp_ae", "exp_af", "exp_f",
    "popchk", "errors",
}

# (档位标签, G, 权威, 日志, VCD)
LOG_SPECS: list[tuple[str, int, str, Path, Path]] = [
    ("canonical-commit", 4, AUTH_COMMIT,
     RUNS / "gap_credit_commit.log", RUNS / "gap_credit_commit.vcd"),
    ("canonical-accept", 4, AUTH_ACCEPT,
     RUNS / "gap_credit_accept.log", RUNS / "gap_credit_accept.vcd"),
    ("extend-commit", 6, AUTH_COMMIT,
     RUNS / "gap_extend_credit_commit.log", RUNS / "gap_extend_credit_commit.vcd"),
    ("extend-accept", 6, AUTH_ACCEPT,
     RUNS / "gap_extend_credit_accept.log", RUNS / "gap_extend_credit_accept.vcd"),
]

# 跨权威日志之间必须逐字段相同的列（同一轨迹、同一编译产物、仅 plusarg 翻面；
# 只有 auth / 所选 lvl / 所选主灯组 e,ae,af,full / TB 所选参考 exp_* 允许不同）。
SHARED_FIELDS = [
    "q", "sc", "ord", "cyc", "gap", "acc", "cmt", "pop",
    "body", "pend", "lacc", "lcmt",
    "eacc", "aeacc", "afacc", "facc",
    "ecmt", "aecmt", "afcmt", "fcmt", "popchk",
]

HEADLINE: list[tuple[str, int, str]] = [
    ("sc2 核心间隙·接受当拍", 10, "acc=1"),
    ("sc2 核心间隙·间隙空闲", 11, "空闲"),
    ("sc2 核心间隙·入体汇合", 12, "cmt=1"),
    ("sc3 中途弹出·间隙写接受", 22, "acc=1"),
    ("sc3 中途弹出·弹出在体字节", 23, "pop=1"),
    ("sc3 中途弹出·弹出后空闲", 24, "空闲"),
    ("sc3 中途弹出·B3入体汇合", 25, "cmt=1"),
    ("sc4 AE=4边界·接受", 34, "acc=1"),
    ("sc4 AE=4边界·间隙", 35, "空闲"),
    ("sc4 AE=4边界·入体汇合", 36, "cmt=1"),
    ("sc5 拉长G=4·接受首拍", 50, "acc=1"),
    ("sc5 拉长G=4·入体沿", 54, "cmt=1"),
]


def parse_log(path: Path) -> dict[str, Any]:
    """解析一份 gap 日志为 meta / GAP_BEAT 行索引 / 标记与失败行。"""
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    meta: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    pass_markers: list[dict[str, Any]] = []
    fail_lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("GAP_POLICY"):
            meta.update(dict(KV_RE.findall(line)))
        elif line.startswith("GAP_BEAT"):
            kv = dict(KV_RE.findall(line))
            rows.append({k: (int(v) if k in INT_KEYS else v) for k, v in kv.items()})
        elif line.startswith("GAP_PASS"):
            pass_markers.append(
                {k: (int(v) if k in INT_KEYS else v) for k, v in KV_RE.findall(line)}
            )
        elif line.startswith("GAP_FAIL") or line.startswith("FAIL"):
            fail_lines.append(line.strip())
    index = {(str(r.get("q")), int(r["ord"])): r for r in rows}
    return {
        "path": path, "exists": path.is_file(), "text": text, "meta": meta,
        "rows": rows, "index": index, "pass_markers": pass_markers,
        "fail_lines": fail_lines,
    }


MAIN_LAMP_KEYS = ("e", "ae", "af", "full")        # 所选权威主灯组
CMT_LAMP_KEYS = ("ecmt", "aecmt", "afcmt", "fcmt")  # 认入体灯组（内层原灯）
ACC_LAMP_KEYS = ("eacc", "aeacc", "afacc", "facc")  # 认接受灯组


def _lamp_str(e: Any, ae: Any, af: Any, full: Any) -> str:
    return f"{e}/{ae}/{af}/{full}"


def _lamp_tuple(row: dict[str, Any], keys: tuple[str, ...]) -> tuple[int, int, int, int]:
    return tuple(int(row[k]) for k in keys)


class _Collector:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.checks: list[dict[str, Any]] = []

    def check(self, cid: str, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"id": cid, "name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            self.errors.append(f"[{cid}] {name}: {detail}")
        return bool(ok)


def _verify_one(spec: tuple[str, int, str, Path, Path], col: _Collector,
                logs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """核对单份日志的全部行；返回该日志解析结果并登记到 logs[tag]。"""
    tag, g, auth, log_path, vcd_path = spec
    log = parse_log(log_path)
    logs[tag] = log
    auth_id = policy.authority_id(auth)

    if not log["exists"]:
        col.check(f"{tag}:log", f"缺少日志 {log_path.name}", False,
                  "请先运行 bash scripts/run_gap.sh all")
        return log

    col.check(f"{tag}:banner", "GAP_POLICY 权威与 plusarg 一致",
              log["meta"].get("name") == auth
              and str(log["meta"].get("auth")) == str(auth_id)
              and str(log["meta"].get("gap")) == str(g),
              f"meta={log['meta']} 期望 name={auth} auth={auth_id} gap={g}")

    marker_ok = (
        len(log["pass_markers"]) == 1
        and log["pass_markers"][0].get("auth") == auth_id
        and log["pass_markers"][0].get("errors") == 0
        and not log["fail_lines"]
    )
    col.check(f"{tag}:pass", "TB 自检 GAP_PASS errors=0 且无 FAIL 行", marker_ok,
              f"pass={log['pass_markers']} fail={log['fail_lines'][:3]}")

    expected = canonical_beats(g)
    got_keys = set(log["index"])
    exp_keys = set(expected)
    col.check(f"{tag}:keys", "GAP_BEAT 节拍集合与引擎真值完全一致（无缺拍/多拍）",
              got_keys == exp_keys,
              f"missing={sorted(exp_keys - got_keys)[:8]} extra={sorted(got_keys - exp_keys)[:8]} "
              f"n_got={len(got_keys)} n_exp={len(exp_keys)}")

    mismatch = 0
    for key in sorted(exp_keys):
        b = expected[key]
        row = log["index"].get(key)
        if row is None:
            mismatch += 1
            continue
        lp_commit = lamps(b.lvl_commit)
        lp_accept = lamps(b.lvl_accept)
        lp_sel = lamps(b.level_for(auth))
        conds = [
            (str(row.get("q")) == b.q, "q"),
            (int(row["sc"]) == b.sc, "sc"),
            (int(row["acc"]) == b.acc, "acc"),
            (int(row["cmt"]) == b.cmt, "cmt"),
            (int(row["pop"]) == b.pop, "pop"),
            (int(row["body"]) == b.body, "body"),
            (int(row["pend"]) == b.pend, "pend"),
            (int(row["lcmt"]) == b.lvl_commit, "lcmt"),
            (int(row["lacc"]) == b.lvl_accept, "lacc"),
            (int(row["auth"]) == auth_id, "auth"),
            (int(row["lvl"]) == b.level_for(auth), "lvl(所选权威)"),
            (_lamp_tuple(row, MAIN_LAMP_KEYS) == (lp_sel["empty"], lp_sel["ae"],
                                                  lp_sel["af"], lp_sel["full"]),
             "所选主灯组"),
            (_lamp_tuple(row, CMT_LAMP_KEYS) == (lp_commit["empty"], lp_commit["ae"],
                                                 lp_commit["af"], lp_commit["full"]), "cmt灯组"),
            (_lamp_tuple(row, ACC_LAMP_KEYS) == (lp_accept["empty"], lp_accept["ae"],
                                                 lp_accept["af"], lp_accept["full"]), "acc灯组"),
            (int(row["exp_lvl"]) == b.level_for(auth), "TB参考exp_lvl"),
            ((int(row["exp_e"]), int(row["exp_ae"]), int(row["exp_af"]), int(row["exp_f"]))
             == (lp_sel["empty"], lp_sel["ae"], lp_sel["af"], lp_sel["full"]), "TB参考exp灯"),
        ]
        if int(row["pop"]) == 1:
            conds.append((int(row["popchk"]) == 1, "弹出数据评分板 popchk"))
        for ok, what in conds:
            if not ok:
                mismatch += 1
                if mismatch <= 12:
                    col.errors.append(
                        f"[{tag}] {b.q} ord={b.ord} 字段 {what} 与引擎真值不符: "
                        f"row={ {k: row.get(k) for k in ('body','pend','lvl','lcmt','lacc','e','ae','af','full')} } "
                        f"beat=({b.body},{b.pend},{b.level_for(auth)},{b.lvl_commit},{b.lvl_accept})")
    col.check(f"{tag}:rows", f"全部 {len(exp_keys)} 行逐字段对账（事件/水位/三灯组/TB参考/弹出数据）",
              mismatch == 0, f"mismatch_fields={mismatch}")

    vcd_ok = (
        vcd_path.is_file() and vcd_path.stat().st_size > 0
        and "acc_edge" in vcd_path.read_text(encoding="utf-8", errors="ignore")
        and "cmt_edge" in vcd_path.read_text(encoding="utf-8", errors="ignore")
    )
    col.check(f"{tag}:vcd", f"波形 {vcd_path.name} 存在且含 acc_edge/cmt_edge 独立沿观测",
              vcd_ok, f"path={vcd_path}")
    return log


def _cross_compare(col: _Collector, tag_a: str, tag_b: str, g: int,
                   logs: dict[str, dict[str, Any]]) -> None:
    """同一 G 的两档日志：共享字段逐键相同 + 间隙拍严格差 1 + 头条序列。"""
    la, lb = logs.get(tag_a), logs.get(tag_b)
    if la is None or lb is None or not la["exists"] or not lb["exists"]:
        return
    expected = canonical_beats(g)
    shared_bad: list[str] = []
    for key, b in expected.items():
        ra, rb = la["index"].get(key), lb["index"].get(key)
        if ra is None or rb is None:
            continue
        for f in SHARED_FIELDS:
            if ra.get(f) != rb.get(f):
                shared_bad.append(f"{key} {f}: {ra.get(f)}!={rb.get(f)}")
    col.check(f"cross-g{g}:shared", f"G={g} 两档日志除权威选择外所有字段逐拍相同（同一轨迹仅翻面）",
              not shared_bad, "；".join(shared_bad[:6]))

    # 所有“在途 pending=1”的间隙拍：accept 所选 == commit 所选 + 1。
    gap_beats = [b for b in expected.values() if b.q == "A" and b.pend == 1]
    # 明确按权威取日志索引（tag 命名里含 authority）。
    commit_log = logs["canonical-commit" if g == 4 else "extend-commit"]
    accept_log = logs["canonical-accept" if g == 4 else "extend-accept"]
    opp_bad: list[str] = []
    for b in gap_beats:
        rc = commit_log["index"].get(("A", b.ord))
        ra = accept_log["index"].get(("A", b.ord))
        if rc is None or ra is None:
            opp_bad.append(f"A ord={b.ord} 缺行")
            continue
        if not (int(rc["lvl"]) == b.lvl_commit and int(ra["lvl"]) == b.lvl_accept
                and int(ra["lvl"]) == int(rc["lvl"]) + 1):
            opp_bad.append(f"A ord={b.ord}: commit={rc['lvl']} accept={ra['lvl']} "
                           f"期望 {b.lvl_commit}/{b.lvl_accept}")
    col.check(f"cross-g{g}:opposite",
              f"G={g} 全部 {len(gap_beats)} 个间隙拍两档水位逐拍差恰好 1（两档相反）",
              not opp_bad, "；".join(opp_bad[:8]))


def _headline_sequences(col: _Collector, logs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """组装页面主对照表，并对五组必测序列做硬断言。"""
    cc = logs.get("canonical-commit")
    ca = logs.get("canonical-accept")
    rows: list[dict[str, Any]] = []

    def val(log: dict[str, Any] | None, ord_id: int, field: str) -> Any:
        if not log or not log["exists"]:
            return None
        r = log["index"].get(("A", ord_id))
        return None if r is None else r.get(field)

    seq_specs = [
        ("simple_gap", (10, 11), {10: (0, 1), 11: (0, 1)}, "sc2 间隙两拍 认入体0/认接受1"),
        ("simple_cmt", (12,), {12: (1, 1)}, "sc2 入体汇合到1"),
        ("popmid", (22, 23, 24, 25),
         {22: (2, 3), 23: (1, 2), 24: (1, 2), 25: (2, 2)},
         "sc3 中途弹出净水位 commit 2→1→1→2 / accept 3→2→2→2"),
        ("thresh_gap", (34, 35), {34: (4, 5), 35: (4, 5)},
         "sc4 AE=4 边界 commit=4(将空亮) / accept=5(将空灭)"),
        ("thresh_cmt", (36,), {36: (5, 5)}, "sc4 入体汇合到5"),
        ("extend_head", (50, 54), {50: (0, 1), 54: (1, 1)}, "sc5 G=4 首拍相反、入体汇合"),
    ]
    for cid, ords, want, name in seq_specs:
        bad = []
        for ord_id in ords:
            lc = val(cc, ord_id, "lvl")
            la = val(ca, ord_id, "lvl")
            wc, wa = want[ord_id]
            if lc != wc or la != wa:
                bad.append(f"ord={ord_id} 实得 commit={lc}/accept={la} 期望 {wc}/{wa}")
        col.check(f"seq:{cid}", name, not bad, "；".join(bad))

    # 空灯/将空灯在关键拍的对调（灯位与水位同源）。
    lamp_bad: list[str] = []
    for ord_id, want_pair in ((10, (1, 0)), (11, (1, 0)), (34, (1, 0)), (35, (1, 0))):
        lamp_field = "e" if ord_id in (10, 11) else "ae"
        ce_got = val(cc, ord_id, lamp_field)
        ae_got = val(ca, ord_id, lamp_field)
        if (ce_got, ae_got) != want_pair:
            lamp_bad.append(f"ord={ord_id} 阈值灯 commit={ce_got} accept={ae_got} 期望 {want_pair}")
    col.check("seq:lampswap", "间隙关键拍灯位随权威对调（sc2 空灯 / sc4 将空灯）",
              not lamp_bad, "；".join(lamp_bad))

    event_label = {10: "acc=1 接受", 11: "间隙空闲", 12: "cmt=1 入体",
                   22: "acc=1 接受", 23: "pop=1 中途弹出", 24: "间隙空闲",
                   25: "cmt=1 入体", 34: "acc=1 接受", 35: "间隙空闲",
                   36: "cmt=1 入体", 50: "acc=1 接受", 54: "cmt=1 入体"}
    for label, ord_id, ev in HEADLINE:
        rc = cc["index"].get(("A", ord_id)) if cc and cc["exists"] else None
        ra = ca["index"].get(("A", ord_id)) if ca and ca["exists"] else None
        if rc and ra:
            if int(rc["lvl"]) == int(ra["lvl"]):
                verdict = "两档汇合" if int(rc["cmt"]) else "同值"
            elif int(ra["lvl"]) == int(rc["lvl"]) + 1:
                verdict = "间隙相反(+1)"
            else:
                verdict = "异常"
            rows.append({
                "label": label, "ord": ord_id, "event": event_label.get(ord_id, ev),
                "commit_lvl": int(rc["lvl"]), "accept_lvl": int(ra["lvl"]),
                "commit_lamps": _lamp_str(rc["e"], rc["ae"], rc["af"], rc["full"]),
                "accept_lamps": _lamp_str(ra["e"], ra["ae"], ra["af"], ra["full"]),
                "verdict": verdict,
            })
        else:
            rows.append({"label": label, "ord": ord_id, "event": ev,
                         "commit_lvl": None, "accept_lvl": None,
                         "commit_lamps": "—", "accept_lamps": "—", "verdict": "缺日志"})
    return rows


def _b_isolation(col: _Collector, logs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """乙队列隔离：全部 B 行（预填/停稳/36 个甲并行保持/乙自间隙）。"""
    cc = logs.get("canonical-commit")
    ca = logs.get("canonical-accept")
    rows: list[dict[str, Any]] = []
    expected = canonical_beats(4)
    b_keys = sorted(k for k in expected if k[0] == "B")

    hold_bad: list[str] = []
    for key in b_keys:
        b = expected[key]
        rc = cc["index"].get(key) if cc and cc["exists"] else None
        ra = ca["index"].get(key) if ca and ca["exists"] else None
        if rc is None or ra is None:
            hold_bad.append(f"{key} 缺行")
            continue
        if b.sc == 90:
            if not (int(rc["body"]) == 8 and int(rc["pend"]) == 0
                    and int(ra["body"]) == 8 and int(ra["pend"]) == 0):
                hold_bad.append(f"B hold ord={b.ord} 漂移 rc=({rc['body']},{rc['pend']}) ra=({ra['body']},{ra['pend']})")
            want_lp = lamps(8)
            if (int(rc["lvl"]), int(ra["lvl"])) != (8, 8):
                hold_bad.append(f"B hold ord={b.ord} lvl={rc['lvl']}/{ra['lvl']}")
            if tuple(int(rc[k]) for k in ("e", "ae", "af", "full")) != (
                    want_lp["empty"], want_lp["ae"], want_lp["af"], want_lp["full"]):
                hold_bad.append(f"B hold ord={b.ord} 灯位异常")
        if b.ord in (200, 201):
            if not (int(rc["lvl"]) == 8 and int(ra["lvl"]) == 9):
                hold_bad.append(f"B 自间隙 ord={b.ord}: {rc['lvl']}/{ra['lvl']} 期望 8/9")
        if b.ord == 202:
            if not (int(rc["lvl"]) == 9 and int(ra["lvl"]) == 9):
                hold_bad.append(f"B 入体 ord=202: {rc['lvl']}/{ra['lvl']} 期望 9/9")

        if b.sc == 90:
            label = f"甲轨迹并行保持（A ord={b.ord - policy.B_HOLD_BASE}）"
        elif b.ord == 108:
            label = "乙预填 8 笔后停稳"
        elif 100 <= b.ord <= 107:
            label = f"乙预填第 {b.ord - 99} 笔（acc=cmt 同拍）"
        elif b.ord in (200, 201):
            label = "乙自己的间隙写（甲纪律之外）"
        else:
            label = "乙间隙入体汇合"
        rows.append({
            "label": label, "sc": b.sc, "ord": b.ord,
            "body": b.body, "pend": b.pend,
            "commit_lvl": int(rc["lvl"]) if rc else None,
            "accept_lvl": int(ra["lvl"]) if ra else None,
            "commit_lamps": _lamp_str(rc["e"], rc["ae"], rc["af"], rc["full"]) if rc else "—",
            "accept_lamps": _lamp_str(ra["e"], ra["ae"], ra["af"], ra["full"]) if ra else "—",
            "cross_same": "一致" if all(rc.get(f) == ra.get(f) for f in SHARED_FIELDS) else "分歧",
        })
    col.check("b:isolation",
              f"乙队列 {len(b_keys)} 个核对点：保持恒 body=8/pend=0，甲翻面不串改；乙自间隙 8↔9 独立",
              not hold_bad, "；".join(hold_bad[:8]))
    return rows


def _trace_table(logs: dict[str, dict[str, Any]]) -> list[list[Any]]:
    """甲队 G=4 全部 36 拍的逐拍对照（页面大表）。"""
    cc = logs.get("canonical-commit")
    ca = logs.get("canonical-accept")
    expected = canonical_beats(4)
    out: list[list[Any]] = []
    for b in (expected[("A", o)] for o in sorted(o for q, o in expected if q == "A")):
        rc = cc["index"].get(("A", b.ord)) if cc and cc["exists"] else None
        ra = ca["index"].get(("A", b.ord)) if ca and ca["exists"] else None
        if not rc:
            out.append([f"sc{b.sc}", b.ord, b.acc, b.cmt, b.pop, b.body, b.pend,
                        "—", "—", "—", "—", "—", "缺日志"])
            continue
        same = all(rc.get(f) == (ra or {}).get(f) for f in SHARED_FIELDS) if ra else False
        diff = int(ra["lvl"]) - int(rc["lvl"]) if ra else None
        out.append([
            f"sc{b.sc}", b.ord, b.acc, b.cmt, b.pop, b.body, b.pend,
            int(rc["lvl"]),
            int(ra["lvl"]) if ra else "—",
            diff if diff is not None else "—",
            _lamp_str(rc["e"], rc["ae"], rc["af"], rc["full"]),
            _lamp_str(ra["e"], ra["ae"], ra["af"], ra["full"]) if ra else "—",
            "一致" if same else "分歧",
        ])
    return out


def _extend_table(logs: dict[str, dict[str, Any]]) -> list[list[Any]]:
    """G=6 拉长间隙仿真的 sc5 序列。"""
    ec = logs.get("extend-commit")
    ea = logs.get("extend-accept")
    out: list[list[Any]] = []
    for ord_id in list(range(50, 57)) + [60]:
        rc = ec["index"].get(("A", ord_id)) if ec and ec["exists"] else None
        ra = ea["index"].get(("A", ord_id)) if ea and ea["exists"] else None
        if not rc or not ra:
            out.append([6, ord_id, "—", "—", "—", "—", "—", "—", "缺日志"])
            continue
        if ord_id == 50:
            ev = "接受首拍"
        elif 51 <= ord_id <= 55:
            ev = "间隙空闲"
        elif ord_id == 56:
            ev = "入体汇合"
        else:
            ev = "收尾弹出"
        out.append([6, ord_id, ev, int(rc["lvl"]), int(ra["lvl"]),
                    int(ra["lvl"]) - int(rc["lvl"]), int(rc["e"]), int(ra["e"]),
                    "相反+1" if int(ra["lvl"]) == int(rc["lvl"]) + 1 else
                    ("汇合" if int(rc["lvl"]) == int(ra["lvl"]) else "异常")])
    return out


def _fixture_check(col: _Collector) -> None:
    rows = load_fixture()
    expected = canonical_beats(4)
    bad: list[str] = []
    if len(rows) != len(expected):
        bad.append(f"fixture 行数 {len(rows)} != 真值节拍数 {len(expected)}")
    by_key = {(str(r["q"]), int(r["ord"])): r for r in rows}
    for key, b in expected.items():
        r = by_key.get(key)
        if r is None:
            bad.append(f"fixture 缺 {key}")
            continue
        lc = lamps(b.lvl_commit)
        la = lamps(b.lvl_accept)
        want = [b.sc, b.ord, b.acc, b.cmt, b.pop, b.body, b.pend,
                b.lvl_commit, b.lvl_accept,
                lc["empty"], lc["ae"], lc["af"], lc["full"],
                la["empty"], la["ae"], la["af"], la["full"]]
        got = [int(r[k]) for k in
               ("sc", "ord", "acc", "cmt", "pop", "body", "pend",
                "lvl_commit", "lvl_accept",
                "e_c", "ae_c", "af_c", "f_c", "e_a", "ae_a", "af_a", "f_a")]
        if got != want:
            bad.append(f"fixture {key} 列值不符 got={got} want={want}")
    col.check("fixture:integrity",
              f"data/fixtures/gap_trajectory.txt（{len(rows)} 行）与引擎节拍真值逐列一致",
              not bad, "；".join(bad[:6]))


def verify() -> dict[str, Any]:
    """运行全部间隙权威核对，返回 Board/API 视图（同时写 gap_report.json）。"""
    col = _Collector()
    logs: dict[str, dict[str, Any]] = {}
    for spec in LOG_SPECS:
        _verify_one(spec, col, logs)

    _cross_compare(col, "canonical-commit", "canonical-accept", 4, logs)
    _cross_compare(col, "extend-commit", "extend-accept", 6, logs)
    headline_rows = _headline_sequences(col, logs)
    b_rows = _b_isolation(col, logs)

    sweep = extend_sweep(range(1, 9))
    col.check("sweep:g1_8", "引擎扫描 G=1..8：每个 G 间隙拍数=G、逐拍差1、入体汇合=1",
              bool(sweep["ok"]),
              "；".join(f"G={g['gap']}:{g['gap_beats']}拍/opp={g['opposite_by_one']}/conv={g['converge_at_commit']}"
                        for g in sweep["gaps"] if not g["ok"]))
    _fixture_check(col)

    # G=6 仿真序列的额外硬断言（_verify_one 已逐行对账，这里点名六拍）。
    ec = logs.get("extend-commit")
    ea = logs.get("extend-accept")
    if ec and ea and ec["exists"] and ea["exists"]:
        g6_bad = []
        gap6 = list(range(50, 56))  # ord50..55 共 6 个间隙拍
        for ord_id in gap6:
            rc = ec["index"].get(("A", ord_id))
            ra = ea["index"].get(("A", ord_id))
            if not rc or not ra or not (int(rc["lvl"]) == 0 and int(ra["lvl"]) == 1):
                g6_bad.append(f"ord={ord_id}")
        c56c = ec["index"].get(("A", 56))
        c56a = ea["index"].get(("A", 56))
        if not c56c or not c56a or not (int(c56c["lvl"]) == 1 and int(c56a["lvl"]) == 1):
            g6_bad.append("ord56 未汇合到1")
        col.check("extend:g6", "G=6 仿真：ord50..55 六间隙拍 0↔1 相反，ord56 汇合",
                  not g6_bad, f"bad={g6_bad}")

    ok = not col.errors
    active = policy.active_policy()
    swap_ok = ok and all(r["verdict"] in ("间隙相反(+1)", "两档汇合") for r in headline_rows) \
        and bool(headline_rows)

    table = {
        "headers": ["核对场景", "ord", "事件", "认入体水位", "认接受水位",
                     "认入体灯 空/将空/将满/满", "认接受灯 空/将空/将满/满", "判定"],
        "rows": [[r["label"], r["ord"], r["event"],
                  "—" if r["commit_lvl"] is None else r["commit_lvl"],
                  "—" if r["accept_lvl"] is None else r["accept_lvl"],
                  r["commit_lamps"], r["accept_lamps"], r["verdict"]]
                 for r in headline_rows],
    }
    trace_table = {
        "title": "甲队完整逐拍对照（G=4，36 拍；灯位顺序 空/将空/将满/满）",
        "headers": ["场景", "ord", "acc", "cmt", "pop", "body", "pending",
                    "认入体", "认接受", "差", "认入体灯", "认接受灯", "跨日志"],
        "rows": _trace_table(logs),
    }
    b_table = {
        "title": "乙队列隔离表（独立 gap_water 实例；甲每拍附带 B 保持点 sc=90）",
        "headers": ["乙队核对点", "sc", "ord", "body", "pending",
                   "认入体", "认接受", "认入体灯", "认接受灯", "跨日志"],
        "rows": [[r["label"], r["sc"], r["ord"], r["body"], r["pend"],
                  "—" if r["commit_lvl"] is None else r["commit_lvl"],
                  "—" if r["accept_lvl"] is None else r["accept_lvl"],
                  r["commit_lamps"], r["accept_lamps"], r["cross_same"]]
                 for r in b_rows],
    }
    extend_table = {
        "title": "拉长间隙仿真 +GAP=6（sc=5：ord50..55 六拍间隙，ord56 入体）",
        "headers": ["G", "ord", "事件", "认入体", "认接受", "差", "commit空灯", "accept空灯", "判定"],
        "rows": _extend_table(logs),
    }
    sweep_table = {
        "title": "拉长间隙不变量扫描（harness/gap_engine.py，G=1..8）",
        "headers": ["GAP=N", "间隙拍数", "每拍 accept=commit+1", "入体汇合=1", "结论"],
        "rows": [[g["gap"], g["gap_beats"], "是" if g["opposite_by_one"] else "否",
                  "是" if g["converge_at_commit"] else "否",
                  "通过" if g["ok"] else "失败"] for g in sweep["gaps"]],
    }

    lines = [
        "同一带间隙写入轨迹、同一编译产物，仅用 +AUTH plusarg 翻面：两份日志的 GAP_BEAT 逐行与 gap_engine 真值、gap_trajectory.txt 一致。",
        "核心 sc2（ord10/11，从空起）：认入体水位 0/0、空灯 1/1；认接受水位 1/1、空灯 0/0——间隙两拍两档逐拍差 1、读数相反；ord12 入体后两档汇合到 1。",
        "中途插弹出 sc3（ord22..25）：认入体净水位 2→1→1→2，认接受 3→2→2→2；弹出只消耗已入体字节（弹出数据按在体顺序评分板全对），净水位与所选权威一致。",
        "AE=4 阈值边界 sc4（ord34/35，起点 body=4）：认入体=4（将空灯亮）对认接受=5（将空灯灭），灯位在阈值两侧相反；ord36 汇合到 5。",
        "乙队列 48 个核对点：预填 8、停稳、甲 36 个并行保持点恒 body=8/pend=0，两档日志共享字段全同——甲的翻面与间隙纪律不串改乙；乙自己 ord200/201 为 8 vs 9、ord202 汇合 9。",
        "拉长间隙：+GAP=6 仿真 ord50..55 六拍恒差 1、ord56 汇合；引擎 G=1..8 扫描不变量全过；四份 VCD 均含分开的 acc_edge/cmt_edge 沿观测。",
        f"当前活动权威：{active}（{policy.LABELS[active]}）。翻面：echo credit_accept > harness/policies/active 后 bash scripts/run_gap.sh active；"
        "或 WATER_AUTHORITY=credit_accept bash scripts/run_gap.sh active。",
    ]
    if col.errors:
        lines = [f"间隙权威核对未通过（{len(col.errors)} 项）：{e}" for e in col.errors[:6]] + lines

    view: dict[str, Any] = {
        "title": "间隙水位权威",
        "summary": ("两档权威在同一间隙轨迹上逐拍相反、汇合一致，中途弹出/乙隔离/拉长间隙全部通过"
                    if ok else f"间隙权威核对未通过：{len(col.errors)} 项错误"),
        "lines": lines,
        "table": table,
        "tables": [trace_table, b_table, extend_table, sweep_table],
        "ok": ok,
        "swap_ok": swap_ok,
        "active_policy": active,
        "checks": col.checks,
        "errors": col.errors,
        "logs": {tag: {"exists": log["exists"],
                       "pass": bool(log["pass_markers"]) and not log["fail_lines"],
                       "rows": len(log["rows"])} for tag, log in logs.items()},
    }

    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        report = {k: v for k, v in view.items() if k != "lines"}
        report["generated_at"] = datetime.now(timezone.utc).isoformat()
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
    except OSError:
        pass
    return view


def main() -> int:
    result = verify()
    compact = {k: v for k, v in result.items() if k not in ("table", "tables")}
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    if result["ok"]:
        print(f"GAP_CHECK_PASS errors=0 checks={len(result['checks'])} "
              f"swap_ok={result['swap_ok']} active={result['active_policy']}")
        return 0
    print(f"GAP_CHECK_FAIL errors={len(result['errors'])} checks={len(result['checks'])}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
