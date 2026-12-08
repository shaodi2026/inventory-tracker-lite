import unittest

from inventory_tracker.alerts import (
    AlertLevel,
    evaluate_alerts,
    evaluate_level,
    low_stock_alerts,
)
from inventory_tracker.importer import Product


class TestEvaluateLevel(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(evaluate_level(0, 20), AlertLevel.OUT_OF_STOCK)
        self.assertEqual(evaluate_level(-2, 20), AlertLevel.OUT_OF_STOCK)
        self.assertEqual(evaluate_level(10, 20), AlertLevel.CRITICAL)
        self.assertEqual(evaluate_level(11, 20), AlertLevel.WARNING)
        self.assertEqual(evaluate_level(20, 20), AlertLevel.WARNING)
        self.assertEqual(evaluate_level(21, 20), AlertLevel.OK)

    def test_zero_safety_stock_is_ok(self):
        self.assertEqual(evaluate_level(0, 0), AlertLevel.OK)
        self.assertEqual(evaluate_level(5, 0), AlertLevel.OK)


class TestEvaluateAlerts(unittest.TestCase):
    def setUp(self):
        self.products = {
            "SKU-001": Product("SKU-001", "鼠标", safety_stock=20, initial_stock=100),
            "SKU-002": Product("SKU-002", "键盘", safety_stock=10, initial_stock=50),
            "SKU-003": Product("SKU-003", "支架", safety_stock=5, initial_stock=30),
        }
        self.balances = {"SKU-001": 8, "SKU-002": 0, "SKU-003": 30}

    def test_sorted_by_severity(self):
        alerts = evaluate_alerts(self.products, self.balances)
        self.assertEqual([a.sku for a in alerts], ["SKU-002", "SKU-001", "SKU-003"])
        self.assertEqual(alerts[0].level, AlertLevel.OUT_OF_STOCK)
        self.assertEqual(alerts[1].level, AlertLevel.CRITICAL)
        self.assertEqual(alerts[1].shortage, 12)

    def test_low_stock_filters_ok(self):
        lows = low_stock_alerts(self.products, self.balances)
        self.assertEqual([a.sku for a in lows], ["SKU-002", "SKU-001"])


if __name__ == "__main__":
    unittest.main()
