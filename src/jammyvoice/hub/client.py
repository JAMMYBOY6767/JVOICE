"""The window's line to the assistant: the local API's WebSocket, on its own thread, reconnecting by itself.

Messages arrive as Qt signals on the UI thread. The token is sent in the hello and nowhere else:
never logged, never shown."""

from __future__ import annotations

import asyncio
import json
import logging
import threading

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)

RETRY_MAX_S = 4.0


class HubClient(QObject):
    message = Signal(object)  # one decoded JSON message from Jarvis
    linkChanged = Signal(bool)  # connected or not
    problem = Signal(str)  # why it can't connect, in words

    def __init__(self, url: str, token: str, parent=None):
        super().__init__(parent)
        self.url, self._token = url, token
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, name="hub-link", daemon=True)
        self._ws = None
        self._stopping = False

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        ws = self._ws
        if ws is not None and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(ws.close(), self._loop)
        self._thread.join(2)

    def send(self, obj: dict) -> bool:
        """Any thread. False when not connected."""
        ws = self._ws
        if ws is None or self._loop.is_closed():
            return False
        asyncio.run_coroutine_threadsafe(self._send(ws, obj), self._loop)
        return True

    @staticmethod
    async def _send(ws, obj: dict) -> None:
        try:
            await ws.send(json.dumps(obj))
        except Exception:  # noqa: BLE001 -- a dropped link reconnects on its own
            pass

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        finally:
            self._loop.close()

    async def _main(self) -> None:
        from websockets.asyncio.client import connect
        from websockets.exceptions import ConnectionClosed

        delay = 0.5
        while not self._stopping:
            why = ""
            try:
                async with connect(self.url, open_timeout=3, ping_interval=20, max_size=8 * 1024 * 1024) as ws:
                    await ws.send(json.dumps({"type": "hello", "token": self._token, "client": "hub",
                                              "levels": True, "music": True, "weather": True}))
                    first = json.loads(await asyncio.wait_for(ws.recv(), 5))
                    if not isinstance(first, dict) or first.get("type") != "ready":
                        raise ConnectionError("unexpected hello reply")
                    self._ws, delay = ws, 0.5
                    self.linkChanged.emit(True)
                    self.problem.emit("")
                    self.message.emit(first)
                    await ws.send(json.dumps({"type": "history", "n": 120}))
                    await ws.send(json.dumps({"type": "overview"}))
                    async for raw in ws:
                        if isinstance(raw, bytes):
                            continue
                        try:
                            self.message.emit(json.loads(raw))
                        except ValueError:
                            continue
            except ConnectionClosed as e:
                code = e.rcvd.code if e.rcvd is not None else None
                why = "The app's key doesn't match Jarvis's. Check JAMMYVOICE_API_TOKEN in .env." \
                    if code == 4003 else "Lost the connection to Jarvis."
            except (OSError, TimeoutError, asyncio.TimeoutError):
                why = "Can't reach Jarvis yet. Trying again."
            except Exception as e:  # noqa: BLE001
                why = f"Can't reach Jarvis ({type(e).__name__})."
            finally:
                if self._ws is not None:
                    self._ws = None
                    self.linkChanged.emit(False)
            if self._stopping:
                break
            self.problem.emit(why)
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_S)
