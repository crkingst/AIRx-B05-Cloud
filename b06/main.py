"""AIRx Elite Media HUB: native Kodi video plugin, milestone 2."""
import hashlib
import json
import os
import sys
import tempfile
from urllib.parse import urlencode, parse_qs
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs
from smartlibrary import merge, rank, search, source_allowed
from runtime_adapter import ADDON_ID, MAX_PROVIDERS, providers, selected_rows

BASE=sys.argv[0]
HANDLE=int(sys.argv[1])
ARGS=parse_qs(sys.argv[2].lstrip("?"))
D=xbmcgui.Dialog()
PROFILE=xbmcvfs.translatePath(xbmcaddon.Addon(ADDON_ID).getAddonInfo("profile"))
CACHE=os.path.join(PROFILE,"catalog.json")
MAX_CACHE=16*1024*1024
EXEC=xbmc.executeJSONRPC
CATEGORIES={"movie":"Movies","episode":"TV Series","other":"Other video"}

def read_cache():
    try:
        if os.path.getsize(CACHE)>MAX_CACHE:
            return {}
        with open(CACHE,encoding="utf-8") as f:
            data=json.load(f)
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}

def write_cache(data):
    body=json.dumps(data,ensure_ascii=False)
    if len(body.encode("utf-8"))>MAX_CACHE:
        raise RuntimeError("Catalog size limit reached")
    os.makedirs(PROFILE,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=PROFILE)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp,CACHE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def url(action,**kw):
    return BASE+"?"+urlencode(dict(action=action,**kw))

def folder(title,action,**kw):
    xbmcplugin.addDirectoryItem(HANDLE,url(action,**kw),xbmcgui.ListItem(label=title),True)

def identity(group):
    return hashlib.sha256(json.dumps(group["key"],ensure_ascii=False).encode("utf-8")).hexdigest()

def finish(success=True):
    xbmcplugin.endOfDirectory(HANDLE,succeeded=success,cacheToDisc=False)

def root():
    folder("Refresh selected sources","refresh")
    folder("Search all indexed titles","search")
    folder("Movies","category",kind="movie")
    folder("TV Series","category",kind="episode")
    folder("Other video","category",kind="other")
    folder("All indexed titles","all")
    folder("Clear local catalog","clear")
    finish()

def refresh():
    enabled=providers(EXEC)
    ids=list(enabled)
    if not ids:
        D.ok("AIRx","Install and enable a trusted video add-on first.")
        return
    chosen=D.multiselect("Select trusted add-ons to index", [enabled[x] for x in ids])
    if not chosen:
        return
    if len(chosen)>MAX_PROVIDERS:
        D.ok("AIRx","Select up to 20 add-ons per refresh.")
        return
    if not D.yesno("AIRx","Selected add-ons will run their listing code and may contact their own services. Continue only with sources you trust and are authorized to access?"):
        return
    data=read_cache()
    failed=0
    done=0
    for i in chosen:
        if not 0<=i<len(ids):
            continue
        provider=ids[i]
        def choose(folders):
            choice=D.select("Choose a folder in "+enabled[provider],["Root video items"]+[str(r.get("label") or r.get("title") or "Folder") for r in folders])
            return None if choice<0 else choice-1
        try:
            rows=selected_rows(EXEC,provider,choose,xbmc.Monitor().abortRequested)
            if rows is not None:
                data[provider]=rows
                done+=1
        except Exception:
            failed+=1
    write_cache({k:v for k,v in data.items() if k in enabled})
    D.ok("AIRx","Updated %d sources; %d unavailable. Existing successful listings are retained. Each refresh indexes root items or one selected folder, not the entire add-on."%(done,failed))

def groups():
    enabled=providers(EXEC)
    return merge(read_cache(),set(enabled)),enabled

def show_groups(items):
    for g in items[:2000]:
        title=g["title"]
        if g.get("year"):
            title+=" ("+str(g["year"])+")"
        folder(title+"  [%d source%s]"%(len(g["sources"]),"s" if len(g["sources"])!=1 else ""),"sources",key=identity(g))
    if not items:
        D.notification("AIRx","No indexed titles. Refresh selected sources.")
    finish()

def show_sources(key):
    entries,enabled=groups()
    g=next((x for x in entries if identity(x)==key),None)
    if g:
        for s in rank(g["sources"]):
            provider=s["provider"]
            path=s["file"]
            if provider not in enabled or not source_allowed(provider,path):
                continue
            item=xbmcgui.ListItem(label=g["title"]+" — "+enabled[provider],path=path)
            item.setProperty("IsPlayable","true")
            xbmcplugin.addDirectoryItem(HANDLE,path,item,False)
    finish()

def run():
    action=ARGS.get("action",["root"])[0]
    if action=="root":
        root()
    elif action=="refresh":
        refresh()
        root()
    elif action=="clear":
        if D.yesno("AIRx","Clear the local title index? Installed add-ons are not removed."):
            write_cache({})
        root()
    elif action=="sources":
        show_sources(ARGS.get("key",[""])[0])
    elif action in ("all","category","search"):
        items,_=groups()
        if action=="category":
            kind=ARGS.get("kind",["other"])[0]
            items=[x for x in items if (x.get("type") if x.get("type") in ("movie","episode") else "other")==kind]
        elif action=="search":
            query=D.input("Search indexed titles")
            if not query:
                root()
                return
            items=search(items,query)
        show_groups(items)
    else:
        finish(False)

if __name__=="__main__":
    try:
        run()
    except Exception:
        D.ok("AIRx","This listing could not be opened. Check the add-on or try again.")
        finish(False)
