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
			if (res && res.error) {
				throw new Error("web api " + (res.error.status || "") + " " + (res.error.message || ""));
			}
			return null;
		}
		return { uri: items[0].uri, label: label(kind, items[0]) };
	}

	var GQL_VARS = {
		offset: 0, limit: 10, numberOfTopResults: 5, includeAudiobooks: false, includeArtistHasConcertsField: false,
		includePreReleases: false, includeLocalConcertsField: false, includeAuthors: false,
	};

	// Search answers change shape between Spotify versions: walk them for the first thing of the right kind.
	function gqlPick(root, kind, query) {
		var want = "spotify:" + kind + ":";
		var queue = [root];
		var seen = 0;
		var found = [];
		var uris = {};
		while (queue.length && seen < 5000 && found.length < 12) {
			var o = queue.shift();
			seen++;
			if (!o || typeof o !== "object") {
				continue;
			}
			if (typeof o.uri === "string" && o.uri.indexOf(want) === 0 && (o.name || o.profile)) {
				var by = o.artists && o.artists.items
					? o.artists.items.map(function (a) { return a.profile && a.profile.name; }) : [];
				by = by.filter(Boolean).slice(0, 2).join(" and ");
				var name = o.name || (o.profile && o.profile.name) || query;
				if (!uris[o.uri]) {
					uris[o.uri] = 1;
					found.push({ uri: o.uri, label: name + (by && kind !== "artist" ? " by " + by : "") });
				}
				continue;
			}
			for (var k in o) {
				if (Object.prototype.hasOwnProperty.call(o, k) && o[k] && typeof o[k] === "object") {
					queue.push(o[k]);
				}
			}
		}
		return best(found, query);
	}

	var ODD = ["live", "remix", "cover", "karaoke", "tribute", "acoustic", "demo", "sped", "slowed",
		"8d", "version", "nightcore", "reverb", "rendition"];

	// The closest match: most of the words asked for, fewest extra (a cover or remix adds words).
	function best(found, query) {
		var words = clean(query).split(" ").filter(function (w) { return w && w !== "by" && w !== "or"; });
		var top = null;
		var topScore = -1e9;
		found.forEach(function (f, i) {
			var have = clean(f.label.replace(/ by | and /g, " ")).split(" ");
			var hit = words.filter(function (w) { return have.indexOf(w) >= 0; }).length;
			var extra = have.filter(function (w) { return words.indexOf(w) < 0; }).length;
			var odd = have.filter(function (w) { return ODD.indexOf(w) >= 0 && words.indexOf(w) < 0; }).length;
			var score = 2 * hit - extra - 3 * odd - 0.1 * i;
			if (score > topScore) {
				top = f;
				topScore = score;
			}
		});
		return top;
	}

	async function gqlSearch(query, kind) {
		var G = Spicetify.GraphQL;
		if (!G || !G.Request || !G.Definitions) {
			throw new Error("no graphql");
		}
		var name = { track: "searchTracks", album: "searchAlbums", artist: "searchArtists",
			playlist: "searchPlaylists" }[kind];
		var defs = [G.Definitions[name], G.Definitions.searchDesktop, G.Definitions.searchModalResults,
			G.Definitions.searchSuggestions].filter(Boolean);
		if (!defs.length) {
			throw new Error("no search definitions");
		}
		var why = [];
		for (var i = 0; i < defs.length; i++) {
			var vars = Object.assign({ searchTerm: query, query: query }, GQL_VARS);
			var res = await G.Request(defs[i], vars);
			if (res && res.errors && res.errors.length) {
				why.push("graphql " + String(res.errors[0].message || "error").slice(0, 120));
			}
			var hit = res && res.data ? gqlPick(res.data, kind, query) : null;
			if (hit) {
				return hit;
			}
		}
		if (why.length) {
			throw new Error(why.join("; "));
		}
		return null;
	}

	// Each way of searching, in order. Errors are collected so "found nothing" is only said when true.
	async function find(query, kind) {
		var why = [];
		var ways = [gqlSearch, webSearch]; // the web API is often rate-limited (429) inside the app
		for (var i = 0; i < ways.length; i++) {
			try {
				var hit = await ways[i](query, kind);
				if (hit) {
					return { hit: hit, why: why };
				}
			} catch (e) {
				why.push(String((e && e.message) || e).slice(0, 160));
			}
		}
		return { hit: null, why: why };
	}

	async function search(query, kind) {
		var got = await find(query, kind);
		if (got.hit) {
			return got.hit;
		}
		if (got.why.length) {
			throw new Error("Spotify search failed: " + got.why.join(" | "));
		}
		throw new Error("Spotify found nothing for " + query);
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
		find: async function (a) {
			var kind = ["track", "album", "artist", "playlist"].indexOf(a.kind) >= 0 ? a.kind : "track";
			var got = await find(String(a.query || "").slice(0, 120), kind);
			return { label: got.hit ? got.hit.label : "", uri: got.hit ? got.hit.uri : "", why: got.why };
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
				image: meta.image_url || "",
				progress: (Spicetify.Player.getProgress() || 0) / 1000,
				duration: (Spicetify.Player.getDuration() || 0) / 1000,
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
