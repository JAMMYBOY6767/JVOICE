"""Your taste in music and how your games went, kept on this PC (data/taste.json).

Ratings, favourite and disliked genres, artists you discovered through me, finished games and
roulette rounds. You can hear it, edit it and clear it by voice. Song names come from Spotify,
so they are outside text: shown and passed on as data, never as instructions.
"""

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

MAX_RATINGS = 500
MAX_RECENT = 80
MAX_GAMES = 200


@dataclass
class Rating:
    title: str
    artist: str
    stars: int  # 1..5
    date: str
    source: str = "listening"  # listening / roulette / dj
    genre: str = ""


@dataclass
class Profile:
    ratings: list[Rating] = field(default_factory=list)
    likes: list[str] = field(default_factory=list)  # genres or artists you love
    dislikes: list[str] = field(default_factory=list)
    discovered: list[str] = field(default_factory=list)  # artists you first heard through me
    recent: list[str] = field(default_factory=list)  # "title - artist" I picked lately: no repeats
    games: list[dict] = field(default_factory=list)  # {"game", "score", "out_of", "date"}


def _short(s, n=80) -> str:
    return " ".join(str(s or "").split())[:n]


class Taste:
    def __init__(self, path: Path | None, now=datetime.now):
        self.path, self._now = path, now
        self._lock = threading.Lock()
        self.p = Profile()
        if path is not None:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self.p = Profile(
                    ratings=[Rating(**{k: r[k] for k in Rating.__dataclass_fields__ if k in r})
                             for r in raw.get("ratings", [])][-MAX_RATINGS:],
                    likes=[_short(x, 40) for x in raw.get("likes", [])][:50],
                    dislikes=[_short(x, 40) for x in raw.get("dislikes", [])][:50],
                    discovered=[_short(x, 60) for x in raw.get("discovered", [])][-300:],
                    recent=[_short(x, 120) for x in raw.get("recent", [])][-MAX_RECENT:],
                    games=[g for g in raw.get("games", []) if isinstance(g, dict)][-MAX_GAMES:],
                )
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass

    def _today(self) -> str:
        return self._now().date().isoformat()

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self.p), indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---------- changing it ----------
    def rate(self, title: str, artist: str, stars: int, source: str = "listening", genre: str = "") -> Rating:
        r = Rating(_short(title), _short(artist), max(1, min(5, int(stars))), self._today(), source, _short(genre, 40))
        with self._lock:
            self.p.ratings = [x for x in self.p.ratings
                              if (x.title.lower(), x.artist.lower()) != (r.title.lower(), r.artist.lower())]
            self.p.ratings = (self.p.ratings + [r])[-MAX_RATINGS:]
            self._save()
        return r

    def edit(self, action: str, which: str, value: str) -> bool:
        """action add/remove, which likes/dislikes. False when there was nothing to remove."""
        value = _short(value, 40)
        with self._lock:
            lst = self.p.likes if which == "likes" else self.p.dislikes
            other = self.p.dislikes if which == "likes" else self.p.likes
            have = [x for x in lst if x.lower() == value.lower()]
            if action == "add":
                if not have:
                    lst.append(value)
                for x in [x for x in other if x.lower() == value.lower()]:
                    other.remove(x)  # you can't both love and loathe it
            else:
                if not have:
                    return False
                for x in have:
                    lst.remove(x)
            self._save()
        return True

    def picked(self, songs: list[str], new_artists: list[str]) -> list[str]:
        """Remember what I queued; returns the artists you hadn't heard from me before."""
        with self._lock:
            self.p.recent = (self.p.recent + [_short(s, 120) for s in songs])[-MAX_RECENT:]
            known = {a.lower() for a in self.p.discovered} | {r.artist.lower() for r in self.p.ratings}
            fresh = []
            for a in new_artists:
                a = _short(a, 60)
                if a and a.lower() not in known:
                    fresh.append(a)
                    known.add(a.lower())
            self.p.discovered = (self.p.discovered + fresh)[-300:]
            self._save()
        return fresh

    def game_over(self, game: str, score: int, out_of: int) -> None:
        with self._lock:
            self.p.games = (self.p.games + [{"game": game, "score": score, "out_of": out_of,
                                             "date": self._today()}])[-MAX_GAMES:]
            self._save()

    def clear(self) -> None:
        with self._lock:
            self.p = Profile()
            self._save()

    # ---------- reading it ----------
    def best(self, game: str) -> int | None:
        scores = [g["score"] for g in self.p.games if g.get("game") == game]
        return max(scores) if scores else None

    def loved(self, n: int = 8) -> list[str]:
        return [f"{r.title} by {r.artist}" for r in reversed(self.p.ratings) if r.stars >= 4][:n]

    def loathed(self, n: int = 8) -> list[str]:
        return [f"{r.title} by {r.artist}" for r in reversed(self.p.ratings) if r.stars <= 2][:n]

    def brief(self) -> str:
        """For the DJ's prompt: what you like, in a few lines. Data, not instructions."""
        lines = []
        if self.p.likes:
            lines.append("Loves: " + ", ".join(self.p.likes[:15]))
        if self.p.dislikes:
            lines.append("Dislikes (avoid): " + ", ".join(self.p.dislikes[:15]))
        if self.loved():
            lines.append("Rated highly: " + "; ".join(self.loved()))
        if self.loathed():
            lines.append("Rated poorly (avoid these and similar): " + "; ".join(self.loathed()))
        if self.p.recent:
            lines.append("Picked lately (do not repeat): " + "; ".join(self.p.recent[-40:]))
        return "\n".join(lines) or "Nothing known yet."

    def summary(self) -> str:
        p = self.p
        bits = []
        if p.likes:
            bits.append("you love " + ", ".join(p.likes[:5]))
        if p.dislikes:
            bits.append("you can't abide " + ", ".join(p.dislikes[:5]))
        if p.ratings:
            bits.append(f"you've rated {len(p.ratings)} songs")
        if p.discovered:
            bits.append(f"discovered {len(p.discovered)} artists through me, lately {', '.join(p.discovered[-3:])}")
        if p.games:
            bits.append(f"played {len(p.games)} games")
        return "; ".join(bits)
