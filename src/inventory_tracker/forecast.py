"""需求预测：简单指数平滑（SES）+ 回测选 alpha（v2）。

SES 递推：level_t = alpha × y_t + (1 - alpha) × level_{t-1}，
下一期预测 = level_last。alpha 在候选网格上用一步回测（one-step-ahead）
的 MAE 最小者胜出；候选网格与评分口径都可配置，结果附带每个候选
alpha 的回测误差，方便复核选择是否合理。
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from .analytics import window_start
from .ledger import InventoryLedger

DEFAULT_ALPHAS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def ses_levels(series: list[float], alpha: float) -> list[float]:
    """返回每期平滑后的 level 序列（与输入等长）。"""
    if not 0.0 < alpha <= 1.0:
        raise ValueError(f"alpha 必须在 (0, 1] 内，得到 {alpha}")
    if not series:
        raise ValueError("series 不能为空")
    levels = [float(series[0])]
    for value in series[1:]:
        levels.append(alpha * value + (1 - alpha) * levels[-1])
    return levels


def ses_forecast(series: list[float], alpha: float, horizon: int = 1) -> list[float]:
    """SES 未来 horizon 期预测（恒等于最后 level）。"""
    if horizon <= 0:
        raise ValueError(f"horizon 必须 > 0，得到 {horizon}")
    levels = ses_levels(series, alpha)
    return [levels[-1]] * horizon


def one_step_errors(series: list[float], alpha: float) -> list[float]:
    """一步回测误差序列（actual - forecast），长度 = n - 1。"""
    levels = ses_levels(series, alpha)
    return [series[i] - levels[i - 1] for i in range(1, len(series))]


def backtest_mae(series: list[float], alpha: float) -> float:
    """一步回测的平均绝对误差。"""
    if len(series) < 2:
        raise ValueError("回测至少需要 2 个数据点")
    errors = one_step_errors(series, alpha)
    return statistics.fmean(abs(e) for e in errors)


@dataclass(frozen=True)
class AlphaSelection:
    best_alpha: float
    best_mae: float
    scores: tuple[tuple[float, float], ...]  # (alpha, mae)，按 alpha 升序


def select_alpha(series: list[float], alphas: tuple[float, ...] = DEFAULT_ALPHAS) -> AlphaSelection:
    """在候选网格上按回测 MAE 选最优 alpha（平局取较小 alpha）。"""
    if not alphas:
        raise ValueError("alphas 候选网格不能为空")
    scores = tuple((alpha, round(backtest_mae(series, alpha), 6)) for alpha in sorted(alphas))
    best_alpha, best_mae = min(scores, key=lambda item: (item[1], item[0]))
    return AlphaSelection(best_alpha=best_alpha, best_mae=best_mae, scores=scores)


@dataclass(frozen=True)
class DemandForecast:
    sku: str
    alpha: float
    backtest_mae: float
    daily_forecast: float
    horizon_days: int
    horizon_total: float
    history_days: int


def daily_demand_series(
    ledger: InventoryLedger, sku: str, period_days: int, end_date: date
) -> list[float]:
    """窗口内逐日出库量序列（无出库日为 0）。"""
    start = window_start(end_date, period_days)
    daily: dict[date, int] = {}
    for movement in ledger.movements(sku):
        if movement.movement_type.value == "out" and start <= movement.day <= end_date:
            daily[movement.day] = daily.get(movement.day, 0) + movement.quantity
    return [float(daily.get(start + timedelta(days=offset), 0)) for offset in range(period_days)]


def forecast_demand(
    ledger: InventoryLedger,
    sku: str,
    period_days: int,
    end_date: date,
    horizon_days: int = 14,
    alphas: tuple[float, ...] = DEFAULT_ALPHAS,
) -> DemandForecast:
    """单 SKU 需求预测：回测选 alpha 后给出日预测与区间总量。"""
    if horizon_days <= 0:
        raise ValueError(f"horizon_days 必须 > 0，得到 {horizon_days}")
    series = daily_demand_series(ledger, sku, period_days, end_date)
    selection = select_alpha(series, alphas)
    daily = ses_forecast(series, selection.best_alpha, 1)[0]
    return DemandForecast(
        sku=sku,
        alpha=selection.best_alpha,
        backtest_mae=round(selection.best_mae, 4),
        daily_forecast=round(daily, 4),
        horizon_days=horizon_days,
        horizon_total=round(daily * horizon_days, 2),
        history_days=period_days,
    )


def forecast_all(
    ledger: InventoryLedger,
    skus: list[str],
    period_days: int,
    end_date: date,
    horizon_days: int = 14,
) -> list[DemandForecast]:
    """批量预测，按日预测量降序排列。"""
    forecasts = [forecast_demand(ledger, sku, period_days, end_date, horizon_days) for sku in skus]
    forecasts.sort(key=lambda f: (-f.daily_forecast, f.sku))
    return forecasts


def naive_mae(series: list[float]) -> float:
    """朴素预测（用上一期值预测本期）的回测 MAE，作为对照基线。"""
    if len(series) < 2:
        raise ValueError("回测至少需要 2 个数据点")
    errors = [series[i] - series[i - 1] for i in range(1, len(series))]
    return statistics.fmean(abs(e) for e in errors)


def ses_beats_naive(series: list[float], alphas: tuple[float, ...] = DEFAULT_ALPHAS) -> bool:
    """最优 SES 的回测 MAE 是否严格优于朴素基线。"""
    return select_alpha(series, alphas).best_mae < naive_mae(series)


def forecast_rmse(series: list[float], alpha: float) -> float:
    """一步回测的 RMSE。"""
    if len(series) < 2:
        raise ValueError("回测至少需要 2 个数据点")
    errors = one_step_errors(series, alpha)
    return math.sqrt(statistics.fmean(e * e for e in errors))
