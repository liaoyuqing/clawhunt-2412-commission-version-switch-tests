"""解析 README 的七行场景表，与测试用的期望值逐格比对。

期望金额由 tests/oracle/expected_amounts.py 现算，README 表格手抄错一个
数字就退出码 1。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.oracle.expected_amounts import ROLES, split_payment  # noqa: E402
from tests.oracle.scenario_cases import AMOUNT_CENTS, SCENARIOS  # noqa: E402

VERSION_TOKEN = re.compile(r"\bcv\d+\b|\bv\d+\b")
AMOUNT_TRIPLE = re.compile(r"(\d+) / (\d+) / (\d+)")


def parse_rows(text: str) -> dict[int, list[str]]:
    rows: dict[int, list[str]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not cells or not cells[0].isdigit():
            continue
        rows[int(cells[0])] = cells
    return rows


def main() -> int:
    readme = ROOT / "README.md"
    if not readme.exists():
        print("FAIL 缺 README.md")
        return 1
    rows = parse_rows(readme.read_text(encoding="utf-8"))
    failures: list[str] = []
    lines: list[str] = []

    def emit(text: str) -> None:
        print(text)
        lines.append(text)

    emit("场景 | 期望版本 | 表内版本 | 期望金额 | 表内金额")
    for scenario in SCENARIOS:
        no = scenario["no"]
        row = rows.get(no)
        if row is None:
            failures.append(f"README 缺场景 {no} 的行")
            continue
        version_cell = row[2]
        amount_cell = row[3]
        tokens = VERSION_TOKEN.findall(version_cell)
        triples = [" / ".join(item) for item in AMOUNT_TRIPLE.findall(amount_cell)]
        expected_versions = scenario["version_tokens"]
        expected_amounts = [
            " / ".join(str(split_payment(AMOUNT_CENTS, rates)[role]) for role in ROLES)
            for rates in scenario["rate_sets"]
        ]
        emit(f"{no} | {expected_versions} | {tokens} | {expected_amounts} | {triples}")
        if tokens != expected_versions:
            failures.append(f"场景 {no} 期望版本应为 {expected_versions}，表内 {tokens}")
        if triples != expected_amounts:
            failures.append(f"场景 {no} 期望金额应为 {expected_amounts}，表内 {triples}")

    if len(rows) != len(SCENARIOS):
        failures.append(f"场景表应恰有 {len(SCENARIOS)} 行，实际 {len(rows)} 行")

    if failures:
        emit("FAIL")
        for item in failures:
            emit("  " + item)
        code = 1
    else:
        emit("PASS")
        code = 0

    if "--out" in sys.argv:
        target = Path(sys.argv[sys.argv.index("--out") + 1])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
