// JammyVoice for Spotify (Spicetify extension). Made by JammyVoice; reinstall from its Settings.
// Connects only to JammyVoice on this PC (127.0.0.1) and runs a short fixed list of commands.
(function jammyvoice() {
	if (!window.Spicetify || !Spicetify.Player || !Spicetify.Platform || !Spicetify.CosmosAsync) {
		setTimeout(jammyvoice, 300);
		return;
	}

	var URL = "ws://127.0.0.1:__PORT__";
	var KEY = "__TOKEN__";
	var delay = 1000;
	var ws = null;

	function connect() {
		try {
			ws = new WebSocket(URL);
		} catch (e) {
			return retry();
		}
		ws.onopen = function () {
			delay = 1000;
			ws.send(JSON.stringify({ type: "hello", token: KEY, version: String(Spicetify.Platform.version || "") }));
		};
		ws.onmessage = function (ev) {
			var msg;
			try {
				msg = JSON.parse(ev.data);
			} catch (e) {
				return;
			}
			var fn = COMMANDS[msg && msg.cmd];
			if (!fn) {
				return answer(msg && msg.id, false, null, "unknown command");
			}
			Promise.resolve()
				.then(function () { return fn(msg.args || {}); })
				.then(function (data) { answer(msg.id, true, data || {}); })
				.catch(function (e) { answer(msg.id, false, null, (e && e.message) || String(e)); });
		};
		ws.onclose = retry;
		ws.onerror = function () {};
	}

	function retry() {
		ws = null;
		setTimeout(connect, delay);
		delay = Math.min(delay * 2, 15000);
	}

	function answer(id, ok, data, error) {
		if (ws && ws.readyState === 1) {
			ws.send(JSON.stringify({ id: id, ok: ok, data: data, error: error }));
		}
	}

	// ---------- finding things ----------
	function artists(list) {
		return (list || []).map(function (a) { return a.name; }).filter(Boolean).slice(0, 2).join(" and ");
	}

	function label(kind, it) {
		if (kind === "track" || kind === "album") {
			var by = artists(it.artists);
			return it.name + (by ? " by " + by : "");
		}
		return it.name;
	}

	async function webSearch(query, kind) {
		var url = "https://api.spotify.com/v1/search?type=" + kind + "&limit=5&q=" + encodeURIComponent(query);
		var res = await Spicetify.CosmosAsync.get(url);
		var items = (res && res[kind + "s"] && res[kind + "s"].items) || [];
		items = items.filter(Boolean);
		if (!items.length) {
			return null;
		}
		return { uri: items[0].uri, label: label(kind, items[0]) };
	}

	async function gqlSearch(query, kind) {
		var G = Spicetify.GraphQL;
		if (!G || !G.Request || !G.Definitions || !G.Definitions.searchDesktop) {
			return null;
		}
		var res = await G.Request(G.Definitions.searchDesktop, {
			searchTerm: query, offset: 0, limit: 5, numberOfTopResults: 5,
			includeAudiobooks: false, includeArtistHasConcertsField: false,
			includePreReleases: false, includeLocalConcertsField: false,
		});
		var s = res && res.data && res.data.searchV2;
		if (!s) {
			return null;
		}
		var key = { track: "tracksV2", album: "albums", artist: "artists", playlist: "playlists" }[kind];
		var items = (s[key] && s[key].items) || [];
		for (var i = 0; i < items.length; i++) {
			var d = items[i].item ? items[i].item.data : items[i].data;
			if (d && d.uri) {
				var by = d.artists && d.artists.items ? d.artists.items.map(function (a) { return a.profile && a.profile.name; }) : [];
				by = by.filter(Boolean).slice(0, 2).join(" and ");
				var name = d.name || (d.profile && d.profile.name) || query;
				return { uri: d.uri, label: name + (by && kind !== "artist" ? " by " + by : "") };
			}
		}
		return null;
	}

	async function search(query, kind) {
		var hit = null;
		try {
			hit = await webSearch(query, kind);
		} catch (e) {
			hit = null;
		}
		if (!hit) {
			hit = await gqlSearch(query, kind);
		}
		if (!hit) {
			throw new Error("Spotify found nothing for " + query);
		}
		return hit;
	}

	function clean(s) {
		return String(s || "").toLowerCase().replace(/[^a-z0-9 ]/g, "").replace(/\s+/g, " ").trim();
	}

	async function myPlaylist(query) {
		var api = Spicetify.Platform.RootlistAPI;
		if (!api || !api.getContents) {
			return null;
		}
		var want = clean(query);
		var found = null;
		function walk(items) {
			(items || []).forEach(function (it) {
				if (found || !it) {
					return;
				}
				if (it.type === "folder") {
					return walk(it.items);
				}
				var name = clean(it.name);
				if (name === want || (!found && name.indexOf(want) >= 0)) {
					found = { uri: it.uri, label: it.name };
				}
			});
		}
		walk(((await api.getContents()) || {}).items);
		return found;
	}

	function isLiked(query) {
		return /^(my )?(liked|favou?rite|saved) (songs|tracks|music)$|^my likes$/.test(clean(query));
	}

	// ---------- the commands ----------
	var COMMANDS = {
		play: async function (a) {
			var query = String(a.query || "").slice(0, 120);
			var kind = ["track", "album", "artist", "playlist"].indexOf(a.kind) >= 0 ? a.kind : "track";
			if (isLiked(query)) {
				var user = Spicetify.Platform.username || (Spicetify.User && (await Spicetify.User.getUsername()));
				await Spicetify.Player.playUri(user ? "spotify:user:" + user + ":collection" : "spotify:collection:tracks");
				return { label: "your liked songs" };
			}
			var hit = kind === "playlist" ? await myPlaylist(query) : null;
			hit = hit || (await search(query, kind));
			await Spicetify.Player.playUri(hit.uri);
			return { label: hit.label, uri: hit.uri };
		},
		now_playing: async function () {
			var d = Spicetify.Player.data;
			var it = d && (d.item || d.track);
			if (!it) {
				return { playing: false };
			}
			var meta = it.metadata || {};
			var by = it.artists ? artists(it.artists) : meta.artist_name || "";
			return {
				playing: !!Spicetify.Player.isPlaying(),
				title: it.name || meta.title || "",
				artist: by,
				album: (it.album && it.album.name) || meta.album_title || "",
				liked: !!Spicetify.Player.getHeart(),
			};
		},
		like: async function (a) {
			var on = a.on !== false;
			Spicetify.Player.setHeart(on);
			var d = Spicetify.Player.data;
			var it = d && (d.item || d.track);
			return { title: (it && (it.name || (it.metadata || {}).title)) || "", on: on };
		},
		queue: async function (a) {
			var hit = await search(String(a.query || "").slice(0, 120), "track");
			var item = [{ uri: hit.uri }];
			if (typeof Spicetify.addToQueue === "function") {
				await Spicetify.addToQueue(item);
			} else {
				var api = Spicetify.Platform.PlayerAPI;
				await api.addToQueue.call(api, item);
			}
			return { label: hit.label };
		},
		shuffle: async function (a) {
			var on = a.on === undefined ? !Spicetify.Player.getShuffle() : !!a.on;
			Spicetify.Player.setShuffle(on);
			return { on: on };
		},
	};

	connect();
})();
