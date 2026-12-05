"""What the assistant is doing, and what must happen when something occurs.

transition() is pure: it returns the new state plus a list of side effects for the
orchestrator to carry out. Undefined (state, trigger) pairs are no-ops, never errors.
"""

from enum import StrEnum


class AssistantState(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    CONFIRMING = "confirming"
    COUNTDOWN = "countdown"  # power action scheduled, cancellable
    FOLLOWUP = "followup"  # a few seconds after a reply: no wake word needed
    MUTED = "muted"


class Trigger(StrEnum):
    WAKE = "wake"
    PTT_DOWN = "ptt_down"
    PTT_UP = "ptt_up"
    SPEECH_END = "speech_end"
    NO_SPEECH = "no_speech"
    REPLY_START = "reply_start"
    REPLY_DONE = "reply_done"
    CONFIRM_NEEDED = "confirm_needed"
    CONFIRM_RESOLVED = "confirm_resolved"
    POWER_SCHEDULED = "power_scheduled"
    CANCEL_PHRASE = "cancel_phrase"
    COUNTDOWN_DONE = "countdown_done"
    FOLLOWUP_TIMEOUT = "followup_timeout"
    KILL = "kill"
    MUTE = "mute"
    TYPED = "typed"  # a request typed into the overlay's text box
    UNMUTE = "unmute"


class Effect(StrEnum):
    STOP_AUDIO = "stop_audio"
    CANCEL_TURN = "cancel_turn"
    ABORT_POWER = "abort_power"  # shutdown /a
    START_RECORDING = "start_recording"
    PLAY_ACK = "play_ack"


S, T, E = AssistantState, Trigger, Effect

_LISTEN = [E.PLAY_ACK, E.START_RECORDING]
# barge-in also acks ("Sir?" once you pause), so you know it is listening again
_BARGE = [E.STOP_AUDIO, E.CANCEL_TURN, E.START_RECORDING, E.PLAY_ACK]
_POWER_STATES = (S.CONFIRMING, S.COUNTDOWN)

_TABLE: dict[tuple[S, T], tuple[S, list[E]]] = {
    (S.IDLE, T.WAKE): (S.LISTENING, _LISTEN),
    (S.IDLE, T.PTT_DOWN): (S.LISTENING, _LISTEN),
    (S.LISTENING, T.SPEECH_END): (S.THINKING, []),
    (S.LISTENING, T.PTT_UP): (S.THINKING, []),
    (S.LISTENING, T.NO_SPEECH): (S.IDLE, []),
    (S.THINKING, T.REPLY_START): (S.SPEAKING, []),
    (S.THINKING, T.NO_SPEECH): (S.IDLE, []),  # follow-up heard only noise/echo: drop quietly
    (S.THINKING, T.REPLY_DONE): (S.FOLLOWUP, [E.START_RECORDING]),
    (S.SPEAKING, T.REPLY_DONE): (S.FOLLOWUP, [E.START_RECORDING]),
    (S.THINKING, T.WAKE): (S.LISTENING, _BARGE),
    (S.THINKING, T.PTT_DOWN): (S.LISTENING, _BARGE),
    (S.SPEAKING, T.WAKE): (S.LISTENING, _BARGE),
    (S.SPEAKING, T.PTT_DOWN): (S.LISTENING, _BARGE),
    (S.FOLLOWUP, T.SPEECH_END): (S.THINKING, []),
    (S.FOLLOWUP, T.PTT_UP): (S.THINKING, []),
    (S.FOLLOWUP, T.FOLLOWUP_TIMEOUT): (S.IDLE, []),
    (S.FOLLOWUP, T.NO_SPEECH): (S.IDLE, []),
    (S.FOLLOWUP, T.WAKE): (S.LISTENING, _LISTEN),
    (S.FOLLOWUP, T.PTT_DOWN): (S.LISTENING, _LISTEN),
    (S.THINKING, T.CONFIRM_NEEDED): (S.CONFIRMING, [E.START_RECORDING]),
    (S.SPEAKING, T.CONFIRM_NEEDED): (S.CONFIRMING, [E.START_RECORDING]),
    (S.CONFIRMING, T.CONFIRM_RESOLVED): (S.THINKING, []),
    (S.CONFIRMING, T.POWER_SCHEDULED): (S.COUNTDOWN, [E.START_RECORDING]),
    (S.THINKING, T.POWER_SCHEDULED): (S.COUNTDOWN, [E.START_RECORDING]),
    (S.SPEAKING, T.POWER_SCHEDULED): (S.COUNTDOWN, [E.START_RECORDING]),
    (S.COUNTDOWN, T.NO_SPEECH): (S.COUNTDOWN, [E.START_RECORDING]),  # keep listening for "cancel"
    (S.IDLE, T.REPLY_START): (S.SPEAKING, []),  # a timer going off: speaking, so you can talk over it
    # a wake word during a pending power action means "never mind": abort it
    (S.CONFIRMING, T.WAKE): (S.LISTENING, [E.STOP_AUDIO, E.CANCEL_TURN, E.ABORT_POWER, E.START_RECORDING]),
    # holding push-to-talk while asked "yes or cancel?" is how a PTT user answers
    (S.CONFIRMING, T.PTT_DOWN): (S.CONFIRMING, [E.START_RECORDING]),
    (S.COUNTDOWN, T.WAKE): (S.IDLE, [E.STOP_AUDIO, E.ABORT_POWER]),
    (S.COUNTDOWN, T.PTT_DOWN): (S.IDLE, [E.STOP_AUDIO, E.ABORT_POWER]),
    (S.COUNTDOWN, T.CANCEL_PHRASE): (S.IDLE, [E.ABORT_POWER]),
    (S.COUNTDOWN, T.COUNTDOWN_DONE): (S.IDLE, []),
    (S.MUTED, T.UNMUTE): (S.IDLE, []),
    # typing a request: like speaking one, minus the listening. Typing over a reply replaces it.
    (S.IDLE, T.TYPED): (S.THINKING, []),
    (S.LISTENING, T.TYPED): (S.THINKING, []),
    (S.FOLLOWUP, T.TYPED): (S.THINKING, []),
    (S.THINKING, T.TYPED): (S.THINKING, [E.STOP_AUDIO, E.CANCEL_TURN]),
    (S.SPEAKING, T.TYPED): (S.THINKING, [E.STOP_AUDIO, E.CANCEL_TURN]),
}


def transition(state: AssistantState, trigger: Trigger) -> tuple[AssistantState, list[Effect]]:
    if trigger is T.KILL:
        effects = [E.STOP_AUDIO, E.CANCEL_TURN] + ([E.ABORT_POWER] if state in _POWER_STATES else [])
        return (S.MUTED if state is S.MUTED else S.IDLE), effects  # kill never unmutes
    if trigger is T.MUTE:
        return S.MUTED, [E.STOP_AUDIO, E.CANCEL_TURN] + ([E.ABORT_POWER] if state in _POWER_STATES else [])
    new, effects = _TABLE.get((state, trigger), (state, []))
    return new, list(effects)
