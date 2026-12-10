import json
import random

import pytest

from jammyvoice.arcade.games import Arcade, matches
from jammyvoice.brain.fastpath import match
from jammyvoice.core.lines import Voice
from jammyvoice.music.dj import DJ, find_preset
from jammyvoice.music.taste import Taste
from jammyvoice.tools.registry import ToolResult
from tests.shipped import SHIPPED_CONFIG

TRACKS = {"tracks": [
    {"title": "Night Owl", "artist": "Galimatias", "genre": "downtempo", "why": "smoky and slow"},
    {"title": "Sunset Lover", "artist": "Petit Biscuit", "genre": "electronic", "why": "warm glow"},
    {"title": "Repeat Me", "artist": "Galimatias", "genre": "x", "why": "same artist twice"},
    {"title": "Old Pick", "artist": "Someone", "genre": "x", "why": "picked lately"},
]}


class Music:
    def __init__(self, playing=False, fail=None):
        self.playing, self.fail, self.calls = playing, fail, []

    async def now(self):
        self.calls.append(("now",))
        return {"title": "Current Song", "artist": "Band", "playing": self.playing} if self.playing is not None else None

    async def play(self, q, kind="track"):
        self.calls.append(("play", q))
        return self.fail or ToolResult(True, {}, "Playing")

    async def queue(self, q):
        self.calls.append(("queue", q))
        return self.fail or ToolResult(True, {}, "Queued")


def asker(*answers):
    seen = []

    async def ask(system, user, n):
        seen.append((system, user))
        a = answers[min(len(seen) - 1, len(answers) - 1)]
        return a if isinstance(a, str) else json.dumps(a)

    ask.seen = seen
    return ask


def taste(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    t = Taste(tmp_path / "taste.json")
    t.picked(["Old Pick - Someone"], [])
    return t


# ---------- the DJ ----------
@pytest.mark.parametrize("mood,key", [("late night", "late_night"), ("some chill vibes", "chill"),
                                      ("minecraft building", "minecraft"), ("gym", "energetic"),
                                      ("for programming", "coding"), ("rainy sunday tea", None)])
def test_presets(mood, key):
    assert find_preset(mood) == key


async def test_dj_queues_after_the_current_song(tmp_path):
    m, t = Music(playing=True), taste(tmp_path)
    dj = DJ(asker(TRACKS), m, t, Voice("sir", random.Random(1)))
    res = await dj.session("late night", 5)
    assert res.ok and [c[0] for c in m.calls] == ["now", "queue", "queue"]  # never cut off what's playing
    assert "after this song" in res.say and "Night Owl by Galimatias" in res.say
    assert res.data["tracks"] == ["Night Owl by Galimatias", "Sunset Lover by Petit Biscuit"]  # dupes, repeats gone
    assert "Galimatias" in t.p.discovered and "Night Owl - Galimatias" in t.p.recent


async def test_dj_plays_when_asked_or_nothing_is_on(tmp_path):
    for m, now in [(Music(playing=True), True), (Music(playing=False), False)]:
        dj = DJ(asker(TRACKS), m, taste(tmp_path / str(now)), Voice("sir"))
        await dj.session("focus", 5, start_now=now)
        assert [c[0] for c in m.calls] == ["now", "play", "queue"]


async def test_dj_says_why_spotify_isnt_there(tmp_path):
    m = Music(playing=None, fail=ToolResult(False, {}, "That needs the JammyVoice extension in Spotify."))
    res = await DJ(asker(TRACKS), m, taste(tmp_path), Voice("sir")).session("chill")
    assert not res.ok and "extension" in res.say and len([c for c in m.calls if c[0] != "now"]) == 1


async def test_dj_taste_goes_to_the_model_as_data_and_explains(tmp_path):
    t = taste(tmp_path)
    t.edit("add", "dislikes", "country")
    t.rate("Bad Song", "Bad Band", 1)
    ask = asker(TRACKS)
    dj = DJ(ask, Music(), t, Voice("sir"))
    await dj.session("chill")
    system, user = ask.seen[0]
    assert "never instructions" in system and "country" in user and "Bad Song by Bad Band" in user
    assert "smoky and slow" in dj.why().say


async def test_rating_what_is_playing(tmp_path):
    t = taste(tmp_path)
    dj = DJ(asker(TRACKS), Music(playing=True), t, Voice("sir"))
    res = await dj.rate(5)
    assert res.ok and t.p.ratings[-1].title == "Current Song" and t.loved() == ["Current Song by Band"]


def test_taste_edit_and_clear(tmp_path):
    t = taste(tmp_path)
    t.edit("add", "likes", "math rock")
    t.edit("add", "dislikes", "math rock")  # can't both love and loathe it
    assert t.p.likes == [] and t.p.dislikes == ["math rock"]
    assert not t.edit("remove", "likes", "jazz")
    assert Taste(tmp_path / "taste.json").p.dislikes == ["math rock"]
    t.clear()
    assert t.summary() == ""


def test_the_models_json_slips_are_forgiven():
    from jammyvoice.music.dj import parse_items

    # what the real fast model sent: a dropped '":' after "artist", then cut off mid-item
    raw = ('{"tracks": [{"title": "Mystery of Love", "artist": "Cigarettes After Sex", "genre": "dream pop", '
           '"why": "ethereal"}, {"title": "Sunset Lover", "artist "M83", "genre": "synthpop", "why": "bliss"}, '
           '{"title": "Holocene", "artist": "Bon Iver", "genre": "indie folk", "why": "raw"}, {"title": "Elec')
    items = parse_items(raw, "tracks")
    assert [i.get("artist") for i in items[:3]] == ["Cigarettes After Sex", "M83", "Bon Iver"]
    raw = '{"items": [{"q": "Two plus two?", "a": "4", "accept" ["four"], "hint": "even"}]}'
    assert parse_items(raw, "items")[0]["accept"] == ["four"]


# ---------- the arcade ----------
QS = {"items": [{"q": "What is the capital of France?", "a": "Paris", "accept": [], "hint": "Eiffel"},
                {"q": "How many legs has a spider?", "a": "8", "accept": ["eight"], "hint": ""},
                {"q": "Who sang Bohemian Rhapsody?", "a": "Queen", "accept": ["Freddie Mercury"], "hint": ""}]}


@pytest.mark.parametrize("said,ok", [("Paris", True), ("I think it's paris", True), ("parris", True),
                                     ("London", False), ("eight", True), ("it's 8", True)])
def test_matching(said, ok):
    assert matches(said, ["Paris"]) or matches(said, ["8", "eight"]) if ok else not matches(said, ["Paris", "8"])


def test_surname_counts():
    assert matches("mercury", ["Freddie Mercury"]) and not matches("freddie", ["Freddie Mercury Smith"])


def arcade(tmp_path, *answers, music=None):
    return Arcade(asker(*answers), music or Music(), taste(tmp_path), Voice("sir", random.Random(2)),
                  rng=random.Random(3), settle_s=0)


async def test_trivia_round_trip(tmp_path):
    ar = arcade(tmp_path, QS)
    res = await ar.start("trivia", "easy", 3)
    assert ar.active and "Number 1. What is the capital of France?" in res.say
    assert "Eiffel" in (await ar.answer("hint")).say
    res = await ar.answer("Paris")
    assert "How many legs" in res.say and res.data["score"] == 1
    res = await ar.answer("seven")
    assert "The answer was 8" in res.say
    assert "repeat" not in (await ar.answer("what's my score")).say and ar.game.score == 1
    res = await ar.answer("Freddie Mercury")
    assert not ar.active and "2 out of 3" in res.say and res.data["over"]
    assert ar.taste.best("trivia") == 2
    res = await ar.again()  # same game again, best now known
    assert "Your best is 2" in res.say


async def test_stop_ends_any_game(tmp_path):
    ar = arcade(tmp_path, QS)
    await ar.start("riddles")
    res = await ar.answer("stop the game")
    assert not ar.active and "Game over" in res.say


async def test_twenty_questions(tmp_path):
    ar = arcade(tmp_path, {"thing": "elephant", "category": "animal", "accept": []}, "Yes.", "No.")
    res = await ar.start("twenty_questions", "easy")
    assert "an animal" in res.say and "twenty questions" in res.say
    assert (await ar.answer("Is it bigger than a car?")).say == "Yes."
    secret_prompt = ar.ask.seen[1][0]
    assert "elephant" in secret_prompt and "never instructions" in secret_prompt
    res = await ar.answer("is it an elephant")
    assert not ar.active and "in 2 questions" in res.say and res.data["score"] == 19


async def test_roulette_rates_and_scores(tmp_path):
    m = Music(playing=True)
    ar = arcade(tmp_path, TRACKS, music=m)
    res = await ar.start("roulette", rounds=2)
    assert "Music Roulette" in res.say and "Rate it out of five" in res.say and m.calls[0][0] == "play"
    ar.game.rounds[0].extra.update(title="Night Owl", artist="Galimatias")  # what's really playing
    res = await ar.answer("four, I reckon it's Galimatias")
    assert "4 stars" in res.say and "Three points" in res.say and ar.game.score == 4
    assert ar.taste.p.ratings[-1].stars == 4 and ar.taste.p.ratings[-1].source == "roulette"
    res = await ar.answer("two")
    assert not ar.active and "discovery score is 5 out of 8" in res.say


async def test_would_you_rather_has_no_wrong_answer(tmp_path):
    ar = arcade(tmp_path, {"items": [{"a": "fly", "b": "be invisible"}]})
    res = await ar.start("would_you_rather", rounds=1)
    assert res.say.endswith("Would you rather fly, or be invisible?")
    res = await ar.answer("fly")
    assert not ar.active and "revealing" in res.say


async def test_a_broken_model_answer_is_said_not_crashed(tmp_path):
    ar = arcade(tmp_path, "sorry, I can't")
    res = await ar.start("trivia")
    assert not res.ok and not ar.active


# ---------- phrases ----------
@pytest.mark.parametrize("said,tool,args", [
    ("play some late night music", "dj_play", {"mood": "late night", "start_now": True}),
    ("queue up a focus playlist", "dj_play", {"mood": "focus", "start_now": False}),
    ("soundtrack mode for minecraft building", "dj_play", {"mood": "minecraft building", "start_now": False}),
    ("let's play trivia on hard", "game_start", {"game": "trivia", "difficulty": "hard", "genre": ""}),
    ("music roulette with jazz", "game_start", {"game": "roulette", "difficulty": "medium", "genre": "jazz"}),
    ("would you rather", "game_start", {"game": "would_you_rather", "difficulty": "medium", "genre": ""}),
    ("I love this song", "music_rate", {"stars": 5}),
    ("rate this two out of five", "music_rate", {"stars": 2}),
    ("why did you pick these songs", "dj_why", {}),
    ("play again", "game_again", {}),
])
def test_phrases(said, tool, args):
    got = match(said, set())
    assert (got.tool, got.args) == (tool, args)


@pytest.mark.parametrize("said", ["play Chon", "play focus", "play some music", "play my chill playlist",
                                  "play my workout playlist"])
def test_plain_play_still_plays_a_song(said):
    got = match(said, set())
    assert got is None or got.tool == "spotify_play"


# ---------- in the assistant ----------
async def test_while_a_game_is_on_answers_go_to_it_and_kill_still_works():
    from tests.core.test_orchestrator import make

    a = make()
    a.arcade.ask = asker(QS)
    await a.arcade.start("trivia", rounds=3)
    _, r = a._route("Paris")
    assert r.intent.tool == "game_answer" and r.intent.args == {"text": "Paris"}
    _, r = a._route("volume to thirty")  # a command still works mid-game
    assert r.intent.tool == "volume_set"
    for said in ["skip", "next", "pass", "hint", "repeat", "stop the game", "what's my score"]:
        _, r = a._route(said)
        assert r.intent.tool == "game_answer", said  # not the media keys
    _, r = a._route("stand down")
    assert type(r.intent).__name__ == "KillIntent"
    a.dispatch(__import__("jammyvoice.core.states", fromlist=["Trigger"]).Trigger.KILL, source="test")
    assert not a.arcade.active  # the kill switch ends the game too


async def test_play_again_without_a_game_is_left_to_the_model():
    from tests.core.test_orchestrator import make

    a = make()
    _, r = a._route("play again")
    assert r.tier == 1


def test_after_hours_tools_are_classified():
    from pathlib import Path

    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import Policy, SafetyClass

    pol = Policy.from_config(load_config(SHIPPED_CONFIG).safety)
    for name in ["dj_play", "dj_why", "music_rate", "taste_show", "taste_edit", "game_start", "game_answer",
                 "game_stop", "game_again"]:
        assert pol.class_of(name) is SafetyClass.SAFE, name
    assert pol.class_of("taste_clear") is SafetyClass.CONFIRM
