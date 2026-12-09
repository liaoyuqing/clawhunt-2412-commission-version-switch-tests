"""场景 4：同一规则表同一生效日不能有两个已批准版本。

应用层先拒（错误码 DUPLICATE_EFFECTIVE_DATE），库层的部分唯一索引
再兜一层：绕过应用层直接插入会得到 23505。被拒后该生效日的版本与
金额仍按第一个已批准版本计算。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from commission import ingest_payment, select_version
from commission.errors import DuplicateEffectiveDateError
from commission.versioning import approve_version
from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment
from tests.support import accrual_amounts

INSERT_DUPLICATE = text(
    """
    INSERT INTO rule_version
        (id, org_id, site_id, rule_table_id, version_no, status, effective_from,
         effective_to, advisor_bp, manager_bp, closer_bp)
    VALUES
        (gen_random_uuid(), :org_id, :site_id, :rule_table_id, 9, 'approved', :effective_from,
         NULL, 400, 250, 450)
    """
)


def test_duplicate_effective_date_rejected(factory, clock):
    clock.set(datetime(2026, 6, 2, 10, 0, tzinfo=timezone.utc))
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
        table, version_no=3, effective_from=date(2026, 6, 1), rates=RATES["v1"], status="pending"
    )

    with pytest.raises(DuplicateEffectiveDateError) as app_error:
        approve_version(factory.session, v3, clock=clock)
    assert app_error.value.code == "DUPLICATE_EFFECTIVE_DATE"
    assert app_error.value.http_status == 409
    assert v3.status == "pending"

    savepoint = factory.session.begin_nested()
    with pytest.raises(IntegrityError) as db_error:
        factory.session.execute(
            INSERT_DUPLICATE,
            {
                "org_id": factory.org_id,
                "site_id": factory.site_id,
                "rule_table_id": table.id,
                "effective_from": date(2026, 6, 1),
            },
        )
    savepoint.rollback()
    sqlstate = getattr(db_error.value.orig, "sqlstate", None) or getattr(
        db_error.value.orig, "pgcode", None
    )
    assert sqlstate == "23505"
    assert "uq_rule_version_approved_effective_date" in str(db_error.value.orig)

    assert v2.status == "approved"
    assert v2.effective_from == date(2026, 6, 1)

    contract = factory.contract(signed_on=date(2026, 6, 1))
    payment = ingest_payment(
        factory.session,
        contract=contract,
        event_id="evt-2412-004",
        paid_at=clock.now(),
        amount_cents=AMOUNT_CENTS,
        clock=clock,
    )
    version = select_version(factory.session, contract)
    assert version.version_no == 2
    assert version.id == v2.id
    assert accrual_amounts(factory.session, payment.id) == split_payment(AMOUNT_CENTS, RATES["v2"])
