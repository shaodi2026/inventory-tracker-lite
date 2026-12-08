"""inventory-tracker-lite 示例：导入、记账、预警、周转、补货一气呵成。

运行方式（仓库根目录）：
    PYTHONPATH=src python3 examples/demo.py
"""

from datetime import date

from inventory_tracker import (
    InventoryLedger,
    Movement,
    MovementType,
    analyze_turnover,
    generate_reorder_suggestions,
    import_products_csv_text,
    low_stock_alerts,
    render_csv_report,
    render_markdown_report,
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


if __name__ == "__main__":
    main()
