"""Spotify: play a song, album, artist or playlist by name.

With a Spotify developer app (client ID in Settings) and a Premium account, it searches
and starts playback on your computer through the Web API. Sign-in is PKCE: no secret is
stored, only the refresh token, in data/spotify.json (never logged).
Without that, it opens the Spotify app's search for what you asked.
"""

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
# reading your playlists and liked songs: "play my gym playlist" finds yours, not a stranger's
SCOPES = ("user-modify-playback-state user-read-playback-state playlist-read-private "
          "playlist-read-collaborative user-library-read")
_FILLER = {"my", "the", "a", "playlist", "playlists", "list"}
REDIRECT_PORT = 8768  # not 8767: the local API (and so Jammy Mobile) is there
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}/callback"  # Spotify refuses "localhost"
KINDS = ("track", "album", "artist", "playlist")


class SpotifyError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


ART_HOST = "https://i.scdn.co/image/"  # Spotify's own picture host; nothing else is shown


def art_url(images) -> str:
    """The smallest cover that's still sharp at card size, from Spotify's own host only."""
    if isinstance(images, str):  # the app's own form: spotify:image:<id>
        m = re.fullmatch(r"spotify:image:([0-9a-f]{20,64})", images)
        return ART_HOST + m.group(1) if m else (images if images.startswith(ART_HOST) else "")
    ok = [i for i in images or [] if isinstance(i, dict) and str(i.get("url", "")).startswith(ART_HOST)]
    if not ok:
        return ""
    big = [i for i in ok if (i.get("width") or 0) >= 120]
    return min(big, key=lambda i: i.get("width") or 0)["url"] if big else ok[0]["url"]


def search_uri(query: str) -> str:
    """No account connected: open the desktop app's search."""
    return "spotify:search:" + urllib.parse.quote(query)


# a playlist's share link or URI. The 22-character ID is case-sensitive: never lower-case it
_PLAYLIST_REF = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z]{2}/)?playlist/|spotify:playlist:)([A-Za-z0-9]{22})(?![A-Za-z0-9])")


def playlist_uri(link: str) -> str | None:
    m = _PLAYLIST_REF.search(link or "")
    return f"spotify:playlist:{m.group(1)}" if m else None


def _best(want: list[str], lists: list[dict]) -> dict | None:
    """The playlist whose title best matches the spoken words: all of them, or one inside the other, or
    at least half in common."""
    best, best_score = None, 0.0
    for p in lists:
        have = _words(p.get("name", ""))
        if not have:
            continue
        if have == want:
            score = 3.0
        elif " ".join(want) in " ".join(have) or " ".join(have) in " ".join(want):
            score = 2.0
        else:
            score = len(set(want) & set(have)) / max(len(set(want)), len(set(have)))
            if score < 0.5:
                continue
        if score > best_score:
            best, best_score = p, score
    return best


def _words(name: str) -> list[str]:
    """'My Gym 💪 playlist!' -> ['gym']: what a spoken name and a playlist title have in common."""
    clean = "".join(ch if ch.isalnum() else " " for ch in name.lower())
    return [w for w in clean.split() if w not in _FILLER]


def phone_device(name: str) -> Callable[[list[dict]], str | None]:
    """Picks the iPhone's Spotify among the devices: the smartphone with this name, else an active
    smartphone, else any smartphone. Never the computer."""
    def pick(devs: list[dict]) -> str | None:
        phones = [x for x in devs if (x.get("type") or "").lower() == "smartphone"]
        named = [x for x in phones if (x.get("name") or "").strip().lower() == name.strip().lower()]
        for group in (named, [x for x in phones if x.get("is_active")], phones):
            if group:
                return group[0]["id"]
        return None
    return pick


def _pkce() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _http(method: str, url: str, *, data: dict | None = None, body: dict | None = None,
          token: str | None = None, timeout: float = 10) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    raw = None
    if data is not None:
        raw = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        raw = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif method == "PUT":
        raw = b""
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=raw, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 -- fixed Spotify hosts
            text = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(text) if text.strip() else {})
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(text) if text.strip() else {}
        except ValueError:  # Spotify sometimes explains a refusal in plain text: keep it
            return e.code, {"text": text.strip()[:300]}
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SpotifyError("I couldn't reach Spotify") from None


class Spotify:
    def __init__(self, client_id: str | None, token_path: Path, http: Callable = _http,
                 now: Callable[[], float] = time.time):
        self.client_id = (client_id or "").strip() or None
        self._path, self._http, self._now = token_path, http, now
        self._saved_path = token_path.with_name("spotify_playlists.json")
        self._lock = threading.Lock()

    # ---------- tokens ----------
    def _load(self) -> dict:
        try:
            return json.loads(self._path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, tok: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(tok), "utf-8")
        os.replace(tmp, self._path)

    @property
    def connected(self) -> bool:
        return bool(self.client_id and self._load().get("refresh_token"))

    def disconnect(self) -> None:
        try:
            self._path.unlink()
        except FileNotFoundError:
            pass

    def _token(self) -> str:
        with self._lock:
            tok = self._load()
            if not tok.get("refresh_token") or not self.client_id:
                raise SpotifyError("Spotify isn't connected. Connect it in Settings")
            if tok.get("access_token") and tok.get("expires_at", 0) > self._now() + 60:
                return tok["access_token"]
            status, d = self._http("POST", TOKEN_URL, data={"grant_type": "refresh_token",
                                                            "refresh_token": tok["refresh_token"],
                                                            "client_id": self.client_id})
            if status != 200 or "access_token" not in d:
                if d.get("error") == "invalid_grant":
                    self.disconnect()
                    raise SpotifyError("Spotify signed me out. Connect it again in Settings")
                raise SpotifyError("Spotify wouldn't let me in")
            tok.update(access_token=d["access_token"], expires_at=self._now() + int(d.get("expires_in", 3600)))
            if d.get("refresh_token"):
                tok["refresh_token"] = d["refresh_token"]
            self._save(tok)
            return tok["access_token"]

    # ---------- sign in (blocking; run it in a thread) ----------
    def login(self, open_browser: Callable[[str], None], timeout: float = 180) -> None:
        if not self.client_id:
            raise SpotifyError("add your Spotify client ID first")
        verifier, challenge = _pkce()
        state = secrets.token_urlsafe(16)
        got: dict = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                if urllib.parse.urlsplit(self.path).path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                if q.get("state", [""])[0] != state:
                    got["error"] = "state mismatch"
                else:
                    got["code"] = q.get("code", [""])[0]
                    got["error"] = q.get("error", [""])[0]
                ok = bool(got.get("code")) and not got.get("error")
                page = ("<h2>JammyVoice is connected to Spotify.</h2><p>You can close this tab.</p>" if ok
                        else "<h2>Spotify wasn't connected.</h2><p>You can close this tab and try again.</p>")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(page.encode())

            def log_message(self, *a):  # never print the code to a console
                pass

        try:
            server = HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)  # loopback only
        except OSError:
            raise SpotifyError(f"port {REDIRECT_PORT} is busy, so I can't finish signing in") from None
        server.timeout = 1
        url = AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": self.client_id, "response_type": "code", "redirect_uri": REDIRECT_URI, "state": state,
            "scope": SCOPES, "code_challenge_method": "S256", "code_challenge": challenge})
        try:
            open_browser(url)
            end = self._now() + timeout
            while "code" not in got and "error" not in got and self._now() < end:
                server.handle_request()
        finally:
            server.server_close()
        if not got.get("code") or got.get("error"):
            raise SpotifyError("sign-in was cancelled or timed out" if not got.get("error")
                               else f"Spotify said {got['error']}")
        status, d = self._http("POST", TOKEN_URL, data={
            "grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT_URI,
            "client_id": self.client_id, "code_verifier": verifier})
        if status != 200 or "refresh_token" not in d:
            raise SpotifyError("Spotify didn't accept the sign-in")
        self._save({"refresh_token": d["refresh_token"], "access_token": d.get("access_token", ""),
                    "expires_at": self._now() + int(d.get("expires_in", 3600))})

    # ---------- playing ----------
    def find(self, query: str, kind: str) -> tuple[str, str]:
        """(uri, 'Name by Artist')."""
        status, d = self._http("GET", f"{API}/search?" + urllib.parse.urlencode(
            {"q": query, "type": kind, "limit": 1}), token=self._token())
        if status == 401:
            raise SpotifyError("Spotify signed me out. Connect it again in Settings")
        if status == 403 and "premium" in str(d.get("text", "")).lower():
            raise SpotifyError("Spotify says the account that made the Jammy app on developer.spotify.com "
                               "needs Premium, and that it can take a few hours to start working after "
                               "subscribing")
        if status != 200:
            raise SpotifyError(f"Spotify's search didn't work ({status})")
        items = (d.get(kind + "s") or {}).get("items") or []
        items = [i for i in items if i]
        if not items:
            raise SpotifyError(f"Spotify has nothing called {query}")
        it = items[0]
        by = ", ".join(a.get("name", "") for a in it.get("artists", [])[:2])
        owner = (it.get("owner") or {}).get("display_name", "")
        label = it.get("name", query) + (f" by {by}" if by else f" by {owner}" if owner and kind == "playlist" else "")
        return it["uri"], label

    # ---------- playlists you told me about (Spotify's developer rules can hide the list from this app) ----------
    def _saved(self) -> list[dict]:
        try:
            d = json.loads(self._saved_path.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        return [p for p in d if isinstance(p, dict) and p.get("name") and playlist_uri(p.get("uri", ""))] \
            if isinstance(d, list) else []

    def saved_match(self, query: str) -> tuple[str, str] | None:
        found = _best(_words(query), self._saved()) if _words(query) else None
        return (found["uri"], f"your playlist {found['name']}") if found else None

    def save_playlist(self, name: str, link: str) -> str:
        """Remember 'name' as this playlist, from its share link or URI. Returns the name kept."""
        uri = playlist_uri(link)
        name = " ".join((name or "").split())[:60]
        if not uri:
            raise SpotifyError("That doesn't look like a Spotify playlist link. In Spotify, open the playlist, "
                               "press the three dots, then Share and Copy link")
        if not _words(name):
            raise SpotifyError("I need a name for that playlist")
        kept = [p for p in self._saved() if p["name"].lower() != name.lower()] + [{"name": name, "uri": uri}]
        self._saved_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._saved_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(kept[-100:]), "utf-8")
        os.replace(tmp, self._saved_path)
        return name

    def my_playlist(self, query: str) -> tuple[str, str] | None:
        """One of your own (or followed) playlists whose name matches, or None: no match, or the
        sign-in is missing the playlists permission (then it says so)."""
        want = _words(query)
        if not want:
            return None
        told = self.saved_match(query)  # a link you gave me beats whatever Spotify's list shows
        if told:
            return told
        token = self._token()
        url, lists = f"{API}/me/playlists?limit=50", []
        for _ in range(4):  # up to 200 playlists
            status, d = self._http("GET", url, token=token)
            if status == 403:  # signed in before playlists were asked for: don't pass off a stranger's as yours
                raise SpotifyError("I can't see your playlists yet. Press Reconnect under Spotify in my Settings")
            if status != 200:
                return None
            lists += [p for p in d.get("items") or [] if p and p.get("uri")]
            url = d.get("next") or ""
            if not url.startswith(API + "/"):
                break
        best = _best(want, lists)
        return (best["uri"], f"your playlist {best.get('name', query)}") if best else None

    def liked_body(self) -> dict:
        """What to play for 'my liked songs': your newest likes as a list, or, when Spotify shows this app
        none, the Liked Songs collection itself."""
        token = self._token()
        try:
            return {"uris": self.liked()}
        except SpotifyError as e:
            if "haven't liked" not in e.message:
                raise
        status, d = self._http("GET", f"{API}/me", token=token)
        if status != 200 or not d.get("id"):
            raise SpotifyError("You haven't liked any songs on Spotify yet")
        return {"context_uri": f"spotify:user:{d['id']}:collection"}

    def liked(self) -> list[str]:
        """Your newest liked songs (up to 50), to play as a list."""
        status, d = self._http("GET", f"{API}/me/tracks?limit=50", token=self._token())
        if status == 403:
            raise SpotifyError("I can't see your liked songs yet. Press Reconnect under Spotify in my Settings")
        if status != 200:
            raise SpotifyError(f"Spotify wouldn't give me your liked songs ({status})")
        uris = [i["track"]["uri"] for i in d.get("items") or [] if i and i.get("track") and i["track"].get("uri")]
        if not uris:
            raise SpotifyError("You haven't liked any songs on Spotify yet")
        return uris

    def now_playing(self) -> dict:
        """Blocking. What your account is playing, for the app's card; {} when nothing is."""
        status, d = self._http("GET", f"{API}/me/player?additional_types=episode", token=self._token())
        if status == 204 or not isinstance(d, dict) or not d.get("item"):
            return {}
        if status >= 400:
            raise SpotifyError("Spotify wouldn't say what's playing")
        it = d["item"]
        album = it.get("album") or {}
        images = album.get("images") or it.get("images") or []
        artist = ", ".join(a.get("name", "") for a in it.get("artists") or []) or (it.get("show") or {}).get("name", "")
        return {"title": it.get("name") or "", "artist": artist, "album": album.get("name") or "",
                "image": art_url(images), "playing": bool(d.get("is_playing")),
                "progress": (d.get("progress_ms") or 0) / 1000, "duration": (it.get("duration_ms") or 0) / 1000}

    def _device(self, token: str, pick: Callable[[list[dict]], str | None] | None = None) -> str | None:
        status, d = self._http("GET", f"{API}/me/player/devices", token=token)
        devs = [x for x in (d.get("devices") or []) if x.get("id") and not x.get("is_restricted")]
        if pick is not None:
            return pick(devs)
        if not devs:
            return None
        for x in devs:
            if x.get("is_active"):
                return x["id"]
        comp = [x for x in devs if (x.get("type") or "").lower() == "computer"]
        return (comp or devs)[0]["id"]

    def play(self, query: str, kind: str = "track", wake: Callable[[], None] | None = None,
             pick: Callable[[list[dict]], str | None] | None = None, wait_s: int = 8,
             nowhere: str = "Spotify isn't open on any device") -> str:
        """Start playing. Returns what is playing. Raises SpotifyError with something sayable.
        pick chooses the device (default: the active one, else the computer); wake opens Spotify
        where it should play when that device isn't there yet."""
        if kind == "liked":
            body, label = self.liked_body(), "your liked songs"
        else:
            mine = self.my_playlist(query) if kind == "playlist" else None
            uri, label = mine or self.find(query, kind)
            body = {"uris": [uri]} if kind == "track" else {"context_uri": uri}
        token = self._token()
        device = self._device(token, pick)
        if device is None and wake is not None:
            wake()  # open the Spotify app, so there is something to play on
            for _ in range(wait_s):
                time.sleep(1)
                device = self._device(token, pick)
                if device:
                    break
        if device is None:
            raise SpotifyError(nowhere)
        status, d = self._http("PUT", f"{API}/me/player/play?device_id={device}", body=body, token=token)
        if status in (200, 202, 204):
            return label
        if status == 403:
            raise SpotifyError("Spotify won't take orders from apps without Premium")
        if status == 404:
            raise SpotifyError("Spotify couldn't find a device to play on")
        raise SpotifyError(f"Spotify said no ({status})")
