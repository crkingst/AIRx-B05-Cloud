"""Pure favorite-channel ordering and wraparound helpers."""
from smartlibrary import group_id, source_allowed

def favorite_lineup(items, favorites):
    favorites = set(favorites)
    result = []
    seen = set()
    for item in items:
        if item.get("category") != "Live TV":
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
