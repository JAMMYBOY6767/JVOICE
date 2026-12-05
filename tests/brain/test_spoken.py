from jammyvoice.brain.spoken import SpokenReply


def run(chunks, max_sentences=2):
    r = SpokenReply(max_sentences=max_sentences, address="sir")
    out = []
    for c in chunks:
        out += r.feed(c)
    out += r.flush()
    return r, out


def test_short_reply_spoken_whole():
    r, out = run(["Volume at forty, ", "sir."])
    assert out == ["Volume at forty, sir."]
    assert r.screen_text is None


def test_separator_sends_rest_to_screen():
    r, out = run(["Paris is lovely. I've put the details on screen, sir.\n", "---\n", "1. Louvre\n2. Eiffel Tower"])
    assert out == ["Paris is lovely.", "I've put the details on screen, sir."]
    assert r.screen_text == "1. Louvre\n2. Eiffel Tower"


def test_cap_adds_notice_once_and_keeps_full_text():
    text = "One. Two. Three. Four. Five. Six."
    r, out = run([text])
    assert out == ["One.", "Two.", "I've put the details on screen, sir."]
    assert r.screen_text == text


def test_cap_counts_across_chunks():
    r, out = run(["One. Tw", "o. Thr", "ee."])
    assert out[:2] == ["One.", "Two."]
    assert out[-1] == "I've put the details on screen, sir."


def test_separator_split_across_chunks():
    r, out = run(["Done.\n-", "--\nmore"])
    assert out == ["Done."]
    assert r.screen_text == "more"


def test_full_text_kept():
    r, _ = run(["Hello. ", "World."])
    assert r.full_text == "Hello. World."


def test_copied_data_markers_are_never_said():
    from jammyvoice.brain.spoken import SpokenReply

    r = SpokenReply(3, "sir")
    out = []
    for chunk in ['<untrusted', '_data source="spotify_play">', " Paused, sir. It's 2 < 3.", "</untrusted_data>"]:
        out += r.feed(chunk)
    out += r.flush()
    assert " ".join(out) == "Paused, sir. It's 2 < 3."
    assert "untrusted" not in r.full_text
