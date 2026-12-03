"""JSONL investigation event recorder and replay loader."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from hypocode.contracts import EventCallback, EventType, InvestigationEvent, WorkflowPhase


class EventRecorder:
    """Thread-safe recorder that persists ``InvestigationEvent`` items to ``events.jsonl``."""

    def __init__(
        self,
        run_id: str,
        events_path: Path,
        is_scripted_provider: bool = False,
        on_event: EventCallback | None = None,
    ) -> None:
        self._run_id = run_id
        resolved_path = Path(events_path)
        if resolved_path.suffix.lower() != ".jsonl" and (
            resolved_path.is_dir() or not resolved_path.suffix
        ):
            resolved_path = resolved_path / "events.jsonl"
        self._events_path = resolved_path
        self._events_path.parent.mkdir(parents=True, exist_ok=True)
        self._is_scripted_provider = is_scripted_provider
        self._on_event = on_event
        self._sequence = 0
        self._events: list[InvestigationEvent] = []
        self._lock = threading.Lock()

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def events_path(self) -> Path:
        return self._events_path

    @property
    def sequence(self) -> int:
        with self._lock:
            return self._sequence

    @property
    def events(self) -> list[InvestigationEvent]:
        with self._lock:
            return list(self._events)

    def emit(
        self,
        phase: WorkflowPhase,
        event_type: EventType,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> InvestigationEvent:
        """Append a new ``InvestigationEvent`` to ``events.jsonl`` and notify subscribers."""
        with self._lock:
            self._sequence += 1
            seq = self._sequence
            event = InvestigationEvent(
                event_id=f"{self._run_id}-ev-{seq:04d}",
                run_id=self._run_id,
                sequence=seq,
                phase=phase,
                event_type=event_type,
                is_replay=False,
                is_scripted_provider=self._is_scripted_provider,
                message=message,
                payload=dict(payload or {}),
            )
            with self._events_path.open("a", encoding="utf-8") as fh:
                fh.write(event.model_dump_json() + "\n")
                fh.flush()
            self._events.append(event)

        if self._on_event is not None:
            self._on_event(event)
        return event


def load_events_jsonl(path: Path, as_replay: bool = True) -> list[InvestigationEvent]:
    """Load recorded ``InvestigationEvent`` entries from an ``events.jsonl`` file."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Events JSONL file not found: {target}")

    loaded: list[InvestigationEvent] = []
    with target.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line:
                continue
            event = InvestigationEvent.model_validate_json(line)
            if as_replay and not event.is_replay:
                event = event.model_copy(update={"is_replay": True})
            elif not as_replay and event.is_replay:
                event = event.model_copy(update={"is_replay": False})
            loaded.append(event)
    return loaded
