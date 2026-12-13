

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


def test_hand_control_modes_and_clicks():
    from jammyvoice.brain.fastpath import FastIntent, match, set_hand_pointer, set_holodeck_open

    set_holodeck_open(lambda: False)
    set_hand_pointer(lambda: False)
    assert match("window mode", set()) == FastIntent("hand_control", {"on": True, "mode": "windows"})
    assert match("hand control window mode", set()) == FastIntent("hand_control", {"on": True, "mode": "windows"})
    assert match("mouse mode", set()) == FastIntent("hand_control", {"on": True, "mode": "pointer"})
    assert match("hand control mouse mode", set()) == FastIntent("hand_control", {"on": True, "mode": "pointer"})
    # clicking by voice only means anything while the hand is the mouse
    m = match("click", set())
    assert m is None or m.tool != "hand_control"
    set_hand_pointer(lambda: True)
    for said, action in (("click", "click"), ("left click", "click"), ("double click", "double_click"),
                         ("right click", "right_click"), ("scroll down", "scroll_down"), ("scroll up", "scroll_up")):
        assert match(said, set()) == FastIntent("hand_control", {"on": True, "action": action}), said
    set_holodeck_open(lambda: True)  # the Holodeck has the hands
    m = match("click", set())
    assert m is None or m.tool != "hand_control"
    set_holodeck_open(lambda: False)
    set_hand_pointer(lambda: False)


def test_holodeck_show_phrases():
    from jammyvoice.brain.fastpath import FastIntent, match, set_holodeck_open

    show = lambda q: FastIntent("holodeck", {"action": "show", "query": q})
    set_holodeck_open(lambda: False)
    assert match("show me a jet engine in the holodeck", set()) == show("jet engine")
    assert match("activate holodeck and show me the rtx 5090", set()) == show("rtx 5090")
    assert match("show me a jet engine", set()) != show("jet engine")  # closed: not ours
    set_holodeck_open(lambda: True)
    assert match("show me a jet engine", set()) == show("jet engine")
    assert match("show me the rtx 5090", set()) == show("rtx 5090")
    assert match("next one", set()) == FastIntent("holodeck", {"action": "next"})
    assert match("previous one", set()) == FastIntent("holodeck", {"action": "previous"})
    assert match("show my holodeck library", set()) == FastIntent("holodeck", {"action": "library"})
    set_holodeck_open(lambda: False)
    m = match("next one", set())
    assert m is None or m.tool != "holodeck"


def test_holodeck_add_and_remove_phrases():
    from jammyvoice.brain.fastpath import FastIntent, match, set_holodeck_open

    add = lambda q: FastIntent("holodeck", {"action": "add", "query": q})
    rem = lambda q: FastIntent("holodeck", {"action": "remove", "query": q})
    set_holodeck_open(lambda: True)
    for said, q in [("add a brain", "brain"), ("add a brain next to it", "brain"), ("bring up a skeleton next to it", "skeleton"),
                    ("put the skeleton beside the heart", "skeleton"), ("show me a brain next to it", "brain"),
                    ("also show a skeleton", "skeleton"), ("and add a rtx 5090 please", "rtx 5090")]:
        assert match(said, set()) == add(q), said
    assert match("show me a brain", set()) == FastIntent("holodeck", {"action": "show", "query": "brain"})  # alone: replaces
    assert match("add milk to my shopping list", set()) != add("milk")
    assert match("remove the brain", set()) == rem("brain")
    assert match("get rid of the skeleton", set()) == rem("skeleton")
    assert match("clear the stage", set()) == rem("all")
    set_holodeck_open(lambda: False)
    for said in ("add a brain", "remove the brain", "clear the stage"):
        m = match(said, set())
        assert m is None or m.tool != "holodeck", said
