"""测试共用的小工具。"""

from __future__ import annotations

from commission.accrual import active_accruals


def accrual_amounts(session, payment_id) -> dict[str, int]:
    """当前生效的提成明细，角色到金额（分）。"""
    return {row.person_role: row.amount_cents for row in active_accruals(session, payment_id)}


def accrual_snapshot(session, payment_id) -> dict[str, tuple[str, int]]:
    """角色到（版本 id, 金额）的快照，用于逐字段比对。"""
    return {
        row.person_role: (str(row.version_id), row.amount_cents)
        for row in active_accruals(session, payment_id)
    }
