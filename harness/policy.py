"""间隙写入的水位记账权威（credit authority）选择与命名。

本题只允许两档权威（阈值数字 AF=12 / AE=4 / DEPTH=16 与
``data/fixtures/level_truth.txt`` 刻度真值一律不动）：

* ``credit_commit``（认入体，缺省）：体写入可见之前水位灯位保持旧值，
  只有入体沿（cmt）过后水位才加一。与原 ``sync_fifo`` 的 count 规则、
  无间隙（接受与入体同拍）样本完全一致。
* ``credit_accept``（认接受）：侧口接受沿（acc）一到水位就加一，
  哪怕字节还没写进存储体；入体时在途笔数回落、在体水位上升，信用水位汇合。

同一条带间隙写入轨迹上，间隙那几拍两档水位读数必须处于相邻两档、
灯位按同一份刻度真值各自自洽；翻面重跑后间隙水位整段对调。

翻面方式（优先级从高到低）：
1. 环境变量 ``WATER_AUTHORITY=credit_accept``
   （也接受 ``accept`` / ``credit_accept`` / ``认接受`` 等写法；
   兼容旧名 ``GAP_POLICY`` / ``CREDIT_POLICY``）；
2. 标记文件 ``harness/policies/active``（内容为 ``credit_accept`` 或
   ``credit_commit``；也兼容 current/selected/policy/ACTIVE 等标记名，
   以及各档目录下的 ``SELECTED`` 标记）；
3. 缺省 ``credit_commit``（原水位规则）。

``scripts/run_gap.sh`` 与本模块共用同一约定；``run_sim.sh`` 会强制两档
（外加拉长间隙）都跑，用于核对同一间隙轨迹上两档读数相反、中途弹出净水位
一致、乙队列隔离与拉长间隙后的对外结论。
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_DIR = ROOT / "harness" / "policies"
ACTIVE_MARKERS = ("active", "current", "selected", "policy", "ACTIVE")

# 两档权威的规范名（与 harness/policies/ 下目录名一致）。
POLICIES: tuple[str, ...] = ("credit_commit", "credit_accept")
LABELS: dict[str, str] = {
    "credit_commit": "认入体（体可见才加水）",
    "credit_accept": "认接受（侧口接受即加水）",
}
ALIASES: dict[str, str] = {
    # credit_commit
    "credit_commit": "credit_commit",
    "creditcommit": "credit_commit",
    "commit": "credit_commit",
    "cmt": "credit_commit",
    "inbody": "credit_commit",
    "in_body": "credit_commit",
    "body": "credit_commit",
    "入体": "credit_commit",
    "认入体": "credit_commit",
    "体写入": "credit_commit",
    # credit_accept
    "credit_accept": "credit_accept",
    "creditaccept": "credit_accept",
    "accept": "credit_accept",
    "acc": "credit_accept",
    "credit": "credit_accept",
    "side": "credit_accept",
    "接受": "credit_accept",
    "认接受": "credit_accept",
    "侧口接受": "credit_accept",
}

# 核心间隙轨迹的节拍编号（与 tb/tb_gap_level.v、harness/gap_engine.py 严格对应）。
# sc=2 从空起的单笔间隙写（GAP=2）：ord 10=接受当拍，11=间隙空闲拍，12=入体。
SIMPLE_GAP_ORDS: tuple[int, ...] = (10, 11)
SIMPLE_CMT_ORD = 12
# sc=3 间隙中途插弹出：ord 22=接受，23=中途弹出，24=间隙空闲，25=入体。
POPMID_ORDS: tuple[int, ...] = (22, 23, 24)
POPMID_CMT_ORD = 25
# sc=4 AE 阈值边界（起点 body=4）：ord 34=接受，35=间隙，36=入体。
THRESH_GAP_ORDS: tuple[int, ...] = (34, 35)
THRESH_CMT_ORD = 36
# 乙队列隔离核对点：甲队每个 A 节拍都会附带一行 q=B sc=90 ord=1000+<A ord>。
B_HOLD_SC = 90
B_HOLD_BASE = 1000
B_OWN_GAP_ORDS: tuple[int, ...] = (200, 201)
B_OWN_CMT_ORD = 202


def normalize(name: str | None) -> str | None:
    """把常见写法归一到 credit_commit / credit_accept；无法识别返回 None。"""
    if name is None:
        return None
    token = name.strip().lower().replace("-", "_").replace(" ", "")
    # 中文别名不经 lower/替换影响；先直接查原串与去空白串。
    if name.strip() in ("认入体", "认接受", "入体", "接受", "侧口接受", "体写入"):
        return ALIASES[name.strip()]
    return ALIASES.get(token)


def marker_policy() -> str | None:
    for marker in ACTIVE_MARKERS:
        path = POLICY_DIR / marker
        if path.is_file():
            found = normalize(path.read_text(encoding="utf-8", errors="replace"))
            if found:
                return found
    # 兼容在某一档目录里放 SELECTED 标记的写法。
    for pol in POLICIES:
        if (POLICY_DIR / pol / "SELECTED").is_file():
            return pol
    return None


def active_policy() -> str:
    """当前对外选用的权威；环境变量 > 标记文件 > 缺省认入体。"""
    env = (
        os.environ.get("WATER_AUTHORITY")
        or os.environ.get("GAP_POLICY")
        or os.environ.get("CREDIT_POLICY")
        or os.environ.get("AUTHORITY")
    )
    if env:
        found = normalize(env)
        if found:
            return found
    marked = marker_policy()
    if marked:
        return marked
    return "credit_commit"


def authority_id(name: str | None = None) -> int:
    """TB plusarg 用的数值翻面位：credit_commit=0（缺省），credit_accept=1。"""
    pol = normalize(name) if name is not None else active_policy()
    return 1 if pol == "credit_accept" else 0


def set_active_policy(policy: str) -> str:
    """写入活动标记文件供脚本/页面翻面；返回归一后的权威名。"""
    normalized = normalize(policy)
    if normalized not in POLICIES:
        raise ValueError(f"未知水位记账权威: {policy!r}（只支持 {POLICIES}）")
    POLICY_DIR.mkdir(parents=True, exist_ok=True)
    (POLICY_DIR / "active").write_text(normalized + "\n", encoding="utf-8")
    return normalized
