"""选表、选版、审批、驳回与定时任务。

两条硬规则：
1. 选版依据是合同的签约日，不是回款日，也不是「当前已发布的版本」；
2. 规则版本生效区间左闭右开 [effective_from, effective_to)，区间端点
   相等不算重叠，因此签约日恰为新版本生效日时命中新版本。
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from commission.clock import Clock
from commission.errors import (
    DuplicateEffectiveDateError,
    NoEffectiveVersionError,
    VersionStateError,
)
from commission.models import BatchRun, Contract, RuleTable, RuleVersion, VersionAudit

ACTIVE_STATUSES = ("approved", "superseded")


def resolve_rule_table(session: Session, contract: Contract) -> RuleTable | None:
    """按签约日选规则表：会所专属表优先，其次通用表。

    条件全部下推到 SQL：软删除的表不参与、激活日必须不晚于签约日、
    会所专属表只对本会所生效。返回 None 表示没有任何可用规则表。
    """
    stmt = (
        select(RuleTable)
        .where(
            RuleTable.org_id == contract.org_id,
            RuleTable.deleted_at.is_(None),
            RuleTable.activated_from <= contract.signed_on,
            or_(
                RuleTable.club_id == contract.club_id,
                RuleTable.club_id.is_(None),
            ),
        )
        .order_by(
            RuleTable.club_id.is_(None).asc(),
            RuleTable.activated_from.desc(),
            RuleTable.created_at.desc(),
        )
        .limit(1)
    )
    return session.execute(stmt).scalars().first()


def select_version_on(session: Session, table: RuleTable, day: date) -> RuleVersion | None:
    """在与某规则表内，按某一天选版本（左闭右开）。"""
    stmt = (
        select(RuleVersion)
        .where(
            RuleVersion.rule_table_id == table.id,
            RuleVersion.status.in_(ACTIVE_STATUSES),
            RuleVersion.effective_from <= day,
            or_(RuleVersion.effective_to.is_(None), RuleVersion.effective_to > day),
        )
        .order_by(RuleVersion.effective_from.desc(), RuleVersion.version_no.desc())
        .limit(1)
    )
    return session.execute(stmt).scalars().first()


def versions_covering(session: Session, table: RuleTable, day: date) -> list[RuleVersion]:
    """列出覆盖某一天的全部生效版本。左闭右开下最多一条。"""
    stmt = (
        select(RuleVersion)
        .where(
            RuleVersion.rule_table_id == table.id,
            RuleVersion.status.in_(ACTIVE_STATUSES),
            RuleVersion.effective_from <= day,
            or_(RuleVersion.effective_to.is_(None), RuleVersion.effective_to > day),
        )
        .order_by(RuleVersion.effective_from.desc(), RuleVersion.version_no.desc())
    )
    return list(session.execute(stmt).scalars().all())


def select_version(
    session: Session, contract: Contract, *, table: RuleTable | None = None
) -> RuleVersion:
    """按合同签约日选出生效版本。

    合同上已钉住规则表时就用那一张（历史归属不随后来的表变更而变），
    没有钉住时按签约日现场解析。选版本身只用 signed_on。
    """
    if table is None and contract.rule_table_id is not None:
        table = session.get(RuleTable, contract.rule_table_id)
    table = table if table is not None else resolve_rule_table(session, contract)
    if table is None:
        raise NoEffectiveVersionError(f"合同 {contract.id} 没有可用的规则表")
    version = select_version_on(session, table, contract.signed_on)
    if version is None:
        raise NoEffectiveVersionError(
            f"规则表 {table.name} 在 {contract.signed_on} 没有生效版本"
        )
    return version


def _audit(
    session: Session,
    version: RuleVersion,
    *,
    action: str,
    before: dict,
    after: dict,
    actor: str,
    at: datetime,
) -> None:
    session.add(
        VersionAudit(
            org_id=version.org_id,
            site_id=version.site_id,
            rule_version_id=version.id,
            action=action,
            before_state=before,
            after_state=after,
            actor=actor,
            at=at,
            created_at=at,
            updated_at=at,
        )
    )


def approve_version(
    session: Session,
    version: RuleVersion,
    *,
    clock: Clock,
    actor: str = "ops",
) -> RuleVersion:
    """审批通过。同一规则表同一生效日只允许一个已批准版本。"""
    if version.status != "pending":
        raise VersionStateError(f"版本 {version.version_no} 当前状态 {version.status} 不能审批")

    duplicate = session.execute(
        select(RuleVersion.id).where(
            RuleVersion.rule_table_id == version.rule_table_id,
            RuleVersion.effective_from == version.effective_from,
            RuleVersion.status == "approved",
            RuleVersion.id != version.id,
        )
    ).first()
    if duplicate is not None:
        raise DuplicateEffectiveDateError(
            f"规则表 {version.rule_table_id} 在 {version.effective_from} 已有已批准版本"
        )

    now = clock.now()
    before = {"status": version.status}
    version.status = "approved"
    version.approved_by = actor
    version.approved_at = now
    version.updated_at = now
    _audit(session, version, action="approve", before=before, after={"status": "approved"}, actor=actor, at=now)
    session.flush()
    return version


def reject_version(
    session: Session,
    version: RuleVersion,
    *,
    clock: Clock,
    reason: str,
    actor: str = "ops",
) -> RuleVersion:
    """驳回新版本。只改新版本的状态与原因，旧版本一行都不动。"""
    if version.status != "pending":
        raise VersionStateError(f"版本 {version.version_no} 当前状态 {version.status} 不能驳回")

    now = clock.now()
    before = {"status": version.status}
    version.status = "rejected"
    version.rejection_reason = reason
    version.updated_at = now
    _audit(
        session,
        version,
        action="reject",
        before=before,
        after={"status": "rejected"},
        actor=actor,
        at=now,
    )
    session.flush()
    return version


def publish_effective_versions(session: Session, *, clock: Clock, org_id: uuid.UUID) -> int:
    """定时任务：把当前生效版本写入规则表的发布缓存，并记录一次执行。

    这个缓存只服务于读取加速与运营看板；选版不依赖它，所以任务尚未
    执行的窗口里回款也按签约日选到正确版本。
    """
    now = clock.now()
    today = now.date()
    tables = (
        session.execute(
            select(RuleTable).where(RuleTable.org_id == org_id, RuleTable.deleted_at.is_(None))
        )
        .scalars()
        .all()
    )
    published = 0
    for table in tables:
        version = select_version_on(session, table, today)
        if version is None:
            continue
        table.published_version_id = version.id
        table.updated_at = now
        published += 1
    session.add(
        BatchRun(
            org_id=org_id,
            site_id=tables[0].site_id if tables else uuid.UUID(int=0),
            ran_at=now,
            published_count=published,
            created_at=now,
            updated_at=now,
        )
    )
    session.flush()
    return published


def latest_batch_run(session: Session, *, org_id: uuid.UUID) -> BatchRun | None:
    stmt = (
        select(BatchRun)
        .where(BatchRun.org_id == org_id)
        .order_by(BatchRun.ran_at.desc())
        .limit(1)
    )
    return session.execute(stmt).scalars().first()


def cached_version(session: Session, table: RuleTable) -> RuleVersion | None:
    """只读发布缓存得到的版本，用于反向探针。"""
    if table.published_version_id is None:
        return None
    return session.get(RuleVersion, table.published_version_id)
