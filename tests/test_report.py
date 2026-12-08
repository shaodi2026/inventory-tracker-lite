import unittest
from datetime import date

from inventory_tracker.alerts import low_stock_alerts
from inventory_tracker.analytics import analyze_turnover
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType
from inventory_tracker.report import (
    generate_reorder_suggestions,
    render_csv_report,
    render_markdown_report,
    suggest_reorder_qty,
)

END = date(2026, 1, 30)


class TestSuggestQty(unittest.TestCase):
    def test_formula(self):
        # 目标 = 2.0*14 + 20 = 48；48-40=8
        self.assertEqual(suggest_reorder_qty(40, 20, 2.0, 14), 8)

    def test_never_negative(self):
        self.assertEqual(suggest_reorder_qty(500, 20, 2.0, 14), 0)

    def test_rounds_up(self):
        # 目标 = 0.1*14 + 0 = 1.4；ceil(1.4-0)=2
        self.assertEqual(suggest_reorder_qty(0, 0, 0.1, 14), 2)

    def test_invalid_cycle(self):
        with self.assertRaises(ValueError):
            suggest_reorder_qty(0, 0, 1.0, 0)


class TestSuggestionsAndReports(unittest.TestCase):
    def setUp(self):
        self.products = {
            "SKU-001": Product("SKU-001", "鼠标", safety_stock=20, initial_stock=100, unit_cost=50.0),
            "SKU-002": Product("SKU-002", "键盘", safety_stock=10, initial_stock=500, unit_cost=200.0),
        }
        self.ledger = InventoryLedger(self.products)
        self.ledger.apply(Movement("SKU-001", MovementType.OUT, 60, date(2026, 1, 20)))

    def test_suggestions_only_needed(self):
        suggestions = generate_reorder_suggestions(
            self.products, self.ledger, cycle_days=14, period_days=30, end_date=END
        )
        self.assertEqual([s.sku for s in suggestions], ["SKU-001"])
        s = suggestions[0]
        self.assertEqual(s.balance, 40)
        self.assertEqual(s.suggested_qty, 8)
        self.assertAlmostEqual(s.estimated_cost, 400.0)

    def test_suggestions_include_all_when_requested(self):
        suggestions = generate_reorder_suggestions(
            self.products, self.ledger, cycle_days=14, period_days=30, end_date=END,
            only_needed=False,
        )
        self.assertEqual(len(suggestions), 2)

    def test_csv_report(self):
        suggestions = generate_reorder_suggestions(
            self.products, self.ledger, cycle_days=14, period_days=30, end_date=END
        )
        csv_text = render_csv_report(suggestions)
        lines = csv_text.strip().split("\n")
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("sku,name,balance"))
        self.assertIn("SKU-001", lines[1])
        self.assertIn(",8,", lines[1])

    def test_markdown_report(self):
        alerts = low_stock_alerts(self.products, self.ledger.balances())
        turnover = analyze_turnover(self.products, self.ledger, 30, END)
        suggestions = generate_reorder_suggestions(
            self.products, self.ledger, cycle_days=14, period_days=30, end_date=END
        )
        md = render_markdown_report(alerts, turnover, suggestions, END)
        self.assertIn("# 库存报表（截至 2026-01-30）", md)
        self.assertIn("## 低库存预警", md)
        self.assertIn("## 周转与滞销分析", md)
        self.assertIn("## 补货建议", md)
        self.assertIn("SKU-001", md)


if __name__ == "__main__":
    unittest.main()
