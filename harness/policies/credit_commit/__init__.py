"""``credit_commit`` 策略：认入体（commit / in-body visible）权威。

规则：对外水位只认存储体可见字节数 ``body_level``。接受沿（acc）与入体沿
（cmt）之间的间隙里，水位灯位保持旧值；只有 cmt 当拍字节写进存储体、
在体可见后水位才加一。

这与原始 ``rtl/sync_fifo.v`` 的指针计数、``data/fixtures/level_truth.txt``
刻度真值、以及“接受与入体同拍”的无间隙样本完全一致，因此是缺省活动权威
（见 ``harness/policies/active`` 与 ``harness/policy.py``）。
"""

from __future__ import annotations

from harness.gap_engine import AUTH_COMMIT as AUTHORITY
from harness.gap_engine import lamps

LABEL = "认入体（体写入可见之前水位保持旧值）"
AUTH_ID = 0  # tb_gap_level 的 +AUTH=0 / +AUTH=credit_commit


def water_level(body_level: int, pending: int) -> int:
    """认入体权威水位 = 在体可见字节数；在途接受不计。"""
    return body_level


def lamp_vector(level: int) -> tuple[int, int, int, int]:
    lp = lamps(level)
    return (lp["empty"], lp["ae"], lp["af"], lp["full"])


__all__ = ["AUTHORITY", "LABEL", "AUTH_ID", "water_level", "lamp_vector"]
