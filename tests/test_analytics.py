import math
import unittest
from datetime import date

from inventory_tracker.analytics import analyze_turnover, identify_slow_moving, window_start
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType

END = date(2026, 1, 30)


def make_ledger():
    products = {
        "SKU-001": Product("SKU-001", "热卖鼠标", safety_stock=20, initial_stock=100),
        "SKU-002": Product("SKU-002", "滞销支架", safety_stock=5, initial_stock=40),
        "SKU-003": Product("SKU-003", "从未出库品", safety_stock=5, initial_stock=10),
    }
    ledger = InventoryLedger(products)
    # SKU-001：窗口内出库 60（1/10 出 30、1/20 出 30），余额 40
    ledger.apply(Movement("SKU-001", MovementType.OUT, 30, date(2026, 1, 10)))
    ledger.apply(Movement("SKU-001", MovementType.OUT, 30, date(2026, 1, 20)))
    # SKU-002：仅在窗口外（去年）出库过一次，余额 35
    ledger.apply(Movement("SKU-002", MovementType.OUT, 5, date(2025, 12, 1)))
    return products, ledger


class TestWindowStart(unittest.TestCase):
    def test_window(self):
        self.assertEqual(window_start(END, 30), date(2026, 1, 1))
        with self.assertRaises(ValueError):
            window_start(END, 0)


class TestTurnover(unittest.TestCase):
    def test_turnover_numbers(self):
        products, ledger = make_ledger()
        records = {r.sku: r for r in analyze_turnover(products, ledger, 30, END)}
        r = records["SKU-001"]
        self.assertEqual(r.total_out, 60)
        self.assertAlmostEqual(r.daily_sales, 2.0)
        self.assertAlmostEqual(r.average_inventory, 70.0)
        self.assertAlmostEqual(r.turnover_rate, 60 / 70)
        self.assertAlmostEqual(r.turnover_days, 30 / (60 / 70))
        self.assertEqual(r.days_since_last_out, 10)
        self.assertFalse(r.is_slow_moving)

    def test_no_sales_turnover_inf(self):
        products, ledger = make_ledger()
        records = {r.sku: r for r in analyze_turnover(products, ledger, 30, END)}
        r = records["SKU-003"]
        self.assertEqual(r.total_out, 0)
        self.assertTrue(math.isinf(r.turnover_days))
        self.assertIsNone(r.days_since_last_out)

    def test_slow_moving_identification(self):
        products, ledger = make_ledger()
        slow = identify_slow_moving(products, ledger, 30, END, slow_days=30)
        # SKU-002 距上次出库 60 天；SKU-003 从未出库且窗口 30 天达阈值
        self.assertEqual({r.sku for r in slow}, {"SKU-002", "SKU-003"})

    def test_slow_threshold_respected(self):
        products, ledger = make_ledger()
        slow = identify_slow_moving(products, ledger, 30, END, slow_days=90)
        self.assertEqual(slow, [])

    def test_sorted_slowest_first(self):
        products, ledger = make_ledger()
        records = analyze_turnover(products, ledger, 30, END)
        days = [r.turnover_days for r in records]
        self.assertEqual(days, sorted(days, reverse=True))


if __name__ == "__main__":
    unittest.main()
