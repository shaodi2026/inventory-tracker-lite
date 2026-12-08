"""周转率与滞销分析。

口径（观测窗口为 [end_date - period_days + 1, end_date]，共 period_days 天）：
- 日均销量 = 窗口内出库总量 / period_days；
- 平均库存 = (初始库存 + 当前余额) / 2（两点平均，轻量口径）；
- 周转率 = 窗口内出库总量 / 平均库存（平均库存为 0 时记 0）；
- 周转天数 = period_days / 周转率（周转率为 0 时记 math.inf）；
- 滞销判定：余额 > 0 且（从未出库且 period_days >= slow_days，
  或距上次出库天数 >= slow_days）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from .importer import Product
from .ledger import InventoryLedger

DEFAULT_SLOW_DAYS = 30


@dataclass(frozen=True)
class TurnoverRecord:
    """单个商品的周转分析结果。"""

    sku: str
    name: str
    balance: int
    total_out: int
    daily_sales: float
    average_inventory: float
    turnover_rate: float
    turnover_days: float
    days_since_last_out: int | None
    is_slow_moving: bool


def window_start(end_date: date, period_days: int) -> date:
    """观测窗口起始日（含），窗口共 period_days 天。"""
    if period_days <= 0:
        raise ValueError(f"period_days 必须 > 0，得到 {period_days}")
    return end_date - timedelta(days=period_days - 1)


def analyze_turnover(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    slow_days: int = DEFAULT_SLOW_DAYS,
) -> list[TurnoverRecord]:
    """对全部商品做周转与滞销分析，按周转天数降序（慢的在前）。"""
    if slow_days <= 0:
        raise ValueError(f"slow_days 必须 > 0，得到 {slow_days}")
    start = window_start(end_date, period_days)
    records: list[TurnoverRecord] = []
    for sku, product in products.items():
        balance = ledger.balance(sku)
        total_out = ledger.total_out(sku, start, end_date)
        daily_sales = total_out / period_days
        average_inventory = (product.initial_stock + balance) / 2
        turnover_rate = total_out / average_inventory if average_inventory > 0 else 0.0
        turnover_days = period_days / turnover_rate if turnover_rate > 0 else math.inf
        last_out = ledger.last_out_day(sku)
        days_since = (end_date - last_out).days if last_out is not None else None
        if balance > 0 and days_since is None:
            is_slow = period_days >= slow_days
        elif balance > 0 and days_since is not None:
            is_slow = days_since >= slow_days
        else:
            is_slow = False
        records.append(
            TurnoverRecord(
                sku=sku,
                name=product.name,
                balance=balance,
                total_out=total_out,
                daily_sales=daily_sales,
                average_inventory=average_inventory,
                turnover_rate=turnover_rate,
                turnover_days=turnover_days,
                days_since_last_out=days_since,
                is_slow_moving=is_slow,
            )
        )
    records.sort(key=lambda r: (-r.turnover_days, r.sku))
    return records


def identify_slow_moving(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    slow_days: int = DEFAULT_SLOW_DAYS,
) -> list[TurnoverRecord]:
    """只返回被判定为滞销的商品记录。"""
    return [
        r
        for r in analyze_turnover(products, ledger, period_days, end_date, slow_days)
        if r.is_slow_moving
    ]
