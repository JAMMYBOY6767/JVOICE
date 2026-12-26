"""Second batch of tools: paste, documents, notes, the page you're on, Wikipedia and the
dictionary, looking at the screen, moving windows, Spotify (through the Spicetify extension, your
account, or just its search).

Everything here keeps the rules of the first batch: files only inside the allowed folders
and never overwritten, outside text marked untrusted, keys never sent to a terminal.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from jammyvoice.safety.gate import typing_target_denied
from jammyvoice.tools import args as A
from jammyvoice.tools import web
from jammyvoice.tools.paths import PathDenied, find_files, is_runnable, new_path, resolve_under_roots
from jammyvoice.tools.registry import Registry, Tool, ToolResult
from jammyvoice.tools.spicetify import SpicetifyError
from jammyvoice.tools.spotify import SpotifyError, search_uri
from jammyvoice.tools.textfiles import APPEND_EXT, READ_EXT, FileError, append_line, read_text

NOTES_FILE = "JammyVoice notes.md"
_FILLER = re.compile(r"\b(my|the|a|file|document|doc|text file|called|named)\b", re.I)
_WINDOW_SAID = {
    "left": "Moved {t} to the left", "right": "Moved {t} to the right", "top": "Moved {t} to the top",
    "bottom": "Moved {t} to the bottom", "maximize": "Maximised {t}", "minimize": "Minimised {t}",
    "restore": "Restored {t}", "next_screen": "Moved {t} to the other screen",
}


@dataclass
class Ctx:
    a: str
    run: Callable
    platform: object
    roots: list[Path]
    default_dir: Path | None
    get: Callable[[str], Awaitable[tuple[str, str, bytes]]]
    find_app: Callable[[str], Awaitable[tuple[str, str, str | None] | None]]
    read_page: Callable[[str], Awaitable[ToolResult]]


def _sentences(text: str, n: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(parts[:n])


def locate(name: str, roots: list[Path], exts: frozenset[str]) -> list[Path]:
    """Files the user could mean, best first. A path inside the roots wins outright."""
    try:
        p = resolve_under_roots(name, roots)
        if p.is_file():
            return [p]
    except PathDenied as e:
        if "outside" in e.message:
            raise
    want = re.sub(r"\s+", " ", _FILLER.sub(" ", Path(name).stem if Path(name).suffix else name)).strip().lower()
    if not want:
        return []
    hits = [h for h in find_files(want, roots, limit=20) if h.is_file() and h.suffix.lower() in exts]
    exact = [h for h in hits if h.stem.lower() == want]
    return exact + [h for h in hits if h not in exact]


def register_more(reg: Registry, c: Ctx, *, vision=None, spotify=None, link=None,
                  get_control: Callable[[], str] = lambda: "spicetify") -> None:
    a, run, platform = c.a, c.run, c.platform

    def blocking(fn, *args):
        return asyncio.get_running_loop().run_in_executor(None, fn, *args)

    # ---------- paste ----------
    async def paste(_: A.NoArgs) -> ToolResult:
        text = await run(platform.clipboard_get)
        if not text:
            return ToolResult(False, {}, f"Your clipboard is empty, {a}.")
        fg = await run(platform.foreground)
        if not fg.get("hwnd"):
            return ToolResult(False, {}, f"There's no window to paste into, {a}. Click where it should go first.")
        if typing_target_denied(fg.get("exe", "")):
            return ToolResult(False, {"refused": fg.get("exe")},
                              f"I won't paste into {fg.get('exe', 'that')}, {a}. In there it could run commands.")
        await run(platform.paste)
        return ToolResult(True, {"length": len(text)}, f"Pasted, {a}.")

    # ---------- documents ----------
    def pick(name: str, exts: frozenset[str]) -> tuple[Path | None, ToolResult | None]:
        try:
            found = locate(name, c.roots, exts)
        except PathDenied as e:
            return None, ToolResult(False, {"error": e.message}, f"I can't: {e.message}, {a}.")
        if not found:
            return None, None
        if len(found) > 1 and found[0].stem.lower() == found[1].stem.lower():
            names = ", ".join(f"{p.name} in {p.parent.name}" for p in found[:3])
            return None, ToolResult(False, {"choices": [str(p) for p in found[:3]]},
                                    f"I found more than one: {names}. Which one, {a}?")
        return found[0], None

    async def read_file(x: A.ReadFile) -> ToolResult:
        p, problem = await blocking(pick, x.name, READ_EXT)
        if problem:
            return problem
        if p is None:
            return ToolResult(False, {"error": "not found"}, f"I couldn't find a document called {x.name}, {a}.")
        try:
            text, cut = await blocking(read_text, p)
        except FileError as e:
            return ToolResult(False, {"error": e.message}, f"I can't read {p.name}: {e.message}, {a}.")
        if not text:
            return ToolResult(False, {"file": p.name}, f"{p.name} is empty, {a}.")
        return ToolResult(True, {"file": p.name, "text": text, "cut_short": cut}, f"I've read {p.name}, {a}.",
                          show=str(p))

    async def append_to_file(x: A.AppendToFile) -> ToolResult:
        p, problem = await blocking(pick, x.name, APPEND_EXT)
        if problem:
            return problem
        created = p is None
        if created:  # nothing by that name: start it
            try:
                p = new_path(x.name if Path(x.name).suffix else x.name + ".txt", c.roots, c.default_dir)
            except PathDenied as e:
                return ToolResult(False, {"error": e.message}, f"I can't: {e.message}, {a}.")
            if is_runnable(p):
                return ToolResult(False, {"error": "runnable type"}, f"I won't make {p.suffix} files, {a}.")
        try:
            await blocking(append_line, p, x.text)
        except FileError as e:
            return ToolResult(False, {"error": e.message}, f"I can't: {e.message}, {a}.")
        say = f"Started {p.name} with that, {a}." if created else f"Added to {p.stem}, {a}."
        return ToolResult(True, {"file": str(p), "created": created}, say, show=str(p))

    async def take_note(x: A.TakeNote) -> ToolResult:
        if c.default_dir is None:
            return ToolResult(False, {}, f"There's no folder I'm allowed to keep notes in, {a}.")
        p = c.default_dir / NOTES_FILE
        stamp = (await run(platform.now)).strftime("%d %b %Y, %H:%M")
        try:
            await blocking(append_line, p, f"- {stamp}: {x.text}")
        except (FileError, OSError):
            return ToolResult(False, {}, f"I couldn't save that note, {a}.")
        return ToolResult(True, {"file": str(p)}, f"Noted, {a}.", show=str(p))

    # ---------- the web ----------
    async def current_page(_: A.NoArgs) -> ToolResult:
        url = await run(platform.browser_url)
        if not url:
            return ToolResult(False, {}, f"I can't see a web page open, {a}.")
        res = await c.read_page(url)
        if res.ok:
            res.data["note"] = "Fetched fresh, without the browser's sign-ins: pages behind a login may differ."
        return res

    async def lookup(x: A.Lookup) -> ToolResult:
        try:
            title = web.parse_wiki_search((await c.get(web.wiki_search_url(x.query)))[2])
            if title and not web.same_name(x.query, title):  # its nearest spelling is somebody else
                title = None
            found = web.parse_wiki_summary((await c.get(web.wiki_summary_url(title)))[2]) if title else None
        except web.WebError as e:
            return ToolResult(False, {"error": e.message}, f"I couldn't look that up: {e.message}, {a}.")
        if not found:
            return ToolResult(False, {"not_found": True, "note": "Try ask_web."},
                              f"Wikipedia has nothing on {x.query}, {a}.")
        title, text = found
        return ToolResult(True, {"title": title, "summary": text, "source": "Wikipedia"},
                          _sentences(text, 2), web=web.looked_up(x.query, [
                              (f"{title} (Wikipedia)", "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_")))]))

    async def define(x: A.Define) -> ToolResult:
        try:
            senses = web.parse_definition((await c.get(web.define_url(x.word)))[2])
        except web.WebError:
            senses = []
        if not senses:
            return ToolResult(False, {}, f"I don't have a definition for {x.word}, {a}.")
        pos, first = senses[0]
        art = "an" if pos[:1] in "aeiou" else "a"
        say = f"{x.word.capitalize()}{f', as {art} {pos}' if pos else ''}: {first.rstrip('.')}."
        return ToolResult(True, {"word": x.word, "senses": [{"part": p, "definition": d} for p, d in senses]}, say)

    # ---------- the screen ----------
    async def look_at_screen(x: A.LookAtScreen) -> ToolResult:
        if vision is None:
            return ToolResult(False, {}, f"I can't see the screen on this setup, {a}.")
        try:
            jpeg = await run(platform.capture_screen)
            answer = await vision.ask(jpeg, x.question)
        except Exception:  # noqa: BLE001 -- network, model or capture: say so, don't crash
            return ToolResult(False, {}, f"I couldn't get a look at the screen, {a}.")
        if not answer:
            return ToolResult(False, {}, f"I couldn't make sense of the screen, {a}.")
        return ToolResult(True, {"answer": answer}, answer)

    # ---------- windows ----------
    async def window(x: A.WindowAction) -> ToolResult:
        target = None
        if x.app and x.action != "minimize_all":
            found = await c.find_app(x.app)
            if found is None or not found[2]:
                return ToolResult(False, {}, f"I can't find {x.app} to move, {a}.")
            target = found[2]
        try:
            title = await run(platform.window_action, target, x.action)
        except Exception as e:  # noqa: BLE001
            msg = getattr(e, "message", None) or "that didn't work"
            return ToolResult(False, {"error": msg}, f"I couldn't: {msg}, {a}.")
        if x.action == "minimize_all":
            return ToolResult(True, {}, f"Everything's minimised, {a}.")
        name = x.app or "it"
        return ToolResult(True, {"window": title[:80]}, _WINDOW_SAID[x.action].format(t=name) + f", {a}.")

    # ---------- Spotify ----------
    needs_ext = f"That needs the JammyVoice extension in Spotify. Turn on Spotify control in Settings, {a}."

    async def linked(start: bool) -> bool:
        """Is the extension in Spotify talking to us? With start, open Spotify and wait for it."""
        if link is None or get_control() != "spicetify":
            return False
        if not link.connected and start and link.installed():
            await run(platform.launch, "spotify:")
            await link.wait_connected(15)
        return link.connected

    def _short(s) -> str:
        return str(s or "")[:100]

    async def spotify_save_playlist(x: A.SpotifySavePlaylist) -> ToolResult:
        if spotify is None:
            return ToolResult(False, {}, f"Spotify isn't set up, {a}.")
        try:
            name = spotify.save_playlist(x.name, x.link)
        except SpotifyError as e:
            return ToolResult(False, {"error": e.message}, f"{e.message}, {a}.")
        return ToolResult(True, {"saved": name}, f"Saved. Say \"play my {name} playlist\" and I'll play it, {a}.")

    async def spotify_play(x: A.SpotifyPlay) -> ToolResult:
        if x.kind == "liked" and (spotify is None or not spotify.connected):  # only your account knows them
            return ToolResult(False, {}, f"Playing your liked songs needs Spotify connected with your account, {a}. "
                                         "It's under Spotify in my Settings.")
        told = x.kind == "playlist" and spotify is not None and spotify.connected and bool(spotify.saved_match(x.query))
        if x.kind != "liked" and not told and await linked(start=True):  # a playlist you saved plays through your account
            # "play Chon" is a band, not a song: when no song has that name, try it as an artist, then an album
            kinds = [x.kind] + ([k for k in ("artist", "album") if k != x.kind] if x.kind == "track" else [])
            nothing = None
            for i, kind in enumerate(kinds):
                try:
                    got = await link.call("play", timeout=10 if i == 0 else 6, query=x.query, kind=kind)
                    return ToolResult(True, {"playing": _short(got.get("label")), "kind": kind},
                                      f"Playing {_short(got.get('label'))}, {a}.")
                except SpicetifyError as e:
                    if "found nothing" not in e.message:
                        break  # not a miss but a fault: try the other ways below
                    nothing = e
            else:
                return ToolResult(False, {"error": nothing.message}, f"Spotify found nothing for {x.query}, {a}.")
        if get_control() != "search" and spotify is not None and spotify.connected:
            try:
                label = await blocking(spotify.play, x.query, x.kind, lambda: platform.launch("spotify:"))
            except SpotifyError as e:
                return ToolResult(False, {"error": e.message}, f"{e.message}, {a}.")
            return ToolResult(True, {"playing": label}, f"Playing {label}, {a}.")
        await run(platform.launch, search_uri(x.query))
        return ToolResult(True, {"opened": "search"},
                          f"I've opened Spotify search for {x.query}, {a}. Turn on Spotify control in Settings "
                          "and I can press play myself.")

    async def ext(cmd: str, **kw) -> tuple[dict | None, ToolResult | None]:
        if not await linked(start=False):
            if link is not None and get_control() == "spicetify" and link.installed():
                return None, ToolResult(False, {}, f"Spotify isn't open, {a}.")
            return None, ToolResult(False, {}, needs_ext)
        try:
            return await link.call(cmd, **kw), None
        except SpicetifyError as e:
            return None, ToolResult(False, {"error": e.message}, f"Spotify said: {e.message}, {a}.")

    async def now_playing(_: A.NoArgs) -> ToolResult:
        got, problem = await ext("now_playing")
        if problem:
            return problem
        if not got.get("title"):
            return ToolResult(True, {"playing": False}, f"Nothing's playing, {a}.")
        title, artist = _short(got["title"]), _short(got.get("artist"))
        song = f"{title} by {artist}" if artist else title
        verb = "This is" if got.get("playing") else "Paused on"
        data = {"title": title, "artist": artist, "album": _short(got.get("album")), "liked": bool(got.get("liked")),
                "playing": bool(got.get("playing"))}
        return ToolResult(True, data, f"{verb} {song}, {a}.")

    async def like(x: A.SpotifyLike) -> ToolResult:
        _, problem = await ext("like", on=x.on)
        if problem:
            return problem
        return ToolResult(True, {"liked": x.on}, f"Added to your Liked Songs, {a}." if x.on
                          else f"Removed it from your Liked Songs, {a}.")

    async def queue(x: A.SpotifyQueue) -> ToolResult:
        got, problem = await ext("queue", query=x.query)
        if problem:
            return problem
        return ToolResult(True, {"queued": _short(got.get("label"))}, f"Queued {_short(got.get('label'))}, {a}.")

    async def shuffle(x: A.SpotifyShuffle) -> ToolResult:
        args = {} if x.on is None else {"on": x.on}
        got, problem = await ext("shuffle", **args)
        if problem:
            return problem
        on = bool(got.get("on"))
        return ToolResult(True, {"shuffle": on}, f"Shuffle's {'on' if on else 'off'}, {a}.")

    for tool in [
        Tool("paste", "Paste the clipboard into the window the user is using (Ctrl+V).", A.NoArgs, paste),
        Tool("read_file", "Read a document (txt, md, docx, pdf...) from the user's folders by name, to "
             "summarise it or answer from it.", A.ReadFile, read_file, untrusted_output=True),
        Tool("append_to_file", "Add a line to a text file in the user's folders ('add milk to my shopping "
             "list'). Never overwrites; starts the file if there is none.", A.AppendToFile, append_to_file),
        Tool("take_note", "Save a note the user dictates, with the date and time, to their notes file.",
             A.TakeNote, take_note),
        Tool("current_page", "Read the web page open in the user's browser right now.", A.NoArgs, current_page,
             untrusted_output=True),
        Tool("lookup", "A short Wikipedia summary about a person, place or thing.", A.Lookup, lookup,
             untrusted_output=True),
        Tool("define", "Dictionary definition of an English word.", A.Define, define, untrusted_output=True),
        Tool("look_at_screen", "Look at the user's screen and answer a question about it (an error, a "
             "chart, what's open).", A.LookAtScreen, look_at_screen, untrusted_output=True),
        Tool("window", "Arrange windows: left/right/top/bottom half, maximize, minimize, restore, move to the "
             "other screen, or minimize_all. No app = the window the user is using.", A.WindowAction, window),
        Tool("spotify_play", "Play a song, album, artist or playlist on Spotify by name ('liked songs' plays "
             "the user's likes).", A.SpotifyPlay, spotify_play, untrusted_output=True),
        Tool("spotify_now_playing", "What song is playing on Spotify.", A.NoArgs, now_playing,
             untrusted_output=True),
        Tool("spotify_like", "Like (or unlike) the song playing on Spotify.", A.SpotifyLike, like),
        Tool("spotify_save_playlist", "Remember one of the user's Spotify playlists by name, from the share link "
             "they typed, so 'play my <name> playlist' finds it. Only when they give you a Spotify playlist link.",
             A.SpotifySavePlaylist, spotify_save_playlist),
        Tool("spotify_queue", "Add a song to the Spotify queue by name.", A.SpotifyQueue, queue,
             untrusted_output=True),
        Tool("spotify_shuffle", "Turn Spotify shuffle on or off.", A.SpotifyShuffle, shuffle),
    ]:
        reg.register(tool)
