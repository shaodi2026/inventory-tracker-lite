"""基准：10,000 笔合成流水的记账 + 预警 + ABC + 补货计划 + 预测。

在仓库根目录运行：

    PYTHONPATH=src python3 benchmarks/bench.py
"""

import random
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from inventory_tracker.abc import classify_abc
from inventory_tracker.aging import analyze_aging
from inventory_tracker.alerts import low_stock_alerts
from inventory_tracker.analytics import analyze_turnover
from inventory_tracker.forecast import forecast_all
from inventory_tracker.importer import Product
from inventory_tracker.ledger import InventoryLedger, Movement, MovementType, NegativeStockError
from inventory_tracker.reorder import leadtime_alerts, plan_reorder
from inventory_tracker.report import generate_reorder_suggestions, render_markdown_report
from inventory_tracker.snapshot import diff_snapshots, take_snapshot

N_MOVEMENTS = 10_000
N_SKUS = 200
END = date(2026, 1, 30)
START = END - timedelta(days=364)


def generate() -> tuple[dict[str, Product], list[Movement]]:
    rng = random.Random(20261210)
    products = {
        f"SKU-{i:04d}": Product(f"SKU-{i:04d}", f"商品{i}", rng.randint(0, 50), 500, round(rng.uniform(1, 300), 2), "bench")
        for i in range(N_SKUS)
    }
    movements = []
    for _ in range(N_MOVEMENTS):
        sku = rng.choice(list(products))
        day = START + timedelta(days=rng.randrange(365))
        if rng.random() < 0.7:
            movements.append(Movement(sku, MovementType.OUT, rng.randint(1, 5), day))
        else:
            movements.append(Movement(sku, MovementType.IN, rng.randint(1, 20), day))
    return products, movements


def main() -> int:
    products, movements = generate()

    start = time.perf_counter()
    ledger = InventoryLedger(products)
    applied = skipped = 0
    for movement in movements:
        try:
            ledger.apply(movement)
            applied += 1
        except NegativeStockError:
            skipped += 1
    t_ledger = time.perf_counter() - start

    start = time.perf_counter()
    alerts = low_stock_alerts(products, ledger.balances())
    turnover = analyze_turnover(products, ledger, period_days=365, end_date=END)
    suggestions = generate_reorder_suggestions(products, ledger, cycle_days=14, period_days=365, end_date=END)
    report = render_markdown_report(alerts, turnover, suggestions, END)
    t_core = time.perf_counter() - start

    start = time.perf_counter()
    plans = plan_reorder(products, ledger, period_days=365, end_date=END)
    lead_alerts = leadtime_alerts(products, ledger, period_days=365, end_date=END)
    t_reorder = time.perf_counter() - start

    start = time.perf_counter()
    abc_records = classify_abc(products, ledger, period_days=365, end_date=END)
    aging = analyze_aging(products, ledger, period_days=365, end_date=END)
    t_classify = time.perf_counter() - start

    start = time.perf_counter()
    forecasts = forecast_all(ledger, sorted(products), period_days=365, end_date=END)
    snap1 = take_snapshot(products, ledger, END)
    snap2 = take_snapshot(products, ledger, END)
    diff = diff_snapshots(snap1, snap2)
    t_forecast = time.perf_counter() - start

    total = t_ledger + t_core + t_reorder + t_classify + t_forecast
    print(f"skus={N_SKUS} movements={N_MOVEMENTS} applied={applied} skipped_negative={skipped}")
    print(f"ledger_seconds={t_ledger:.3f}")
    print(f"core_report_seconds={t_core:.3f}")
    print(f"reorder_seconds={t_reorder:.3f}")
    print(f"abc_aging_seconds={t_classify:.3f}")
    print(f"forecast_snapshot_seconds={t_forecast:.3f}")
    print(f"total_seconds={total:.3f}")
    print(f"movements_per_second={applied / total:.0f}")
    print(f"alerts={len(alerts)} lead_alerts={len(lead_alerts)} plans={len(plans)} suggestions={len(suggestions)}")
    print(f"abc={len(abc_records)} aging={len(aging)} forecasts={len(forecasts)} report_chars={len(report)} diff_changes={diff.has_changes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
