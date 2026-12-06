"""Jammy Mobile: paired phones, and the link a connected phone's turns go through.

Pairing works like pairing a TV app: you ask Jarvis on the PC to pair a phone, it shows a
6-digit code for 5 minutes, and the phone sends that code once. In return the phone gets its own
long token, which it keeps in the iOS Keychain. The PC stores only a hash of it
(data/phones.json), so the file is no use to anyone who reads it. "Forget my phones" revokes them all.

The desktop API token is never given to a phone.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

CODE_TTL_S = 300
CODE_TRIES = 5
AUDIO_CHUNK = 32 * 1024  # binary frames stay well under the API's 64 KB cap


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Phones:
    """Paired phones. Loop thread only."""

    def __init__(self, path: Path | None, now: Callable[[], float] = time.time):
        self.path, self._now = path, now
        self._code: str | None = None
        self._code_until = 0.0
        self._tries = 0
        self._paired: list[dict] = []
        if path is not None and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self._paired = [p for p in data.get("phones", []) if isinstance(p, dict) and p.get("hash")]
            except (OSError, ValueError):
                log.warning("phones: couldn't read the paired phones; none are paired")

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"phones": self._paired}, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def new_code(self) -> str:
        """A fresh 6-digit code, good for 5 minutes and 5 tries. Any earlier code stops working."""
        self._code = f"{secrets.randbelow(1_000_000):06d}"
        self._code_until = self._now() + CODE_TTL_S
        self._tries = 0
        return self._code

    def redeem(self, code: str, name: str) -> str | None:
        """The phone's code, once. Right: a new token for it. Wrong: None (and a try used up)."""
        if self._code is None or self._now() > self._code_until:
            self._code = None
            return None
        self._tries += 1
        ok = isinstance(code, str) and hmac.compare_digest(code.strip().encode(), self._code.encode())
        if not ok:
            if self._tries >= CODE_TRIES:
                self._code = None  # too many guesses: ask Jarvis for a new code
            return None
        self._code = None
        token = secrets.token_urlsafe(32)
        name = " ".join(str(name or "Phone").split())[:40] or "Phone"
        self._paired.append({"name": name, "hash": _hash(token), "paired": int(self._now())})
        self._save()
        log.info("phone paired", extra={"phone": name})
        return token

    def check(self, token) -> str | None:
        """The phone's name if this token is one of ours, else None."""
        if not isinstance(token, str) or len(token) < 20:
            return None
        h = _hash(token)
        for p in self._paired:
            if hmac.compare_digest(p["hash"], h):
                return p["name"]
        return None

    def names(self) -> list[str]:
        return [p["name"] for p in self._paired]

    def forget_all(self) -> int:
        n = len(self._paired)
        self._paired, self._code = [], None
        self._save()
        return n


class PhoneLink:
    """One connected phone. The turns it starts speak through it and ask it to do things."""

    def __init__(self, name: str, send: Callable[[str | bytes], Awaitable[None]]):
        self.name = name
        self._send = send
        self._lock = asyncio.Lock()  # an audio header and its frames must not interleave with anything
        self._pending: dict[str, asyncio.Future] = {}
        self.alive = True
        self.conn = None  # the server's connection, so it can be closed
        self.music = ""  # the phone's music app, as its Settings say: "spotify", "amazon" or "youtube"

    async def send(self, obj: dict) -> None:
        if not self.alive:
            raise ConnectionError("the phone is gone")
        async with self._lock:
            await self._send(json.dumps(obj))

    async def send_audio(self, turn_id: str, seq: int, pcm: np.ndarray, rate: int) -> None:
        """One piece of speech: a JSON header, then the 16-bit little-endian mono PCM in binary frames."""
        if not self.alive:
            raise ConnectionError("the phone is gone")
        data = np.asarray(pcm, dtype="<i2").tobytes()
        async with self._lock:
            await self._send(json.dumps({"type": "audio", "turn_id": turn_id, "seq": seq, "rate": rate,
                                         "bytes": len(data)}))
            for i in range(0, len(data), AUDIO_CHUNK):
                await self._send(data[i:i + AUDIO_CHUNK])

    async def ask(self, action: dict, timeout: float = 8.0) -> dict:
        """Ask the phone to do something and wait for what actually happened. Never assumes success."""
        aid = secrets.token_hex(4)
        fut = asyncio.get_running_loop().create_future()
        self._pending[aid] = fut
        try:
            await self.send({"type": "action", "id": aid, **action})
            got = await asyncio.wait_for(fut, timeout)
            return got if isinstance(got, dict) else {"ok": False, "detail": "The phone gave no answer."}
        except TimeoutError:
            return {"ok": False, "detail": "The phone didn't answer in time."}
        except ConnectionError:
            return {"ok": False, "detail": "The phone disconnected."}
        finally:
            self._pending.pop(aid, None)

    def resolve(self, aid, result) -> None:
        fut = self._pending.get(aid) if isinstance(aid, str) else None
        if fut is not None and not fut.done():
            fut.set_result(result if isinstance(result, dict) else {})

    def close(self) -> None:
        self.alive = False
        for fut in self._pending.values():
            if not fut.done():
                fut.set_result({"ok": False, "detail": "The phone disconnected."})


class RemotePlayer:
    """Plays a turn's speech on the phone instead of the PC speakers. Same shape as audio.Player.

    Audio is sent a little ahead of real time (LEAD_S) and the call returns when the phone should
    have finished playing it, so "speaking" on the PC lasts as long as the phone is talking."""

    LEAD_S = 1.5

    def __init__(self, link: PhoneLink, turn_id: str):
        self.link, self.turn_id = link, turn_id
        self._stop = asyncio.Event()

    async def _nap(self, s: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), max(0.0, s))
        except TimeoutError:
            pass

    async def play(self, chunks: AsyncIterator[np.ndarray], rate: int, on_first_audio=None) -> bool:
        self._stop.clear()
        loop = asyncio.get_running_loop()
        start, sent_s, seq = None, 0.0, 0
        try:
            async for pcm in chunks:
                if self._stop.is_set():
                    return False
                if pcm is None or not np.size(pcm):
                    continue
                if start is None:
                    start = loop.time()
                    if on_first_audio is not None:
                        on_first_audio()
                await self.link.send_audio(self.turn_id, seq, pcm, rate)
                seq += 1
                sent_s += np.size(pcm) / rate
                ahead = sent_s - (loop.time() - start)
                if ahead > self.LEAD_S:
                    await self._nap(ahead - self.LEAD_S)
            if start is not None:
                await self._nap(sent_s - (loop.time() - start) + 0.2)
            if self._stop.is_set():
                return False
            await self.link.send({"type": "audio_done", "turn_id": self.turn_id})
            return True
        except ConnectionError:
            return False
        except Exception:  # noqa: BLE001 - a dropped socket ends the speech, not the turn
            log.info("phone audio stopped: the connection dropped")
            return False

    def stop(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        if self.link.alive:
            asyncio.ensure_future(self._tell_stop())

    async def _tell_stop(self) -> None:
        try:
            await self.link.send({"type": "audio_stop", "turn_id": self.turn_id})
        except Exception:  # noqa: BLE001
            pass

    # audio.Player's other members, for code that asks
    def level(self) -> float:
        return 0.0
