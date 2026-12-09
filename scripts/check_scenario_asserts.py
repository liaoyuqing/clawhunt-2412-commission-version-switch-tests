"""扫描七个场景文件的断言，核对「版本号 + 每人金额」两类断言都在。

每个场景文件必须有一条用例、至少两条断言，且源码里同时出现版本断言
与金额断言。少任何一项退出码 1。
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCENARIO_FILES = [
    "tests/integration/test_rule_version_switch.py",
    "tests/integration/test_signed_before_switch.py",
    "tests/integration/test_signed_on_effective_day.py",
    "tests/integration/test_duplicate_effective_date.py",
    "tests/integration/test_rejected_version.py",
    "tests/integration/test_club_scoped_table.py",
    "tests/integration/test_reversal_replay.py",
]

VERSION_PATTERN = re.compile(r"version_no|version_id|versions_covering")
AMOUNT_PATTERN = re.compile(r"split_payment|amount_cents")


def main() -> int:
    failures: list[str] = []
    total_tests = 0
    lines: list[str] = []

    def emit(text: str) -> None:
        print(text)
        lines.append(text)

    emit("场景文件 | 用例 | 断言数 | 版本断言 | 金额断言")
    for rel in SCENARIO_FILES:
        path = ROOT / rel
        if not path.exists():
            failures.append(f"缺文件 {rel}")
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        tests = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        ]
        total_tests += len(tests)
        asserts = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
        version_hits = len(VERSION_PATTERN.findall(source))
        amount_hits = len(AMOUNT_PATTERN.findall(source))
        emit(f"{rel} | {len(tests)} | {len(asserts)} | {version_hits} | {amount_hits}")
        if len(tests) != 1:
            failures.append(f"{rel} 必须有且只有一条用例，实际 {len(tests)}")
        if len(asserts) < 2:
            failures.append(f"{rel} 断言少于两条，实际 {len(asserts)}")
        if version_hits < 1:
            failures.append(f"{rel} 没有版本断言")
        if amount_hits < 1:
            failures.append(f"{rel} 没有每人金额断言")
        for test in tests:
            inner = [node for node in ast.walk(test) if isinstance(node, ast.Assert)]
            if len(inner) < 2:
                failures.append(f"{rel}::{test.name} 断言少于两条，实际 {len(inner)}")

    emit(f"用例总数: {total_tests}")
    if total_tests != 7:
        failures.append(f"用例总数应为 7，实际 {total_tests}")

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
