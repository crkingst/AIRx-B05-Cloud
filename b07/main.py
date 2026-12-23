"""AIRx B07: categorized library and guided source/repository setup."""
import json, os, sys, tempfile, zipfile
from urllib.parse import urlencode, parse_qs, urlsplit
from urllib.request import Request, urlopen
import xbmc, xbmcaddon, xbmcgui, xbmcplugin, xbmcvfs
from smartlibrary import merge, search, group_id
from runtime_adapter import ADDON_ID, MAX_PROVIDERS, providers, selected_rows

BASE=sys.argv[0]; HANDLE=int(sys.argv[1]); ARGS=parse_qs(sys.argv[2].lstrip("?"))
D=xbmcgui.Dialog(); PROFILE=xbmcvfs.translatePath(xbmcaddon.Addon(ADDON_ID).getAddonInfo("profile"))
CACHE=os.path.join(PROFILE,"catalog.json"); DOWNLOADS=os.path.join(PROFILE,"downloads")
MAX_CACHE=16*1024*1024; MAX_ZIP=50*1024*1024; EXEC=xbmc.executeJSONRPC
CATEGORIES=["Movies","TV Series","Live TV","Sports","Documentaries","Classic & Retro","Kids & Family","Music & Concerts","Other"]

def read_cache():
    try:
        if os.path.getsize(CACHE)>MAX_CACHE: return {}
        with open(CACHE,encoding="utf-8") as f: data=json.load(f)
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError): return {}
def write_cache(data):
    body=json.dumps(data,ensure_ascii=False)
    if len(body.encode("utf-8"))>MAX_CACHE: raise RuntimeError("Catalog size limit reached")
    os.makedirs(PROFILE,exist_ok=True); fd,tmp=tempfile.mkstemp(dir=PROFILE)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f: f.write(body)
        os.replace(tmp,CACHE)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def url(action,**kw): return BASE+"?"+urlencode(dict(action=action,**kw))
def folder(title,action,**kw):
    item=xbmcgui.ListItem(label=title); item.setArt({"icon":"DefaultFolder.png"})
    xbmcplugin.addDirectoryItem(HANDLE,url(action,**kw),item,True)
def finish(success=True): xbmcplugin.endOfDirectory(HANDLE,succeeded=success,cacheToDisc=False)
def notify(msg): D.notification("AIRx",msg,xbmcgui.NOTIFICATION_INFO,5000)
def root():
    folder("✦  GET WATCHING — Setup Wizard","setup")
    folder("＋  Add a repository ZIP from HTTPS URL","repo_url")
    folder("＋  Install a repository ZIP from this device","repo_local")
    folder("⌘  Add media source / network location","add_source")
    folder("▣  Manage installed add-ons","addons")
    folder("↻  Refresh the unified library","refresh")
    folder("⌕  Search Everything","search")
    for cat in CATEGORIES: folder("▶  "+cat,"category",name=cat)
    folder("♥  Favorites","favorites")
    folder("▤  All indexed titles","all")
    folder("⚙  Source & privacy settings","settings")
    finish()
def setup():
    choices=["Install repository ZIP from an HTTPS link","Install repository ZIP already on this device","Add a media/network source","Open installed add-ons","Build/refresh my unified library"]
    selected=D.select("AIRx — Get watching",choices)
    actions=["repo_url","repo_local","add_source","addons","refresh"]
    if selected>=0: dispatch(actions[selected])
def url_keyboard():
    # The URL field starts with the HTTPS scheme, so users can type or paste
    # the remainder immediately; no separate protocol typing is needed.
    value=D.input("Repository ZIP URL  •  HTTPS",type=xbmcgui.INPUT_ALPHANUM,defaultt="https://")
    if not value: return
    value=value.strip()
    if not value.lower().startswith("https://"):
        if value.startswith("http://"):
            D.ok("AIRx","For safety, repository downloads must use HTTPS.")
            return
        value="https://"+value.lstrip("/")
    parsed=urlsplit(value)
    if parsed.scheme!="https" or not parsed.netloc or parsed.username or parsed.password:
        D.ok("AIRx","Enter a valid HTTPS ZIP URL.")
        return
    if not D.yesno("Install trusted repository?","AIRx will download this ZIP and install its add-on code. Only continue if you trust the publisher and have permission to use it.\n\n"+value):
        return
    download_and_install(value)
def download_and_install(value):
    os.makedirs(DOWNLOADS,exist_ok=True)
    dest=os.path.join(DOWNLOADS,"repository-download.zip")
    try:
        req=Request(value,headers={"User-Agent":"AIRx-B07/1.0"})
        with urlopen(req,timeout=25) as response:
            if response.geturl().split(":",1)[0].lower()!="https": raise ValueError("Download redirected away from HTTPS")
            length=response.headers.get("Content-Length")
            if length and int(length)>MAX_ZIP: raise ValueError("ZIP exceeds 50 MB limit")
            total=0
            with open(dest+".tmp","wb") as f:
                while True:
                    chunk=response.read(65536)
                    if not chunk: break
                    total+=len(chunk)
                    if total>MAX_ZIP: raise ValueError("ZIP exceeds 50 MB limit")
                    f.write(chunk)
        os.replace(dest+".tmp",dest)
        if not zipfile.is_zipfile(dest): raise ValueError("Downloaded file is not a valid ZIP")
        with zipfile.ZipFile(dest) as z:
            bad=z.testzip()
            if bad: raise ValueError("ZIP integrity check failed")
            names=z.namelist()
            if not any(n.endswith("addon.xml") for n in names): raise ValueError("ZIP does not contain an add-on manifest")
        xbmc.executebuiltin("InstallFromZip("+dest+")")
        D.ok("AIRx","ZIP downloaded and handed to the native installer. When it finishes, choose Open repository to browse its available add-ons.")
        D.yesno("Next step","After installation, open the repository and install the video add-ons you want. AIRx can then index supported listings into one library.",yeslabel="Open add-ons",nolabel="Later")
        # Offer the add-on browser regardless; Kodi handles repository refresh/install UI.
        xbmc.executebuiltin("ActivateWindow(addonbrowser)")
    except Exception as e:
        try:
            if os.path.exists(dest+".tmp"): os.remove(dest+".tmp")
        except OSError: pass
        D.ok("AIRx","Could not install that ZIP. Check the HTTPS address and try again.\n\n"+str(e)[:300])
def local_zip():
    path=D.browseSingle(1,"Choose repository ZIP","files",mask=".zip")
    if not path: return
    if not xbmcvfs.exists(path): return
    if not D.yesno("Install this ZIP?","Only install add-ons from publishers you trust.\n\n"+path): return
    xbmc.executebuiltin("InstallFromZip("+path+")")
    notify("ZIP sent to the native installer")
def add_source():
    D.ok("AIRx","The media-source manager lets you add network folders and locations. For repository ZIPs, use the HTTPS ZIP or device ZIP option here.")
    xbmc.executebuiltin("ActivateWindow(filemanager,add)")
def addons():
    xbmc.executebuiltin("ActivateWindow(addonbrowser)")
def settings():
    choices=["Open repository/add-on manager","Open media source manager","Open AIRx settings"]
    i=D.select("AIRx setup",choices)
    if i==0: addons()
    elif i==1: xbmc.executebuiltin("ActivateWindow(filemanager)")
    elif i==2: xbmc.executebuiltin("ActivateWindow(addonsettings,plugin.video.airxelite)")
def refresh():
    enabled=providers(EXEC); ids=list(enabled)
    if not ids:
        D.ok("AIRx","No enabled video add-ons found yet. Use Get Watching to install a trusted repository, then install its video add-ons.")
        return
    chosen=D.multiselect("Choose trusted video add-ons to index",[enabled[x] for x in ids])
    if not chosen: return
    if len(chosen)>MAX_PROVIDERS:
        D.ok("AIRx","Select up to 20 add-ons per refresh."); return
    if not D.yesno("AIRx","Selected add-ons will run their own listing code and may contact external services. Continue only with sources you trust and are authorized to access?"): return
    data=read_cache(); done=0; failed=0
    for i in chosen:
        if not 0<=i<len(ids): continue
        provider=ids[i]
        def choose(folders):
            c=D.select("Choose a section in "+enabled[provider],["Top-level items"]+[str(r.get("label") or r.get("title") or "Folder") for r in folders])
            return None if c<0 else c-1
        try:
            rows=selected_rows(EXEC,provider,choose,xbmc.Monitor().abortRequested)
            if rows is not None: data[provider]=rows; done+=1
        except Exception: failed+=1
    write_cache(data)
    D.ok("AIRx","Updated "+str(done)+" sources. "+str(failed)+" unavailable. Some add-ons expose only selected sections; full recursive indexing is not assumed.")
def catalog():
    enabled=providers(EXEC)
    return merge(read_cache(),set(enabled))
def show(items):
    for g in items[:2000]:
        label=g["title"]+((" ("+str(g["year"])+")") if g.get("year") else "")
        label+="   • "+str(len(g["sources"]))+" source(s)"
        folder(label,"play_options",key=group_id(g))
    if not items: notify("No indexed titles yet — choose Get Watching, then Refresh library")
    finish()
def play_options(key):
    groups=catalog(); g=next((x for x in groups if group_id(x)==key),None)
    if not g: return
    sources=g["sources"]
    i=D.select("Choose a source for "+g["title"],[providers(EXEC).get(s["provider"],s["provider"]) for s in sources])
    if i<0: return
    path=sources[i]["file"]
    if not path.startswith("plugin://"): return
    xbmc.executebuiltin("PlayMedia("+path+")")
def dispatch(action):
    if action=="setup": setup()
    elif action=="repo_url": url_keyboard()
    elif action=="repo_local": local_zip()
    elif action=="add_source": add_source()
    elif action=="addons": addons()
    elif action=="settings": settings()
    elif action=="refresh": refresh()
    elif action=="search":
        q=D.input("Search all indexed titles")
        if q: show(search(catalog(),q))
    elif action=="all": show(catalog())
    elif action=="category":
        name=ARGS.get("name",["Other"])[0]
        show([g for g in catalog() if g.get("category")==name])
    elif action=="favorites":
        fav=set(read_cache().get("_favorites",[]))
        show([g for g in catalog() if group_id(g) in fav])
    elif action=="play_options": play_options(ARGS.get("key",[""])[0])
def run():
    action=ARGS.get("action",["root"])[0]
    if action=="root": root()
    else: dispatch(action); root()
if __name__=="__main__":
    try: run()
    except Exception as e:
        D.ok("AIRx","This action could not be completed.\n"+str(e)[:300]); finish(False)
