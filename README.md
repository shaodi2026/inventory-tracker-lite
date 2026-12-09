# inventory-tracker-lite

[![Tests](https://img.shields.io/badge/tests-185%20passing-brightgreen)](tests/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

零依赖的轻量库存跟踪工具：商品与流水 CSV 导入、出入库记账、低库存与交期预警、补货点/EOQ、ABC 分类、库龄与死库存、多仓调拨、盘点差异、SES 需求预测与 JSON 快照，一条命令出库存报表。

## 3 步上手

```bash
# 1. 跑示例（内置样本数据，零配置）
PYTHONPATH=src python3 examples/demo.py

# 2. 对自己的商品与流水 CSV 出补货计划
PYTHONPATH=src python3 -m inventory_tracker reorder products.csv --movements movements.csv --lead-time 7 --service-level 0.95

# 3. 出完整库存报表并存快照
PYTHONPATH=src python3 -m inventory_tracker report products.csv --movements movements.csv --out report.md
PYTHONPATH=src python3 -m inventory_tracker snapshot products.csv --movements movements.csv --out snap.json
```

商品 CSV 表头：`sku,name,safety_stock,initial_stock,unit_cost,category`；流水 CSV 表头：`sku,type,quantity,day,note`（type 为 in/out/adjust）。坏行逐行报告行号与原因，好行照常导入。

## 功能表

| 功能 | 说明 | 版本 |
| --- | --- | --- |
| 商品导入与 SKU 校验 | 3-32 位 SKU 规则、重复与坏行逐行报错 | v1 |
| 出入库记账 | 入库/出库/调整三类流水，默认禁止负库存，可切异常标记模式 | v1 |
| 低库存预警 | 按安全库存分四级（正常/预警/严重/缺货） | v1 |
| 周转与滞销分析 | 周转天数、日均销量、距上次出库、滞销判定 | v1 |
| 补货建议报表 | 日均销量 × 周期 + 安全库存口径，Markdown/CSV 输出 | v1 |
| 补货点与 EOQ | 安全库存（服务水平求 z）、ROP、经济订货批量、年总成本 | v2 新增 |
| ABC 分类 | 按年使用金额分级，切分点可配，附盘点周期建议 | v2 新增 |
| 库龄与死库存 | 0-30/31-60/61-90/90+ 分桶，死库存按占用金额排序 | v2 新增 |
| 交期预警 | 按覆盖天数 vs 交期分级，附交期需求缺口 | v2 新增 |
| 多仓调拨 | (仓库, SKU) 余额矩阵，调拨严格守恒，源仓建议 | v2 新增 |
| 盘点差异 | 账面 vs 实盘、损耗金额、准确率，差异可转调整流水 | v2 新增 |
| SES 需求预测 | 指数平滑，alpha 由回测 MAE 选优，附朴素基线 | v2 新增 |
| 快照与差异 | JSON 快照归档，diff 给出 SKU 增减与价值变化 | v2 新增 |
| CLI | import-check/alerts/reorder/abc/aging/forecast/snapshot/diff/cycle-count/report 十个子命令 | v2 新增 |

## 示例输出

运行 `PYTHONPATH=src python3 examples/demo.py` 的逐字输出：

```text
导入商品: 4 个，失败行: 1
  第 6 行失败: SKU 不合法: 'bad sku!'（须为 3-32 位，首字符为字母或数字，其余可为字母、数字、下划线或连字符）
流水记账: 7 笔
  SKU-001 余额: 60
  SKU-002 余额: 5
  SKU-003 余额: 35
  SKU-004 余额: 1

# 库存报表（截至 2026-01-30）

## 低库存预警

| SKU | 商品 | 余额 | 安全库存 | 等级 | 缺口 |
| --- | --- | ---: | ---: | --- | ---: |
| SKU-002 | 机械键盘 | 5 | 10 | critical | 5 |
| SKU-004 | 数据线 | 1 | 15 | critical | 14 |

## 周转与滞销分析

| SKU | 商品 | 余额 | 出库总量 | 日均销量 | 周转天数 | 距上次出库(天) | 滞销 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| SKU-003 | 手机支架 | 35 | 0 | 0.00 | inf | 60 | 是 |
| SKU-001 | 无线鼠标 | 60 | 60 | 2.00 | 40.0 | 10 | 否 |
| SKU-002 | 机械键盘 | 5 | 45 | 1.50 | 18.3 | 15 | 否 |
| SKU-004 | 数据线 | 1 | 28 | 0.93 | 16.6 | 2 | 否 |

## 补货建议

| SKU | 商品 | 余额 | 安全库存 | 日均销量 | 补货周期(天) | 建议补货量 | 预估成本 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| SKU-004 | 数据线 | 1 | 15 | 0.93 | 14 | 28 | 277.20 |
| SKU-002 | 机械键盘 | 5 | 10 | 1.50 | 14 | 26 | 5174.00 |

补货建议 CSV:
sku,name,balance,safety_stock,daily_sales,cycle_days,suggested_qty,estimated_cost
SKU-004,数据线,1,15,0.9333,14,28,277.20
SKU-002,机械键盘,5,10,1.5000,14,26,5174.00

=== v2: 补货点与 EOQ ===
SKU-004 余额=1 ROP=28.41 EOQ=117.32 安全库存=21.87 需补货=True 建议量=118
SKU-002 余额=5 ROP=45.65 EOQ=33.17 安全库存=35.15 需补货=True 建议量=34
SKU-001 余额=60 ROP=46.57 EOQ=76.5 安全库存=32.57 需补货=False 建议量=0
SKU-003 余额=35 ROP=0.0 EOQ=0.0 安全库存=0.0 需补货=False 建议量=0

=== v2: ABC 分类 ===
SKU-002 A 类 年金额=108952.5 累计占比=73.24%
SKU-001 A 类 年金额=36427.0 累计占比=97.73%
SKU-004 C 类 年金额=3372.6 累计占比=100.00%
SKU-003 C 类 年金额=0.0 累计占比=100.00%

=== v2: 交期预警 ===
SKU-004 余额=1 覆盖天数=1.07 等级=critical 缺口=28
SKU-002 余额=5 覆盖天数=3.33 等级=critical 缺口=41

=== v2: 库龄与死库存 ===
SKU-001 余额=60 库龄=5天 分桶=0-30 占用=2994.0 死库存=False
SKU-002 余额=5 库龄=15天 分桶=0-30 占用=995.0 死库存=False
SKU-003 余额=35 库龄=60天 分桶=31-60 占用=696.5 死库存=False
SKU-004 余额=1 库龄=1天 分桶=0-30 占用=9.9 死库存=False

=== v2: SES 需求预测 ===
SKU-004 alpha=0.1 日预测=2.268 14天总量=31.75 回测MAE=1.149
SKU-001 alpha=0.1 日预测=1.4108 14天总量=19.75 回测MAE=3.5713
SKU-002 alpha=0.1 日预测=0.9265 14天总量=12.97 回测MAE=2.784
SKU-003 alpha=0.1 日预测=0.0 14天总量=0.0 回测MAE=0.0

=== v2: 多仓调拨（守恒） ===
SKU-001 WH-A=75 WH-B=25 总量 100 -> 100

=== v2: 盘点差异 ===
SKU-001 账面=60 实盘=58 差异=-2 状态=shortage
SKU-002 账面=5 实盘=5 差异=0 状态=match
SKU-003 账面=35 实盘=None 差异=None 状态=missing
SKU-004 账面=1 实盘=1 差异=0 状态=match
准确率=0.6666666666666666 损耗金额=99.8

=== v2: 快照差异 ===
SKU-002: 5 -> 45 (+40)
总量变化=+40 价值变化=+7960.00
```

## 性能基准（本机实测 2026-12-10）

200 个 SKU、10,000 笔合成流水（365 天窗口），复跑：`PYTHONPATH=src python3 benchmarks/bench.py`

| 阶段 | 耗时 |
| --- | ---: |
| 流水记账 ledger | 0.004s |
| 预警 + 周转 + 报表 core | 0.162s |
| 补货计划 + 交期预警 reorder | 0.231s |
| ABC + 库龄 classify | 0.162s |
| 预测 + 快照 forecast/snapshot | 0.525s |
| 合计 total | 1.084s（9,229 笔/秒） |

## 测试

185 个 unittest 测试全部通过（含 v1 原有 38 个），其中随机对照覆盖调拨守恒、ABC 暴力排名、EOQ 闭式解、快照差异集合运算与 SES 选参（固定种子）。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

CI workflow 内容存 `ci/tests.yml`（Python 3.11/3.12 跑测试 + demo + 基准）。

## FAQ

**Q1：导入有坏行怎么办？**
坏行不中断导入：商品与流水导入都逐行收集行号与原因，好行照常入库；`import-check` 子命令可先单独校验两个 CSV。

**Q2：负库存会怎样？**
默认禁止：导致负库存的流水抛 NegativeStockError 且不记账；`allow_negative=True` 时允许记账但每笔负库存记入异常清单，多仓调拨同口径。

**Q3：补货点和旧版补货建议有什么区别？**
旧版按「日均销量 × 补货周期 + 安全库存」给量；v2 补货计划按需求波动算安全库存（z × σ × √交期）、给出 ROP 与成本最优的 EOQ，并标明每个 SKU 是否已跌破补货点。

**Q4：ABC 分级口径是什么？**
按年使用金额（年化出库量 × 单价）降序，以本商品之前的累计占比判定档位（跨界商品计入上一档），默认 A/B 切分 80%/95%，可配置；零金额商品归 C。

**Q5：死库存怎么判定？**
余额 > 0、库龄（距最近流水天数）≥ 90 天（可配）且窗口内零出库；清单按占用金额（余额 × 单价）降序，直接回答压了多少钱。

**Q6：预测的 alpha 怎么选？**
在 0.1-0.9 网格上做一步回测，取 MAE 最小者，并输出每个候选的回测误差可复核；与朴素基线（上一期值）的对照可判断 SES 是否值得用。

**Q7：快照能做什么？**
把某一时刻的余额与商品档案存为 JSON，之后用 diff 对比任意两份快照，得到 SKU 增减、余额变化与总价值变化，适合月末归档与审计留痕。

**Q8：需要安装依赖吗？**
不需要。纯 Python 3.11+ 标准库，`PYTHONPATH=src` 直接运行；也可用 pip 安装本仓库。

## 同类差异说明

与电子表格库存表相比：记账规则、负库存策略、补货公式与分级口径全部代码化并有随机对照测试锁定，多仓调拨守恒由测试保证。与重型 ERP/WMS 相比：零部署、CSV 进出、单机可跑，适合中小库存的日常补货、盘点与月末快照；代价是没有条码硬件、多用户并发与权限体系，需要时可把 CSV/JSON 输出接入现有系统。

## 许可证

MIT
