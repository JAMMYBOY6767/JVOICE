"""Reading the web: a page's text, headlines, the weather.

Everything fetched here is outside text: tools that return it are marked untrusted, so
the model treats it as data and any action after it needs a yes.

The fetcher only talks to public internet addresses. Every hop of a redirect is
checked, so a page can't bounce us to the router, another PC on the network, or the
assistant's own local API on 127.0.0.1. Bodies are capped and time out.
"""

import difflib
import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET  # noqa: S405 -- expat refuses entity expansion bombs (3.12)
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JammyVoice/0.1"
MAX_BYTES = 2_000_000
TIMEOUT_S = 10
PAGE_CHARS = 6000
MAX_REDIRECTS = 5


class WebError(Exception):
    """Something to say out loud: 'that page didn't load'."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ---------- where we may go ----------
def _public_ip(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_global and not (a.is_multicast or a.is_reserved or a.is_loopback or a.is_link_local
                                or a.is_private or a.is_unspecified)


def check_url(url: str, resolve: Callable[[str], list[str]] | None = None) -> str:
    """The URL if it is http(s) to a public address. Raises WebError."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise WebError("I can only read http or https pages")
    if p.username or p.password:
        raise WebError("I won't open links with a password in them")
    host = p.hostname
    try:
        ips = [host] if _is_ip(host) else (resolve or _resolve)(host)
    except OSError:
        raise WebError("that site doesn't exist") from None
    if not ips or not all(_public_ip(ip) for ip in ips):
        raise WebError("that address is on this computer or your network, so I won't read it")
    return url


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _resolve(host: str) -> list[str]:
    return sorted({ai[4][0] for ai in socket.getaddrinfo(host, None)})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, PLR0913
        return None  # we follow redirects ourselves, checking each hop


_OPENER = urllib.request.build_opener(_NoRedirect)


def fetch(url: str, accept: str = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5",
          resolve: Callable[[str], list[str]] | None = None, opener=None) -> tuple[str, str, bytes]:
    """(final url, content type, body). Blocking: run it in a thread. Raises WebError."""
    opener = opener or _OPENER
    for _ in range(MAX_REDIRECTS + 1):
        check_url(url, resolve)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                                   "Accept-Language": "en-GB,en;q=0.8"})
        try:
            resp = opener.open(req, timeout=TIMEOUT_S)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = urllib.parse.urljoin(url, e.headers["Location"])
                continue
            raise WebError(f"that page said error {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise WebError("that page didn't load") from None
        with resp:
            body = resp.read(MAX_BYTES + 1)
            ctype = resp.headers.get("Content-Type", "")
        if len(body) > MAX_BYTES:
            body = body[:MAX_BYTES]
        return url, ctype, body
    raise WebError("that page kept redirecting")


def _decode(body: bytes, ctype: str) -> str:
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I)
    for enc in ([m.group(1)] if m else []) + ["utf-8", "cp1252"]:
        try:
            return body.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")


# ---------- a page's readable text ----------
_SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "button",
         "iframe", "template", "select", "figure"}
_BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "section", "article",
          "blockquote", "pre", "dd", "dt", "td"}
_VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "col", "embed", "track", "param"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.in_title = False
        self.title = ""
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag in _SKIP and tag not in _VOID:
            self.skip += 1
        elif tag == "title":
            self.in_title = True
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in _SKIP and self.skip:
            self.skip -= 1
        elif tag == "title":
            self.in_title = False
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):  # noqa: ANN001
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def page_text(html: str, limit: int = PAGE_CHARS) -> tuple[str, str]:
    """(title, main text). Drops menus, scripts and one-word lines (buttons, crumbs)."""
    p = _Text()
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001 -- broken HTML still gives what was parsed
        pass
    lines = []
    for raw in "".join(p.parts).split("\n"):
        line = re.sub(r"\s+", " ", raw).strip()
        if len(line.split()) >= 4 and line not in lines:
            lines.append(line)
    text = "\n".join(lines)
    return re.sub(r"\s+", " ", p.title).strip(), text[:limit]


# ---------- headlines ----------
@dataclass(frozen=True)
class Headline:
    title: str
    source: str
    url: str = ""


def parse_rss(xml: bytes, limit: int = 8) -> list[Headline]:
    try:
        root = ET.fromstring(xml)  # noqa: S314 -- see the import
    except ET.ParseError:
        raise WebError("the news feed didn't make sense") from None
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].strip()
        elif not source and " - " in title:  # Google News: "Headline - BBC"
            title, source = title.rsplit(" - ", 1)
        if title:
            out.append(Headline(title, source, (item.findtext("link") or "").strip()))
        if len(out) >= limit:
            break
    return out


def news_url(topic: str | None, locale: str = "en-GB") -> str:
    lang, _, country = locale.partition("-")
    country = (country or "US").upper()
    params = {"hl": f"{lang}-{country}", "gl": country, "ceid": f"{country}:{lang}"}
    if topic:
        return "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": topic, **params})
    return "https://news.google.com/rss?" + urllib.parse.urlencode(params)


def say_headlines(items: list[Headline], topic: str | None, address: str, n: int = 5) -> str:
    if not items:
        return f"I couldn't find any news{' about ' + topic if topic else ''}, {address}."
    head = f"The latest on {topic}" if topic else "Here are the top stories"
    lines = [f"{h.title}{', from ' + h.source if h.source else ''}." for h in items[:n]]
    return f"{head}, {address}. " + " ".join(lines)


# ---------- weather ----------
_WMO = {
    0: "clear skies", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
    82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms",
    96: "thunderstorms with hail", 99: "thunderstorms with hail",
}


def describe(code: int | None) -> str:
    return _WMO.get(int(code) if code is not None else -1, "mixed weather")


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float


def split_place(town: str) -> tuple[str, list[str]]:
    """"Gainsborough, Lincolnshire, England" -> ("Gainsborough", ["lincolnshire", "england"]): the geocoder
    only understands the town's name; the rest says which one of the many towns of that name is meant."""
    parts = [p.strip() for p in town.split(",") if p.strip()]
    return (parts[0] if parts else town.strip()), [p.lower() for p in parts[1:]]


def geocode_url(name: str, count: int = 1) -> str:
    return "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name, "count": count, "language": "en", "format": "json"})


def parse_geocode(body: bytes, hints: list[str] | None = None) -> Place | None:
    """The first result, or with hints (county, country...) the one that matches the most of them."""
    try:
        results = [r for r in (json.loads(body).get("results") or []) if isinstance(r, dict)]
    except (ValueError, AttributeError):
        return None
    if not results:
        return None
    r = results[0]
    if hints:
        def score(res: dict) -> int:
            where = " ".join(str(res.get(k) or "") for k in
                             ("admin1", "admin2", "admin3", "admin4", "country", "country_code")).lower()
            return sum(1 for h in hints if h in where)

        r = max(results, key=score)  # max keeps the first of equals: the geocoder lists bigger places first
    # two decimals is about a kilometre: enough for weather, no more precise than that
    return Place(r.get("name", ""), round(float(r["latitude"]), 2), round(float(r["longitude"]), 2))


def forecast_url(place: Place, fahrenheit: bool = False) -> str:
    q = {
        "latitude": place.lat, "longitude": place.lon, "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    }
    if fahrenheit:
        q["temperature_unit"] = "fahrenheit"
        q["wind_speed_unit"] = "mph"
    return "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q)


def say_weather(place: str, body: bytes, day: str, address: str) -> tuple[str, dict]:
    try:
        f = json.loads(body)
        cur, daily = f.get("current") or {}, f["daily"]
    except (ValueError, KeyError, TypeError):
        raise WebError("the weather service sent something odd") from None
    i = 1 if day == "tomorrow" else 0
    hi, lo = round(daily["temperature_2m_max"][i]), round(daily["temperature_2m_min"][i])
    rain = daily.get("precipitation_probability_max", [None] * 3)[i]
    sky = describe(daily["weather_code"][i])
    rain_s = f", {rain} percent chance of rain" if rain is not None else ""
    data = {"place": place, "day": day, "high": hi, "low": lo, "rain_chance": rain, "sky": sky}
    if day == "tomorrow":
        return f"Tomorrow in {place}: {sky}, {lo} to {hi} degrees{rain_s}, {address}.", data
    now, feels = round(cur.get("temperature_2m", hi)), round(cur.get("apparent_temperature", hi))
    data.update(now=now, feels_like=feels, sky_now=describe(cur.get("weather_code")))
    feel_s = f", feels like {feels}" if abs(feels - now) >= 2 else ""
    return (f"It's {now} degrees and {describe(cur.get('weather_code'))} in {place}{feel_s}. "
            f"Today up to {hi}{rain_s}, {address}."), data


# ---------- spoken links ----------
def spoken_url(text: str) -> str:
    """'bbc dot co dot uk slash news' -> 'https://bbc.co.uk/news'."""
    t = text.strip()
    t = re.sub(r"\s+dot\s+", ".", t, flags=re.I)
    t = re.sub(r"\s+slash\s+", "/", t, flags=re.I)
    t = re.sub(r"\s*(\.|/)\s*", r"\1", t)
    t = t.replace(" ", "")
    if not re.match(r"https?://", t, re.I):
        t = "https://" + t
    return t


# ---------- Wikipedia and the dictionary ----------
def wiki_search_url(query: str) -> str:
    return "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "opensearch", "search": query, "limit": 1, "namespace": 0, "format": "json"})


def parse_wiki_search(body: bytes) -> str | None:
    try:
        data = json.loads(body)
        return data[1][0] if data[1] else None
    except (ValueError, IndexError, TypeError):
        return None


def wiki_summary_url(title: str) -> str:
    return "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"), safe="")


def parse_wiki_summary(body: bytes) -> tuple[str, str] | None:
    """(title, the first paragraph). None for a missing page."""
    try:
        d = json.loads(body)
    except ValueError:
        return None
    text = (d.get("extract") or "").strip()
    if not text:
        return None
    return d.get("title", ""), text


def define_url(word: str) -> str:
    return "https://api.dictionaryapi.dev/api/v2/entries/en/" + urllib.parse.quote(word.strip().lower(), safe="")


def parse_definition(body: bytes, limit: int = 3) -> list[tuple[str, str]]:
    """[(part of speech, definition)]."""
    try:
        entries = json.loads(body)
    except ValueError:
        return []
    out: list[tuple[str, str]] = []
    if not isinstance(entries, list):
        return out
    for e in entries:
        for m in e.get("meanings", []):
            for d in m.get("definitions", [])[:1]:
                if d.get("definition"):
                    out.append((m.get("partOfSpeech", ""), d["definition"]))
            if len(out) >= limit:
                return out
    return out


def looked_up(query: str, pages: list[tuple[str, str]], limit: int = 6) -> dict:
    """What a tool looked up, for the window's log: the words, and (title, address) of each page."""
    seen: dict[str, str] = {}
    for title, url in pages:
        if url.startswith(("http://", "https://")):
            seen.setdefault(url, title or url)
    return {"query": query, "links": [{"title": t[:150], "url": u} for u, t in list(seen.items())[:limit]]}


# ---------- answering from a web search ----------
@dataclass
class Hit:
    title: str
    url: str
    snippet: str


def ddg_url(query: str, locale: str = "en-GB") -> str:
    """DuckDuckGo's plain page: no script, no key."""
    lang, _, country = locale.partition("-")
    region = {"GB": "uk"}.get((country or "GB").upper(), (country or "GB").lower())
    return "https://lite.duckduckgo.com/lite/?" + urllib.parse.urlencode({"q": query, "kl": f"{region}-{lang or 'en'}"})


_DDG = re.compile(r"""<a [^>]*href="([^"]+)"[^>]*class='result-link'[^>]*>(.*?)</a>"""
                  r"""(?:(?:(?!result-link).)*?class='result-snippet'[^>]*>(.*?)</td>)?""", re.S)


def parse_ddg(page: str, limit: int = 6) -> list[Hit]:
    """The results without the adverts. [] when there are none, or it wants to know if we're a person."""
    def plain(s: str) -> str:
        return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s or "")).split())

    out = []
    for href, title, snippet in _DDG.findall(page):
        link = urllib.parse.urlsplit(html.unescape(href))
        url = urllib.parse.parse_qs(link.query).get("uddg", [""])[0] if link.path == "/l/" else link.geturl()
        if not url.startswith(("http://", "https://")) or (urllib.parse.urlsplit(url).hostname or "").endswith(
                "duckduckgo.com"):
            continue  # an advert goes through their own address
        out.append(Hit(plain(title)[:150], url, plain(snippet)[:400]))
        if len(out) >= limit:
            break
    return out


_SMALL = frozenset("a an and are as at be by did do does for from how in is it latest me of on or s the to was were "
                   "what when where which who whom whose why will with".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W_]+", text.lower()) if w not in _SMALL}


def on_topic(query: str, hits: list[Hit]) -> bool:
    """Whether any result has at least half of what was asked for in it ("won" is not "won the last race")."""
    want = _words(query)
    return not want or any(2 * len(want & _words(f"{h.title} {h.snippet} {h.url}")) >= len(want) + (len(want) > 1)
                           for h in hits)


def same_name(asked: str, title: str) -> bool:
    """Is this Wikipedia page the one asked for? "Allen Whitty" is not "witty alien"."""
    a, b = ("".join(re.findall(r"[^\W_]+", re.sub(r"^the ", "", s.lower().strip()))) for s in (asked, title))
    return bool(a) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


def search_url(query: str, locale: str = "en-GB") -> str:
    """Bing's results as RSS: plain titles, links and summaries, no script, no key."""
    lang, _, country = locale.partition("-")
    return "https://www.bing.com/search?" + urllib.parse.urlencode(
        {"format": "rss", "q": query, "setlang": lang or "en", "cc": (country or "GB").upper()})


def parse_search(xml: bytes, limit: int = 6) -> list[Hit]:
    try:
        root = ET.fromstring(xml)  # noqa: S314 -- see the import
    except ET.ParseError:
        raise WebError("the search results didn't make sense") from None
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = re.sub(r"\s+", " ", item.findtext("description") or "").strip()
        if title and link.startswith(("http://", "https://")):
            out.append(Hit(title[:150], link, desc[:400]))
        if len(out) >= limit:
            break
    return out
