"""Broad, read-only GitHub source discovery for AIRx.
Searches public repository metadata and inspects repository trees. Discovered
sources are reviewed by the user before import or installation.
"""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

API = "https://api.github.com"
USER_AGENT = "AIRx-World-Source-Hunter/0.7.8"
MAX_API_BYTES = 8 * 1024 * 1024
MAX_RAW_BYTES = 512 * 1024
MAX_REPOS = 18
MAX_RESULTS = 120
MAX_TREE_ENTRIES = 12000
BLOCK_TERMS = ("adult", "porn", "xxx", "warez", "torrent", "debrid", "crack")
SEARCH_PLAN = {
    "us_live_tv": (
        "US IPTV in:name,description,readme",
        "USA M3U in:name,description,readme",
        "United States live TV playlist in:name,description,readme",
        "US sports public M3U in:name,description,readme",
    ),
    "movies_series": (
        "plugin.video in:name,description,readme",
        "public domain movies in:name,description,readme",
        "Kodi video addon in:name,description,readme",
    ),
    "tv_guides": ("xmltv in:name,description,readme",),
    "kodi_addons": (
        "Kodi repository in:name,description,readme",
        "Kodi video addon in:name,description,readme",
    ),
}
SEED_SOURCES = [{
    "kind": "playlist",
    "title": "IPTV-org — United States public channel directory",
    "repo": "iptv-org/iptv",
    "path": "countries/us.m3u",
    "url": "https://iptv-org.github.io/iptv/countries/us.m3u",
    "region": "US playlist",
    "stars": 0,
    "description": "Community-maintained public channel directory. Stream availability and rights vary by broadcaster; check source terms.",
    "source": "known-public-directory",
}]

def queries_for(categories):
    if isinstance(categories, str):
        categories = [categories]
    if not categories or "all" in categories:
        categories = list(SEARCH_PLAN)
    out = []
    for category in categories:
        if category not in SEARCH_PLAN:
            raise ValueError("Unknown discovery category: " + str(category))
        for query in SEARCH_PLAN[category]:
            if query not in out:
                out.append(query)
    return out

def _json_request(url):
    req = Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urlopen(req, timeout=22) as response:
            final = urlsplit(response.geturl())
            if final.scheme != "https" or final.hostname != "api.github.com":
                raise RuntimeError("GitHub API redirected to an unexpected host.")
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_API_BYTES:
                raise RuntimeError("GitHub API response exceeded the size limit.")
            raw = response.read(MAX_API_BYTES + 1)
            if len(raw) > MAX_API_BYTES:
                raise RuntimeError("GitHub API response exceeded the size limit.")
            return json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        if exc.code in (403, 429):
            raise RuntimeError("GitHub public search/API rate limit reached. Try again later.") from exc
        raise RuntimeError("GitHub returned HTTP " + str(exc.code) + ".") from exc
    except (URLError, OSError, ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError("GitHub request failed: " + str(exc)[:160]) from exc

def _raw_request(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "raw.githubusercontent.com":
        raise RuntimeError("Only raw.githubusercontent.com files are inspected automatically.")
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    try:
        with urlopen(req, timeout=16) as response:
            final = urlsplit(response.geturl())
            if final.scheme != "https" or final.hostname != "raw.githubusercontent.com":
                raise RuntimeError("Raw GitHub file redirected to an unexpected host.")
            return response.read(MAX_RAW_BYTES + 1)[:MAX_RAW_BYTES]
    except (HTTPError, URLError, OSError):
        return b""

def _blocked(repo):
    value = (str(repo.get("full_name") or "") + " " +
             str(repo.get("description") or "")).casefold()
    return any(term in value for term in BLOCK_TERMS)

def _raw_url(full_name, branch, path):
    return ("https://raw.githubusercontent.com/" + full_name + "/" +
            quote(str(branch), safe="/") + "/" + quote(str(path), safe="/"))

def classify_path(path):
    low = str(path or "").casefold()
    base = low.rsplit("/", 1)[-1]
    parent = low.rsplit("/", 1)[0] if "/" in low else ""
    folder = parent.rsplit("/", 1)[-1] if parent else ""
    if base == "addon.xml" and (folder.startswith("repository.") or folder.startswith("plugin.video.")):
        return "addon_manifest"
    if base == "addon.xml":
        return "addon_manifest"
    if base in ("readme.md", "readme.txt", "readme"):
        return "readme"
    if low.endswith((".m3u", ".m3u8")):
        return "playlist"
    if low.endswith(".xml.gz") and any(x in low for x in ("xmltv", "epg", "guide")):
        return "guide"
    if low.endswith(".xml") and any(x in low for x in ("xmltv", "epg", "guide", "tvg")):
        return "guide"
    if low.endswith(".zip") and any(x in low for x in ("repository", "plugin.video", "kodi", "addon")):
        return "zip"
    return ""

def _url_kind(url):
    path = urlsplit(url).path.casefold()
    if path.endswith((".m3u", ".m3u8")):
        return "playlist"
    if path.endswith(".xml.gz") or (path.endswith(".xml") and any(x in path for x in ("xmltv", "epg", "guide", "tvg"))):
        return "guide"
    if path.endswith(".zip"):
        return "zip"
    return ""

def _safe_external_url(url):
    try:
        p = urlsplit(url)
        return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password
    except ValueError:
        return False

def extract_readme_links(raw):
    text = raw.decode("utf-8", "replace")
    found = []
    for match in re.findall(r"https://[^\s<>\"']+", text, flags=re.I):
        url = match.rstrip(".,;:!?)\\]}'\"")
        if _safe_external_url(url) and _url_kind(url) and url not in found:
            found.append(url)
        if len(found) >= 25:
            break
    return found

def region_hint(repo_name, description, path):
    text = (str(repo_name) + " " + str(description) + " " + str(path)).casefold()
    if any(x in text for x in ("united-states", "united_states", "usa", "us.m3u", "country-us", "/us/", " us ")):
        return "US candidate"
    return "Country not verified"

def is_us_channel(row):
    value = str(row.get("country") or row.get("tvg_country") or row.get("tvg-country") or "").strip()
    if not value:
        ident = str(row.get("tvg_id") or row.get("tvg-id") or "").casefold()
        group = str(row.get("genre") or "").strip().casefold()
        return ident.endswith(".us") or bool(re.match(r"^(?:us|usa|united states)(?:\b|[|:])", group))
    tokens = [x.strip().casefold() for x in re.split(r"[,;|/]", value) if x.strip()]
    return any(x in ("us", "usa", "united states", "united states of america", "us - united states") for x in tokens)

def has_country_metadata(row):
    return bool(str(row.get("country") or row.get("tvg_country") or row.get("tvg-country") or "").strip())

def row_is_live(row):
    kind = str(row.get("type") or row.get("mediatype") or "").casefold()
    media = str(row.get("media_class") or "").casefold()
    section = str(row.get("section") or "").casefold()
    return bool(row.get("is_live") or media == "live_tv" or kind == "live_tv" or section in ("live tv", "live television"))

def filter_us_rows(rows, include_untagged=False):
    result = []
    for row in rows:
        if not isinstance(row, dict) or not row_is_live(row):
            result.append(row)
        elif is_us_channel(row) or (include_untagged and not has_country_metadata(row)):
            result.append(row)
    return result

def playlist_counts(rows):
    live = [r for r in rows if isinstance(r, dict) and row_is_live(r)]
    vod = [r for r in rows if isinstance(r, dict) and not row_is_live(r)]
    return {
        "total": len(rows),
        "live": len(live),
        "us": sum(1 for r in live if is_us_channel(r)),
        "untagged": sum(1 for r in live if not has_country_metadata(r)),
        "other_country": sum(1 for r in live if has_country_metadata(r) and not is_us_channel(r)),
        "movies_series": len(vod),
    }

def _candidate(kind, repo, path, url, description="", stars=0, branch="", addon_id=""):
    return {
        "kind": kind, "title": str(path or url).rsplit("/", 1)[-1][:100],
        "repo": repo, "path": path, "url": url,
        "description": str(description or "")[:220],
        "stars": int(stars or 0), "branch": branch, "addon_id": addon_id,
        "region": region_hint(repo, description, path),
    }

def scan_github_sources(categories="all", page=1, max_repos=MAX_REPOS, max_results=MAX_RESULTS, progress=None, cancelled=lambda: False):
    """Search several GitHub repo indexes, then inspect candidate repository trees."""
    queries = queries_for(categories)
    page = max(1, min(int(page or 1), 10))
    repos = {}
    errors = []
    for index, query in enumerate(queries):
        if cancelled():
            break
        params = urlencode({"q": query, "sort": "updated", "order": "desc",
                            "per_page": 30, "page": page})
        try:
            payload = _json_request(API + "/search/repositories?" + params)
            for item in payload.get("items", []):
                if not isinstance(item, dict) or item.get("archived") or item.get("disabled") or _blocked(item):
                    continue
                full_name = str(item.get("full_name") or "")
                if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
                    continue
                entry = repos.setdefault(full_name, {
                    "full_name": full_name, "branch": str(item.get("default_branch") or "main"),
                    "description": str(item.get("description") or "")[:220],
                    "stars": int(item.get("stargazers_count") or 0),
                    "updated_at": str(item.get("updated_at") or ""),
                    "html_url": str(item.get("html_url") or ""), "hits": 0,
                })
                entry["hits"] += 1
        except RuntimeError as exc:
            errors.append(str(exc))
            if "rate limit" in str(exc).casefold():
                break
        if progress:
            progress(int((index + 1) * 25 / max(1, len(queries))), "Searching GitHub: " + query[:55])
    ordered = sorted(repos.values(), key=lambda r: (r["hits"], r["stars"]), reverse=True)
    selected = ordered[:max(1, min(int(max_repos), 30))]
    results = list(SEED_SOURCES) if "us_live_tv" in categories or categories == "all" else []
    scanned = 0
    for index, repo in enumerate(selected):
        if cancelled():
            break
        full_name, branch = repo["full_name"], repo["branch"]
        try:
            payload = _json_request(API + "/repos/" + full_name + "/git/trees/" + quote(branch, safe="/") + "?recursive=1")
        except RuntimeError as exc:
            errors.append(full_name + ": " + str(exc)[:120])
            continue
        tree = payload.get("tree", [])
        if payload.get("truncated"):
            errors.append(full_name + ": GitHub truncated this large repository tree; partial scan only.")
        if not isinstance(tree, list):
            continue
        scanned += 1
        readmes = []
        for entry in tree[:MAX_TREE_ENTRIES]:
            if not isinstance(entry, dict) or entry.get("type") != "blob":
                continue
            path = str(entry.get("path") or "")
            kind = classify_path(path)
            if not kind:
                continue
            if kind == "readme":
                readmes.append(path)
                continue
            addon_id = ""
            if kind == "addon_manifest":
                parent = path.rsplit("/", 1)[0] if "/" in path else ""
                addon_id = parent.rsplit("/", 1)[-1] if parent else ""
                if addon_id and not addon_id.startswith(("repository.", "plugin.video.")):
                    continue
            url = _raw_url(full_name, branch, path)
            results.append(_candidate(kind, full_name, path, url,
                                      repo["description"], repo["stars"], branch, addon_id))
            if len(results) >= max_results:
                break
        if readmes and len(results) < max_results:
            raw = _raw_request(_raw_url(full_name, branch, readmes[0]))
            for url in extract_readme_links(raw):
                kind = _url_kind(url)
                results.append(_candidate(kind, full_name, readmes[0], url,
                                          repo["description"], repo["stars"], branch))
                if len(results) >= max_results:
                    break
        if progress:
            progress(25 + int((index + 1) * 75 / max(1, len(selected))),
                     "Inspecting GitHub repository " + full_name[:65])
        if len(results) >= max_results:
            break
    unique = []
    seen = set()
    for item in results:
        key = item.get("url") or (item.get("repo"), item.get("path"), item.get("addon_id"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= max_results:
            break
    return {
        "items": unique, "queries": queries,
        "repositories_found": len(repos), "repositories_inspected": scanned,
        "page": page, "errors": errors[:12],
    }


def is_us_sports(item):
    """US sports channel or sports video with US metadata; not a rights check."""
    sport = re.compile(r"\b(?:sports?|espn(?:\d|u)?|fs[12]|fox sports|nfl|nba|wnba|mlb|nhl|mls|ncaa|nascar|pga|ufc|golf|tennis|basketball|baseball|football|hockey|soccer|racing|boxing|wrestling|lacrosse|softball|volleyball|motorsports|mma|college sports|big ten|sec network|acc network|bein sports)\b", re.I)
    for source in item.get("sources", []):
        if not is_us_channel(source):
            continue
        fields = " ".join(str(source.get(k) or "") for k in ("genre","section","network","title","tvg_name","tvg_id"))
        if item.get("category") == "Sports" or sport.search(fields.replace("_"," ").replace("-"," ")):
            return True
    return False
