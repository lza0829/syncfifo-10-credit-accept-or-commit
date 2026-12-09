"""``credit_accept`` 策略：认接受（accept / side-port credit）权威。

规则：对外水位 = ``body_level + pending``。侧口接受沿（acc）一到，
``pending`` 加一，水位当拍即加一，哪怕字节还没写进存储体；到入体沿
（cmt）时 ``body`` 加一、``pending`` 减一，信用水位保持不变并与
认入体权威汇合。

在同一条带间隙写入轨迹上，间隙每一拍本权威读数都比 ``credit_commit``
高恰好 1（两档相反）；翻面重跑后日志里的对外水位序列整段对调。
"""

from __future__ import annotations

from harness.gap_engine import AUTH_ACCEPT as AUTHORITY
from harness.gap_engine import lamps

LABEL = "认接受（侧口一接受水位就加，哪怕体还没写上）"
AUTH_ID = 1  # tb_gap_level 的 +AUTH=credit_accept / +AUTH=1


def water_level(body_level: int, pending: int) -> int:
    """认接受权威水位 = 在体可见字节数 + 已接受未入体笔数。"""
    return body_level + pending


def lamp_vector(level: int) -> tuple[int, int, int, int]:
    lp = lamps(level)
    return (lp["empty"], lp["ae"], lp["af"], lp["full"])


__all__ = ["AUTHORITY", "LABEL", "AUTH_ID", "water_level", "lamp_vector"]
