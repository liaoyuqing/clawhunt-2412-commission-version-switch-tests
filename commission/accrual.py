"""按版本算每人金额、回款入账、撤销与重放。

金额分配规则（写进 README，测试用独立 Fraction 实现交叉验算）：
- 应发总额 = floor(回款金额 × 三角色费率之和 / 10000)；
- 顾问、主管各自 floor(回款金额 × 本人费率 / 10000)；
- 成交人拿应发总额减去前两人之后的余额，尾差归成交人。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from commission.clock import Clock
from commission.errors import NoEffectiveVersionError
from commission.models import CommissionAccrual, Contract, Payment, RuleVersion
from commission.versioning import select_version

ROLES = ("advisor", "manager", "closer")

PERSON_IDS: dict[str, uuid.UUID] = {
    "advisor": uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1"),
    "manager": uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"),
    "closer": uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3"),
}


def split_amount(amount_cents: int, version: RuleVersion) -> dict[str, int]:
    """按版本费率把一笔回款拆成三个角色的提成（分）。"""
    total_bp = version.advisor_bp + version.manager_bp + version.closer_bp
    total = amount_cents * total_bp // 10000
    advisor = amount_cents * version.advisor_bp // 10000
    manager = amount_cents * version.manager_bp // 10000
    closer = total - advisor - manager
    return {"advisor": advisor, "manager": manager, "closer": closer}


def _find_payment(session: Session, *, org_id: uuid.UUID, event_id: str) -> Payment | None:
    stmt = select(Payment).where(Payment.org_id == org_id, Payment.event_id == event_id)
    return session.execute(stmt).scalars().first()


def _write_accruals(
    session: Session, payment: Payment, contract: Contract, *, clock: Clock
) -> list[CommissionAccrual]:
    """重算并覆盖一个回款的提成明细（按角色唯一，重复执行不会翻倍）。"""
    now = clock.now()
    session.execute(delete(CommissionAccrual).where(CommissionAccrual.payment_id == payment.id))
    version = select_version(session, contract)
    amounts = split_amount(payment.amount_cents, version)
    payment.version_id = version.id
    payment.updated_at = now
    rows = []
    for role in ROLES:
        row = CommissionAccrual(
            org_id=payment.org_id,
            site_id=payment.site_id,
            payment_id=payment.id,
            version_id=version.id,
            person_role=role,
            person_id=PERSON_IDS[role],
            amount_cents=amounts[role],
            status="posted",
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        rows.append(row)
    session.flush()
    return rows


def ingest_payment(
    session: Session,
    *,
    contract: Contract,
    event_id: str,
    paid_at: datetime,
    amount_cents: int,
    clock: Clock,
) -> Payment:
    """回款入账。同一 event_id 重放不会新增回款行，只重算明细。"""
    payment = _find_payment(session, org_id=contract.org_id, event_id=event_id)
    if payment is None:
        payment = Payment(
            org_id=contract.org_id,
            site_id=contract.site_id,
            contract_id=contract.id,
            event_id=event_id,
            paid_at=paid_at,
            amount_cents=amount_cents,
            status="posted",
            created_at=clock.now(),
            updated_at=clock.now(),
        )
        session.add(payment)
        session.flush()
    elif payment.status == "reversed":
        payment.status = "posted"
        payment.paid_at = paid_at
    _write_accruals(session, payment, contract, clock=clock)
    return payment


def recompute_payment(session: Session, payment: Payment, *, clock: Clock) -> list[CommissionAccrual]:
    """按当前数据重算一个回款的提成明细，返回新的三行。"""
    contract = session.get(Contract, payment.contract_id)
    if contract is None:
        raise NoEffectiveVersionError(f"回款 {payment.id} 找不到合同")
    return _write_accruals(session, payment, contract, clock=clock)


def reverse_payment(session: Session, payment: Payment, *, clock: Clock) -> Payment:
    """撤销回款：明细行改状态保留审计轨迹，不写任何负数金额。"""
    now = clock.now()
    payment.status = "reversed"
    payment.updated_at = now
    rows = session.execute(
        select(CommissionAccrual).where(CommissionAccrual.payment_id == payment.id)
    ).scalars().all()
    for row in rows:
        row.status = "reversed"
        row.updated_at = now
    session.flush()
    return payment


def active_accruals(session: Session, payment_id: uuid.UUID) -> list[CommissionAccrual]:
    stmt = select(CommissionAccrual).where(
        CommissionAccrual.payment_id == payment_id,
        CommissionAccrual.status == "posted",
    )
    return list(session.execute(stmt).scalars().all())
