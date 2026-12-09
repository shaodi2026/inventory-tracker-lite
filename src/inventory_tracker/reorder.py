"""补货点与 EOQ 计算、安全库存与交期预警（v2）。

公式（经典库存模型）：
- 安全库存 = z × 日需求标准差 × sqrt(交期天数)，z 由目标服务水平经
  正态分布逆 CDF 求得（statistics.NormalDist，标准库）；
- 补货点 ROP = 日均需求 × 交期天数 + 安全库存；
- EOQ = sqrt(2 × 年需求 × 单次订货成本 / 单位年持有成本)；
- 年总成本 = 年需求×单价 + (年需求/EOQ)×订货成本 + (EOQ/2)×持有成本。

交期预警按「现有库存可覆盖天数 vs 交期」分级：覆盖 < 交期×0.5 为
CRITICAL，覆盖 < 交期为 WARNING，余额 0 为 OUT_OF_STOCK。
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date

from .alerts import AlertLevel
from .analytics import window_start
from .importer import Product
from .ledger import InventoryLedger

_NORMAL = statistics.NormalDist()


def z_for_service_level(service_level: float) -> float:
    """服务水平（0-1）对应的 z 值；服务水平须在 (0, 1) 内。"""
    if not 0.0 < service_level < 1.0:
        raise ValueError(f"service_level 必须在 (0, 1) 内，得到 {service_level}")
    return _NORMAL.inv_cdf(service_level)


def safety_stock(demand_stddev: float, lead_time_days: float, service_level: float = 0.95) -> float:
    """安全库存 = z × σ × sqrt(L)。"""
    if demand_stddev < 0:
        raise ValueError(f"demand_stddev 不能为负，得到 {demand_stddev}")
    if lead_time_days < 0:
        raise ValueError(f"lead_time_days 不能为负，得到 {lead_time_days}")
    return z_for_service_level(service_level) * demand_stddev * math.sqrt(lead_time_days)


def reorder_point(daily_demand: float, lead_time_days: float, safety: float = 0.0) -> float:
    """补货点 = 日均需求 × 交期 + 安全库存。"""
    if daily_demand < 0:
        raise ValueError(f"daily_demand 不能为负，得到 {daily_demand}")
    if lead_time_days < 0:
        raise ValueError(f"lead_time_days 不能为负，得到 {lead_time_days}")
    if safety < 0:
        raise ValueError(f"safety 不能为负，得到 {safety}")
    return daily_demand * lead_time_days + safety


def economic_order_quantity(annual_demand: float, order_cost: float, holding_cost: float) -> float:
    """EOQ = sqrt(2DS/H)。年需求为 0 时返回 0。"""
    if annual_demand < 0:
        raise ValueError(f"annual_demand 不能为负，得到 {annual_demand}")
    if order_cost < 0:
        raise ValueError(f"order_cost 不能为负，得到 {order_cost}")
    if holding_cost <= 0:
        raise ValueError(f"holding_cost 必须 > 0，得到 {holding_cost}")
    if annual_demand == 0 or order_cost == 0:
        return 0.0
    return math.sqrt(2 * annual_demand * order_cost / holding_cost)


def annual_total_cost(
    annual_demand: float,
    order_qty: float,
    order_cost: float,
    holding_cost: float,
    unit_cost: float = 0.0,
) -> float:
    """给定订货批量下的年总成本（采购 + 订货 + 持有）。"""
    if order_qty <= 0:
        raise ValueError(f"order_qty 必须 > 0，得到 {order_qty}")
    if annual_demand < 0 or order_cost < 0 or holding_cost < 0 or unit_cost < 0:
        raise ValueError("成本与需求参数不能为负")
    purchase = annual_demand * unit_cost
    ordering = (annual_demand / order_qty) * order_cost if annual_demand > 0 else 0.0
    holding = (order_qty / 2) * holding_cost
    return purchase + ordering + holding


@dataclass(frozen=True)
class ReorderPlan:
    """单个商品的补货点 / EOQ 计划。"""

    sku: str
    name: str
    balance: int
    daily_demand: float
    demand_stddev: float
    lead_time_days: float
    safety_stock: float
    reorder_point: float
    eoq: float
    needs_reorder: bool
    suggested_order_qty: int
    days_of_cover: float  # 现有库存可覆盖天数（需求 0 时为 inf）
    annual_cost_at_eoq: float


def daily_demand_stats(
    ledger: InventoryLedger, sku: str, period_days: int, end_date: date
) -> tuple[float, float]:
    """窗口内逐日出库量的 (均值, 标准差)；无出库日计 0。"""
    start = window_start(end_date, period_days)
    daily: dict[date, int] = {}
    for movement in ledger.movements(sku):
        if movement.movement_type.value == "out" and start <= movement.day <= end_date:
            daily[movement.day] = daily.get(movement.day, 0) + movement.quantity
    values = [float(daily.get(start.fromordinal(start.toordinal() + offset), 0)) for offset in range(period_days)]
    mean = statistics.fmean(values)
    stdev = statistics.pstdev(values) if period_days > 1 else 0.0
    return mean, stdev


def plan_reorder(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    lead_time_days: float = 7.0,
    service_level: float = 0.95,
    order_cost: float = 50.0,
    holding_rate: float = 0.25,
) -> list[ReorderPlan]:
    """为全部商品生成补货计划，按「是否需补货」优先、覆盖天数升序排列。

    holding_cost 取 unit_cost × holding_rate（年持有成本率）；unit_cost
    为 0 时持有成本退化为 1.0 以保证 EOQ 可算。
    """
    if holding_rate < 0:
        raise ValueError(f"holding_rate 不能为负，得到 {holding_rate}")
    plans: list[ReorderPlan] = []
    for sku, product in products.items():
        balance = ledger.balance(sku)
        mean, stdev = daily_demand_stats(ledger, sku, period_days, end_date)
        safety = safety_stock(stdev, lead_time_days, service_level)
        rop = reorder_point(mean, lead_time_days, safety)
        annual_demand = mean * 365
        holding_cost = product.unit_cost * holding_rate if product.unit_cost > 0 else 1.0
        eoq = economic_order_quantity(annual_demand, order_cost, holding_cost)
        needs = balance <= rop and annual_demand > 0
        suggested = 0
        if needs:
            suggested = max(1, math.ceil(eoq)) if eoq > 0 else max(1, math.ceil(rop - balance))
        cover = balance / mean if mean > 0 else math.inf
        cost_at_eoq = (
            annual_total_cost(annual_demand, eoq, order_cost, holding_cost, product.unit_cost)
            if eoq > 0
            else annual_demand * product.unit_cost
        )
        plans.append(
            ReorderPlan(
                sku=sku,
                name=product.name,
                balance=balance,
                daily_demand=round(mean, 4),
                demand_stddev=round(stdev, 4),
                lead_time_days=lead_time_days,
                safety_stock=round(safety, 2),
                reorder_point=round(rop, 2),
                eoq=round(eoq, 2),
                needs_reorder=needs,
                suggested_order_qty=suggested,
                days_of_cover=round(cover, 2) if math.isfinite(cover) else math.inf,
                annual_cost_at_eoq=round(cost_at_eoq, 2),
            )
        )
    plans.sort(key=lambda p: (not p.needs_reorder, p.days_of_cover, p.sku))
    return plans


@dataclass(frozen=True)
class LeadTimeAlert:
    """基于交期需求的低库存预警。"""

    sku: str
    name: str
    balance: int
    daily_demand: float
    lead_time_days: float
    lead_time_demand: float
    days_of_cover: float
    level: AlertLevel
    shortfall: int  # 距「交期需求+安全库存」的缺口（向上取整，不为负）


def evaluate_leadtime_level(balance: int, days_of_cover: float, lead_time_days: float) -> AlertLevel:
    """按覆盖天数与交期关系分级。"""
    if lead_time_days <= 0:
        raise ValueError(f"lead_time_days 必须 > 0，得到 {lead_time_days}")
    if balance <= 0:
        return AlertLevel.OUT_OF_STOCK
    if days_of_cover < lead_time_days * 0.5:
        return AlertLevel.CRITICAL
    if days_of_cover < lead_time_days:
        return AlertLevel.WARNING
    return AlertLevel.OK


def leadtime_alerts(
    products: dict[str, Product],
    ledger: InventoryLedger,
    period_days: int,
    end_date: date,
    lead_time_days: float = 7.0,
    service_level: float = 0.95,
    only_alerts: bool = True,
) -> list[LeadTimeAlert]:
    """交期预警清单，按严重度降序、覆盖天数升序排列。"""
    alerts: list[LeadTimeAlert] = []
    for sku, product in products.items():
        balance = ledger.balance(sku)
        mean, stdev = daily_demand_stats(ledger, sku, period_days, end_date)
        safety = safety_stock(stdev, lead_time_days, service_level)
        lead_demand = mean * lead_time_days
        cover = balance / mean if mean > 0 else math.inf
        level = evaluate_leadtime_level(balance, cover, lead_time_days)
        if mean == 0 and balance > 0:
            level = AlertLevel.OK
        shortfall = max(0, math.ceil(lead_demand + safety - balance))
        alerts.append(
            LeadTimeAlert(
                sku=sku,
                name=product.name,
                balance=balance,
                daily_demand=round(mean, 4),
                lead_time_days=lead_time_days,
                lead_time_demand=round(lead_demand, 2),
                days_of_cover=round(cover, 2) if math.isfinite(cover) else math.inf,
                level=level,
                shortfall=shortfall,
            )
        )
    if only_alerts:
        alerts = [a for a in alerts if a.level is not AlertLevel.OK]
    alerts.sort(key=lambda a: (-a.level.severity, a.days_of_cover, a.sku))
    return alerts
