from datetime import datetime, timedelta, timezone

from jammyvoice.tools.scheduler import Scheduler, say_span

T0 = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


def test_persists_and_reloads(tmp_path):
    c = Clock()
    s = Scheduler(tmp_path / "r.json", c)
    t = s.add_timer(300, "tea")
    s.add_reminder(T0 + timedelta(hours=2), "call mum")
    again = Scheduler(tmp_path / "r.json", c)
    assert [i.text for i in again.upcoming()] == ["tea", "call mum"]
    assert again.upcoming()[0].id == t.id


def test_due_fires_once(tmp_path):
    c = Clock()
    s = Scheduler(tmp_path / "r.json", c)
    s.add_timer(60, "eggs")
    assert s.due() == []
    c.t += timedelta(seconds=61)
    assert [i.text for i in s.due()] == ["eggs"]
    assert s.due() == [] and s.upcoming() == []


def test_overdue_at_load_fires_on_start(tmp_path):
    c = Clock()
    Scheduler(tmp_path / "r.json", c).add_reminder(T0 + timedelta(minutes=5), "stretch")
    c.t += timedelta(hours=1)  # the app was off when it came due
    s = Scheduler(tmp_path / "r.json", c)
    assert [i.text for i in s.due()] == ["stretch"]


def test_cancel(tmp_path):
    s = Scheduler(tmp_path / "r.json", Clock())
    t = s.add_timer(60)
    assert s.cancel(t.id.upper()) is not None
    assert s.upcoming() == [] and s.cancel("nope") is None


def test_corrupt_file_starts_empty(tmp_path):
    (tmp_path / "r.json").write_text("{not json")
    assert Scheduler(tmp_path / "r.json", Clock()).upcoming() == []


def test_say_span():
    assert say_span(300) == "5 minutes"
    assert say_span(90) == "1 minute and 30 seconds"
    assert say_span(3600 + 120) == "1 hour and 2 minutes"
