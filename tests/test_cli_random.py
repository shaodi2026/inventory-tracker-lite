import io
import json
import math
import random
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from inventory_tracker.abc import classify_abc
from inventory_tracker.cli import main
from inventory_tracker.forecast import select_alpha, ses_levels
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType, NegativeStockError
from inventory_tracker.reorder import economic_order_quantity, reorder_point, safety_stock
from inventory_tracker.snapshot import diff_snapshots, take_snapshot
from inventory_tracker.warehouse import MultiWarehouse, Transfer

END = date(2026, 1, 30)

PRODUCTS_CSV = """sku,name,safety_stock,initial_stock,unit_cost,category
SKU-001,无线鼠标,20,100,49.90,外设
SKU-002,机械键盘,10,50,199.00,外设
SKU-003,手机支架,5,40,19.90,配件
"""

MOVEMENTS_CSV = """sku,type,quantity,day,note
SKU-001,out,30,2026-01-10,订单
SKU-001,out,30,2026-01-20,订单
SKU-002,out,45,2026-01-15,订单
SKU-003,out,5,2025-12-01,订单
"""


class CliTests(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def _files(self, tmp):
        products = Path(tmp) / "products.csv"
        products.write_text(PRODUCTS_CSV, encoding="utf-8")
        movements = Path(tmp) / "movements.csv"
        movements.write_text(MOVEMENTS_CSV, encoding="utf-8")
        return str(products), str(movements)

    def test_import_check(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["import-check", products, "--movements", movements])
        self.assertEqual(code, 0)
        self.assertIn("products=3", out)
        self.assertIn("movements=4", out)

    def test_alerts(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["alerts", products, "--movements", movements])
        self.assertEqual(code, 0)
        self.assertIn("SKU-002", out)

    def test_reorder(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["reorder", products, "--movements", movements])
        self.assertEqual(code, 0)
        self.assertIn("rop=", out)
        self.assertIn("eoq=", out)

    def test_abc(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["abc", products, "--movements", movements])
        self.assertEqual(code, 0)
        self.assertIn("class=", out)

    def test_aging(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["aging", products, "--movements", movements, "--period", "120"])
        self.assertEqual(code, 0)
        self.assertIn("bucket=", out)

    def test_forecast(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["forecast", products, "--movements", movements])
        self.assertEqual(code, 0)
        self.assertIn("alpha=", out)

    def test_snapshot_and_diff(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            snap1 = str(Path(tmp) / "s1.json")
            snap2 = str(Path(tmp) / "s2.json")
            code, _, _ = self._run(["snapshot", products, "--movements", movements, "--out", snap1])
            self.assertEqual(code, 0)
            code, _, _ = self._run(["snapshot", products, "--out", snap2])
            self.assertEqual(code, 0)
            code, out, _ = self._run(["diff", snap2, snap1])
        self.assertEqual(code, 0)
        self.assertIn("units_delta=", out)

    def test_cycle_count(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            counted = Path(tmp) / "counted.json"
            counted.write_text(json.dumps({"SKU-001": 38, "SKU-002": 5}), encoding="utf-8")
            code, out, _ = self._run(["cycle-count", products, "--movements", movements, "--counted", str(counted)])
        self.assertEqual(code, 0)
        self.assertIn("accuracy=", out)

    def test_report(self):
        with TemporaryDirectory() as tmp:
            products, movements = self._files(tmp)
            code, out, _ = self._run(["report", products, "--movements", movements])
        self.assertEqual(code, 0)
        self.assertIn("库存报表", out)

    def test_missing_file_exit_2(self):
        code, _, _ = self._run(["alerts", "/nonexistent/products.csv"])
        self.assertEqual(code, 2)


class RandomOracleTests(unittest.TestCase):
    def test_transfer_conservation_random_ops(self):
        rng = random.Random(20261210)
        products = {f"SKU-00{i}": Product(f"SKU-00{i}", f"品{i}", 0, 200, 1.0, "x") for i in range(1, 5)}
        wh = MultiWarehouse(products, ("WH-A", "WH-B", "WH-C"))
        totals_before = wh.totals()
        for step in range(200):
            sku = rng.choice(list(products))
            action = rng.choice(["in", "out", "transfer"])
            warehouse = rng.choice(wh.warehouses)
            qty = rng.randint(1, 20)
            try:
                if action == "in":
                    wh.stock_in(warehouse, sku, qty)
                    totals_before[sku] += qty
                elif action == "out":
                    wh.stock_out(warehouse, sku, qty)
                    totals_before[sku] -= qty
                else:
                    target = rng.choice([w for w in wh.warehouses if w != warehouse])
                    wh.transfer(Transfer(sku, warehouse, target, qty, END))
            except NegativeStockError:
                pass
            self.assertEqual(wh.totals(), totals_before, f"conservation broken at step {step}")

    def test_abc_vs_brute_force(self):
        rng = random.Random(42)
        for _ in range(20):
            products = {}
            movements = []
            for i in range(1, 9):
                sku = f"SKU-00{i}"
                products[sku] = Product(sku, f"品{i}", 0, 100000, round(rng.uniform(1, 100), 2), "x")
                out_qty = rng.randint(0, 500)
                if out_qty:
                    movements.append(Movement(sku, MovementType.OUT, out_qty, date(2026, 1, 15)))
            ledger = InventoryLedger(products)
            ledger.apply_many(movements)
            records = classify_abc(products, ledger, 30, END)
            # brute force: annual value ranking + cumulative cutoff rule
            values = {}
            for sku, product in products.items():
                out_qty = ledger.total_out(sku, date(2026, 1, 1), END)
                values[sku] = out_qty * 365 / 30 * product.unit_cost
            total = sum(values.values())
            ranked = sorted(values, key=lambda s: (-values[s], s))
            cumulative = 0.0
            expected_class = {}
            for sku in ranked:
                share = values[sku] / total if total > 0 else 0.0
                before = cumulative
                cumulative += share
                if values[sku] <= 0 or total <= 0:
                    expected_class[sku] = "C"
                elif before < 0.80:
                    expected_class[sku] = "A"
                elif before < 0.95:
                    expected_class[sku] = "B"
                else:
                    expected_class[sku] = "C"
            self.assertEqual([r.sku for r in records], ranked)
            for record in records:
                self.assertEqual(record.abc_class.value, expected_class[record.sku])

    def test_eoq_vs_closed_form_oracle(self):
        rng = random.Random(7)
        for _ in range(100):
            demand = rng.uniform(0, 5000)
            order_cost = rng.uniform(0, 200)
            holding = rng.uniform(0.1, 50)
            expected = 0.0 if demand == 0 or order_cost == 0 else math.sqrt(2 * demand * order_cost / holding)
            self.assertAlmostEqual(economic_order_quantity(demand, order_cost, holding), expected)
            rop = reorder_point(rng.uniform(0, 20), rng.uniform(0, 30), rng.uniform(0, 50))
            self.assertGreaterEqual(rop, 0)
            self.assertGreaterEqual(safety_stock(rng.uniform(0, 10), rng.uniform(0, 30), 0.95), 0)

    def test_snapshot_diff_vs_naive(self):
        rng = random.Random(99)
        for _ in range(30):
            products = {f"SKU-00{i}": Product(f"SKU-00{i}", f"品{i}", 0, rng.randint(0, 100), 2.0, "x")
                        for i in range(1, 6)}
            ledger1 = InventoryLedger(products)
            snap1 = take_snapshot(products, ledger1, END)
            ledger2 = InventoryLedger(products)
            for sku in products:
                if rng.random() < 0.5 and ledger2.balance(sku) > 0:
                    qty = rng.randint(1, ledger2.balance(sku))
                    ledger2.apply(Movement(sku, MovementType.OUT, qty, date(2026, 1, 15)))
            snap2 = take_snapshot(products, ledger2, END)
            diff = diff_snapshots(snap1, snap2)
            expected_changed = {
                sku: (snap1.balances[sku], snap2.balances[sku])
                for sku in snap1.balances if snap1.balances[sku] != snap2.balances[sku]
            }
            got_changed = {sku: (b, a) for sku, b, a, _ in diff.changed}
            self.assertEqual(got_changed, expected_changed)
            self.assertEqual(diff.units_delta, sum(snap2.balances.values()) - sum(snap1.balances.values()))
            self.assertEqual(set(diff.unchanged), set(snap1.balances) - set(expected_changed))

    def test_ses_alpha_selection_vs_brute_force(self):
        rng = random.Random(1234)
        for _ in range(30):
            series = [rng.uniform(0, 100) for _ in range(25)]
            selection = select_alpha(series)
            best_alpha, best_mae = None, None
            for alpha in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]:
                level = series[0]
                errors = []
                for value in series[1:]:
                    errors.append(abs(value - level))
                    level = alpha * value + (1 - alpha) * level
                mae = sum(errors) / len(errors)
                if best_mae is None or mae < best_mae - 1e-9:
                    best_alpha, best_mae = alpha, mae
            self.assertEqual(selection.best_alpha, best_alpha)
            self.assertAlmostEqual(selection.best_mae, best_mae, places=4)
            self.assertEqual(ses_levels(series, 0.5)[-1],
                             ses_levels(series, 0.5)[-1])  # determinism


if __name__ == "__main__":
    unittest.main()
