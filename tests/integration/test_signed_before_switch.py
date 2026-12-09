"""场景 2：签约日在旧版本区间、回款在新版本生效之后，仍按旧版本计算。

对照组把选版依据换成回款日，命中版本与每人金额都会变，证明本用例
确实在考「按签约日选版」而不是碰巧都算对。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from commission import ingest_payment, select_version
from commission.versioning import select_version_on
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_amounts


def test_payment_after_switch_uses_signed_version(factory, clock):
    table = factory.general_table()
    v1 = factory.version(
        table,
        version_no=1,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 6, 1),
        rates=RATES["v1"],
    )
    v2 = factory.version(
        table, version_no=2, effective_from=date(2026, 6, 1), rates=RATES["v2"]
    )
    factory.publish_at(datetime(2026, 6, 10, 0, 5, tzinfo=timezone.utc))
    clock.set(datetime(2026, 6, 10, 10, 0, tzinfo=timezone.utc))
    assert table.published_version_id == v2.id

    contract = factory.contract(signed_on=date(2026, 3, 15))
    payment = ingest_payment(
        factory.session,
        contract=contract,
        event_id="evt-2412-002",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )

    version = select_version(factory.session, contract)
    assert version.version_no == 1
    assert version.id == v1.id

    rows = accrual_amounts(factory.session, payment.id)
    assert rows == split_payment(AMOUNT_CENTS, RATES["v1"])

    by_paid_day = select_version_on(factory.session, table, clock.now().date())
    assert by_paid_day.id == v2.id
    assert split_payment(AMOUNT_CENTS, RATES["v2"]) != rows
