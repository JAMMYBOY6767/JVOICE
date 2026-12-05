from jammyvoice.audio.endpointer import Endpointer


def run(ep, probs):
    """(frame_index, event) for every frame that produced one."""
    return [(i, e) for i, p in enumerate(probs) if (e := ep.feed(p))]


def test_start_then_end_after_silence():
    ep = Endpointer(silence_ms=400, frame_ms=32)
    assert run(ep, [0.9] * 10 + [0.1] * 13) == [(0, "start"), (22, "end")]  # 13*32 = 416 >= 400
    assert ep.speech_end_offset_ms == 320  # end of the last voiced frame


def test_no_speech_times_out():
    ep = Endpointer(no_speech_ms=5000, frame_ms=32)
    assert run(ep, [0.1] * 157) == [(156, "no_speech")]


def test_max_length_cuts_off():
    ep = Endpointer(max_ms=15000, frame_ms=32)
    assert run(ep, [0.9] * 469) == [(0, "start"), (468, "max")]


def test_brief_dip_does_not_end():
    ep = Endpointer(silence_ms=400, frame_ms=32)
    assert run(ep, [0.9] * 10 + [0.1] * 2 + [0.9] * 10) == [(0, "start")]


def test_quiet_after_done_and_reset_rearms():
    ep = Endpointer(silence_ms=100, frame_ms=32)
    run(ep, [0.9, 0.1, 0.1, 0.1, 0.1])
    assert ep.feed(0.9) is None  # finished: says nothing more
    ep.reset()
    assert ep.feed(0.9) == "start"


def test_threshold_is_respected():
    ep = Endpointer(speech_threshold=0.7, frame_ms=32)
    assert ep.feed(0.6) is None
    assert ep.feed(0.75) == "start"
