"""多仓库存与调拨（v2）。

在单仓账本之上叠加仓库维度：每个 (仓库, SKU) 维护余额，调拨在
仓库间移动数量且严格守恒（调拨前后全仓总量不变）。入库/出库作用于
指定仓库；跨仓汇总给出 SKU 总量。所有数量校验与单仓账本一致：
入库/出库数量必须 > 0，调拨数量必须 > 0 且源仓余额充足（除非
allow_negative=True，此时负余额记入异常清单）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .importer import Product, validate_sku
from .ledger import NegativeStockError, UnknownSkuError


class UnknownWarehouseError(KeyError):
    """引用了未注册仓库时抛出。"""


@dataclass(frozen=True)
class Transfer:
    """一笔仓库间调拨记录。"""

    sku: str
    from_warehouse: str
    to_warehouse: str
    quantity: int
    day: date
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "sku", validate_sku(self.sku))
        if self.quantity <= 0:
            raise ValueError(f"调拨 quantity 必须 > 0，得到 {self.quantity}")
        if self.from_warehouse == self.to_warehouse:
            raise ValueError("调拨源仓与目标仓不能相同")


@dataclass(frozen=True)
class WarehouseAnomaly:
    sku: str
    warehouse: str
    balance_after: int
    reason: str


@dataclass
class MultiWarehouse:
    """多仓库存：商品档案 + 仓库集合 + (仓库, SKU) 余额矩阵。"""

    products: dict[str, Product]
    warehouses: tuple[str, ...]
    allow_negative: bool = False
    _balances: dict[tuple[str, str], int] = field(init=False, default_factory=dict)
    _transfers: list[Transfer] = field(init=False, default_factory=list)
    _anomalies: list[WarehouseAnomaly] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        if not self.warehouses:
            raise ValueError("至少需要一个仓库")
        if len(set(self.warehouses)) != len(self.warehouses):
            raise ValueError(f"仓库名不能重复: {self.warehouses}")
        for name in self.warehouses:
            if not name.strip():
                raise ValueError("仓库名不能为空")
        first = self.warehouses[0]
        for sku, product in self.products.items():
            for warehouse in self.warehouses:
                self._balances[(warehouse, sku)] = product.initial_stock if warehouse == first else 0

    def _check(self, warehouse: str, sku: str) -> str:
        sku = validate_sku(sku)
        if warehouse not in self.warehouses:
            raise UnknownWarehouseError(f"未知仓库: {warehouse}")
        if sku not in self.products:
            raise UnknownSkuError(f"未知 SKU: {sku}")
        return sku

    def _apply_delta(self, warehouse: str, sku: str, delta: int, reason: str) -> int:
        new_balance = self._balances[(warehouse, sku)] + delta
        if new_balance < 0:
            if not self.allow_negative:
                raise NegativeStockError(
                    f"{warehouse} 的 {sku} 库存不足：当前 {self._balances[(warehouse, sku)]}，"
                    f"本笔增量 {delta}，将变为 {new_balance}"
                )
            self._anomalies.append(WarehouseAnomaly(sku, warehouse, new_balance, reason))
        self._balances[(warehouse, sku)] = new_balance
        return new_balance

    def stock_in(self, warehouse: str, sku: str, quantity: int) -> int:
        """指定仓库入库，返回该仓记账后余额。"""
        sku = self._check(warehouse, sku)
        if quantity <= 0:
            raise ValueError(f"入库 quantity 必须 > 0，得到 {quantity}")
        return self._apply_delta(warehouse, sku, quantity, "入库")

    def stock_out(self, warehouse: str, sku: str, quantity: int) -> int:
        """指定仓库出库，返回该仓记账后余额。"""
        sku = self._check(warehouse, sku)
        if quantity <= 0:
            raise ValueError(f"出库 quantity 必须 > 0，得到 {quantity}")
        return self._apply_delta(warehouse, sku, -quantity, "出库导致负库存")

    def transfer(self, transfer: Transfer) -> tuple[int, int]:
        """执行调拨，返回 (源仓余额, 目标仓余额)。总量守恒。"""
        sku = self._check(transfer.from_warehouse, transfer.sku)
        self._check(transfer.to_warehouse, sku)
        source_after = self._apply_delta(
            transfer.from_warehouse, sku, -transfer.quantity, "调拨导致源仓负库存"
        )
        target_after = self._balances[(transfer.to_warehouse, sku)] + transfer.quantity
        self._balances[(transfer.to_warehouse, sku)] = target_after
        self._transfers.append(transfer)
        return source_after, target_after

    def balance(self, warehouse: str, sku: str) -> int:
        """单仓单 SKU 余额。"""
        sku = self._check(warehouse, sku)
        return self._balances[(warehouse, sku)]

    def total_balance(self, sku: str) -> int:
        """某 SKU 的全仓总量。"""
        sku = validate_sku(sku)
        if sku not in self.products:
            raise UnknownSkuError(f"未知 SKU: {sku}")
        return sum(self._balances[(w, sku)] for w in self.warehouses)

    def totals(self) -> dict[str, int]:
        """全部 SKU 的全仓总量。"""
        return {sku: self.total_balance(sku) for sku in self.products}

    def warehouse_balances(self, warehouse: str) -> dict[str, int]:
        """某仓库全部 SKU 的余额。"""
        if warehouse not in self.warehouses:
            raise UnknownWarehouseError(f"未知仓库: {warehouse}")
        return {sku: self._balances[(warehouse, sku)] for sku in self.products}

    def matrix(self) -> dict[str, dict[str, int]]:
        """{仓库: {SKU: 余额}} 全矩阵副本。"""
        return {w: self.warehouse_balances(w) for w in self.warehouses}

    def transfers(self, sku: str | None = None) -> list[Transfer]:
        """调拨记录（副本）；给出 sku 时只返回该商品的。"""
        if sku is None:
            return list(self._transfers)
        sku = validate_sku(sku)
        return [t for t in self._transfers if t.sku == sku]

    def anomalies(self) -> list[WarehouseAnomaly]:
        return list(self._anomalies)

    def warehouses_holding(self, sku: str) -> list[str]:
        """持有某 SKU（余额 > 0）的仓库列表。"""
        sku = validate_sku(sku)
        if sku not in self.products:
            raise UnknownSkuError(f"未知 SKU: {sku}")
        return [w for w in self.warehouses if self._balances[(w, sku)] > 0]

    def suggest_transfer_source(self, sku: str, target_warehouse: str, needed: int) -> str | None:
        """为目标仓找一个余额最充足的调拨源仓；无仓可供返回 None。"""
        sku = self._check(target_warehouse, sku)
        if needed <= 0:
            raise ValueError(f"needed 必须 > 0，得到 {needed}")
        candidates = [
            (self._balances[(w, sku)], w)
            for w in self.warehouses
            if w != target_warehouse and self._balances[(w, sku)] >= needed
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda item: (-item[0], item[1]))
        return candidates[0][1]
