from jammyvoice.brain.fastpath import FastIntent, match, set_hud_open
from jammyvoice.tools.registry import Registry


def test_voice_phrases_for_the_hand_camera():
    on, off = FastIntent("hand_hud", {"on": True}), FastIntent("hand_hud", {"on": False})
    for said in ("show the hand camera", "open hand hud", "hand camera", "hand menu", "show camera view", "show me the hand view",
                 "activate the hand hud", "activate hand cam", "open the hand to camera", "reopen the hand camera",
                 "start the hand cam again", "hand cam"):
        assert match(said, set()) == on, said
    for said in ("close the hand camera", "hide the hand hud", "turn off hand camera", "hand camera off", "close the hand cam", "shut down the hand to camera"):
        assert match(said, set()) == off, said
    set_hud_open(lambda: False)
    m = match("close the camera", set())
    assert m is None or m.tool != "hand_hud"
    set_hud_open(lambda: True)
    assert match("close the camera", set()) == off and match("exit the view", set()) == off
    set_hud_open(lambda: False)


async def test_tools_open_and_close_and_report_why_not():
    from jammyvoice.holodeck import HoloError
    from jammyvoice.hud.tool import register_hud
    from jammyvoice.tools import args as A

    class Ctl:
        is_open = False
        fail = None

        async def open(self):
            if self.fail:
                raise HoloError(self.fail)
            self.is_open = True
            return "Hand camera on"

        async def close(self):
            self.is_open = False
            return "Hand camera off"

        async def close_everything(self):
            return "Closing 2 apps: a, b"

    reg, ctl = Registry(), Ctl()
    register_hud(reg, ctl, "sir", [])
    res = await reg.get("hand_hud").run(A.HandHud(on=True))
    assert res.ok and res.say.startswith("Hand camera on, sir.") and "clap" in res.say
    assert (await reg.get("hand_hud").run(A.HandHud(on=False))).say == "Hand camera off, sir."
    ctl.fail = "I can't see the Camo camera"
    res = await reg.get("hand_hud").run(A.HandHud(on=True))
    assert not res.ok and res.say == "I can't see the Camo camera, sir."
    assert (await reg.get("close_all_apps").run(A.NoArgs())).say == "Closing 2 apps: a, b, sir."
    assert reg.get("close_all_apps").readback(A.NoArgs()) == "Close every open app?"


def test_every_new_tool_is_classified_in_the_shipped_config():
    import yaml
    from pathlib import Path

    cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    tools = cfg["safety"]["tools"]
    assert tools["hand_hud"] == "SAFE" and tools["close_all_apps"] == "CONFIRM"
