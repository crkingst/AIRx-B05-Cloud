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
        source = next((s for s in item.get("sources", []) if source_allowed(s.get("provider",""), s.get("file",""), "file")), None)
        if not source:
            continue
        seen.add(key)
        result.append({"key": key, "title": str(item["title"]), "path": source["file"]})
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


def next_untried_position(position, keys, attempted):
    """Find the next favorite channel not yet rejected by a playback error."""
    if not isinstance(keys, (list, tuple)) or not keys or not isinstance(position, int) or not 0 <= position < len(keys):
        return None
    tried = set(attempted or [])
    for offset in range(1, len(keys) + 1):
        candidate = (position + offset) % len(keys)
        if keys[candidate] not in tried:
            return candidate
    return None
