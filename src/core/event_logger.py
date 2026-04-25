from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from src.models import Event, EventType


class EventLogger:
    """이벤트를 JSONL 파일로 기록"""

    def __init__(self, run_id: str, output_dir: str = "data/runs"):
        self.run_id = run_id
        self.output_dir = Path(output_dir) / run_id
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._events: list[Event] = []
        self._equity_snapshots: list[tuple[datetime, float]] = []
        self._file = open(self.output_dir / "events.jsonl", "w")

    def emit(self, event: Event) -> None:
        self._events.append(event)
        line = json.dumps({
            "ts": event.timestamp.isoformat(),
            "type": event.type.value,
            **event.payload,
        }, default=str)
        self._file.write(line + "\n")

        if event.type == EventType.SNAPSHOT and "equity" in event.payload:
            self._equity_snapshots.append(
                (event.timestamp, event.payload["equity"])
            )

    def flush(self) -> None:
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    @property
    def events(self) -> list[Event]:
        return list(self._events)

    @property
    def equity_curve(self) -> list[tuple[datetime, float]]:
        return list(self._equity_snapshots)
