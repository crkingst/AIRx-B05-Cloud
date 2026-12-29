"""AIRx favorite-channel remote controls and failed-stream recovery for Kodi."""
import json
import hashlib
import tempfile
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

from cable_mode import next_position, next_untried_position, next_stream, programme_banner, active_playlist_position

PROP = "AIRx.CableSession.v1"
CURRENT = "AIRx.CableCurrent.v1"
LOCK = "AIRx.CableSwitch.v1"
FAILED = "AIRx.CableFailed.v1"
ERROR_KEY = "AIRx.CableErrorKey.v1"
TUNE = "AIRx.CableTune.v2"
DIRECTION = "AIRx.CableDirection.v2"
CYCLE = "AIRx.CableCycle.v2"
GUIDE_ORIGIN = "AIRx.GuideOrigin.v1"
GUIDE_RESUME = "AIRx.GuideResume.v1"
TUNING_LABEL = "AIRx.TuningChannel"
TIMEOUT = 12.0
FAIL_TTL = 300.0
ADDON = "plugin.video.airxelite"
CHANNEL_ACTIONS = ("next", "prev", "ch_next", "ch_prev")
FALLBACKS = {
    "next": "ChapterOrBigStepForward", "prev": "ChapterOrBigStepBack",
    "ch_next": "SkipNext", "ch_prev": "SkipPrevious",
    "info": "Info", "back": "Back", "fullscreen": "Fullscreen", "back_key": "Fullscreen"
}


def window():
    import xbmcgui
    return xbmcgui.Window(10000)


def set_tuning_label(value):
    w = window()
    if value:
        w.setProperty(TUNING_LABEL, str(value)[:100])
    else:
        w.clearProperty(TUNING_LABEL)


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
    for prop in (PROP, CURRENT, LOCK, FAILED, ERROR_KEY, TUNE, DIRECTION, CYCLE, GUIDE_ORIGIN, TUNING_LABEL):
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


def start_cable(lineup, key, guide_origin=None):
    if not lineup:
        return
    pos = next((i for i, row in enumerate(lineup) if row["key"] == key), 0)
    clear_session()
    rows = [{"key": row["key"], "title": row["title"], "path": row["path"],
             "paths": row.get("paths", [row["path"]]), "programmes": row.get("programmes", [])}
            for row in lineup]
    w = window()
    w.clearProperty(GUIDE_RESUME)
    if guide_origin:
        w.setProperty(GUIDE_ORIGIN, json.dumps(guide_origin, ensure_ascii=False))
    w.setProperty(PROP, json.dumps(rows, ensure_ascii=False))
    w.setProperty(CURRENT, rows[pos]["key"])
    w.setProperty(DIRECTION, "1")
    w.setProperty(FAILED, "{}")
    w.setProperty(CYCLE, "[]")
    _try_next(rows, pos, True)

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


def _prop(name, default):
    try:
        return json.loads(window().getProperty(name) or "null") or default
    except (ValueError, TypeError):
        return default


def read_playback_status():
    """Last observed channel state, not a claim of live availability."""
    try:
        path = os.path.join(os.path.dirname(last_path()), "cable_status.json")
        if os.path.getsize(path) > 2 * 1024 * 1024:
            return {}
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _path_id(path):
    return hashlib.sha256(path.encode("utf-8")).hexdigest()


def _status(key, state, path=""):
    data = read_playback_status()
    old = data.get(key, {})
    data[key] = {"state": state, "time": time.time(),
                 "last_good": _path_id(path) if state == "Played" else old.get("last_good", "")}
    data = dict(sorted(data.items(), key=lambda pair: pair[1].get("time", 0), reverse=True)[:3000])
    folder = os.path.dirname(last_path())
    try:
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, os.path.join(folder, "cable_status.json"))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    except OSError:
        pass


def _preferred(rows):
    data = read_playback_status()
    result = {}
    for row in rows:
        ident = data.get(row["key"], {}).get("last_good")
        if ident:
            match = next((p for p in row.get("paths", []) if _path_id(p) == ident), None)
            if match:
                result[row["key"]] = match
    return result


def _direction():
    return -1 if window().getProperty(DIRECTION) == "-1" else 1


def _try_next(rows, pos, include_current=True, player=None):
    import xbmc
    import xbmcgui
    w = window()
    while rows:
        failed = {p: stamp for p, stamp in _prop(FAILED, {}).items()
                  if isinstance(stamp, (int, float)) and time.monotonic() - stamp < FAIL_TTL}
        cycle = set(_prop(CYCLE, []))
        result = next_stream(rows, pos, _direction(), set(failed) | cycle,
                             include_current, _preferred(rows))
        if result is None:
            clear_session()
            try:
                (player or xbmc.Player()).stop()
            except Exception:
                pass
            xbmcgui.Dialog().notification("AIRx", "No reachable favorite channels. Open Favorites to retry.",
                                          xbmcgui.NOTIFICATION_WARNING, 5000, False)
            return
        target, path = result
        row = rows[target]
        previous = _prop(TUNE, {}).get("path", "")
        tune = {"key": row["key"], "path": path, "started": time.monotonic(),
                "phase": "pending", "previous": previous}
        w.setProperty(TUNE, json.dumps(tune))
        w.setProperty(CURRENT, row["key"])
        w.setProperty(FAILED, json.dumps(failed))
        w.clearProperty(ERROR_KEY)
        remember(row["key"])
        set_tuning_label(row["title"])
        try:
            (player or xbmc.Player()).play(path)
            banner(rows, target)
            return
        except Exception:
            # A synchronous error is handled immediately, with the same bounded cycle.
            failed[path] = time.monotonic()
            cycle.add(path)
            w.setProperty(FAILED, json.dumps(failed))
            w.setProperty(CYCLE, json.dumps(list(cycle)))
            if all(p in failed or p in cycle for p in row.get("paths", [path])):
                _status(row["key"], "Unavailable")
            pos, include_current = target, True


def mark_playback_started(player=None):
    import xbmc
    tune = _prop(TUNE, {})
    active = active_session()
    if not active or tune.get("phase") != "pending":
        return
    p = player or xbmc.Player()
    try:
        if not p.isPlayingVideo():
            return
        playing = p.getPlayingFile()
        if playing == tune.get("previous") and playing != tune.get("path"):
            return
    except Exception:
        return
    rows, pos = active
    if rows[pos]["key"] != tune.get("key"):
        return
    tune["phase"] = "playing"
    tune["started"] = time.monotonic()
    window().setProperty(TUNE, json.dumps(tune))
    set_tuning_label("")
    window().setProperty(CYCLE, "[]")
    _status(tune["key"], "Played", tune["path"])

def handle_playback_error(player=None):
    """Recover in the last remote direction; try alternates before skipping."""
    tune = _prop(TUNE, {})
    active = active_session()
    if not active or tune.get("phase") not in ("pending", "playing"):
        return
    rows, pos = active
    row = rows[pos]
    if row["key"] != tune.get("key") or not tune.get("path"):
        return
    w = window()
    failed = _prop(FAILED, {})
    cycle = set(_prop(CYCLE, []))
    path = tune["path"]
    failed[path] = time.monotonic()
    cycle.add(path)
    w.setProperty(FAILED, json.dumps(failed))
    w.setProperty(CYCLE, json.dumps(list(cycle)))
    if all(p in failed or p in cycle for p in row.get("paths", [path])):
        _status(row["key"], "Unavailable")
    _try_next(rows, pos, True, player)


def poll_playback(player):
    tune = _prop(TUNE, {})
    if tune.get("phase") == "pending" and time.monotonic() - tune.get("started", 0) >= TIMEOUT:
        handle_playback_error(player)


def playback_stopped():
    # Kodi may stop the previous stream while the next stream is opening.
    tune = _prop(TUNE, {})
    if tune.get("phase") == "playing" and time.monotonic() - tune.get("started", 0) > 1:
        clear_session()

def take_guide_resume():
    w = window()
    value = _prop(GUIDE_RESUME, {})
    w.clearProperty(GUIDE_RESUME)
    return value if isinstance(value, dict) else {}


def return_to_guide(player, key):
    """Capture the original view before clearing tuner state; reopen only once."""
    import xbmc
    w = window()
    origin = _prop(GUIDE_ORIGIN, {})
    if not isinstance(origin, dict) or not origin.get("keys"):
        return False
    origin["selected_key"] = key
    remember(key)
    clear_session()
    w.setProperty(GUIDE_RESUME, json.dumps(origin, ensure_ascii=False))
    try:
        player.stop()
    except Exception:
        pass
    xbmc.executebuiltin("RunPlugin(plugin://" + ADDON + "/?action=resume_guide)")
    return True


def run(action):
    import xbmc
    w = window()
    try:
        if action in CHANNEL_ACTIONS and float(w.getProperty(LOCK) or "0") > time.monotonic():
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
    if action == "back_key":
        action = "back"
    if action in ("guide", "back") and return_to_guide(xbmc.Player(), rows[pos]["key"]):
        return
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

    direction = 1 if action in ("next", "ch_next") else -1
    w.setProperty(LOCK, str(time.monotonic() + 0.35))
    w.setProperty(DIRECTION, str(direction))
    w.setProperty(CYCLE, "[]")
    if len(rows) == 1:
        banner(rows, pos)
        return
    _try_next(rows, pos, False)


if __name__ == "__main__" and len(sys.argv) > 1:
    run(sys.argv[1])
