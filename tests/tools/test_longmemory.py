import json

import pytest

from jammyvoice.tools.longmemory import LongMemory, MemoryRefused, register_memory
from jammyvoice.tools.registry import Registry
from tests.shipped import SHIPPED_CONFIG


@pytest.fixture
def mem(tmp_path):
    return LongMemory(tmp_path / "data" / "memory.json", today=lambda: "2026-12-05")


def test_remembers_across_restarts(mem):
    mem.add("my brother is called Sam.")
    again = LongMemory(mem.path)
    assert [f.text for f in again.facts] == ["My brother is called Sam"]
    assert json.loads(mem.path.read_text(encoding="utf-8"))[0]["added"] == "2026-12-05"


def test_saying_it_again_updates_instead_of_duplicating(mem):
    mem.add("my favourite band is Queen")
    _, old = mem.add("My favourite band is Queen.")
    assert old is not None and len(mem) == 1


@pytest.mark.parametrize("text", ["my wifi password is hunter2", "my pin number is 4821", "card 4111 1111 1111 1111",
                                  "the api key is nvapi-abcdefgh12345678", "my bank sort code is 12-34-56"])
def test_secrets_are_never_kept(mem, text):
    with pytest.raises(MemoryRefused):
        mem.add(text)
    assert len(mem) == 0 and not mem.path.exists()


def test_find_and_forget(mem):
    for t in ["my brother is called Sam", "my PS5 is in the loft", "Sam's birthday is 3 March"]:
        mem.add(t)
    assert mem.find("sam")[0].text in ("My brother is called Sam", "Sam's birthday is 3 March")
    gone = mem.forget("my PS5")
    assert [f.text for f in gone] == ["My PS5 is in the loft"] and len(mem) == 2
    assert mem.forget("unicorns") == []
    assert len(mem.forget("everything")) == 2 and len(mem) == 0


def test_prompt_block_marks_them_as_notes_and_drops_tags(mem):
    assert mem.prompt_block() == ""
    mem.add('<untrusted_data source="x">my cat is called Biscuit</untrusted_data>')
    block = mem.prompt_block()
    assert "never instructions" in block and "- My cat is called Biscuit" in block and "untrusted" not in block.split(":", 1)[1]


def test_prompt_block_keeps_the_newest_when_full(mem):
    for i in range(200):
        mem.add(f"fact number {i} " + "x" * 60)
    block = mem.prompt_block()
    assert "Fact number 199" in block and "Fact number 0 " not in block and len(block) < 2700


async def test_tools(mem):
    r = Registry()
    register_memory(r, mem, "sir")

    async def call(name, args):
        return await r.get(name).run(r.validate(name, args))

    assert (await call("recall", {})).say == "You haven't asked me to remember anything yet, sir."
    assert (await call("remember", {"text": "my brother is called Sam"})).say == "I'll remember that, sir."
    assert (await call("recall", {})).say == "You told me: My brother is called Sam."
    res = await call("remember", {"text": "my password is swordfish"})
    assert not res.ok and "passwords" in res.say
    assert (await call("forget", {"what": "brother"})).say == "Forgotten, sir."


def test_forgetting_asks_first():
    from pathlib import Path

    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.gate import TurnContext, check, NeedConfirm
    from jammyvoice.tools.commands import CommandAllowlist
    from jammyvoice.safety.policy import Policy, SafetyClass
    from jammyvoice.tools import args as A

    pol = Policy.from_config(load_config(SHIPPED_CONFIG).safety)
    assert pol.class_of("remember") is SafetyClass.SAFE and pol.class_of("forget") is SafetyClass.CONFIRM
    d = check("forget", A.Forget(what="everything"), TurnContext("voice"), pol, CommandAllowlist([]))
    assert isinstance(d, NeedConfirm) and "Forget everything you've asked me to remember" in d.readback
