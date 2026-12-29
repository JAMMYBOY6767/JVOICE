"""Sums: exact, whole-utterance only, and nothing ever run as code."""

import random
from fractions import Fraction

import pytest

from jammyvoice.tools.maths import SumError, heard_sum, work_out

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()


def words(n, dash="-", and_=" and "):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (dash + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (and_ + words(n % 100, dash, and_) if n % 100 else "")
    rest = n % 1000
    return words(n // 1000, dash, and_) + " thousand" + (
        (and_ if rest < 100 else " ") + words(rest, dash, and_) if rest else "")


def test_every_number_in_words_up_to_a_thousand_and_many_beyond():
    rnd = random.Random(7)
    for n in [*range(0, 1000), *(rnd.randrange(1000, 999_999) for _ in range(1500))]:
        for dash, and_ in (("-", " and "), (" ", " ")):
            assert work_out(f"{words(n, dash, and_)} plus 0")[0] == f"{n:,}", (n, words(n, dash, and_))


def test_random_sums_match_exact_fractions():
    rnd = random.Random(3)
    for _ in range(1500):
        a, b, c = (rnd.randrange(1, 200) for _ in range(3))
        o1, o2 = rnd.choice("+-*"), rnd.choice("+-*")
        f = {"+": Fraction.__add__, "-": Fraction.__sub__, "*": Fraction.__mul__}
        x, y, z = map(Fraction, (a, b, c))
        want = f[o1](x, f[o2](y, z)) if o2 == "*" and o1 != "*" else f[o2](f[o1](x, y), z)
        assert work_out(f"{a}{o1}{b}{o2}{c}")[0] == f"{int(want):,}"


@pytest.mark.parametrize("said, answer", [
    ("hey jar, what is 90x5", "450"), ("what's ninety times five?", "450"), ("What is 15% of 80", "12"),
    ("fifteen percent of eighty", "12"), ("square root of 144", "12"), ("what is the square root of 2", "about 1.4142"),
    ("5 squared", "25"), ("2 to the power of 10", "1,024"), ("(18.50*4)+12", "86"), ("1,250 / 3", "about 416.6667"),
    ("seventy-five plus twenty-five", "100"), ("three point five times two", "7"), ("0.1+0.2", "0.3"),
    ("10 - 4 - 3", "3"), ("2+2=", "4"), ("what does 5 plus 5 equal", "10"), ("a hundred minus one", "99"),
    ("4 x (3 + 2)", "20"), ("half of 50", "25"),
])
def test_sums_as_people_say_them(said, answer):
    assert work_out(heard_sum(said))[0] == answer


@pytest.mark.parametrize("said", [
    "what is 9/11", "what is 24/7", "what is a 4x4", "play 21 pilots", "twenty five", "volume 30", "what is love",
    "what is 80 plus 20%", "five six plus one", "call 07123 456789", "iphone 15", "what is 5 miles plus 3", "", "9^9^9",
    "if i have 5 apples and eat 2 how many are left",
])
def test_anything_else_is_left_to_the_model(said):
    assert heard_sum(said) is None


@pytest.mark.parametrize("x", ["__import__('os')", "9**9**9", "2^100000", "(" * 100 + "1", "1/0", "1+", "(1+2",
                               "1 2", "r-4", "9" * 300])
def test_nasty_sums_are_refused_quickly(x):
    with pytest.raises(SumError):
        work_out(x)
