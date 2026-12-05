import pytest

from jammyvoice.core.states import AssistantState as S
from jammyvoice.core.states import Effect as E
from jammyvoice.core.states import Trigger as T
from jammyvoice.core.states import transition


@pytest.mark.parametrize(
    "state,trigger,new,effects",
    [
        (S.IDLE, T.WAKE, S.LISTENING, [E.PLAY_ACK, E.START_RECORDING]),
        (S.IDLE, T.PTT_DOWN, S.LISTENING, [E.PLAY_ACK, E.START_RECORDING]),
        (S.LISTENING, T.SPEECH_END, S.THINKING, []),
        (S.LISTENING, T.PTT_UP, S.THINKING, []),
        (S.LISTENING, T.NO_SPEECH, S.IDLE, []),
        (S.THINKING, T.REPLY_START, S.SPEAKING, []),
        (S.SPEAKING, T.REPLY_DONE, S.FOLLOWUP, [E.START_RECORDING]),
        (S.THINKING, T.REPLY_DONE, S.FOLLOWUP, [E.START_RECORDING]),
        (S.FOLLOWUP, T.SPEECH_END, S.THINKING, []),
        (S.FOLLOWUP, T.FOLLOWUP_TIMEOUT, S.IDLE, []),
        (S.FOLLOWUP, T.NO_SPEECH, S.IDLE, []),
        (S.FOLLOWUP, T.WAKE, S.LISTENING, [E.PLAY_ACK, E.START_RECORDING]),
        (S.THINKING, T.CONFIRM_NEEDED, S.CONFIRMING, [E.START_RECORDING]),
        (S.SPEAKING, T.CONFIRM_NEEDED, S.CONFIRMING, [E.START_RECORDING]),
        (S.CONFIRMING, T.CONFIRM_RESOLVED, S.THINKING, []),
        (S.CONFIRMING, T.POWER_SCHEDULED, S.COUNTDOWN, [E.START_RECORDING]),
        (S.THINKING, T.POWER_SCHEDULED, S.COUNTDOWN, [E.START_RECORDING]),
        (S.MUTED, T.UNMUTE, S.IDLE, []),
        (S.THINKING, T.NO_SPEECH, S.IDLE, []),
    ],
)
def test_table(state, trigger, new, effects):
    assert transition(state, trigger) == (new, effects)


@pytest.mark.parametrize("state", [S.SPEAKING, S.THINKING])
@pytest.mark.parametrize("trigger", [T.WAKE, T.PTT_DOWN])
def test_barge_in(state, trigger):
    assert transition(state, trigger) == (S.LISTENING, [E.STOP_AUDIO, E.CANCEL_TURN, E.START_RECORDING, E.PLAY_ACK])


def test_kill_from_confirming():
    assert transition(S.CONFIRMING, T.KILL) == (S.IDLE, [E.STOP_AUDIO, E.CANCEL_TURN, E.ABORT_POWER])


def test_kill_phrase_while_speaking():
    assert transition(S.SPEAKING, T.KILL) == (S.IDLE, [E.STOP_AUDIO, E.CANCEL_TURN])


@pytest.mark.parametrize("state", [s for s in S if s is not S.MUTED])
def test_kill_from_every_state_goes_idle(state):
    new, effects = transition(state, T.KILL)
    assert new is S.IDLE
    assert E.STOP_AUDIO in effects and E.CANCEL_TURN in effects


def test_kill_while_muted_stays_muted():
    # kill must never switch the mic back on
    assert transition(S.MUTED, T.KILL) == (S.MUTED, [E.STOP_AUDIO, E.CANCEL_TURN])


def test_countdown_cancel():
    assert transition(S.COUNTDOWN, T.CANCEL_PHRASE) == (S.IDLE, [E.ABORT_POWER])
    assert transition(S.COUNTDOWN, T.KILL) == (S.IDLE, [E.STOP_AUDIO, E.CANCEL_TURN, E.ABORT_POWER])
    assert transition(S.COUNTDOWN, T.COUNTDOWN_DONE) == (S.IDLE, [])


@pytest.mark.parametrize("state", [S.CONFIRMING, S.COUNTDOWN])
def test_wake_during_confirm_or_countdown_aborts_power(state):
    new, effects = transition(state, T.WAKE)
    assert E.ABORT_POWER in effects and E.STOP_AUDIO in effects


@pytest.mark.parametrize("trigger", [T.WAKE, T.PTT_DOWN, T.SPEECH_END])
def test_muted_ignores_input(trigger):
    assert transition(S.MUTED, trigger) == (S.MUTED, [])


@pytest.mark.parametrize("state", list(S))
def test_mute_from_anywhere(state):
    new, effects = transition(state, T.MUTE)
    assert new is S.MUTED
    if state in (S.CONFIRMING, S.COUNTDOWN):
        assert E.ABORT_POWER in effects


def test_undefined_pair_is_a_no_op():
    assert transition(S.IDLE, T.SPEECH_END) == (S.IDLE, [])
    assert transition(S.IDLE, T.COUNTDOWN_DONE) == (S.IDLE, [])


def test_push_to_talk_answers_a_confirm():
    assert transition(S.CONFIRMING, T.PTT_DOWN) == (S.CONFIRMING, [E.START_RECORDING])
