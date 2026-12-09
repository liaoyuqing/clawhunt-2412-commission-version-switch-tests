# 提成规则版本切换与生效日边界集成测试

本仓库是会员空间平台「提成规则表」模块的集成测试交付：一套最小可测的规则版本引擎
（规则表、版本表、选版函数、按版本算每人金额）加七个场景的集成测试。测试连真实
PostgreSQL 16（用到部分唯一索引与 gen_random_uuid），时钟由 FrozenClock 注入，
场景之间各自一个事务并在结束时回滚。

金额一律以「分」存整数；测试数据全部虚构（空间 A（虚构）、会所 A（虚构）等），
不含任何真实个人信息或企业信息。

## 一、目录结构

```
commission/                 被测引擎（本单提供的最小实现）
  models.py                 规则表、规则版本、合同、回款、提成明细、审计、任务记录
  versioning.py             选表、选版、审批、驳回、定时任务发布
  accrual.py                按版本拆分每人金额、回款入账、撤销、重放
  contracts.py              签约时把规则表钉在合同上
  clock.py                  FrozenClock / SystemClock
  errors.py                 领域错误码
tests/
  conftest.py               冻结时钟、测试库会话、夹具工厂
  support.py                断言用的小工具
  oracle/expected_amounts.py  用 Fraction 独立算一遍期望金额
  oracle/scenario_cases.py    七个场景的机器可读定义
  integration/              七个场景各一个文件
scripts/                    三个自检与出图脚本
docs/pytest-output.txt      真实 pytest 输出
docs/pytest-output.png      由上面这份输出渲染的截图
docs/checks/                自检日志、变异测试日志、验收状态表
```

## 二、依赖与环境

运行时：Python 3.11+，PostgreSQL 16。Python 依赖见 `requirements.txt`：
SQLAlchemy 2、psycopg 3、pytest 8、Pillow（仅用于把测试输出渲染成截图）。

数据库连接串只从环境变量读，不写进任何文件：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| COMM_TEST_DATABASE_URL | 是 | SQLAlchemy 连接串，驱动前缀为 postgresql+psycopg，库名必须含 _test |

连接串示例的写法是「驱动前缀 + 用户名 + 口令 + 主机 + 端口 + 库名」，口令部分
按 URL 编码转义（例如 # 要写成 %23）。口令只在运行时环境变量里出现，仓库、
脚本、日志、截图都不保存。测试启动时会断言连接串含 _test，防止误连开发库。

安装：

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Windows 下虚拟环境入口是 .venv\Scripts\python.exe 与 .venv\Scripts\pip.exe。

## 三、运行与预期输出

```bash
python -m pytest -q
```

预期输出：

```
.......                                                                  [100%]
7 passed
```

逐条看用例名与耗时：

```bash
python -m pytest -v --no-header
```

两个自检脚本（都从仓库根目录跑）：

```bash
python scripts/check_scenario_asserts.py   # 每个场景一条用例、至少两条断言、含版本与金额两类断言
python scripts/check_readme_table.py       # 本文场景表逐格与期望值比对
```

预期都以 PASS 结束、退出码 0。截图可用 `python scripts/make_screenshot.py` 重新生成。

## 四、七个场景表

输入列只写决定性输入；回款金额统一为 1234567 分；金额列的顺序是顾问 / 主管 / 成交人（分）。

| 场景 | 输入 | 期望版本 | 期望金额 |
| --- | --- | --- | --- |
| 1 | 通用表；签约 2026-06-01；回款 2026-06-01 00:02（定时任务未执行） | v2 | 43209 / 24691 / 61729 |
| 2 | 通用表；签约 2026-03-15；回款 2026-06-10（定时任务已执行） | v1 | 37037 / 18518 / 67901 |
| 3 | 通用表；签约 2026-06-01（成对 2026-05-31） | v2（2026-06-01）v1（2026-05-31） | 43209 / 24691 / 61729；37037 / 18518 / 67901 |
| 4 | 通用表；同日再建 v3 并审批被拒；再按该日签约回款 | v2 | 43209 / 24691 / 61729 |
| 5 | 通用表；v3 于 2026-09-01 生效前被驳回；签约 2026-09-05 回款 | v2 | 43209 / 24691 / 61729 |
| 6 | 通用表加会所专属表（2026-07-01 激活）；签约 2026-07-05 与 2026-06-20 | cv1（2026-07-05）v2（2026-06-20） | 49382 / 30864 / 55556；43209 / 24691 / 61729 |
| 7 | 通用表；签约 2026-05-10；回款 2026-05-31；06-02 撤销、06-03 重放 | v1（撤销前后与重放后一致） | 37037 / 18518 / 67901 |

费率（基点）：v1 为顾问 300、主管 150、成交人 550；v2 为 350 / 200 / 500；
cv1 为 400 / 250 / 450。金额分配：应发总额取整后再按角色拆分，尾差归成交人，
所以三人之和恰好等于应发总额。

## 五、逐个场景的断言

1. 生效日 00:02 回款（test_rule_version_switch.py）。前一日的定时任务把发布缓存留在
   v1；00:02 到达的回款按签约日选到 v2，断言版本号为 2 且三人金额等于 v2 的期望值；
   断言此时 last_run_at 仍是前一日（任务确实没跑）；00:10 跑完任务后重算，逐字段与
   00:02 的结果相同；反向探针断言只读缓存会停在 v1 且金额不同。
2. 旧版签约、新版生效后回款（test_signed_before_switch.py）。断言版本号为 1、金额为
   v1 期望值；对照组按回款日选版会命中 v2 且金额不同。
3. 签约日等于新版生效日（test_signed_on_effective_day.py）。断言命中 v2、前一天签约
   命中 v1；断言旧版右端等于新版左端、该日被引擎查出的覆盖版本恰好一条（左闭右开）。
4. 同表同生效日第二个审批（test_duplicate_effective_date.py）。断言应用层抛
   DUPLICATE_EFFECTIVE_DATE 且建议状态码 409；绕过应用层直接插入得到 23505 与约束名
   uq_rule_version_approved_effective_date；被拒后 v2 仍 approved；该日回款版本为 v2、
   金额为 v2 期望值。
5. 新版被驳回（test_rejected_version.py）。断言 v3 变 rejected、审计只有一条且前后只含
   status 字段；v2 仍 approved、effective_to 保持为空；2026-09-05 签约的合同选到 v2 并
   给出 v2 金额。
6. 会所专属表（test_club_scoped_table.py）。断言 2026-07-05 签约的会所 A 合同钉住专属表
   并命中 cv1、金额为 cv1 期望值；2026-06-20 签约的仍钉住通用表命中 v2；会所 B 没有专属
   表时落回通用表；会所 B 的专属表存在但未覆盖该日时抛 NO_EFFECTIVE_VERSION 且不回退
   通用表；软删除专属表后重算既有合同，明细逐字段不变。
7. 撤销与重放（test_reversal_replay.py）。断言首算命中 v1 与 v1 金额；撤销后无生效明细、
   金额最小值不为负、生效合计为 0；重放同一 event_id 只落一条回款、三行明细与撤销前
   快照逐字段相同、版本仍为 v1。

## 六、对接点（哪些是本单的桩，哪些等后续工单）

本单不依赖其他工单，引擎是最小可测实现，接入点如下：

| 位置 | 本单提供 | 后续工单接入 |
| --- | --- | --- |
| commission/versioning.py 的 approve_version 与 reject_version | 应用层查重、状态机、审计写入 | S6-COMM 审批接口把它映射成 HTTP 409 加 DUPLICATE_EFFECTIVE_DATE 与 422 |
| commission/versioning.py 的 resolve_rule_table 与 select_version | 选表与选版的 SQL 条件、左闭右开区间 | 规则表配置界面与试算接口复用同一函数，不要另写一套选版 |
| commission/versioning.py 的 publish_effective_versions | 发布缓存与任务执行记录 | 调度器（Celery 或 APScheduler）调用，时钟来自容器 |
| commission/accrual.py 的 ingest_payment | event_id 幂等的入账入口 | 回款事件消费者调用，重放走同一入口 |
| commission/accrual.py 的 split_amount | 三角色费率拆分与尾差归属 | 若正式口径不同，改这里并同步 tests/oracle/expected_amounts.py |
| commission/contracts.py 的 sign_contract | 签约时钉住规则表 | 合同签约服务调用，避免历史合同被后来的表变更改写 |
| tests/conftest.py 的 Factory | 夹具工厂与冻结时钟 | 后续集成测试可直接复用 |

## 七、证据文件

| 文件 | 内容 |
| --- | --- |
| docs/pytest-output.txt | pytest 全量真实输出（七条用例逐条 PASSED） |
| docs/pytest-output.png | 由上述输出渲染的截图 |
| docs/checks/scenario-asserts.log | 逐文件断言统计，PASS |
| docs/checks/readme-table.log | 场景表逐格比对，PASS |
| docs/checks/mutation.log | 五次变异全部变红，证明用例能抓错 |
| docs/checks/ac-states.log | 三条验收标准的状态与实测值 |

## 八、已知限制

- 只覆盖选表、选版、算钱、撤销与重放；审批接口的鉴权、并发压测、规则表编辑界面不在本单范围。
- 定时任务以同步函数代表，没有起真实调度器；任务失败重试与告警不在本单范围。
- 尾差归成交人是本单约定的口径；正式口径若改为按比例舍入，需要同时改引擎与 oracle。
- 规则表软删除后历史合同仍按签约时钉住的 rule_table_id 选版；跨会所迁移合同不在本单范围。
- 七个场景共用同一个测试库 schema，用例结束后回滚；不覆盖多租户并发写入。
