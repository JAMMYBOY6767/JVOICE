"""The colours the window can wear. No Qt here: the window (hub/look.py) and the assistant both use it."""

import colorsys
import re

ACCENT, FRAME = "#5CC8FF", "#2E7BFF"  # the original pair; Theme.qml holds the same two
ABYSS = "#02050E"
# id, name, main colour, frame colour
THEMES = (("arc", "Arc reactor", ACCENT, FRAME), ("iron", "Iron suit", "#FFC44D", "#FF3B30"),
          ("emerald", "Emerald", "#4DFFB0", "#12B76A"), ("violet", "Violet", "#C79BFF", "#8447FF"),
          ("sunset", "Sunset", "#FF9A5C", "#E8418A"), ("rose", "Rose", "#FF8FC0", "#E0408A"),
          ("matrix", "Matrix", "#6BFF5C", "#1FAF2E"), ("mono", "Mono", "#C8C8C8", "#8C8C8C"))
BACKDROPS = ("tinted", "black")
MOTION = {"windows": None, "on": False, "off": True}  # -> ui.reduced_motion


# colours by name, chosen to glow on a dark background: (main, second)
NAMED = {"red": ("#FF5A5A", "#D92B2B"), "crimson": ("#F0405A", "#B01030"), "scarlet": ("#FF4B3A", "#C8200F"), "orange": ("#FF9F45", "#E8640C"), "amber": ("#FFC44D", "#C98A00"),
         "gold": ("#FFD15C", "#B8860B"), "yellow": ("#FFE45C", "#C9A800"), "lime": ("#B6FF5C", "#6FB51A"),
         "green": ("#5CFF8F", "#1FAF4E"), "teal": ("#4DE8D0", "#128C7E"), "cyan": ("#5CE8FF", "#1296B8"),
         "blue": ("#5CC8FF", "#2E7BFF"), "navy": ("#7DA9FF", "#1F3A93"), "purple": ("#C79BFF", "#8447FF"),
         "violet": ("#C79BFF", "#8447FF"), "pink": ("#FF8FC0", "#E0408A"), "magenta": ("#FF7BF0", "#C020B0"),
         "white": ("#F2F2F2", "#A0A0A0"), "silver": ("#C8C8C8", "#8C8C8C"), "grey": ("#C8C8C8", "#8C8C8C"),
         "gray": ("#C8C8C8", "#8C8C8C")}


def colour_of(text: str, second: bool = False) -> str | None:
    """A code or a plain name, as "#RRGGBB". "forest green" is green: near enough, and it glows."""
    named = NAMED.get((text.lower().split() or [""])[-1])
    return named[second] if named else parse_color(text)


def parse_color(text: str) -> str | None:
    """"#RRGGBB" from what people paste: #5CC8FF, 5cc8ff, #5cf, rgb(92, 200, 255) or 92, 200, 255."""
    t = text.strip()
    if m := re.fullmatch(r"#?([0-9A-Fa-f]{6})", t):
        return "#" + m[1].upper()
    if m := re.fullmatch(r"#?([0-9A-Fa-f]{3})", t):
        return "#" + "".join(c * 2 for c in m[1]).upper()
    if m := re.fullmatch(r"(?:rgb\s*\(\s*)?([0-9]{1,3})[\s,]+([0-9]{1,3})[\s,]+([0-9]{1,3})\s*\)?", t, re.IGNORECASE):
        rgb = [int(v) for v in m.groups()]
        if max(rgb) <= 255:
            return "#" + "".join(f"{v:02X}" for v in rgb)
    return None


def shift(color: str, to: str, was: str) -> str:
    """`color` moved round the colour wheel the way `was` moves to `to`. Same sum as Theme.qml's."""
    def hls(c: str) -> tuple[float, float, float]:
        return colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))

    if to.lower() == was.lower():
        return color
    (h, lum, s), (th, _, ts), (wh, _, _) = hls(color), hls(to), hls(was)
    rgb = colorsys.hls_to_rgb((h - wh + th) % 1, lum, s * ts)
    return "#" + "".join(f"{round(v * 255):02X}" for v in rgb)
