"""AIRx favorite-channel remote controls and failed-stream recovery for Kodi."""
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

from cable_mode import next_position, next_untried_position, programme_banner, active_playlist_position

PROP = "AIRx.CableSession.v1"
CURRENT = "AIRx.CableCurrent.v1"
LOCK = "AIRx.CableSwitch.v1"
FAILED = "AIRx.CableFailed.v1"
ERROR_KEY = "AIRx.CableErrorKey.v1"
ADDON = "plugin.video.airxelite"
CHANNEL_ACTIONS = ("next", "prev", "ch_next", "ch_prev")
FALLBACKS = {
    "next": "ChapterOrBigStepForward", "prev": "ChapterOrBigStepBack",
    "ch_next": "SkipNext", "ch_prev": "SkipPrevious",
    "info": "Info", "back": "Back", "fullscreen": "Fullscreen"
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
    for prop in (PROP, CURRENT, LOCK, FAILED, ERROR_KEY):
        w.clearProperty(prop)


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
    rows = [{
        "key": row["key"], "title": row["title"], "path": row["path"],
        "programmes": row.get("programmes", [])
    } for row in lineup]
    playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    _populate_playlist(playlist, rows)
    w = window()
    w.setProperty(PROP, json.dumps(rows, ensure_ascii=False))
    w.setProperty(CURRENT, rows[pos]["key"])
    w.setProperty(FAILED, "[]")
    remember(rows[pos]["key"])
    xbmc.Player().play(playlist, startpos=pos)
    banner(rows, pos)


def active_session():
    """Resolve the current favorite from AIRx state, independent of Kodi player metadata."""
    try:
        w = window()
        rows = json.loads(w.getProperty(PROP) or "[]")
        if not isinstance(rows, list) or not rows:
            return None
        if any(not isinstance(row, dict) or not row.get("key") or not row.get("path") for row in rows):
            return None
        current_key = w.getProperty(CURRENT) or last_channel()
        pos = active_playlist_position(rows, 0, -1, "", False, current_key)
        if pos is None:
            return None
        if not w.getProperty(CURRENT):
            w.setProperty(CURRENT, rows[pos]["key"])
        return rows, pos
    except Exception:
        return None


def fallback(action):
    import xbmc
    if action == "guide":
        xbmc.executebuiltin("RunPlugin(plugin://" + ADDON + "/?action=favorite_guide)")
        return
    command = FALLBACKS.get(action)
    if command:
        xbmc.executebuiltin("Action(" + command + ")")


def mark_playback_started():
    """A successful start clears the duplicate-error guard, not the failed-channel history."""
    try:
        window().clearProperty(ERROR_KEY)
    except Exception:
        pass


def handle_playback_error(player=None):
    """Skip failed favorite URLs until a channel starts or every favorite has been tried."""
    import xbmc
    import xbmcgui
    active = active_session()
    if not active:
        return
    rows, pos = active
    w = window()
    failed_key = rows[pos]["key"]
    if w.getProperty(ERROR_KEY) == failed_key:
        return
    w.setProperty(ERROR_KEY, failed_key)
    try:
        attempted = json.loads(w.getProperty(FAILED) or "[]")
        if not isinstance(attempted, list):
            attempted = []
    except (TypeError, ValueError):
        attempted = []
    if failed_key not in attempted:
        attempted.append(failed_key)
    w.setProperty(FAILED, json.dumps(attempted, ensure_ascii=False))
    target = next_untried_position(pos, [row["key"] for row in rows], attempted)
    if target is None:
        try:
            (player if player is not None else xbmc.Player()).stop()
        except Exception:
            pass
        xbmcgui.Dialog().notification(
            "AIRx — Favorites", "No playable favorite channels found. Press Channel Up/Down to retry.",
            xbmcgui.NOTIFICATION_WARNING, 6000, False)
        return
    row = rows[target]
    w.setProperty(CURRENT, row["key"])
    remember(row["key"])
    try:
        (player if player is not None else xbmc.Player()).play(row["path"])
        xbmcgui.Dialog().notification(
            "AIRx — Skipping unavailable channel", "Trying " + row["title"],
            xbmcgui.NOTIFICATION_INFO, 2500, False)
    except Exception as exc:
        xbmc.log("AIRx failed to advance after playback error: " + str(exc), xbmc.LOGERROR)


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
        if action in CHANNEL_ACTIONS:
            return
        fallback(action)
        return

    rows, pos = active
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
    w.setProperty(FAILED, "[]")
    w.clearProperty(ERROR_KEY)
    remember(rows[target]["key"])
    xbmc.Player().play(rows[target]["path"])
    banner(rows, target)


if __name__ == "__main__" and len(sys.argv) > 1:
    run(sys.argv[1])
