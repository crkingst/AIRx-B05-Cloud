#!/usr/bin/env python3
"""Apply the private AIRx development overlay to a pinned Kodi source checkout."""
from pathlib import Path
import argparse, shutil, re, xml.etree.ElementTree as ET
from PIL import Image, ImageOps
HERE=Path(__file__).resolve().parent
IDENTITY={"COMPANY_NAME":"AIRx", "DEV_NAME":"AIRx development", "APP_PACKAGE":"com.airx.firetv.b05", "PACKAGE_IDENTITY":"AIRx.PersonalMediaCenter", "PACKAGE_DESCRIPTION":"AIRx personal media center - independent development fork of Kodi."}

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

def apply(src):
    version=src/'version.txt'; home=src/'addons/skin.estuary/xml/Home.xml'
    for p in [version,home,src/'tools/android/packaging/Makefile.in']:
        if not p.is_file(): raise FileNotFoundError(p)
    patch_version(version)
    strings=src/'tools/android/packaging/xbmc/strings.xml.in'
    text=strings.read_text(encoding='utf-8')
    if '@APP_NAME@' in text: strings.write_text(text.replace('@APP_NAME@','AIRx'), encoding='utf-8')
    elif '<string name="app_name">AIRx</string>' not in text: raise ValueError('Unexpected Android label template')
    ET.parse(HERE/'overlay/Home.xml')
    shutil.copyfile(HERE/'overlay/Home.xml',home)
    media=src/'tools/android/packaging/media'
    for p in media.rglob('ic_launcher.png'): replace_art(p,HERE/'branding/icon.png')
    for p in media.rglob('banner.png'): replace_art(p,HERE/'branding/banner.png')
    for name,art in [('applaunch_screen.png','banner.png'),('icon80x80.png','icon.png'),('Splash.png','banner.png')]:
        p=src/'media'/name
        if p.exists(): replace_art(p,HERE/'branding'/art)
    print('AIRx Android identity, launcher label and four-button home overlay applied; native Kodi library name retained. Other upstream screens remain intact.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);apply(p.parse_args().source)
