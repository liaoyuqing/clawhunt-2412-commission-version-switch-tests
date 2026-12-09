"""场景 5：新版本被驳回后旧版本继续生效，effective_to 不变。

驳回只改新版本自身状态并留一条审计；旧版本区间、状态与金额都不受影响。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select

from commission import ingest_payment, reject_version, select_version
from commission.models import VersionAudit
from commission.versioning import select_version_on
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_amounts


def test_rejected_version_keeps_previous_one(factory, clock):
    clock.set(datetime(2026, 8, 20, 10, 0, tzinfo=timezone.utc))
    table = factory.general_table()
    factory.version(
        table,
        version_no=1,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 6, 1),
        rates=RATES["v1"],
    )
    v2 = factory.version(
        table, version_no=2, effective_from=date(2026, 6, 1), rates=RATES["v2"]
    )
    v3 = factory.version(
        table, version_no=3, effective_from=date(2026, 9, 1), rates=RATES["cv1"], status="pending"
    )

    before_to = v2.effective_to
    reject_version(factory.session, v3, clock=clock, reason="费率口径未通过复核")
    assert v3.status == "rejected"
    assert v3.rejection_reason == "费率口径未通过复核"
    assert v2.status == "approved"
    assert v2.effective_to == before_to
    assert before_to is None

    audits = factory.session.execute(
        select(VersionAudit).where(VersionAudit.rule_version_id == v3.id)
    ).scalars().all()
    assert len(audits) == 1
    assert audits[0].before_state == {"status": "pending"}
    assert audits[0].after_state == {"status": "rejected"}
    old_audits = factory.session.execute(
        select(func.count())
        .select_from(VersionAudit)
        .where(VersionAudit.rule_version_id == v2.id)
    ).scalar_one()
    assert old_audits == 0

    contract = factory.contract(signed_on=date(2026, 9, 5))
    payment = ingest_payment(
        factory.session,
        contract=contract,
        event_id="evt-2412-005",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    assert select_version_on(factory.session, table, date(2026, 9, 5)).id == v2.id
    version = select_version(factory.session, contract)
    assert version.version_no == 2
    assert version.id == v2.id
    assert accrual_amounts(factory.session, payment.id) == split_payment(AMOUNT_CENTS, RATES["v2"])
