import unittest
from datetime import date

from inventory_tracker.aging import (
    aging_share,
    analyze_aging,
    bucket_for_age,
    dead_stock,
    last_movement_day,
    summarize_aging,
)
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType, NegativeStockError, UnknownSkuError
from inventory_tracker.warehouse import MultiWarehouse, Transfer, UnknownWarehouseError

END = date(2026, 1, 30)


def make(products_spec, movements):
    products = {sku: Product(sku, name, safety, initial, cost, cat)
                for sku, name, safety, initial, cost, cat in products_spec}
    ledger = InventoryLedger(products)
    ledger.apply_many(movements)
    return products, ledger


class BucketTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(bucket_for_age(0), "0-30")
        self.assertEqual(bucket_for_age(30), "0-30")
        self.assertEqual(bucket_for_age(31), "31-60")
        self.assertEqual(bucket_for_age(60), "31-60")
        self.assertEqual(bucket_for_age(61), "61-90")
        self.assertEqual(bucket_for_age(90), "61-90")
        self.assertEqual(bucket_for_age(91), "90+")

    def test_negative_age_raises(self):
        with self.assertRaises(ValueError):
            bucket_for_age(-1)


class AgingTests(unittest.TestCase):
    def setUp(self):
        self.products, self.ledger = make(
            [("SKU-001", "新货", 0, 100, 10.0, "x"),
             ("SKU-002", "旧货", 0, 50, 20.0, "x"),
             ("SKU-003", "无流水", 0, 30, 5.0, "x")],
            [Movement("SKU-001", MovementType.OUT, 10, date(2026, 1, 25)),
             Movement("SKU-002", MovementType.OUT, 5, date(2025, 9, 1))],
        )
        self.records = {r.sku: r for r in analyze_aging(self.products, self.ledger, 120, END)}

    def test_age_from_last_movement(self):
        self.assertEqual(self.records["SKU-001"].age_days, 5)
        self.assertEqual(self.records["SKU-001"].bucket, "0-30")

    def test_old_stock_bucket(self):
        self.assertEqual(self.records["SKU-002"].bucket, "90+")

    def test_no_movement_age_is_period(self):
        self.assertEqual(self.records["SKU-003"].age_days, 120)
        self.assertIsNone(self.records["SKU-003"].last_movement_day)

    def test_dead_stock_flag(self):
        self.assertTrue(self.records["SKU-002"].is_dead)
        self.assertTrue(self.records["SKU-003"].is_dead)
        self.assertFalse(self.records["SKU-001"].is_dead)

    def test_tied_value(self):
        self.assertEqual(self.records["SKU-002"].tied_value, 45 * 20.0)

    def test_sorted_by_value_desc(self):
        records = analyze_aging(self.products, self.ledger, 120, END)
        values = [r.tied_value for r in records]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_dead_stock_list(self):
        dead = dead_stock(self.products, self.ledger, 120, END)
        self.assertEqual({r.sku for r in dead}, {"SKU-002", "SKU-003"})

    def test_zero_balance_not_dead(self):
        products, ledger = make([("SKU-001", "售罄", 0, 5, 10.0, "x")],
                                [Movement("SKU-001", MovementType.OUT, 5, date(2025, 9, 1))])
        self.assertEqual(dead_stock(products, ledger, 120, END), [])

    def test_recent_out_not_dead(self):
        products, ledger = make([("SKU-001", "在售", 0, 100, 10.0, "x")],
                                [Movement("SKU-001", MovementType.OUT, 1, date(2025, 10, 20)),
                                 Movement("SKU-001", MovementType.OUT, 1, date(2026, 1, 20))])
        self.assertEqual(dead_stock(products, ledger, 120, END), [])

    def test_summary(self):
        summary = summarize_aging(list(self.records.values()))
        self.assertEqual(summary.dead_count, 2)
        self.assertEqual(sum(summary.bucket_counts.values()), 3)
        self.assertGreater(summary.dead_value, 0)

    def test_aging_share(self):
        summary = summarize_aging(list(self.records.values()))
        share = aging_share(summary, "90+")
        self.assertGreater(share, 0.5)

    def test_aging_share_bad_bucket_raises(self):
        summary = summarize_aging([])
        with self.assertRaises(ValueError):
            aging_share(summary, "120+")

    def test_aging_share_zero_total_none(self):
        self.assertIsNone(aging_share(summarize_aging([]), "0-30"))

    def test_bad_dead_days_raises(self):
        with self.assertRaises(ValueError):
            analyze_aging(self.products, self.ledger, 120, END, dead_days=0)

    def test_last_movement_day(self):
        self.assertEqual(last_movement_day(self.ledger, "SKU-001"), date(2026, 1, 25))
        self.assertIsNone(last_movement_day(self.ledger, "SKU-003"))


def make_warehouse(allow_negative=False):
    products = {
        "SKU-001": Product("SKU-001", "鼠标", 20, 100, 50.0, "外设"),
        "SKU-002": Product("SKU-002", "键盘", 10, 50, 200.0, "外设"),
    }
    return MultiWarehouse(products, ("WH-A", "WH-B"), allow_negative=allow_negative)


class WarehouseTests(unittest.TestCase):
    def test_initial_stock_in_first_warehouse(self):
        wh = make_warehouse()
        self.assertEqual(wh.balance("WH-A", "SKU-001"), 100)
        self.assertEqual(wh.balance("WH-B", "SKU-001"), 0)

    def test_total_balance(self):
        wh = make_warehouse()
        self.assertEqual(wh.total_balance("SKU-001"), 100)

    def test_stock_in_out(self):
        wh = make_warehouse()
        wh.stock_in("WH-B", "SKU-001", 30)
        wh.stock_out("WH-B", "SKU-001", 10)
        self.assertEqual(wh.balance("WH-B", "SKU-001"), 20)

    def test_stock_out_insufficient_raises(self):
        wh = make_warehouse()
        with self.assertRaises(NegativeStockError):
            wh.stock_out("WH-B", "SKU-001", 1)

    def test_stock_in_zero_raises(self):
        wh = make_warehouse()
        with self.assertRaises(ValueError):
            wh.stock_in("WH-A", "SKU-001", 0)

    def test_transfer_moves_and_conserves(self):
        wh = make_warehouse()
        before = wh.total_balance("SKU-001")
        source, target = wh.transfer(Transfer("SKU-001", "WH-A", "WH-B", 40, END))
        self.assertEqual((source, target), (60, 40))
        self.assertEqual(wh.total_balance("SKU-001"), before)

    def test_transfer_insufficient_raises(self):
        wh = make_warehouse()
        with self.assertRaises(NegativeStockError):
            wh.transfer(Transfer("SKU-001", "WH-B", "WH-A", 1, END))

    def test_transfer_same_warehouse_raises(self):
        with self.assertRaises(ValueError):
            Transfer("SKU-001", "WH-A", "WH-A", 1, END)

    def test_transfer_zero_qty_raises(self):
        with self.assertRaises(ValueError):
            Transfer("SKU-001", "WH-A", "WH-B", 0, END)

    def test_unknown_warehouse_raises(self):
        wh = make_warehouse()
        with self.assertRaises(UnknownWarehouseError):
            wh.balance("WH-Z", "SKU-001")

    def test_unknown_sku_raises(self):
        wh = make_warehouse()
        with self.assertRaises(UnknownSkuError):
            wh.balance("WH-A", "SKU-999")

    def test_duplicate_warehouses_raise(self):
        with self.assertRaises(ValueError):
            MultiWarehouse({}, ("WH-A", "WH-A"))

    def test_empty_warehouses_raise(self):
        with self.assertRaises(ValueError):
            MultiWarehouse({}, ())

    def test_allow_negative_records_anomaly(self):
        wh = make_warehouse(allow_negative=True)
        wh.stock_out("WH-B", "SKU-001", 5)
        self.assertEqual(wh.balance("WH-B", "SKU-001"), -5)
        self.assertEqual(len(wh.anomalies()), 1)

    def test_matrix(self):
        wh = make_warehouse()
        matrix = wh.matrix()
        self.assertEqual(set(matrix), {"WH-A", "WH-B"})
        self.assertEqual(matrix["WH-A"]["SKU-002"], 50)

    def test_warehouses_holding(self):
        wh = make_warehouse()
        wh.transfer(Transfer("SKU-001", "WH-A", "WH-B", 10, END))
        self.assertEqual(wh.warehouses_holding("SKU-001"), ["WH-A", "WH-B"])

    def test_suggest_transfer_source(self):
        wh = make_warehouse()
        self.assertEqual(wh.suggest_transfer_source("SKU-001", "WH-B", 30), "WH-A")
        self.assertIsNone(wh.suggest_transfer_source("SKU-001", "WH-B", 500))

    def test_suggest_bad_needed_raises(self):
        wh = make_warehouse()
        with self.assertRaises(ValueError):
            wh.suggest_transfer_source("SKU-001", "WH-B", 0)

    def test_transfers_filtered(self):
        wh = make_warehouse()
        wh.transfer(Transfer("SKU-001", "WH-A", "WH-B", 10, END))
        wh.transfer(Transfer("SKU-002", "WH-A", "WH-B", 5, END))
        self.assertEqual(len(wh.transfers("SKU-001")), 1)
        self.assertEqual(len(wh.transfers()), 2)

    def test_totals(self):
        wh = make_warehouse()
        self.assertEqual(wh.totals(), {"SKU-001": 100, "SKU-002": 50})


if __name__ == "__main__":
    unittest.main()
