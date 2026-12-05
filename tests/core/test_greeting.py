from datetime import datetime

import pytest

from jammyvoice.core.greeting import welcome


@pytest.mark.parametrize("hour,word", [(6, "morning"), (11, "morning"), (13, "afternoon"), (18, "evening"),
                                       (23, "late"), (2, "late")])
def test_fits_the_time_of_day(hour, word):
    when = datetime(2026, 12, 2, hour, 30)  # a Wednesday
    for i in range(5):
        line = welcome(when, "sir", pick=lambda xs, i=i: xs[i % len(xs)])
        assert "sir" in line
        assert word in line.lower() or (word == "late" and ("up" in line or "midnight" in line))


def test_monday_mornings_get_sympathy():
    line = welcome(datetime(2026, 12, 7, 8), "sir", pick=lambda xs: xs[-1])
    assert "Monday" in line
