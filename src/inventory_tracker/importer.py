"""商品与库存导入：CSV 解析与 SKU 校验。

CSV 格式（表头必填，列顺序不限）：
    sku,name,safety_stock,initial_stock,unit_cost,category

- sku / name 必填；
- safety_stock / initial_stock 可选，默认 0，必须为非负整数；
- unit_cost 可选，默认 0.0，必须为非负数；
- category 可选，默认空字符串。

SKU 规则：去除首尾空白并转大写后，须匹配
``^[A-Z0-9][A-Z0-9_-]{2,31}$``，即 3-32 位、首字符为字母或数字，
其余可为字母、数字、下划线或连字符。
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path

_SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,31}$")

REQUIRED_COLUMNS = ("sku", "name")


@dataclass(frozen=True)
class Product:
    """一个商品的静态档案。"""

    sku: str
    name: str
    safety_stock: int = 0
    initial_stock: int = 0
    unit_cost: float = 0.0
    category: str = ""


@dataclass(frozen=True)
class ImportError_:
    """一行导入失败的记录。类名带下划线以避开内置 ImportError。"""

    line_number: int
    raw: str
    reason: str


@dataclass
class ImportResult:
    """导入结果：成功商品（按 SKU 索引）与逐行错误。"""

    products: dict[str, Product]
    errors: list[ImportError_]

    @property
    def ok(self) -> bool:
        return not self.errors


def normalize_sku(raw: str) -> str:
    """规范化 SKU：去空白、转大写。"""
    return raw.strip().upper()


def validate_sku(raw: str) -> str:
    """校验并返回规范化 SKU，不合法时抛 ValueError。"""
    sku = normalize_sku(raw)
    if not sku:
        raise ValueError("SKU 为空")
    if not _SKU_PATTERN.match(sku):
        raise ValueError(
            f"SKU 不合法: {raw!r}（须为 3-32 位，首字符为字母或数字，"
            "其余可为字母、数字、下划线或连字符）"
        )
    return sku


def is_valid_sku(raw: str) -> bool:
    """SKU 是否合法（不抛异常的版本）。"""
    try:
        validate_sku(raw)
    except ValueError:
        return False
    return True


def _parse_non_negative_int(text: str, field: str) -> int:
    text = text.strip()
    if text == "":
        return 0
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(f"{field} 必须为整数，得到 {text!r}") from exc
    if value < 0:
        raise ValueError(f"{field} 不能为负数，得到 {value}")
    return value


def _parse_non_negative_float(text: str, field: str) -> float:
    text = text.strip()
    if text == "":
        return 0.0
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"{field} 必须为数字，得到 {text!r}") from exc
    if value < 0:
        raise ValueError(f"{field} 不能为负数，得到 {value}")
    return value


def import_products_csv_text(text: str) -> ImportResult:
    """从 CSV 文本导入商品。坏行不中断导入，逐行记入 errors。"""
    products: dict[str, Product] = {}
    errors: list[ImportError_] = []
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        errors.append(ImportError_(1, "", "CSV 缺少表头"))
        return ImportResult(products, errors)
    headers = {h.strip().lower() for h in reader.fieldnames if h}
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        errors.append(
            ImportError_(1, ",".join(reader.fieldnames), f"缺少必填列: {', '.join(missing)}")
        )
        return ImportResult(products, errors)

    for line_number, row in enumerate(reader, start=2):
        raw_line = ",".join("" if v is None else str(v) for v in row.values())
        try:
            sku = validate_sku(row.get("sku") or "")
            name = (row.get("name") or "").strip()
            if not name:
                raise ValueError("name 为空")
            if sku in products:
                raise ValueError(f"SKU 重复: {sku}")
            product = Product(
                sku=sku,
                name=name,
                safety_stock=_parse_non_negative_int(row.get("safety_stock") or "", "safety_stock"),
                initial_stock=_parse_non_negative_int(row.get("initial_stock") or "", "initial_stock"),
                unit_cost=_parse_non_negative_float(row.get("unit_cost") or "", "unit_cost"),
                category=(row.get("category") or "").strip(),
            )
        except ValueError as exc:
            errors.append(ImportError_(line_number, raw_line, str(exc)))
            continue
        products[sku] = product
    return ImportResult(products, errors)


def import_products_csv(path: str | Path) -> ImportResult:
    """从 CSV 文件导入商品（UTF-8，兼容 BOM）。"""
    text = Path(path).read_text(encoding="utf-8-sig")
    return import_products_csv_text(text)
