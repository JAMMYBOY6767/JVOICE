"""The tools: show or hide the hand camera view, and close every app (asked about first, like any CONFIRM tool)."""

from jammyvoice.holodeck import HoloError


def register_hud(reg, ctl, address: str, notices: list[str]) -> None:
    from jammyvoice.tools import args as A
    from jammyvoice.tools.registry import Tool, ToolResult

    a = address

    def extra() -> str:
        out = " ".join(n.rstrip(".") + "." for n in notices)
        notices.clear()
        return f" {out}" if out else ""

    async def hand_hud(x: A.HandHud) -> ToolResult:
        try:
            if x.on:
                line = await ctl.open()
                how = (" Hold out both hands for the menu, and clap in the middle to close every app."
                       if line == "Hand camera on" else "")
            else:
                line, how = await ctl.close(), ""
        except HoloError as e:
            notices.clear()
            return ToolResult(False, {"error": e.message}, f"{e.message}, {a}.")
        return ToolResult(True, {"open": ctl.is_open}, f"{line}, {a}.{how}{extra()}")

    async def close_all_apps(_: A.NoArgs) -> ToolResult:
        line = await ctl.close_everything()
        notices.clear()  # close_everything already said it
        return ToolResult(True, {}, f"{line}, {a}.")

    reg.register(Tool(
        "hand_hud", "The hand camera view: a full-screen see-through view of the user's camera with their hand "
        "skeleton drawn on it. Holding out both hands opens a ring menu (News, PC, Clock, Weather); clapping in "
        "the middle closes every app. on=true shows it, on=false hides it.", A.HandHud, hand_hud))
    reg.register(Tool(
        "close_all_apps", "Politely close every open app (each may ask to save). Jarvis, the desktop and a few "
        "protected apps stay open.", A.NoArgs, close_all_apps,
        readback=lambda _: "Close every open app?"))
