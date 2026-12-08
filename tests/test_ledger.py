import unittest
from datetime import date

from inventory_tracker.importer import Product
from inventory_tracker.ledger import (
    InventoryLedger,
    Movement,
    MovementType,
    NegativeStockError,
    UnknownSkuError,
)

D = date(2026, 1, 10)


def make_ledger(allow_negative=False):
    products = {
        "SKU-001": Product("SKU-001", "鼠标", safety_stock=20, initial_stock=100),
        "SKU-002": Product("SKU-002", "键盘", safety_stock=10, initial_stock=5),
    }
    return InventoryLedger(products, allow_negative=allow_negative)


class TestMovementValidation(unittest.TestCase):
    def test_in_out_quantity_must_be_positive(self):
        with self.assertRaises(ValueError):
            Movement("SKU-001", MovementType.IN, 0, D)
        with self.assertRaises(ValueError):
            Movement("SKU-001", MovementType.OUT, -3, D)

    def test_adjust_zero_rejected(self):
        with self.assertRaises(ValueError):
            Movement("SKU-001", MovementType.ADJUST, 0, D)

    def test_delta(self):
        self.assertEqual(Movement("SKU-001", MovementType.IN, 7, D).delta, 7)
        self.assertEqual(Movement("SKU-001", MovementType.OUT, 7, D).delta, -7)
        self.assertEqual(Movement("SKU-001", MovementType.ADJUST, -4, D).delta, -4)


class TestLedger(unittest.TestCase):
    def test_initial_balances(self):
        ledger = make_ledger()
        self.assertEqual(ledger.balance("SKU-001"), 100)
        self.assertEqual(ledger.balance("sku-002"), 5)

    def test_in_out_adjust_flow(self):
        ledger = make_ledger()
        self.assertEqual(ledger.apply(Movement("SKU-001", MovementType.OUT, 30, D)), 70)
        self.assertEqual(ledger.apply(Movement("SKU-001", MovementType.IN, 10, D)), 80)
        self.assertEqual(ledger.apply(Movement("SKU-001", MovementType.ADJUST, -5, D)), 75)
        self.assertEqual(ledger.apply(Movement("SKU-001", MovementType.ADJUST, 2, D)), 77)
        self.assertEqual(len(ledger.movements("SKU-001")), 4)
        self.assertEqual(len(ledger.movements()), 4)

    def test_negative_stock_forbidden(self):
        ledger = make_ledger()
        with self.assertRaises(NegativeStockError):
            ledger.apply(Movement("SKU-002", MovementType.OUT, 6, D))
        # 失败的流水不记账，余额不变
        self.assertEqual(ledger.balance("SKU-002"), 5)
        self.assertEqual(ledger.movements(), [])

    def test_negative_stock_marked_as_anomaly(self):
        ledger = make_ledger(allow_negative=True)
        self.assertEqual(ledger.apply(Movement("SKU-002", MovementType.OUT, 8, D)), -3)
        anomalies = ledger.anomalies()
        self.assertEqual(len(anomalies), 1)
        self.assertEqual(anomalies[0].balance_after, -3)

    def test_unknown_sku(self):
        ledger = make_ledger()
        with self.assertRaises(UnknownSkuError):
            ledger.apply(Movement("SKU-999", MovementType.IN, 1, D))
        with self.assertRaises(UnknownSkuError):
            ledger.balance("SKU-999")

    def test_total_out_window(self):
        ledger = make_ledger()
        ledger.apply(Movement("SKU-001", MovementType.OUT, 10, date(2026, 1, 1)))
        ledger.apply(Movement("SKU-001", MovementType.OUT, 5, date(2026, 1, 15)))
        ledger.apply(Movement("SKU-001", MovementType.OUT, 3, date(2026, 2, 1)))
        self.assertEqual(ledger.total_out("SKU-001", date(2026, 1, 1), date(2026, 1, 31)), 15)
        self.assertEqual(ledger.last_out_day("SKU-001"), date(2026, 2, 1))
        self.assertIsNone(ledger.last_out_day("SKU-002"))


if __name__ == "__main__":
    unittest.main()
