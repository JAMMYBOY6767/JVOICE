import pytest

from jammyvoice.core.phrases import called_by_name, is_echo, is_kill, strip_wake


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


@pytest.mark.parametrize("text", ["Stop.", "stand down", "Jarvis, stop!", "Stop talking.", "Be quiet", "stop it",
                                  "Done down.", "Stand down,"])
def test_kill_phrases(text):
    assert is_kill(text)


@pytest.mark.parametrize("text", ["Stop the timer", "How do I stop a car?", "stand down the server cluster now please", ""])
def test_not_kill(text):
    assert not is_kill(text)


STORY = "Once upon a time a fox lived in the woods and could not keep running."
TIMER = "You can stop the timer by saying stop, sir."


@pytest.mark.parametrize("text", ["Stand down.", "Jarvis, stop.", "Stop, Jarvis!", "Jonas, shut down.",
                                  "Stop.", "Be quiet.", "Okay, enough.", "Stan down"])
def test_strict_kill_while_speaking(text):
    # live run: "jarvis, stand down" came out as "Jonas, shut down."
    assert is_kill(text, strict=True, said=STORY)


@pytest.mark.parametrize("text", ["stop the timer", "saying stop", "Stop.", "You can stop",
                                  "You may want to stand down the service and restart it", "the timer"])
def test_strict_ignores_our_own_words(text):
    # the mic hears our own reply: a "stop" we are saying ourselves is not a request
    assert not is_kill(text, strict=True, said=TIMER)


def test_echo_of_last_reply_is_detected():
    reply = "The Eiffel Tower can grow up to fifteen centimetres taller during summer heat."
    assert is_echo("during summer heat", reply)
    assert is_echo("fifteen centimetres taller during summer heat.", reply)
    assert not is_echo("what about winter?", reply)
    assert not is_echo("thanks", reply)  # one word: too little to call it echo
    assert not is_echo("tell me another fact", "")


@pytest.mark.parametrize("text", ["shut down the computer", "Shut down my PC.", "shut down the laptop"])
def test_power_request_is_not_a_kill(text):
    assert not is_kill(text) and not is_kill(text, strict=True)


@pytest.mark.parametrize("text,rest", [
    ("Jarvis.", ""), ("Morning, Jarvis.", ""), ("Good evening Jarvis", ""), ("Hello there, Jarvis!", ""),
    ("Yo Jarvis, what time is it?", "what time is it"), ("What time is it, Jarvis?", "What time is it"),
    ("Hey Jervis", ""),
])
def test_called_by_name(text, rest):
    assert called_by_name(text) == rest


@pytest.mark.parametrize("text", ["I told Jarvis about it", "Harvest", "the jarvis thing is cool", "", "hello there"])
def test_not_called_by_name(text):
    assert called_by_name(text) is None


@pytest.mark.parametrize("text,rest", [
    ("Wassup Jarvis", ""), ("Ay, Jarvis.", ""), ("Hello, Charvis.", ""), ("Yo Javis, play some music", "play some music"),
    ("Good morning there, Jervis!", ""), ("Jarvus", ""),
])
def test_called_by_name_forgives_spellings(text, rest):
    assert called_by_name(text) == rest


@pytest.mark.parametrize("text", ["I told Jarvis about it", "my friend Davis came over", "Jarvis's settings are odd",
                                  "the harvest was good", "we watched a film about Jarvis"])
def test_not_called_by_name_either(text):
    assert called_by_name(text) is None


def test_a_new_question_is_not_an_echo():
    reply = "I do like trees, sir. They give us shade. What sort of tree were you thinking of?"
    assert not is_echo("Do you like cheese?", reply)
    assert is_echo("they give us shade", reply)
