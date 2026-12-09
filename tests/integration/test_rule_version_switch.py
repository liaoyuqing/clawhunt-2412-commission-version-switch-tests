"""场景 1：生效日当天 00:00 至 00:05 之间到达的回款。

定时任务固定在同一时刻发布生效版本，本用例把它留在前一日：
00:02 到达的回款仍须按合同签约日选到新版本，且结果与 00:10 任务
执行后重算逐字段相同；只读发布缓存的反向探针会停在旧版本。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from commission import ingest_payment, recompute_payment, select_version
from commission.versioning import cached_version, latest_batch_run, resolve_rule_table
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_amounts


def test_effective_day_before_batch_run(factory, clock):
    clock.set(datetime(2026, 5, 31, 0, 5, tzinfo=timezone.utc))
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
    factory.publish_at(datetime(2026, 5, 31, 0, 5, tzinfo=timezone.utc))
    baseline = latest_batch_run(factory.session, org_id=factory.org_id)
    assert table.published_version_id == v1.id
    assert baseline.ran_at.date() == date(2026, 5, 31)

    clock.set(datetime(2026, 6, 1, 0, 2, tzinfo=timezone.utc))
    assert latest_batch_run(factory.session, org_id=factory.org_id).ran_at.date() < clock.now().date()

    contract = factory.contract(signed_on=date(2026, 6, 1))
    payment = ingest_payment(
        factory.session,
        contract=contract,
        event_id="evt-2412-001",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )

    version = select_version(factory.session, contract)
    assert version.version_no == 2
    assert version.id == v2.id
    assert payment.version_id == v2.id

    rows = accrual_amounts(factory.session, payment.id)
    assert rows == split_payment(AMOUNT_CENTS, RATES["v2"])
    assert len(rows) == 3

    cached = cached_version(factory.session, resolve_rule_table(factory.session, contract))
    assert cached.version_no == 1
    assert split_payment(AMOUNT_CENTS, RATES["v1"]) != rows

    clock.set(datetime(2026, 6, 1, 0, 10, tzinfo=timezone.utc))
    factory.publish_at(clock.now())
    after_run = latest_batch_run(factory.session, org_id=factory.org_id)
    assert after_run.ran_at > baseline.ran_at
    assert table.published_version_id == v2.id

    recomputed = recompute_payment(factory.session, payment, clock=clock)
    rows_after = {row.person_role: row.amount_cents for row in recomputed}
    assert rows_after == rows
    assert select_version(factory.session, contract).version_no == 2
