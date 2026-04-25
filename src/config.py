from __future__ import annotations
from pathlib import Path
from pydantic import BaseModel, Field
import yaml


class DataConfig(BaseModel):
    symbols: list[str] = ["BTC/USDT"]
    timeframe: str = "1h"
    start_date: str = "2025-01-01"
    end_date: str = "2025-12-31"
    cache_dir: str = "data/cache"


class StrategyConfig(BaseModel):
    active_strategies: list[str] = ["double_bb"]
    params: dict[str, dict] = Field(default_factory=lambda: {"double_bb": {}})


class RiskConfig(BaseModel):
    method: str = "kelly"
    max_risk_pct: float = 0.02
    daily_loss_limit_pct: float = 0.03
    daily_profit_target_pct: float = 0.05
    slippage_threshold: float = 0.003
    fee_rate: float = 0.00075


class StopConfig(BaseModel):
    method: str = "trailing"
    stages: list[tuple[float, str]] = Field(default_factory=lambda: [
        (0.5, "breakeven"),
        (1.0, "lock_25"),
        (2.0, "lock_50"),
        (3.0, "lock_75"),
    ])


class ExchangeConfig(BaseModel):
    mode: str = "fake"
    slippage_pct: float = 0.001


class SessionConfig(BaseModel):
    asia_start: int = 8
    asia_end: int = 17
    eu_start: int = 17
    eu_end: int = 1
    us_start: int = 23
    us_threshold_boost: int = 1


class AppConfig(BaseModel):
    run_mode: str = "backtest"
    initial_balance: float = 10000.0
    data: DataConfig = Field(default_factory=DataConfig)
    strategy: StrategyConfig = Field(default_factory=StrategyConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    stop: StopConfig = Field(default_factory=StopConfig)
    exchange: ExchangeConfig = Field(default_factory=ExchangeConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)

    @classmethod
    def from_yaml(cls, path: str | Path) -> AppConfig:
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls(**data)

    def to_yaml(self, path: str | Path) -> None:
        with open(path, "w") as f:
            yaml.dump(self.model_dump(), f, default_flow_style=False, allow_unicode=True)
