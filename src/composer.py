from __future__ import annotations
import importlib
import pkgutil
from datetime import datetime

from src.config import AppConfig
from src.core.engine import TradingEngine
from src.core.event_logger import EventLogger
from src.data.historical_feed import HistoricalFeed
from src.exchange.fake import FakeExchange
from src.execution.trailing_stop import TrailingStopManager
from src.registry import StrategyRegistry


def _auto_discover_strategies():
    """strategies/ 디렉토리의 모든 전략을 자동 로드"""
    import strategies
    for importer, modname, ispkg in pkgutil.walk_packages(
        strategies.__path__, strategies.__name__ + "."
    ):
        if modname.endswith(".strategy"):
            try:
                importlib.import_module(modname)
            except Exception:
                pass


class Composer:
    """모든 모듈을 조립하는 단일 진입점."""

    @staticmethod
    def build_backtest(config: AppConfig, run_id: str = "") -> tuple[TradingEngine, HistoricalFeed]:
        _auto_discover_strategies()

        if not run_id:
            run_id = f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        feed = HistoricalFeed(
            symbols=config.data.symbols,
            timeframe=config.data.timeframe,
            start_date=config.data.start_date,
            end_date=config.data.end_date,
            cache_dir=config.data.cache_dir,
        )

        strategies = []
        for strat_name in config.strategy.active_strategies:
            strat_cls = StrategyRegistry.get(strat_name)
            params = config.strategy.params.get(strat_name, {})
            strat = strat_cls(params)
            strategies.append(strat)

        if config.risk.method == "kelly":
            from src.risk.kelly import KellyRiskManager
            risk = KellyRiskManager(
                max_risk_pct=config.risk.max_risk_pct,
                daily_loss_limit_pct=config.risk.daily_loss_limit_pct,
            )
        else:
            from src.risk.fixed_fraction import FixedFractionRiskManager
            risk = FixedFractionRiskManager(risk_pct=config.risk.max_risk_pct)

        exchange = FakeExchange(
            fee_rate=config.risk.fee_rate,
            slippage_pct=config.exchange.slippage_pct,
        )

        stop = TrailingStopManager(
            stages=config.stop.stages if config.stop.stages else None,
        )

        logger = EventLogger(run_id=run_id)

        filter_gate = None
        try:
            from src.risk.filter_gate import FilterGate
            filter_gate = FilterGate(
                daily_loss_limit_pct=config.risk.daily_loss_limit_pct,
                daily_profit_target_pct=config.risk.daily_profit_target_pct,
            )
        except ImportError:
            pass

        engine = TradingEngine(
            strategies=strategies,
            risk_manager=risk,
            exchange=exchange,
            stop_manager=stop,
            event_sink=logger,
            filter_gate=filter_gate,
            min_score=config.strategy.params.get("double_bb", {}).get("min_score", 4),
        )

        config.to_yaml(logger.output_dir / "config.yaml")

        return engine, feed
