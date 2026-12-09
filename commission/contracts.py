"""签约：把签约当时生效的规则表钉在合同上。"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session

from commission.clock import Clock
from commission.errors import NoEffectiveVersionError
from commission.models import Contract, RuleTable
from commission.versioning import resolve_rule_table


def sign_contract(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    signed_on: date,
    amount_cents: int,
    clock: Clock,
    club_id: uuid.UUID | None = None,
) -> Contract:
    """创建合同，并把当时可用的规则表记录在合同上。"""
    probe = Contract(
        org_id=org_id,
        site_id=site_id,
        club_id=club_id,
        signed_on=signed_on,
        amount_cents=amount_cents,
        status="signed",
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    table: RuleTable | None = resolve_rule_table(session, probe)
    if table is None:
        raise NoEffectiveVersionError(f"签约日 {signed_on} 没有可用的规则表")
    now = clock.now()
    probe.rule_table_id = table.id
    probe.created_at = now
    probe.updated_at = now
    session.add(probe)
    session.flush()
    return probe
