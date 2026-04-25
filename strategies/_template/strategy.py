"""
새 전략 템플릿.
1. 이 디렉토리를 복사하여 strategies/<전략이름>/ 으로 이동
2. strategy.py에서 클래스 이름과 name을 변경
3. @StrategyRegistry.register("전략이름") 데코레이터 유지
4. evaluate() 메서드에 전략 로직 구현
"""
from __future__ import annotations
from src.models import Candle, Signal
from src.registry import StrategyRegistry


@StrategyRegistry.register("template")
class TemplateStrategy:
    name = "template"

    def __init__(self, params: dict | None = None):
        self.params = params or {}

    def evaluate(self, symbol: str, candles: list[Candle]) -> Signal | None:
        return None

    def required_warmup(self) -> int:
        return 50

    def configure(self, params: dict) -> None:
        self.params.update(params)
