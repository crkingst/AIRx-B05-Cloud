"""AIRx native playlist channel controls. Loaded by fullscreen Kodi keymaps."""
import json
import os
import sys
import time
from cable_mode import next_position, programme_banner, active_playlist_position

PROP = "AIRx.CableSession.v1"
LOCK = "AIRx.CableSwitch.v1"
ADDON = "plugin.video.airxelite"
FALLBACKS = {"next":"ChapterOrBigStepForward","prev":"ChapterOrBigStepBack",
             "ch_next":"SkipNext","ch_prev":"SkipPrevious","info":"Info",
             "back":"Back","fullscreen":"Fullscreen","guide":"ActivateWindow(TVGuide)"}

def window():
    import xbmcgui
    return xbmcgui.Window(10000)

def last_path():
    import xbmcaddon
    import xbmcvfs
    return os.path.join(xbmcvfs.translatePath(xbmcaddon.Addon(ADDON).getAddonInfo("profile")), "last_cable_channel.txt")

def last_channel():
    try:
        with open(last_path(),encoding="utf-8") as f:
            return f.read(256).strip()
    except OSError:
        return ""

def remember(key):
    try:
        path=last_path()
        os.makedirs(os.path.dirname(path),exist_ok=True)
        with open(path+".tmp","w",encoding="utf-8") as f:
            f.write(key)
        os.replace(path+".tmp",path)
    except OSError:
        pass

def clear_session():
    window().clearProperty(PROP)
    window().clearProperty(LOCK)

def banner(rows, pos):
    import xbmcgui
    from datetime import datetime
    row=rows[pos]
    p=programme_banner(row.get("programmes",[]),time.time())
    body = p["title"]+"  "+datetime.fromtimestamp(p["start"]).strftime("%I:%M %p")+"–"+datetime.fromtimestamp(p["stop"]).strftime("%I:%M %p") if p else "Up / Down to change favorites"
    xbmcgui.Dialog().notification("AIRx  CH %03d  •  %s"%(pos+1,row["title"]),body,xbmcgui.NOTIFICATION_INFO,4000,False)

def start_cable(lineup,key):
    import xbmc
    import xbmcgui
    pos=next((i for i,row in enumerate(lineup) if row["key"]==key),0)
    if not lineup:
        return
    clear_session()
    playlist=xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    playlist.clear()
    playlist.unshuffle()
    rows=[]
    for row in lineup:
        item=xbmcgui.ListItem(label=row["title"],path=row["path"])
        item.setProperty("IsPlayable","true")
        item.setProperty("AIRxCableKey",row["key"])
        playlist.add(row["path"],item)
        rows.append({k:v for k,v in row.items() if k!="path"})
    window().setProperty(PROP,json.dumps(rows,ensure_ascii=False))
    remember(rows[pos]["key"])
    xbmc.Player().play(playlist,startpos=pos)
    banner(rows,pos)

def active_session():
    import xbmc
    try:
        rows=json.loads(window().getProperty(PROP) or "[]")
        player=xbmc.Player()
        playing=player.isPlayingVideo()
        if not rows or not playing:
            return None
        pl=xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        pos=pl.getposition()
        if not isinstance(pos,int) or not 0<=pos<len(rows):
            return None
        # The per-item marker validates AIRx's playlist without relying on optional
        # JSON-RPC Player.GetProperties fields that vary across Kodi builds.
        item=pl[pos]
        valid=active_playlist_position(rows,pl.size(),pos,item.getProperty("AIRxCableKey"),playing)
        if valid is None:
            return None
        return rows,valid,pl
    except Exception:
        return None

def fallback(action):
    import xbmc
    command=FALLBACKS.get(action)
    if command:
        xbmc.executebuiltin(command if command.startswith("ActivateWindow(") else "Action("+command+")")

def run(action):
    import xbmc
    w=window()
    try:
        if float(w.getProperty(LOCK) or "0")>time.monotonic():
            return
    except ValueError:
        pass
    active=active_session()
    if not active:
        # Do not erase a just-started session on a transient player/playlist race.
        fallback(action)
        return
    rows,pos,playlist=active
    if action in ("back","fullscreen","guide"):
        remember(rows[pos]["key"])
        clear_session()
        xbmc.Player().stop()
        xbmc.executebuiltin("ActivateWindow(videos,plugin://"+ADDON+"/?action=favorite_guide,return)")
        return
    if action=="info":
        banner(rows,pos)
        return
    if action not in ("next","prev","ch_next","ch_prev"):
        return
    target=next_position(pos,len(rows),1 if action in ("next","ch_next") else -1)
    if target is None:
        return
    if target==pos:
        banner(rows,pos)
        return
    w.setProperty(LOCK,str(time.monotonic()+0.7))
    remember(rows[target]["key"])
    xbmc.Player().play(playlist,startpos=target)
    banner(rows,target)

if __name__=="__main__" and len(sys.argv)>1:
    run(sys.argv[1])
