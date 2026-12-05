"""In-process event bus. Core, UI, log and API all read the same stream.

publish() never blocks: a slow subscriber loses its oldest events, not the pipeline.
"""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Event:
    type: str
    turn_id: str | None
    data: dict[str, Any]
    ts: float = field(default_factory=time.time)


class EventBus:
    def __init__(self, maxsize: int = 1000):
        self._maxsize = maxsize
        self._subs: list[asyncio.Queue[Event]] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue[Event]:
        q: asyncio.Queue[Event] = asyncio.Queue(self._maxsize)
        self._subs.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[Event]) -> None:
        if q in self._subs:
            self._subs.remove(q)

    def publish(self, ev: Event) -> None:
        """Call from the loop thread only."""
        for q in self._subs:
            if q.full():
                q.get_nowait()
            q.put_nowait(ev)

    def publish_threadsafe(self, ev: Event) -> None:
        if self._loop is None:
            raise RuntimeError("EventBus.bind(loop) not called")
        self._loop.call_soon_threadsafe(self.publish, ev)
