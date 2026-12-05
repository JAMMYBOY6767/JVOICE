import asyncio

import pytest

from jammyvoice.config.schema import TutorialConfig
from jammyvoice.core.tutor import Tutor

A = bytes([10] * 16)
B = bytes([200] * 16)
B_WIGGLE = bytes([200] * 15 + [215])  # a spinner: a tiny change, still "settled"


class Rig:
    def __init__(self, replies=(), idle=True, screens=None):
        self.t = 0.0
        self.replies = list(replies)
        self.said: list[str] = []
        self.signs: list[str | None] = []
        self.looked: list[tuple[str, list[str]]] = []
        self.idle = idle
        self.screen = A
        self.gate: asyncio.Event | None = None
        self.tutor = Tutor(TutorialConfig(), "sir", self.fingerprint, self.look, self.said.append,
                           lambda: self.idle, self.signs.append, clock=lambda: self.t)

    async def fingerprint(self):
        return self.screen

    async def look(self, goal, steps):
        self.looked.append((goal, list(steps)))
        if self.gate is not None:
            await self.gate.wait()
        r = self.replies.pop(0) if self.replies else "SAME"
        if isinstance(r, Exception):
            raise r
        return r

    async def tick(self, dt=1.5):
        self.t += dt
        await self.tutor.tick()


async def started(rig, goal="install OBS"):
    rig.tutor.start(goal)
    await rig.tick()
    return rig


async def test_start_looks_at_once_and_speaks_the_step():
    r = await started(Rig(["Double-click the OBS installer in Downloads."]))
    assert r.said == ["Right, sir. I'll watch and tell you each step.", "Double-click the OBS installer in Downloads."]
    assert r.looked == [("install OBS", [])] and r.signs == ["install OBS"] and r.tutor.active


async def test_same_says_nothing():
    r = await started(Rig(["Click Next.", "SAME"]))
    r.tutor.next()
    await r.tick()
    assert r.said[-1] == "Click Next." and len(r.said) == 2


async def test_near_repeat_counts_as_same():
    r = await started(Rig(["Click Next.", "Click Next!"]))
    r.tutor.next()
    await r.tick()
    assert r.said.count("Click Next.") == 1 and len(r.said) == 2


async def test_done_speaks_and_ends():
    r = await started(Rig(["DONE: OBS is installed, sir."]))
    assert r.said[-1] == "OBS is installed, sir." and not r.tutor.active and r.signs[-1] is None


async def test_unsure_said_once_until_a_new_step():
    r = await started(Rig(["UNSURE: I can't see an installer.", "UNSURE: Still can't.", "Click Next.",
                           "UNSURE: Hmm."]))
    for _ in range(3):
        r.tutor.next()
        await r.tick()
    assert r.said[1:] == ["I can't see an installer.", "Click Next.", "Hmm."]


async def test_looks_only_after_change_and_settle_and_interval():
    r = await started(Rig(["Click Next.", "Click Install."]))
    await r.tick()  # nothing changed
    r.screen = B
    await r.tick()  # changed, not settled yet (last tick saw A)
    assert len(r.looked) == 1
    await r.tick()  # settled on B, 4.5 s since the look
    assert len(r.looked) == 2 and r.said[-1] == "Click Install."


async def test_small_motion_still_settles():
    r = await started(Rig(["Click Next.", "Wait for it to finish."]))
    r.screen = B
    await r.tick()
    r.screen = B_WIGGLE
    await r.tick(3)
    assert len(r.looked) == 2


async def test_look_interval_is_respected():
    r = await started(Rig(["One.", "Two."]))
    r.screen = B
    await r.tick(0.5)
    await r.tick(0.5)  # settled but only 1 s since the look
    assert len(r.looked) == 1
    await r.tick(3.0)
    assert len(r.looked) == 2


async def test_no_look_while_busy():
    r = Rig(["Click Next."], idle=False)
    await started(r)
    assert r.looked == [] and r.said == ["Right, sir. I'll watch and tell you each step."]


async def test_next_waits_for_idle_then_looks():
    r = await started(Rig(["Click Next.", "Click Install."]))
    r.idle = False
    r.tutor.next()
    await r.tick()
    assert len(r.looked) == 1
    r.idle = True
    await r.tick()
    assert len(r.looked) == 2 and r.said[-1] == "Click Install."


@pytest.mark.parametrize("reply,said", [("same", None), ("  SAME.  ", None), ("Same", None),
                                        ("done: All set.", "All set."), ("Done", "That's done, sir.")])
async def test_reply_parsing_is_forgiving(reply, said):
    r = await started(Rig([reply]))
    assert (r.said[1:] or [None])[-1] == said


async def test_empty_reply_is_a_failure():
    r = await started(Rig(["", ""]))
    r.tutor.next()
    await r.tick(30)
    assert r.said[-1] == "I can't see the screen right now, sir."


async def test_restart_replaces_goal():
    r = await started(Rig(["Click Next.", "Open Settings."]))
    r.tutor.start("change my wallpaper")
    await r.tick()
    assert r.looked[-1] == ("change my wallpaper", []) and r.said[-1] == "Open Settings."


async def test_stop_during_look_drops_the_reply():
    r = Rig(["Click Next."])
    r.gate = asyncio.Event()
    r.tutor.start("install OBS")
    r.t += 1.5
    task = asyncio.ensure_future(r.tutor.tick())
    await asyncio.sleep(0)
    r.tutor.stop("kill")
    r.gate.set()
    await task
    assert "Click Next." not in r.said and not r.tutor.active and r.signs[-1] is None


async def test_two_failures_say_so_once_and_back_off():
    r = await started(Rig([OSError("net"), OSError("net"), OSError("net"), "Click Next."]))
    assert r.said == ["Right, sir. I'll watch and tell you each step."]
    r.tutor.next()
    await r.tick()  # second failure: said once, back off 8 s
    assert r.said[-1] == "I can't see the screen right now, sir."
    r.tutor.next()
    await r.tick(4)
    assert len(r.looked) == 2  # still backing off
    await r.tick(5)
    assert len(r.looked) == 3 and r.said.count("I can't see the screen right now, sir.") == 1
    await r.tick(40)  # back-off capped at 30 s
    r.tutor.next()
    await r.tick()
    assert r.said[-1] == "Click Next."


async def test_idle_timeout_stops_with_the_line():
    r = await started(Rig(["Click Next."]))
    await r.tick(20 * 60 + 1)
    assert r.said[-1] == "I'll stop watching now, sir." and not r.tutor.active


async def test_stop_says_nothing_itself_and_clears_the_sign():
    r = await started(Rig(["Click Next."]))
    r.tutor.stop("asked")
    await r.tick()
    assert not r.tutor.active and r.signs[-1] is None and len(r.looked) == 1
