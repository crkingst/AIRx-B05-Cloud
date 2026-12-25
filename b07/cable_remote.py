"""AIRx favorite-channel remote controls for Kodi fullscreen video."""
import json
import os
import sys
import time

try:
    import xbmcvfs
    _addon_dir = xbmcvfs.translatePath(os.path.dirname(__file__))
    if _addon_dir and _addon_dir not in sys.path:
        sys.path.insert(0, _addon_dir)
except Exception:
    _addon_dir = os.path.dirname(os.path.abspath(__file__))
    if _addon_dir not in sys.path:
        sys.path.insert(0, _addon_dir)

from cable_mode import next_position, programme_banner, active_playlist_position

PROP = "AIRx.CableSession.v1"
CURRENT = "AIRx.CableCurrent.v1"
LOCK = "AIRx.CableSwitch.v1"
ADDON = "plugin.video.airxelite"
CHANNEL_ACTIONS = ("next", "prev", "ch_next", "ch_prev")
FALLBACKS = {
    "next": "ChapterOrBigStepForward", "prev": "ChapterOrBigStepBack",
    "ch_next": "SkipNext", "ch_prev": "SkipPrevious",
    "info": "Info", "back": "Back", "fullscreen": "Fullscreen",
    "guide": "ActivateWindow(TVGuide)"
}


def window():
    import xbmcgui
    return xbmcgui.Window(10000)


def last_path():
    import xbmcaddon
    import xbmcvfs
    return os.path.join(xbmcvfs.translatePath(xbmcaddon.Addon(ADDON).getAddonInfo("profile")), "last_cable_channel.txt")


def last_channel():
    try:
        with open(last_path(), encoding="utf-8") as f:
            return f.read(256).strip()
    except OSError:
        return ""


def remember(key):
    try:
        path = last_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(key)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def clear_session():
    w = window()
    w.clearProperty(PROP)
    w.clearProperty(CURRENT)
    w.clearProperty(LOCK)


def banner(rows, pos):
    import xbmcgui
    from datetime import datetime
    row = rows[pos]
    p = programme_banner(row.get("programmes", []), time.time())
    body = (p["title"] + "  " + datetime.fromtimestamp(p["start"]).strftime("%I:%M %p") +
            "–" + datetime.fromtimestamp(p["stop"]).strftime("%I:%M %p")) if p else "Channel Up / Down changes favorite channels"
    xbmcgui.Dialog().notification("AIRx  CH %03d  •  %s" % (pos + 1, row["title"]),
                                  body, xbmcgui.NOTIFICATION_INFO, 4000, False)


def _populate_playlist(playlist, rows):
    import xbmcgui
    playlist.clear()
    playlist.unshuffle()
    for row in rows:
        item = xbmcgui.ListItem(label=row["title"], path=row["path"])
        item.setProperty("IsPlayable", "true")
        item.setProperty("AIRxCableKey", row["key"])
        playlist.add(row["path"], item)


def start_cable(lineup, key):
    import xbmc
    if not lineup:
        return
    pos = next((i for i, row in enumerate(lineup) if row["key"] == key), 0)
    clear_session()
    playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    rows = []
    for row in lineup:
        rows.append({
            "key": row["key"], "title": row["title"], "path": row["path"],
            "programmes": row.get("programmes", [])
        })
    _populate_playlist(playlist, rows)
    w = window()
    w.setProperty(PROP, json.dumps(rows, ensure_ascii=False))
    w.setProperty(CURRENT, rows[pos]["key"])
    remember(rows[pos]["key"])
    xbmc.Player().play(playlist, startpos=pos)
    banner(rows, pos)


def active_session():
    """Use AIRx's own current-key marker, not Kodi's optional ListItem/JSON-RPC fields."""
    import xbmc
    try:
        w = window()
        rows = json.loads(w.getProperty(PROP) or "[]")
        if not isinstance(rows, list) or not rows:
            return None
        if any(not isinstance(row, dict) or not row.get("key") or not row.get("path") for row in rows):
            return None
        playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        if playlist.size() != len(rows):
            _populate_playlist(playlist, rows)
        current_key = w.getProperty(CURRENT)
        pos = active_playlist_position(rows, playlist.size(), playlist.getposition(),
                                       "", False, current_key)
        if pos is None:
            pos = 0
            current_key = rows[pos]["key"]
            w.setProperty(CURRENT, current_key)
        return rows, pos, playlist
    except Exception:
        return None


def fallback(action):
    import xbmc
    command = FALLBACKS.get(action)
    if command:
        xbmc.executebuiltin(command if command.startswith("ActivateWindow(") else "Action(" + command + ")")


def run(action):
    import xbmc
    w = window()
    try:
        if float(w.getProperty(LOCK) or "0") > time.monotonic():
            return
    except ValueError:
        pass

    active = active_session()
    if not active:
        # A channel key must never trigger Kodi's default skip/menu navigation.
        if action in CHANNEL_ACTIONS:
            return
        fallback(action)
        return

    rows, pos, playlist = active
    if action == "guide":
        remember(rows[pos]["key"])
        clear_session()
        xbmc.Player().stop()
        xbmc.executebuiltin("RunPlugin(plugin://" + ADDON + "/?action=favorite_guide)")
        return
    if action == "back":
        remember(rows[pos]["key"])
        clear_session()
        xbmc.Player().stop()
        xbmc.executebuiltin("Action(Back)")
        return
    if action == "fullscreen":
        xbmc.executebuiltin("Action(Fullscreen)")
        return
    if action == "info":
        banner(rows, pos)
        return
    if action not in CHANNEL_ACTIONS:
        return

    target = next_position(pos, len(rows), 1 if action in ("next", "ch_next") else -1)
    if target is None or target == pos:
        banner(rows, pos)
        return

    w.setProperty(LOCK, str(time.monotonic() + 0.7))
    w.setProperty(CURRENT, rows[target]["key"])
    remember(rows[target]["key"])
    xbmc.Player().play(playlist, startpos=target)
    banner(rows, target)


if __name__ == "__main__" and len(sys.argv) > 1:
    run(sys.argv[1])
