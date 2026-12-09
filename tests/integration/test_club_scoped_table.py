"""场景 6：新增会所专属规则表后的作用域。

签约那一刻按 SQL 条件选表并钉在合同上：专属表只对本会所、且只在激活日
之后签约的合同生效；专属表存在但没有覆盖该日期时不回退通用表；软删除
专属表不改写既有合同的提成明细。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from commission import ingest_payment, recompute_payment, select_version
from commission.errors import NoEffectiveVersionError
from commission.versioning import resolve_rule_table, select_version_on
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_amounts, accrual_snapshot


def test_club_scoped_table_scope(factory, clock):
    clock.set(datetime(2026, 7, 10, 10, 0, tzinfo=timezone.utc))
    general = factory.general_table()
    factory.version(
        general,
        version_no=1,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 6, 1),
        rates=RATES["v1"],
    )
    v2 = factory.version(
        general, version_no=2, effective_from=date(2026, 6, 1), rates=RATES["v2"]
    )
    club_a = factory.club_table(club_id=factory.club_a, activated_from=date(2026, 7, 1))
    cv1 = factory.version(
        club_a, version_no=1, effective_from=date(2026, 7, 1), rates=RATES["cv1"]
    )

    contract_new = factory.contract(signed_on=date(2026, 7, 5), club_id=factory.club_a)
    contract_old = factory.contract(signed_on=date(2026, 6, 20), club_id=factory.club_a)
    assert contract_new.rule_table_id == club_a.id
    assert contract_old.rule_table_id == general.id
    assert resolve_rule_table(factory.session, contract_new).scope == "club"
    assert resolve_rule_table(factory.session, contract_old).scope == "general"

    contract_other_club = factory.contract(signed_on=date(2026, 7, 10), club_id=factory.club_b)
    assert contract_other_club.rule_table_id == general.id

    version_new = select_version(factory.session, contract_new)
    assert version_new.version_no == 1
    assert version_new.id == cv1.id
    version_old = select_version(factory.session, contract_old)
    assert version_old.version_no == 2
    assert version_old.id == v2.id

    payment_new = ingest_payment(
        factory.session,
        contract=contract_new,
        event_id="evt-2412-006a",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    payment_old = ingest_payment(
        factory.session,
        contract=contract_old,
        event_id="evt-2412-006b",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    assert accrual_amounts(factory.session, payment_new.id) == split_payment(AMOUNT_CENTS, RATES["cv1"])
    assert accrual_amounts(factory.session, payment_old.id) == split_payment(AMOUNT_CENTS, RATES["v2"])

    club_b = factory.club_table(
        club_id=factory.club_b, activated_from=date(2026, 8, 1), name="会所 B 专属提成规则表"
    )
    factory.version(
        club_b, version_no=1, effective_from=date(2026, 8, 20), rates=RATES["cv1"]
    )
    gap_contract = factory.contract(signed_on=date(2026, 8, 5), club_id=factory.club_b)
    assert gap_contract.rule_table_id == club_b.id
    with pytest.raises(NoEffectiveVersionError) as gap_error:
        select_version(factory.session, gap_contract)
    assert gap_error.value.code == "NO_EFFECTIVE_VERSION"
    assert select_version_on(factory.session, club_b, date(2026, 8, 5)) is None
    assert select_version_on(factory.session, general, date(2026, 8, 5)).id == v2.id

    snapshot = accrual_snapshot(factory.session, payment_old.id)
    club_a.deleted_at = clock.now()
    factory.session.flush()
    recomputed = recompute_payment(factory.session, payment_old, clock=clock)
    assert {row.person_role: (str(row.version_id), row.amount_cents) for row in recomputed} == snapshot
    assert accrual_snapshot(factory.session, payment_old.id) == snapshot
