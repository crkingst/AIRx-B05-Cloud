#!/usr/bin/env python3
"""Run the pinned, tutorial example's real Python entrypoint against API doubles.
This is a host simulation, NOT native Kodi execution or playback.
Only the reviewed pinned tutorial source is intended; never point this at arbitrary add-ons.
"""
import hashlib, json, runpy, sys, tempfile, types, zipfile
from pathlib import Path
package=Path(sys.argv[1]); prefix='plugin.video.example/'
# Git blob hashes recorded from the pinned public source inspected during development.
expected={'main.py':'04e8b991caad982d5bac64226635d1094ba41a68','movies.json':'2a52802b32e8179ed40cecc8e40add989d49edae'}
with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(package) as z:
    root=Path(td)
    for file,sha in expected.items():
        data=z.read(prefix+file)
        got=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\x00'+data).hexdigest()
        if got!=sha: raise SystemExit(f'Unexpected upstream {file} hash. Not executing.')
        (root/file).write_bytes(data)
    rows=json.loads((root/'movies.json').read_text(encoding='utf-8'))
    class Item:
        def __init__(self,label='',**kw): self.label=label; self.path=''; self.props={}
        def getVideoInfoTag(self): return self
        def setArt(self,v): self.art=v
        def setMediaType(self,v): self.type=v
        def setTitle(self,v): self.title=v
        def setGenres(self,v): self.genres=v
        def setPlot(self,v): self.plot=v
        def setYear(self,v): self.year=v
        def setProperty(self,k,v): self.props[k]=v
        def setPath(self,v): self.path=v
    class Addon:
        def getAddonInfo(self,key): return str(root)
    def module(name,**kwargs):
        m=types.ModuleType(name); m.__dict__.update(kwargs); sys.modules[name]=m
    listing=[]; end=[]; resolved=[]
    module('xbmcgui',ListItem=Item); module('xbmcaddon',Addon=Addon); module('xbmcvfs',translatePath=lambda x:x)
    module('xbmcplugin',setPluginCategory=lambda *x:None,setContent=lambda *x:None,addSortMethod=lambda *x:None,SORT_METHOD_LABEL_IGNORE_THE=1,SORT_METHOD_VIDEO_YEAR=2,addDirectoryItem=lambda *x:listing.append(x),endOfDirectory=lambda *x:end.append(x),setResolvedUrl=lambda *a,**k:resolved.append((a,k)))
    def execute(query):
        listing.clear();end.clear();resolved.clear()
        sys.argv=['plugin://plugin.video.example/','1',query]
        runpy.run_path(str(root/'main.py'),run_name='__main__')
    execute(''); assert len(listing)==3 and all(x[3] for x in listing) and len(end)==1
    folders=[x[1] for x in listing]
    all_items=[]
    for folder in folders:
        execute('?'+folder.split('?',1)[1]); assert len(end)==1 and all(not x[3] and x[2].props['IsPlayable']=='true' for x in listing)
        all_items.extend((x[1],x[2].label) for x in listing)
    assert len(all_items)==9
    expected_urls={m['url'] for g in rows for m in g['movies']}; got_urls=set()
    for url,label in all_items:
        execute('?'+url.split('?',1)[1]); assert len(resolved)==1 and resolved[0][0][1] is True
        got_urls.add(resolved[0][1]['listitem'].path)
    assert got_urls==expected_urls
    print('REAL EXAMPLE HOST SIMULATION PASSED: 3 category callbacks, 9 playable item callbacks, 9 resolved URLs. No Android runtime or network playback tested.')
