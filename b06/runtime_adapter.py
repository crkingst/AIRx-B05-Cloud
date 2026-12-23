"""Internal Kodi JSON-RPC adapter; dependency-injected for desktop tests."""
import json
from smartlibrary import source_allowed

ADDON_ID="plugin.video.airxelite"
MAX_PROVIDERS=20
MAX_ROWS=500
PROPERTIES=["title","year","genre","showtitle","season","episode","uniqueid","imdbnumber","thumbnail"]
def rpc(execute, method, params):
    reply=json.loads(execute(json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params})))
    if not isinstance(reply,dict) or "error" in reply or not isinstance(reply.get("result"),dict):
        raise RuntimeError("Kodi listing unavailable")
    return reply["result"]

def providers(execute):
    result=rpc(execute,"Addons.GetAddons",{"content":"video","enabled":True,"installed":True,"properties":["name","enabled","installed","broken"]})
    out={}
    for a in result.get("addons",[]):
        if not isinstance(a,dict):
            continue
        ident=a.get("addonid")
        if not isinstance(ident,str) or ident==ADDON_ID or a.get("enabled") is not True or a.get("installed") is not True or a.get("broken") or not source_allowed(ident,"plugin://"+ident+"/"):
            continue
        out[ident]=str(a.get("name") or ident)
    return dict(sorted(out.items(),key=lambda x:x[1].casefold()))

def listing(execute, provider, path):
    if not source_allowed(provider,path):
        raise ValueError("Cross-provider route blocked")
    result=rpc(execute,"Files.GetDirectory",{"directory":path,"media":"video","properties":PROPERTIES,"limits":{"start":0,"end":MAX_ROWS}})
    rows=result.get("files",[])
    if not isinstance(rows,list):
        raise RuntimeError("Unexpected Kodi listing")
    return [r for r in rows[:MAX_ROWS] if isinstance(r,dict) and r.get("filetype") in ("file","directory") and source_allowed(provider,r.get("file"))]

def selected_rows(execute, provider, choose_folder, cancelled=lambda:False):
    """Only inspect a selected provider root and, optionally, one selected child.
    No recursive crawling or automatic execution of individual playback items.
    """
    if cancelled():
        return None
    root=listing(execute,provider,"plugin://"+provider+"/")
    folders=[r for r in root if r.get("filetype")=="directory"]
    if folders:
        choice=choose_folder(folders)
        if choice is None or cancelled():
            return None
        if choice>=0:
            if choice>=len(folders):
                raise ValueError("Invalid folder selection")
            return [r for r in listing(execute,provider,folders[choice]["file"]) if r["filetype"]=="file"]
    return [r for r in root if r["filetype"]=="file"]
