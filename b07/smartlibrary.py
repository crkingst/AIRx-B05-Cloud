"""AIRx categorized catalog with safe provider routing and direct media URL support."""
import hashlib
import json
import math
import re
import unicodedata
from urllib.parse import urlsplit

CATEGORIES = ("Movies", "TV Series", "Live TV", "Sports", "Documentaries",
              "Classic & Retro", "Kids & Family", "Music & Concerts", "Other")

def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())

def number(value, default=0):
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (ValueError, TypeError, OverflowError):
        return default

def source_allowed(provider, path, kind="file"):
    """Allow same-provider plugin routes, plus direct HTTP(S) playable files only."""
    if not isinstance(path, str) or not path or len(path) > 8192 or any(ord(c) < 32 for c in path):
        return False
    try:
        url = urlsplit(path)
        if url.username or url.password:
            return False
        if url.scheme == "plugin":
            return bool(re.fullmatch(r"[A-Za-z0-9_.-]+", provider or "")) and url.netloc == provider
        if kind == "file" and url.scheme in ("https", "http"):
            return bool(url.hostname) and not url.fragment.startswith("javascript:")
        return False
    except (ValueError, AttributeError):
        return False

def category_for(row):
    kind = normalized(row.get("type") or row.get("mediatype"))
    genre = normalized(row.get("genre"))
    section = normalized(row.get("section"))
    title = normalized(row.get("title") or row.get("label"))
    combined = section + " " + genre + " " + title
    if row.get("media_class") == "live_tv" or row.get("is_live") or kind == "live_tv":
        return "Live TV"
    if kind in ("audio", "podcast", "audiobook"):
        return "Other"
    if kind in ("episode", "tvshow", "season") or row.get("tvshowtitle") or row.get("showtitle"):
        return "TV Series"
    if any(x in section for x in ("tv series", "tv shows", "television series", "series", "shows")):
        return "TV Series"
    if any(x in combined for x in ("documentary", "documentaries", "nature", "history")):
        return "Documentaries"
    if any(x in combined for x in ("sports", "sport", "football", "soccer", "basketball", "baseball", "hockey", "racing")):
        return "Sports"
    if any(x in combined for x in ("children", "kids", "family", "animation", "cartoon")):
        return "Kids & Family"
    if any(x in combined for x in ("music", "concert", "music video")):
        return "Music & Concerts"
    if any(x in combined for x in ("classic", "retro", "film-noir", "silent")):
        return "Classic & Retro"
    if any(x in combined for x in ("live tv", "live television", "live channel", "iptv", "channels")):
        return "Live TV"
    if kind == "movie" or any(x in combined for x in ("movie", "movies", "film", "cinema")):
        return "Movies"
    return "Other"

def item_key(row):
    title = normalized(row.get("title") or row.get("label"))
    kind = normalized(row.get("type") or row.get("mediatype"))
    category = category_for(row)
    ids = row.get("uniqueid") or {}
    if not isinstance(ids, dict):
        ids = {}
    imdb = normalized(ids.get("imdb") or row.get("imdbnumber"))
    tmdb = normalized(ids.get("tmdb"))
    year = int(number(row.get("year")))
    if category == "Live TV":
        channel_id = normalized(row.get("tvg_id") or row.get("tvg-id"))
        if channel_id:
            return ("live-tv", "id", channel_id)
        country = normalized(row.get("country"))
        return ("live-tv", "title-country", title, country) if country else ("live-tv", "title", title)
    if kind == "movie" or category == "Movies":
        if imdb and re.fullmatch(r"tt[0-9]+", imdb):
            return ("movie", "imdb", imdb)
        if tmdb.isdigit():
            return ("movie", "tmdb", tmdb)
        if title and 1880 <= year <= 2200:
            return ("movie", "title-year", title, year)
    if kind == "episode":
        show = normalized(row.get("showtitle") or row.get("tvshowtitle"))
        season = int(number(row.get("season"), -1))
        episode = int(number(row.get("episode"), -1))
        if show and season >= 0 and episode >= 0:
            return ("episode", show, season, episode)
    return ("source", row["provider"], row["file"])

def merge(listings, enabled):
    groups = {}
    for provider, rows in listings.items():
        if provider not in enabled or not isinstance(rows, list):
            continue
        for row in rows[:5000]:
            if not isinstance(row, dict) or row.get("filetype") != "file":
                continue
            row_kind = normalized(row.get("type") or row.get("mediatype"))
            if row_kind in ("audio", "podcast", "audiobook") or row.get("media_class") == "audio":
                continue
            path = row.get("file")
            title = str(row.get("title") or row.get("label") or "").strip()
            if not title or not source_allowed(provider, path, "file"):
                continue
            row = dict(row, provider=provider, title=title)
            key = item_key(row)
            group = groups.setdefault(key, {"key": key, "title": title,
                "type": row.get("type", "unknown"), "year": row.get("year"),
                "category": category_for(row), "sources": []})
            if not any(s["provider"] == provider and s["file"] == path for s in group["sources"]):
                group["sources"].append(row)
    return sorted(groups.values(), key=lambda x: (normalized(x["title"]), str(x["key"])))

def rank(sources, observations=None, max_height=2160):
    observations = observations or {}
    def score(s):
        obs = observations.get((s["provider"], s["file"]), {})
        successes = max(0, number(obs.get("successes")))
        failures = max(0, number(obs.get("failures")))
        latency = number(obs.get("startup_ms"), -1)
        height = max(0, number(obs.get("height")))
        if height > max_height:
            height = 0
        reliability = (successes + 2) / (successes + failures + 4)
        return (-reliability, latency if latency >= 0 else math.inf,
                -height, normalized(s["provider"]), s["file"])
    return sorted(sources, key=score)

def search(groups, query):
    terms = normalized(query).split()
    return [g for g in groups if all(t in normalized(
        g["title"] + " " + g.get("category", "") + " " +
        " ".join(str(s.get(k, "")) for s in g.get("sources", []) for k in ("section", "genre", "country", "tvg_id", "showtitle", "tvshowtitle"))) for t in terms)]

def group_id(group):
    return hashlib.sha256(json.dumps(group["key"], ensure_ascii=False).encode("utf-8")).hexdigest()
