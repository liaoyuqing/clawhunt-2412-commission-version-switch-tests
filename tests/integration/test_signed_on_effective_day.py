"""场景 3：签约日恰为新版本生效日时命中新版本。

成对断言前一天的签约仍命中旧版本；旧版本区间右端等于新版本左端，
左闭右开下这一天只被一个版本覆盖。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from commission import ingest_payment, select_version, versions_covering
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_amounts


def test_signed_on_effective_day(factory, clock):
    clock.set(datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc))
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
    assert v1.effective_to == v2.effective_from == date(2026, 6, 1)

    new_contract = factory.contract(signed_on=date(2026, 6, 1))
    old_contract = factory.contract(signed_on=date(2026, 5, 31))

    version_new = select_version(factory.session, new_contract)
    assert version_new.version_no == 2
    assert version_new.id == v2.id

    version_old = select_version(factory.session, old_contract)
    assert version_old.version_no == 1
    assert version_old.id == v1.id

    covering = versions_covering(factory.session, table, date(2026, 6, 1))
    assert len(covering) == 1
    assert covering[0].id == v2.id
    assert [item.version_no for item in covering] == [2]

    payment_new = ingest_payment(
        factory.session,
        contract=new_contract,
        event_id="evt-2412-003a",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    payment_old = ingest_payment(
        factory.session,
        contract=old_contract,
        event_id="evt-2412-003b",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    assert accrual_amounts(factory.session, payment_new.id) == split_payment(AMOUNT_CENTS, RATES["v2"])
    assert accrual_amounts(factory.session, payment_old.id) == split_payment(AMOUNT_CENTS, RATES["v1"])
