"""After Hours: the DJ, Music Roulette, the arcade and your taste profile, as registered tools.

Like every other tool they take validated arguments and pass the safety gate; clearing your
taste profile asks first. Song names come from Spotify and the model, so results are marked as
outside text.
"""

from jammyvoice.arcade.games import Arcade
from jammyvoice.music.dj import DJ
from jammyvoice.music.taste import Taste
from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Registry, Tool, ToolResult


def register_fun(reg: Registry, dj: DJ, arcade: Arcade, taste: Taste, a: str) -> None:
    async def dj_play(x: A.DjPlay) -> ToolResult:
        return await dj.session(x.mood, x.count, x.start_now)

    async def dj_why(_: A.NoArgs) -> ToolResult:
        return dj.why()

    async def music_rate(x: A.MusicRate) -> ToolResult:
        return await dj.rate(x.stars)

    async def taste_show(_: A.NoArgs) -> ToolResult:
        s = taste.summary()
        if not s:
            return ToolResult(True, {}, f"I don't know your taste yet, {a}. Rate a few songs, or tell me "
                              "what you love.")
        p = taste.p
        show = "\n".join([f"Loves: {', '.join(p.likes) or '-'}", f"Dislikes: {', '.join(p.dislikes) or '-'}",
                          f"Rated: {len(p.ratings)}", "Top rated: " + ("; ".join(taste.loved(5)) or "-"),
                          f"Discovered: {', '.join(p.discovered[-10:]) or '-'}", f"Games played: {len(p.games)}"])
        return ToolResult(True, {"likes": p.likes, "dislikes": p.dislikes, "ratings": len(p.ratings),
                                 "discovered": p.discovered[-10:], "games": len(p.games)},
                          f"From what I gather, {a}, {s}.", show=show)

    async def taste_edit(x: A.TasteEdit) -> ToolResult:
        ok = taste.edit(x.action, x.which, x.value)
        if not ok:
            return ToolResult(False, {}, f"{x.value} wasn't on your {x.which} list, {a}.")
        if x.action == "add":
            return ToolResult(True, {x.which: x.value}, f"Noted, {a}: you {'love' if x.which == 'likes' else 'dislike'} "
                              f"{x.value}." + (" I shan't play it." if x.which == "dislikes" else ""))
        return ToolResult(True, {}, f"Taken {x.value} off your {x.which}, {a}.")

    async def taste_clear(_: A.NoArgs) -> ToolResult:
        taste.clear()
        return ToolResult(True, {}, f"Done, {a}. A clean slate: ratings, likes, discoveries and scores, all gone.")

    async def game_start(x: A.GameStart) -> ToolResult:
        return await arcade.start(x.game, x.difficulty, x.rounds, x.genre)

    async def game_answer(x: A.GameAnswer) -> ToolResult:
        return await arcade.answer(x.text)

    async def game_stop(_: A.NoArgs) -> ToolResult:
        return arcade.stop()

    async def game_again(_: A.NoArgs) -> ToolResult:
        return await arcade.again()

    for tool in [
        Tool("dj_play", "DJ a set on Spotify for a mood or activity (late night, gaming, focus, energetic, chill, "
             "cinematic, random discovery, minecraft building, coding, relaxing, or any mood in words). Queued "
             "after the current song unless start_now.", A.DjPlay, dj_play, untrusted_output=True),
        Tool("dj_why", "Explain why the DJ picked the songs in the last set.", A.NoArgs, dj_why,
             untrusted_output=True),
        Tool("music_rate", "Rate the song playing now, 1 to 5 stars ('I love this' = 5, 'I hate this' = 1); the "
             "DJ learns from it.", A.MusicRate, music_rate, untrusted_output=True),
        Tool("taste_show", "Tell the user what you know of their music taste and games.", A.NoArgs, taste_show,
             untrusted_output=True),
        Tool("taste_edit", "Add or remove a genre or artist the user loves or dislikes.", A.TasteEdit, taste_edit),
        Tool("taste_clear", "Erase the whole music taste profile: ratings, likes, discoveries and game scores.",
             A.NoArgs, taste_clear, readback=lambda _: f"Erase your whole music taste profile and scores, {a}?"),
        Tool("game_start", "Start a voice game: trivia, music_trivia, riddles, twenty_questions, would_you_rather, "
             "guess_the_song, guess_the_artist, roulette (Music Roulette: rate unfamiliar tracks) or random.",
             A.GameStart, game_start, untrusted_output=True),
        Tool("game_answer", "The user's answer or move in the game that's on.", A.GameAnswer, game_answer,
             untrusted_output=True),
        Tool("game_stop", "End the game that's on.", A.NoArgs, game_stop),
        Tool("game_again", "Play the last game again.", A.NoArgs, game_again, untrusted_output=True),
    ]:
        reg.register(tool)
