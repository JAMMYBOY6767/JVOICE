"""The one tool the AI and the fast path use: structured actions only, never code."""

from jammyvoice.holodeck import HoloError


def register_holodeck(reg, ctl, address: str, notices: list[str]) -> None:
    from jammyvoice.tools import args as A
    from jammyvoice.tools.registry import Tool, ToolResult

    a = address

    def said(line: str, more: str = "") -> str:
        extra = " ".join(n.rstrip(".") + "." for n in notices)
        notices.clear()
        return f"{line}, {a}." + (f" {more}" if more else "") + (f" {extra}" if extra else "")

    async def holodeck(x: A.Holodeck) -> ToolResult:
        try:
            if x.action == "activate":
                line = await ctl.activate("full")
            elif x.action == "close":
                line = await ctl.close()
            elif x.action in ("hybrid", "full"):
                line = await ctl.set_mode(x.action)
            else:
                handler = getattr(ctl, "handle", None)
                if handler is None:
                    return ToolResult(False, {"action": x.action}, f"That part of the Holodeck isn't built yet, {a}.")
                line = await handler(x)
                if isinstance(line, tuple):
                    line, more = line
                    return ToolResult(True, {"action": x.action, "open": ctl.is_open}, said(line, more))
        except HoloError as e:
            notices.clear()
            return ToolResult(False, {"error": e.message}, f"{e.message}, {a}.")
        return ToolResult(True, {"action": x.action, "open": ctl.is_open}, said(line))

    reg.register(Tool(
        "holodeck",
        "The Holodeck: a full-screen 3D space where the user summons real 3D models (found on Sketchfab), "
        "turns them with their hands, takes them apart and asks about parts. action: activate, close, hybrid "
        "(in a window), full, show (query = what to find), next/previous (other results), explode, assemble, "
        "select (part), explain (the selected part), xray (on), compare (query), library, reset, recalibrate, "
        "hands (target holodeck|desktop).",
        A.Holodeck, holodeck))
