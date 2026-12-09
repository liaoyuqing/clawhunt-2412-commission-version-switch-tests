"""冻结时钟、测试库会话与夹具工厂。

隔离策略：整库只建一个专用 schema，七个场景各自一个外层事务，用例结束
回滚，场景之间没有数据依赖。测试库连接串由环境变量提供，库名必须含
_test，防止误连开发库。
"""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from commission.clock import FrozenClock
from commission.contracts import sign_contract
from commission.models import Base, RuleTable, RuleVersion
from commission.versioning import publish_effective_versions
from tests.oracle.expected_amounts import AMOUNT_CENTS

SCHEMA = "comm2412_test"
ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
CLUB_A = uuid.UUID("33333333-3333-4333-8333-333333333331")
CLUB_B = uuid.UUID("33333333-3333-4333-8333-333333333332")

DEFAULT_NOW = datetime(2026, 6, 10, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("COMM_TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.fail("需要环境变量 COMM_TEST_DATABASE_URL（测试库连接串，库名含 _test）")
    if "_test" not in url:
        pytest.fail("拒绝连非测试库：COMM_TEST_DATABASE_URL 的库名必须含 _test")

    eng = create_engine(
        url,
        poolclass=NullPool,
        connect_args={"options": f"-c search_path={SCHEMA},public"},
    )
    with eng.connect() as conn:
        auto = conn.execution_options(isolation_level="AUTOCOMMIT")
        auto.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        auto.execute(text(f"CREATE SCHEMA {SCHEMA}"))
        Base.metadata.create_all(auto)
    try:
        yield eng
    finally:
        with eng.connect() as conn:
            auto = conn.execution_options(isolation_level="AUTOCOMMIT")
            auto.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        eng.dispose()


@pytest.fixture()
def db(engine):
    with engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            yield session
        finally:
            session.close()
            if outer.is_active:
                outer.rollback()


@pytest.fixture()
def clock():
    return FrozenClock(DEFAULT_NOW)


class Factory:
    """夹具工厂：规则表、版本、合同与定时任务执行。"""

    org_id = ORG_ID
    site_id = SITE_ID
    club_a = CLUB_A
    club_b = CLUB_B

    def __init__(self, session: Session, clock: FrozenClock) -> None:
        self.session = session
        self.clock = clock

    def general_table(
        self, *, activated_from: date = date(2026, 1, 1), name: str = "通用提成规则表"
    ) -> RuleTable:
        table = RuleTable(
            org_id=ORG_ID,
            site_id=SITE_ID,
            club_id=None,
            scope="general",
            name=name,
            activated_from=activated_from,
            created_at=self.clock.now(),
            updated_at=self.clock.now(),
        )
        self.session.add(table)
        self.session.flush()
        return table

    def club_table(
        self,
        *,
        club_id: uuid.UUID = CLUB_A,
        activated_from: date = date(2026, 7, 1),
        name: str = "会所专属提成规则表",
    ) -> RuleTable:
        table = RuleTable(
            org_id=ORG_ID,
            site_id=SITE_ID,
            club_id=club_id,
            scope="club",
            name=name,
            activated_from=activated_from,
            created_at=self.clock.now(),
            updated_at=self.clock.now(),
        )
        self.session.add(table)
        self.session.flush()
        return table

    def version(
        self,
        table: RuleTable,
        *,
        version_no: int,
        effective_from: date,
        effective_to: date | None = None,
        rates: tuple[int, int, int] = (300, 150, 550),
        status: str = "approved",
    ) -> RuleVersion:
        now = self.clock.now()
        version = RuleVersion(
            org_id=ORG_ID,
            site_id=SITE_ID,
            rule_table_id=table.id,
            version_no=version_no,
            status=status,
            effective_from=effective_from,
            effective_to=effective_to,
            advisor_bp=rates[0],
            manager_bp=rates[1],
            closer_bp=rates[2],
            approved_by="ops" if status == "approved" else None,
            approved_at=now if status == "approved" else None,
            created_at=now,
            updated_at=now,
        )
        self.session.add(version)
        self.session.flush()
        return version

    def contract(
        self,
        *,
        signed_on: date,
        club_id: uuid.UUID | None = None,
        amount_cents: int = AMOUNT_CENTS,
    ):
        return sign_contract(
            self.session,
            org_id=ORG_ID,
            site_id=SITE_ID,
            signed_on=signed_on,
            amount_cents=amount_cents,
            clock=self.clock,
            club_id=club_id,
        )

    def publish_at(self, when: datetime) -> int:
        saved = self.clock.now()
        self.clock.set(when)
        try:
            return publish_effective_versions(self.session, clock=self.clock, org_id=ORG_ID)
        finally:
            self.clock.set(saved)


@pytest.fixture()
def factory(db, clock):
    return Factory(db, clock)
