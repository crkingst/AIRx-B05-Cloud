"""AIRx B07: GitHub repository discovery, real source management and unified media library."""
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from urllib.parse import urlencode, parse_qs, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from smartlibrary import merge, search, group_id, source_allowed
from addon_settings import ELEMENTUM_ID, overlay_enabled, set_overlay, record_overlay_choice, apply_default_once
from runtime_adapter import (ADDON_ID, MAX_PROVIDERS, addons, available_video_addons, providers,
                             repositories, media_sources, set_enabled,
                             index_provider, supports_background_index, manual_provider_shortcuts,
                             elementum_series_folder, elementum_status, ELEMENTUM_ROOT,
                             addon_status, GAIA, GAIA_ROOT)
from github_manager import (GitHubError, search_repositories,
                            inspect_repository, package_repository,
                            parse_repository_url)
from internet_discovery import (read_url, DiscoveryError, search_external_repositories,
                                package_external_repository, scan_website as inspect_website,
                                feed_id, load_media_feed, load_media_feed_details, validate_url)
from epg_guide import load_xmltv, channel_programmes, now_next, format_clock, combined_channel_programmes, combine_epgs, clean_guide_text, guide_batch_loader
from unified_source import classify_input, guide_cells, website_zip_links
from cable_mode import favorite_lineup, guide_lineup, is_live_channel, channel_metadata, playable_paths
from cable_remote import start_cable, clear_session, last_channel, read_playback_status, take_guide_resume, set_tuning_label
from world_source_hunter import scan_github_sources, filter_us_rows, playlist_counts, is_us_channel, is_us_sports
from live_tv_filters import sorted_channels, filter_choices, filter_channels, local_channels
from zip_safety import (available_bytes, inspect_members, require_space,
                        LARGE_ARCHIVE_WARNING_BYTES)

BASE = sys.argv[0]
HANDLE = int(sys.argv[1])
ARGS = parse_qs(sys.argv[2].lstrip("?"))
D = xbmcgui.Dialog()
PROFILE = xbmcvfs.translatePath(xbmcaddon.Addon(ADDON_ID).getAddonInfo("profile"))
CACHE = os.path.join(PROFILE, "catalog.json")
DOWNLOADS = os.path.join(PROFILE, "downloads")
MAX_CACHE = 20 * 1024 * 1024
EXEC = xbmc.executeJSONRPC
CATEGORIES = ["Movies", "TV Series", "Live TV", "Sports", "Documentaries",
              "Classic & Retro", "Kids & Family", "Other"]

def read_cache():
    try:
        if os.path.getsize(CACHE) > MAX_CACHE:
            return {}
        with open(CACHE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def write_cache(data):
    body = json.dumps(data, ensure_ascii=False)
    if len(body.encode("utf-8")) > MAX_CACHE:
        raise RuntimeError("AIRx catalog reached its safe storage limit. Reduce the number of selected add-ons.")
    os.makedirs(PROFILE, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=PROFILE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp, CACHE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def route(action, **kw):
    return BASE + "?" + urlencode(dict(action=action, **kw))

def folder(title, action, **kw):
    item = xbmcgui.ListItem(label=title)
    item.setArt({"icon": "DefaultFolder.png"})
    xbmcplugin.addDirectoryItem(HANDLE, route(action, **kw), item, True)

FINISHED = False

def finish(success=True):
    global FINISHED
    if not FINISHED:
        FINISHED = True
        xbmcplugin.endOfDirectory(HANDLE, succeeded=success, cacheToDisc=False)

def notify(message):
    D.notification("AIRx", message, xbmcgui.NOTIFICATION_INFO, 5000)

def root():
    folder("ALL CONTENT FOUND", "browse_everything")
    folder("FAVORITES", "simple_favorites")
    folder("ADD SOURCE — ZIP / URL / M3U", "add_source_center")
    folder("MOVIES & SERIES", "movies_tv_menu")
    folder("SMART TV GUIDE", "easy_guide")
    folder("SEARCH GITHUB", "auto_github")
    finish()

def movies_tv_menu():
    folder("MOVIES", "media_folder", name="Movies")
    folder("TV SERIES", "media_folder", name="TV Series")
    finish()

def media_bucket(item):
    category = item.get("category")
    if category == "Live TV":
        return "Live TV"
    if category == "TV Series":
        return "TV Series"
    if category == "Movies" or any(str(source.get("type") or source.get("mediatype") or "").lower() == "movie" for source in item.get("sources", [])):
        return "Movies"
    return "Other Video"


SPORT_GROUPS = (
    ("Football — NFL & College", r"\b(?:nfl|american football|football|super bowl)\b"),
    ("Basketball — NBA, WNBA & College", r"\b(?:nba|wnba|basketball|march madness)\b"),
    ("Baseball — MLB & College", r"\b(?:mlb|baseball|world series|softball)\b"),
    ("Hockey — NHL & College", r"\b(?:nhl|ahl|hockey)\b"),
    ("Soccer", r"\b(?:mls|nwsl|soccer|fifa)\b"),
    ("Motorsports & Racing", r"\b(?:nascar|indycar|motorsports?|racing|formula 1|f1)\b"),
    ("Golf", r"\b(?:golf|pga|lpga)\b"),
    ("Tennis", r"\b(?:tennis|atp|wta)\b"),
    ("Boxing, MMA & Wrestling", r"\b(?:boxing|mma|ufc|wrestling|wwe|aew|kickboxing)\b"),
    ("Other Sports", r"\b(?:lacrosse|volleyball|rugby|cricket|cycling|swimming|skiing|gymnastics|track and field|rode[o]|surfing|pickleball|esports)\b"),
)

def sports_group(item):
    parts = [str(item.get("title") or "")]
    for source in item.get("sources", []):
        parts.extend(str(source.get(k) or "") for k in ("title","tvg_name","tvg_id","genre","section","network"))
    value = " ".join(parts).lower().replace("_", " ").replace("-", " ")
    if re.search(r"\b(?:mls|nwsl|soccer|fifa)\b", value):
        value = re.sub(r"\bfootball\b", "", value)
    matches = [name for name,pattern in SPORT_GROUPS if re.search(pattern,value)]
    return matches[0] if len(matches) == 1 else "General Sports Networks"

def media_folder(name):
    items = catalog()
    if name in ("Movies", "TV Series"):
        view = ARGS.get("media_view", [""])[0]
        matching = [item for item in items if media_bucket(item) == name]
        if view == "all":
            show(matching)
        elif view == "favorites":
            favorites = set(read_cache().get("_favorites", []))
            show([item for item in matching if group_id(item) in favorites])
        else:
            folder("ALL INDEXED " + name.upper() + " (" + str(len(matching)) + ")",
                   "media_folder", name=name, media_view="all")
            folder(name.upper() + " FAVORITES", "media_folder", name=name, media_view="favorites")
            folder("ELEMENTUM — FULL MENU / STATUS", "elementum_hub")
            folder("GAIA — FULL MENU / STATUS", "gaia_hub")
            folder("INSTALL / ENABLE ELEMENTUM", "install_elementum")
            folder("INSTALL / ENABLE GAIA", "install_gaia")
            try:
                shortcuts = manual_provider_shortcuts(providers(EXEC), name)
            except Exception:
                shortcuts = []
            for label, target in shortcuts:
                item = xbmcgui.ListItem(label=str(label).upper())
                item.setArt({"icon": "DefaultFolder.png"})
                # Kodi opens this native add-on folder only after the user selects it.
                xbmcplugin.addDirectoryItem(HANDLE, target, item, True)
            finish()
        return
    if name == "Sports":
        sports = [item for item in items if is_us_sports(item)]
        selected = ARGS.get("sport_group", [""])[0]
        if selected:
            show(sports if selected == "All Sports" else [item for item in sports if sports_group(item) == selected])
            return
        folder("ALL SPORTS (" + str(len(sports)) + ")", "media_folder", name="Sports", sport_group="All Sports")
        groups = [name for name, _ in SPORT_GROUPS] + ["General Sports Networks"]
        for group in groups:
            count = sum(sports_group(item) == group for item in sports)
            if count:
                folder(group.upper() + " (" + str(count) + ")", "media_folder", name="Sports", sport_group=group)
        finish()
    else:
        show([item for item in items if media_bucket(item) == name])


def more_video_menu():
    choices = ["Sports", "Documentaries", "Classic & Retro", "Kids & Family"]
    selected = D.select("AIRx — More Video", choices)
    if selected >= 0:
        show([item for item in catalog() if item.get("category") == choices[selected]])


def library_menu():
    choices = ["Favorites", "Select Multiple Favorites", "All Indexed Titles", "Refresh All Feeds"]
    actions = ["favorites", "bulk_favorites", "all", "refresh"]
    selected = D.select("AIRx — My Library", choices)
    if selected >= 0:
        dispatch(actions[selected])


def addons_menu():
    choices = ["Installed Repositories", "Installed Video Add-ons",
               "Available Video Add-ons", "Manage Media Sources",
               "Install Repository ZIP from URL", "Install Repository ZIP from Device",
               "Native Video Add-ons Browser", "Native File Manager", "Kodi Settings"]
    actions = ["manage_repositories", "manage_addons", "available_addons",
               "manage_sources", "repo_url", "repo_local", "native_video_addons", "native_files", "settings"]
    selected = D.select("AIRx — Add-ons & Settings", choices)
    if selected >= 0:
        dispatch(actions[selected])


def live_tv():
    choices = ["TV GUIDE", "LOCAL TV", "LIVE TV", "FAVORITES", "MANAGE SOURCES"]
    selected = D.select("AIRx — LIVE TV CENTER", choices)
    if selected == 4:
        live_source_menu()
        return
    if selected < 0:
        finish()
        return
    items = sorted_channels([item for item in catalog() if item.get("category") == "Live TV"])
    if not items:
        D.ok("AIRx — Live TV", "No indexed channels. Add a playlist or refresh sources under Manage Sources.")
        finish()
        return
    if selected == 0:
        show_live_tv_guide(items)
    elif selected == 1:
        local_tv(items)
    elif selected == 2:
        browse_live_channels(items)
    elif selected == 3:
        show_live_favorites(items)


def browse_live_channels(items, guide=False):
    choices = ["All Channels A–Z", "Networks A–Z", "Filter by Group / Genre",
               "Filter by Country", "Local TV", "Favorites"]
    selected = D.select("AIRx — " + ("TV Guide" if guide else "Live TV"), choices)
    if selected < 0:
        finish()
        return
    if selected in (1, 2, 3):
        key = {1: "network", 2: "genre", 3: "country"}[selected]
        values = filter_choices(items, key)
        if not values:
            D.ok("AIRx", "This source does not provide those channel labels.")
            finish()
            return
        picked = D.select(choices[selected], values)
        if picked < 0:
            finish()
            return
        items = filter_channels(items, key, values[picked])
    elif selected == 4:
        local_tv(items, guide=guide)
        return
    elif selected == 5:
        favorites = set(read_cache().get("_favorites", []))
        items = [item for item in items if group_id(item) in favorites]
    if guide:
        show_live_tv_guide(items)
    elif selected == 5:
        show_live_favorites(items)
    else:
        show(items)


def configure_local():
    data = read_cache()
    previous = data.get("_local_tv", {})
    zipcode = D.input("US ZIP code (optional)", defaultt=previous.get("zip", "")).strip()
    if zipcode and not re.fullmatch(r"\d{5}", zipcode):
        D.ok("AIRx — Local TV", "Enter a five-digit US ZIP, or leave blank to use city/market names.")
        return False
    location = dict(previous) if zipcode == previous.get("zip") else {}
    location["zip"] = zipcode
    places = list(previous.get("places", []))
    if zipcode and (not location.get("latitude") or not location.get("longitude")):
        if D.yesno("AIRx — Local TV", "Look up this ZIP using the free Zippopotam.us service? Only the ZIP is sent. You may instead enter nearby city and station names manually."):
            try:
                from internet_discovery import json_url
                result = json_url("https://api.zippopotam.us/us/" + zipcode)
                place = result["places"][0]
                location["latitude"] = float(place["latitude"])
                location["longitude"] = float(place["longitude"])
                city = str(place["place name"])
                if city not in places:
                    places.insert(0, city)
            except Exception:
                D.ok("AIRx — Local TV", "ZIP lookup unavailable. Enter your city and nearby broadcast markets manually.")
    entered = D.input("Nearby cities, markets or station call signs (comma separated)", defaultt=", ".join(places))
    location["places"] = [p.strip()[:80] for p in entered.split(",") if p.strip()][:30]
    if not location["places"] and not zipcode:
        return False
    location["radius"] = 100
    data["_local_tv"] = location
    write_cache(data)
    return True


def local_tv(items, guide=False):
    location = read_cache().get("_local_tv", {})
    if not location:
        if not configure_local():
            finish()
            return
        location = read_cache().get("_local_tv", {})
    matched = local_channels(items, location)
    if not matched:
        D.ok("AIRx — Local TV", "No channels in your enabled sources match the saved ZIP, city, market or station labels. Add nearby market names under Manage Sources > Local TV settings. Channels without location metadata are not assumed to be local.")
        finish()
        return
    if guide:
        show_live_tv_guide(matched)
        return
    selected = D.select("AIRx — Local TV", ["Local channels A–Z (" + str(len(matched)) + ")", "Local TV Guide", "Local networks A–Z"])
    if selected == 0:
        show(matched)
    elif selected == 1:
        show_live_tv_guide(matched)
    elif selected == 2:
        networks = filter_choices(matched, "network")
        picked = D.select("Local networks A–Z", networks)
        if picked >= 0:
            show(filter_channels(matched, "network", networks[picked]))
        else:
            finish()
    else:
        finish()


def live_source_menu():
    choices = ["Add Live TV playlist", "Manage saved Live TV playlists", "Add public Live TV directory",
               "Refresh all feeds and guides", "Refresh TV Guide Data", "Local TV settings",
               "Discover repositories and other sources"]
    actions = [add_internet_source, manage_internet_sources, add_public_tv, refresh,
               refresh_guide_data, configure_local, internet_menu]
    selected = D.select("AIRx — Manage Live TV Sources", choices)
    if selected >= 0:
        actions[selected]()
    if not FINISHED:
        finish()


def guide_cache_path():
    return os.path.join(PROFILE, "tv_guides.json")


def read_guide_cache():
    try:
        if os.path.getsize(guide_cache_path()) > 64 * 1024 * 1024:
            return {}
        with open(guide_cache_path(), encoding="utf-8") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write_guide_cache(data):
    body = json.dumps(data, ensure_ascii=False)
    if len(body.encode("utf-8")) > 64 * 1024 * 1024:
        raise RuntimeError("Guide cache limit reached; existing channel library and guide retained.")
    os.makedirs(PROFILE, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=PROFILE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(body)
        os.replace(temp, guide_cache_path())
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def clear_source_guide(ident):
    guides = read_guide_cache()
    if ident in guides:
        guides.pop(ident)
        write_guide_cache(guides)


def _programmes_for_item(item, data=None):
    data = data if isinstance(data, dict) else read_cache()
    if "_guide_view" in data:
        guides = data["_guide_view"]
        alias_indexes = data.setdefault("_guide_alias_indexes", {})
    else:
        allowed = {s["id"] for s in _internet_sources(data)+standalone_guides(data) if s.get("enabled", True)}
        guides = {k:v for k,v in read_guide_cache().items() if k in allowed}
        alias_indexes = None
    return combined_channel_programmes(guides or {}, item.get("sources", []), item.get("title", ""), alias_indexes=alias_indexes)

def show_live_tv_guide(items, heading_title="AIRx SMART TV GUIDE", allow_scopes=False, initial_key=""):
    """Traditional cable grid first; retain the existing local-first list as a fallback."""
    import base64
    import struct
    import zlib
    from cable_grid import show_grid
    # On return, show cached schedules immediately rather than refreshing the network.
    if not initial_key:
        try:
            refresh_due_guides()
        except Exception as exc:
            xbmc.log("AIRx guide refresh: " + str(exc), xbmc.LOGWARNING)
    items = sorted_channels(items)
    # A tiny local white texture for tinted grid panels, independent of skin assets.
    white = os.path.join(PROFILE, "airx_grid_white.png")
    try:
        os.makedirs(PROFILE, exist_ok=True)
        if not os.path.isfile(white):
            def chunk(kind, payload):
                return struct.pack(">I",len(payload))+kind+payload+struct.pack(">I",zlib.crc32(kind+payload)&0xffffffff)
            png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"\x00\xff\xff\xff"))+chunk(b"IEND",b"")
            with open(white,"wb") as stream:
                stream.write(png)
        while True:
            data=read_cache()
            favorites=set(data.get("_favorites", []))
            allowed={s["id"] for s in _internet_sources(data)+standalone_guides(data) if s.get("enabled",True)}
            data["_guide_view"]={k:v for k,v in read_guide_cache().items() if k in allowed}
            cache={}
            def programmes(item):
                key=group_id(item)
                if key not in cache:
                    cache[key]=_programmes_for_item(item,data)
                return cache[key]
            action,index=show_grid(items,heading_title,channel_metadata,programmes,read_playback_status(),favorites,white, selected_key=initial_key)
            if index is not None and 0 <= index < len(items):
                initial_key = group_id(items[index])
            if action=="close":
                break
            if action=="menu":
                options=["Change view","Force Refresh All Guide Metadata","Channel list view"] if allow_scopes else ["Force Refresh All Guide Metadata","Channel list view"]
                chosen=D.select("AIRx — Guide options",options)
                if chosen<0:
                    continue
                choice=options[chosen]
                if choice=="Channel list view":
                    return show_live_tv_guide_list(items,heading_title,allow_scopes, initial_key=initial_key)
                if choice=="Force Refresh All Guide Metadata":
                    try:
                        refresh_due_guides(force=True)
                    except Exception:
                        notify("Programme refresh unavailable; local guide retained")
                    continue
                view=D.select("AIRx — Guide view",["Favorites","US TV","Local","Sports","All TV"])
                if view<0:
                    continue
                all_tv=[g for g in catalog() if is_live_channel(g)]
                data=read_cache()
                fav=set(data.get("_favorites",[]))
                if view==0:
                    items=[g for g in all_tv if group_id(g) in fav]
                elif view==1:
                    items=[g for g in all_tv if any(is_us_channel(s) for s in g.get("sources",[]))]
                elif view==2:
                    location=data.get("_local_tv",{})
                    if not location:
                        configure_local()
                        location=read_cache().get("_local_tv",{})
                    items=local_channels(all_tv,location) if location else []
                elif view==3:
                    items=[g for g in all_tv if is_us_sports(g)]
                else:
                    items=all_tv
                items=sorted_channels(items)
                heading_title=["FAVORITES","US TV","LOCAL","SPORTS","ALL TV"][view]
                continue
            if index is None or not 0<=index<len(items):
                continue
            item=items[index]
            key=group_id(item)
            if action=="details":
                meta=channel_metadata(item)
                lines=[meta["name"],"Streams: "+str(meta["count"])]
                lines.extend(field.title()+": "+meta[field] for field in ("network","genre","country","location","id") if meta[field])
                D.textviewer("AIRx — Channel details","\n".join(lines))
                if D.yesno("Programme schedule","View available programme information?"):
                    show_channel_schedule(key)
                continue
            paths=playable_paths(item)
            if not paths:
                notify("No supported stream for this channel")
                continue
            # Always establish a Cable Mode lineup from the visible guide view.
            # This includes US/Local/Sports/All TV channels without changing Favorites.
            cable_watch(key, channel_items=items, guide_origin={"keys":[group_id(g) for g in items], "title":heading_title, "scopes":allow_scopes, "list_view":False}, guide_data=data)
            break
        finish()
    except Exception as exc:
        xbmc.log("AIRx grid fallback: "+str(exc),xbmc.LOGERROR)
        show_live_tv_guide_list(items,heading_title,allow_scopes, initial_key=initial_key)

def show_live_tv_guide_list(items, heading_title="AIRx SMART TV GUIDE", allow_scopes=False, initial_key=""):
    """Local-first metadata guide; external schedules are optional cached information."""
    items = sorted_channels(items)
    size = 80
    initial_index = next((i for i, item in enumerate(items) if group_id(item) == initial_key), 0)
    page = initial_index // size
    while True:
        data = read_cache()
        favorites = set(data.get("_favorites", []))
        health = read_playback_status()
        allowed = {s["id"] for s in _internet_sources(data)+standalone_guides(data) if s.get("enabled", True)}
        data["_guide_view"] = {k:v for k,v in read_guide_cache().items() if k in allowed}
        block = items[page*size:(page+1)*size]
        options = []
        if allow_scopes:
            options.append(xbmcgui.ListItem(label="[COLOR FF39BFFF]CHANGE VIEW[/COLOR]",
                                            label2="Favorites / US TV / Local / Sports / All TV"))
        options.append(xbmcgui.ListItem(label="[COLOR FFE7B94E]CHANNEL DETAILS[/COLOR]",
                                        label2="Network, genre, location, source count and schedule"))
        options.append(xbmcgui.ListItem(label="Force Refresh All Guide Metadata",
                                        label2="External guides may take time; channel metadata is already available"))
        prefix = len(options)
        for i, item in enumerate(block, page*size+1):
            meta = channel_metadata(item)
            key = group_id(item)
            status = health.get(key, {}).get("state", "Not tested")
            status = status if status in ("Played", "Unavailable") else "Not tested"
            state_color = {"Played":"FF57D996", "Unavailable":"FFFF8080", "Not tested":"FFE7B94E"}[status]
            desc = " • ".join(v for v in (meta["network"], meta["genre"], meta["location"] or meta["country"]) if v)
            current, upcoming = now_next(_programmes_for_item(item, data))
            schedule = []
            if current:
                schedule.append("NOW " + format_clock(current["start"]) + " " + current["title"])
            if upcoming:
                schedule.append("NEXT " + format_clock(upcoming["start"]) + " " + upcoming["title"])
            detail = clean_guide_text(" | ".join(schedule) if schedule else (desc or "Live TV • programme schedule unavailable"))
            label = "[COLOR FFE7B94E]%03d[/COLOR]  %s%s" % (i, "★ " if key in favorites else "", meta["name"])
            entry = xbmcgui.ListItem(label=label,
                label2="[COLOR %s]%s[/COLOR] • %d stream(s) | %s" % (state_color, status, meta["count"], detail))
            if meta["logo"]:
                entry.setArt({"thumb":meta["logo"], "icon":meta["logo"]})
            else:
                entry.setArt({"icon":"DefaultVideo.png"})
            options.append(entry)
        actions = []
        if page:
            actions.append("Previous channels")
        if (page+1)*size < len(items):
            actions.append("Next channels")
        options.extend(xbmcgui.ListItem(label=a) for a in actions)
        heading = heading_title + "  |  " + str(len(items)) + " channels"
        if not items:
            heading += " — no channels in this view"
        selected_row = next((i for i, item in enumerate(block) if group_id(item) == initial_key), 0)
        picked = D.select(heading, options, useDetails=True, preselect=prefix+selected_row if block else 0)
        if picked < 0:
            break
        if allow_scopes and picked == 0:
            choice = D.select("AIRx — Smart Guide", ["Favorites", "US TV", "Local", "Sports", "All TV"])
            if choice < 0:
                continue
            all_tv = [g for g in catalog() if is_live_channel(g)]
            data = read_cache()
            fav = set(data.get("_favorites", []))
            if choice == 0:
                items = [g for g in all_tv if group_id(g) in fav]
            elif choice == 1:
                items = [g for g in all_tv if any(is_us_channel(s) for s in g.get("sources", []))]
            elif choice == 2:
                location = data.get("_local_tv", {})
                if not location:
                    configure_local()
                    location = read_cache().get("_local_tv", {})
                items = local_channels(all_tv, location) if location else []
            elif choice == 3:
                items = [g for g in all_tv if is_us_sports(g)]
            else:
                items = all_tv
            heading_title = "AIRx SMART TV GUIDE — " + ["FAVORITES","US TV","LOCAL","SPORTS","ALL TV"][choice]
            items, page = sorted_channels(items), 0
            continue
        if picked == prefix-2:
            if not block:
                continue
            chosen = D.select("Channel details", [channel_metadata(g)["name"] for g in block])
            if chosen >= 0:
                item = block[chosen]
                meta = channel_metadata(item)
                lines = [meta["name"], "Streams: " + str(meta["count"])]
                for field in ("network", "genre", "country", "location", "id"):
                    if meta[field]:
                        lines.append(field.title() + ": " + meta[field])
                D.textviewer("AIRx — Channel metadata", "\n".join(lines))
                if D.yesno("Full programme schedule", "Show available NOW / NEXT and future schedule?"):
                    show_channel_schedule(group_id(item))
            continue
        if picked == prefix-1:
            try:
                refresh_due_guides(force=True)
            except Exception as exc:
                notify("Programme refresh unavailable; local channel guide retained")
            continue
        selected = picked-prefix
        if selected >= len(block):
            action = actions[selected-len(block)]
            page += -1 if action == "Previous channels" else 1
            continue
        if selected >= 0:
            item = block[selected]
            key = group_id(item)
            if not playable_paths(item):
                notify("No supported stream for this channel")
                continue
            # Always establish a Cable Mode lineup from the visible guide view.
            # This includes US/Local/Sports/All TV channels without changing Favorites.
            cable_watch(key, channel_items=items, guide_origin={"keys":[group_id(g) for g in items], "title":heading_title, "scopes":allow_scopes, "list_view":True}, guide_data=data)
            break
    finish()

def show_channel_schedule(key):
    item = next((candidate for candidate in catalog() if group_id(candidate) == key), None)
    if not item:
        D.ok("AIRx — TV Guide", "This channel is no longer indexed.")
        return
    programmes = _programmes_for_item(item)
    programmes = [p for p in programmes if p["stop"] > time.time()]
    if not programmes:
        D.ok("AIRx — TV Guide", "No upcoming schedule is available for this channel.")
        return
    from datetime import datetime
    lines = []
    for p in programmes:
        date = datetime.fromtimestamp(p["start"]).strftime("%a %b %d")
        lines.append(date + "  " + format_clock(p["start"]) + " – " + format_clock(p["stop"]) +
                     "   " + p["title"] + ("\n" + p["desc"] if p.get("desc") else ""))
    D.textviewer(item["title"] + " — Channel Schedule", "\n\n".join(lines))


def _refresh_source_guide(data, source, fetch=None):
    urls = list(dict.fromkeys(str(source.get("epg_url") or "").splitlines()))
    urls = [u.strip() for u in urls if u.strip()]
    if not urls:
        return False
    guides = read_guide_cache()
    successes, errors = [], []
    fetch = fetch or guide_batch_loader()
    for url in urls:
        guide, error = fetch(url)
        if guide is not None:
            successes.append(guide)
        else:
            errors.append(error)
    if not successes:
        source["epg_error"] = "; ".join(errors)[:180]
        return False
    try:
        old = guides.get(source["id"])
        if errors and old and time.time()-old.get("loaded_at",0) < 48*3600:
            successes.append(old)
        guides[source["id"]] = combine_epgs(successes)
        write_guide_cache(guides)
        source["epg_checked"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
        source["epg_error"] = "; ".join(errors)[:180]
        return True
    except Exception as exc:
        source["epg_error"] = str(exc)[:180]
        return False

def standalone_guides(data):
    return [s for s in data.get("_standalone_guides", []) if isinstance(s,dict) and s.get("id") and s.get("epg_url")]

def add_shared_guide(url, title):
    validate_url(url, allow_http=True)
    data = read_cache()
    sources = standalone_guides(data)
    ident = "shared-guide:" + hashlib.sha256(url.encode("utf-8")).hexdigest()
    source = next((s for s in sources if s["id"] == ident), None)
    if source is None:
        source = {"id":ident, "epg_url":url, "name":str(title)[:100], "enabled":True}
        sources.append(source)
    data["_standalone_guides"] = sources
    ok = _refresh_source_guide(data, source)
    write_cache(data)
    return ok

def refresh_due_guides(force=False):
    """Discover playlist-header XMLTV URLs and refresh due schedules before any guide view."""
    data = read_cache()
    sources = _internet_sources(data) + standalone_guides(data)
    guides = read_guide_cache()
    now = time.time()
    due = []
    changed = False
    seen = set()
    fetch = guide_batch_loader()
    for source in sources:
        ident = source.get("id")
        if not ident or ident in seen or not source.get("enabled", True):
            continue
        seen.add(ident)
        if not source.get("epg_url") and not source.get("epg_manual"):
            detected = source.get("playlist_epg_url") or ""
            if not detected and source.get("url") and (force or now - float(source.get("epg_discovery_attempt", 0) or 0) >= 6*3600):
                source["epg_discovery_attempt"] = now
                changed = True
                try:
                    _, final_url, detected = load_media_feed_details(source["url"])
                    source["final_url"] = final_url
                except Exception as exc:
                    source["epg_error"] = str(exc)[:160]
            if detected:
                source["playlist_epg_url"] = detected
                source["epg_url"] = detected
                changed = True
        if source.get("epg_url") and (force or (now - guides.get(ident, {}).get("loaded_at", 0) > 6*3600 and now - float(source.get("epg_refresh_attempt", 0) or 0) >= 15*60)):
            due.append(source)
    if due:
        progress = xbmcgui.DialogProgress()
        progress.create("AIRx — TV Guide", "Loading current and upcoming programme data...")
        try:
            for index, source in enumerate(due):
                if progress.iscanceled():
                    break
                progress.update(int(index*100/max(1,len(due))),
                                str(source.get("name") or "TV guide")[:80])
                try:
                    source["epg_refresh_attempt"] = time.time()
                    _refresh_source_guide(data, source, fetch=fetch)
                except Exception as exc:
                    source["epg_error"] = str(exc)[:160]
        finally:
            progress.close()
        changed = True
    if changed:
        write_cache(data)
    return len(due)


def refresh_guide_data():
    data = read_cache()
    sources = [source for source in _internet_sources(data) + standalone_guides(data)
               if source.get("enabled", True)]
    if not sources:
        D.ok("AIRx — TV Guide",
             "No XMLTV guide URLs are configured. AIRx can detect url-tvg / x-tvg-url in an M3U header, or you can enter a guide URL under Discover Sources > Manage saved Live TV playlists.")
        return
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — TV Guide", "Refreshing programme schedules...")
    updated = failed = 0
    fetch = guide_batch_loader()
    try:
        for index, source in enumerate(sources):
            progress.update(int(index * 100 / max(1, len(sources))),
                            "Loading " + str(source.get("name") or "TV guide")[:80])
            if progress.iscanceled():
                break
            if not source.get("epg_url") and not source.get("epg_manual"):
                try:
                    _, _, detected = load_media_feed_details(source["url"])
                    source["playlist_epg_url"] = detected
                    source["epg_url"] = detected
                except Exception:
                    pass
            source["epg_refresh_attempt"] = time.time()
            if _refresh_source_guide(data, source, fetch=fetch):
                updated += 1
            else:
                failed += 1
        write_cache(data)
    finally:
        progress.close()
    D.ok("AIRx — TV Guide",
         "Guide sources updated: " + str(updated) +
         "\nUnavailable guide sources: " + str(failed) +
         "\n\nA previous successful guide is kept if a refresh fails.")


def set_source_epg(source, data, mode):
    if mode == "manual":
        value = D.input("Enter XMLTV / EPG guide URL", defaultt=source.get("epg_url") or "https://")
        if not value:
            return
        value = value.strip()
        try:
            validate_url(value, allow_http=True)
        except DiscoveryError as exc:
            D.ok("AIRx — TV Guide", str(exc))
            return
        source["epg_url"] = value
        source["epg_manual"] = True
    elif mode == "playlist":
        source["epg_manual"] = False
        source["epg_url"] = source.get("playlist_epg_url") or ""
    else:
        source["epg_manual"] = True
        source["epg_url"] = ""
    if mode == "disable":
        clear_source_guide(source.get("id"))
    else:
        _refresh_source_guide(data, source)
    write_cache(data)
    notify("TV guide source updated")


def setup():
    choices = ["Find compatible repositories across the internet",
               "Search GitHub manually",
               "Scan a website or repository index",
               "Add a Live TV playlist (M3U / M3U8)",
               "Manage saved Live TV playlists",
               "Add public live TV directory",
               "Browse official Kodi video add-ons",
               "Install repository ZIP from a URL",
               "Install repository ZIP from this device",
               "Manage installed repositories",
               "Manage installed video add-ons",
               "Install video add-ons from repositories",
               "Manage media/network sources",
               "Refresh all entertainment feeds"]
    actions = ["featured_repositories", "github_search", "scan_website",
               "add_internet_source", "manage_internet_sources", "add_public_tv",
               "official_addons", "repo_url", "repo_local",
               "manage_repositories", "manage_addons", "available_addons",
               "manage_sources", "refresh"]
    selected = D.select("AIRx — Get Watching", choices)
    if selected >= 0:
        dispatch(actions[selected])

def safe_install_command(path):
    if not isinstance(path, str) or '"' in path or "\n" in path or "\r" in path:
        raise ValueError("Unsafe installer path.")
    path = xbmcvfs.translatePath(path)
    if not os.path.isfile(path) or not path.lower().endswith(".zip"):
        raise ValueError("Choose a local repository ZIP file.")
    xbmc.executebuiltin('InstallFromZip("' + path + '")', True)

def validate_repository_zip(path):
    try:
        with zipfile.ZipFile(path, "r") as archive:
            members = archive.infolist()
            total_size = inspect_members(members)
            free_bytes = available_bytes(PROFILE)
            # No fixed expanded-size ceiling: proceed when the device has room
            # for extraction and AIRx's small operating-storage reserve.
            require_space(total_size, free_bytes)
            candidates = []
            for member in members:
                normalized = member.filename.replace("\\", "/")
                if normalized.rsplit("/", 1)[-1] == "addon.xml":
                    candidates.append(normalized)
            if archive.testzip() is not None:
                raise ValueError("ZIP integrity check failed.")
            for manifest_path in candidates:
                parent = manifest_path.rsplit("/", 1)[0] if "/" in manifest_path else ""
                if not parent or "/" in parent:
                    continue
                root = ET.fromstring(archive.read(manifest_path))
                addon_id = root.attrib.get("id", "")
                if not re.fullmatch(r"(?:repository|plugin\.video)\.[A-Za-z0-9._-]+", addon_id):
                    continue
                repository = root.find("extension[@point='xbmc.addon.repository']") is not None
                plugin = root.find("extension[@point='xbmc.python.pluginsource']")
                video = plugin is not None and "video" in (plugin.findtext("provides") or "").split()
                if not (repository or video) or (repository != addon_id.startswith("repository.")):
                    continue
                if parent and parent.split("/")[-1] != addon_id:
                    continue
                return {"addon_id": addon_id, "name": root.attrib.get("name", addon_id),
                        "version": root.attrib.get("version", "unknown"), "repository": repository,
                        "expanded_bytes": total_size, "file_count": len(members),
                        "free_bytes": free_bytes}
    except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ValueError("Could not read a valid Kodi repository ZIP: " + str(exc)[:180])
    raise ValueError("ZIP does not contain a correctly structured Kodi repository or video add-on.")

def install_prepared_repository(path, description, expected_repository=None):
    details = validate_repository_zip(path)
    if expected_repository and (not details["repository"] or details["addon_id"] != expected_repository):
        raise ValueError("Unexpected repository ID; installation cancelled.")
    expanded = int(details.get("expanded_bytes", 0) or 0)
    large_warning = ""
    if expanded >= LARGE_ARCHIVE_WARNING_BYTES:
        free = details.get("free_bytes")
        free_text = ("AIRx measured approximately " + str(int(free // (1024 * 1024))) + " MB free before extraction."
                     if free is not None else "AIRx could not measure free storage; check device space manually.")
        large_warning = ("\n\nLarge ZIP: approximately " + str(int(expanded // (1024 * 1024))) +
                         " MB expanded across " + str(details.get("file_count", 0)) +
                         " entries. There is no fixed expanded-size ceiling. " + free_text)
    if not D.yesno("Install this source?",
                   description + "\n\n" + details["name"] + "\n" +
                   details["addon_id"] + "  •  v" + details["version"] +
                   large_warning +
                   "\n\nThird-party add-ons may run code and install dependencies. Continue only if you trust the publisher and have permission to access its content."):
        return
    if expected_repository:
        safe_install_command(path)
        return wait_named_addon_enabled(expected_repository, 60)
    before = available_ids() if details["repository"] else set()
    safe_install_command(path)
    complete_source_install(details, before)

def install_github_repository(full_name, preferred_addon_id=None):
    info = inspect_repository(full_name, preferred_addon_id)
    description = (full_name + "\n" + info["name"] + "\n" + info["addon_id"] +
                   "  •  v" + info["version"] + "\nGitHub stars: " +
                   str(info.get("stars", 0)) +
                   "\n\nAIRx verified the Kodi repository manifest. GitHub stars are not a security rating.")
    if not D.yesno("Install from GitHub?", description +
                   "\n\nThis downloads and installs third-party code. Install only if you trust the repository owner."):
        return
    path = package_repository(info, DOWNLOADS)
    before = available_ids()
    safe_install_command(path)
    complete_source_install(dict(info, repository=info.get("repository", True)), before)

def github_search():
    query = D.input("Search GitHub for Kodi repositories", type=xbmcgui.INPUT_ALPHANUM)
    if not query:
        return
    try:
        results = search_repositories(query, 15)
        if not results:
            D.ok("AIRx", "No matching public GitHub projects were found. Try a broader search term.")
            return
        options = []
        for result in results:
            description = result.get("description") or "No description"
            options.append(result["full_name"] + "  •  ★" +
                           str(result["stars"]) + "  —  " + description[:90])
        selected = D.select("GitHub Kodi repository results", options)
        if selected < 0:
            return
        install_github_repository(results[selected]["full_name"])
    except GitHubError as exc:
        D.ok("AIRx — GitHub Search", str(exc))

def url_keyboard():
    value = D.input("Repository URL  •  HTTPS", type=xbmcgui.INPUT_ALPHANUM, defaultt="https://")
    if not value:
        return
    value = value.strip()
    if not value.lower().startswith("https://"):
        if value.lower().startswith("http://"):
            D.ok("AIRx", "For repository downloads, enter an HTTPS address.")
            return
        value = "https://" + value.lstrip("/")
    handle_source_url(value)

def download_and_install(value, expected_repository=None):
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        D.ok("AIRx", "Enter a valid HTTPS repository ZIP address.")
        return
    os.makedirs(DOWNLOADS, exist_ok=True)
    dest = os.path.join(DOWNLOADS, "repository-download.zip")
    try:
        free_at_start = available_bytes(PROFILE)
        request = Request(value, headers={"User-Agent": "AIRx-B08.5/1.0"})
        with urlopen(request, timeout=30) as response:
            if response.geturl().split(":", 1)[0].lower() != "https":
                raise ValueError("Download redirected away from HTTPS.")
            length = response.headers.get("Content-Length")
            if length:
                require_space(int(length), free_at_start)
            total = 0
            with open(dest + ".tmp", "wb") as out:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    # The available-space check replaces the old 50 MB cap.
                    require_space(total, free_at_start)
                    out.write(chunk)
        os.replace(dest + ".tmp", dest)
        validate_repository_zip(dest)
        return install_prepared_repository(dest, "Source URL: " + value + "\nAIRx verified a Kodi repository manifest.", expected_repository=expected_repository)
    except Exception as exc:
        try:
            if os.path.exists(dest + ".tmp"):
                os.remove(dest + ".tmp")
        except OSError:
            pass
        D.ok("AIRx", "Could not install that repository ZIP. Check the URL, free storage and compatibility.\n\n" + str(exc)[:260])


def stage_zip_for_install(path):
    """Copy a selected Downloads/USB/external ZIP into AIRx staging before validation."""
    raw = str(path or "")
    if not raw.lower().split("?", 1)[0].endswith(".zip"):
        raise ValueError("Choose a ZIP file.")
    source = xbmcvfs.translatePath(raw)
    if not xbmcvfs.exists(raw) and not os.path.isfile(source):
        raise ValueError("AIRx cannot access that ZIP. Check Android storage permission or choose another location.")
    os.makedirs(DOWNLOADS, exist_ok=True)
    downloads_root = os.path.realpath(DOWNLOADS)
    if os.path.isfile(source):
        try:
            if os.path.commonpath([os.path.realpath(source), downloads_root]) == downloads_root:
                return source
        except ValueError:
            pass
    try:
        source_size = os.path.getsize(source)
    except OSError:
        source_size = 0
    require_space(source_size, available_bytes(PROFILE))
    basename = os.path.basename(urlsplit(raw).path) or os.path.basename(source) or "selected-source.zip"
    basename = re.sub(r"[^A-Za-z0-9._-]+", "_", basename)
    if not basename.lower().endswith(".zip"):
        basename += ".zip"
    dest = os.path.join(DOWNLOADS, "import-" + str(int(time.time())) + "-" + basename)
    if os.path.isfile(source):
        shutil.copyfile(source, dest)
    elif not xbmcvfs.copy(raw, dest):
        raise ValueError("AIRx could not stage that ZIP from the selected storage location.")
    return dest


def local_zip():
    path = D.browseSingle(1, "Choose a Kodi repository or video add-on ZIP — Downloads / USB / external storage", "files", mask=".zip")
    if not path:
        return
    translated = xbmcvfs.translatePath(path)
    if not xbmcvfs.exists(path) and not os.path.isfile(translated):
        return
    try:
        staged = stage_zip_for_install(path)
        validate_repository_zip(staged)
        install_prepared_repository(staged, "Selected ZIP staged inside AIRx from: " + path)
    except Exception as exc:
        D.ok("AIRx", str(exc)[:300])


def internet_menu():
    choices = ["WORLD SOURCE HUNTER — US TV, Movies & Series on GitHub",
               "Find compatible repositories automatically",
               "Scan an independent website / Kodi repository index",
               "Add a Live TV playlist (M3U / M3U8)",
               "Manage saved Live TV playlists",
               "Add free public Live TV directory",
               "Browse official Kodi video add-ons",
               "Search GitHub manually",
               "Install repository ZIP from a URL"]
    actions = ["world_source_hunter", "featured_repositories", "scan_website", "add_internet_source",
               "manage_internet_sources", "add_public_tv", "official_addons",
               "github_search", "repo_url"]
    selected = D.select("AIRx — Discover Sources", choices)
    if selected >= 0:
        dispatch(actions[selected])


def featured_repositories():
    """Search GitHub, GitLab and Codeberg; verify a Kodi repository archive before offering install."""
    query = "Kodi repository"
    found = []
    errors = []
    try:
        candidates = search_repositories(query, 10)
        for candidate in candidates[:8]:
            try:
                info = inspect_repository(candidate["full_name"])
                info.update({"provider": "GitHub", "description": candidate.get("description", ""),
                             "stars": candidate.get("stars", 0), "web_url": candidate.get("html_url", "")})
                found.append(info)
            except GitHubError:
                continue
    except GitHubError as exc:
        errors.append("GitHub: " + str(exc))
    try:
        external, external_errors = search_external_repositories(query, 6)
        found.extend(external)
        errors.extend(external_errors)
    except DiscoveryError as exc:
        errors.append(str(exc))
    if not found:
        detail = "\\n".join(errors[:3])
        D.ok("AIRx — Internet Repository Search",
             "No directly installable Kodi repository packages passed verification on GitHub, GitLab or Codeberg.\\n\\n" +
             (detail or "Try a broader query or scan a repository ZIP from an independent website."))
        return
    options = []
    for item in found[:20]:
        options.append(str(item.get("name") or item.get("addon_id")) +
                       "  •  " + str(item.get("provider")) +
                       "  •  " + str(item.get("full_name") or item.get("project_url") or "") +
                       "  •  v" + str(item.get("version", "?")))
    selected = D.select("Verified Kodi repositories — choose one to inspect/install", options)
    if selected < 0:
        return
    item = found[selected]
    description = (str(item.get("provider")) + "\\n" +
                   str(item.get("full_name") or item.get("project_url") or "") + "\\n" +
                   str(item.get("name")) + "  •  " + str(item.get("addon_id")) +
                   "  •  v" + str(item.get("version")) +
                   "\\n\\nAIRx found a Kodi repository manifest and checked the archive structure. This is not a malware scan. Only install publishers you trust.")
    if not D.yesno("Install verified repository?", description):
        return
    try:
        if item.get("provider") == "GitHub":
            path = package_repository(item, DOWNLOADS)
        else:
            path = package_external_repository(item, DOWNLOADS)
        details = validate_repository_zip(path)
        before = available_ids()
        safe_install_command(path)
        complete_source_install(details, before)
    except (GitHubError, DiscoveryError, OSError, ValueError) as exc:
        D.ok("AIRx", "Repository preparation failed.\\n" + str(exc)[:240])


def scan_website():
    url = D.input("Website, add-on index or ZIP URL", defaultt="https://")
    if url and url != "https://":
        handle_source_url(url)


def _internet_sources(data=None):
    data = data if isinstance(data, dict) else read_cache()
    sources = data.get("_internet_sources", [])
    return [item for item in sources if isinstance(item, dict) and
            isinstance(item.get("url"), str) and isinstance(item.get("id"), str)] if isinstance(sources, list) else []


def _add_feed_url(url, name=None, rows=None, final_url=None, epg_url=None, country_filter="", include_untagged=False):
    if rows is None or final_url is None:
        rows, final_url, detected_epg = load_media_feed_details(url.strip())
        if epg_url is None:
            epg_url = detected_epg
    if country_filter == "us":
        rows = filter_us_rows(rows, include_untagged=include_untagged)
        if include_untagged and final_url == "https://iptv-org.github.io/iptv/countries/us.m3u":
            rows = [dict(r, country="US") if r.get("is_live") and not r.get("country") else r for r in rows]
    data = read_cache()
    sources = _internet_sources(data)
    ident = feed_id(final_url)
    if not rows and data.get(ident):
        return len(data[ident])
    existing = next((source for source in sources if source.get("id") == ident), {})
    label = (name or "").strip() or urlsplit(final_url).hostname or "Internet feed"
    playlist_epg = str(epg_url or existing.get("playlist_epg_url") or "")
    manual = bool(existing.get("epg_manual", False))
    guide_url = existing.get("epg_url", "") if manual else playlist_epg
    item = {"id": ident, "url": final_url, "name": label[:100], "enabled": True,
            "playlist_epg_url": playlist_epg, "epg_url": guide_url,
            "epg_manual": manual,
            "last_checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
            "last_count": len(rows), "country_filter": country_filter, "include_untagged": bool(include_untagged)}
    sources = [source for source in sources if source.get("id") != ident]
    sources.append(item)
    data["_internet_sources"] = sources
    data[ident] = rows
    write_cache(data)
    if guide_url:
        _refresh_source_guide(data, item)
        write_cache(data)
    guide_note = " with automatic TV guide" if guide_url and not item.get("epg_error") else ""
    notify("Added " + label[:45] + " — " + str(len(rows)) + " media entries" + guide_note)
    return len(rows)

def add_playlist_source(rows, final_url, epg_url="", name=None):
    scope = D.select("AIRx — M3U Import Region", [
        "US channels only (recommended)",
        "All countries"
    ])
    if scope < 0:
        return
    country_filter = "us" if scope == 0 else ""
    preview = filter_us_rows(rows, include_untagged=False) if country_filter == "us" else rows
    if not preview:
        D.ok("AIRx — US M3U", "No US-tagged channels or video entries were found. AIRx did not import unverified channels.")
        return
    detail = str(len(preview)) + " entries will be added."
    if country_filter == "us":
        detail += "\n\nUS country, channel ID or group metadata is used for live TV. Movie and series entries are retained as supplied; US playback rights and availability are not independently verified."
    if D.yesno("Add playlist?", detail + "\nAdd these entries to All Content Found?"):
        _add_feed_url(final_url, name=name, rows=rows, final_url=final_url, epg_url=epg_url,
                      country_filter=country_filter, include_untagged=False)
        browse_everything()


def add_internet_source():
    url = D.input("Live TV M3U / M3U8 playlist URL", defaultt="https://")
    if not url:
        return
    try:
        rows, final_url, epg_url = load_media_feed_details(url.strip())
        name = D.input("Name this Live TV playlist", defaultt=urlsplit(final_url).hostname or "Live TV playlist")
        add_playlist_source(rows, final_url, epg_url, name)
    except DiscoveryError as exc:
        D.ok("AIRx — Add Internet Source", str(exc)[:280])


def add_public_tv():
    url = "https://iptv-org.github.io/iptv/countries/us.m3u"
    if not D.yesno("Add public live TV directory?",
                   "AIRx will import publicly listed channel streams from IPTV-org. Some streams may be unavailable, region-restricted or subject to the broadcaster's terms. AIRx does not bypass restrictions. Add this playlist?"):
        return
    try:
        _add_feed_url(url, "Public Live TV Directory", country_filter="us", include_untagged=True)
    except DiscoveryError as exc:
        D.ok("AIRx — Public Live TV", str(exc)[:280])


def manage_internet_sources():
    data = read_cache()
    sources = _internet_sources(data)
    if not sources:
        D.ok("AIRx", "No Live TV playlists are saved yet. Add an M3U or M3U8 video playlist first.")
        return
    options = [str(item.get("name") or item["url"]) +
               ("  •  ON" if item.get("enabled", True) else "  •  OFF") +
               "  •  " + str(item.get("last_count", 0)) + " channels" +
               ("  •  EPG" if item.get("epg_url") else "  •  NO EPG")
               for item in sources]
    selected = D.select("Saved Live TV playlists", options)
    if selected < 0:
        return
    item = sources[selected]
    actions = ["Refresh this source and guide",
               "Set / change XMLTV guide URL",
               "Use playlist automatic guide URL",
               "Disable guide data",
               "Disable source" if item.get("enabled", True) else "Enable source",
               "Remove saved source",
               "Open source URL"]
    action = D.select(str(item.get("name") or "Internet source"), actions)
    if action == 0:
        try:
            rows, final_url, detected_epg = load_media_feed_details(item["url"])
            item["url"] = final_url
            item["playlist_epg_url"] = detected_epg or item.get("playlist_epg_url", "")
            if not item.get("epg_manual"):
                item["epg_url"] = item["playlist_epg_url"]
            if item.get("country_filter") == "us":
                rows = filter_us_rows(rows, include_untagged=item.get("include_untagged", False))
            if item.get("include_untagged") and final_url == "https://iptv-org.github.io/iptv/countries/us.m3u":
                rows = [dict(r, country="US") if r.get("is_live") and not r.get("country") else r for r in rows]
            if not rows and data.get(item["id"]):
                D.ok("AIRx", "Source returned no matching content. Previous listings retained.")
                return
            data[item["id"]] = rows
            item["last_count"] = len(rows)
            item["last_checked"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
            guide_note = ""
            if item.get("epg_url"):
                guide_note = ("\nTV guide refreshed." if _refresh_source_guide(data, item)
                              else "\nTV guide unavailable; previous guide retained.")
            write_cache(data)
            D.ok("AIRx", "Source refreshed.\nPlayable entries: " + str(len(rows)) + guide_note)
        except DiscoveryError as exc:
            D.ok("AIRx", "Source refresh failed.\n" + str(exc)[:220])
    elif action == 1:
        set_source_epg(item, data, "manual")
    elif action == 2:
        set_source_epg(item, data, "playlist")
    elif action == 3:
        set_source_epg(item, data, "disable")
    elif action == 4:
        item["enabled"] = not bool(item.get("enabled", True))
        write_cache(data)
        notify("Internet source state updated")
    elif action == 5:
        if D.yesno("Remove internet source?", str(item.get("name")) + "\nThis removes its saved catalog entries from AIRx."):
            data["_internet_sources"] = [source for source in sources if source.get("id") != item["id"]]
            data.pop(item["id"], None)
            clear_source_guide(item["id"])
            write_cache(data)
            notify("Internet source removed")
    elif action == 6:
        D.ok("AIRx — Source URL", item["url"])

def official_addons():
    xbmc.executebuiltin("ActivateWindow(addonbrowser,addons://all/)")


def manage_repositories():
    try:
        installed = repositories(EXEC)
    except Exception as exc:
        D.ok("AIRx", "Could not read Kodi's installed repository list.\n" + str(exc)[:200])
        return
    if not installed:
        D.ok("AIRx", "No third-party repositories are installed yet. Use Find Repositories on GitHub or Install ZIP from URL.")
        return
    options = []
    for item in installed:
        state = "Enabled" if item.get("enabled") else "Disabled"
        broken = "  • BROKEN" if item.get("broken") else ""
        options.append(str(item.get("name") or item.get("addonid")) +
                       "  •  v" + str(item.get("version") or "?") +
                       "  •  " + state + broken)
    selected = D.select("Installed repositories", options)
    if selected < 0:
        return
    item = installed[selected]
    addon_id = item.get("addonid", "")
    actions = ["Browse this repository's add-ons",
               "Enable repository" if not item.get("enabled") else "Disable repository",
               "Open Kodi add-on manager (update / uninstall)",
               "Refresh repository feeds now"]
    action = D.select(str(item.get("name") or addon_id), actions)
    if action == 0:
        xbmc.executebuiltin("ActivateWindow(addonbrowser,addons://" + addon_id + "/)")
    elif action == 1:
        try:
            set_enabled(EXEC, addon_id, not bool(item.get("enabled")))
            xbmc.executebuiltin("UpdateAddonRepos")
            notify("Repository state updated")
        except Exception as exc:
            D.ok("AIRx", "Kodi could not change this repository.\\n" + str(exc)[:200])
    elif action == 2:
        xbmc.executebuiltin("ActivateWindow(addonbrowser)")
    elif action == 3:
        xbmc.executebuiltin("UpdateAddonRepos")
        notify("Repository refresh requested")

def available_addons():
    try:
        available = available_video_addons(EXEC)
    except Exception as exc:
        D.ok("AIRx", "Could not read available repository add-ons. Try Refresh Repository Feeds first.\n" + str(exc)[:200])
        return
    if not available:
        if D.yesno("No available video add-ons listed",
                   "Refresh the installed repository catalogs now? When Kodi finishes, open Available Video Add-ons again."):
            xbmc.executebuiltin("UpdateAddonRepos")
        return
    options = []
    for item in available:
        summary = str(item.get("summary") or item.get("description") or "")[:75]
        options.append(str(item.get("name") or item.get("addonid")) +
                       "  •  v" + str(item.get("version") or "?") +
                       (("  —  " + summary) if summary else ""))
    selected = D.select("Available video add-ons", options)
    if selected < 0:
        return
    item = available[selected]
    addon_id = str(item.get("addonid") or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", addon_id):
        D.ok("AIRx", "Kodi returned an invalid add-on ID.")
        return
    name = str(item.get("name") or addon_id)
    version = str(item.get("version") or "unknown")
    if not D.yesno("Install video add-on?",
                   name + "\n" + addon_id + "  •  v" + version +
                   "\n\nThis installs third-party code from an enabled repository. Continue only if you trust that repository and add-on publisher."):
        return
    xbmc.executebuiltin("InstallAddon(" + addon_id + ")")
    complete_source_install({"addon_id": addon_id, "name": name, "repository": False}, set())

def named_addon_enabled(addon_id):
    # Native Kodi visibility bypasses the filtered video provider list.
    return bool(xbmc.getCondVisibility("System.AddonIsEnabled(" + addon_id + ")") or
                addon_status(EXEC, addon_id)["state"] == "enabled")


def wait_named_addon_enabled(addon_id, seconds):
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Installing", "Waiting for " + addon_id)
    try:
        for tick in range(seconds):
            if monitor.abortRequested() or progress.iscanceled():
                return False
            if named_addon_enabled(addon_id):
                return True
            progress.update(int(100*tick/max(1, seconds)), "Waiting for " + addon_id)
            if monitor.waitForAbort(1):
                return False
        return named_addon_enabled(addon_id)
    finally:
        progress.close()


def install_named_media_addon(addon_id):
    # Only these explicitly supported publishers/IDs are accepted.
    sources = {
        ELEMENTUM_ID: ("Elementum", "repository.elementumorg",
            "https://github.com/ElementumOrg/repository.elementumorg/releases/download/v0.0.9/repository.elementumorg-0.0.9.zip"),
        GAIA: ("Gaia", "repository.gaia.core",
            "https://raw.githubusercontent.com/gaiakodi/gaiamain/1fa81040fa7bcda8997842105e0ff734f5fe1a06/repository.gaia.core/repository.gaia.core-8.0.0.zip")
    }
    if addon_id not in sources:
        return False
    name, repo_id, repo_url = sources[addon_id]
    if named_addon_enabled(addon_id):
        D.ok("AIRx — " + name, name + " is already enabled. Open its full menu.")
        return True
    notice = ("Install or enable " + name + " using its publisher's repository? "
              "Kodi will install required dependencies. Only install trusted code and use authorized media.")
    if addon_id == ELEMENTUM_ID:
        notice += "\nElementum uses peer-to-peer transfers; your IP may be visible to peers and your device may upload data."
    if not D.yesno("Install " + name + "?", notice):
        return False
    try:
        if addon_status(EXEC, addon_id)["state"] == "disabled" or (xbmc.getCondVisibility("System.HasAddon(" + addon_id + ")") and addon_status(EXEC, addon_id)["state"] != "broken"):
            set_enabled(EXEC, addon_id, True)
            if wait_named_addon_enabled(addon_id, 15):
                if addon_id == ELEMENTUM_ID:
                    apply_default_once(xbmcaddon.Addon, PROFILE)
                return True
        if not named_addon_enabled(repo_id):
            if addon_status(EXEC, repo_id)["state"] == "disabled" or xbmc.getCondVisibility("System.HasAddon(" + repo_id + ")"):
                set_enabled(EXEC, repo_id, True)
            else:
                if not download_and_install(repo_url, expected_repository=repo_id):
                    D.ok("AIRx — " + name, "Repository installation was not confirmed. Retry after checking Kodi's installation notification.")
                    return False
        if not wait_named_addon_enabled(repo_id, 30):
            D.ok("AIRx — " + name, "Repository is not enabled.")
            return False
        xbmc.executebuiltin("UpdateAddonRepos")
        monitor = xbmc.Monitor()
        progress = xbmcgui.DialogProgress()
        progress.create("AIRx — Repository", "Discovering " + name + " in Kodi's repository catalog")
        try:
            for tick in range(60):
                if progress.iscanceled() or monitor.abortRequested():
                    return False
                if addon_id in available_ids() or named_addon_enabled(addon_id):
                    break
                progress.update(int(tick*100/60), "Refreshing " + name + " repository")
                if monitor.waitForAbort(1):
                    return False
        finally:
            progress.close()
        if not named_addon_enabled(addon_id):
            # Only install the selected add-on, never unrelated newly indexed packages.
            xbmc.executebuiltin("InstallAddon(" + addon_id + ")")
            if not wait_named_addon_enabled(addon_id, 120):
                D.ok("AIRx — " + name, "Installation not confirmed. Kodi may still be installing dependencies, or the repository may be unavailable. Reopen this menu to check or retry.")
                return False
        if addon_id == ELEMENTUM_ID:
            apply_default_once(xbmcaddon.Addon, PROFILE)
        D.ok("AIRx — " + name, "Installed and enabled. Open the full menu to complete any first-time setup.")
        return True
    except Exception as exc:
        D.ok("AIRx — " + name, "Installation failed: " + str(exc)[:220])
        return False


def elementum_hub():
    status = elementum_status(EXEC)
    state = status["state"]
    can_open = named_addon_enabled(ELEMENTUM_ID)
    if state == "unknown":
        # A filtered or unsupported JSON-RPC response is not proof of absence.
        try:
            can_open = bool(xbmcaddon.Addon(ELEMENTUM_ID).getAddonInfo("id") == ELEMENTUM_ID)
        except Exception:
            pass
    if can_open:
        for label, path in (("OPEN FULL ELEMENTUM", ELEMENTUM_ROOT),
                            ("ELEMENTUM MOVIES", ELEMENTUM_ROOT + "movies/"),
                            ("ELEMENTUM TV SERIES", ELEMENTUM_ROOT + "shows/")):
            item = xbmcgui.ListItem(label=label)
            item.setArt({"icon": "DefaultFolder.png"})
            xbmcplugin.addDirectoryItem(HANDLE, path, item, True)
        folder("ELEMENTUM SETTINGS / TRAKT / OVERLAY", "elementum_settings")
    folder("INSTALLATION STATUS: " + state.upper(), "elementum_repair")
    folder("INSTALL / ENABLE ELEMENTUM", "install_elementum")
    folder("REPAIR / ENABLE ELEMENTUM", "elementum_repair")
    finish()


def elementum_repair():
    status = elementum_status(EXEC)
    state = status["state"]
    detail = "Kodi reports: " + state + (" • v" + status["version"] if status["version"] else "")
    if status.get("reason"):
        detail += "\n" + status["reason"][:200]
    if state == "disabled":
        if D.yesno("Elementum disabled", detail + "\nEnable the existing add-on?"):
            try:
                set_enabled(EXEC, ELEMENTUM_ID, True)
                apply_default_once(xbmcaddon.Addon, PROFILE)
            except Exception as exc:
                D.ok("AIRx — Elementum", str(exc)[:200])
    elif state == "enabled":
        D.ok("AIRx — Elementum", detail + "\nOpen Full Elementum to use its original interface. Check Trakt authorization in its settings.")
    else:
        # Do not reinstall, uninstall or erase the add-on profile automatically.
        action = D.select(detail, ["Refresh Kodi repository catalogs",
                          "Request Elementum install from enabled repositories",
                          "Inspect official Elementum repository ZIP",
                          "Open Elementum settings (if installed)"])
        if action == 0:
            xbmc.executebuiltin("UpdateAddonRepos")
            notify("Repository refresh requested. Reopen this menu when complete.")
        elif action == 1 and D.yesno("Install / repair Elementum?", "Request Kodi to install the add-on from a trusted enabled repository. Existing user data is not intentionally removed."):
            xbmc.executebuiltin("InstallAddon(" + ELEMENTUM_ID + ")")
            monitor = xbmc.Monitor()
            for _ in range(30):
                if monitor.waitForAbort(1):
                    break
                if elementum_status(EXEC)["state"] == "enabled":
                    apply_default_once(xbmcaddon.Addon, PROFILE)
                    break
            D.ok("AIRx — Elementum", "Current status: " + elementum_status(EXEC)["state"])
        elif action == 2:
            url = next(url for name, url in TEST_SOURCE_PRESETS if name == "Elementum Repository")
            if D.yesno("Inspect official repository?", url + "\nOnly install trusted code and use media you are authorized to access."):
                handle_source_url(url)
        elif action == 3:
            elementum_settings_menu()


def gaia_hub():
    status = addon_status(EXEC, GAIA)
    state = status["state"]
    can_open = named_addon_enabled(GAIA)
    if state == "unknown":
        try:
            can_open = xbmcaddon.Addon(GAIA).getAddonInfo("id") == GAIA
        except Exception:
            pass
    if can_open:
        item = xbmcgui.ListItem(label="OPEN FULL GAIA — MOVIES / SHOWS")
        item.setArt({"icon": "DefaultFolder.png"})
        xbmcplugin.addDirectoryItem(HANDLE, GAIA_ROOT, item, True)
    folder("GAIA SETTINGS / TRAKT / DISPLAY", "gaia_settings")
    folder("INSTALLATION STATUS: " + state.upper(), "gaia_repair")
    folder("INSTALL / ENABLE GAIA", "install_gaia")
    folder("REPAIR / ENABLE GAIA", "gaia_repair")
    finish()


def gaia_repair():
    status = addon_status(EXEC, GAIA)
    state = status["state"]
    detail = "Gaia status: " + state + (" • v" + status["version"] if status["version"] else "")
    if status.get("reason"):
        detail += "\n" + status["reason"][:200]
    if state == "disabled":
        if D.yesno("Enable Gaia?", detail):
            try:
                set_enabled(EXEC, GAIA, True)
            except Exception as exc:
                D.ok("AIRx — Gaia", str(exc)[:200])
        return
    choices = ["Refresh repository catalogs", "Inspect Gaia repository", "Open Gaia settings (if installed)", "Install Gaia from enabled repositories"]
    action = D.select(detail, choices)
    if action == 0:
        xbmc.executebuiltin("UpdateAddonRepos")
        notify("Repository refresh requested")
    elif action == 1:
        url = next(url for name, url in TEST_SOURCE_PRESETS if name == "Gaia")
        if D.yesno("Inspect Gaia repository?", url + "\nInstall only trusted code and access authorized media."):
            handle_source_url(url)
    elif action == 2:
        configure_addon(GAIA)
    elif action == 3 and D.yesno("Install / repair Gaia?", "Request installation from a trusted enabled repository. Gaia may require its own first-time setup and dependencies. Existing settings are not intentionally removed."):
        xbmc.executebuiltin("InstallAddon(" + GAIA + ")")
        monitor = xbmc.Monitor()
        for _ in range(30):
            if monitor.waitForAbort(1) or addon_status(EXEC, GAIA)["state"] == "enabled":
                break
        D.ok("AIRx — Gaia", "Current status: " + addon_status(EXEC, GAIA)["state"])


def configure_addon(addon_id):
    try:
        if addon_id == ELEMENTUM_ID:
            apply_default_once(xbmcaddon.Addon, PROFILE)
        xbmcaddon.Addon(addon_id).openSettings()
    except Exception as exc:
        D.ok("AIRx — Add-on Settings", "Could not open configuration.\n" + str(exc)[:180])

def elementum_settings_menu():
    try:
        addon = xbmcaddon.Addon(ELEMENTUM_ID)
    except Exception:
        D.ok("AIRx — Elementum", "Elementum is not installed or available.")
        return
    apply_default_once(xbmcaddon.Addon, PROFILE)
    while not xbmc.Monitor().abortRequested():
        try:
            enabled = overlay_enabled(addon)
            label = "Playback overlay: " + ("ON — turn OFF" if enabled else "OFF — turn ON")
        except Exception:
            enabled = None
            label = "Playback overlay setting unavailable"
        action = D.select("AIRx — Elementum Settings", ["Open Elementum settings", label])
        if action < 0:
            return
        if action == 0:
            configure_addon(ELEMENTUM_ID)
            addon = xbmcaddon.Addon(ELEMENTUM_ID)
        elif action == 1 and enabled is not None:
            try:
                set_overlay(addon, not enabled)
                record_overlay_choice(PROFILE)
                notify("Elementum playback overlay " + ("OFF" if enabled else "ON"))
            except Exception as exc:
                D.ok("AIRx — Elementum", str(exc)[:200])

def manage_addons():
    try:
        installed = addons(EXEC)
    except Exception as exc:
        D.ok("AIRx", "Could not read installed video add-ons.\n" + str(exc)[:200])
        return
    if not installed:
        D.ok("AIRx", "No installed video add-ons were found.")
        return
    options = []
    for item in installed:
        state = "Enabled" if item.get("enabled") else "Disabled"
        options.append(str(item.get("name") or item.get("addonid")) +
                       "  •  v" + str(item.get("version") or "?") + "  •  " + state)
    selected = D.select("Installed video add-ons", options)
    if selected < 0:
        return
    item = installed[selected]
    addon_id = item.get("addonid", "")
    while not xbmc.Monitor().abortRequested():
        actions = ["Configure add-on", "Enable add-on" if not item.get("enabled") else "Disable add-on",
                   "Open Kodi add-on manager"]
        if addon_id == ELEMENTUM_ID:
            actions.append("Elementum playback overlay")
        action = D.select(str(item.get("name") or addon_id), actions)
        if action < 0:
            return
        if action == 0:
            configure_addon(addon_id)
        elif action == 1:
            try:
                set_enabled(EXEC, addon_id, not bool(item.get("enabled")))
                item["enabled"] = not bool(item.get("enabled"))
                notify("Add-on state updated")
            except Exception as exc:
                D.ok("AIRx", "Kodi could not change this add-on.\n" + str(exc)[:200])
        elif action == 2:
            xbmc.executebuiltin("ActivateWindow(addonbrowser)")
            return
        elif action == 3:
            elementum_settings_menu()

def manage_sources():
    try:
        sources = media_sources(EXEC, "video")
    except Exception as exc:
        D.ok("AIRx", "Could not read Kodi video sources.\n" + str(exc)[:200])
        return
    options = [str(item.get("label") or "Unnamed source") + "  —  " +
               str(item.get("file") or "") for item in sources]
    options.extend(["＋  Add a media / network source", "⚙  Open Kodi source manager"])
    selected = D.select("Video media sources", options)
    if selected < 0:
        return
    if selected >= len(sources):
        add_source()
    else:
        xbmc.executebuiltin("ActivateWindow(filemanager)")

def add_source():
    D.ok("AIRx", "Kodi's native source picker will open. Choose Add videos, browse a network location or enter a network path, then save the source. AIRx will list it here.")
    xbmc.executebuiltin("ActivateWindow(filemanager,add)")


def refresh(automatic=False):
    try:
        enabled = providers(EXEC)
    except Exception:
        enabled = {}
    data = read_cache()
    sources = [source for source in _internet_sources(data) if source.get("enabled", True)]
    skipped = [ident for ident in enabled if not supports_background_index(ident)]
    ids = [ident for ident in enabled if supports_background_index(ident)]
    if automatic:
        now = time.time()
        if now - float(data.get("_last_auto_attempt", 0) or 0) < 6*3600:
            return
        def due(source):
            try:
                import calendar
                return now-calendar.timegm(time.strptime(source.get("last_checked",""), "%Y-%m-%d %H:%M UTC")) >= 24*3600
            except (ValueError, TypeError):
                return True
        sources = [source for source in sources if due(source)]
        checked = data.get("_addon_checked", {})
        ids = [ident for ident in ids if now-float(checked.get(ident, 0) or 0) >= 24*3600]
        if not ids and not sources:
            return
        data["_last_auto_attempt"] = now
        write_cache(data)
    if not ids and not sources:
        if not automatic:
            D.ok("AIRx", "No sources available for background scanning. Interactive add-ons remain available in the native video add-ons browser.")
        return
    total_tasks = len(ids) + len(sources)
    if not automatic and not D.yesno("Refresh all entertainment feeds",
                   "AIRx will scan " + str(len(ids)) + " Kodi video add-ons and " +
                   str(len(sources)) + " saved internet playlists and their configured TV guides. Continue?"):
        return
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Refreshing Library", "Preparing source scan...")
    done = 0
    failed = 0
    failures = []
    total_items = 0
    epg_updated = 0
    epg_failed = 0
    try:
        tasks = [("addon", ident, enabled[ident]) for ident in ids]
        tasks += [("feed", source["id"], source.get("name") or source["url"]) for source in sources]
        for i, (kind, ident, label) in enumerate(tasks):
            if monitor.abortRequested() or progress.iscanceled():
                break
            progress.update(int(i * 100 / max(1, total_tasks)), "Scanning " + str(label)[:80])
            try:
                if kind == "addon":
                    rows = index_provider(EXEC, ident,
                        lambda: monitor.abortRequested() or progress.iscanceled())
                    if rows is None:
                        break
                else:
                    source = next(item for item in sources if item["id"] == ident)
                    rows, final_url, detected_epg = load_media_feed_details(source["url"])
                    if source.get("country_filter") == "us":
                        rows = filter_us_rows(rows, include_untagged=source.get("include_untagged", False))
                    if source.get("include_untagged") and final_url == "https://iptv-org.github.io/iptv/countries/us.m3u":
                        rows = [dict(r, country="US") if r.get("is_live") and not r.get("country") else r for r in rows]
                    source["url"] = final_url
                    source["playlist_epg_url"] = detected_epg or source.get("playlist_epg_url", "")
                    if not source.get("epg_manual"):
                        source["epg_url"] = source["playlist_epg_url"]
                    source["last_count"] = len(rows)
                    source["last_checked"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
                    if source.get("epg_url"):
                        progress.update(int(i * 100 / max(1, total_tasks)),
                                        "Loading TV guide: " + str(label)[:70])
                        if _refresh_source_guide(data, source):
                            epg_updated += 1
                        else:
                            epg_failed += 1
                if not rows and data.get(ident):
                    failed += 1
                    failures.append(str(label)[:60] + ": empty listing; previous titles kept")
                    continue
                data[ident] = rows
                if kind == "addon":
                    data.setdefault("_addon_checked", {})[ident] = time.time()
                total_items += len(rows)
                done += 1
            except Exception as exc:
                failed += 1
                failures.append(str(label)[:60] + ": " + str(exc)[:120])
        data["_internet_sources"] = _internet_sources(data)
        write_cache(data)
    except Exception as exc:
        D.ok("AIRx", "Library refresh could not be saved.\n" + str(exc)[:220])
    finally:
        progress.close()
    if automatic:
        notify("Library update: " + str(done) + " sources checked; " + str(failed) + " unavailable")
        return
    D.ok("AIRx — Library Refresh",
         "Sources scanned: " + str(done) + "\nPlayable entries indexed: " +
         str(total_items) + "\nSources unavailable: " + str(failed) +
         "\nInteractive add-ons skipped: " + str(len(skipped)) +
         "\nTV guides updated: " + str(epg_updated) +
         "\nTV guides unavailable: " + str(epg_failed) + ("\n\n" + "\n".join(failures[:8]) if failures else "") +
         "\n\nSome providers limit what they expose. Streams may be region-restricted or unavailable.")

def catalog():
    data = read_cache()
    try:
        enabled = set(providers(EXEC))
    except Exception:
        enabled = set()
    enabled.update(source["id"] for source in _internet_sources(data) if source.get("enabled", True))
    groups = merge(data, enabled)
    favorites = set(data.get("_favorites", []))
    updated = set(favorites)
    for g in groups:
        aliases = set(g.get("_previous_ids", []))
        if aliases & favorites:
            updated.difference_update(aliases)
            updated.add(group_id(g))
    if updated != favorites:
        data["_favorites"] = sorted(updated)
        try:
            write_cache(data)
        except Exception:
            pass
    # Keep saved data intact; omit the dedicated music collection from AIRx browsing.
    return [g for g in groups if g.get("category") != "Music & Concerts"]

def favorite_view(items):
    """Store the visible selection scope separately from the catalog."""
    keys = [group_id(item) for item in items]
    token = hashlib.sha256(json.dumps(keys).encode("utf-8")).hexdigest()
    os.makedirs(PROFILE, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=PROFILE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"token": token, "keys": keys}, stream)
        os.replace(tmp, os.path.join(PROFILE, "favorite_view.json"))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return token


def favorite_candidates(view=""):
    groups = catalog()
    if not view:
        return groups
    try:
        with open(os.path.join(PROFILE, "favorite_view.json"), encoding="utf-8") as stream:
            stored = json.load(stream)
        if stored.get("token") != view:
            return None
        lookup = {group_id(item): item for item in groups}
        return [lookup[key] for key in stored.get("keys", []) if key in lookup]
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def change_favorites(keys, remove=False):
    data = read_cache()
    favorites = set(data.get("_favorites", []))
    before = len(favorites)
    if remove:
        favorites.difference_update(keys)
    else:
        favorites.update(keys)
    data["_favorites"] = sorted(favorites)
    write_cache(data)
    return abs(len(favorites) - before)


def bulk_favorites(view="", initial=""):
    items = favorite_candidates(view)
    if items is None:
        D.ok("AIRx — Favorites", "This list changed. Reopen the category and try again.")
        return
    if not items:
        notify("No indexed titles in this selection.")
        return
    favorites = set(read_cache().get("_favorites", []))
    mode = D.select("AIRx — Bulk Favorites", [
        "Select multiple to add", "Add all " + str(len(items)) + " to Favorites",
        "Select favorites to remove", "Remove all favorites in this list"])
    if mode < 0:
        return
    remove = mode in (2, 3)
    candidates = [item for item in items if (group_id(item) in favorites) == remove]
    if not candidates:
        notify("No additional changes needed.")
        return
    if mode in (1, 3):
        if not D.yesno("AIRx — Bulk Favorites",
                       ("Remove " if remove else "Add ") + str(len(candidates)) +
                       " titles " + ("from" if remove else "to") + " Favorites?"):
            return
        keys = [group_id(item) for item in candidates]
    else:
        if len(candidates) > 2000:
            D.ok("AIRx — Favorites", "This list is too large for individual selection. Open a smaller category or search, or use Add All.")
            return
        labels = [item["title"] + (" (" + str(item["year"]) + ")" if item.get("year") else "") for item in candidates]
        preselected = [i for i, item in enumerate(candidates) if group_id(item) == initial]
        selected = D.multiselect("Choose titles — OK to save", labels, preselect=preselected)
        if selected is None or not selected:
            return
        keys = [group_id(candidates[i]) for i in selected if 0 <= i < len(candidates)]
    count = change_favorites(keys, remove=remove)
    notify(str(count) + (" removed from Favorites" if remove else " added to Favorites"))


def show(items):
    page = max(0, int(ARGS.get("page", ["0"])[0]))
    size = 500
    visible = items[page*size:(page+1)*size]
    action = ARGS.get("action", ["all"])[0]
    params = {k:v[0] for k,v in ARGS.items() if k not in ("action","page") and v}
    if page:
        folder("PREVIOUS PAGE", action, page=page-1, **params)
    if (page+1)*size < len(items) and action in ("all","browse_everything","media_folder","category","simple_favorites","favorites"):
        folder("NEXT PAGE — " + str(len(items)) + " total", action, page=page+1, **params)
    view = favorite_view(visible) if visible else ""
    if visible:
        folder("★  SELECT MULTIPLE FAVORITES", "bulk_favorites", view=view)
    favorites = set(read_cache().get("_favorites", []))
    for item in visible:
        label = item["title"] + ((" (" + str(item["year"]) + ")") if item.get("year") else "")
        label += "   • " + str(len(item["sources"])) + " source(s)"
        if is_live_channel(item):
            source = item["sources"][0] if item.get("sources") else {}
            details = [str(source.get("country") or "").strip(), str(source.get("genre") or "").strip()]
            details = [value for value in details if value]
            if details:
                label += "   • " + " / ".join(details[:2])
        key = group_id(item)
        entry = xbmcgui.ListItem(label=("★ " if key in favorites else "") + label)
        entry.setArt({"icon": "DefaultFolder.png"})
        menu = [("AIRx — Select multiple favorites", "RunPlugin(" + route("bulk_favorites_context", view=view, initial=key) + ")")]
        if is_live_channel(item):
            menu.append(("AIRx — View channel schedule", "RunPlugin(" + route("channel_schedule_context", key=key) + ")"))
            if key in favorites:
                menu.append(("AIRx — Choose playback source", "RunPlugin(" + route("choose_channel_source", key=key) + ")"))
        entry.addContextMenuItems(menu)
        xbmcplugin.addDirectoryItem(HANDLE, route("cable_watch" if is_live_channel(item) and key in favorites else "play_options", key=key), entry, True)
    if not items:
        notify("No indexed video titles yet — add a source using M3U OR URL")
    finish()

def play_options(key):
    groups = catalog()
    item = next((g for g in groups if group_id(g) == key), None)
    if not item:
        return
    sources = item["sources"]
    try:
        names = providers(EXEC)
    except Exception:
        names = {}
    for saved in _internet_sources():
        names[saved["id"]] = saved.get("name") or saved["url"]
    options = [names.get(source["provider"], source["provider"]) for source in sources]
    data = read_cache()
    favorites = set(data.get("_favorites", []))
    is_favorite = group_id(item) in favorites
    options.append("Remove from Favorites" if is_favorite else "Add to Favorites")
    selected = D.select("Choose a source for " + item["title"], options)
    if selected < 0:
        return
    if selected == len(sources):
        if is_favorite:
            favorites.discard(group_id(item))
        else:
            favorites.add(group_id(item))
        data["_favorites"] = sorted(favorites)
        write_cache(data)
        notify("Favorites updated")
        return
    source = sources[selected]
    if is_favorite and is_live_channel(item):
        cable_watch(key, source)
        return
    clear_session()
    path = source.get("file", "")
    if not source_allowed(source.get("provider", ""), path, "file"):
        D.ok("AIRx", "This item does not have a supported playback address.")
        return
    if source.get("browse_only") and elementum_series_folder(path):
        xbmc.executebuiltin("ActivateWindow(videos," + path + ",return)")
        return
    xbmc.Player().play(path)


def available_ids():
    try:
        return {a.get("addonid") for a in available_video_addons(EXEC)}
    except Exception:
        return set()


def wait_for_source(ident, repository=False, seconds=45):
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Installing source", "Waiting for Kodi to finish installation...")
    try:
        for tick in range(seconds):
            if progress.iscanceled() or monitor.abortRequested():
                return False
            try:
                if repository:
                    ready = any(a.get("addonid") == ident and a.get("enabled") for a in repositories(EXEC))
                else:
                    ready = ident in providers(EXEC)
                if ready:
                    return True
            except Exception:
                pass
            progress.update(int(100*tick/max(1, seconds)), "Waiting for " + ident)
            if monitor.waitForAbort(1):
                return False
        return False
    finally:
        progress.close()


def index_selected_sources(ids):
    data = read_cache()
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Updating combined library", "Reading accessible video listings...")
    errors = []
    try:
        for i, ident in enumerate(ids):
            if progress.iscanceled() or monitor.abortRequested():
                break
            progress.update(int(i*100/max(1,len(ids))), str(ident))
            try:
                if not supports_background_index(ident):
                    errors.append(ident + ": manual browsing only; unattended scan skipped")
                    continue
                rows = index_provider(EXEC, ident, lambda: progress.iscanceled() or monitor.abortRequested())
                if rows is None:
                    break
                if not rows:
                    errors.append(ident + ": no playable listings exposed")
                    continue
                data[ident] = rows
                data.setdefault("_addon_checked", {})[ident] = time.time()
                write_cache(data)
            except Exception as exc:
                errors.append(ident + ": " + str(exc)[:120])
    finally:
        progress.close()
    if errors:
        D.ok("AIRx — Source results", "\n".join(errors[:8]))
    return catalog()


def complete_source_install(details, before):
    ident = details["addon_id"]
    if not wait_for_source(ident, details.get("repository", False)):
        D.ok("AIRx — Installation", "Installation not confirmed. Check Installed Repositories / Video Add-ons for dependency, compatibility or permission errors.")
        return
    if not details.get("repository", False):
        index_selected_sources([ident])
        return
    xbmc.executebuiltin("UpdateAddonRepos")
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Discovering add-ons", "Reading repository catalog...")
    candidates = []
    try:
        for tick in range(30):
            if progress.iscanceled() or monitor.abortRequested():
                return
            try:
                available = available_video_addons(EXEC)
                candidates = [a for a in available if a.get("addonid") not in before and not a.get("broken")]
                if candidates:
                    break
            except Exception:
                pass
            progress.update(int(tick*100/30), "Waiting for repository catalog")
            if monitor.waitForAbort(1):
                return
    finally:
        progress.close()
    if not candidates:
        D.ok("AIRx — Repository installed", "No newly available video add-ons were detected. The repository may already be indexed, still refreshing, or incompatible. Choose Available Video Add-ons or browse the installed repository.")
        return
    candidates = candidates[:100]
    ids = list(dict.fromkeys(a["addonid"] for a in candidates if re.fullmatch(r"plugin\.video\.[A-Za-z0-9._-]+", str(a.get("addonid") or ""))))
    if not ids or not D.yesno("Install and index newly available add-ons?", "\n".join(ids[:15]) + ("\n... and " + str(len(ids)-15) + " more" if len(ids)>15 else "") + "\n\nInstall these newly discovered packages and dependencies only if you trust all their publishers and have permission to access their content."):
        return
    installed = []
    for aid in ids:
        xbmc.executebuiltin("InstallAddon(" + aid + ")")
        if wait_for_source(aid):
            installed.append(aid)
        else:
            D.ok("AIRx", aid + ": installation not confirmed.")
    if installed:
        index_selected_sources(installed)


def handle_source_url(value):
    try:
        kind, value = classify_input(value)
        if kind == "playlist":
            rows, final_url, epg = load_media_feed_details(value)
            add_playlist_source(rows, final_url, epg)
        elif kind == "guide":
            data = read_cache()
            sources = _internet_sources(data)
            if not sources:
                D.ok("AIRx", "Add a channel playlist before attaching a TV guide.")
                return
            i = D.select("Attach XMLTV guide to playlist", [s.get("name") or s["url"] for s in sources])
            if i >= 0:
                sources[i]["epg_url"] = value
                sources[i]["epg_manual"] = True
                data["_internet_sources"] = sources
                ok = _refresh_source_guide(data, sources[i])
                write_cache(data)
                if not ok:
                    D.ok("AIRx", sources[i].get("epg_error") or "Guide unavailable.")
                else:
                    show_live_tv_guide([g for g in catalog() if g.get("category") == "Live TV"])
        elif kind == "zip":
            download_and_install(value)
        elif kind == "github":
            install_github_repository(parse_repository_url(value))
        elif kind == "website":
            raw, final, _ = read_url(value)
            if raw.lstrip().upper().startswith(b"#EXTM3U"):
                rows, final_url, epg = load_media_feed_details(final)
                add_playlist_source(rows, final_url, epg)
                return
            links = website_zip_links(raw, final)
            if links:
                i = 0 if len(links) == 1 else D.select("Select source ZIP", [urlsplit(u).path.rsplit("/",1)[-1] for u in links])
                if i >= 0:
                    download_and_install(links[i])
                return
            found = inspect_website(final)
            i = 0 if len(found) == 1 else D.select("Choose compatible source", [a.get("name") or a["addon_id"] for a in found])
            if i >= 0:
                download_and_install(found[i]["zip_url"])
        else:
            D.ok("AIRx", "Enter a title or a supported source URL.")
    except Exception as exc:
        D.ok("AIRx — Source discovery", str(exc)[:300])


def universal_search():
    selected = D.select("AIRx — SMART SEARCH", ["Search Movies, Series & Channels", "Discover Internet Sources", "WORLD SOURCE HUNTER — US TV, Movies & Series", "Enter Source URL", "Refresh All Saved Sources"])
    if selected < 0:
        return
    if selected == 1:
        discover_internet_sources()
        return
    if selected == 2:
        world_source_hunter()
        return
    if selected == 3:
        value = D.input("Repository, ZIP, playlist or TV guide URL", defaultt="https://")
        if value and value.strip() != "https://":
            handle_source_url(value)
        return
    if selected == 4:
        refresh()
        return
    query = D.input("Search movies, series, channels or enter a source URL")
    if not query or not query.strip():
        return
    try:
        kind, value = classify_input(query)
    except ValueError as exc:
        D.ok("AIRx", str(exc))
        return
    if kind != "title":
        handle_source_url(value)
        return
    items = search(catalog(), value)
    if not items:
        try:
            enabled = list(providers(EXEC))
        except Exception:
            enabled = []
        if enabled and D.yesno("No indexed matches", "Refresh accessible listings from all enabled video add-ons now?"):
            items = search(index_selected_sources(enabled), value)
    show(items)



def discover_internet_sources():
    selected = D.select("AIRx — Discover Internet Sources", [
        "Find compatible repositories automatically",
        "Browse official Kodi video add-ons",
        "Add free public Live TV directory",
        "Search GitHub by name",
        "Enter a website or repository URL"])
    if selected == 0:
        featured_repositories()
    elif selected == 1:
        official_addons()
    elif selected == 2:
        add_public_tv()
    elif selected == 3:
        github_search()
    elif selected == 4:
        value = D.input("Website, ZIP or source URL", defaultt="https://")
        if value and value.strip() != "https://":
            handle_source_url(value)


def cable_channels(channel_items=None):
    if channel_items is not None:
        return guide_lineup(sorted_channels(channel_items))
    data = read_cache()
    return favorite_lineup(sorted_channels(catalog()), data.get("_favorites", []))


def show_live_favorites(items=None):
    favorites = set(read_cache().get("_favorites", []))
    items = sorted_channels(items if items is not None else catalog())
    items = [item for item in items if is_live_channel(item) and group_id(item) in favorites]
    if not items:
        D.ok("AIRx — Favorites", "Add Live TV channels to Favorites to start Cable Mode.")
        finish()
        return
    folder("▶  WATCH FAVORITES — CABLE MODE", "cable_watch")
    folder("▣  SMART FAVORITES TV GUIDE", "favorite_guide")
    show(items)


def cable_watch(key="", preferred=None, channel_items=None, guide_origin=None, guide_data=None):
    lineup = cable_channels(channel_items)
    if not lineup:
        D.ok("AIRx — Cable Mode", "No playable favorite channels are available.")
        return
    if not key:
        key = last_channel()
    if not any(row["key"] == key for row in lineup):
        key = lineup[0]["key"]
    if preferred:
        for row in lineup:
            if row["key"] == key and source_allowed(preferred.get("provider",""), preferred.get("file",""), "file"):
                row["path"] = preferred["file"]
                row["paths"] = [preferred["file"]] + [p for p in row.get("paths", []) if p != preferred["file"]]
                break
    # Start with the selected channel and its neighbours, not all seven-day schedules.
    lookup_items = channel_items if channel_items is not None else catalog()
    lookup = {group_id(item): item for item in lookup_items if is_live_channel(item)}
    selected = next(i for i,row in enumerate(lineup) if row["key"] == key)
    set_tuning_label(lineup[selected]["title"])
    try:
        data = guide_data if isinstance(guide_data, dict) else read_cache()
        if "_guide_view" not in data:
            allowed = {s["id"] for s in _internet_sources(data)+standalone_guides(data) if s.get("enabled", True)}
            data["_guide_view"] = {k:v for k,v in read_guide_cache().items() if k in allowed}
        for index in set((selected, (selected-1)%len(lineup), (selected+1)%len(lineup))):
            row = lineup[index]
            item = lookup.get(row["key"])
            if item:
                current, upcoming = now_next(_programmes_for_item(item, data))
                row["programmes"] = [p for p in (current, upcoming) if p]
        start_cable(lineup, key, guide_origin=guide_origin)
    except Exception:
        set_tuning_label("")
        raise
    finish()




def attach_discovered_guide(url, title):
    if D.yesno("Add shared XMLTV guide?", "Use this guide for matching channel IDs and unambiguous channel names across enabled sources?"):
        if add_shared_guide(url, title):
            notify("TV guide added")
        else:
            D.ok("AIRx — TV Guide", "Guide saved, but schedule data is unavailable. Existing listings are retained.")

def import_hunter_playlist(item):
    rows, final_url, epg = load_media_feed_details(item["url"])
    counts = playlist_counts(rows)
    trusted_us = final_url == "https://iptv-org.github.io/iptv/countries/us.m3u"
    chosen_rows = filter_us_rows(rows, trusted_us)
    if not chosen_rows:
        D.ok("AIRx", "No US-matched channels or video titles were found.")
        return
    if not D.yesno("Add source and all matching content?",
        str(item.get("repo") or item.get("title") or final_url) + "\n" +
        str(len(chosen_rows)) + " entries: US-matched live channels plus movies and series.\n"
        "Unknown country tags are not verified. Continue only for authorized sources."):
        return
    _add_feed_url(final_url, name="GitHub: " + str(item.get("repo") or item.get("title") or "Playlist"),
                  rows=chosen_rows, final_url=final_url, epg_url=epg,
                  country_filter="us", include_untagged=trusted_us)

def process_hunter_item(item):
    kind = item.get("kind")
    if kind == "playlist":
        import_hunter_playlist(item)
    elif kind == "guide":
        attach_discovered_guide(item["url"], item.get("title") or "GitHub XMLTV")
    elif kind == "zip":
        if D.yesno("Inspect and install this ZIP?", str(item.get("repo") or "") + "\n" +
                   str(item.get("path") or item.get("url")) +
                   "\n\nThis is third-party code. Install only if you trust its publisher and have rights to its content."):
            download_and_install(item["url"])
    elif kind == "addon_manifest":
        repo_name = item.get("repo")
        if repo_name:
            install_github_repository(repo_name, item.get("addon_id") or None)


def show_world_source_results(result):
    items = result.get("items", [])
    if not items:
        D.ok("AIRx — GitHub", "No additional sources found.\n" + "\n".join(result.get("errors", [])[:4]))
        return
    playlists = [i for i in items if i.get("kind") == "playlist"]
    guides = [i for i in items if i.get("kind") == "guide"]
    choice = D.select("AIRx — Discoveries: " + str(len(items)), [
        "Import ALL matching US playlist content and XMLTV guides (" + str(len(playlists)+len(guides)) + " sources)",
        "Review / select individual sources"
    ])
    if choice == 0:
        if not D.yesno("Import all approved feeds?", "Import US-tagged channels and supplied video titles, plus matching guide data, from these sources only if authorized. Unverified live channels are excluded. ZIP/add-on code requires separate approval."):
            return
        progress = xbmcgui.DialogProgress()
        progress.create("AIRx — Importing discoveries", "Reading playlists and schedules")
        done, failed = 0, 0
        monitor = xbmc.Monitor()
        try:
            queue = playlists + guides
            for n,item in enumerate(queue):
                if monitor.abortRequested() or progress.iscanceled():
                    break
                progress.update(int(n*100/max(1,len(queue))), str(item.get("title") or "Source")[:75])
                try:
                    if item["kind"] == "guide":
                        ok = add_shared_guide(item["url"], item.get("title") or "GitHub XMLTV")
                        if not ok:
                            failed += 1
                            continue
                    else:
                        rows, final, epg = load_media_feed_details(item["url"])
                        trusted_us = final == "https://iptv-org.github.io/iptv/countries/us.m3u"
                        filtered = filter_us_rows(rows, include_untagged=trusted_us)
                        if not filtered:
                            continue
                        _add_feed_url(final, name="GitHub: " + str(item.get("repo") or item.get("title")), rows=filtered,
                                      final_url=final, epg_url=epg, country_filter="us", include_untagged=trusted_us)
                    done += 1
                except Exception:
                    failed += 1
        finally:
            progress.close()
        D.ok("AIRx — Import complete", str(done) + " sources imported or updated.\n" + str(failed) + " unavailable.\nContent is already organized; no refresh required.")
    elif choice == 1:
        labels = ["[" + str(item.get("kind","SOURCE")).upper() + "] " + str(item.get("title") or item.get("url"))[:65] + " • " + str(item.get("repo") or "")[:42] for item in items]
        chosen = D.multiselect("Select authorized sources to import", labels)
        if not chosen:
            return
        for index in chosen:
            if not isinstance(index,int) or not 0 <= index < len(items):
                continue
            try:
                process_hunter_item(items[index])
            except Exception as exc:
                D.ok("AIRx — Source discovery", str(exc)[:260])
    elif choice < 0:
        return
    if not FINISHED:
        browse_everything()

def world_source_hunter():
    data = read_cache()
    previous = data.get("_world_source_hunter", {})
    page = int(data.get("_world_source_hunter_page", 1) or 1)
    selected = D.select("AIRx — WORLD SOURCE HUNTER", [
        "Scan ALL categories — US Live TV, Movies, Series, EPG & Kodi",
        "US Live TV / M3U playlists",
        "Movies & TV Series / Video Add-ons",
        "XMLTV / Electronic TV Guides",
        "Kodi Repositories & Video Add-ons",
        "View last scan results",
        "Scan next GitHub results page"])
    category_map = {0:"all", 1:"us_live_tv", 2:"movies_series", 3:"tv_guides", 4:"kodi_addons"}
    if selected < 0:
        return
    if selected == 5:
        if previous:
            show_world_source_results(previous)
        else:
            D.ok("AIRx", "No previous GitHub scan is saved yet.")
        return
    if selected == 6:
        page = min(10, page + 1)
        data["_world_source_hunter_page"] = page
    else:
        page = 1
        data["_world_source_hunter_page"] = 1
    categories = category_map.get(selected, "all")
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — WORLD SOURCE HUNTER", "Searching public GitHub repositories...")
    try:
        result = scan_github_sources(categories, page=page, max_repos=18, max_results=120,
            progress=lambda pct, message: progress.update(pct, message))
    except Exception as exc:
        result = {"items": [], "errors": [str(exc)], "page": page}
    finally:
        progress.close()
    result["scanned_at"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    result["categories"] = categories
    data["_world_source_hunter"] = result
    write_cache(data)
    summary = ("GitHub queries: " + str(len(result.get("queries", []))) +
               "\nRepositories found: " + str(result.get("repositories_found", 0)) +
               "\nRepositories inspected: " + str(result.get("repositories_inspected", 0)) +
               "\nSource files found: " + str(len(result.get("items", []))) +
               "\nResults page: " + str(result.get("page", page)))
    D.ok("AIRx — GitHub scan complete", summary)
    show_world_source_results(result)




def simple_favorites():
    groups = catalog()
    favorites = set(read_cache().get("_favorites", []))
    items = [g for g in groups if group_id(g) in favorites]
    if any(is_live_channel(g) for g in items):
        folder("WATCH FAVORITES — CABLE MODE", "cable_watch")
        folder("SMART FAVORITES TV GUIDE", "favorite_guide")
    show(items)

def browse_everything():
    items = catalog()
    counts = {name:0 for name in ("Movies", "TV Series", "Live TV", "Sports", "Other Video")}
    for item in items:
        counts[media_bucket(item)] += 1
        if is_us_sports(item):
            counts["Sports"] += 1
    for name in ("Movies", "TV Series", "Live TV", "Sports", "Other Video"):
        if name == "Other Video" and not counts[name]:
            continue
        folder(name.upper() + " (" + str(counts[name]) + ")", "media_folder", name=name)
    finish()

def advanced_sources():
    choices = ["Saved playlists & their guides", "Repositories & video add-ons",
               "Refresh saved sources now", "Force Refresh All Guide Metadata", "Elementum Settings / Overlay", "Elementum Status / Repair", "Gaia Settings", "Gaia Status / Repair"]
    actions = [manage_internet_sources, addons_menu, refresh, refresh_guide_data, elementum_settings_menu, elementum_repair, lambda: configure_addon(GAIA), gaia_repair]
    while not xbmc.Monitor().abortRequested():
        selected = D.select("AIRx — Manage Sources", choices)
        if selected < 0:
            return
        actions[selected]()
        if selected not in (4, 5, 6, 7):
            return

def quick_search():
    query = D.input("Quick Search — movie, series, channel (empty = browse all)")
    if not query or not query.strip():
        browse_everything()
        return
    kind, value = classify_input(query)
    if kind != "title":
        handle_source_url(value)
        return
    show(search(catalog(), value))


def simple_source():
    value = D.input("Enter M3U / M3U8, ZIP, website, GitHub or XMLTV URL")
    if value and value.strip():
        handle_source_url(value)


TEST_SOURCE_PRESETS = (
    # The same 15 original presets from the previous personal test build.
    ("The Crew", "https://team-crew.github.io/"),
    ("JewRepo", "https://jewbmx.github.io/"),
    ("Umbrella", "https://umbrellaplug.github.io/"),
    ("SlyGuy", "https://slyguy.uk/"),
    ("Diggz Repository", "https://nebulous42069.github.io/diggz/"),
    ("Forge Releases", "https://silencebob2.github.io/forge-releases/"),
    ("Diggz (TinyURL)", "https://tinyurl.com/diggz123"),
    ("MediaFusion", "https://mhdzumair.github.io/MediaFusion"),
    ("Jacktook", "https://sam-max.github.io/repository.jacktook"),
    ("Unhinged Themes", "https://unhingedthemes.github.io"),
    ("Torus", "https://fanatic75.github.io/Torus/"),
    ("Prism", "https://goldenfreddy0703.github.io/repository.prism"),
    ("Gaia", "https://repo.gaiakodi.com/"),
    ("Red Wizard", "https://repo.redwizard.xyz"),
    ("Free-TV M3U (US filter)", "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8"),
    # Official ElementumOrg repository ZIP; repository only, not auto-installed.
    ("Elementum Repository", "https://github.com/ElementumOrg/repository.elementumorg/releases/download/v0.0.9/repository.elementumorg-0.0.9.zip"),
)

# No Debrid account is needed for these catalog services. Availability varies.
MOVIE_TEST_ADDONS = (
    ("Tubi — free movies and series", "plugin.video.tubitv"),
    ("Fawesome — free movies and series", "plugin.video.fawesome"),
    ("Shout Factory TV — movies and series", "plugin.video.shoutfactorytv"),
    ("Films For Action — documentaries", "plugin.video.filmsforaction"),
)

def movie_test_addons():
    selected = D.select("AIRx — Free Movie and Series Add-ons", [name for name, aid in MOVIE_TEST_ADDONS])
    if selected < 0 or selected >= len(MOVIE_TEST_ADDONS):
        return
    name, aid = MOVIE_TEST_ADDONS[selected]
    try:
        installed = aid in providers(EXEC)
    except Exception:
        installed = False
    if installed:
        if D.yesno("Refresh " + name + "?", "Index accessible listings from the installed add-on into AIRx?"):
            index_selected_sources([aid])
        return
    if D.yesno("Install " + name + "?", "Request installation through Kodi's enabled repositories. No Debrid account is needed. Availability, dependencies and playback are not guaranteed. Install only from a trusted repository."):
        xbmc.executebuiltin("InstallAddon(" + aid + ")")
        complete_source_install({"addon_id": aid, "name": name, "repository": False}, set())


def preloaded_test_sources():
    selected = D.select("AIRx — Preloaded Test Sources", [name for name, url in TEST_SOURCE_PRESETS])
    if selected < 0 or selected >= len(TEST_SOURCE_PRESETS):
        return
    name, url = TEST_SOURCE_PRESETS[selected]
    notice = url + "\n\nUnverified third-party source. Use only authorized content. No code is installed without separate confirmation."
    if name == "Elementum Repository":
        notice += "\n\nElementum uses peer-to-peer transfers. Other peers may see your IP address, and your device may upload data. This adds only the official repository; install the add-on separately and use only content you are authorized to access."
    if D.yesno("Inspect " + name + "?", notice):
        handle_source_url(url)

def add_source_center():
    choices = [
        "Preloaded test sources",
        "Free movie and series add-ons (no Debrid)",
        "Enter source URL — M3U, ZIP, website or XMLTV",
        "Choose ZIP from this device",
        "Add public US Live TV playlist",
        "Manage saved sources"
    ]
    actions = [preloaded_test_sources, movie_test_addons, simple_source, local_zip, add_public_tv, advanced_sources]
    selected = D.select("AIRx — ADD SOURCE", choices)
    if selected >= 0:
        actions[selected]()

def home_tools():
    choices = [
        "AUTO SEARCH GITHUB",
        "QUICK SEARCH",
        "OTHER SOURCE DISCOVERY",
        "ADD-ONS & REPOSITORIES",
        "MORE VIDEO CATEGORIES",
        "MANAGE SOURCES & SETTINGS"
    ]
    actions = [auto_github, quick_search, internet_menu, addons_menu,
               more_video_menu, advanced_sources]
    selected = D.select("AIRx — More Tools", choices)
    if selected >= 0:
        actions[selected]()


def resume_guide():
    origin = take_guide_resume()
    keys = origin.get("keys")
    if not isinstance(keys, list) or not keys:
        return easy_guide()
    valid = {group_id(g):g for g in catalog() if is_live_channel(g)}
    items = [valid[key] for key in keys if isinstance(key, str) and key in valid]
    if not items:
        D.ok("AIRx — TV Guide", "The previous guide view is no longer available.")
        finish()
        return
    show = show_live_tv_guide_list if origin.get("list_view") else show_live_tv_guide
    show(items, str(origin.get("title") or "AIRx SMART TV GUIDE")[:120],
         bool(origin.get("scopes")), initial_key=str(origin.get("selected_key") or ""))


def easy_guide():
    items = [g for g in catalog() if is_live_channel(g)]
    favorites = set(read_cache().get("_favorites", []))
    fav = [g for g in items if group_id(g) in favorites]
    us = [g for g in items if any(is_us_channel(s) for s in g.get("sources", []))]
    show_live_tv_guide(fav or us or items,
        "AIRx SMART TV GUIDE — " + ("FAVORITES" if fav else "US TV" if us else "ALL TV"), allow_scopes=True)

def auto_github():
    # One press scans the next public repository-search page across all categories.
    data = read_cache()
    page = int(data.get("_world_source_hunter_page", 0) or 0) % 10 + 1
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Auto Search GitHub", "Finding public source files...")
    monitor = xbmc.Monitor()
    try:
        result = scan_github_sources("all", page=page, max_repos=18, max_results=120,
             progress=lambda pct, msg: progress.update(pct, msg),
             cancelled=lambda: progress.iscanceled() or monitor.abortRequested())
    finally:
        progress.close()
    previous = data.get("_world_source_hunter", {}).get("items", [])
    combined = {i.get("url"):i for i in previous + result.get("items", []) if i.get("url")}
    result["items"] = list(combined.values())[:1500]
    data["_world_source_hunter_page"] = page
    data["_world_source_hunter"] = result
    write_cache(data)
    show_world_source_results(result)


def dispatch(action):
    if action == "auto_github":
        auto_github()
    elif action == "simple_favorites":
        simple_favorites()
    elif action == "quick_search":
        quick_search()
    elif action == "simple_source":
        simple_source()
    elif action == "add_source_center":
        add_source_center()
    elif action == "home_tools":
        home_tools()
    elif action == "easy_guide":
        easy_guide()
    elif action == "resume_guide":
        resume_guide()
    elif action == "browse_everything":
        browse_everything()
    elif action == "advanced_sources":
        advanced_sources()
    elif action == "setup":
        setup()
    elif action == "internet_menu":
        internet_menu()
    elif action == "featured_repositories":
        featured_repositories()
    elif action == "scan_website":
        scan_website()
    elif action == "add_internet_source":
        add_internet_source()
    elif action == "manage_internet_sources":
        manage_internet_sources()
    elif action == "add_public_tv":
        add_public_tv()
    elif action == "movies_tv_menu":
        movies_tv_menu()
    elif action == "media_folder":
        media_folder(ARGS.get("name", ["Movies"])[0])
    elif action == "install_elementum":
        install_named_media_addon(ELEMENTUM_ID)
        elementum_hub()
    elif action == "install_gaia":
        install_named_media_addon(GAIA)
        gaia_hub()
    elif action == "elementum_hub":
        elementum_hub()
    elif action == "gaia_hub":
        gaia_hub()
    elif action == "gaia_settings":
        configure_addon(GAIA)
        gaia_hub()
    elif action == "gaia_repair":
        gaia_repair()
        gaia_hub()
    elif action == "elementum_settings":
        elementum_settings_menu()
        elementum_hub()
    elif action == "elementum_repair":
        elementum_repair()
        elementum_hub()
    elif action == "more_video_menu":
        more_video_menu()
    elif action == "library_menu":
        library_menu()
    elif action == "addons_menu":
        addons_menu()
    elif action == "live_tv":
        live_tv()
    elif action == "channel_schedule":
        show_channel_schedule(ARGS.get("key", [""])[0])
    elif action == "refresh_guide":
        refresh_guide_data()
    elif action == "official_addons":
        official_addons()
    elif action == "github_search":
        github_search()
    elif action == "manage_repositories":
        manage_repositories()
    elif action == "manage_addons":
        manage_addons()
    elif action == "available_addons":
        available_addons()
    elif action == "manage_sources":
        manage_sources()
    elif action == "add_source":
        add_source()
    elif action == "repo_url":
        url_keyboard()
    elif action == "repo_local":
        local_zip()
    elif action == "refresh":
        refresh()
    elif action == "search":
        universal_search()
    elif action == "world_source_hunter":
        world_source_hunter()
    elif action == "live_favorites":
        show_live_favorites()
    elif action == "favorite_guide":
        favorites = set(read_cache().get("_favorites", []))
        show_live_tv_guide([g for g in catalog() if is_live_channel(g) and group_id(g) in favorites], heading_title="AIRx FAVORITES TV GUIDE", allow_scopes=True)
    elif action == "cable_watch":
        cable_watch(ARGS.get("key", [""])[0])
    elif action == "choose_channel_source":
        play_options(ARGS.get("key", [""])[0])
    elif action == "all":
        items = catalog()
        if items:
            show(items)
        else:
            D.ok("AIRx — All Content Found", "No content has been indexed yet. Use ADD SOURCE or AUTO SEARCH GITHUB, to import content.")
    elif action == "category":
        name = ARGS.get("name", ["Other"])[0]
        show([item for item in catalog() if item.get("category") == name])
    elif action == "favorites":
        favorites = set(read_cache().get("_favorites", []))
        items = [item for item in catalog() if group_id(item) in favorites]
        if items:
            show(items)
        else:
            D.ok("AIRx — Favorites", "Your Favorites list is empty. Select a title and add it to Favorites from its context menu.")
    elif action == "native_video_addons":
        xbmc.executebuiltin("ActivateWindow(videos,addons://sources/video/,return)")
    elif action == "native_files":
        xbmc.executebuiltin("ActivateWindow(filemanager)")
    elif action == "bulk_favorites":
        bulk_favorites(ARGS.get("view", [""])[0])
    elif action == "settings":
        xbmc.executebuiltin("ActivateWindow(settings)")
    elif action == "play_options":
        play_options(ARGS.get("key", [""])[0])

def run():
    action = ARGS.get("action", ["root"])[0]
    if action == "choose_channel_source":
        play_options(ARGS.get("key", [""])[0])
        return
    if action == "channel_schedule_context":
        show_channel_schedule(ARGS.get("key", [""])[0])
        return
    if action == "bulk_favorites_context":
        bulk_favorites(ARGS.get("view", [""])[0], ARGS.get("initial", [""])[0])
        return
    if action in ("root", "browse_everything", "movies_tv_menu", "all"):
        try:
            refresh(automatic=True)
        except Exception:
            pass  # Never block the cached library on a network/update error.
    if action == "root":
        root()
    else:
        dispatch(action)
        if not FINISHED:
            root()

if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        D.ok("AIRx", "This action could not be completed.\n" + str(exc)[:300])
        finish(False)
