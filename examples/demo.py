"""inventory-tracker-lite 示例：导入、记账、预警、周转、补货一气呵成。

运行方式（仓库根目录）：
    PYTHONPATH=src python3 examples/demo.py
"""

from datetime import date

from inventory_tracker import (
    InventoryLedger,
    Movement,
    MovementType,
    MultiWarehouse,
    Transfer,
    analyze_aging,
    analyze_turnover,
    classify_abc,
    diff_snapshots,
    forecast_all,
    generate_reorder_suggestions,
    import_products_csv_text,
    leadtime_alerts,
    low_stock_alerts,
    plan_reorder,
    render_csv_report,
    render_markdown_report,
    run_cycle_count,
    take_snapshot,
)

PRODUCTS_CSV = """sku,name,safety_stock,initial_stock,unit_cost,category
SKU-001,无线鼠标,20,100,49.90,外设
SKU-002,机械键盘,10,50,199.00,外设
SKU-003,手机支架,5,40,19.90,配件
SKU-004,数据线,15,30,9.90,配件
bad sku!,坏行商品,5,5,1.00,配件
"""

END_DATE = date(2026, 1, 30)


def main() -> None:
    result = import_products_csv_text(PRODUCTS_CSV)
    print(f"导入商品: {len(result.products)} 个，失败行: {len(result.errors)}")
    for err in result.errors:
        print(f"  第 {err.line_number} 行失败: {err.reason}")

    ledger = InventoryLedger(result.products)
    ledger.apply_many(
        [
            Movement("SKU-001", MovementType.OUT, 30, date(2026, 1, 10), "订单出库"),
            Movement("SKU-001", MovementType.OUT, 30, date(2026, 1, 20), "订单出库"),
            Movement("SKU-001", MovementType.IN, 20, date(2026, 1, 25), "补货入库"),
            Movement("SKU-002", MovementType.OUT, 45, date(2026, 1, 15), "订单出库"),
            Movement("SKU-003", MovementType.OUT, 5, date(2025, 12, 1), "订单出库"),
            Movement("SKU-004", MovementType.OUT, 28, date(2026, 1, 28), "订单出库"),
            Movement("SKU-004", MovementType.ADJUST, -1, date(2026, 1, 29), "盘点损耗"),
        ]
    )
    print(f"流水记账: {len(ledger.movements())} 笔")
    for sku in sorted(ledger.balances()):
        print(f"  {sku} 余额: {ledger.balance(sku)}")

    alerts = low_stock_alerts(result.products, ledger.balances())
    turnover = analyze_turnover(result.products, ledger, period_days=30, end_date=END_DATE)
    suggestions = generate_reorder_suggestions(
        result.products, ledger, cycle_days=14, period_days=30, end_date=END_DATE
    )

    print()
    print(render_markdown_report(alerts, turnover, suggestions, END_DATE))
    print("补货建议 CSV:")
    print(render_csv_report(suggestions), end="")

    print()
    print("=== v2: 补货点与 EOQ ===")
    for plan in plan_reorder(result.products, ledger, period_days=30, end_date=END_DATE):
        print(f"{plan.sku} 余额={plan.balance} ROP={plan.reorder_point} EOQ={plan.eoq} 安全库存={plan.safety_stock} 需补货={plan.needs_reorder} 建议量={plan.suggested_order_qty}")

    print()
    print("=== v2: ABC 分类 ===")
    for record in classify_abc(result.products, ledger, period_days=30, end_date=END_DATE):
        print(f"{record.sku} {record.abc_class.value} 类 年金额={record.annual_value} 累计占比={record.cumulative_share:.2%}")

    print()
    print("=== v2: 交期预警 ===")
    for alert in leadtime_alerts(result.products, ledger, period_days=30, end_date=END_DATE, lead_time_days=7):
        print(f"{alert.sku} 余额={alert.balance} 覆盖天数={alert.days_of_cover} 等级={alert.level.value} 缺口={alert.shortfall}")

    print()
    print("=== v2: 库龄与死库存 ===")
    for record in analyze_aging(result.products, ledger, period_days=90, end_date=END_DATE):
        print(f"{record.sku} 余额={record.balance} 库龄={record.age_days}天 分桶={record.bucket} 占用={record.tied_value} 死库存={record.is_dead}")

    print()
    print("=== v2: SES 需求预测 ===")
    for forecast in forecast_all(ledger, sorted(result.products), period_days=30, end_date=END_DATE, horizon_days=14):
        print(f"{forecast.sku} alpha={forecast.alpha} 日预测={forecast.daily_forecast} 14天总量={forecast.horizon_total} 回测MAE={forecast.backtest_mae}")

    print()
    print("=== v2: 多仓调拨（守恒） ===")
    warehouse = MultiWarehouse(result.products, ("WH-A", "WH-B"))
    before_total = warehouse.total_balance("SKU-001")
    source, target = warehouse.transfer(Transfer("SKU-001", "WH-A", "WH-B", 25, END_DATE))
    print(f"SKU-001 WH-A={source} WH-B={target} 总量 {before_total} -> {warehouse.total_balance('SKU-001')}")

    print()
    print("=== v2: 盘点差异 ===")
    report = run_cycle_count(result.products, ledger, {"SKU-001": 58, "SKU-002": 5, "SKU-004": 1}, END_DATE)
    for row in report.rows:
        print(f"{row.sku} 账面={row.expected} 实盘={row.counted} 差异={row.variance} 状态={row.status}")
    print(f"准确率={report.accuracy_rate} 损耗金额={report.shrinkage_value}")

    print()
    print("=== v2: 快照差异 ===")
    snap_before = take_snapshot(result.products, ledger, END_DATE)
    ledger.apply(Movement("SKU-002", MovementType.IN, 40, END_DATE, "补货"))
    snap_after = take_snapshot(result.products, ledger, END_DATE)
    diff = diff_snapshots(snap_before, snap_after)
    for sku, before_qty, after_qty, delta in diff.changed:
        print(f"{sku}: {before_qty} -> {after_qty} ({delta:+d})")
    print(f"总量变化={diff.units_delta:+d} 价值变化={diff.value_delta:+.2f}")


if __name__ == "__main__":
    main()
