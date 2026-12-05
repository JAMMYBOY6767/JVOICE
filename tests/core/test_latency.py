from jammyvoice.core.latency import (
    ACK_AUDIO,
    FIRST_AUDIO,
    FIRST_TOKEN,
    ROUTED,
    SPEECH_END,
    STT_DONE,
    TurnTimer,
)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_stage_durations_and_total():
    c = FakeClock()
    tt = TurnTimer("t1", clock=c)
    for stage, ms in [(SPEECH_END, 0), (STT_DONE, 400), (ROUTED, 410), (FIRST_TOKEN, 900), (FIRST_AUDIO, 1100)]:
        c.t = ms / 1000
        tt.mark(stage)
    d = tt.durations()
    assert d == {"stt": 400, "route": 10, "llm_ttft": 490, "tts_first": 200, "total": 1100}


def test_ack_is_reported_but_not_part_of_total():
    c = FakeClock()
    tt = TurnTimer("t1", clock=c)
    tt.mark(SPEECH_END)
    c.t = 0.05
    tt.mark(ACK_AUDIO)
    c.t = 0.5
    tt.mark(STT_DONE)
    c.t = 1.2
    tt.mark(FIRST_AUDIO)
    d = tt.durations()
    assert d["ack"] == 50
    assert d["total"] == 1200  # speech_end -> first reply audio, ack ignored


def test_missing_stages_are_skipped():
    c = FakeClock()
    tt = TurnTimer("t1", clock=c)
    tt.mark(SPEECH_END)
    c.t = 0.3
    tt.mark(STT_DONE)
    assert tt.durations() == {"stt": 300}  # no FIRST_AUDIO yet -> no total


def test_first_mark_wins():
    c = FakeClock()
    tt = TurnTimer("t1", clock=c)
    tt.mark(SPEECH_END)
    c.t = 0.2
    tt.mark(FIRST_AUDIO)
    c.t = 0.9
    tt.mark(FIRST_AUDIO)  # second sentence's audio must not move the stamp
    assert tt.durations()["total"] == 200


def test_mark_can_be_backdated():
    from jammyvoice.core.latency import FIRST_AUDIO, SPEECH_END, TurnTimer

    t = TurnTimer("x", clock=lambda: 10.0)
    t.mark(SPEECH_END, at=9.6)  # last voiced frame was 400 ms before the endpointer fired
    t.mark(FIRST_AUDIO)
    assert t.durations()["total"] == 400
