"""冻结时钟。

选版只用合同签约日，与当前时刻无关；clock.now 只用于回款时刻、
审批时刻、定时任务执行时刻这类真实时间点。集成测试把时钟冻结在
指定时刻，于是“定时任务是否已经跑过”成为可控状态。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


class Clock:
    """时钟接口：测试注入 FrozenClock，生产用 SystemClock。"""

    def now(self) -> datetime:
        raise NotImplementedError


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FrozenClock(Clock):
    """可手动拨动的冻结时钟。"""

    def __init__(self, now: datetime) -> None:
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        self._now = now

    def now(self) -> datetime:
        return self._now

    def set(self, now: datetime) -> datetime:
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        self._now = now
        return self._now

    def advance(self, *, seconds: int = 0, minutes: int = 0, hours: int = 0, days: int = 0) -> datetime:
        self._now = self._now + timedelta(seconds=seconds, minutes=minutes, hours=hours, days=days)
        return self._now
