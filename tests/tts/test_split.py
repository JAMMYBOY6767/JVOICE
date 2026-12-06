from jammyvoice.tts.split import SentenceSplitter, clean_for_speech


def run(*chunks: str) -> list[str]:
    s = SentenceSplitter()
    out: list[str] = []
    for c in chunks:
        out += s.feed(c)
    return out + s.flush()


def test_emits_sentence_as_soon_as_it_ends():
    s = SentenceSplitter()
    assert s.feed("Hello, sir. All") == ["Hello, sir."]
    assert s.feed(" done.") == []  # could still be "done.5"? no: waits for next char or flush
    assert s.flush() == ["All done."]


def test_decimal_does_not_split():
    assert run("CPU at 3.5 GHz. Fine.") == ["CPU at 3.5 GHz.", "Fine."]


def test_split_across_chunks_in_number():
    assert run("It is 3", ".", "5 degrees. Cold.") == ["It is 3.5 degrees.", "Cold."]


def test_abbreviations_do_not_split():
    assert run("Mr. Stark is here. Dr. Banner too.") == ["Mr. Stark is here.", "Dr. Banner too."]
    assert run("Use e.g. the browser. Done.") == ["Use e.g. the browser.", "Done."]


def test_exclamation_and_question():
    assert run("Done! Really? Yes.") == ["Done!", "Really?", "Yes."]


def test_newline_ends_sentence():
    assert run("First line\nSecond line") == ["First line", "Second line"]


def test_ellipsis_is_one_break():
    assert run("Well... fine.") == ["Well...", "fine."]


def test_empty_and_whitespace_dropped():
    assert run("", "  ", "\n") == []


def test_clean_strips_markdown_and_urls():
    assert clean_for_speech("**Bold** and `code` here") == "Bold and code here"
    assert clean_for_speech("See https://example.com/x?y=1 now") == "See the link on screen now"
    assert clean_for_speech("# Heading") == "Heading"
    assert clean_for_speech("- item one") == "item one"


def test_a_long_first_sentence_starts_on_its_first_clause():
    from jammyvoice.tts.split import first_clause

    assert first_clause("Well, sir, the answer is rather long and involved here today.") == \
        ("Well, sir,", "the answer is rather long and involved here today.")
    assert first_clause("The CPU is at a modest 23 percent, memory at 45 percent, and the disk is fine.")[0] == \
        "The CPU is at a modest 23 percent,"
    for short in ["Very good, sir.", "Your machine is faring rather well, sir.", "Opening Claude, sir."]:
        assert first_clause(short) == (short, "")   # nothing worth splitting off
    assert first_clause("Right away sir I shall open the browser and find you the weather.")[1] == ""
