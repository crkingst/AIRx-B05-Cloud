"""Shared Live TV browsing filters. No extra streams or invented local stations."""
import re
import math
from smartlibrary import group_id, normalized

NETWORKS = ("ABC", "AMC", "BBC", "BET", "CBC", "CBS", "C-SPAN", "CNBC",
            "CNN", "CTV", "CW", "Discovery", "Disney", "ESPN", "FOX",
            "FX", "Global", "Hallmark", "HBO", "HGTV", "History",
            "ION", "MSNBC", "NBC", "Nickelodeon", "PBS", "Showtime",
            "Sportsnet", "Telemundo", "TLC", "TSN", "Univision", "USA Network")
ALIASES = {"ABC": ("abc",), "CBS": ("cbs",), "FOX": ("fox",), "NBC": ("nbc",),
           "PBS": ("pbs",), "CW": ("the cw", "cw"), "ESPN": ("espn", "espn2", "espnu"),
           "CNN": ("cnn", "cnn international"), "Disney": ("disney",),
           "Discovery": ("discovery channel", "discovery"), "History": ("history channel",),
           "Global": ("global tv", "global television"), "ION": ("ion television", "ion tv"),
           "USA Network": ("usa network",), "CBC": ("cbc", "cbc news"),
           "CTV": ("ctv",), "AMC": ("amc",), "BBC": ("bbc",)}

def words(value):
    return " ".join(re.findall(r"[^\W_]+", str(value or "").casefold()))

def has_phrase(value, phrase):
    return bool(words(phrase)) and (" " + words(phrase) + " ") in (" " + words(value) + " ")

def network_for(item):
    sources = item.get("sources", [])
    explicit = [source.get("network", "") for source in sources]
    labels = [item.get("title", "")] + [source.get(k, "") for source in sources for k in ("tvg_name", "title", "tvg_id")]
    for values in (explicit, labels):
        for value in values:
            for network in sorted(NETWORKS, key=lambda n: -len(n)):
                if any(has_phrase(value, alias) for alias in ALIASES.get(network, (network,))):
                    return network
    return "Other / Unidentified"

def values_for(item, key):
    if key == "network":
        return [network_for(item)]
    return sorted({str(s.get(key) or "").strip() for s in item.get("sources", []) if str(s.get(key) or "").strip()}, key=str.casefold)

def sorted_channels(items):
    return sorted(items, key=lambda i: (normalized(i.get("title")), group_id(i)))

def filter_choices(items, key):
    return sorted({value for item in items for value in values_for(item, key)}, key=str.casefold)

def filter_channels(items, key, target):
    return sorted_channels([item for item in items if any(normalized(v) == normalized(target) for v in values_for(item, key))])

def coordinates(source):
    try:
        lat, lon = float(source.get("latitude")), float(source.get("longitude"))
        if math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    except (ValueError, TypeError):
        pass
    return None

def distance_miles(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 3958.8 * 2 * math.asin(min(1.0, math.sqrt(h)))

def local_channels(items, location):
    """Use explicit source location metadata, city/market names or configured station IDs."""
    places = [str(p).strip() for p in location.get("places", []) if str(p).strip()]
    zip_code = str(location.get("zip") or "").strip()
    center = coordinates(location)
    radius = max(5, min(250, int(location.get("radius", 100))))
    found = []
    for item in items:
        for source in item.get("sources", []):
            point = coordinates(source)
            postal = str(source.get("zip") or "").strip()
            fields = [source.get(k, "") for k in ("city", "market", "region", "tvg_name", "title", "tvg_id")]
            fields.append(item.get("title", ""))
            if ((zip_code and postal and postal.split("-")[0] == zip_code) or
                (center and point and distance_miles(center, point) <= radius) or
                any(has_phrase(field, place) for field in fields for place in places)):
                found.append(item)
                break
    return sorted_channels(found)
