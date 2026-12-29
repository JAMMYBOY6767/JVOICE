"""Well-known websites by name, so "open Netflix" works with no Netflix app installed.

The addresses are fixed here: nothing heard, read or saved can change where a name goes.
Things that are usually apps (Spotify, Discord) aren't listed: opening those looks for the app properly."""

SITES = {
    "netflix": ("Netflix", "https://www.netflix.com"), "youtube": ("YouTube", "https://www.youtube.com"),
    "youtube music": ("YouTube Music", "https://music.youtube.com"),
    "prime video": ("Prime Video", "https://www.primevideo.com"), "amazon prime": ("Prime Video", "https://www.primevideo.com"),
    "disney plus": ("Disney Plus", "https://www.disneyplus.com"), "disney": ("Disney Plus", "https://www.disneyplus.com"),
    "iplayer": ("iPlayer", "https://www.bbc.co.uk/iplayer"), "bbc iplayer": ("iPlayer", "https://www.bbc.co.uk/iplayer"),
    "itvx": ("ITVX", "https://www.itv.com"), "channel 4": ("Channel 4", "https://www.channel4.com"),
    "apple tv": ("Apple TV", "https://tv.apple.com"), "crunchyroll": ("Crunchyroll", "https://www.crunchyroll.com"),
    "twitch": ("Twitch", "https://www.twitch.tv"),
    "github": ("GitHub", "https://github.com"), "gmail": ("Gmail", "https://mail.google.com"),
    "google": ("Google", "https://www.google.com"), "google maps": ("Google Maps", "https://maps.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"), "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "wikipedia": ("Wikipedia", "https://en.wikipedia.org"), "amazon": ("Amazon", "https://www.amazon.co.uk"),
    "instagram": ("Instagram", "https://www.instagram.com"), "tiktok": ("TikTok", "https://www.tiktok.com"),
    "twitter": ("X", "https://x.com"),
}
_NAMES = {url: name for name, url in SITES.values()}


def site_url(spoken: str) -> str | None:
    """'netflix', 'the netflix website', 'netflix com' -> its address."""
    k = spoken.strip().lower().removeprefix("the ")
    for end in (" website", " site", " com"):
        k = k.removesuffix(end)
    return SITES[k][1] if k in SITES else None


def site_name(url: str) -> str | None:
    return _NAMES.get(url.rstrip("/"))
