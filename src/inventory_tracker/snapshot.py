"""JSON 快照与差异、流水 CSV 导入（v2）。

快照把某一时刻的余额矩阵与商品档案序列化为 JSON，可落盘归档；
diff 比较两份快照，给出新增/移除 SKU、余额变化与总价值变化。
流水 CSV 导入沿用商品导入的口径：坏行不中断，逐行报告行号与原因，
好行照常导入。

流水 CSV 格式（表头必填，列顺序不限）：
    sku,type,quantity,day,note
type 取值 in/out/adjust，day 为 YYYY-MM-DD。
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .importer import ImportError_, Product, validate_sku
from .ledger import InventoryLedger, Movement, MovementType

SNAPSHOT_VERSION = 1


@dataclass(frozen=True)
class Snapshot:
    taken_on: date
    balances: dict[str, int]
    products: dict[str, Product]
    total_units: int
    total_value: float

    def to_dict(self) -> dict[str, object]:
        return {
            "version": SNAPSHOT_VERSION,
            "taken_on": self.taken_on.isoformat(),
            "balances": dict(sorted(self.balances.items())),
            "products": {
                sku: {
                    "name": p.name,
                    "safety_stock": p.safety_stock,
                    "initial_stock": p.initial_stock,
                    "unit_cost": p.unit_cost,
                    "category": p.category,
                }
                for sku, p in sorted(self.products.items())
            },
            "total_units": self.total_units,
            "total_value": self.total_value,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)


def take_snapshot(
    products: dict[str, Product], ledger: InventoryLedger, taken_on: date
) -> Snapshot:
    """从账本当前状态生成快照。"""
    balances = ledger.balances()
    total_units = sum(balances.values())
    total_value = round(sum(balances[sku] * products[sku].unit_cost for sku in balances), 2)
    return Snapshot(
        taken_on=taken_on,
        balances=balances,
        products=dict(products),
        total_units=total_units,
        total_value=total_value,
    )


def snapshot_from_json(text: str) -> Snapshot:
    """从 JSON 文本还原快照；格式不合法抛 ValueError。"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"快照 JSON 解析失败: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != SNAPSHOT_VERSION:
        raise ValueError("快照版本不匹配或格式不合法")
    try:
        taken_on = date.fromisoformat(str(data["taken_on"]))
        balances = {validate_sku(str(k)): int(v) for k, v in dict(data["balances"]).items()}
        products: dict[str, Product] = {}
        for raw_sku, raw in dict(data["products"]).items():
            sku = validate_sku(str(raw_sku))
            info = dict(raw)  # type: ignore[arg-type]
            products[sku] = Product(
                sku=sku,
                name=str(info["name"]),
                safety_stock=int(info.get("safety_stock", 0)),
                initial_stock=int(info.get("initial_stock", 0)),
                unit_cost=float(info.get("unit_cost", 0.0)),
                category=str(info.get("category", "")),
            )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"快照字段不合法: {exc}") from exc
    total_units = sum(balances.values())
    total_value = round(sum(balances[sku] * products[sku].unit_cost for sku in balances if sku in products), 2)
    return Snapshot(taken_on, balances, products, total_units, total_value)


def write_snapshot(path: str | Path, snapshot: Snapshot) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(snapshot.to_json() + "\n", encoding="utf-8")
    return target


def read_snapshot(path: str | Path) -> Snapshot:
    return snapshot_from_json(Path(path).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class SnapshotDiff:
    added_skus: tuple[str, ...]
    removed_skus: tuple[str, ...]
    changed: tuple[tuple[str, int, int, int], ...]  # (sku, before, after, delta)
    unchanged: tuple[str, ...]
    units_delta: int
    value_delta: float

    @property
    def has_changes(self) -> bool:
        return bool(self.added_skus or self.removed_skus or self.changed)


def diff_snapshots(before: Snapshot, after: Snapshot) -> SnapshotDiff:
    """比较两份快照：SKU 增减、余额变化与总量/总价值变化。"""
    before_skus = set(before.balances)
    after_skus = set(after.balances)
    added = tuple(sorted(after_skus - before_skus))
    removed = tuple(sorted(before_skus - after_skus))
    changed: list[tuple[str, int, int, int]] = []
    unchanged: list[str] = []
    for sku in sorted(before_skus & after_skus):
        b, a = before.balances[sku], after.balances[sku]
        if a != b:
            changed.append((sku, b, a, a - b))
        else:
            unchanged.append(sku)
    return SnapshotDiff(
        added_skus=added,
        removed_skus=removed,
        changed=tuple(changed),
        unchanged=tuple(unchanged),
        units_delta=after.total_units - before.total_units,
        value_delta=round(after.total_value - before.total_value, 2),
    )


@dataclass
class MovementImportResult:
    movements: list[Movement]
    errors: list[ImportError_]

    @property
    def ok(self) -> bool:
        return not self.errors


def import_movements_csv_text(text: str) -> MovementImportResult:
    """导入流水 CSV；坏行收集行号与原因，好行照常导入。"""
    movements: list[Movement] = []
    errors: list[ImportError_] = []
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        errors.append(ImportError_(1, "", "CSV 缺少表头"))
        return MovementImportResult(movements, errors)
    headers = {h.strip().lower() for h in reader.fieldnames if h}
    missing = [c for c in ("sku", "type", "quantity", "day") if c not in headers]
    if missing:
        errors.append(ImportError_(1, ",".join(reader.fieldnames), f"缺少必填列: {', '.join(missing)}"))
        return MovementImportResult(movements, errors)

    type_map = {t.value: t for t in MovementType}
    for line_number, row in enumerate(reader, start=2):
        raw_line = ",".join("" if v is None else str(v) for v in row.values())
        try:
            sku = validate_sku(row.get("sku") or "")
            type_text = (row.get("type") or "").strip().lower()
            if type_text not in type_map:
                raise ValueError(f"type 不合法: {type_text!r}（须为 in/out/adjust）")
            qty_text = (row.get("quantity") or "").strip()
            try:
                quantity = int(qty_text)
            except ValueError as exc:
                raise ValueError(f"quantity 必须为整数，得到 {qty_text!r}") from exc
            day_text = (row.get("day") or "").strip()
            try:
                day = datetime.strptime(day_text, "%Y-%m-%d").date()
            except ValueError as exc:
                raise ValueError(f"day 须为 YYYY-MM-DD，得到 {day_text!r}") from exc
            movements.append(
                Movement(
                    sku=sku,
                    movement_type=type_map[type_text],
                    quantity=quantity,
                    day=day,
                    note=(row.get("note") or "").strip(),
                )
            )
        except ValueError as exc:
            errors.append(ImportError_(line_number, raw_line, str(exc)))
    return MovementImportResult(movements, errors)


def import_movements_csv(path: str | Path) -> MovementImportResult:
    return import_movements_csv_text(Path(path).read_text(encoding="utf-8-sig"))


def movements_to_csv_text(movements: list[Movement]) -> str:
    """把流水序列化回 CSV（与导入格式互逆）。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["sku", "type", "quantity", "day", "note"])
    for m in movements:
        writer.writerow([m.sku, m.movement_type.value, m.quantity, m.day.isoformat(), m.note])
    return buffer.getvalue()
