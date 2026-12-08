

def test_save_playlist_by_link_keeps_the_links_capitals():
    from jammyvoice.brain.fastpath import match
    hit = match("Save my playlists best music ever as https://open.spotify.com/playlist/37i9dQZF1FwJVYfmnFy6Lm?si=Fr8C", set())
    assert hit.tool == "spotify_save_playlist"
    assert hit.args["name"] == "best music ever"
    assert "37i9dQZF1FwJVYfmnFy6Lm" in hit.args["link"]
