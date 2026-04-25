from __future__ import annotations
from datetime import datetime
from typing import Any

from src.models import (
    Candle, Event, EventType, Signal, BacktestResult, PositionStatus
)
from src.core.candle_buffer import CandleBuffer
from src.core.event_logger import EventLogger


class TradingEngine:
    """
    모든 모드(백테스트/페이퍼/실전)에서 동일한 메인 루프.
    생성자에서 Protocol 인터페이스만 받음 (구현체를 모름).
    """

    def __init__(
        self,
        strategies: list,
        risk_manager,
        exchange,
        stop_manager,
        event_sink: EventLogger,
        filter_gate=None,
        min_score: int = 4,
        session_context=None,
    ):
        self.strategies = strategies
        self.risk = risk_manager
        self.exchange = exchange
        self.stop = stop_manager
        self.event_sink = event_sink
        self.filter_gate = filter_gate
        self.min_score = min_score
        self.session_context = session_context
        self.buffer = CandleBuffer(max_size=500)
        self.initial_balance: float = 0
        self.balance: float = 0
        self.daily_pnl: float = 0
        self._current_date: str = ""
        self._trade_stats: dict[str, dict] = {}

    def run(self, feed, symbols: list[str], initial_balance: float = 10000.0,
            run_id: str = "", progress_callback=None) -> BacktestResult:
        self.initial_balance = initial_balance
        self.balance = initial_balance
        total_candles = 0
        processed = 0

        all_candles: dict[str, list[Candle]] = {}
        for symbol in symbols:
            candles = list(feed.stream(symbol, ""))
            all_candles[symbol] = candles
            total_candles += len(candles)

        if not all_candles:
            return BacktestResult(
                run_id=run_id, config={}, trades=[], events=[],
                equity_curve=[], metrics=None,
            )

        max_len = max(len(v) for v in all_candles.values())

        for i in range(max_len):
            for symbol in symbols:
                candles = all_candles[symbol]
                if i >= len(candles):
                    continue
                candle = candles[i]

                events = self.process_candle(candle)

                processed += 1
                if progress_callback and total_candles > 0:
                    progress_callback(processed / total_candles)

        self.event_sink.flush()

        closed = self.exchange.get_closed_positions() if hasattr(self.exchange, 'get_closed_positions') else []

        return BacktestResult(
            run_id=run_id,
            config={},
            trades=closed,
            events=self.event_sink.events,
            equity_curve=self.event_sink.equity_curve,
        )

    def process_candle(self, candle: Candle) -> list[Event]:
        events: list[Event] = []
        self.buffer.append(candle)

        date_str = candle.timestamp.strftime("%Y-%m-%d")
        if date_str != self._current_date:
            self._current_date = date_str
            self.daily_pnl = 0

        exit_events = self._update_positions(candle)
        events.extend(exit_events)

        if self.filter_gate:
            can_trade, reason = self.filter_gate.can_trade(candle.timestamp, self.daily_pnl, self.balance)
            if not can_trade:
                events.append(Event(
                    timestamp=candle.timestamp,
                    type=EventType.FILTER,
                    payload={"reason": reason, "symbol": candle.symbol},
                ))
                self._emit_snapshot(candle, events)
                return events

        if any(p.symbol == candle.symbol for p in self.exchange.get_open_positions()):
            self._emit_snapshot(candle, events)
            return events

        for strategy in self.strategies:
            window = self.buffer.window(candle.symbol, exclude_last=False)
            if len(window) < strategy.required_warmup():
                continue

            signal = strategy.evaluate(candle.symbol, window)

            eval_payload: dict[str, Any] = {
                "symbol": candle.symbol,
                "strategy": strategy.name,
                "score": signal.score if signal else 0,
                "reasons": list(signal.reasons) if signal else [],
                "decision": "ACCEPTED" if signal and signal.score >= self.min_score else "REJECTED",
            }
            events.append(Event(
                timestamp=candle.timestamp,
                type=EventType.EVAL,
                payload=eval_payload,
            ))
            self.event_sink.emit(events[-1])

            if signal and signal.score >= self.min_score:
                entry_events = self._execute_entry(signal, candle)
                events.extend(entry_events)
                break

        self._emit_snapshot(candle, events)
        return events

    def _update_positions(self, candle: Candle) -> list[Event]:
        events = []
        for pos in list(self.exchange.get_open_positions()):
            if pos.symbol != candle.symbol:
                continue

            old_stop = pos.current_stop
            self.stop.update(pos, candle)
            if pos.current_stop != old_stop:
                events.append(Event(
                    timestamp=candle.timestamp,
                    type=EventType.STOP_ADJUST,
                    payload={
                        "position_id": pos.id,
                        "old_stop": old_stop,
                        "new_stop": pos.current_stop,
                        "symbol": pos.symbol,
                    },
                ))
                self.event_sink.emit(events[-1])
                self.exchange.modify_stop(pos.id, pos.current_stop)

            should_exit, reason = self.stop.should_exit(pos, candle)
            if should_exit:
                exit_price = pos.current_stop
                result = self.exchange.close_position(pos.id, exit_price,
                                                      reason=reason,
                                                      timestamp=candle.timestamp)
                if result.success:
                    closed_pos = next(
                        (p for p in self.exchange.get_closed_positions()
                         if p.id == pos.id), pos
                    ) if hasattr(self.exchange, 'get_closed_positions') else pos

                    self.balance += closed_pos.pnl
                    self.daily_pnl += closed_pos.pnl

                    events.append(Event(
                        timestamp=candle.timestamp,
                        type=EventType.EXIT,
                        payload={
                            "position_id": pos.id,
                            "symbol": pos.symbol,
                            "exit_price": result.fill_price,
                            "reason": reason,
                            "pnl": closed_pos.pnl,
                            "pnl_r": closed_pos.pnl_r,
                        },
                    ))
                    self.event_sink.emit(events[-1])

        return events

    def _execute_entry(self, signal: Signal, candle: Candle) -> list[Event]:
        events = []
        stats = self._trade_stats.get(signal.symbol, {
            "win_rate": 0.5, "avg_win": 1.0, "avg_loss": 1.0, "sample_size": 0,
        })

        size, risk_pct = self.risk.calculate_size(signal, self.balance, stats)

        events.append(Event(
            timestamp=candle.timestamp,
            type=EventType.RISK_CHECK,
            payload={
                "symbol": signal.symbol,
                "size": size,
                "risk_pct": risk_pct,
                "balance": self.balance,
                "strategy": signal.strategy_name,
            },
        ))
        self.event_sink.emit(events[-1])

        if size <= 0:
            return events

        result = self.exchange.open_position(
            symbol=signal.symbol,
            side=signal.side.value if hasattr(signal.side, 'value') else signal.side,
            size=size,
            entry_price=signal.entry_price,
            stop_loss=signal.stop_loss,
            timestamp=candle.timestamp,
            strategy_name=signal.strategy_name,
        )

        if result.success:
            events.append(Event(
                timestamp=candle.timestamp,
                type=EventType.ENTRY,
                payload={
                    "position_id": result.position_id,
                    "symbol": signal.symbol,
                    "side": signal.side.value if hasattr(signal.side, 'value') else signal.side,
                    "entry_price": result.fill_price,
                    "stop_loss": signal.stop_loss,
                    "size": size,
                    "fee": result.fee,
                    "score": signal.score,
                    "reasons": list(signal.reasons),
                    "strategy": signal.strategy_name,
                },
            ))
            self.event_sink.emit(events[-1])

        return events

    def _emit_snapshot(self, candle: Candle, events: list[Event]) -> None:
        open_pnl = 0.0
        for pos in self.exchange.get_open_positions():
            if pos.side.value == "LONG":
                open_pnl += (candle.close - pos.entry_price) * pos.size
            else:
                open_pnl += (pos.entry_price - candle.close) * pos.size

        equity = self.balance + open_pnl
        snap = Event(
            timestamp=candle.timestamp,
            type=EventType.SNAPSHOT,
            payload={
                "equity": equity,
                "balance": self.balance,
                "open_positions": len(self.exchange.get_open_positions()),
                "daily_pnl": self.daily_pnl,
                "symbol": candle.symbol,
            },
        )
        events.append(snap)
        self.event_sink.emit(snap)
