"""Sums done exactly. The model writes the sum, or the grammar hears it; this works it out.

A small parser of its own: numbers, + - * / ^, brackets, square roots and percentages. Nothing is ever
run as code, and every size is bounded, so "9^9^9" is refused rather than attempted."""

import math
import re
from fractions import Fraction

MAX_DIGITS = 60  # an answer longer than this is no use out loud
_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_SCALE = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_WORDS = [  # said -> symbol, longest first
    (r"to the power of|raised to", "^"), (r"multiplied by|times", "*"), (r"divided by|over", "/"),
    (r"(?:the )?square root of|root of|sqrt", "r"), (r"plus|add(?:ed to)?", "+"),
    (r"minus|take away|subtract", "-"), (r"squared", "^2"), (r"cubed", "^3"),
    (r"(?:per ?cent|%) of", "o"), (r"per ?cent", "%"), (r"half of", "0.5*"),
]
_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?|\.\d+)|(.))", re.S)
# the whole thing said is a sum: "what's 90x5", "hey jar, what is fifteen percent of 80?"
_ASK = re.compile(r"^(?:(?:hey|hi|ok|okay|yo|so|and|now)?[ ,]*(?:jar|jarvis)?[ ,]+)?(?:please |can you |could you |tell me |quickly )*"
                  r"(?:(?:what's|whats|what is|what does|how much is|calculate|work out|solve|do)\s+)?(?P<x>.+?)"
                  r"(?:\s+(?:equal|equals|make|please|sir|jar|jarvis)|\s*=)*\s*[?.!]*$", re.I | re.S)
_NOT_SUMS = {"9/11", "7/11", "24/7", "50/50"}


class SumError(ValueError):
    """Its message is fit to say."""


def _numbers(s: str) -> str:
    """'one hundred and five' -> '105', 'three point five' -> '3.5'. Other words are left as they are."""
    out: list[str] = []
    w = s.split()
    i = 0
    while i < len(w):
        j, total, cur, used = i, 0, 0, False
        last = 10**12  # each part must be smaller than the one before: "five six" isn't a number
        while j < len(w):
            x = w[j]
            if x in ("a", "an") and j + 1 < len(w) and w[j + 1] in _SCALE and not used:
                cur, used = 1, True
            elif x in _ONES and last > 19 or x in _ONES and _ONES[x] < 10 and last in _TENS.values():
                if last in _TENS.values() and not 0 < _ONES[x] < 10:
                    break
                cur, used, last = cur + _ONES[x], True, _ONES[x]
            elif x in _TENS and last >= 100:
                cur, used, last = cur + _TENS[x], True, _TENS[x]
            elif x in _SCALE and used and cur:
                if x == "hundred":
                    cur, last = cur * 100, 100
                else:
                    total, cur, last = total + cur * _SCALE[x], 0, _SCALE[x]
            elif x == "and" and used and last in _SCALE.values() and j + 1 < len(w) and (
                    w[j + 1] in _ONES or w[j + 1] in _TENS):
                pass
            else:
                break
            j += 1
        if not used:
            out.append(w[i])
            i += 1
            continue
        n = str(total + cur)
        if j + 1 < len(w) and w[j] == "point" and w[j + 1] in _ONES and _ONES[w[j + 1]] < 10:
            j += 1
            n += "."
            while j < len(w) and w[j] in _ONES and _ONES[w[j]] < 10:
                n += str(_ONES[w[j]])
                j += 1
        out.append(n)
        i = j
    return " ".join(out)


def _symbols(text: str) -> str:
    s = text.lower().replace("−", "-").replace("–", "-").replace("×", "*").replace("÷", "/").replace("√", "r")
    s = s.replace("²", "^2").replace("³", "^3").replace("**", "^")
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    s = re.sub(r"[£$€]", "", s)
    s = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", s)  # "seventy-five" is one number, not 70 - 5
    s = re.sub(r"([-+*/^()=])", r" \1 ", s)
    s = re.sub(r"(?<=[\d)])\s*x\s*(?=[\d(.r])", " * ", s)
    s = re.sub(r"\bx\b", "*", s)
    s = _numbers(s)
    for rx, sym in _WORDS:
        s = re.sub(rf"(?<![a-z])(?:{rx})(?![a-z])", f" {sym} ", s)
    return s


class _Parser:
    def __init__(self, s: str):
        self.t = [m[1] or m[2] for m in _TOKEN.finditer(s) if (m[1] or m[2] or "").strip()]
        self.i = self.depth = self.ops = 0
        self.exact = True

    def peek(self) -> str:
        return self.t[self.i] if self.i < len(self.t) else ""

    def take(self) -> str:
        self.i += 1
        return self.t[self.i - 1]

    def sum(self) -> Fraction:
        v = self.product()
        while self.peek() in ("+", "-"):
            op, self.ops = self.take(), self.ops + 1
            start = self.i
            r = self.product()
            if "%" in self.t[start:self.i] and "o" not in self.t[start:self.i]:
                raise SumError("adding a percentage could mean two things")  # 80 + 20%: the model asks or decides
            v = v + r if op == "+" else v - r
        return v

    def product(self) -> Fraction:
        v = self.sign()
        while self.peek() in ("*", "/", "o"):
            op, self.ops = self.take(), self.ops + 1
            r = self.sign()
            if op == "/" and r == 0:
                raise SumError("nothing can be divided by zero")
            v = v * r if op == "*" else v / r if op == "/" else v * r / 100
        return v

    def sign(self) -> Fraction:
        if self.peek() in ("-", "+"):
            return -self.sign() if self.take() == "-" else self.sign()
        return self.power()

    def power(self) -> Fraction:
        v = self.atom()
        if self.peek() != "^":
            return v
        self.take()
        self.ops += 1
        e = self.sign()
        if v == 0 and e < 0:
            raise SumError("nothing can be divided by zero")
        if e.denominator != 1:
            if v < 0:
                raise SumError("that has no ordinary answer")
            return self.rough(lambda: float(v) ** float(e))
        size = max(abs(v.numerator).bit_length(), v.denominator.bit_length())
        if abs(e) > 1000 or size * abs(int(e)) > 4000:
            raise SumError("that number is too big")
        return v ** int(e)

    def rough(self, f) -> Fraction:
        self.exact = False
        try:
            return Fraction(f())
        except (OverflowError, ValueError):
            raise SumError("that number is too big") from None

    def atom(self) -> Fraction:
        self.depth += 1
        if self.depth > 40:
            raise SumError("that sum is too long")
        x = self.take() if self.peek() else ""
        if x == "(":
            v = self.sum()
            if not self.peek() or self.take() != ")":
                raise SumError("the brackets don't match")
        elif x == "r":
            self.ops += 1
            n = self.sign()
            if n < 0:
                raise SumError("a negative number has no ordinary square root")
            a, b = math.isqrt(n.numerator), math.isqrt(n.denominator)
            v = Fraction(a, b) if a * a == n.numerator and b * b == n.denominator else self.rough(lambda: math.sqrt(n))
        elif re.fullmatch(r"\d*\.?\d+", x):
            v = Fraction(x)
        else:
            raise SumError("I can't read that as a sum")
        if self.peek() == "%":
            self.take()
            self.ops += 1
            v /= 100
        self.depth -= 1
        return v


def _show(v: Fraction, exact: bool) -> str:
    if exact and v.denominator == 1:
        s = str(v.numerator)
        if len(s) > MAX_DIGITS:
            raise SumError("that number is too big")
        return f"{v.numerator:,}"
    try:
        f = float(v)
    except OverflowError:
        raise SumError("that number is too big") from None
    s = f"{f:,.6f}".rstrip("0").rstrip(".") if abs(f) >= 0.001 else f"{f:.6g}"
    same = exact and Fraction(s.replace(",", "")) == v
    if not same:
        s = f"{f:,.4f}".rstrip("0").rstrip(".") if abs(f) >= 0.01 else f"{f:.4g}"
    return s if same or not exact and abs(f - round(f)) < 1e-12 else f"about {s}"


def work_out(text: str) -> tuple[str, int]:
    """The answer, ready to say, and how many operations it took. SumError if it isn't a sum."""
    if len(text) > 200:
        raise SumError("that sum is too long")
    p = _Parser(_symbols(text))
    v = p.sum()
    if p.i != len(p.t):
        raise SumError("I can't read that as a sum")
    return _show(v, p.exact), p.ops


def heard_sum(text: str) -> str | None:
    """The sum in what was said, if that's all it is; None leaves it to the model."""
    if len(text) > 160:
        return None
    m = _ASK.match(" ".join(text.split()))
    if not m or m["x"].strip() in _NOT_SUMS:
        return None
    try:
        return m["x"].strip() if work_out(m["x"])[1] else None
    except SumError as e:
        return m["x"].strip() if "zero" in str(e) else None
