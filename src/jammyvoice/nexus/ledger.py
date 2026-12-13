"""JARVIS's own record of the jobs it handed to NEXUS (data/delegations.json).

It survives a restart, so open jobs are picked up again and a result that arrived while JARVIS was off is
still announced, once. Pure apart from the file; nothing here talks to NEXUS or speaks.
"""

import json
import logging
import os
import re
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from jammyvoice.nexus.port import FINAL, JobView

log = logging.getLogger(__name__)
KEEP_FINISHED = 50
_WORD = re.compile(r"[a-z0-9']{3,}")
_STOP = {"the", "and", "for", "that", "this", "job", "one", "nexus", "about", "with", "report", "research"}


@dataclass
class Record:
    job_id: str
    objective: str  # the user's own words, cut short: how the job is named aloud
    capability: str
    state: str
    progress: float
    note: str
    created: float
    updated: float
    told: str = ""  # the news last given (see news), so nothing is said twice

    @property
    def final(self) -> bool:
        return self.state in FINAL

    @property
    def news(self) -> str:
        """What there is to tell: the state, and for a question the question itself (a new one is new news)."""
        return f"{self.state}:{self.note}" if self.state == "waiting_for_user" else self.state

    @property
    def name(self) -> str:
        """A short way to say which job: the first few words of the objective."""
        words = self.objective.split()
        return " ".join(words[:8]) + ("..." if len(words) > 8 else "")


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


class Ledger:
    def __init__(self, path: Path | None, now: Callable[[], float]):
        self.path, self.now = path, now
        self._lock = threading.Lock()
        self.jobs: dict[str, Record] = {}
        self.quiet = False
        self._load()

    def _load(self) -> None:
        if self.path is None:
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.quiet = bool(raw.get("quiet"))
            for d in raw.get("jobs") or []:
                r = Record(**d)
                self.jobs[r.job_id] = r
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, AttributeError) as e:
            log.warning("delegations file unreadable; starting empty", extra={"error": str(e)})
            self.jobs = {}

    def _save(self) -> None:
        if self.path is None:
            return
        finished = sorted((r for r in self.jobs.values() if r.final), key=lambda r: r.updated)
        for r in finished[:-KEEP_FINISHED] if len(finished) > KEEP_FINISHED else []:
            del self.jobs[r.job_id]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"quiet": self.quiet, "jobs": [asdict(r) for r in self.jobs.values()]},
                                  indent=1), encoding="utf-8")
        os.replace(tmp, self.path)  # the whole file or the old one, never half

    def add(self, view: JobView, objective: str) -> Record:
        with self._lock:
            t = self.now()
            r = self.jobs.get(view.job_id)
            if r is None:  # a repeat of the same request is the same job: keep its first record
                r = Record(view.job_id, objective[:300], view.capability, view.state, view.progress, view.note, t, t)
                self.jobs[r.job_id] = r
            self._save()
            return r

    def update(self, view: JobView) -> tuple[Record, bool] | None:
        """Apply what NEXUS says now. Returns the record and whether anything a person would notice changed."""
        with self._lock:
            r = self.jobs.get(view.job_id)
            if r is None:
                return None
            if r.final:
                return r, False  # finished is finished: a late or odd answer can't reopen it
            changed = (view.state, view.note) != (r.state, r.note) or abs(view.progress - r.progress) >= 0.05
            if changed:
                r.state, r.progress, r.note, r.updated = view.state, view.progress, view.note, self.now()
                if r.state in ("queued", "running"):
                    r.told = ""  # back at work: whatever it says next is news again
                self._save()
            return r, changed

    def end(self, job_id: str, state: str, note: str) -> Record | None:
        """Close a job from this side (NEXUS lost it, or stopped answering for too long)."""
        with self._lock:
            r = self.jobs.get(job_id)
            if r is None or r.final:
                return r
            r.state, r.note, r.updated = state, note, self.now()
            self._save()
            return r

    def mark_told(self, job_id: str) -> None:
        with self._lock:
            r = self.jobs.get(job_id)
            if r is not None and r.told != r.news:
                r.told = r.news
                self._save()

    def set_quiet(self, on: bool) -> None:
        with self._lock:
            self.quiet = on
            self._save()

    def open(self) -> list[Record]:
        return sorted((r for r in self.jobs.values() if not r.final), key=lambda r: r.created)

    def recent(self, n: int = 5) -> list[Record]:
        return sorted(self.jobs.values(), key=lambda r: r.updated, reverse=True)[:n]

    def untold(self) -> list[Record]:
        """Jobs whose news hasn't been given: finished, failed or waiting for you, and not yet said."""
        return sorted((r for r in self.jobs.values()
                       if r.state in ("succeeded", "failed", "expired", "waiting_for_user") and r.told != r.news),
                      key=lambda r: r.updated)

    def pick(self, words: str, want: Callable[[Record], bool] = lambda r: True) -> Record | None:
        """The job the user means: the one sharing the most words with what they said, else the latest."""
        cands = [r for r in self.jobs.values() if want(r)]
        if not cands:
            return None
        cands.sort(key=lambda r: r.updated, reverse=True)
        said = _words(words)
        if not said:
            return cands[0]
        best = max(cands, key=lambda r: len(said & _words(r.objective)))  # max keeps the newest of equals
        return best if said & _words(best.objective) else None
