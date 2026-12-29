"""Reminders reach your phone when they're due, whatever Jarvis is doing."""

import asyncio
from datetime import timedelta

from jammyvoice.core import orchestrator as orch
from jammyvoice.core import serverwatch as sw
from jammyvoice.core.states import AssistantState as S
from jammyvoice.core.states import Trigger as T
from jammyvoice.tools.scheduler import Scheduler
from tests.core.test_orchestrator import make


def ready(tmp_path, monkeypatch, topic=True, works=lambda n: True):
    a, sent = make(), []
    a.root = tmp_path
    if topic:
        (tmp_path / ".env").write_text("NTFY_TOPIC=t\n")
    clock = [a.fake_platform.now()]
    a.scheduler = Scheduler(tmp_path / "r.json", lambda: clock[0])
    monkeypatch.setattr(sw, "push", lambda *x: sent.append(x) or works(len(sent)))
    return a, sent, clock


async def finish(a):
    for t in a._phoned.values():
        if t is not None:
            await t


async def test_a_due_reminder_goes_once_and_a_timer_doesnt(tmp_path, monkeypatch):
    a, sent, clock = ready(tmp_path, monkeypatch)
    a.scheduler.add_reminder(clock[0] + timedelta(seconds=60), "Call Sam")
    a.scheduler.add_timer(60, "tea")
    a._reminders_to_phone()
    assert not a._phoned  # not yet
    clock[0] += timedelta(seconds=61)
    for _ in range(3):
        a._reminders_to_phone()
    await finish(a)
    assert sent == [("t", "Reminder", "Call Sam")]
    assert len(a.scheduler.due()) == 2  # still there for him to say out loud


async def test_it_goes_on_time_while_hes_muted(tmp_path, monkeypatch):
    a, sent, clock = ready(tmp_path, monkeypatch)
    monkeypatch.setattr(orch, "SCHEDULER_TICK_S", 0.01)
    a.scheduler.add_reminder(clock[0], "Call Sam")
    a.dispatch(T.MUTE)
    assert a.state is S.MUTED
    task = asyncio.ensure_future(a._tick_scheduler())
    try:
        async with asyncio.timeout(3):
            while not sent:
                await asyncio.sleep(0.01)
        assert len(a.scheduler.upcoming()) == 1  # he'll say it when he's back
    finally:
        task.cancel()


async def test_late_ones_say_when_they_were_for(tmp_path, monkeypatch):
    a, sent, clock = ready(tmp_path, monkeypatch)
    item = a.scheduler.add_reminder(clock[0], "Call Sam")
    clock[0] += timedelta(hours=2)
    a._reminders_to_phone()
    await finish(a)
    assert f"this was for {item.due_at.astimezone():%H:%M}" in sent[0][2]


async def test_it_tries_again_when_the_internet_is_out(tmp_path, monkeypatch):
    a, sent, clock = ready(tmp_path, monkeypatch, works=lambda n: n == 3)
    slept = []

    async def sleep(s):
        slept.append(s)

    await a._phone_reminder("t", a.scheduler.add_reminder(clock[0], "x"), sleep)
    assert len(sent) == 3 and slept == [0, 15, 60]


async def test_without_phone_alerts_nothing_is_sent(tmp_path, monkeypatch):
    a, sent, clock = ready(tmp_path, monkeypatch, topic=False)
    a.scheduler.add_reminder(clock[0], "x")
    a._reminders_to_phone()
    await finish(a)
    assert not sent
