"""inventory-tracker-lite：零依赖的轻量库存跟踪工具。

覆盖商品导入、出入库记账、低库存预警、周转与滞销分析、补货建议报表。
"""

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

__version__ = "0.1.0"

__all__ = [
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
