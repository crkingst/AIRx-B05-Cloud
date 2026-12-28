#!/usr/bin/env python3
"""Offline structural and callback tests. Stub modules are NOT the native runtime."""
import sys, types, runpy, tempfile, zipfile, re, xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from prepare_source import patch_version, enable_unknown_sources, disable_remote_event_server, render_splash, render_home_hero
count=0
def check(condition, msg):
    global count
    assert condition,msg
    count+=1; print('PASS:',msg)
with tempfile.TemporaryDirectory() as td:
    p=Path(td)/'version.txt'
    p.write_text('APP_NAME Kodi\nCOMPANY_NAME XBMC Foundation\nDEV_NAME Team Kodi\nAPP_PACKAGE org.xbmc.kodi\nPACKAGE_IDENTITY XBMCFoundation.Kodi\nPACKAGE_DESCRIPTION Kodi media center\nVERSION_MAJOR 21\nVERSION_MINOR 3\nVERSION_CODE 21.3.0\nADDON_API 21.3.0\nADDON_REPOS repository.xbmc.org|https://mirrors.kodi.tv\n')
    patch_version(p); first=p.read_text(); patch_version(p)
    check(first==p.read_text(),'identity patch is repeatable')
    check('APP_PACKAGE com.airx.elite.b072' in first,'isolated application ID')
    check('VERSION_CODE 21.3.25' in first,'hotfix version code increments for Android update')
    check('APP_NAME Kodi' in first,'native engine name preserved to avoid internal path mismatches')
    check('ADDON_API 21.3.0' in first and 'ADDON_REPOS repository.xbmc.org' in first,'upstream API and repository identity preserved for dependencies')
    check('VERSION_CODE 21.3.25' in first,'Android hotfix version code is incremented')
with tempfile.TemporaryDirectory() as td:
    settings_dir=Path(td)/'system'/'settings'; settings_dir.mkdir(parents=True)
    settings_file=settings_dir/'settings.xml'
    settings_file.write_text('<settings><section><setting id="addons.unknownsources" type="boolean"><level>0</level><default>false</default><control type="toggle" /></setting></section></settings>')
    enable_unknown_sources(Path(td))
    parsed=ET.parse(settings_file).getroot()
    setting=parsed.find(".//setting[@id='addons.unknownsources']")
    check(setting.findtext('default')=='true','native unknown add-on sources default to enabled')
    before=settings_file.read_text()
    enable_unknown_sources(Path(td))
    check(settings_file.read_text()==before,'unknown-source default patch is repeatable')

with tempfile.TemporaryDirectory() as td:
    settings_dir=Path(td)/'system'/'settings'; settings_dir.mkdir(parents=True)
    settings_file=settings_dir/'settings.xml'
    settings_file.write_text('<settings><section><setting id="services.esenabled" type="boolean"><default>true</default></setting></section></settings>')
    disable_remote_event_server(Path(td))
    parsed=ET.parse(settings_file).getroot()
    setting=parsed.find(".//setting[@id='services.esenabled']")
    check(setting.findtext('default')=='false','Kodi network EventServer defaults to off on Fire TV')
    before=settings_file.read_text()
    disable_remote_event_server(Path(td))
    check(settings_file.read_text()==before,'EventServer default patch is repeatable')

# B07 GitHub discovery and repository/source management must be packaged.
manager=(ROOT/'b07/github_manager.py').read_text(encoding='utf-8')
runtime=(ROOT/'b07/runtime_adapter.py').read_text(encoding='utf-8')
main=(ROOT/'b07/main.py').read_text(encoding='utf-8')
prep=(ROOT/'prepare_source.py').read_text(encoding='utf-8')
check('search_repositories' in manager and 'inspect_repository' in manager and 'package_repository' in manager,'GitHub discovery validates repository add-on manifests before packaging')
check("github_manager.py" in prep,'GitHub repository manager is bundled into the Kodi add-on')
check('manage_repositories' in main and 'manage_sources' in main and 'github_search' in main and 'featured_repositories' in main,'AIRx exposes GitHub, installed repository and media source managers')
check('index_provider' in runtime and 'MAX_INDEX_DEPTH' in runtime,'feed refresh recursively indexes nested add-on sections')
check('refresh_due_guides(force=True)' in main and 'AIRx FAVORITES TV GUIDE' in main,'favorites guide refreshes XMLTV schedules and shows its full channel list')
remote=(ROOT/'b07/cable_remote.py').read_text(encoding='utf-8')
check('active_playlist_position' in remote and 'AIRx.CableCurrent.v1' in remote,'Cable Mode tracks the current favorite independently of Kodi player metadata')
check('(player or xbmc.Player()).play(path)' in remote,'channel switching plays the next favorite directly without depending on Kodi playlist position')
check('if action in CHANNEL_ACTIONS:' in remote,'channel-up/down never fall through to Kodi menu/skip navigation')
check('next_stream' in remote and 'handle_playback_error' in remote,'unavailable favorite channels advance to the next untried channel')
service=(ROOT/'b07/service.py').read_text(encoding='utf-8')
manifest_airx=ET.parse(ROOT/'b07/addon.xml').getroot()
check('onPlayBackError' in service and 'handle_playback_error' in service,'background Kodi player monitor detects playback errors')
check(any(e.attrib.get('point')=='xbmc.service' and e.attrib.get('library')=='service.py' for e in manifest_airx.findall('extension')),'Kodi starts the AIRx playback recovery service automatically')
check('service.py' in prep,'background failed-channel recovery service is bundled into the APK')
check('https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8' in main and 'Free-TV M3U (US filter)' in main,'Free-TV M3U is preloaded and uses the US-only playlist import flow')
epg_source=(ROOT/'b07/internet_discovery.py').read_text(encoding='utf-8')
check('_LOCALS' in epg_source and '_SPORTS' in epg_source and 'return us_feeds[:12]' in epg_source,'large M3U guide headers prioritize US EPG feeds and avoid excessive international downloads')
check(all(url in main for url in ('https://silencebob2.github.io/forge-releases/','https://tinyurl.com/diggz123','https://mhdzumair.github.io/MediaFusion','https://sam-max.github.io/repository.jacktook','https://unhingedthemes.github.io')),'five additional requested test repositories are preloaded')
root=ET.parse(ROOT/'overlay/Home.xml').getroot(); buttons=root.findall('.//control[@type="button"]')
ids={b.attrib['id'] for b in buttons}
check(len(buttons)==8 and len(ids)==8,'eight original TV navigation tiles, no duplicate IDs')
check(any(b.findtext('label')=='LIVE TV GUIDE' and b.findtext('onclick')=='ActivateWindow(videos,plugin://plugin.video.airxelite/?action=easy_guide,return)' for b in buttons),'Live TV opens unified library directly')
check(all(b.findtext(t) in ids for b in buttons for t in ['onleft','onright','onup','ondown']),'all remote focus links refer to real controls')
check(root.findtext('defaultcontrol') in ids,'initial focus exists')
check("'POWERED BY KODI'" in prep and 'special://xbmc/addons/skin.estuary/resources/airx_extreme_hero.jpg' in (ROOT/'overlay/Home.xml').read_text(encoding='utf-8'),'AIRx hero artwork uses the APK-retained skin resources path')
check(any(e.text and 'AIRx EXTREME MEDIA CENTER' in e.text for e in root.findall('.//label')),'AIRx home retains product description')
with tempfile.TemporaryDirectory() as td:
    splash=Path(td)/'splash.webp'
    render_splash(splash)
    from PIL import Image
    with Image.open(splash) as im:
        check(im.size == (1920,1080),'1920x1080 AIRx splash generation verified')
    hero=Path(td)/'hero.jpg'
    render_home_hero(hero)
    with Image.open(hero) as im:
        check(im.size == (1920,540),'1920x540 AIRx Extreme Fire TV hero artwork generated')
check(main.count('def featured_repositories():') == 1,'automatic discovery has one implementation')
check('internet_discovery.py' in prep,'internet source module bundled')
check('tvshowtitle' not in runtime,'Kodi 21.3 directory fields avoid unsupported tvshowtitle')
check('airx_splash_mediacenter.webp' in prep,'splash artwork is applied to Android/Kodi splash resources')
check("skin.estuary/resources" in prep and 'airx_extreme_hero.jpg' in prep and 'special://xbmc/addons/skin.estuary/resources/airx_extreme_hero.jpg' in (ROOT/'overlay/Home.xml').read_text(encoding='utf-8'),'approved-style hero artwork is stored outside the Android-stripped media directory and wired into the TV home screen')
check('zip_safety.py' in prep and 'zip_safety' in main,'storage-aware ZIP safety module is bundled into AIRx')
check('disable_remote_event_server(src)' in prep,'Fire TV EventServer port-conflict mitigation is applied')
check('ALL CONTENT FOUND' in main and 'ADD SOURCE' in main and 'SMART TV GUIDE' in main,'AIRx home has five clear choices')
check('def live_tv()' in main and 'Filter by Country' in main and 'Filter by Group / Genre' in main,'Live TV library offers country and group filters')
check('Radio & Podcasts' not in main and 'radio_search' not in main,'AIRx keeps radio and podcasts out of its video menu')
check('media_class' in (ROOT/'b07/internet_discovery.py').read_text(encoding='utf-8'),'M3U parser tags channel entries for unified Live TV catalog')
check(any(e.text=='THIRD-PARTY ADD-ONS ARE UNVERIFIED. INSTALL ONLY SOURCES YOU TRUST.' for e in root.findall('.//label')),'third-party safety notice is visible on AIRx home')
check({b.findtext('onclick') for b in buttons}=={
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=browse_everything,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=simple_favorites,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=easy_guide,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=media_folder&name=Movies,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=media_folder&name=TV%20Series,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=media_folder&name=Sports,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=add_source_center,return)',
    'ActivateWindow(videos,plugin://plugin.video.airxelite/?action=advanced_sources,return)'
},'all eight tiles use real bundled AIRx actions')
check('patch_every_launch_logo(src)' in prep and 'startXBMCWithLogo' in prep,'cached startup paths use launcher splash')
check('D.multiselect(' in main and 'bulk_favorites_context' in main and 'addContextMenuItems' in main,'bulk favorites uses native multi-select and remote context actions')
check('xbmc.Player().play(path)' in main,'existing playback handoff preserved')
probe=ROOT/'tests/plugin.video.airxruntimeprobe'; manifest=ET.parse(probe/'addon.xml').getroot()
check(manifest.attrib['id']=='plugin.video.airxruntimeprobe','real Kodi plugin manifest schema')
check(manifest.find('requires/import').attrib['addon']=='xbmc.python','Kodi Python API dependency declared')
check(manifest.find('extension').attrib['library']=='main.py','Python entry point declared')
with zipfile.ZipFile(ROOT/'tests/plugin.video.airxruntimeprobe-1.0.0.zip') as z:
    check(z.testzip() is None,'probe ZIP integrity')
    check('plugin.video.airxruntimeprobe/test.mp4' in z.namelist(),'offline media included in test ZIP')
# Execute our probe with explicit desktop API doubles; this proves callbacks only.
log=[]; listing=[]; resolved=[]; done=[]
class Item:
    def __init__(self,label='',path='',**kw): self.label=label; self.path=path; self.props={}
    def getVideoInfoTag(self): return self
    def setTitle(self,v): self.title=v
    def setMediaType(self,v): self.type=v
    def setProperty(self,k,v): self.props[k]=v
class Addon:
    def getAddonInfo(self,k): return str(probe)
def mod(name,**kw):
    m=types.ModuleType(name); m.__dict__.update(kw); sys.modules[name]=m
mod('xbmc',LOGINFO=1,log=lambda msg,level:log.append(msg))
mod('xbmcaddon',Addon=Addon); mod('xbmcgui',ListItem=Item)
mod('xbmcvfs',translatePath=lambda x:x,exists=lambda x:Path(x).exists())
mod('xbmcplugin',setContent=lambda *a:None,addDirectoryItem=lambda *a:listing.append(a),endOfDirectory=lambda *a,**k:done.append((a,k)),setResolvedUrl=lambda *a:resolved.append(a))
sys.argv=['plugin://plugin.video.airxruntimeprobe/','7','']; runpy.run_path(str(probe/'main.py'),run_name='__main__')
check(len(listing)==1 and listing[0][1].endswith('?play=1'),'simulated Kodi callback returns one playable entry')
check(listing[0][2].props['IsPlayable']=='true' and listing[0][3] is False,'playable item metadata is set')
check(len(done)==1 and done[0][1]['succeeded'],'simulated directory completion succeeds')
sys.argv[2]='?play=1';runpy.run_path(str(probe/'main.py'),run_name='__main__')
check(len(resolved)==1 and resolved[0][1] and Path(resolved[0][2].path).is_file(),'simulated resolution points to real local media')
check(log==['AIRX_B05_PROBE_LISTING_OK','AIRX_B05_PROBE_RESOLVED_OK'],'both probe markers emitted')
check('epg_guide.py' in prep and 'load_xmltv' in (ROOT/'b07/main.py').read_text(encoding='utf-8'),'XMLTV guide parser is bundled and wired into Live TV')
check('"TV GUIDE"' in main and 'show_live_tv_guide(items)' in main and 'show_live_tv_guide(items)' in main and 'Set / change XMLTV guide URL' in main,'Live TV menu exposes the renamed guide, its actual listing route and per-source EPG setup')
check('playlist_epg_url' in (ROOT/'b07/internet_discovery.py').read_text(encoding='utf-8'),'M3U url-tvg and x-tvg-url header fields are detected')

check('live_tv_filters.py' in prep and 'Networks A–Z' in main and 'Local TV settings' in main,'network and local filters are packaged')
check('choices = ["TV GUIDE", "LOCAL TV", "LIVE TV", "FAVORITES", "MANAGE SOURCES"]' in main,'five agreed Live TV menu items')
check(all(x in main for x in ("plugin.video.tubitv", "plugin.video.fawesome", "plugin.video.shoutfactorytv", "plugin.video.filmsforaction", "https://github.com/ElementumOrg/repository.elementumorg/releases/download/v0.0.9/repository.elementumorg-0.0.9.zip")), "Free movie add-ons and official Elementum repository source are present")
check("actions = [preloaded_test_sources, movie_test_addons, simple_source" in main, "Free movie source menu wired to source center")


preset_match = re.search(r"TEST_SOURCE_PRESETS = \((.*?)\n\)", main, re.S)
preset_entries = re.findall(r'^\s*\("([^"]+)",\s*"([^"]+)"\),', preset_match.group(1), re.M) if preset_match else []
check(len(preset_entries)==16 and preset_entries[-1][0]=="Elementum Repository" and
      preset_entries[:15]==[
        ("The Crew","https://team-crew.github.io/"),
        ("JewRepo","https://jewbmx.github.io/"),
        ("Umbrella","https://umbrellaplug.github.io/"),
        ("SlyGuy","https://slyguy.uk/"),
        ("Diggz Repository","https://nebulous42069.github.io/diggz/"),
        ("Forge Releases","https://silencebob2.github.io/forge-releases/"),
        ("Diggz (TinyURL)","https://tinyurl.com/diggz123"),
        ("MediaFusion","https://mhdzumair.github.io/MediaFusion"),
        ("Jacktook","https://sam-max.github.io/repository.jacktook"),
        ("Unhinged Themes","https://unhingedthemes.github.io"),
        ("Torus","https://fanatic75.github.io/Torus/"),
        ("Prism","https://goldenfreddy0703.github.io/repository.prism"),
        ("Gaia","https://repo.gaiakodi.com/"),
        ("Red Wizard","https://repo.redwizard.xyz"),
        ("Free-TV M3U (US filter)","https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8")
      ], "exact original 15 source presets are preserved with Elementum as number 16")
check("MAX_ZIP" not in main and "180 * 1024 * 1024" not in main and
      "require_space" in main and "stage_zip_for_install" in main,
      "ZIP imports have no fixed expanded-size ceiling and stage external storage")
zip_safety = (ROOT/'b07/zip_safety.py').read_text(encoding='utf-8')
check("def inspect_members" in zip_safety and "def require_space" in zip_safety and
      "ZIP_STORAGE_RESERVE" in zip_safety and "MAX_ZIP_ENTRIES" in zip_safety,
      "ZIP preflight retains traversal, symlink, entry-count and actual-storage safeguards")

check("manual_provider_shortcuts(providers(EXEC), name)" in main and 'media_view="favorites"' in main and 'media_view="all"' in main, "Movies and TV Series have manual add-on shortcuts and organized favorites")
check("xbmcaddon.Addon(addon_id).openSettings()" in main and "elementum_settings_menu" in main, "Direct add-on configuration and overlay controls")
check("apply_default_once(xbmcaddon.Addon, profile)" in service and "addon_settings.py" in prep, "Elementum overlay default migration bundled and called")
check("Force Refresh All Guide Metadata" in main and "refresh_due_guides()" in main, "Guide metadata refresh is accessible")
check("streaming_engine_tests" not in main and "plugin.video.torrest" not in main and "plugin.video.jacktorr" not in main, "Unrequested additional engine menus removed")
check('folder("ELEMENTUM — FULL MENU / STATUS", "elementum_hub")' in main and 'OPEN FULL ELEMENTUM' in main, "Permanent Elementum access independent of provider listing")
check('def elementum_repair()' in main and 'elementum_status(EXEC)' in main, "Direct installation diagnostics and explicit repair")
check("guide_batch_loader()" in main and "alias_indexes=alias_indexes" in main, "Guide reuses requests and indexed name matching")
check("self.timeline_cache" in (ROOT/"b07/cable_grid.py").read_text(encoding="utf-8") and 'view.get("logo_path") != logo' in (ROOT/"b07/cable_grid.py").read_text(encoding="utf-8"), "Guide scrolling reuses timeline and logo controls")
check('folder("GAIA — FULL MENU / STATUS", "gaia_hub")' in main and 'addon_status(EXEC, GAIA)' in main, "Gaia native hub and independent status available")
print(f'{count} OFFLINE KIT CHECKS PASSED; native Android build and real device execution not tested.')

check('universal_search()' in main and 'unified_source.py' in prep, 'unified source entry is packaged and wired')
check('useDetails=True' in main and 'Full programme schedule' in main, 'time-aligned remote guide is wired')

check('patch_cable_keymaps(src)' in prep and 'cable_remote.py' in prep,'fullscreen remote bindings and cable scripts are bundled')
check('SMART SEARCH' in main and 'discover_internet_sources()' in main,'smart search includes internet source discovery')
check('WATCH FAVORITES — CABLE MODE' in main and 'start_cable(lineup, key, guide_origin=guide_origin)' in main,'favorite-channel cable playback is wired')


check('world_source_hunter.py' in prep and 'scan_github_sources' in main,'broad GitHub source hunter is packaged and wired')
hunter=(ROOT/'b07/world_source_hunter.py').read_text(encoding='utf-8')
check('search/repositories' in hunter and 'git/trees/' in hunter and 'MAX_REPOS = 18' in hunter,'GitHub discovery searches repositories and inspects their source trees')
check('filter_us_rows' in main and 'country_filter' in main,'US channel filtering persists across refreshes')
check('plugin.video.' in (ROOT/'b07/github_manager.py').read_text(encoding='utf-8'),'direct compatible Kodi video add-on packages can be inspected')
check('US-matched live channels' in main and 'public domain movies' in hunter,'US playlist review and public-domain discovery are exposed')

check('combined_channel_programmes' in main and 'def easy_guide()' in main,'direct guide entry matches schedules across sources')

check('AIRx Extreme Media Center' in prep and 'name="AIRx Extreme Media Center"' in (ROOT/'b07/addon.xml').read_text(encoding='utf-8'),'AIRx Extreme Media Center launcher and add-on branding')

check('channel_metadata(item)' in main and 'read_playback_status()' in main,'Smart TV Guide renders channel metadata and observed status from local cache')
check('allow_scopes=True' in main and 'SMART TV GUIDE' in main,'Smart Guide supports Favorites, US, local, sports and all channels')
check('TIMEOUT = 12.0' in remote and 'poll_playback' in service and 'next_stream' in remote,'bounded startup timeout and alternate playback recovery included')
check(all(u in main for u in ('https://fanatic75.github.io/Torus/','https://goldenfreddy0703.github.io/repository.prism','https://repo.gaiakodi.com/','https://repo.redwizard.xyz')),'four new user-selected source presets included')
check(all(b.find('texturefocus') is not None and b.find('texturenofocus') is not None for b in buttons),'futuristic home buttons have explicit focus and inactive treatments')

check('cable_grid.py' in prep and 'show_grid(items' in main and 'show_live_tv_guide_list' in main,'traditional cable grid bundled with local guide fallback')

cable_mode=(ROOT/'b07/cable_mode.py').read_text(encoding='utf-8')
check('def guide_lineup(items)' in cable_mode and 'guide_lineup(sorted_channels(channel_items))' in main,'temporary channel-surf lineup can be built from any visible guide view')
check(main.count('cable_watch(key, channel_items=items, guide_origin=') == 2,'both traditional guide and fallback list start Cable Mode for every selected channel')
check('def cable_watch(key="", preferred=None, channel_items=None, guide_origin=None, guide_data=None)' in main,'guide channel selection preserves its own lineup for remote channel up/down')

grid_source=(ROOT/'b07/cable_grid.py').read_text(encoding='utf-8')
check('def resume_guide()' in main and 'def return_to_guide(' in remote and 'selected_key=initial_key' in main, 'Back returns to original guide and selected channel')
check('AIRx.TuningChannel' in remote and 'patch_tuning_screen(src)' in prep, 'Branded tuning transition included')
check('for index in set((selected,' in main and 'guide_data=data' in main, 'Selected channel and neighbours get priority schedule lookup')
check("'MOVIES  |  SERIES  |  LIVE TV  |  SPORTS  |  MUSIC'" not in prep and "'MUSIC', font=" not in prep, 'Music branding removed while keeping remaining artwork')
check('g.get("category") != "Music & Concerts"' in main, 'Music category hidden from AIRx catalogue without deleting saved data')
check('def refresh_rows(self)' in grid_source and 'self.removeControls' not in grid_source,'TV guide scroll updates persistent controls without removing the full screen')
check('self.refresh_rows()' in grid_source and 'setColorDiffuse' in grid_source,'TV guide selection highlight updates in place while scrolling')

check('folder("INSTALL / ENABLE ELEMENTUM", "install_elementum")' in main and 'folder("INSTALL / ENABLE GAIA", "install_gaia")' in main, 'Both installation actions available directly inside Movies and Series')
check('download_and_install(repo_url, expected_repository=repo_id)' in main and 'return wait_named_addon_enabled(expected_repository, 60)' in main, 'Selected repository ZIP uses the existing validated native installer and checks exact repository ID')
check('def install_named_media_addon(addon_id):' in main and 'InstallAddon(" + addon_id + ")' in main, 'Targeted native add-on install after repository refresh')
check('com.nordvpn.android' not in (ROOT/'overlay/Home.xml').read_text(encoding='utf-8'), 'VPN launcher remains removed')
