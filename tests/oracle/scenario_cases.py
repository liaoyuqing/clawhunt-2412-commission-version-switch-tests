"""七个场景的机器可读定义。

README 的场景表由 scripts/check_readme_table.py 解析后与这里的期望值
逐格比对；期望金额一律由 tests/oracle/expected_amounts.py 现算。
"""

from __future__ import annotations

from tests.oracle.expected_amounts import AMOUNT_CENTS, RATES, split_payment

SCENARIOS = [
    {
        "no": 1,
        "title": "生效日 00:02 回款，定时任务未跑",
        "input": "通用表；签约 2026-06-01；回款 2026-06-01 00:02（定时任务未执行）",
        "version_tokens": ["v2"],
        "rate_sets": [RATES["v2"]],
    },
    {
        "no": 2,
        "title": "旧版签约、新版生效后回款",
        "input": "通用表；签约 2026-03-15；回款 2026-06-10（定时任务已执行）",
        "version_tokens": ["v1"],
        "rate_sets": [RATES["v1"]],
    },
    {
        "no": 3,
        "title": "签约日恰为新版生效日",
        "input": "通用表；签约 2026-06-01（成对 2026-05-31）",
        "version_tokens": ["v2", "v1"],
        "rate_sets": [RATES["v2"], RATES["v1"]],
    },
    {
        "no": 4,
        "title": "同表同生效日第二个审批被拒",
        "input": "通用表；同日再建 v3 并审批；再按该日签约回款",
        "version_tokens": ["v2"],
        "rate_sets": [RATES["v2"]],
    },
    {
        "no": 5,
        "title": "新版被驳回、旧版续用",
        "input": "通用表；v3 于 2026-09-01 生效前被驳回；签约 2026-09-05 回款",
        "version_tokens": ["v2"],
        "rate_sets": [RATES["v2"]],
    },
    {
        "no": 6,
        "title": "会所专属规则表的作用域",
        "input": "通用表 + 会所专属表（2026-07-01 激活）；签约 2026-07-05 与 2026-06-20",
        "version_tokens": ["cv1", "v2"],
        "rate_sets": [RATES["cv1"], RATES["v2"]],
    },
    {
        "no": 7,
        "title": "跨切换日撤销与重放",
        "input": "通用表；签约 2026-05-10；回款 2026-05-31；06-02 撤销、06-03 重放",
        "version_tokens": ["v1"],
        "rate_sets": [RATES["v1"]],
    },
]


def expected_rows(scenario: dict) -> list[str]:
    return [split_payment(AMOUNT_CENTS, rates) for rates in scenario["rate_sets"]]
