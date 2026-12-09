"""提成规则版本的最小数据模型。

只覆盖本工单的测试范围：规则表、规则版本、合同、回款、提成明细、
版本审计与定时任务执行记录。完整模型与写接口属后续工单
S6-COMM 提成试算与规则表配置，接入点见 README 的「对接点」一节。

统一约定：金额一律以「分」存整数；业务表含 org_id、site_id、
created_at、created_by、updated_at、deleted_at（软删除）。
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PgUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class AuditColumns:
    """业务表统一列。"""

    org_id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuleTable(Base, AuditColumns):
    """规则表。scope=general 为通用表，scope=club 为会所专属表。"""

    __tablename__ = "rule_table"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    club_id: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True))
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    activated_from: Mapped[date] = mapped_column(Date, nullable=False)
    published_version_id: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True))

    __table_args__ = (
        CheckConstraint("scope in ('general', 'club')", name="ck_rule_table_scope"),
        CheckConstraint("(scope = 'general') = (club_id is null)", name="ck_rule_table_club_pair"),
    )


class RuleVersion(Base, AuditColumns):
    """规则版本。生效区间为左闭右开：effective_from <= 签约日 < effective_to。"""

    __tablename__ = "rule_version"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rule_table_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("rule_table.id"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    advisor_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    manager_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    closer_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (
        UniqueConstraint("rule_table_id", "version_no", name="uq_rule_version_no"),
        CheckConstraint(
            "status in ('pending', 'approved', 'rejected', 'superseded')",
            name="ck_rule_version_status",
        ),
        CheckConstraint(
            "advisor_bp >= 0 and manager_bp >= 0 and closer_bp >= 0",
            name="ck_rule_version_bp_nonneg",
        ),
        CheckConstraint(
            "effective_to is null or effective_to > effective_from",
            name="ck_rule_version_range",
        ),
        Index(
            "uq_rule_version_approved_effective_date",
            "rule_table_id",
            "effective_from",
            unique=True,
            postgresql_where=text("status = 'approved'"),
        ),
    )


class Contract(Base, AuditColumns):
    """合同。签约时把当时生效的规则表钉在 rule_table_id 上，
    此后新增或软删除规则表都不改写既有合同的历史归属。"""

    __tablename__ = "contract"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    club_id: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True))
    rule_table_id: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True))
    signed_on: Mapped[date] = mapped_column(Date, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="signed")

    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_contract_amount_positive"),
        CheckConstraint("status in ('signed', 'void')", name="ck_contract_status"),
    )


class Payment(Base, AuditColumns):
    """回款事件。event_id 在同一 org 内唯一，重放不会新增行。"""

    __tablename__ = "payment"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contract_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("contract.id"), nullable=False
    )
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted")
    version_id: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True))

    __table_args__ = (
        UniqueConstraint("org_id", "event_id", name="uq_payment_event"),
        CheckConstraint("amount_cents > 0", name="ck_payment_amount_positive"),
        CheckConstraint("status in ('posted', 'reversed')", name="ck_payment_status"),
    )


class CommissionAccrual(Base, AuditColumns):
    """提成明细，一个回款按角色各一行。撤销不写负数金额，只改状态。"""

    __tablename__ = "commission_accrual"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    payment_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("payment.id"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    person_role: Mapped[str] = mapped_column(String(16), nullable=False)
    person_id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted")

    __table_args__ = (
        UniqueConstraint("payment_id", "person_role", name="uq_accrual_payment_role"),
        CheckConstraint("amount_cents >= 0", name="ck_accrual_amount_nonneg"),
        CheckConstraint("person_role in ('advisor', 'manager', 'closer')", name="ck_accrual_role"),
        CheckConstraint("status in ('posted', 'reversed')", name="ck_accrual_status"),
    )


class VersionAudit(Base, AuditColumns):
    """版本状态变更审计。before 与 after 只记状态字段。"""

    __tablename__ = "version_audit"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rule_version_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("rule_version.id"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    before_state: Mapped[dict] = mapped_column(JSONB, nullable=False)
    after_state: Mapped[dict] = mapped_column(JSONB, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BatchRun(Base, AuditColumns):
    """定时任务执行记录，最新一行就是 last_run_at 的来源。"""

    __tablename__ = "batch_run"

    id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_count: Mapped[int] = mapped_column(Integer, nullable=False)
