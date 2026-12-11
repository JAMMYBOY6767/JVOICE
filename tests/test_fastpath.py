

def test_save_playlist_by_link_keeps_the_links_capitals():
    from jammyvoice.brain.fastpath import match
    hit = match("Save my playlists best music ever as https://open.spotify.com/playlist/37i9dQZF1FwJVYfmnFy6Lm?si=Fr8C", set())
    assert hit.tool == "spotify_save_playlist"
    assert hit.args["name"] == "best music ever"
    assert "37i9dQZF1FwJVYfmnFy6Lm" in hit.args["link"]


def test_holodeck_open_and_close_phrases():
    from jammyvoice.brain.fastpath import FastIntent, match, set_holodeck_open

    for said in ("activate holodeck", "open the holodeck", "holodeck mode", "start holodeck"):
        assert match(said, set()) == FastIntent("holodeck", {"action": "activate"}), said
    for said in ("close holodeck", "exit the holodeck", "leave holodeck"):
        assert match(said, set()) == FastIntent("holodeck", {"action": "close"}), said
    assert match("hybrid mode", set()) == FastIntent("holodeck", {"action": "hybrid"})
    assert match("full screen holodeck", set()) == FastIntent("holodeck", {"action": "full"})
    set_holodeck_open(lambda: False)
    nxt = match("next one", set())
    assert nxt is None or nxt.tool != "holodeck"
