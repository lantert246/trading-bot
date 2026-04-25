from __future__ import annotations


class StrategyRegistry:
    _strategies: dict[str, type] = {}

    @classmethod
    def register(cls, name: str):
        def wrapper(strategy_cls):
            cls._strategies[name] = strategy_cls
            return strategy_cls
        return wrapper

    @classmethod
    def get(cls, name: str) -> type:
        if name not in cls._strategies:
            raise KeyError(f"Strategy '{name}' not registered. Available: {list(cls._strategies.keys())}")
        return cls._strategies[name]

    @classmethod
    def list_all(cls) -> list[str]:
        return list(cls._strategies.keys())

    @classmethod
    def clear(cls) -> None:
        cls._strategies.clear()
