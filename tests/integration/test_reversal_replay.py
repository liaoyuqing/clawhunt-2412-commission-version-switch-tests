"""场景 7：跨越版本切换日的回款撤销与重放。

撤销不写负数金额，重放使用同一 event_id 只落一条回款；两次计算的
版本与每人金额逐字段相同。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select

from commission import ingest_payment, reverse_payment, select_version
from commission.accrual import active_accruals
from commission.models import CommissionAccrual, Payment
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_snapshot


def test_reversal_and_replay_across_switch_day(factory, clock):
    table = factory.general_table()
    v1 = factory.version(
        table,
        version_no=1,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 6, 1),
        rates=RATES["v1"],
    )
    factory.version(
        table, version_no=2, effective_from=date(2026, 6, 1), rates=RATES["v2"]
    )

    clock.set(datetime(2026, 5, 31, 23, 50, tzinfo=timezone.utc))
    contract = factory.contract(signed_on=date(2026, 5, 10))
    payment = ingest_payment(
        factory.session,
        contract=contract,
        event_id="evt-2412-007",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    version = select_version(factory.session, contract)
    assert version.version_no == 1
    assert version.id == v1.id
    first_rows = accrual_snapshot(factory.session, payment.id)
    first_total = sum(amount for _, amount in first_rows.values())
    assert {role: amount for role, (_, amount) in first_rows.items()} == split_payment(
        AMOUNT_CENTS, RATES["v1"]
    )

    clock.set(datetime(2026, 6, 2, 9, 0, tzinfo=timezone.utc))
    reverse_payment(factory.session, payment, clock=clock)
    assert payment.status == "reversed"
    assert active_accruals(factory.session, payment.id) == []
    min_amount = factory.session.execute(
        select(func.min(CommissionAccrual.amount_cents)).where(
            CommissionAccrual.payment_id == payment.id
        )
    ).scalar_one()
    assert min_amount >= 0
    posted_total = factory.session.execute(
        select(func.coalesce(func.sum(CommissionAccrual.amount_cents), 0)).where(
            CommissionAccrual.payment_id == payment.id,
            CommissionAccrual.status == "posted",
        )
    ).scalar_one()
    assert posted_total == 0

    clock.set(datetime(2026, 6, 3, 9, 0, tzinfo=timezone.utc))
    replayed = ingest_payment(
        factory.session,
        contract=contract,
        event_id="evt-2412-007",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    assert replayed.id == payment.id
    assert replayed.version_id == v1.id
    payment_count = factory.session.execute(
        select(func.count()).select_from(Payment).where(Payment.event_id == "evt-2412-007")
    ).scalar_one()
    assert payment_count == 1

    second_rows = accrual_snapshot(factory.session, replayed.id)
    assert second_rows == first_rows
    assert sum(amount for _, amount in second_rows.values()) == first_total
    assert len(second_rows) == 3
    assert select_version(factory.session, contract).version_no == 1
