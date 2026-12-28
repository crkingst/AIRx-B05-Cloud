"""Small, bounded XMLTV reader for AIRx's source-aware Live TV guide."""
from bisect import bisect_left
from functools import lru_cache
import gzip
import io
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from internet_discovery import DiscoveryError, read_url, validate_url

MAX_EPG_BYTES = 32 * 1024 * 1024
MAX_PROGRAMMES = 100000
MAX_PROGRAMMES_PER_CHANNEL = 1000
PAST_SECONDS = 3 * 60 * 60
FUTURE_SECONDS = 7 * 24 * 60 * 60
MAX_GUIDE_AGE = 48 * 60 * 60


def normalized(value):
    return " ".join(str(value or "").casefold().split())


def _local_tag(tag):
    return str(tag).rsplit("}", 1)[-1].casefold()


def clean_guide_text(value):
    text = re.sub(r"\[/?(?:COLOR|B|I|UPPERCASE|LOWERCASE)(?: [^\]]*)?\]", "", str(value or ""), flags=re.I)
    return " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())

def _child_text(element, name):
    for child in element:
        if _local_tag(child.tag) == name:
            return clean_guide_text("".join(child.itertext()))[:500]
    return ""


def parse_xmltv_time(value):
    """Convert XMLTV timestamps with optional UTC offsets to Unix seconds."""
    match = re.fullmatch(r"(\d{8}|\d{10}|\d{12}|\d{14})(?:\s*(Z|[+-]\d{4}))?", str(value or "").strip())
    if not match:
        return None
    digits, zone = match.groups()
    formats = {8: "%Y%m%d", 10: "%Y%m%d%H", 12: "%Y%m%d%H%M", 14: "%Y%m%d%H%M%S"}
    try:
        parsed = datetime.strptime(digits, formats[len(digits)])
        if zone == "Z":
            parsed = parsed.replace(tzinfo=timezone.utc)
        elif zone:
            sign = 1 if zone[0] == "+" else -1
            hours, minutes = int(zone[1:3]), int(zone[3:5])
            if hours > 23 or minutes > 59:
                return None
            parsed = parsed.replace(tzinfo=timezone(sign * timedelta(hours=hours, minutes=minutes)))
        else:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except (ValueError, OverflowError, OSError):
        return None


def parse_xmltv(raw, now=None):
    """Read only near-term programmes and clear XML nodes as they are processed."""
    if not isinstance(raw, bytes):
        raw = str(raw).encode("utf-8")
    if raw[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(MAX_EPG_BYTES + 1)
        except OSError as exc:
            raise DiscoveryError("The compressed TV guide could not be read.") from exc
    if len(raw) > MAX_EPG_BYTES:
        raise DiscoveryError("The TV guide exceeds AIRx's safe download limit.")
    now = int(time.time() if now is None else now)
    lower, upper = now - PAST_SECONDS, now + FUTURE_SECONDS
    channels, name_index, programmes = {}, {}, {}
    count = 0
    try:
        for _, element in ET.iterparse(io.BytesIO(raw), events=("end",)):
            tag = _local_tag(element.tag)
            if tag == "channel":
                ident = normalized(element.attrib.get("id"))
                if ident and ident not in channels and len(channels) < 5000:
                    names = []
                    for child in element:
                        if _local_tag(child.tag) == "display-name":
                            name = " ".join("".join(child.itertext()).split())[:180]
                            if name and name not in names:
                                names.append(name)
                    channels[ident] = names
                    for name in names:
                        key = normalized(name)
                        if key not in name_index:
                            name_index[key] = ident
                        elif name_index[key] != ident:
                            name_index[key] = None
                element.clear()
            elif tag == "programme":
                channel = normalized(element.attrib.get("channel"))
                start = parse_xmltv_time(element.attrib.get("start"))
                stop = parse_xmltv_time(element.attrib.get("stop"))
                title = _child_text(element, "title")
                if channel and title and start is not None and stop is not None and start < stop and stop >= lower and start <= upper:
                    entries = programmes.setdefault(channel, [])
                    if len(entries) >= MAX_PROGRAMMES_PER_CHANNEL:
                        element.clear()
                        continue
                    entries.append({
                        "start": start, "stop": stop, "title": title[:180],
                        "subtitle": _child_text(element, "sub-title")[:180],
                        "episode": _child_text(element, "episode-num")[:80],
                        "desc": _child_text(element, "desc")[:360],
                    })
                    count += 1
                    if count >= MAX_PROGRAMMES:
                        element.clear()
                        break
                element.clear()
    except ET.ParseError as exc:
        raise DiscoveryError("The XMLTV guide is not valid XML.") from exc
    if not programmes:
        raise DiscoveryError("No current or upcoming programmes were found in this XMLTV guide.")
    for entries in programmes.values():
        entries.sort(key=lambda item: item["start"])
    return {"channels": channels, "name_index": name_index, "programmes": programmes,
            "loaded_at": now, "programme_count": count}


def load_xmltv(url):
    validate_url(url, allow_http=True)
    raw, _, _ = read_url(url, MAX_EPG_BYTES, allow_http=True)
    return parse_xmltv(raw)


def channel_programmes(epg, tvg_id="", tvg_name="", channel_title=""):
    if not isinstance(epg, dict):
        return []
    programmes = epg.get("programmes", {})
    names = epg.get("name_index", {})
    if normalized(tvg_id) in programmes:
        return programmes[normalized(tvg_id)]
    for candidate in (tvg_name, channel_title):
        key = normalized(candidate)
        if not key:
            continue
        if key in programmes:
            return programmes[key]
        channel_id = names.get(key)
        if channel_id in programmes:
            return programmes[channel_id]
    return []


def now_next(programmes, now=None):
    now = int(time.time() if now is None else now)
    current = next((item for item in programmes if item["start"] <= now < item["stop"]), None)
    upcoming = next((item for item in programmes if item["start"] > now), None)
    return current, upcoming


def format_clock(timestamp):
    return datetime.fromtimestamp(int(timestamp)).astimezone().strftime("%I:%M %p").lstrip("0")


def channel_alias(value):
    """Normalize punctuation and quality tags, retaining country/region/callsign."""
    key = re.sub(r"[^\w]+", " ", normalized(value))
    return re.sub(r"\b(?:fhd|uhd|hd|sd|4k|1080p|720p)\b$", "", key).strip()


def guide_batch_loader():
    """Share repeated XMLTV requests within one refresh, with a small memory bound."""
    @lru_cache(maxsize=2)
    def fetch(url):
        try:
            return load_xmltv(url), ""
        except Exception as exc:
            return None, str(exc)[:100] or "Guide unavailable"
    return fetch


def combined_channel_programmes(guides, sources, title, now=None, alias_indexes=None):
    """Merge exact IDs first; allow unambiguous names without stripping regions."""
    now = time.time() if now is None else now
    active = {key: guide for key, guide in guides.items()
              if isinstance(guide, dict) and 0 <= now-guide.get("loaded_at",0) <= MAX_GUIDE_AGE}
    ids = {normalized(source.get("tvg_id")) for source in sources}
    ids.discard("")
    names = {normalized(title)} | {normalized(source.get("tvg_name")) for source in sources}
    names.discard("")
    primary = []
    exact = []
    for source in sources:
        guide = active.get(source.get("provider"))
        if guide:
            rows = channel_programmes(guide, source.get("tvg_id",""), source.get("tvg_name",""), title)
            if rows:
                primary.append(rows)
    for guide in active.values():
        for ident in ids:
            rows = guide.get("programmes",{}).get(ident)
            if rows:
                exact.append(rows)
    if primary or exact:
        return merge_schedule(primary + exact)
    matches = {}
    for guide in active.values():
        for name in names:
            ident = guide.get("name_index",{}).get(name)
            if ident and guide.get("programmes",{}).get(ident):
                matches.setdefault(ident,[]).append(guide["programmes"][ident])
    if len(matches) == 1:
        return merge_schedule(next(iter(matches.values())))
    if matches:
        return []
    aliases = {channel_alias(name) for name in names} - {""}
    for key, guide in active.items():
        index = alias_indexes.get(key) if alias_indexes is not None else None
        if index is None:
            index = {}
            for name, ident in guide.get("name_index", {}).items():
                alias = channel_alias(name)
                if alias:
                    index.setdefault(alias, set()).add(ident)
            if alias_indexes is not None:
                alias_indexes[key] = index
        for alias in aliases:
            for ident in index.get(alias, ()):
                if not ident:
                    return []
                rows = guide.get("programmes", {}).get(ident)
                if rows:
                    matches.setdefault(ident, []).append(rows)
    return merge_schedule(next(iter(matches.values()))) if len(matches) == 1 else []


def merge_schedule(lists):
    """Fill gaps in source priority order using adjacent non-overlapping intervals."""
    starts = []
    result = []
    used_lists = set()
    for rows in lists:
        if id(rows) in used_lists:
            continue
        used_lists.add(id(rows))
        for p in rows:
            if not isinstance(p, dict) or not isinstance(p.get("start"), (int, float)) or not isinstance(p.get("stop"), (int, float)) or not p["start"] < p["stop"] or not normalized(p.get("title")):
                continue
            start, stop = p["start"], p["stop"]
            index = bisect_left(starts, start)
            if index and result[index-1]["stop"] > start:
                continue
            if index < len(result) and result[index]["start"] < stop:
                continue
            starts.insert(index, start)
            result.insert(index, p)
    return result

def combine_epgs(guides):
    channels, names, schedules = {}, {}, {}
    for guide in guides:
        for ident, labels in guide.get("channels", {}).items():
            channels[ident] = list(dict.fromkeys(channels.get(ident, []) + labels))
        for name, ident in guide.get("name_index", {}).items():
            if name not in names:
                names[name] = ident
            elif names[name] != ident:
                names[name] = None
        for ident, rows in guide.get("programmes", {}).items():
            schedules.setdefault(ident, []).append(rows)
    programmes = {ident:merge_schedule(rows) for ident,rows in schedules.items()}
    return {"channels":channels, "name_index":names, "programmes":programmes,
            "loaded_at":max(g["loaded_at"] for g in guides),
            "programme_count":sum(map(len,programmes.values()))}
