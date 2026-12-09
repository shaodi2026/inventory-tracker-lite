"""盘点差异报告（v2）：账面 vs 实盘、损耗金额与准确率。

输入为 {SKU: 实盘数量}；未盘到的 SKU 记为 missing（未盘），
盘到未知 SKU 单独列出（unknown），两者都不静默吞掉。差异 = 实盘 -
账面；损耗金额 = 负差异绝对值 × 单价；盘盈金额同理单列。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .importer import Product, validate_sku
from .ledger import InventoryLedger, Movement, MovementType


@dataclass(frozen=True)
class CountVariance:
    sku: str
    name: str
    expected: int
    counted: int | None  # None = 未盘
    variance: int | None  # counted - expected
    variance_value: float  # variance × unit_cost（未盘记 0）
    status: str  # match / shortage / surplus / missing


@dataclass(frozen=True)
class CycleCountReport:
    count_date: date
    rows: tuple[CountVariance, ...]
    unknown_skus: tuple[str, ...]
    matched: int
    shortages: int
    surpluses: int
    missing: int
    shrinkage_units: int
    shrinkage_value: float
    surplus_value: float
    accuracy_rate: float | None  # matched / counted SKUs

    @property
    def counted_skus(self) -> int:
        return self.matched + self.shortages + self.surpluses


def run_cycle_count(
    products: dict[str, Product],
    ledger: InventoryLedger,
    counted: dict[str, int],
    count_date: date,
) -> CycleCountReport:
    """生成盘点差异报告（只报告，不改账）。"""
    normalized: dict[str, int] = {}
    unknown: list[str] = []
    for raw_sku, qty in counted.items():
        if qty < 0:
            raise ValueError(f"实盘数量不能为负: {raw_sku}={qty}")
        try:
            sku = validate_sku(raw_sku)
        except ValueError:
            unknown.append(raw_sku)
            continue
        if sku not in products:
            unknown.append(sku)
            continue
        if sku in normalized:
            raise ValueError(f"SKU 重复盘点: {sku}")
        normalized[sku] = qty

    rows: list[CountVariance] = []
    matched = shortages = surpluses = missing = 0
    shrinkage_units = 0
    shrinkage_value = 0.0
    surplus_value = 0.0
    for sku, product in sorted(products.items()):
        expected = ledger.balance(sku)
        if sku not in normalized:
            missing += 1
            rows.append(CountVariance(sku, product.name, expected, None, None, 0.0, "missing"))
            continue
        actual = normalized[sku]
        variance = actual - expected
        value = round(variance * product.unit_cost, 2)
        if variance == 0:
            matched += 1
            status = "match"
        elif variance < 0:
            shortages += 1
            shrinkage_units += -variance
            shrinkage_value += -value
            status = "shortage"
        else:
            surpluses += 1
            surplus_value += value
            status = "surplus"
        rows.append(CountVariance(sku, product.name, expected, actual, variance, value, status))

    counted_total = matched + shortages + surpluses
    accuracy = matched / counted_total if counted_total > 0 else None
    return CycleCountReport(
        count_date=count_date,
        rows=tuple(rows),
        unknown_skus=tuple(sorted(set(unknown))),
        matched=matched,
        shortages=shortages,
        surpluses=surpluses,
        missing=missing,
        shrinkage_units=shrinkage_units,
        shrinkage_value=round(shrinkage_value, 2),
        surplus_value=round(surplus_value, 2),
        accuracy_rate=accuracy,
    )


def adjustment_movements(report: CycleCountReport) -> list[Movement]:
    """把差异转成 ADJUST 流水（调用方决定是否记账）。"""
    movements: list[Movement] = []
    for row in report.rows:
        if row.variance:
            movements.append(
                Movement(
                    sku=row.sku,
                    movement_type=MovementType.ADJUST,
                    quantity=row.variance,
                    day=report.count_date,
                    note="盘点调整",
                )
            )
    return movements


def apply_cycle_count(ledger: InventoryLedger, report: CycleCountReport) -> int:
    """把盘点差异记账，返回记账笔数。"""
    movements = adjustment_movements(report)
    ledger.apply_many(movements)
    return len(movements)


def worst_variances(report: CycleCountReport, n: int = 5) -> list[CountVariance]:
    """按差异金额绝对值降序的前 n 行（未盘行不参与）。"""
    if n < 0:
        raise ValueError(f"n 不能为负，得到 {n}")
    counted_rows = [r for r in report.rows if r.variance is not None]
    counted_rows.sort(key=lambda r: (-abs(r.variance_value), r.sku))
    return counted_rows[:n]
