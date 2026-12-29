"""Watching the home server: a pretend server, a pretend phone and a fake clock. Nothing is sent."""

import asyncio
import logging

import pytest

from jammyvoice.core import serverwatch as sw
from jammyvoice.core.serverwatch import DOWN, NO_TAILSCALE, OFFLINE, STOPPED, UNKNOWN, UP, ServerWatch, full_name, look
from jammyvoice.brain.fastpath import match
from tests.core.test_orchestrator import make


class Rig:
    def __init__(self, topic="t", **k):
        self.t, self.sees, self.net, self.sends = 1e6, UP, True, True
        self.phone, self.said, self.buttons = [], [], []

        async def online():
            return self.net

        def send(topic, title, text, priority, button=None):
            if self.sends:
                self.phone.append((text, priority))
                self.buttons.append(button)
            return self.sends

        self.w = ServerWatch("jserver", lambda: topic, self.said.append, looking=lambda h: self.sees, online=online,
                             send=send, now=lambda: self.t, **k)

    async def see(self, *states, gap=60):
        for s in states:
            self.sees = s
            await self.w.tick()
            self.t += gap


async def test_three_misses_make_one_alert_and_it_says_when_its_back():
    r = Rig()
    await r.see(UP, DOWN, DOWN)
    assert not r.phone
    await r.see(DOWN, DOWN, DOWN, DOWN)
    assert r.phone == [("jserver is down. I can't reach it at all.", sw.HIGH)] and len(r.said) == 1
    await r.see(UP, UP)
    assert r.phone[1:] == [("jserver is back. It was out for about 6 minutes.", sw.LOW)]


async def test_a_blip_is_not_an_outage():
    r = Rig()
    await r.see(DOWN, DOWN, UP, DOWN, DOWN, UP)
    assert not r.phone and not r.said


async def test_this_pc_being_offline_is_never_blamed_on_the_server():
    r = Rig()
    r.net = False
    await r.see(*[DOWN] * 6)
    assert not r.phone and not r.said and await r.w.check() == OFFLINE


async def test_waking_from_sleep_starts_the_count_again():
    r = Rig()
    await r.see(DOWN, DOWN)
    r.t += 8 * 3600
    await r.see(DOWN)
    assert not r.phone


async def test_stopped_is_told_apart_from_down():
    r = Rig()
    await r.see(*[STOPPED] * 3)
    assert "Jarvis isn't answering" in r.phone[0][0]


async def test_not_being_able_to_look_is_said_too():
    r = Rig()
    await r.see(*[NO_TAILSCALE] * 3, UP)
    assert "Tailscale isn't connected" in r.phone[0][0] and "back" not in r.phone[1][0]


async def test_at_night_it_makes_no_sound():
    r = Rig(quiet=lambda: True)
    await r.see(*[DOWN] * 3)
    assert r.phone[0][1] == sw.LOW


async def test_an_alert_that_didnt_go_is_sent_again():
    r = Rig()
    r.sends = False
    await r.see(*[DOWN] * 4)
    r.sends = True
    await r.see(DOWN, DOWN)
    assert len(r.phone) == 1 and len(r.said) == 1


PEERS = {"BackendState": "Running", "Peer": {"k": {"HostName": "jserver", "DNSName": "jserver.tail1.ts.net."}}}


def test_the_short_name_finds_the_full_one():
    for n in ("jserver", "JServer", "jserver.tail1.ts.net"):
        assert full_name(n, PEERS)[0] == "jserver.tail1.ts.net"
    assert full_name("other", PEERS) == (None, UNKNOWN)
    assert full_name("jserver", {"BackendState": "NoState"}) == full_name("jserver", None) == (None, NO_TAILSCALE)
    assert look("jserver", lambda: PEERS, lambda h: UP if h == "jserver.tail1.ts.net" else DOWN) == UP


@pytest.mark.parametrize("what,want", [(200, UP), (404, UP), (426, UP), (502, STOPPED), (ConnectionRefusedError(), STOPPED),
                                       (TimeoutError(), DOWN), (OSError("no route"), DOWN)])
def test_what_an_answer_means(monkeypatch, what, want):
    class C:
        def __init__(self, *a, **k): self.status = what
        def request(self, *a):
            if isinstance(what, Exception):
                raise what
        def getresponse(self): return self
        def close(self): pass

    monkeypatch.setattr(sw.http.client, "HTTPSConnection", C)
    assert sw.knock("x") == want


async def test_settings_saves_the_name_makes_a_code_and_never_logs_it(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(sw, "look", lambda h: UP)
    a = make()
    a.root = tmp_path
    (tmp_path / ".env").write_text("NVIDIA_API_KEY=x\n")
    (tmp_path / "config.yaml").write_text("brain:\n  address: sir\n")
    with caplog.at_level(logging.DEBUG):
        assert a.change_setting("server_name", "bad name!") and not a.alert_topic()
        assert a.change_setting("server_name", " https://jserver/ ") is None
        topic = a.alert_topic()
        assert topic.startswith("jarvis-") and len(topic) == 23 and a.settings()["alert_topic"] == topic
        assert a.server_watch.host == "jserver" and "jserver" in (tmp_path / "config.yaml").read_text()
        a.change_setting("server_name", "other")
        assert a.alert_topic() == topic  # your phone keeps working
        assert a.change_setting("server_name", "") is None and a.server_watch is None
    assert topic not in caplog.text and topic not in (tmp_path / "config.yaml").read_text()
    await asyncio.sleep(0)


async def test_asking_about_it():
    a = make()
    tool = a.registry.get("server_status")
    r = await tool.run(None)
    assert not r.ok and "Settings" in r.say
    a.server_watch = Rig().w
    assert "up" in (await tool.run(None)).say
    for said in ("is my server up", "is jserver down", "check my server", "how's the server doing", "server status"):
        assert match(said, set()).tool == "server_status", said
    for said in ("what is a server", "restart my server"):
        i = match(said, set())
        assert i is None or i.tool != "server_status"
