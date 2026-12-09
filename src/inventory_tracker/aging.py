"""库龄分桶与死库存清单（v2）。

库龄以「距最近一次流水（任意类型）的天数」衡量；从未有过流水的商品
以观测窗口起点为参照（库龄 = period_days）。分桶：0-30 / 31-60 /
61-90 / 90+ 天。死库存判定：余额 > 0 且库龄 >= dead_days（默认 90）
且窗口内出库量为 0；清单按占用金额（余额 × 单价）降序排列，
直接回答「哪些货压着多少钱」。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .analytics import window_start
from .importer import Product
from .ledger import InventoryLedger

BUCKETS = ("0-30", "31-60", "61-90", "90+")
DEFAULT_DEAD_DAYS = 90


def bucket_for_age(age_days: int) -> str:
    """库龄天数 -> 分桶标签。"""
    if age_days < 0:
        raise ValueError(f"age_days 不能为负，得到 {age_days}")
    if age_days <= 30:
        return "0-30"
    if age_days <= 60:
        return "31-60"
    if age_days <= 90:
        return "61-90"
    return "90+"


@dataclass(frozen=True)
class AgingRecord:
    sku: str
    name: str
    balance: int
    age_days: int
    bucket: str
    last_movement_day: date | None
    unit_cost: float
    tied_value: float  # 余额 × 单价
    is_dead: bool


@dataclass(frozen=True)
class AgingSummary:
    bucket_counts: dict[str, int]
    bucket_value: dict[str, float]
    total_value: float
    dead_count: int
    dead_value: float


def last_movement_day(ledger: InventoryLedger, sku: str) -> date | None:
    """某 SKU 最近一次任意流水的日期；无流水返回 None。"""
    days = [m.day for m in ledger.movements(sku)]
    return max(days) if days else None


def analyze_aging(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    dead_days: int = DEFAULT_DEAD_DAYS,
) -> list[AgingRecord]:
    """全部商品的库龄分析，按占用金额降序排列。

    无流水商品的库龄记为 period_days（至少已在库一个观测窗口）。
    未来日期的流水（day > end_date）按库龄 0 处理。
    """
    if dead_days <= 0:
        raise ValueError(f"dead_days 必须 > 0，得到 {dead_days}")
    start = window_start(end_date, period_days)
    records: list[AgingRecord] = []
    for sku, product in products.items():
        balance = ledger.balance(sku)
        last_day = last_movement_day(ledger, sku)
        if last_day is None:
            age = period_days
        else:
            age = max(0, (end_date - last_day).days)
        out_qty = ledger.total_out(sku, start, end_date)
        is_dead = balance > 0 and age >= dead_days and out_qty == 0
        records.append(
            AgingRecord(
                sku=sku,
                name=product.name,
                balance=balance,
                age_days=age,
                bucket=bucket_for_age(age),
                last_movement_day=last_day,
                unit_cost=product.unit_cost,
                tied_value=round(balance * product.unit_cost, 2),
                is_dead=is_dead,
            )
        )
    records.sort(key=lambda r: (-r.tied_value, r.sku))
    return records


def dead_stock(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    dead_days: int = DEFAULT_DEAD_DAYS,
) -> list[AgingRecord]:
    """只返回死库存（余额 > 0、库龄达标、窗口内零出库）。"""
    return [r for r in analyze_aging(products, ledger, period_days, end_date, dead_days) if r.is_dead]


def summarize_aging(records: list[AgingRecord]) -> AgingSummary:
    """按桶汇总商品数与占用金额，并汇总死库存。"""
    counts = {bucket: 0 for bucket in BUCKETS}
    values = {bucket: 0.0 for bucket in BUCKETS}
    for record in records:
        counts[record.bucket] += 1
        values[record.bucket] += record.tied_value
    dead = [r for r in records if r.is_dead]
    return AgingSummary(
        bucket_counts=counts,
        bucket_value={b: round(v, 2) for b, v in values.items()},
        total_value=round(sum(values.values()), 2),
        dead_count=len(dead),
        dead_value=round(sum(r.tied_value for r in dead), 2),
    )


def aging_share(summary: AgingSummary, bucket: str) -> float | None:
    """某桶占用金额占总占用金额的比例；总为 0 返回 None。"""
    if bucket not in BUCKETS:
        raise ValueError(f"未知分桶: {bucket!r}，须为 {BUCKETS} 之一")
    if summary.total_value <= 0:
        return None
    return summary.bucket_value[bucket] / summary.total_value
