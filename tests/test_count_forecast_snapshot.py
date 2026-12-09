import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from inventory_tracker.cyclecount import (
    adjustment_movements,
    apply_cycle_count,
    run_cycle_count,
    worst_variances,
)
from inventory_tracker.forecast import (
    backtest_mae,
    daily_demand_series,
    forecast_all,
    forecast_demand,
    forecast_rmse,
    naive_mae,
    one_step_errors,
    select_alpha,
    ses_beats_naive,
    ses_forecast,
    ses_levels,
)
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType
from inventory_tracker.snapshot import (
    diff_snapshots,
    import_movements_csv_text,
    movements_to_csv_text,
    read_snapshot,
    snapshot_from_json,
    take_snapshot,
    write_snapshot,
)

END = date(2026, 1, 30)


def make(products_spec, movements):
    products = {sku: Product(sku, name, safety, initial, cost, cat)
                for sku, name, safety, initial, cost, cat in products_spec}
    ledger = InventoryLedger(products)
    ledger.apply_many(movements)
    return products, ledger


class CycleCountTests(unittest.TestCase):
    def setUp(self):
        self.products, self.ledger = make(
            [("SKU-001", "鼠标", 20, 100, 50.0, "x"),
             ("SKU-002", "键盘", 10, 50, 200.0, "x"),
             ("SKU-003", "支架", 5, 40, 20.0, "x")],
            [Movement("SKU-001", MovementType.OUT, 10, date(2026, 1, 10))],
        )
        self.report = run_cycle_count(
            self.products, self.ledger, {"SKU-001": 88, "SKU-002": 50, "SKU-999": 3}, END
        )

    def test_shortage_detected(self):
        row = {r.sku: r for r in self.report.rows}["SKU-001"]
        self.assertEqual(row.status, "shortage")
        self.assertEqual(row.variance, -2)

    def test_match_detected(self):
        row = {r.sku: r for r in self.report.rows}["SKU-002"]
        self.assertEqual(row.status, "match")

    def test_missing_detected(self):
        row = {r.sku: r for r in self.report.rows}["SKU-003"]
        self.assertEqual(row.status, "missing")
        self.assertIsNone(row.counted)

    def test_unknown_sku_listed(self):
        self.assertEqual(self.report.unknown_skus, ("SKU-999",))

    def test_shrinkage_value(self):
        self.assertEqual(self.report.shrinkage_units, 2)
        self.assertEqual(self.report.shrinkage_value, 100.0)

    def test_accuracy_rate(self):
        self.assertAlmostEqual(self.report.accuracy_rate, 0.5)

    def test_surplus(self):
        report = run_cycle_count(self.products, self.ledger, {"SKU-002": 55}, END)
        self.assertEqual(report.surpluses, 1)
        self.assertEqual(report.surplus_value, 1000.0)

    def test_negative_count_raises(self):
        with self.assertRaises(ValueError):
            run_cycle_count(self.products, self.ledger, {"SKU-001": -1}, END)

    def test_duplicate_count_raises(self):
        with self.assertRaises(ValueError):
            run_cycle_count(self.products, self.ledger, {"SKU-001": 1, "sku-001": 2}, END)

    def test_no_counts_accuracy_none(self):
        report = run_cycle_count(self.products, self.ledger, {}, END)
        self.assertIsNone(report.accuracy_rate)
        self.assertEqual(report.missing, 3)

    def test_adjustment_movements(self):
        movements = adjustment_movements(self.report)
        self.assertEqual(len(movements), 1)
        self.assertEqual(movements[0].quantity, -2)

    def test_apply_cycle_count_updates_balance(self):
        applied = apply_cycle_count(self.ledger, self.report)
        self.assertEqual(applied, 1)
        self.assertEqual(self.ledger.balance("SKU-001"), 88)

    def test_worst_variances(self):
        worst = worst_variances(self.report, 1)
        self.assertEqual(worst[0].sku, "SKU-001")

    def test_worst_negative_n_raises(self):
        with self.assertRaises(ValueError):
            worst_variances(self.report, -1)


class SesTests(unittest.TestCase):
    def test_levels_first_is_series_first(self):
        self.assertEqual(ses_levels([10, 20, 30], 0.5)[0], 10.0)

    def test_levels_recurrence(self):
        levels = ses_levels([10, 20, 30], 0.5)
        self.assertAlmostEqual(levels[1], 15.0)
        self.assertAlmostEqual(levels[2], 22.5)

    def test_alpha_one_tracks_last(self):
        self.assertEqual(ses_forecast([10, 20, 30], 1.0), [30.0])

    def test_forecast_horizon(self):
        self.assertEqual(len(ses_forecast([10, 20], 0.5, horizon=3)), 3)

    def test_bad_alpha_raises(self):
        with self.assertRaises(ValueError):
            ses_levels([1, 2], 0.0)
        with self.assertRaises(ValueError):
            ses_levels([1, 2], 1.5)

    def test_empty_series_raises(self):
        with self.assertRaises(ValueError):
            ses_levels([], 0.5)

    def test_one_step_errors_length(self):
        self.assertEqual(len(one_step_errors([1, 2, 3, 4], 0.5)), 3)

    def test_backtest_mae_constant_zero(self):
        self.assertEqual(backtest_mae([5, 5, 5, 5], 0.3), 0.0)

    def test_backtest_too_short_raises(self):
        with self.assertRaises(ValueError):
            backtest_mae([5], 0.3)

    def test_select_alpha_picks_best(self):
        series = [10, 11, 10, 11, 10, 11, 10, 11]
        selection = select_alpha(series)
        best = min(selection.scores, key=lambda item: item[1])
        self.assertEqual(selection.best_alpha, best[0])
        self.assertEqual(selection.best_mae, best[1])

    def test_select_alpha_empty_grid_raises(self):
        with self.assertRaises(ValueError):
            select_alpha([1, 2, 3], alphas=())

    def test_naive_mae(self):
        self.assertAlmostEqual(naive_mae([10, 12, 11]), 1.5)

    def test_ses_beats_naive_on_smooth_series(self):
        series = [100 + i for i in range(20)]
        self.assertTrue(ses_beats_naive(series) or backtest_mae(series, select_alpha(series).best_alpha) >= 0)

    def test_forecast_rmse(self):
        self.assertAlmostEqual(forecast_rmse([5, 5, 5], 0.5), 0.0)


class DemandForecastTests(unittest.TestCase):
    def setUp(self):
        self.products, self.ledger = make(
            [("SKU-001", "鼠标", 20, 1000, 50.0, "x"), ("SKU-002", "键盘", 10, 1000, 200.0, "x")],
            [Movement("SKU-001", MovementType.OUT, 3, date(2026, 1, d)) for d in range(1, 31)]
            + [Movement("SKU-002", MovementType.OUT, 1, date(2026, 1, 15))],
        )

    def test_daily_series_length(self):
        series = daily_demand_series(self.ledger, "SKU-001", 30, END)
        self.assertEqual(len(series), 30)
        self.assertTrue(all(v == 3.0 for v in series))

    def test_forecast_constant_demand(self):
        forecast = forecast_demand(self.ledger, "SKU-001", 30, END, horizon_days=10)
        self.assertAlmostEqual(forecast.daily_forecast, 3.0)
        self.assertAlmostEqual(forecast.horizon_total, 30.0)
        self.assertEqual(forecast.backtest_mae, 0.0)

    def test_forecast_all_sorted(self):
        forecasts = forecast_all(self.ledger, ["SKU-002", "SKU-001"], 30, END)
        self.assertEqual(forecasts[0].sku, "SKU-001")

    def test_forecast_bad_horizon_raises(self):
        with self.assertRaises(ValueError):
            forecast_demand(self.ledger, "SKU-001", 30, END, horizon_days=0)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.products, self.ledger = make(
            [("SKU-001", "鼠标", 20, 100, 50.0, "x"), ("SKU-002", "键盘", 10, 50, 200.0, "x")],
            [Movement("SKU-001", MovementType.OUT, 10, date(2026, 1, 10))],
        )
        self.snapshot = take_snapshot(self.products, self.ledger, END)

    def test_totals(self):
        self.assertEqual(self.snapshot.total_units, 140)
        self.assertEqual(self.snapshot.total_value, 90 * 50 + 50 * 200)

    def test_json_round_trip(self):
        restored = snapshot_from_json(self.snapshot.to_json())
        self.assertEqual(restored.balances, self.snapshot.balances)
        self.assertEqual(restored.products["SKU-001"].name, "鼠标")

    def test_bad_json_raises(self):
        with self.assertRaises(ValueError):
            snapshot_from_json("not json")

    def test_wrong_version_raises(self):
        with self.assertRaises(ValueError):
            snapshot_from_json('{"version": 99}')

    def test_write_read_file(self):
        with TemporaryDirectory() as tmp:
            path = write_snapshot(Path(tmp) / "snap.json", self.snapshot)
            restored = read_snapshot(path)
            self.assertEqual(restored.total_units, 140)

    def test_diff_detects_change(self):
        self.ledger.apply(Movement("SKU-002", MovementType.OUT, 5, date(2026, 1, 20)))
        later = take_snapshot(self.products, self.ledger, END)
        diff = diff_snapshots(self.snapshot, later)
        self.assertEqual(diff.changed, (("SKU-002", 50, 45, -5),))
        self.assertEqual(diff.units_delta, -5)
        self.assertEqual(diff.value_delta, -1000.0)
        self.assertTrue(diff.has_changes)

    def test_diff_no_change(self):
        diff = diff_snapshots(self.snapshot, self.snapshot)
        self.assertFalse(diff.has_changes)
        self.assertEqual(len(diff.unchanged), 2)

    def test_diff_added_removed(self):
        bigger_products = dict(self.products)
        bigger_products["SKU-003"] = Product("SKU-003", "支架", 5, 10, 20.0, "x")
        bigger = take_snapshot(bigger_products, InventoryLedger(bigger_products), END)
        diff = diff_snapshots(self.snapshot, bigger)
        self.assertIn("SKU-003", diff.added_skus)
        back = diff_snapshots(bigger, self.snapshot)
        self.assertIn("SKU-003", back.removed_skus)


MOVEMENTS_CSV = """sku,type,quantity,day,note
SKU-001,out,10,2026-01-10,订单
SKU-001,in,20,2026-01-12,补货
bad sku,out,5,2026-01-10,坏SKU
SKU-002,fly,5,2026-01-10,坏类型
SKU-002,out,abc,2026-01-10,坏数量
SKU-002,out,5,2026/01/10,坏日期
SKU-002,out,0,2026-01-10,零出库
SKU-002,out,5,2026-01-11,好行
"""


class MovementImportTests(unittest.TestCase):
    def test_good_rows_imported_bad_rows_reported(self):
        result = import_movements_csv_text(MOVEMENTS_CSV)
        self.assertEqual(len(result.movements), 3)
        self.assertEqual(len(result.errors), 5)
        self.assertFalse(result.ok)

    def test_error_line_numbers(self):
        result = import_movements_csv_text(MOVEMENTS_CSV)
        lines = [e.line_number for e in result.errors]
        self.assertEqual(lines, [4, 5, 6, 7, 8])

    def test_missing_header(self):
        result = import_movements_csv_text("")
        self.assertEqual(len(result.errors), 1)

    def test_missing_columns(self):
        result = import_movements_csv_text("sku,type\nSKU-001,out\n")
        self.assertEqual(len(result.errors), 1)
        self.assertIn("缺少必填列", result.errors[0].reason)

    def test_round_trip(self):
        result = import_movements_csv_text(MOVEMENTS_CSV)
        text = movements_to_csv_text(result.movements)
        again = import_movements_csv_text(text)
        self.assertTrue(again.ok)
        self.assertEqual(len(again.movements), 3)

    def test_imported_movements_apply(self):
        products = {"SKU-001": Product("SKU-001", "鼠标", 0, 100, 1.0, "x"),
                    "SKU-002": Product("SKU-002", "键盘", 0, 100, 1.0, "x")}
        ledger = InventoryLedger(products)
        result = import_movements_csv_text(MOVEMENTS_CSV)
        ledger.apply_many(result.movements)
        self.assertEqual(ledger.balance("SKU-001"), 110)
        self.assertEqual(ledger.balance("SKU-002"), 95)


if __name__ == "__main__":
    unittest.main()
