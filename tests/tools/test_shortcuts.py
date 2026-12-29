import pytest

from jammyvoice.tools.registry import Registry
from jammyvoice.tools.shortcuts import ShortcutRefused, Shortcuts, register_shortcuts


@pytest.fixture
def sc(tmp_path):
    return Shortcuts(tmp_path / "data" / "shortcuts.json")


def test_kept_across_restarts_and_matched_loosely(sc):
    sc.add("Minecraft Bedrock", "open OderSo launcher.exe")  # the .exe is dropped
    again = Shortcuts(sc.path)
    for said in ["Minecraft Bedrock.", "minecraft bedrock please", "Open Minecraft Bedrock", "launch minecraft bedrock"]:
        assert again.expand(said).does == "open OderSo launcher", said
    assert again.expand("minecraft") is None and again.expand("open minecraft") is None


def test_phrase_with_a_verb_also_answers_without_it(sc):
    sc.add("Open Minecraft Bedrock", "open OderSo launcher")
    assert sc.expand("minecraft bedrock").does == "open OderSo launcher"


@pytest.mark.parametrize("phrase,does", [("stand down", "open notepad"), ("chill", "chill"), ("x", "open notepad"),
                                         ("movie night", "")])
def test_refused(sc, phrase, does):
    with pytest.raises(ShortcutRefused):
        sc.add(phrase, does)


def test_remove_and_replace(sc):
    sc.add("movie night", "open Netflix")
    _, old = sc.add("Movie night", "open Disney Plus")
    assert old.does == "open Netflix" and len(sc) == 1
    assert sc.remove("the movie night").phrase == "Movie night" and len(sc) == 0
    assert sc.remove("nothing") is None


async def test_tools_check_the_app_exists(sc):
    r = Registry()

    async def check(does):
        return "I can't find an app called photoshop" if "photoshop" in does else None

    register_shortcuts(r, sc, "sir", check=check)

    async def call(name, args=None):
        return await r.get(name).run(r.validate(name, args or {}))

    res = await call("make_shortcut", {"phrase": "Minecraft Bedrock", "does": "open OderSo launcher"})
    assert res.say == "Done. When you say Minecraft Bedrock, I'll open OderSo launcher."
    res = await call("make_shortcut", {"phrase": "edit", "does": "open photoshop"})
    assert not res.ok and "can't find an app called photoshop" in res.say and len(sc) == 1
    assert (await call("list_shortcuts")).say == "Minecraft Bedrock means open OderSo launcher."
    assert (await call("remove_shortcut", {"phrase": "minecraft bedrock"})).ok


def test_edit_finds_the_shortcut_you_meant(sc):
    sc.add("Good music", "play Chon")
    new, old = sc.add("good musik", "play Polyphia", edit=True)
    assert (new.phrase, new.does, old.does) == ("Good music", "play Polyphia", "play Chon") and len(sc) == 1
    with pytest.raises(ShortcutRefused):
        sc.add("movie night", "open Netflix", edit=True)


def test_a_misread_sentence_is_refused(sc):
    with pytest.raises(ShortcutRefused):
        sc.add("that when i say", 'Play bedrock", it opens the app')


KNOWN = {"netflix", "spotify", "notepad", "command and conquer", "hit and run"}


@pytest.mark.parametrize("does,steps", [
    ("open netflix and mute yourself", ["open netflix", "mute yourself"]),
    ("open spotify and set the volume to 40", ["open spotify", "set the volume to 40"]),
    ("open netflix, set the volume to 40 and then mute yourself", ["open netflix", "set the volume to 40", "mute yourself"]),
    ("it opens Netflix and mutes yourself", ["open Netflix", "mute yourself"]),
    ("open netflix on my laptop and mute yourself", ["open netflix", "mute yourself"]),
    ("open netflix and spotify", ["open netflix", "open spotify"]),
    ("open Command and Conquer", ["open Command and Conquer"]),
    ("open Command and Conquer and mute yourself", ["open Command and Conquer", "mute yourself"]),
    ("open hit and run and mute yourself", ["open hit and run", "mute yourself"]),
    ("open photoshop and mute yourself", ["open photoshop", "mute yourself"]),
    ("play Chon", ["play Chon"]), ("play rock and roll", ["play rock and roll"]),
    ("play Simon and Garfunkel and mute yourself", ["play Simon and Garfunkel", "mute yourself"]),
    ("remind me to call Sam and close the shed", ["remind me to call Sam and close the shed"]),
])
def test_steps(does, steps):
    from jammyvoice.brain.fastpath import clean_does
    from jammyvoice.tools.shortcuts import split_steps

    assert split_steps(clean_does(does), KNOWN.__contains__) == steps
