"""期望金额的独立实现。

刻意不引用 commission 包里的任何代码：只用 fractions.Fraction 与
math.floor 重算一遍，测试拿它的结果去核对被测引擎，避免“实现自己
算自己”的假绿。
"""

from __future__ import annotations

from fractions import Fraction
from math import floor

AMOUNT_CENTS = 1_234_567

RATES = {
    "v1": (300, 150, 550),
    "v2": (350, 200, 500),
    "cv1": (400, 250, 450),
}

ROLES = ("advisor", "manager", "closer")


def split_payment(amount_cents: int, rates_bp: tuple[int, int, int]) -> dict[str, int]:
    """按三角色费率拆分一笔回款，返回分。尾差归成交人。"""
    advisor_bp, manager_bp, closer_bp = rates_bp
    total_bp = advisor_bp + manager_bp + closer_bp
    total = floor(Fraction(amount_cents * total_bp, 10000))
    advisor = floor(Fraction(amount_cents * advisor_bp, 10000))
    manager = floor(Fraction(amount_cents * manager_bp, 10000))
    closer = total - advisor - manager
    return {"advisor": advisor, "manager": manager, "closer": closer}


def format_amounts(amounts: dict[str, int]) -> str:
    return " / ".join(str(amounts[role]) for role in ROLES)


def total_of(amounts: dict[str, int]) -> int:
    return sum(amounts[role] for role in ROLES)
