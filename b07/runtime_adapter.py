"""Kodi runtime discovery, media source listing and bounded add-on indexing."""
import json
import re
from urllib.parse import urlsplit, unquote
from smartlibrary import source_allowed

ADDON_ID = "plugin.video.airxelite"
MAX_PROVIDERS = 20
MAX_ROWS = 500
MAX_INDEX_ITEMS = 2400
MAX_INDEX_DIRS = 120
MAX_INDEX_DEPTH = 7
PROPERTIES = ["title", "year", "genre", "showtitle", "season", "episode",
              "uniqueid", "imdbnumber", "thumbnail"]

def rpc(execute, method, params):
    reply = json.loads(execute(json.dumps({"jsonrpc": "2.0", "id": 1,
                                           "method": method, "params": params})))
    if not isinstance(reply, dict) or "error" in reply or "result" not in reply:
        detail = reply.get("error", {}).get("message", "Kodi returned an invalid response") if isinstance(reply, dict) else "Kodi returned an invalid response"
        raise RuntimeError(str(detail))
    return reply["result"]

def addons(execute, addon_type="xbmc.python.pluginsource", content="video"):
    result = rpc(execute, "Addons.GetAddons", {
        "type": addon_type, "content": content, "enabled": "all",
        "installed": True,
        "properties": ["name", "version", "summary", "description", "enabled",
                       "installed", "broken", "path"],
        "limits": {"start": 0, "end": 500}
    })
    values = result.get("addons", [])
    return [a for a in values if isinstance(a, dict) and a.get("addonid") != ADDON_ID]

def providers(execute):
    out = {}
    for addon in addons(execute):
        ident = addon.get("addonid")
        if not isinstance(ident, str) or addon.get("enabled") is not True or addon.get("installed") is not True or addon.get("broken"):
            continue
        out[ident] = str(addon.get("name") or ident)
    return dict(sorted(out.items(), key=lambda x: x[1].casefold()))

def available_video_addons(execute):
    """List repository-indexed video add-ons that are not installed yet."""
    result = rpc(execute, "Addons.GetAddons", {
        "type": "xbmc.python.pluginsource", "content": "video", "enabled": "all",
        "installed": False,
        "properties": ["name", "version", "summary", "description", "enabled",
                       "installed", "broken", "path"],
        "limits": {"start": 0, "end": 500}
    })
    values = result.get("addons", [])
    return sorted([a for a in values if isinstance(a, dict)],
                  key=lambda a: str(a.get("name") or a.get("addonid") or "").casefold())

def repositories(execute):
    result = rpc(execute, "Addons.GetAddons", {
        "type": "xbmc.addon.repository", "content": "unknown", "enabled": "all",
        "installed": True,
        "properties": ["name", "version", "summary", "description", "enabled",
                       "installed", "broken", "path"],
        "limits": {"start": 0, "end": 300}
    })
    values = result.get("addons", [])
    return sorted([a for a in values if isinstance(a, dict)],
                  key=lambda a: str(a.get("name") or a.get("addonid") or "").casefold())

def media_sources(execute, media="video"):
    result = rpc(execute, "Files.GetSources", {"media": media})
    values = result.get("sources", result.get("shares", []))
    return [s for s in values if isinstance(s, dict)]

def set_enabled(execute, addon_id, enabled):
    if not isinstance(addon_id, str) or not addon_id or len(addon_id) > 200:
        raise ValueError("Invalid add-on ID")
    return rpc(execute, "Addons.SetAddonEnabled",
               {"addonid": addon_id, "enabled": bool(enabled)})

def listing(execute, provider, path):
    if not source_allowed(provider, path, "directory"):
        raise ValueError("Directory is outside the selected add-on")
    result = rpc(execute, "Files.GetDirectory", {
        "directory": path, "media": "video", "properties": PROPERTIES,
        "limits": {"start": 0, "end": MAX_ROWS}
    })
    rows = result.get("files", [])
    if not isinstance(rows, list):
        raise RuntimeError("Unexpected Kodi listing")
    valid = []
    for row in rows[:MAX_ROWS]:
        if not isinstance(row, dict):
            continue
        kind = row.get("filetype")
        target = row.get("file")
        if kind == "directory" and source_allowed(provider, target, "directory"):
            valid.append(row)
        elif kind == "file" and source_allowed(provider, target, "file"):
            valid.append(row)
    return valid

# Elementum uses a dedicated, nonrecursive adapter for its user-managed library.
ELEMENTUM = "plugin.video.elementum"
ELEMENTUM_ROOT = "plugin://" + ELEMENTUM + "/"
ELEMENTUM_CATEGORIES = {"Movies": "movies/", "TV Series": "shows/"}
ELEMENTUM_LIBRARY_PATHS = (("Movies", "movies/elementum_library"),
                           ("TV Series", "shows/elementum_library"))
GAIA = "plugin.video.gaia"
GAIA_ROOT = "plugin://" + GAIA + "/"
# Gaia's setup and provider menus may require input; never traverse them unattended.
MANUAL_ONLY_PROVIDERS = frozenset({GAIA})

def supports_background_index(provider):
    return str(provider).casefold() not in MANUAL_ONLY_PROVIDERS

def addon_status(execute, addon_id):
    """Look up an add-on by exact ID, independent of filtered video listings."""
    try:
        result = rpc(execute, "Addons.GetAddonDetails", {
            "addonid": addon_id,
            "properties": ["name", "version", "installed", "enabled", "broken"]
        })
        addon = result.get("addon")
    except Exception:
        return {"state": "unknown", "version": ""}
    if not isinstance(addon, dict) or addon.get("addonid") != addon_id:
        return {"state": "unknown", "version": ""}
    broken = addon.get("broken")
    if addon.get("installed") is False:
        state = "not installed"
    elif broken not in (False, None, "", "false", "False"):
        state = "broken"
    elif addon.get("enabled") is False:
        state = "disabled"
    elif addon.get("enabled") is True and addon.get("installed") is not False:
        state = "enabled"
    else:
        state = "unknown"
    return {"state": state, "version": str(addon.get("version") or ""),
            "reason": str(broken) if state == "broken" else ""}


def elementum_status(execute):
    return addon_status(execute, ELEMENTUM)


def manual_provider_shortcuts(enabled, category=None):
    """Build category links without invoking add-on code."""
    if ELEMENTUM not in enabled:
        return []
    if category in ELEMENTUM_CATEGORIES:
        return [("Elementum " + category, ELEMENTUM_ROOT + ELEMENTUM_CATEGORIES[category])]
    return [("Elementum", ELEMENTUM_ROOT)]

def elementum_series_folder(path):
    return isinstance(path, str) and bool(re.fullmatch(
        r"plugin://plugin\.video\.elementum/show/[0-9]+/seasons/?", path))

def index_elementum_library(execute, cancelled):
    """Read only the user's saved library; never traverse arbitrary routes."""
    indexed = []
    for category, endpoint in ELEMENTUM_LIBRARY_PATHS:
        if cancelled():
            return None
        for row in listing(execute, ELEMENTUM, ELEMENTUM_ROOT + endpoint):
            if cancelled():
                return None
            path = row.get("file", "")
            title = str(row.get("title") or row.get("label") or "").strip()
            if not title or not source_allowed(ELEMENTUM, path, "directory"):
                continue
            route = urlsplit(path)
            if category == "Movies":
                if row.get("filetype") != "file" or not re.fullmatch(
                    r"/movie/[0-9]+/(?:play|links)(?:/[^/?]*)?/?", route.path):
                    continue
                kind, browse = "movie", False
            else:
                if row.get("filetype") != "directory" or not elementum_series_folder(path):
                    continue
                kind, browse = "tvshow", True
            indexed.append(dict(row, provider=ELEMENTUM, section=category,
                                type=kind, title=title, filetype="file",
                                browse_only=browse))
    return indexed

def interactive_directory(row):
    """Avoid obvious interactive command menus during unattended traversal."""
    label = str(row.get("label") or row.get("title") or "")
    label = re.sub(r"\[/?(?:COLOR(?: [^\]]*)?|B|I|UPPERCASE|LOWERCASE)\]", "", label, flags=re.I)
    label = re.sub(r"[^a-z0-9]+", " ", label.casefold()).strip()
    if re.match(r"^(?:search|settings|preferences|sign in|sign out|login|log in|logout|log out|account|clear cache|add torrent|insert torrent|insert file|add file|enter url|insert url|add url|enter file|choose file|select file|browse file|open file|manual search|paste url)(?: |$)", label):
        return True
    path = urlsplit(str(row.get("file") or ""))
    route = unquote(path.path + "?" + path.query).casefold()
    return bool(re.search(r"(?:^|[/?&=])(?:settings|login|logout|search|addtorrent|add_torrent|insert|insert_file|insert_url|add_url|add_file|input|choose_file|select_file|clear_cache)(?:$|[/&?=])", route))

def index_provider(execute, provider, cancelled=lambda: False):
    """Bounded recursive scan. Keeps direct HTTP(S) stream targets and plugin routes."""
    if provider == ELEMENTUM:
        return index_elementum_library(execute, cancelled)
    if not supports_background_index(provider):
        return []
    root = "plugin://" + provider + "/"
    pending = [(root, 0, [])]
    visited = set()
    indexed = []
    directory_count = 0
    while pending and directory_count < MAX_INDEX_DIRS and len(indexed) < MAX_INDEX_ITEMS:
        if cancelled():
            return None
        path, depth, sections = pending.pop(0)
        if path in visited:
            continue
        visited.add(path)
        directory_count += 1
        try:
            rows = listing(execute, provider, path)
        except RuntimeError:
            if depth == 0:
                raise
            continue
        for row in rows:
            if cancelled():
                return None
            if interactive_directory(row):
                continue
            kind = row.get("filetype")
            if kind == "directory":
                if depth < MAX_INDEX_DEPTH and len(pending) + directory_count < MAX_INDEX_DIRS:
                    label = str(row.get("label") or row.get("title") or "More")
                    if label.casefold().strip() not in {"search", "settings", "sign in", "login", "account", "logout", "log out", "clear cache"}:
                        pending.append((row["file"], depth + 1, sections + [label]))
            elif kind == "file":
                item = dict(row)
                item["provider"] = provider
                item["section"] = " / ".join(sections)
                if not item.get("title"):
                    item["title"] = item.get("label") or item.get("file", "")
                indexed.append(item)
                if len(indexed) >= MAX_INDEX_ITEMS:
                    break
    return indexed
