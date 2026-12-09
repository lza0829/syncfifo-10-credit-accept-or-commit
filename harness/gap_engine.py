"""Beat-accurate reference model for the accept/commit water-level authority.

This module is the single source of truth for the gap trajectory that
``tb/tb_gap_level.v`` drives and that ``harness/gap_check.py`` checks against
the simulation logs. It is pure standard library so it can run anywhere.

Model (one row = one clock edge at which event strobes are sampled, plus the
stable post-edge observation):

* ``acc=1`` 接受沿：侧口握手接受一笔写 -> pending + 1（认接受水位当拍 +1）。
* ``cmt=1`` 入体沿：字节在存储体可见（= 体内写使能）-> body + 1、pending - 1。
* ``pop=1`` 弹出沿：从在体队列弹出一笔 -> body - 1（只能弹已入体字节）。
* ``lvl_commit = body``          （credit_commit 认入体权威）
* ``lvl_accept = body + pending``（credit_accept 认接受权威）

无间隙样本 acc 与 cmt 同拍：pending 净变化 0、body +1，两权威水位相同，
即原 sync_fifo 水位规则。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "data" / "fixtures" / "gap_trajectory.txt"

DEPTH = 16
AF_LEVEL = 12
AE_LEVEL = 4

AUTH_COMMIT = "credit_commit"
AUTH_ACCEPT = "credit_accept"
AUTHORITIES = (AUTH_COMMIT, AUTH_ACCEPT)


def lamps(level: int) -> dict[str, int]:
    """Same truth function as rtl/fifo_flags.v and data/fixtures/level_truth.txt."""
    return {
        "empty": int(level == 0),
        "ae": int(level <= AE_LEVEL),
        "af": int(level >= AF_LEVEL),
        "full": int(level == DEPTH),
    }


@dataclass(frozen=True)
class Beat:
    q: str
    sc: int
    ord: int
    acc: int
    cmt: int
    pop: int
    body: int
    pend: int

    @property
    def lvl_commit(self) -> int:
        return self.body

    @property
    def lvl_accept(self) -> int:
        return self.body + self.pend

    def level_for(self, authority: str) -> int:
        return self.lvl_accept if authority == AUTH_ACCEPT else self.lvl_commit

    def lamp_tuple(self, authority: str) -> tuple[int, int, int, int]:
        lp = lamps(self.level_for(authority))
        return (lp["empty"], lp["ae"], lp["af"], lp["full"])

    def fixture_row(self) -> list[str]:
        lc = lamps(self.lvl_commit)
        la = lamps(self.lvl_accept)
        return [
            self.q, str(self.sc), str(self.ord),
            str(self.acc), str(self.cmt), str(self.pop),
            str(self.body), str(self.pend),
            str(self.lvl_commit), str(self.lvl_accept),
            *[str(lc[k]) for k in ("empty", "ae", "af", "full")],
            *[str(la[k]) for k in ("empty", "ae", "af", "full")],
        ]


# Event tuple: (scenario, ord, acc, cmt, pop). Ord numbering is the contract
# shared with tb/tb_gap_level.v and harness/policy.py.
def a_events(gap_extend: int = 4) -> list[tuple[int, int, int, int, int]]:
    """Queue A master trajectory (continuous, no reset between phases)."""
    ev: list[tuple[int, int, int, int, int]] = []

    def add(sc: int, ord_id: int, acc: int = 0, cmt: int = 0, pop: int = 0) -> None:
        ev.append((sc, ord_id, acc, cmt, pop))

    # sc=1 无间隙样本：三笔接受与入体同拍的写（原水位规则，两权威一致）。
    for k in range(3):
        add(1, 1 + k, 1, 1, 0)
    # 三笔同拍写随后逐笔弹出排空（ord4..6），使 sc=2 从空队列起。
    for ord_id in (4, 5, 6):
        add(1, ord_id, 0, 0, 1)

    # sc=2 核心：从空起单笔间隙写，GAP=2。
    # ord10 接受当拍（间隙第 1 拍，认接受已 +1 / 认入体仍 0）；
    # ord11 间隙空闲拍（两档仍相反）；ord12 入体可见（两权威汇合到 1）。
    add(2, 10, 1, 0, 0)
    add(2, 11, 0, 0, 0)
    add(2, 12, 0, 1, 0)
    add(2, 13, 0, 0, 1)  # 弹出该笔，sc=2 结束回到空。

    # sc=3 间隙中途插入弹出（起点 body=2，间隙 GAP=3）。
    add(3, 20, 1, 1, 0)  # 预备在体字节 1
    add(3, 21, 1, 1, 0)  # 预备在体字节 2（body=2）
    add(3, 22, 1, 0, 0)  # 间隙写 W3 接受：commit=2 / accept=3
    add(3, 23, 0, 0, 1)  # 间隙中途弹出一笔在体字节：body 2->1
    add(3, 24, 0, 0, 0)  # 间隙空闲：commit=1 / accept=2
    add(3, 25, 0, 1, 0)  # W3 入体：body 1->2，两权威汇合到 2
    add(3, 26, 0, 0, 1)  # 排空剩余在体字节（对拍弹出数据）
    add(3, 27, 0, 0, 1)  # body -> 0

    # sc=4 阈值边界：从 body=0 灌到 4（AE=4 边界），再做单笔间隙写 GAP=2。
    for k in range(4):
        add(4, 30 + k, 1, 1, 0)  # ord30..33 -> body=4
    add(4, 34, 1, 0, 0)  # 接受：commit L=4（将空灯亮）/ accept L=5（将空灭）
    add(4, 35, 0, 0, 0)  # 间隙拍：阈值灯位仍相反
    add(4, 36, 0, 1, 0)  # 入体：body=5，两权威汇合（将空同灭）
    for k in range(5):
        add(4, 37 + k, 0, 0, 1)  # 排空 5 笔 -> body=0

    # sc=5 拉长间隙：单笔间隙写，间隙拍数 = gap_extend（运行时 +GAP=N）。
    g = max(1, min(8, int(gap_extend)))
    add(5, 50, 1, 0, 0)                    # 接受当拍（间隙第 1 拍）
    for ord_id in range(51, 50 + g):       # 其余 g-1 个间隙空闲拍
        add(5, ord_id, 0, 0, 0)
    add(5, 50 + g, 0, 1, 0)                # 入体沿
    add(5, 60, 0, 0, 1)                    # 收尾弹出（ord 固定，不随 G 漂移），A 回 0

    return ev


def b_events() -> list[tuple[int, int, int, int, int]]:
    """Queue B own schedule: prefill to 8 and hold; own gap at the end."""
    ev: list[tuple[int, int, int, int, int]] = []
    for k in range(8):
        ev.append((8, 100 + k, 1, 1, 0))  # ord100..107 -> body=8
    ev.append((8, 108, 0, 0, 0))          # 停稳核对行
    # 乙自己的单笔间隙写 GAP=2（在甲全部轨迹结束之后）。
    ev.append((9, 200, 1, 0, 0))          # body=8,pend=1: commit=8 / accept=9
    ev.append((9, 201, 0, 0, 0))
    ev.append((9, 202, 0, 1, 0))          # body=9,pend=0 汇合
    return ev


def simulate(q: str, events: Iterable[tuple[int, int, int, int, int]]) -> list[Beat]:
    body = 0
    pend = 0
    beats: list[Beat] = []
    for sc, ord_id, acc, cmt, pop in events:
        body += cmt - pop
        pend += acc - cmt
        if body < 0 or pend < 0:
            raise ValueError(f"illegal event sequence q={q} ord={ord_id}: body={body} pend={pend}")
        beats.append(Beat(q, sc, ord_id, acc, cmt, pop, body, pend))
    return beats


def canonical_beats(gap_extend: int = 4) -> dict[tuple[str, int], Beat]:
    """All canonical beats keyed by (queue, ord), including B hold samples."""
    beats: dict[tuple[str, int], Beat] = {}
    for b in simulate("A", a_events(gap_extend)):
        beats[("A", b.ord)] = b
    for b in simulate("B", b_events()):
        beats[("B", b.ord)] = b
    # 甲队每个节拍上，乙队都有一个并行保持核对点（乙无事件，恒 body=8/pend=0）。
    for a in simulate("A", a_events(gap_extend)):
        beats[("B", 1000 + a.ord)] = Beat("B", 90, 1000 + a.ord, 0, 0, 0, 8, 0)
    return beats


FIXTURE_HEADER = [
    "# gap_trajectory.txt — 接受/入体间隙水位权威节拍真值",
    "# DEPTH=16 AF=12 AE=4；列：q sc ord acc cmt pop body pend",
    "#   lvl_commit lvl_accept",
    "#   lamps_commit(empty ae af full) lamps_accept(empty ae af full)",
    "# 由 harness/gap_engine.py 生成，harness/gap_check.py 逐行对账。",
]
FIXTURE_COLUMNS = (
    "q sc ord acc cmt pop body pend lvl_commit lvl_accept "
    "e_c ae_c af_c f_c e_a ae_a af_a f_a"
)


def write_fixture(path: Path | None = None, gap_extend: int = 4) -> Path:
    path = path or FIXTURE
    beats = canonical_beats(gap_extend)
    lines = list(FIXTURE_HEADER) + ["# " + FIXTURE_COLUMNS]
    # 按队列与时间顺序输出：A 全部 ord，然后 B 自身 ord，再 B 保持点。
    for q in ("A", "B"):
        for key in sorted(k for k in beats if k[0] == q):
            b = beats[key]
            if q == "B" and b.sc == 90:
                continue
            lines.append(" ".join(b.fixture_row()))
    for key in sorted(k for k in beats if k[0] == "B" and beats[k].sc == 90):
        lines.append(" ".join(beats[key].fixture_row()))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def load_fixture(path: Path | None = None) -> list[dict[str, int | str]]:
    path = path or FIXTURE
    rows: list[dict[str, int | str]] = []
    if not path.is_file():
        return rows
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        p = ln.split()
        # 18 列：q sc ord acc cmt pop body pend（8）+ 两档水位（2）+ 两档灯各 4（8）。
        if len(p) != 18:
            continue
        keys = ["q", "sc", "ord", "acc", "cmt", "pop", "body", "pend",
                "lvl_commit", "lvl_accept",
                "e_c", "ae_c", "af_c", "f_c", "e_a", "ae_a", "af_a", "f_a"]
        row: dict[str, int | str] = {}
        for k, v in zip(keys, p):
            row[k] = v if k == "q" else int(v)
        rows.append(row)
    return rows


def extend_sweep(gaps: Iterable[int] = range(1, 9)) -> dict[str, object]:
    """拉长间隙不变量扫描：任意 G 下，每个间隙拍两权威差恰好 1，入体后汇合。"""
    results = []
    ok = True
    for g in gaps:
        beats = simulate("A", a_events(g))
        gap_beats = [b for b in beats if b.sc == 5 and b.pend == 1]
        cmt_beat = next(b for b in beats if b.sc == 5 and b.cmt == 1)
        pair_ok = all(b.lvl_accept == b.lvl_commit + 1 for b in gap_beats)
        converge_ok = cmt_beat.lvl_commit == cmt_beat.lvl_accept == 1
        count_ok = len(gap_beats) == g
        good = pair_ok and converge_ok and count_ok
        ok = ok and good
        results.append({"gap": g, "gap_beats": len(gap_beats),
                        "opposite_by_one": pair_ok, "converge_at_commit": converge_ok,
                        "ok": good})
    return {"ok": ok, "gaps": list(results)}


if __name__ == "__main__":
    import json
    import sys

    if "--write-fixture" in sys.argv:
        out = write_fixture()
        print(f"wrote {out}")
    else:
        rep = extend_sweep()
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        raise SystemExit(0 if rep["ok"] else 1)
