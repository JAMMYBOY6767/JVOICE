"""Timers and reminders, kept in data/reminders.json so a restart doesn't lose them.
Pure apart from the file: the clock is injected, nothing here speaks."""

import json
import logging
import os
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class Item:
    id: str
    kind: str  # "timer" | "reminder"
    due: str  # ISO 8601 with offset
    text: str  # timer label or reminder text

    @property
    def due_at(self) -> datetime:
        return datetime.fromisoformat(self.due)


class Scheduler:
    def __init__(self, store: Path, now: Callable[[], datetime]):
        self.store, self.now = store, now
        self._items: list[Item] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.store.read_text(encoding="utf-8"))
            self._items = [Item(**d) for d in raw]
        except FileNotFoundError:
            self._items = []
        except (ValueError, TypeError) as e:
            log.warning("reminders file unreadable, starting empty", extra={"error": str(e)})
            self._items = []

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(i) for i in self._items], indent=1), encoding="utf-8")
        os.replace(tmp, self.store)  # atomic: a crash never leaves half a file

    def _add(self, kind: str, due: datetime, text: str) -> Item:
        if due.tzinfo is None:
            due = due.astimezone()  # naive = local time
        item = Item(uuid.uuid4().hex[:4], kind, due.isoformat(timespec="seconds"), text)
        self._items.append(item)
        self._save()
        return item

    def add_timer(self, seconds: int, label: str = "") -> Item:
        return self._add("timer", self.now() + timedelta(seconds=seconds), label)

    def add_reminder(self, at: datetime, text: str) -> Item:
        return self._add("reminder", at, text)

    def cancel(self, id_: str) -> Item | None:
        for i in self._items:
            if i.id == id_.strip().lower():
                self._items.remove(i)
                self._save()
                return i
        return None

    def upcoming(self) -> "list[Item]":
        return sorted(self._items, key=lambda i: i.due_at)

    def waiting(self) -> "list[Item]":
        """Items whose time has come but haven't been announced yet. Left where they are."""
        now = self.now().astimezone()
        return [i for i in self.upcoming() if i.due_at <= now]

    def due(self) -> "list[Item]":
        """Items whose time has come; removed as they are returned (each fires once)."""
        now = self.now().astimezone()  # naive clock = local time
        fired = [i for i in self._items if i.due_at <= now]
        if fired:
            self._items = [i for i in self._items if i not in fired]
            self._save()
        return sorted(fired, key=lambda i: i.due_at)


def say_span(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    parts = [f"{h} hour{'s' * (h != 1)}" if h else "", f"{m} minute{'s' * (m != 1)}" if m else "",
             f"{s} second{'s' * (s != 1)}" if s and not h else ""]
    parts = [p for p in parts if p]
    return " and ".join(parts) if parts else "0 seconds"
