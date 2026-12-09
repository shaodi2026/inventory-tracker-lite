import math
import unittest
from datetime import date

from inventory_tracker.abc import (
    AbcClass,
    class_of,
    classify_abc,
    review_cadence_days,
    summarize_abc,
    top_by_value,
)
from inventory_tracker.alerts import AlertLevel
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType
from inventory_tracker.reorder import (
    annual_total_cost,
    daily_demand_stats,
    economic_order_quantity,
    evaluate_leadtime_level,
    leadtime_alerts,
    plan_reorder,
    reorder_point,
    safety_stock,
    z_for_service_level,
)

END = date(2026, 1, 30)


def make(products_spec, movements):
    products = {sku: Product(sku, name, safety, initial, cost, cat)
                for sku, name, safety, initial, cost, cat in products_spec}
    ledger = InventoryLedger(products)
    ledger.apply_many(movements)
    return products, ledger


class ZTests(unittest.TestCase):
    def test_z_95(self):
        self.assertAlmostEqual(z_for_service_level(0.95), 1.6449, places=3)

    def test_z_50_is_zero(self):
        self.assertAlmostEqual(z_for_service_level(0.5), 0.0, places=6)

    def test_z_invalid_raises(self):
        with self.assertRaises(ValueError):
            z_for_service_level(1.0)
        with self.assertRaises(ValueError):
            z_for_service_level(0.0)


class SafetyStockTests(unittest.TestCase):
    def test_formula(self):
        expected = z_for_service_level(0.95) * 10 * math.sqrt(4)
        self.assertAlmostEqual(safety_stock(10, 4, 0.95), expected)

    def test_zero_stddev_zero_safety(self):
        self.assertEqual(safety_stock(0, 7), 0.0)

    def test_zero_lead_time_zero_safety(self):
        self.assertEqual(safety_stock(10, 0), 0.0)

    def test_negative_stddev_raises(self):
        with self.assertRaises(ValueError):
            safety_stock(-1, 7)

    def test_negative_lead_time_raises(self):
        with self.assertRaises(ValueError):
            safety_stock(1, -1)

    def test_higher_service_more_safety(self):
        self.assertGreater(safety_stock(5, 7, 0.99), safety_stock(5, 7, 0.90))


class ReorderPointTests(unittest.TestCase):
    def test_formula(self):
        self.assertEqual(reorder_point(10, 7, 20), 90)

    def test_no_safety(self):
        self.assertEqual(reorder_point(10, 7), 70)

    def test_zero_demand(self):
        self.assertEqual(reorder_point(0, 7, 5), 5)

    def test_negative_raises(self):
        with self.assertRaises(ValueError):
            reorder_point(-1, 7)
        with self.assertRaises(ValueError):
            reorder_point(1, 7, -1)


class EoqTests(unittest.TestCase):
    def test_closed_form(self):
        self.assertAlmostEqual(economic_order_quantity(1000, 50, 2), math.sqrt(50000))

    def test_zero_demand_zero_eoq(self):
        self.assertEqual(economic_order_quantity(0, 50, 2), 0.0)

    def test_zero_order_cost_zero_eoq(self):
        self.assertEqual(economic_order_quantity(1000, 0, 2), 0.0)

    def test_holding_cost_must_be_positive(self):
        with self.assertRaises(ValueError):
            economic_order_quantity(1000, 50, 0)

    def test_negative_demand_raises(self):
        with self.assertRaises(ValueError):
            economic_order_quantity(-1, 50, 2)

    def test_eoq_minimizes_cost(self):
        eoq = economic_order_quantity(1200, 40, 3)
        best = annual_total_cost(1200, eoq, 40, 3)
        for qty in (eoq * 0.5, eoq * 0.8, eoq * 1.5, eoq * 2):
            self.assertLessEqual(best, annual_total_cost(1200, qty, 40, 3) + 1e-9)

    def test_annual_cost_components(self):
        cost = annual_total_cost(1000, 100, 50, 2, unit_cost=10)
        self.assertEqual(cost, 1000 * 10 + 10 * 50 + 50 * 2)

    def test_annual_cost_bad_qty_raises(self):
        with self.assertRaises(ValueError):
            annual_total_cost(1000, 0, 50, 2)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.products, self.ledger = make(
            [("SKU-001", "鼠标", 20, 100, 50.0, "外设"), ("SKU-002", "键盘", 10, 50, 200.0, "外设")],
            [Movement("SKU-001", MovementType.OUT, 60, date(2026, 1, 15)),
             Movement("SKU-002", MovementType.OUT, 45, date(2026, 1, 15))],
        )

    def test_daily_stats_mean(self):
        mean, _ = daily_demand_stats(self.ledger, "SKU-001", 30, END)
        self.assertAlmostEqual(mean, 2.0)

    def test_daily_stats_stddev_positive(self):
        _, stdev = daily_demand_stats(self.ledger, "SKU-001", 30, END)
        self.assertGreater(stdev, 0)

    def test_plan_fields(self):
        plans = plan_reorder(self.products, self.ledger, 30, END)
        plan = {p.sku: p for p in plans}["SKU-002"]
        self.assertEqual(plan.balance, 5)
        self.assertTrue(plan.needs_reorder)
        self.assertGreater(plan.suggested_order_qty, 0)

    def test_plan_sorted_needs_first(self):
        plans = plan_reorder(self.products, self.ledger, 30, END)
        self.assertTrue(plans[0].needs_reorder)

    def test_plan_zero_demand_no_reorder(self):
        products, ledger = make([("SKU-009", "滞销品", 5, 10, 1.0, "x")], [])
        plans = plan_reorder(products, ledger, 30, END)
        self.assertFalse(plans[0].needs_reorder)
        self.assertEqual(plans[0].suggested_order_qty, 0)
        self.assertTrue(math.isinf(plans[0].days_of_cover))

    def test_plan_negative_holding_rate_raises(self):
        with self.assertRaises(ValueError):
            plan_reorder(self.products, self.ledger, 30, END, holding_rate=-0.1)


class LeadtimeAlertTests(unittest.TestCase):
    def test_level_out_of_stock(self):
        self.assertEqual(evaluate_leadtime_level(0, 0.0, 7), AlertLevel.OUT_OF_STOCK)

    def test_level_critical(self):
        self.assertEqual(evaluate_leadtime_level(10, 3.0, 7), AlertLevel.CRITICAL)

    def test_level_warning(self):
        self.assertEqual(evaluate_leadtime_level(10, 6.0, 7), AlertLevel.WARNING)

    def test_level_ok(self):
        self.assertEqual(evaluate_leadtime_level(10, 30.0, 7), AlertLevel.OK)

    def test_level_bad_lead_time_raises(self):
        with self.assertRaises(ValueError):
            evaluate_leadtime_level(10, 30.0, 0)

    def test_alerts_only_flagged(self):
        products, ledger = make(
            [("SKU-001", "鼠标", 20, 100, 50.0, "外设"), ("SKU-002", "键盘", 10, 50, 200.0, "外设")],
            [Movement("SKU-001", MovementType.OUT, 10, date(2026, 1, 15)),
             Movement("SKU-002", MovementType.OUT, 45, date(2026, 1, 15))],
        )
        alerts = leadtime_alerts(products, ledger, 30, END, lead_time_days=7)
        skus = [a.sku for a in alerts]
        self.assertIn("SKU-002", skus)
        self.assertNotIn("SKU-001", skus)

    def test_alerts_include_all_when_asked(self):
        products, ledger = make([("SKU-001", "鼠标", 20, 100, 50.0, "外设")], [])
        alerts = leadtime_alerts(products, ledger, 30, END, only_alerts=False)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].level, AlertLevel.OK)

    def test_shortfall_positive_for_critical(self):
        products, ledger = make(
            [("SKU-002", "键盘", 10, 50, 200.0, "外设")],
            [Movement("SKU-002", MovementType.OUT, 48, date(2026, 1, 15))],
        )
        alerts = leadtime_alerts(products, ledger, 30, END, lead_time_days=7)
        self.assertGreater(alerts[0].shortfall, 0)


class AbcTests(unittest.TestCase):
    def setUp(self):
        self.products, self.ledger = make(
            [("SKU-001", "高值", 0, 1000, 100.0, "x"),
             ("SKU-002", "中值", 0, 1000, 10.0, "x"),
             ("SKU-003", "低值", 0, 1000, 1.0, "x"),
             ("SKU-004", "无销量", 0, 100, 50.0, "x")],
            [Movement("SKU-001", MovementType.OUT, 100, date(2026, 1, 10)),
             Movement("SKU-002", MovementType.OUT, 100, date(2026, 1, 10)),
             Movement("SKU-003", MovementType.OUT, 100, date(2026, 1, 10))],
        )
        self.records = classify_abc(self.products, self.ledger, 30, END)

    def test_top_is_a(self):
        self.assertEqual(self.records[0].sku, "SKU-001")
        self.assertEqual(self.records[0].abc_class, AbcClass.A)

    def test_zero_value_is_c(self):
        self.assertEqual(class_of(self.records, "SKU-004"), AbcClass.C)

    def test_sorted_by_value_desc(self):
        values = [r.annual_value for r in self.records]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_cumulative_ends_at_one(self):
        self.assertAlmostEqual(self.records[-1].cumulative_share, 1.0, places=5)

    def test_annual_usage_annualized(self):
        record = self.records[0]
        self.assertAlmostEqual(record.annual_usage, 100 * 365 / 30, places=1)

    def test_stock_value(self):
        record = {r.sku: r for r in self.records}["SKU-001"]
        self.assertEqual(record.stock_value, 900 * 100.0)

    def test_summary_counts(self):
        summary = summarize_abc(self.records)
        self.assertEqual(sum(summary.counts.values()), 4)
        self.assertGreater(summary.share_by_class[AbcClass.A], 0.8)

    def test_custom_cutoffs(self):
        records = classify_abc(self.products, self.ledger, 30, END, a_cutoff=0.5, b_cutoff=0.95)
        self.assertEqual(class_of(records, "SKU-002"), AbcClass.B)

    def test_bad_cutoffs_raise(self):
        with self.assertRaises(ValueError):
            classify_abc(self.products, self.ledger, 30, END, a_cutoff=0.9, b_cutoff=0.8)

    def test_class_of_unknown_none(self):
        self.assertIsNone(class_of(self.records, "SKU-999"))

    def test_top_by_value(self):
        self.assertEqual([r.sku for r in top_by_value(self.records, 2)], ["SKU-001", "SKU-002"])

    def test_top_negative_raises(self):
        with self.assertRaises(ValueError):
            top_by_value(self.records, -1)

    def test_review_cadence(self):
        self.assertLess(review_cadence_days(AbcClass.A), review_cadence_days(AbcClass.C))

    def test_empty_products(self):
        records = classify_abc({}, InventoryLedger({}), 30, END)
        self.assertEqual(records, [])
        self.assertEqual(summarize_abc(records).total_value, 0.0)


if __name__ == "__main__":
    unittest.main()
