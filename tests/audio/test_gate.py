from jammyvoice.audio.gate import MicGate


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_open_by_default():
    assert MicGate(Clock()).is_open()


def test_closed_while_ack_plays():
    c = Clock()
    g = MicGate(c)
    g.close()
    c.t = 5.0
    assert not g.is_open()  # stays shut however long the ack takes


def test_reopens_only_after_tail():
    c = Clock()
    g = MicGate(c, tail_s=0.15)
    g.close()
    c.t = 1.0
    g.reopen()
    assert not g.is_open()  # speaker echo still in the buffer
    c.t = 1.2
    assert g.is_open()


def test_reset_opens_now():
    c = Clock()
    g = MicGate(c)
    g.close()
    g.reset()
    assert g.is_open()


def test_reopen_with_longer_tail_for_replies():
    c = Clock()
    g = MicGate(c, tail_s=0.15)
    g.close()
    g.reopen(tail_s=0.3)
    c.t = 0.2
    assert not g.is_open()
    c.t = 0.31
    assert g.is_open()
