import json

import pytest

from jammyvoice.tools.spotify import Spotify, SpotifyError, search_uri


class FakeHttp:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, *, data=None, body=None, token=None, timeout=10):
        self.calls.append((method, url.split("?")[0], data, body, token, url))
        for (m, prefix), resp in self.routes.items():
            if m == method and url.startswith(prefix):
                return resp(url, data, body) if callable(resp) else resp
        raise AssertionError(f"unexpected {method} {url}")


TOKEN = ("POST", "https://accounts.spotify.com/api/token")
SEARCH = ("GET", "https://api.spotify.com/v1/search")
DEVICES = ("GET", "https://api.spotify.com/v1/me/player/devices")
PLAY = ("PUT", "https://api.spotify.com/v1/me/player/play")
TRACK = {"tracks": {"items": [{"uri": "spotify:track:1", "name": "Blinding Lights", "artists": [{"name": "The Weeknd"}]}]}}
DEVS = {"devices": [{"id": "phone", "type": "Smartphone", "is_active": False},
                    {"id": "pc", "type": "Computer", "is_active": False}]}


def make(tmp_path, routes, tok=None):
    p = tmp_path / "spotify.json"
    p.write_text(json.dumps(tok if tok is not None else {"refresh_token": "r1", "access_token": "a1",
                                                           "expires_at": 10_000}))
    http = FakeHttp(routes)
    return Spotify("cid", p, http=http, now=lambda: 1000.0), http, p


def test_plays_a_track_on_the_computer(tmp_path):
    s, http, _ = make(tmp_path, {SEARCH: (200, TRACK), DEVICES: (200, DEVS), PLAY: (204, {})})
    assert s.play("blinding lights") == "Blinding Lights by The Weeknd"
    put = [c for c in http.calls if c[0] == "PUT"][0]
    assert put[3] == {"uris": ["spotify:track:1"]} and put[4] == "a1"
    assert put[5].endswith("device_id=pc")  # the computer, not the phone


def test_playlists_play_as_a_context(tmp_path):
    pl = {"playlists": {"items": [None, {"uri": "spotify:playlist:9", "name": "Chill", "owner": {"display_name": "me"}}]}}
    none_of_yours = ("GET", "https://api.spotify.com/v1/me/playlists")
    s, http, _ = make(tmp_path, {none_of_yours: (200, {"items": []}), SEARCH: (200, pl), DEVICES: (200, DEVS),
                                 PLAY: (204, {})})
    assert s.play("chill", "playlist") == "Chill by me"
    assert [c for c in http.calls if c[0] == "PUT"][0][3] == {"context_uri": "spotify:playlist:9"}


def test_no_premium_is_said_plainly(tmp_path):
    s, _, _ = make(tmp_path, {SEARCH: (200, TRACK), DEVICES: (200, DEVS), PLAY: (403, {"error": {"status": 403}})})
    with pytest.raises(SpotifyError, match="Premium"):
        s.play("blinding lights")


def test_expired_token_is_refreshed_and_kept(tmp_path):
    s, http, p = make(tmp_path, {TOKEN: (200, {"access_token": "a2", "expires_in": 3600}), SEARCH: (200, TRACK),
                                 DEVICES: (200, DEVS), PLAY: (204, {})},
                      tok={"refresh_token": "r1", "access_token": "old", "expires_at": 900})
    s.play("x")
    saved = json.loads(p.read_text())
    assert saved["access_token"] == "a2" and saved["refresh_token"] == "r1"
    assert http.calls[0][2]["grant_type"] == "refresh_token" and http.calls[0][2]["client_id"] == "cid"


def test_revoked_sign_in_disconnects(tmp_path):
    s, _, p = make(tmp_path, {TOKEN: (400, {"error": "invalid_grant"})}, tok={"refresh_token": "r1"})
    with pytest.raises(SpotifyError, match="Connect it again"):
        s.play("x")
    assert not p.exists() and not s.connected


def test_not_connected(tmp_path):
    s = Spotify(None, tmp_path / "none.json")
    assert not s.connected
    with pytest.raises(SpotifyError):
        s.play("x")


def test_search_uri():
    assert search_uri("AC/DC back in black") == "spotify:search:AC/DC%20back%20in%20black"


def test_the_phone_plays_on_the_iphone_never_the_computer(tmp_path):
    from jammyvoice.tools.spotify import phone_device

    devs = {"devices": [{"id": "pc", "type": "Computer", "is_active": True},
                        {"id": "other", "type": "Smartphone", "name": "Mum's phone", "is_active": False},
                        {"id": "mine", "type": "Smartphone", "name": "iPhone", "is_active": False}]}
    s, http, _ = make(tmp_path, {SEARCH: (200, TRACK), DEVICES: (200, devs), PLAY: (204, {})})
    assert s.play("blinding lights", pick=phone_device("iPhone")) == "Blinding Lights by The Weeknd"
    assert [c for c in http.calls if c[0] == "PUT"][0][5].endswith("device_id=mine")


def test_spotify_is_woken_on_the_phone_when_it_is_not_there(tmp_path, monkeypatch):
    from jammyvoice.tools import spotify as sp_mod
    from jammyvoice.tools.spotify import phone_device

    monkeypatch.setattr(sp_mod.time, "sleep", lambda s: None)
    woke = []
    answers = [(200, {"devices": [{"id": "pc", "type": "Computer"}]}),
               (200, {"devices": [{"id": "pc", "type": "Computer"}]}),
               (200, {"devices": [{"id": "ph", "type": "Smartphone", "name": "iPhone"}]})]
    s, http, _ = make(tmp_path, {SEARCH: (200, TRACK), DEVICES: lambda *a: answers.pop(0), PLAY: (204, {})})
    s.play("blinding lights", pick=phone_device("iPhone"), wake=lambda: woke.append(1))
    assert woke == [1] and [c for c in http.calls if c[0] == "PUT"][0][5].endswith("device_id=ph")
    s2, _, _ = make(tmp_path, {SEARCH: (200, TRACK), DEVICES: (200, {"devices": []}), PLAY: (204, {})})
    with pytest.raises(SpotifyError, match="not on the phone"):
        s2.play("x", pick=phone_device("iPhone"), wake=lambda: None, wait_s=2, nowhere="not on the phone")


def test_sign_in_does_not_collide_with_the_local_api():
    from pathlib import Path

    from jammyvoice.config.loader import load_config
    from jammyvoice.tools.spotify import REDIRECT_PORT

    assert REDIRECT_PORT != load_config(Path(__file__).parents[2] / "config.yaml").api.port


def test_an_owner_without_premium_is_told_so_not_that_search_broke(tmp_path):
    said = "Active premium subscription required for the owner of the app."
    s, _, _ = make(tmp_path, {SEARCH: (403, {"text": said})})
    with pytest.raises(SpotifyError, match="Premium") as e:
        s.play("blinding lights")
    assert "search" not in e.value.message


MINE = ("GET", "https://api.spotify.com/v1/me/playlists")
LIKED = ("GET", "https://api.spotify.com/v1/me/tracks")
MY_LISTS = {"items": [{"uri": "spotify:playlist:mine1", "name": "Gym 💪"},
                      {"uri": "spotify:playlist:mine2", "name": "Chill Vibes"}], "next": None}
STRANGER = {"playlists": {"items": [{"uri": "spotify:playlist:stranger", "name": "Gym", "owner": {"display_name": "x"}}]}}


def test_your_own_playlist_comes_before_a_strangers(tmp_path):
    s, http, _ = make(tmp_path, {MINE: (200, MY_LISTS), SEARCH: (200, STRANGER), DEVICES: (200, DEVS), PLAY: (204, {})})
    assert s.play("my gym", "playlist") == "your playlist Gym 💪"
    assert [c for c in http.calls if c[0] == "PUT"][0][3] == {"context_uri": "spotify:playlist:mine1"}
    assert not [c for c in http.calls if c[1].endswith("/search")]
    assert s.play("chill vibes", "playlist") == "your playlist Chill Vibes"


def test_no_playlist_of_yours_by_that_name_searches_spotify(tmp_path):
    s, http, _ = make(tmp_path, {MINE: (200, MY_LISTS), SEARCH: (200, STRANGER), DEVICES: (200, DEVS), PLAY: (204, {})})
    assert s.play("road trip", "playlist") == "Gym by x"
    assert [c for c in http.calls if c[0] == "PUT"][0][3] == {"context_uri": "spotify:playlist:stranger"}


def test_a_sign_in_without_playlist_access_says_so_instead_of_playing_a_strangers(tmp_path):
    scope = (403, {"error": {"status": 403, "message": "Insufficient client scope"}})
    s, http, _ = make(tmp_path, {MINE: scope, SEARCH: (200, STRANGER), DEVICES: (200, DEVS), PLAY: (204, {})})
    with pytest.raises(SpotifyError, match="Reconnect"):
        s.play("best music ever", "playlist")
    assert not [c for c in http.calls if c[0] == "PUT"]


def test_liked_songs_play_as_a_list(tmp_path):
    liked = {"items": [{"track": {"uri": "spotify:track:a"}}, {"track": {"uri": "spotify:track:b"}}, {"track": None}]}
    s, http, _ = make(tmp_path, {LIKED: (200, liked), DEVICES: (200, DEVS), PLAY: (204, {})})
    assert s.play("liked songs", "liked") == "your liked songs"
    assert [c for c in http.calls if c[0] == "PUT"][0][3] == {"uris": ["spotify:track:a", "spotify:track:b"]}
    s2, _, _ = make(tmp_path, {LIKED: (403, {"text": "Insufficient client scope"})})
    with pytest.raises(SpotifyError, match="Reconnect"):
        s2.play("liked songs", "liked")


def test_sign_in_asks_to_see_playlists_and_liked_songs():
    from jammyvoice.tools.spotify import SCOPES

    assert {"playlist-read-private", "playlist-read-collaborative", "user-library-read"} <= set(SCOPES.split())


ME = ("GET", "https://api.spotify.com/v1/me")
ID22 = "3cEYpjA9oz9GiPac4AsH4n"


def test_a_playlist_link_you_gave_beats_what_spotify_shows(tmp_path):
    s, http, _ = make(tmp_path, {MINE: (200, {"items": []}), SEARCH: (200, STRANGER), DEVICES: (200, DEVS), PLAY: (204, {})})
    assert s.save_playlist("best music ever", f"https://open.spotify.com/playlist/{ID22}?si=abc123") == "best music ever"
    assert s.play("the best music ever", "playlist") == "your playlist best music ever"
    assert [c for c in http.calls if c[0] == "PUT"][0][3] == {"context_uri": f"spotify:playlist:{ID22}"}
    assert not [c for c in http.calls if c[1].endswith(("/search", "/playlists"))]  # no need to ask Spotify


def test_playlist_links_in_every_shape_and_nothing_else(tmp_path):
    s, _, _ = make(tmp_path, {})
    for link in (f"https://open.spotify.com/playlist/{ID22}", f"https://open.spotify.com/intl-gb/playlist/{ID22}?si=x",
                 f"spotify:playlist:{ID22}", f"look: open.spotify.com/playlist/{ID22} ok"):
        assert s.save_playlist("mix", link) == "mix"
    for bad in ("https://evil.example/playlist/" + ID22, "https://open.spotify.com/track/" + ID22,
                "https://open.spotify.com/playlist/short", ""):
        with pytest.raises(SpotifyError, match="playlist link"):
            s.save_playlist("mix", bad)
    with pytest.raises(SpotifyError, match="name"):
        s.save_playlist("   ", f"spotify:playlist:{ID22}")
    assert s._saved() == [{"name": "mix", "uri": f"spotify:playlist:{ID22}"}]  # re-saving a name replaces it
    assert ID22 in s._saved()[0]["uri"]  # the ID's case is kept


def test_liked_songs_fall_back_to_the_collection_when_spotify_shows_none(tmp_path):
    empty = {"items": [], "total": 0}
    s, http, _ = make(tmp_path, {LIKED: (200, empty), DEVICES: (200, DEVS), PLAY: (204, {}), ME: (200, {"id": "abc123"})})  # ME last: prefix match
    assert s.play("liked songs", "liked") == "your liked songs"
    assert [c for c in http.calls if c[0] == "PUT"][0][3] == {"context_uri": "spotify:user:abc123:collection"}


PLAYER = ("GET", "https://api.spotify.com/v1/me/player")


def test_now_playing_for_the_card(tmp_path):
    item = {"name": "Midnight City", "duration_ms": 243000, "artists": [{"name": "M83"}],
            "album": {"name": "Hurry Up", "images": [
                {"url": "https://i.scdn.co/image/big", "width": 640},
                {"url": "https://i.scdn.co/image/mid", "width": 300},
                {"url": "https://i.scdn.co/image/small", "width": 64}]}}
    s, _, _ = make(tmp_path, {PLAYER: (200, {"is_playing": True, "progress_ms": 61500, "item": item})})
    assert s.now_playing() == {"title": "Midnight City", "artist": "M83", "album": "Hurry Up",
                               "image": "https://i.scdn.co/image/mid", "playing": True,
                               "progress": 61.5, "duration": 243.0}


def test_nothing_playing_is_empty(tmp_path):
    s, _, _ = make(tmp_path, {PLAYER: (204, {})})
    assert s.now_playing() == {}


def test_cover_art_only_from_spotifys_own_host():
    from jammyvoice.tools.spotify import art_url

    assert art_url("spotify:image:ab67616d0000b273" + "a" * 24) == "https://i.scdn.co/image/ab67616d0000b273" + "a" * 24
    assert art_url("https://evil.example/x.png") == ""
    assert art_url([{"url": "http://i.scdn.co.evil.example/x", "width": 300}]) == ""
    assert art_url("spotify:image:../../x") == ""
