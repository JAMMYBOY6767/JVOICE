"""What I say when I start: a welcome that fits the time of day."""

import random
from collections.abc import Callable
from datetime import datetime


def welcome(now: datetime, address: str, pick: Callable[[list[str]], str] = random.choice) -> str:
    a = address
    h, day = now.hour, now.strftime("%A")
    if 5 <= h < 12:
        lines = [f"Good morning, {a}. I do hope you slept well.", f"Good morning, {a}. A splendid day for it, I dare say.",
                 f"Good morning, {a}. At your service, as ever."]
        if day == "Monday":
            lines.append(f"Good morning, {a}. Monday again, I'm afraid. Frightfully inconsiderate of it.")
        elif day in ("Saturday", "Sunday"):
            lines.append(f"Good morning, {a}. A {day} morning, how marvellous.")
    elif 12 <= h < 17:
        lines = [f"Good afternoon, {a}. How delightful to see you.", f"Good afternoon, {a}. At your service.",
                 f"Good afternoon, {a}. What may I do for you?"]
    elif 17 <= h < 22:
        lines = [f"Good evening, {a}. I trust the day was kind to you.", f"Good evening, {a}. At your service.",
                 f"Good evening, {a}. Quite ready when you are."]
        if day == "Friday":
            lines.append(f"Good evening, {a}. Friday at last, and not a moment too soon.")
    else:
        lines = [f"Working rather late, {a}?", f"Still up, {a}? I'm here, should you need me.",
                 f"Good evening, {a}. Burning the midnight oil, I see. Most industrious."]
    return pick(lines)
