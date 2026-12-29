import pytest

from jammyvoice.brain.fastpath import FastIntent, KillIntent, classify_confirm, match, words_to_int

ALIASES = {"browser", "notepad", "task manager"}


def m(text, aliases=ALIASES):
    return match(text, aliases)


@pytest.mark.parametrize(
    "text,tool,args",
    [
        ("Volume up.", "volume_step", {"delta": 10}),
        ("turn the volume up", "volume_step", {"delta": 10}),
        ("louder", "volume_step", {"delta": 10}),
        ("Volume down", "volume_step", {"delta": -10}),
        ("quieter please", "volume_step", {"delta": -10}),
        ("set volume to forty", "volume_set", {"level": 40}),
        ("volume 75 percent", "volume_set", {"level": 75}),
        ("Set the volume to 40%.", "volume_set", {"level": 40}),
        ("volume to thirty", "volume_set", {"level": 30}),
        ("Hey Jarvis, volume seventy five", "volume_set", {"level": 75}),
        ("mute", "mute", {"on": True}),
        ("unmute", "mute", {"on": False}),
        ("pause", "media", {"action": "play_pause"}),
        ("play", "media", {"action": "play_pause"}),
        ("resume the music", "media", {"action": "play_pause"}),
        ("next track", "media", {"action": "next"}),
        ("skip", "media", {"action": "next"}),
        ("previous", "media", {"action": "previous"}),
        ("What time is it?", "time_now", {}),
        ("what's the time", "time_now", {}),
        ("what's the date", "date_today", {}),
        ("what day is it", "date_today", {}),
        ("open browser", "open_app", {"alias": "browser"}),
        ("Open the task manager.", "open_app", {"alias": "task manager"}),
        ("lock the screen", "lock_screen", {}),
        ("battery", "system_info", {"fields": ["battery"]}),
        ("how's my battery", "system_info", {"fields": ["battery"]}),
    ],
)
def test_fast_hits(text, tool, args):
    r = m(text)
    assert isinstance(r, FastIntent), text
    assert (r.tool, r.args) == (tool, args)


@pytest.mark.parametrize("text", ["Jarvis, stop", "stand down", "stop", "Stop."])
def test_kill(text):
    assert isinstance(m(text), KillIntent)


@pytest.mark.parametrize(
    "text",
    [
        "turn the volume up and email John",  # compound / unknown words: never tier 0
        "open spotify",  # no such alias
        "open browser and search for cats",
        "volume to a hundred and fifty",  # out of range
        "what time is it in Tokyo",
        "pause for a second and think",
        "",
    ],
)
def test_misses(text):
    assert m(text) is None


def test_open_needs_alias():
    assert m("open browser", aliases=set()) is None


@pytest.mark.parametrize(
    "s,n",
    [("forty", 40), ("seventy five", 75), ("seventy-five", 75), ("100", 100), ("a hundred", 100), ("zero", 0),
     ("nine", 9), ("twelve", 12), ("forty two", 42), ("one hundred", 100), ("banana", None), ("forty banana", None)],
)
def test_words_to_int(s, n):
    assert words_to_int(s) == n


@pytest.mark.parametrize("text", ["yes", "Yes please.", "do it", "go ahead", "confirm", "yeah", "Yes, sir."])
def test_confirm_yes(text):
    assert classify_confirm(text) == "yes"


@pytest.mark.parametrize("text", ["no", "cancel", "stop", "don't", "No thanks.", "never mind"])
def test_confirm_no(text):
    assert classify_confirm(text) == "no"


@pytest.mark.parametrize("text", ["yes no", "maybe", "", "what?", "yes, but don't"])
def test_confirm_unclear(text):
    assert classify_confirm(text) == "unclear"


@pytest.mark.parametrize("text", ["How's my buttery?", "battery level", "what's the battery"])
def test_battery_mishearings(text):
    r = m(text)
    assert isinstance(r, FastIntent) and r.tool == "system_info"


@pytest.mark.parametrize("text,tool,args", [
    ("Take a screenshot.", "screenshot", {}),
    ("screenshot", "screenshot", {}),
    ("Set a timer for 5 minutes.", "timer_set", {"seconds": 300}),
    ("timer for thirty seconds", "timer_set", {"seconds": 30}),
    ("set a ten minute timer", "timer_set", {"seconds": 600}),
    ("set a timer for one hour", "timer_set", {"seconds": 3600}),
    ("Show me pasta recipes in my browser.", "web_search", {"query": "pasta recipes"}),
    ("google cheap flights to rome in the browser", "web_search", {"query": "cheap flights to rome"}),
    ("Play my liked songs.", "spotify_play", {"query": "liked songs", "kind": "liked"}),
    ("play my favourite songs", "spotify_play", {"query": "liked songs", "kind": "liked"}),
    ("play my gym playlist", "spotify_play", {"query": "gym", "kind": "playlist"}),
    ("Play my playlist named best music ever", "spotify_play", {"query": "best music ever", "kind": "playlist"}),
    ("Play music from the playlist named “best music ever”", "spotify_play",
     {"query": "best music ever", "kind": "playlist"}),
    ("play the playlist called road trip", "spotify_play", {"query": "road trip", "kind": "playlist"}),
])
def test_phase5_fast_hits(text, tool, args):
    r = m(text)
    assert isinstance(r, FastIntent), text
    assert (r.tool, r.args) == (tool, args)


@pytest.mark.parametrize("text", ["set a timer", "timer for banana minutes", "take a screenshot and email it"])
def test_phase5_misses(text):
    r = m(text)
    assert not (isinstance(r, FastIntent) and r.tool in ("screenshot", "timer_set"))


@pytest.mark.parametrize("text,tool,args", [
    ("What song is this?", "spotify_now_playing", {}),
    ("what's playing", "spotify_now_playing", {}),
    ("Like this song.", "spotify_like", {"on": True}),
    ("unlike this song", "spotify_like", {"on": False}),
    ("Add Blinding Lights to the queue.", "spotify_queue", {"query": "blinding lights"}),
    ("queue up levitating", "spotify_queue", {"query": "levitating"}),
    ("play bad guy next", "spotify_queue", {"query": "bad guy"}),
    ("turn shuffle on", "spotify_shuffle", {"on": True}),
    ("turn off shuffle", "spotify_shuffle", {"on": False}),
    ("stop shuffling", "spotify_shuffle", {"on": False}),
    ("add milk to my shopping list", "append_to_file", {"text": "milk", "name": "shopping list"}),
])
def test_spotify_extension_phrases(text, tool, args):
    r = m(text)
    assert isinstance(r, FastIntent), text
    assert (r.tool, r.args) == (tool, args)


def test_queue_needs_a_real_song():
    assert m("play it next") is None


@pytest.mark.parametrize("text", ["Search for cheap flights to Rome.", "google pasta recipes",
                                  "look up how to get the fortnite pirate token"])
def test_plain_searches_go_to_the_model_to_be_answered(text):
    assert m(text) is None


@pytest.mark.parametrize("text,tool,args", [
    ("Remember that my brother is called Sam.", "remember", {"text": "my brother is called Sam"}),
    ("remember my PS5 is in the loft", "remember", {"text": "my PS5 is in the loft"}),
    ("What do you know about me?", "recall", {}),
    ("forget everything", "forget", {"what": "everything"}),
    ("forget that my PS5 is in the loft", "forget", {"what": "my ps5 is in the loft"}),
])
def test_memory_phrases(text, tool, args):
    r = m(text)
    assert isinstance(r, FastIntent), text
    assert (r.tool, r.args) == (tool, args)


@pytest.mark.parametrize("text", ["remember to call mum at five", "forget it", "never mind, forget it"])
def test_not_memory(text):
    r = m(text)
    assert not (isinstance(r, FastIntent) and r.tool in ("remember", "forget"))


@pytest.mark.parametrize("text,args", [
    ("Open Minecraft Bedrock = open Oderso launcher.exe", {"phrase": "Open Minecraft Bedrock", "does": "open Oderso launcher"}),
    ('create a shortcut that when i say, "Play bedrock", it opens the app "OderSo Launcher.exe" located in my apps '
     'folder', {"phrase": "Play bedrock", "does": "open OderSo Launcher"}),
    ('make a shortcut where when i say, "Good music", you play songs by the band "Chon"',
     {"phrase": "Good music", "does": "play Chon"}),
    ('whenever I say "chill" play lofi on spotify', {"phrase": "chill", "does": "play lofi on spotify"}),
    ("change my good music shortcut to play Polyphia", {"phrase": "good music", "does": "play Polyphia", "edit": True}),
    ("edit the shortcut for play bedrock so it opens minecraft launcher",
     {"phrase": "play bedrock", "does": "open minecraft launcher", "edit": True}),
    ("When I say Minecraft Bedrock, open OderSo launcher.", {"phrase": "Minecraft Bedrock", "does": "open OderSo launcher"}),
    ("whenever I say movie night then open Netflix", {"phrase": "movie night", "does": "open Netflix"}),
    ("make a shortcut called chill to play my chill vibes playlist", {"phrase": "chill", "does": "play my chill vibes playlist"}),
])
def test_making_shortcuts(text, args):
    r = m(text)
    assert isinstance(r, FastIntent) and (r.tool, r.args) == ("make_shortcut", args)


@pytest.mark.parametrize("text", ["2+2 = 4", "when i say hello", "what is two plus two"])
def test_not_shortcuts(text):
    r = m(text)
    assert not (isinstance(r, FastIntent) and r.tool == "make_shortcut")


@pytest.mark.parametrize("text", ["pause my music", "stop my music", "resume the music", "pause spotify"])
def test_music_pause_is_direct(text):
    assert (m(text).tool, m(text).args) == ("media", {"action": "play_pause"})


def test_list_and_remove_shortcuts():
    assert m("what shortcuts do I have").tool == "list_shortcuts"
    assert m("delete the shortcut movie night").args == {"phrase": "movie night"}


@pytest.mark.parametrize("text,goal", [
    ("Tutorial mode, help me install OBS.", "install OBS"),
    ("Jarvis, tutorial mode: I want to change my wallpaper", "change my wallpaper"),
    ("tutorial mode", ""),
    ("walk me through setting up a printer", "setting up a printer"),
    ("can you guide me through installing Python?", "installing Python"),
])
def test_tutorial_start_phrases(text, goal):
    r = m(text)
    assert (r.tool, r.args) == ("tutorial_start", {"goal": goal})


@pytest.mark.parametrize("text", ["stop the tutorial", "end tutorial mode", "tutorial mode off", "exit tutorial"])
def test_tutorial_stop_phrases(text):
    assert m(text).tool == "tutorial_stop"


@pytest.mark.parametrize("text", ["teach me to cook", "talk me through the french revolution"])
def test_ordinary_questions_are_not_tutorials(text):
    r = m(text)
    assert not (isinstance(r, FastIntent) and r.tool.startswith("tutorial"))


def test_a_model_of_something_is_a_3d_model():
    from jammyvoice.brain.fastpath import match

    assert match("make me a model of a chess piece", set()).tool == "model_3d"
    got = match("make me a playlist of model songs", set())
    assert got is None or got.tool != "model_3d"


@pytest.mark.parametrize("text,args", [
    ("mute yourself", {"on": True, "who": "jarvis"}), ("mute urself", {"on": True, "who": "jarvis"}),
    ("Mute Jarvis.", {"on": True, "who": "jarvis"}), ("unmute yourself", {"on": False, "who": "jarvis"}),
    ("unmute jarvis", {"on": False, "who": "jarvis"}), ("you can talk again", {"on": False, "who": "jarvis"}),
    ("mute", {"on": True}), ("jarvis, mute the sound", {"on": True}), ("unmute", {"on": False})])
def test_muting_him_is_not_muting_the_pc(text, args):
    assert m(text) == FastIntent("mute", args)


def test_a_known_website_opens_when_theres_no_app():
    assert m("open netflix") == FastIntent("open_url", {"url": "https://www.netflix.com"})
    assert m("open the youtube website") == FastIntent("open_url", {"url": "https://www.youtube.com"})
    assert match("open netflix", {"netflix"}) == FastIntent("open_app", {"alias": "netflix"})
    assert m("open netflix-login.example") is None


@pytest.mark.parametrize("text", [
    "if i say activate movie mode, open netflix and mute yourself", "if i say activate movie mode open netflix and mute yourself",
    "make it so when i say activate movie mode you open netflix and mute urself",
    "make it so that if I say activate movie mode, you open netflix and mute yourself"])
def test_movie_mode_however_its_said(text):
    r = m(text)
    assert r.tool == "make_shortcut" and r.args["phrase"] == "activate movie mode"
    assert r.args["does"].replace("urself", "yourself").replace("yoyourself", "yourself") == "open netflix and mute yourself"


def test_a_comma_still_decides_where_the_phrase_ends():
    assert m("when I say I want to open bedrock, open OderSo").args == {"phrase": "I want to open bedrock", "does": "open OderSo"}
