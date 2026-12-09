"""水位记账权威策略包（credit authority policies）。

两个子包与 ``harness/policies/`` 下的目录一一对应，也是本题的两个记账档位：

* :mod:`harness.policies.credit_commit` —— 认入体（缺省，原水位规则）；
* :mod:`harness.policies.credit_accept` —— 认接受（侧口接受即加水）。

节拍级参考模型与轨迹真值在 :mod:`harness.gap_engine`；翻面约定在
:mod:`harness.policy`。
"""

from __future__ import annotations

from . import credit_accept, credit_commit

AUTHORITIES = (credit_commit.AUTHORITY, credit_accept.AUTHORITY)

__all__ = ["credit_accept", "credit_commit", "AUTHORITIES"]
