"""补货建议与报表（Markdown / CSV）。

建议补货量公式：
    目标库存 = 日均销量 × 补货周期天数 + 安全库存
    建议补货量 = max(0, ceil(目标库存 − 现有库存))

即在「日均销量 × 补货周期 − 现有库存」的基础上叠加安全库存作为缓冲。
日均销量口径与 analytics 一致（观测窗口内出库总量 / 窗口天数）。
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .alerts import StockAlert
from .analytics import TurnoverRecord, window_start
from .importer import Product
from .ledger import InventoryLedger


@dataclass(frozen=True)
class ReorderSuggestion:
    """单个商品的补货建议。"""

    sku: str
    name: str
    balance: int
    safety_stock: int
    daily_sales: float
    cycle_days: int
    suggested_qty: int
    estimated_cost: float


def suggest_reorder_qty(
    balance: int, safety_stock: int, daily_sales: float, cycle_days: int
) -> int:
    """按公式计算建议补货量（向上取整，不为负）。"""
    if cycle_days <= 0:
        raise ValueError(f"cycle_days 必须 > 0，得到 {cycle_days}")
    if daily_sales < 0:
        raise ValueError(f"daily_sales 不能为负，得到 {daily_sales}")
    target = daily_sales * cycle_days + safety_stock
    return max(0, math.ceil(target - balance))


def generate_reorder_suggestions(
    products: dict[str, Product],
    ledger: InventoryLedger,
    cycle_days: int,
    period_days: int,
    end_date: date,
    only_needed: bool = True,
) -> list[ReorderSuggestion]:
    """生成补货建议，按建议量降序、SKU 升序排列。

    only_needed=True 时只返回建议量 > 0 的商品。
    """
    start = window_start(end_date, period_days)
    suggestions: list[ReorderSuggestion] = []
    for sku, product in products.items():
        balance = ledger.balance(sku)
        daily_sales = ledger.total_out(sku, start, end_date) / period_days
        qty = suggest_reorder_qty(balance, product.safety_stock, daily_sales, cycle_days)
        if only_needed and qty == 0:
            continue
        suggestions.append(
            ReorderSuggestion(
                sku=sku,
                name=product.name,
                balance=balance,
                safety_stock=product.safety_stock,
                daily_sales=daily_sales,
                cycle_days=cycle_days,
                suggested_qty=qty,
                estimated_cost=round(qty * product.unit_cost, 2),
            )
        )
    suggestions.sort(key=lambda s: (-s.suggested_qty, s.sku))
    return suggestions


def _fmt_days(value: float) -> str:
    return "inf" if math.isinf(value) else f"{value:.1f}"


def render_markdown_report(
    alerts: list[StockAlert],
    turnover: list[TurnoverRecord],
    suggestions: list[ReorderSuggestion],
    end_date: date,
) -> str:
    """把预警、周转、补货三部分拼成一份 Markdown 报表。"""
    lines: list[str] = []
    lines.append(f"# 库存报表（截至 {end_date.isoformat()}）")
    lines.append("")
    lines.append("## 低库存预警")
    lines.append("")
    if alerts:
        lines.append("| SKU | 商品 | 余额 | 安全库存 | 等级 | 缺口 |")
        lines.append("| --- | --- | ---: | ---: | --- | ---: |")
        for a in alerts:
            lines.append(
                f"| {a.sku} | {a.name} | {a.balance} | {a.safety_stock} "
                f"| {a.level.value} | {a.shortage} |"
            )
    else:
        lines.append("无低库存预警。")
    lines.append("")
    lines.append("## 周转与滞销分析")
    lines.append("")
    if turnover:
        lines.append("| SKU | 商品 | 余额 | 出库总量 | 日均销量 | 周转天数 | 距上次出库(天) | 滞销 |")
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |")
        for r in turnover:
            since = "-" if r.days_since_last_out is None else str(r.days_since_last_out)
            slow = "是" if r.is_slow_moving else "否"
            lines.append(
                f"| {r.sku} | {r.name} | {r.balance} | {r.total_out} "
                f"| {r.daily_sales:.2f} | {_fmt_days(r.turnover_days)} | {since} | {slow} |"
            )
    else:
        lines.append("无周转数据。")
    lines.append("")
    lines.append("## 补货建议")
    lines.append("")
    if suggestions:
        lines.append("| SKU | 商品 | 余额 | 安全库存 | 日均销量 | 补货周期(天) | 建议补货量 | 预估成本 |")
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for s in suggestions:
            lines.append(
                f"| {s.sku} | {s.name} | {s.balance} | {s.safety_stock} "
                f"| {s.daily_sales:.2f} | {s.cycle_days} | {s.suggested_qty} "
                f"| {s.estimated_cost:.2f} |"
            )
    else:
        lines.append("暂无补货建议。")
    lines.append("")
    return "\n".join(lines)


def render_csv_report(suggestions: list[ReorderSuggestion]) -> str:
    """把补货建议渲染为 CSV 文本。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["sku", "name", "balance", "safety_stock", "daily_sales", "cycle_days", "suggested_qty", "estimated_cost"]
    )
    for s in suggestions:
        writer.writerow(
            [
                s.sku,
                s.name,
                s.balance,
                s.safety_stock,
                f"{s.daily_sales:.4f}",
                s.cycle_days,
                s.suggested_qty,
                f"{s.estimated_cost:.2f}",
            ]
        )
    return buffer.getvalue()


def write_report(path: str | Path, content: str) -> Path:
    """把报表文本写入文件（UTF-8），返回路径。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
