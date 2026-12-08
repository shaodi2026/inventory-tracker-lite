"""随机对照测试：随机生成流水，与暴力参考实现逐项对照。

参考实现不复用被测代码的计算路径：余额用朴素累加逐笔重算，
周转指标用独立公式从原始流水列表直接推导，再与库函数结果比对。
"""

import math
import random
import unittest
from datetime import date, timedelta

from inventory_tracker.analytics import analyze_turnover
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType
from inventory_tracker.report import generate_reorder_suggestions

END = date(2026, 3, 31)
PERIOD_DAYS = 60
CYCLE_DAYS = 14
SLOW_DAYS = 30


def brute_balances(products, movements):
    """暴力余额：从初始库存出发逐笔朴素累加。"""
    balances = {sku: p.initial_stock for sku, p in products.items()}
    for m in movements:
        if m.movement_type is MovementType.IN:
            balances[m.sku] += m.quantity
        elif m.movement_type is MovementType.OUT:
            balances[m.sku] -= m.quantity
        else:
            balances[m.sku] += m.quantity
    return balances


def brute_turnover(products, movements, balances, period_days, end_date, slow_days):
    """暴力周转：直接扫描原始流水列表推导每个指标。"""
    start = end_date - timedelta(days=period_days - 1)
    result = {}
    for sku, product in products.items():
        total_out = 0
        last_out = None
        for m in movements:
            if m.sku != sku or m.movement_type is not MovementType.OUT:
                continue
            if start <= m.day <= end_date:
                total_out += m.quantity
            if last_out is None or m.day > last_out:
                last_out = m.day
        daily = total_out / period_days
        avg_inv = (product.initial_stock + balances[sku]) / 2
        rate = total_out / avg_inv if avg_inv > 0 else 0.0
        days = period_days / rate if rate > 0 else math.inf
        since = (end_date - last_out).days if last_out is not None else None
        if balances[sku] > 0 and since is None:
            slow = period_days >= slow_days
        elif balances[sku] > 0 and since is not None:
            slow = since >= slow_days
        else:
            slow = False
        result[sku] = {
            "total_out": total_out,
            "daily_sales": daily,
            "average_inventory": avg_inv,
            "turnover_rate": rate,
            "turnover_days": days,
            "days_since_last_out": since,
            "is_slow_moving": slow,
        }
    return result


def brute_suggested_qty(balance, safety_stock, daily_sales, cycle_days):
    return max(0, math.ceil(daily_sales * cycle_days + safety_stock - balance))


def generate_case(seed):
    """按种子随机生成商品与合法流水（生成时用暴力余额保证不负库存）。"""
    rng = random.Random(seed)
    products = {}
    n_products = rng.randint(3, 8)
    for i in range(n_products):
        sku = f"SKU-{i:03d}"
        products[sku] = Product(
            sku=sku,
            name=f"商品{i}",
            safety_stock=rng.randint(0, 30),
            initial_stock=rng.randint(0, 120),
            unit_cost=round(rng.uniform(1, 300), 2),
        )
    skus = list(products)
    running = {sku: p.initial_stock for sku, p in products.items()}
    movements = []
    base = END - timedelta(days=90)
    for _ in range(rng.randint(20, 120)):
        sku = rng.choice(skus)
        day = base + timedelta(days=rng.randint(0, 90))
        kind = rng.choice([MovementType.IN, MovementType.OUT, MovementType.ADJUST])
        if kind is MovementType.IN:
            qty = rng.randint(1, 50)
        elif kind is MovementType.OUT:
            if running[sku] <= 0:
                continue
            qty = rng.randint(1, running[sku])
        else:
            qty = rng.randint(-10, 10)
            if qty == 0 or running[sku] + qty < 0:
                continue
        movement = Movement(sku, kind, qty, day)
        running[sku] += movement.delta
        movements.append(movement)
    return products, movements


class TestRandomOracle(unittest.TestCase):
    def test_balances_match_brute_force(self):
        for seed in range(30):
            products, movements = generate_case(seed)
            ledger = InventoryLedger(products)
            ledger.apply_many(movements)
            expected = brute_balances(products, movements)
            with self.subTest(seed=seed):
                self.assertEqual(ledger.balances(), expected)
                for sku in products:
                    self.assertEqual(ledger.balance(sku), expected[sku])

    def test_turnover_matches_brute_force(self):
        for seed in range(30):
            products, movements = generate_case(1000 + seed)
            ledger = InventoryLedger(products)
            ledger.apply_many(movements)
            balances = brute_balances(products, movements)
            expected = brute_turnover(
                products, movements, balances, PERIOD_DAYS, END, SLOW_DAYS
            )
            records = {
                r.sku: r
                for r in analyze_turnover(products, ledger, PERIOD_DAYS, END, SLOW_DAYS)
            }
            with self.subTest(seed=seed):
                self.assertEqual(set(records), set(expected))
                for sku, exp in expected.items():
                    rec = records[sku]
                    self.assertEqual(rec.total_out, exp["total_out"], sku)
                    self.assertAlmostEqual(rec.daily_sales, exp["daily_sales"], places=9, msg=sku)
                    self.assertAlmostEqual(
                        rec.average_inventory, exp["average_inventory"], places=9, msg=sku
                    )
                    self.assertAlmostEqual(rec.turnover_rate, exp["turnover_rate"], places=9, msg=sku)
                    if math.isinf(exp["turnover_days"]):
                        self.assertTrue(math.isinf(rec.turnover_days), sku)
                    else:
                        self.assertAlmostEqual(
                            rec.turnover_days, exp["turnover_days"], places=9, msg=sku
                        )
                    self.assertEqual(rec.days_since_last_out, exp["days_since_last_out"], sku)
                    self.assertEqual(rec.is_slow_moving, exp["is_slow_moving"], sku)

    def test_reorder_matches_brute_force(self):
        for seed in range(20):
            products, movements = generate_case(2000 + seed)
            ledger = InventoryLedger(products)
            ledger.apply_many(movements)
            balances = brute_balances(products, movements)
            turnover = brute_turnover(
                products, movements, balances, PERIOD_DAYS, END, SLOW_DAYS
            )
            suggestions = generate_reorder_suggestions(
                products, ledger, CYCLE_DAYS, PERIOD_DAYS, END, only_needed=False
            )
            by_sku = {s.sku: s for s in suggestions}
            with self.subTest(seed=seed):
                for sku, product in products.items():
                    expected_qty = brute_suggested_qty(
                        balances[sku],
                        product.safety_stock,
                        turnover[sku]["daily_sales"],
                        CYCLE_DAYS,
                    )
                    self.assertEqual(by_sku[sku].suggested_qty, expected_qty, sku)
                    self.assertEqual(by_sku[sku].balance, balances[sku], sku)


if __name__ == "__main__":
    unittest.main()
