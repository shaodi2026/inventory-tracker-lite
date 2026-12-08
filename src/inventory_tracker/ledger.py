"""出入库流水记账：入库 / 出库 / 调整，库存余额实时计算。

数量语义：
- 入库（IN）：quantity 必须 > 0，余额加 quantity；
- 出库（OUT）：quantity 必须 > 0，余额减 quantity；
- 调整（ADJUST）：quantity 为带符号增量（可正可负，不可为 0），余额加 quantity，
  用于盘点盈亏修正。

负库存策略：默认禁止（allow_negative=False），导致负库存的流水抛
NegativeStockError 且不记账；allow_negative=True 时允许记账，但每次
使余额为负的流水会被记入 anomalies 异常清单。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .importer import Product, validate_sku


class MovementType(Enum):
    IN = "in"
    OUT = "out"
    ADJUST = "adjust"


class NegativeStockError(ValueError):
    """流水将导致负库存时抛出（禁止负库存模式下）。"""


class UnknownSkuError(KeyError):
    """流水引用的 SKU 不在商品档案中时抛出。"""


@dataclass(frozen=True)
class Movement:
    """一条出入库流水。"""

    sku: str
    movement_type: MovementType
    quantity: int
    day: date
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "sku", validate_sku(self.sku))
        if self.movement_type in (MovementType.IN, MovementType.OUT):
            if self.quantity <= 0:
                raise ValueError(
                    f"{self.movement_type.value} 流水 quantity 必须 > 0，得到 {self.quantity}"
                )
        else:
            if self.quantity == 0:
                raise ValueError("adjust 流水 quantity 不能为 0")

    @property
    def delta(self) -> int:
        """本流水对库存余额的增量。"""
        if self.movement_type is MovementType.OUT:
            return -self.quantity
        return self.quantity


@dataclass(frozen=True)
class Anomaly:
    """一次负库存异常记录。"""

    movement: Movement
    balance_after: int
    reason: str


@dataclass
class InventoryLedger:
    """库存账本：以商品初始库存为起点，按流水实时维护余额。"""

    products: dict[str, Product]
    allow_negative: bool = False
    _balances: dict[str, int] = field(init=False)
    _movements: list[Movement] = field(init=False, default_factory=list)
    _anomalies: list[Anomaly] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        self._balances = {sku: p.initial_stock for sku, p in self.products.items()}

    def apply(self, movement: Movement) -> int:
        """记一笔流水，返回该 SKU 记账后的余额。"""
        if movement.sku not in self.products:
            raise UnknownSkuError(f"未知 SKU: {movement.sku}")
        new_balance = self._balances[movement.sku] + movement.delta
        if new_balance < 0:
            if not self.allow_negative:
                raise NegativeStockError(
                    f"{movement.sku} 库存不足：当前 {self._balances[movement.sku]}，"
                    f"本笔增量 {movement.delta}，将变为 {new_balance}"
                )
            self._anomalies.append(
                Anomaly(movement, new_balance, "流水导致负库存（标记异常模式）")
            )
        self._balances[movement.sku] = new_balance
        self._movements.append(movement)
        return new_balance

    def apply_many(self, movements: list[Movement]) -> None:
        """按顺序批量记账；中途失败时已记的流水保留（逐笔原子）。"""
        for movement in movements:
            self.apply(movement)

    def balance(self, sku: str) -> int:
        """查询单个 SKU 的当前余额。"""
        sku = validate_sku(sku)
        if sku not in self.products:
            raise UnknownSkuError(f"未知 SKU: {sku}")
        return self._balances[sku]

    def balances(self) -> dict[str, int]:
        """全部 SKU 的当前余额（副本）。"""
        return dict(self._balances)

    def movements(self, sku: str | None = None) -> list[Movement]:
        """流水列表（副本）；给出 sku 时只返回该商品的流水。"""
        if sku is None:
            return list(self._movements)
        sku = validate_sku(sku)
        return [m for m in self._movements if m.sku == sku]

    def anomalies(self) -> list[Anomaly]:
        """负库存异常清单（副本）。"""
        return list(self._anomalies)

    def total_out(self, sku: str, start: date, end: date) -> int:
        """某 SKU 在 [start, end] 闭区间内的出库总量。"""
        sku = validate_sku(sku)
        return sum(
            m.quantity
            for m in self._movements
            if m.sku == sku and m.movement_type is MovementType.OUT and start <= m.day <= end
        )

    def last_out_day(self, sku: str) -> date | None:
        """某 SKU 最近一次出库日期，从未出库返回 None。"""
        sku = validate_sku(sku)
        days = [
            m.day
            for m in self._movements
            if m.sku == sku and m.movement_type is MovementType.OUT
        ]
        return max(days) if days else None
