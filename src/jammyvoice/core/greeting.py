"""What I say when I start: a welcome that fits the time of day."""

import random
from collections.abc import Callable
from datetime import datetime


def welcome(now: datetime, address: str, pick: Callable[[list[str]], str] = random.choice) -> str:
    a = address
    h, day = now.hour, now.strftime("%A")
    if 5 <= h < 12:
        lines = [f"Good morning, {a}.", f"Good morning, {a}. Ready when you are.",
                 f"Morning, {a}. Everything's up and running."]
        if day == "Monday":
            lines.append(f"Good morning, {a}. Monday again, I'm afraid.")
        elif day in ("Saturday", "Sunday"):
            lines.append(f"Good morning, {a}. A {day} morning, no less.")
    elif 12 <= h < 17:
        lines = [f"Good afternoon, {a}.", f"Good afternoon, {a}. At your service.",
                 f"Afternoon, {a}. What can I do for you?"]
    elif 17 <= h < 22:
        lines = [f"Good evening, {a}.", f"Good evening, {a}. At your service.",
                 f"Evening, {a}. Ready when you are."]
        if day == "Friday":
            lines.append(f"Good evening, {a}. Friday at last.")
    else:
        lines = [f"Working late, {a}?", f"Still up, {a}? I'm here if you need me.",
                 f"Good evening, {a}. Burning the midnight oil, I see."]
    return pick(lines)
