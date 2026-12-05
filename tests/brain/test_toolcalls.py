import json

from jammyvoice.brain.client import ToolCallDelta
from jammyvoice.brain.toolcalls import ToolCall, assemble


def test_fragments_across_deltas_join():
    calls = assemble([
        ToolCallDelta(0, "call_1", "volume_set", '{"lev'),
        ToolCallDelta(0, None, None, 'el": 4'),
        ToolCallDelta(0, None, None, "0}"),
    ])
    assert calls == [ToolCall("call_1", "volume_set", '{"level": 40}')]
    assert json.loads(calls[0].args_json) == {"level": 40}


def test_parallel_calls_stay_separate():
    calls = assemble([
        ToolCallDelta(0, "a", "time_now", ""),
        ToolCallDelta(1, "b", "date_today", ""),
        ToolCallDelta(0, None, None, "{}"),
        ToolCallDelta(1, None, None, "{}"),
    ])
    assert [(c.id, c.name, c.args_json) for c in calls] == [("a", "time_now", "{}"), ("b", "date_today", "{}")]


def test_missing_id_gets_one():
    [c] = assemble([ToolCallDelta(0, None, "time_now", "{}")])
    assert c.id
