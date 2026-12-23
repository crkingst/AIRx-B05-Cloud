#!/usr/bin/env python3
"""Apply the private AIRx development overlay to a pinned Kodi source checkout."""
from pathlib import Path
import argparse, shutil, re, xml.etree.ElementTree as ET
from PIL import Image, ImageOps
import importlib.util
HERE=Path(__file__).resolve().parent
IDENTITY={"COMPANY_NAME":"AIRx", "DEV_NAME":"AIRx development", "APP_PACKAGE":"com.airx.elite.b07", "PACKAGE_IDENTITY":"AIRx.EliteMediaHub", "PACKAGE_DESCRIPTION":"AIRx Universal Entertainment Hub - independent development fork of Kodi."}

def patch_version(path):
    lines=path.read_text(encoding='utf-8').splitlines(); seen=set(); out=[]
    for line in lines:
        key,sep,value=line.partition(' ')
        if key in IDENTITY:
            if key in seen: raise ValueError(f'duplicate version key {key}')
            out.append(f'{key} {IDENTITY[key]}'); seen.add(key)
        else: out.append(line)
    if seen!=set(IDENTITY): raise ValueError(f'missing version keys: {set(IDENTITY)-seen}')
    if 'VERSION_MAJOR 21' not in lines or 'VERSION_MINOR 3' not in lines: raise ValueError('Expected 21.3 Omega source')
    path.write_text('\n'.join(out)+'\n',encoding='utf-8')

def replace_art(path, art):
    with Image.open(path) as old: size=old.size
    with Image.open(art) as new:
        new=ImageOps.contain(new.convert('RGBA'),size,getattr(Image,"Resampling",Image).LANCZOS)
        bg=Image.new('RGBA',size,(7,20,35,255)); bg.alpha_composite(new,((size[0]-new.width)//2,(size[1]-new.height)//2))
        bg.save(path)

def enable_unknown_sources(src):
    """Default Kodi's native third-party add-on source switch to ON in AIRx."""
    path=src/'system/settings/settings.xml'
    if not path.is_file(): raise FileNotFoundError(path)
    original=path.read_text(encoding='utf-8')
    root=ET.fromstring(original)
    matches=root.findall(".//setting[@id='addons.unknownsources']")
    if len(matches)!=1: raise ValueError(f'Expected one addons.unknownsources setting, found {len(matches)}')
    defaults=matches[0].findall('default')
    if len(defaults)!=1: raise ValueError('Expected one default value for addons.unknownsources')
    current=(defaults[0].text or '').strip().lower()
    if current=='false':
        pattern=re.compile(r'(<setting\s+id="addons\.unknownsources"[^>]*>.*?<default>)\s*false(\s*</default>.*?</setting>)',re.S)
        updated,count=pattern.subn(lambda m:m.group(1)+'true'+m.group(2),original,count=1)
        if count!=1: raise ValueError('Could not safely change addons.unknownsources default')
        ET.fromstring(updated)
        path.write_text(updated,encoding='utf-8')
    elif current!='true':
        raise ValueError(f'Unexpected addons.unknownsources default: {current!r}')
    print('Kodi native unknown add-on sources default to ON; update policy remains unchanged.')


def install_elite_addon(src):
    addon='plugin.video.airxelite'
    dest=src/'addons'/addon
    dest.mkdir(parents=True,exist_ok=True)
    for name in ['addon.xml','main.py','runtime_adapter.py','smartlibrary.py','github_manager.py']:
        shutil.copyfile(HERE/'b07'/name,dest/name)
    manifest=src/'system/addon-manifest.xml'
    original=manifest.read_text(encoding='utf-8')
    line='  <addon>'+addon+'</addon>'
    if line not in original:
        if original.count('</addons>')!=1: raise ValueError('Unexpected system addon manifest')
        manifest.write_text(original.replace('</addons>',line+'\n</addons>'),encoding='utf-8')
    ET.parse(manifest)
    install=src/'cmake/installdata/common/addons.txt'
    data=install.read_text(encoding='utf-8')
    glob='addons/'+addon+'/*'
    if glob not in data.splitlines():
        install.write_text(data.rstrip()+'\n'+glob+'\n',encoding='utf-8')


def load_overlay(rel):
    spec=importlib.util.spec_from_file_location(Path(rel).stem,HERE/rel)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def apply(src):
    version=src/'version.txt'; home=src/'addons/skin.estuary/xml/Home.xml'
    for p in [version,home,src/'tools/android/packaging/Makefile.in']:
        if not p.is_file(): raise FileNotFoundError(p)
    patch_version(version)
    enable_unknown_sources(src)
    install_elite_addon(src)
    load_overlay('b07/native_overlay.py').apply_native_install(src)
    strings=src/'tools/android/packaging/xbmc/strings.xml.in'
    text=strings.read_text(encoding='utf-8')
    if '@APP_NAME@' in text: strings.write_text(text.replace('@APP_NAME@','AIRx Elite Media HUB'), encoding='utf-8')
    elif '<string name="app_name">AIRx Elite Media HUB</string>' not in text: raise ValueError('Unexpected Android label template')
    ET.parse(HERE/'overlay/Home.xml')
    shutil.copyfile(HERE/'overlay/Home.xml',home)
    media=src/'tools/android/packaging/media'
    for p in media.rglob('ic_launcher.png'): replace_art(p,HERE/'branding/icon.png')
    for p in media.rglob('banner.png'): replace_art(p,HERE/'branding/banner.png')
    for name,art in [('applaunch_screen.png','banner.png'),('icon80x80.png','icon.png'),('Splash.png','banner.png')]:
        p=src/'media'/name
        if p.exists(): replace_art(p,HERE/'branding'/art)
    load_overlay('branding/airx_splash.py').apply_splash(src)
    layout=src/'tools/android/packaging/xbmc/res/layout/activity_splash.xml'
    xml=layout.read_text(encoding='utf-8')
    xml=xml.replace('android:scaleType="centerCrop"','android:scaleType="fitCenter"')
    xml=xml.replace('android:textSize="16dp"','android:textSize="14sp"')
    layout.write_text(xml,encoding='utf-8')
    java=src/'tools/android/packaging/xbmc/src/Splash.java.in'
    code=java.read_text(encoding='utf-8')
    for old in ('Clearing cache...', 'External storage OK...', 'Starting @APP_NAME@...', 'Preparing for first run. Please wait...'):
        code=code.replace('"'+old+'"','"Preparing AIRx..."')
    java.write_text(code,encoding='utf-8')
    print('AIRx startup branding, native installer and home overlay applied.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);apply(p.parse_args().source)
