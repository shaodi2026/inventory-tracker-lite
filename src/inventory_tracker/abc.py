"""ABC 分类：按年使用金额（年出库量 × 单价）分级（v2）。

默认分级（按累计金额占比）：A 类为累计占比 80% 以内的头部商品，
B 类为累计占比 95% 以内的中部商品，其余为 C 类。切分点可配置；
分级以「本商品之前的累计占比」判定（跨界商品计入上一档，头部
商品恒为 A）：累计前占比 < a_cutoff 归 A，< b_cutoff 归 B，否则 C。
年使用金额为 0 的商品一律归 C。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from .analytics import window_start
from .importer import Product
from .ledger import InventoryLedger


class AbcClass(Enum):
    A = "A"
    B = "B"
    C = "C"


@dataclass(frozen=True)
class AbcRecord:
    sku: str
    name: str
    annual_usage: float  # 年化出库量
    unit_cost: float
    annual_value: float
    value_share: float  # 占总金额比例（总为 0 时为 0）
    cumulative_share: float
    abc_class: AbcClass
    balance: int
    stock_value: float  # 余额 × 单价


@dataclass(frozen=True)
class AbcSummary:
    total_value: float
    counts: dict[AbcClass, int]
    value_by_class: dict[AbcClass, float]
    share_by_class: dict[AbcClass, float]


def classify_abc(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    a_cutoff: float = 0.80,
    b_cutoff: float = 0.95,
) -> list[AbcRecord]:
    """按年使用金额降序分级（同额按 SKU 升序保证确定性）。"""
    if not 0.0 < a_cutoff < b_cutoff <= 1.0:
        raise ValueError(f"须满足 0 < a_cutoff < b_cutoff <= 1，得到 a={a_cutoff}, b={b_cutoff}")
    start = window_start(end_date, period_days)
    raw: list[tuple[str, Product, float, float, int]] = []
    for sku, product in products.items():
        out_qty = ledger.total_out(sku, start, end_date)
        annual_usage = out_qty * 365 / period_days
        annual_value = annual_usage * product.unit_cost
        raw.append((sku, product, annual_usage, annual_value, ledger.balance(sku)))
    raw.sort(key=lambda item: (-item[3], item[0]))
    total_value = sum(item[3] for item in raw)
    records: list[AbcRecord] = []
    cumulative = 0.0
    for sku, product, annual_usage, annual_value, balance in raw:
        share = annual_value / total_value if total_value > 0 else 0.0
        cumulative_before = cumulative
        cumulative += share
        if annual_value <= 0 or total_value <= 0:
            abc_class = AbcClass.C
        elif cumulative_before < a_cutoff:
            abc_class = AbcClass.A
        elif cumulative_before < b_cutoff:
            abc_class = AbcClass.B
        else:
            abc_class = AbcClass.C
        records.append(
            AbcRecord(
                sku=sku,
                name=product.name,
                annual_usage=round(annual_usage, 2),
                unit_cost=product.unit_cost,
                annual_value=round(annual_value, 2),
                value_share=round(share, 6),
                cumulative_share=round(cumulative, 6),
                abc_class=abc_class,
                balance=balance,
                stock_value=round(balance * product.unit_cost, 2),
            )
        )
    return records


def summarize_abc(records: list[AbcRecord]) -> AbcSummary:
    """汇总每档的商品数与金额占比。"""
    total = sum(r.annual_value for r in records)
    counts: dict[AbcClass, int] = {c: 0 for c in AbcClass}
    values: dict[AbcClass, float] = {c: 0.0 for c in AbcClass}
    for record in records:
        counts[record.abc_class] += 1
        values[record.abc_class] += record.annual_value
    shares = {c: (values[c] / total if total > 0 else 0.0) for c in AbcClass}
    return AbcSummary(
        total_value=round(total, 2),
        counts=counts,
        value_by_class={c: round(v, 2) for c, v in values.items()},
        share_by_class={c: round(s, 6) for c, s in shares.items()},
    )


def class_of(records: list[AbcRecord], sku: str) -> AbcClass | None:
    """查询某 SKU 的分级，未找到返回 None。"""
    for record in records:
        if record.sku == sku:
            return record.abc_class
    return None


def top_by_value(records: list[AbcRecord], n: int) -> list[AbcRecord]:
    """年使用金额最高的前 n 个商品。"""
    if n < 0:
        raise ValueError(f"n 不能为负，得到 {n}")
    return records[:n]


def review_cadence_days(abc_class: AbcClass) -> int:
    """建议盘点周期：A 类勤盘、C 类粗放（天）。"""
    return {AbcClass.A: 7, AbcClass.B: 30, AbcClass.C: 90}[abc_class]
