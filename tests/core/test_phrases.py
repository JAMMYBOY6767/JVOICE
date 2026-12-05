import pytest

from jammyvoice.core.phrases import is_echo, is_kill, strip_wake


@pytest.mark.parametrize(
    "text,out",
    [
        ("Hey Jarvis, what time is it?", "what time is it?"),
        ("Jarvis. Open notepad", "Open notepad"),
        ("hey, jarvis what's up", "what's up"),
        ("Hey Travis, how are you", "how are you"),  # common STT slip on the wake word
        ("What time is it?", "What time is it?"),
        ("Hey Jarvis.", ""),
        ("I asked Jarvis yesterday", "I asked Jarvis yesterday"),  # only a leading wake phrase
    ],
)
def test_strip_wake(text, out):
    assert strip_wake(text) == out


@pytest.mark.parametrize("text", ["Stop.", "stand down", "Jarvis, stop!", "Stop talking.", "Be quiet", "stop it"])
def test_kill_phrases(text):
    assert is_kill(text)


@pytest.mark.parametrize("text", ["Stop the timer", "How do I stop a car?", "stand down the server cluster now please", ""])
def test_not_kill(text):
    assert not is_kill(text)


def test_strict_mode_ignores_bare_stop():
    # while it is talking, the mic hears its own voice; a bare "stop" from the echo
    # must not kill. Only phrases it would never say itself.
    assert not is_kill("Stop.", strict=True)
    assert is_kill("Stand down.", strict=True)
    assert is_kill("Jarvis, stop.", strict=True)
    assert is_kill("Stop, Jarvis!", strict=True)
    assert not is_kill("You may want to stand down the service and restart it", strict=True)


def test_echo_of_last_reply_is_detected():
    reply = "The Eiffel Tower can grow up to fifteen centimetres taller during summer heat."
    assert is_echo("during summer heat", reply)
    assert is_echo("fifteen centimetres taller during summer heat.", reply)
    assert not is_echo("what about winter?", reply)
    assert not is_echo("thanks", reply)  # one word: too little to call it echo
    assert not is_echo("tell me another fact", "")
