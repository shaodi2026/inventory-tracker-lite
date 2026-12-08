"""低库存预警：按安全库存阈值分级。

分级规则（safety_stock > 0 时）：
- 余额 <= 0：OUT_OF_STOCK（缺货）；
- 余额 <= 安全库存 × 0.5：CRITICAL（严重）；
- 余额 <= 安全库存：WARNING（预警）；
- 其余：OK（正常）。

safety_stock == 0 表示未设安全库存，此时一律 OK（无阈值可比）。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .importer import Product

CRITICAL_RATIO = 0.5


class AlertLevel(Enum):
    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"
    OUT_OF_STOCK = "out_of_stock"

    @property
    def severity(self) -> int:
        """严重度数值，越大越严重，用于排序。"""
        return {
            AlertLevel.OK: 0,
            AlertLevel.WARNING: 1,
            AlertLevel.CRITICAL: 2,
            AlertLevel.OUT_OF_STOCK: 3,
        }[self]


@dataclass(frozen=True)
class StockAlert:
    """单个商品的库存预警结果。"""

    sku: str
    name: str
    balance: int
    safety_stock: int
    level: AlertLevel

    @property
    def shortage(self) -> int:
        """距安全库存的缺口（未达安全库存时为正数）。"""
        return max(0, self.safety_stock - self.balance)


def evaluate_level(balance: int, safety_stock: int) -> AlertLevel:
    """按余额与安全库存判定预警等级。"""
    if safety_stock <= 0:
        return AlertLevel.OK
    if balance <= 0:
        return AlertLevel.OUT_OF_STOCK
    if balance <= safety_stock * CRITICAL_RATIO:
        return AlertLevel.CRITICAL
    if balance <= safety_stock:
        return AlertLevel.WARNING
    return AlertLevel.OK


def evaluate_alerts(
    products: dict[str, Product], balances: dict[str, int]
) -> list[StockAlert]:
    """评估全部商品的预警等级，按严重度降序、SKU 升序排列。"""
    alerts = [
        StockAlert(
            sku=sku,
            name=product.name,
            balance=balances.get(sku, 0),
            safety_stock=product.safety_stock,
            level=evaluate_level(balances.get(sku, 0), product.safety_stock),
        )
        for sku, product in products.items()
    ]
    alerts.sort(key=lambda a: (-a.level.severity, a.sku))
    return alerts


def low_stock_alerts(
    products: dict[str, Product], balances: dict[str, int]
) -> list[StockAlert]:
    """只返回非 OK 的预警（即需要关注的低库存商品）。"""
    return [a for a in evaluate_alerts(products, balances) if a.level is not AlertLevel.OK]
