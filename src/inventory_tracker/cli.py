"""命令行界面（v2）。

子命令：import-check、alerts、reorder、abc、aging、forecast、
snapshot、diff、cycle-count、report。统一输入为商品 CSV + 流水 CSV；
退出码 0 成功、2 输入错误。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .abc import classify_abc, summarize_abc
from .aging import analyze_aging, dead_stock, summarize_aging
from .alerts import low_stock_alerts
from .analytics import analyze_turnover
from .cyclecount import run_cycle_count
from .forecast import forecast_all
from .importer import import_products_csv
from .ledger import InventoryLedger
from .reorder import leadtime_alerts, plan_reorder
from .report import generate_reorder_suggestions, render_markdown_report
from .snapshot import (
    diff_snapshots,
    import_movements_csv,
    read_snapshot,
    take_snapshot,
    write_snapshot,
)


def _parse_day(text: str) -> date:
    return date.fromisoformat(text)


def _load(products_path: str, movements_path: str | None) -> tuple[dict, InventoryLedger]:
    result = import_products_csv(products_path)
    for err in result.errors:
        print(f"warning: 商品 CSV 第 {err.line_number} 行: {err.reason}", file=sys.stderr)
    ledger = InventoryLedger(result.products)
    if movements_path:
        imported = import_movements_csv(movements_path)
        for err in imported.errors:
            print(f"warning: 流水 CSV 第 {err.line_number} 行: {err.reason}", file=sys.stderr)
        ledger.apply_many(imported.movements)
    return result.products, ledger


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("products", help="商品 CSV 路径")
    parser.add_argument("--movements", help="流水 CSV 路径")
    parser.add_argument("--end", default="2026-01-30", help="观测截止日 YYYY-MM-DD")
    parser.add_argument("--period", type=int, default=30, help="观测窗口天数")


def cmd_import_check(args: argparse.Namespace) -> int:
    result = import_products_csv(args.products)
    print(f"products={len(result.products)} errors={len(result.errors)}")
    for err in result.errors:
        print(f"  line {err.line_number}: {err.reason}")
    if args.movements:
        imported = import_movements_csv(args.movements)
        print(f"movements={len(imported.movements)} errors={len(imported.errors)}")
        for err in imported.errors:
            print(f"  line {err.line_number}: {err.reason}")
    return 0


def cmd_alerts(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    end = _parse_day(args.end)
    for alert in low_stock_alerts(products, ledger.balances()):
        print(f"{alert.sku} balance={alert.balance} safety={alert.safety_stock} level={alert.level.value} shortage={alert.shortage}")
    print("-- lead-time alerts --")
    for alert in leadtime_alerts(products, ledger, args.period, end, lead_time_days=args.lead_time):
        print(f"{alert.sku} balance={alert.balance} cover={alert.days_of_cover} level={alert.level.value} shortfall={alert.shortfall}")
    return 0


def cmd_reorder(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    plans = plan_reorder(
        products, ledger, args.period, _parse_day(args.end),
        lead_time_days=args.lead_time, service_level=args.service_level,
        order_cost=args.order_cost, holding_rate=args.holding_rate,
    )
    for plan in plans:
        print(
            f"{plan.sku} balance={plan.balance} rop={plan.reorder_point} eoq={plan.eoq} "
            f"safety={plan.safety_stock} needs_reorder={plan.needs_reorder} qty={plan.suggested_order_qty}"
        )
    return 0


def cmd_abc(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    records = classify_abc(products, ledger, args.period, _parse_day(args.end),
                           a_cutoff=args.a_cutoff, b_cutoff=args.b_cutoff)
    for record in records:
        print(f"{record.sku} class={record.abc_class.value} annual_value={record.annual_value} cumulative={record.cumulative_share}")
    summary = summarize_abc(records)
    print(f"total_value={summary.total_value} counts={ {c.value: n for c, n in summary.counts.items()} }")
    return 0


def cmd_aging(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    end = _parse_day(args.end)
    records = analyze_aging(products, ledger, args.period, end, dead_days=args.dead_days)
    for record in records:
        print(f"{record.sku} balance={record.balance} age={record.age_days} bucket={record.bucket} value={record.tied_value} dead={record.is_dead}")
    summary = summarize_aging(records)
    print(f"dead_count={summary.dead_count} dead_value={summary.dead_value} total_value={summary.total_value}")
    if args.dead_only:
        for record in dead_stock(products, ledger, args.period, end, dead_days=args.dead_days):
            print(f"DEAD {record.sku} value={record.tied_value}")
    return 0


def cmd_forecast(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    for forecast in forecast_all(ledger, sorted(products), args.period, _parse_day(args.end), horizon_days=args.horizon):
        print(f"{forecast.sku} alpha={forecast.alpha} daily={forecast.daily_forecast} horizon_total={forecast.horizon_total} mae={forecast.backtest_mae}")
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    snapshot = take_snapshot(products, ledger, _parse_day(args.end))
    if args.out:
        write_snapshot(args.out, snapshot)
        print(f"wrote {args.out}")
    else:
        print(snapshot.to_json())
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    diff = diff_snapshots(read_snapshot(args.before), read_snapshot(args.after))
    print(f"added={list(diff.added_skus)} removed={list(diff.removed_skus)}")
    for sku, before, after, delta in diff.changed:
        print(f"{sku}: {before} -> {after} ({delta:+d})")
    print(f"units_delta={diff.units_delta:+d} value_delta={diff.value_delta:+.2f}")
    return 0


def cmd_cycle_count(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    counted = {str(k): int(v) for k, v in json.loads(Path(args.counted).read_text(encoding="utf-8")).items()}
    report = run_cycle_count(products, ledger, counted, _parse_day(args.end))
    for row in report.rows:
        print(f"{row.sku} expected={row.expected} counted={row.counted} variance={row.variance} status={row.status}")
    accuracy = "n/a" if report.accuracy_rate is None else f"{report.accuracy_rate * 100:.1f}%"
    print(f"accuracy={accuracy} shrinkage_value={report.shrinkage_value} surplus_value={report.surplus_value}")
    if report.unknown_skus:
        print(f"unknown_skus={list(report.unknown_skus)}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    products, ledger = _load(args.products, args.movements)
    end = _parse_day(args.end)
    alerts = low_stock_alerts(products, ledger.balances())
    turnover = analyze_turnover(products, ledger, period_days=args.period, end_date=end)
    suggestions = generate_reorder_suggestions(products, ledger, cycle_days=args.cycle, period_days=args.period, end_date=end)
    text = render_markdown_report(alerts, turnover, suggestions, end)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="inventory-tracker-lite", description="零依赖轻量库存跟踪（v2）。")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import-check", help="校验商品/流水 CSV，报告坏行")
    p.add_argument("products")
    p.add_argument("--movements")
    p.set_defaults(func=cmd_import_check)

    p = sub.add_parser("alerts", help="安全库存预警 + 交期预警")
    _add_common(p)
    p.add_argument("--lead-time", type=float, default=7.0)
    p.set_defaults(func=cmd_alerts)

    p = sub.add_parser("reorder", help="补货点与 EOQ 计划")
    _add_common(p)
    p.add_argument("--lead-time", type=float, default=7.0)
    p.add_argument("--service-level", type=float, default=0.95)
    p.add_argument("--order-cost", type=float, default=50.0)
    p.add_argument("--holding-rate", type=float, default=0.25)
    p.set_defaults(func=cmd_reorder)

    p = sub.add_parser("abc", help="ABC 分类")
    _add_common(p)
    p.add_argument("--a-cutoff", type=float, default=0.80)
    p.add_argument("--b-cutoff", type=float, default=0.95)
    p.set_defaults(func=cmd_abc)

    p = sub.add_parser("aging", help="库龄分桶与死库存")
    _add_common(p)
    p.add_argument("--dead-days", type=int, default=90)
    p.add_argument("--dead-only", action="store_true")
    p.set_defaults(func=cmd_aging)

    p = sub.add_parser("forecast", help="SES 需求预测")
    _add_common(p)
    p.add_argument("--horizon", type=int, default=14)
    p.set_defaults(func=cmd_forecast)

    p = sub.add_parser("snapshot", help="生成 JSON 快照")
    _add_common(p)
    p.add_argument("--out")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("diff", help="比较两份快照")
    p.add_argument("before")
    p.add_argument("after")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("cycle-count", help="盘点差异报告")
    _add_common(p)
    p.add_argument("--counted", required=True, help="JSON 文件：{SKU: 实盘数量}")
    p.set_defaults(func=cmd_cycle_count)

    p = sub.add_parser("report", help="Markdown 库存报表")
    _add_common(p)
    p.add_argument("--cycle", type=int, default=14)
    p.add_argument("--out")
    p.set_defaults(func=cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, KeyError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
