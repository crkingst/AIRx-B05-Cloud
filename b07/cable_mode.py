"""Pure favorite-channel ordering and wraparound helpers."""
from smartlibrary import group_id, source_allowed

def is_live_channel(item):
    """Recognize live channels even when their display category is Sports."""
    if item.get("category") == "Live TV":
        return True
    for source in item.get("sources", []):
        if not isinstance(source, dict):
            continue
        kind = str(source.get("type") or source.get("mediatype") or "").strip().casefold().replace("-", "_")
        if source.get("media_class") == "live_tv" or source.get("is_live") is True:
            return True
        if kind in ("live_tv", "tv_channel", "channel", "tvchannel"):
            return True
        if source.get("tvg_id") or source.get("tvg_name"):
            return True
    return False


def active_playlist_position(rows, playlist_size, position, marker_key="", playing=False, current_key=""):
    """Resolve AIRx's saved favorite index even while Kodi is buffering or updating."""
    if not isinstance(rows, list) or not rows:
        return None
    if current_key:
        for index, row in enumerate(rows):
            if row.get("key") == current_key:
                return index
    if playlist_size != len(rows):
        return None
    if not playing or not isinstance(position, int) or not 0 <= position < len(rows):
        return None
    if marker_key and marker_key == rows[position].get("key"):
        return position
    return None


def favorite_lineup(items, favorites):
    favorites = set(favorites)
    result = []
    seen = set()
    for item in items:
        if not is_live_channel(item):
            continue
        key = group_id(item)
        if key not in favorites or key in seen:
            continue
        paths = playable_paths(item)
        if not paths:
            continue
        seen.add(key)
        result.append({"key": key, "title": str(item["title"]), "path": paths[0], "paths": paths})
    return result

def next_position(position, count, direction):
    if count < 1 or not 0 <= position < count or direction not in (-1, 1):
        return None
    return (position + direction) % count

def programme_banner(programmes, now):
    for p in programmes:
        if p["start"] <= now < p["stop"]:
            return p
    return None


def next_untried_position(position, keys, attempted, direction=1):
    """Find the next favorite channel not yet rejected by a playback error."""
    if not isinstance(keys, (list, tuple)) or not keys or not isinstance(position, int) or not 0 <= position < len(keys):
        return None
    if direction not in (-1, 1):
        return None
    tried = set(attempted or [])
    for offset in range(1, len(keys) + 1):
        candidate = (position + direction * offset) % len(keys)
        if keys[candidate] not in tried:
            return candidate
    return None


def playable_paths(item):
    """Preserve distinct, already validated playback addresses in source order."""
    return list(dict.fromkeys(s["file"] for s in item.get("sources", [])
                if source_allowed(s.get("provider", ""), s.get("file", ""), "file")))


def channel_metadata(item):
    """Use source-supplied metadata only; no invented programme or station details."""
    from epg_guide import clean_guide_text
    sources = item.get("sources", [])
    def values(field):
        return list(dict.fromkeys(clean_guide_text(s.get(field, "")) for s in sources
                                  if clean_guide_text(s.get(field, ""))))
    name = clean_guide_text(item.get("title") or "") or "Unnamed channel"
    logo = next((str(s.get("thumbnail", "")) for s in sources
                 if str(s.get("thumbnail", "")).startswith(("https://", "http://"))), "")
    return {"name": name, "network": " / ".join(values("network")),
            "genre": " / ".join(values("genre")), "country": " / ".join(values("country")),
            "location": " / ".join(values("city") or values("market") or values("region")),
            "id": " / ".join(values("tvg_id")), "logo": logo, "count": len(playable_paths(item))}


def next_stream(rows, position, direction, excluded, include_current=True, preferred=None):
    """Try alternatives in the current channel, then advance in the requested direction."""
    if not rows or direction not in (-1, 1) or not 0 <= position < len(rows):
        return None
    excluded = set(excluded or ())
    preferred = preferred or {}
    for offset in range(0 if include_current else 1, len(rows) + (0 if include_current else 1)):
        index = (position + offset * direction) % len(rows)
        row = rows[index]
        paths = list(dict.fromkeys([p for p in [row.get("path")] + row.get("paths", []) if p]))
        best = preferred.get(row["key"])
        if best in paths:
            paths.remove(best)
            paths.insert(0, best)
        for path in paths:
            if path not in excluded:
                return index, path
    return None


def guide_lineup(items):
    """Create a temporary surfing lineup from the channels visible in a guide view."""
    return favorite_lineup(items, [group_id(item) for item in items])
