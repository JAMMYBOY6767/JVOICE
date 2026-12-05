from jammyvoice.brain.memory import SessionMemory

SYS = {"role": "system", "content": "s" * 40}  # 10 tokens


def msg(role, n_chars, **kw):
    return {"role": role, "content": "x" * n_chars, **kw}


def test_system_first_and_kept():
    m = SessionMemory(max_tokens=30)
    m.set_system(SYS)
    for _ in range(10):
        m.add(msg("user", 40))
        m.add(msg("assistant", 40))
    w = m.window()
    assert w[0] == SYS
    assert len(w) == 3  # system + newest user/assistant pair (10+10+10 tokens)
    assert [x["role"] for x in w[1:]] == ["user", "assistant"]


def test_under_budget_keeps_all():
    m = SessionMemory(max_tokens=1000)
    m.set_system(SYS)
    m.add(msg("user", 8))
    m.add(msg("assistant", 8))
    assert len(m.window()) == 3


def test_tool_call_never_split_from_results():
    m = SessionMemory(max_tokens=40)
    m.set_system(SYS)
    m.add(msg("user", 40))  # 10 tokens, old
    call = {"role": "assistant", "content": None, "tool_calls": [{"id": "a", "type": "function",
            "function": {"name": "time_now", "arguments": "{}"}}]}
    m.add(call)
    m.add({"role": "tool", "tool_call_id": "a", "content": "y" * 40})
    m.add(msg("assistant", 40))
    w = m.window()
    roles = [x["role"] for x in w]
    # whatever is dropped, a tool message must never appear without its assistant call before it
    for i, x in enumerate(w):
        if x["role"] == "tool":
            assert w[i - 1].get("tool_calls"), roles
    # and a window never starts (after system) with a tool or orphan reply
    assert roles[1] in ("user", "assistant")


def test_window_drops_whole_turns_oldest_first():
    m = SessionMemory(max_tokens=45)
    m.set_system(SYS)
    for i in range(3):
        m.add({"role": "user", "content": f"q{i}" + "x" * 38})
        m.add({"role": "assistant", "content": f"a{i}" + "x" * 38})
    w = m.window()
    assert w[1]["content"].startswith("q2")


def test_clear_keeps_system():
    m = SessionMemory(max_tokens=100)
    m.set_system(SYS)
    m.add(msg("user", 4))
    m.clear()
    assert m.window() == [SYS]
