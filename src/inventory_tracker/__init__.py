"""inventory-tracker-lite：零依赖的轻量库存跟踪工具。

覆盖商品导入、出入库记账、低库存预警、周转与滞销分析、补货建议报表。
"""

from .abc import AbcClass, AbcRecord, AbcSummary, class_of, classify_abc, review_cadence_days, summarize_abc, top_by_value
from .aging import AgingRecord, AgingSummary, aging_share, analyze_aging, bucket_for_age, dead_stock, last_movement_day, summarize_aging
from .cyclecount import CountVariance, CycleCountReport, adjustment_movements, apply_cycle_count, run_cycle_count, worst_variances
from .forecast import AlphaSelection, DemandForecast, backtest_mae, daily_demand_series, forecast_all, forecast_demand, forecast_rmse, naive_mae, one_step_errors, select_alpha, ses_beats_naive, ses_forecast, ses_levels
from .reorder import LeadTimeAlert, ReorderPlan, annual_total_cost, daily_demand_stats, economic_order_quantity, evaluate_leadtime_level, leadtime_alerts, plan_reorder, reorder_point, safety_stock, z_for_service_level
from .snapshot import MovementImportResult, Snapshot, SnapshotDiff, diff_snapshots, import_movements_csv, import_movements_csv_text, movements_to_csv_text, read_snapshot, snapshot_from_json, take_snapshot, write_snapshot
from .warehouse import MultiWarehouse, Transfer, UnknownWarehouseError, WarehouseAnomaly

from .alerts import AlertLevel, StockAlert, evaluate_alerts, evaluate_level, low_stock_alerts
from .analytics import TurnoverRecord, analyze_turnover, identify_slow_moving
from .importer import (
    ImportResult,
    Product,
    import_products_csv,
    import_products_csv_text,
    is_valid_sku,
    validate_sku,
)
from .ledger import (
    Anomaly,
    InventoryLedger,
    Movement,
    MovementType,
    NegativeStockError,
    UnknownSkuError,
)
from .report import (
    ReorderSuggestion,
    generate_reorder_suggestions,
    render_csv_report,
    render_markdown_report,
    suggest_reorder_qty,
    write_report,
)

__version__ = "2.0.0"

__all__ = [
    "AbcClass",
    "AbcRecord",
    "AbcSummary",
    "AgingRecord",
    "AgingSummary",
    "AlphaSelection",
    "CountVariance",
    "CycleCountReport",
    "DemandForecast",
    "LeadTimeAlert",
    "MovementImportResult",
    "MultiWarehouse",
    "ReorderPlan",
    "Snapshot",
    "SnapshotDiff",
    "Transfer",
    "UnknownWarehouseError",
    "WarehouseAnomaly",
    "adjustment_movements",
    "aging_share",
    "analyze_aging",
    "annual_total_cost",
    "apply_cycle_count",
    "backtest_mae",
    "bucket_for_age",
    "class_of",
    "classify_abc",
    "daily_demand_series",
    "daily_demand_stats",
    "dead_stock",
    "diff_snapshots",
    "economic_order_quantity",
    "evaluate_leadtime_level",
    "forecast_all",
    "forecast_demand",
    "forecast_rmse",
    "import_movements_csv",
    "import_movements_csv_text",
    "last_movement_day",
    "leadtime_alerts",
    "movements_to_csv_text",
    "naive_mae",
    "one_step_errors",
    "plan_reorder",
    "read_snapshot",
    "reorder_point",
    "review_cadence_days",
    "run_cycle_count",
    "safety_stock",
    "select_alpha",
    "ses_beats_naive",
    "ses_forecast",
    "ses_levels",
    "snapshot_from_json",
    "summarize_abc",
    "summarize_aging",
    "take_snapshot",
    "top_by_value",
    "worst_variances",
    "write_snapshot",
    "z_for_service_level",
    "AlertLevel",
    "Anomaly",
    "ImportResult",
    "InventoryLedger",
    "Movement",
    "MovementType",
    "NegativeStockError",
    "Product",
    "ReorderSuggestion",
    "StockAlert",
    "TurnoverRecord",
    "UnknownSkuError",
    "__version__",
    "analyze_turnover",
    "evaluate_alerts",
    "evaluate_level",
    "generate_reorder_suggestions",
    "identify_slow_moving",
    "import_products_csv",
    "import_products_csv_text",
    "is_valid_sku",
    "low_stock_alerts",
    "render_csv_report",
    "render_markdown_report",
    "suggest_reorder_qty",
    "validate_sku",
    "write_report",
]
