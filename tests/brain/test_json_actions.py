from jammyvoice.brain.json_actions import FinalText, ParseError, parse_action
from jammyvoice.brain.toolcalls import ToolCall


def test_tool_action():
    r = parse_action('{"action": "tool", "name": "volume_set", "args": {"level": 40}}')
    assert isinstance(r, ToolCall) and r.name == "volume_set" and r.args_json == '{"level": 40}'


def test_say_action():
    assert parse_action('{"action": "say", "text": "Hello, sir."}') == FinalText("Hello, sir.")


def test_fenced_json_accepted():
    r = parse_action('Sure.\n```json\n{"action": "say", "text": "Hi"}\n```')
    assert r == FinalText("Hi")


def test_garbage_is_parse_error_with_reason():
    r = parse_action("I will now set the volume")
    assert isinstance(r, ParseError) and "JSON" in r.reason


def test_wrong_shape_is_parse_error():
    assert isinstance(parse_action('{"action": "dance"}'), ParseError)
    assert isinstance(parse_action('{"action": "tool", "args": {}}'), ParseError)  # no name
