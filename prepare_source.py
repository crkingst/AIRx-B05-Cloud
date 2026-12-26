#!/usr/bin/env python3
"""Apply the private AIRx development overlay to a pinned Kodi source checkout."""
from pathlib import Path
import argparse, shutil, re, xml.etree.ElementTree as ET
from PIL import Image, ImageOps, ImageDraw, ImageFont
HERE=Path(__file__).resolve().parent
IDENTITY={"COMPANY_NAME":"AIRx", "DEV_NAME":"AIRx development", "APP_PACKAGE":"com.airx.elite.b072", "PACKAGE_IDENTITY":"AIRx.EliteMediaHub.B072", "PACKAGE_DESCRIPTION":"AIRx Media Center B08.1 Final - Traditional Cable Grid and Fast Cable Mode - powered by Kodi.", "VERSION_CODE":"21.3.14"}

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
        if path.suffix.lower() in ('.jpg','.jpeg'):
            bg.convert('RGB').save(path,quality=94)
        else:
            bg.save(path)

def disable_remote_event_server(src):
    """Avoid EventServer port conflicts on Fire TV; local IR/CEC/ADB controls are unaffected."""
    path=src/'system/settings/settings.xml'
    if not path.is_file(): raise FileNotFoundError(path)
    original=path.read_text(encoding='utf-8')
    root=ET.fromstring(original)
    matches=root.findall(".//setting[@id='services.esenabled']")
    if len(matches)!=1: raise ValueError(f'Expected one services.esenabled setting, found {len(matches)}')
    defaults=matches[0].findall('default')
    if len(defaults)!=1: raise ValueError('Expected one services.esenabled default')
    current=(defaults[0].text or '').strip().lower()
    if current=='true':
        pattern=re.compile(r'(<setting\s+id="services\.esenabled"[^>]*>.*?<default>)\s*true(\s*</default>.*?</setting>)',re.S)
        updated,count=pattern.subn(lambda m:m.group(1)+'false'+m.group(2),original,count=1)
        if count!=1: raise ValueError('Could not safely disable Kodi EventServer default')
        ET.fromstring(updated)
        path.write_text(updated,encoding='utf-8')
    elif current!='false':
        raise ValueError(f'Unexpected services.esenabled default: {current!r}')
    print('Kodi network EventServer defaults to OFF to avoid Fire TV port conflicts; physical Fire TV remote and local playback remain available.')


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
    for name in ['addon.xml','main.py','runtime_adapter.py','smartlibrary.py','github_manager.py','internet_discovery.py','epg_guide.py','live_tv_filters.py','unified_source.py','cable_mode.py','cable_grid.py','cable_remote.py','service.py','world_source_hunter.py']:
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


def render_splash(path):
    """Render sharp TV-sized fallback art; an approved original asset takes precedence."""
    if path.is_file():
        with Image.open(path) as im:
            im.verify()
        return
    from math import hypot
    w,h=1920,1080
    im=Image.new('RGB',(w,h))
    pix=im.load()
    for y in range(h):
        for x in range(w):
            a=max(0,1-hypot((x-520)/1150,(y-420)/850))
            b=max(0,1-hypot((x-1620)/800,(y-890)/700))
            pix[x,y]=(int(5+10*a+44*b),int(13+32*a+14*b),int(28+65*a+4*b))
    d=ImageDraw.Draw(im)
    fonts=Path('/usr/share/fonts/truetype/dejavu')
    def font(size,bold=False):
        return ImageFont.truetype(str(fonts/('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')),size)
    d.arc((90,60,1830,965),200,345,fill='#03bfff',width=12)
    d.arc((80,70,1830,970),20,170,fill='#ffad28',width=9)
    big=font(320,True)
    a=d.textlength('AIR',font=big); b=d.textlength('x',font=big)
    x=(w-a-b)/2
    d.text((x,415),'AIR',font=big,fill='#d6f2ff',stroke_width=4,stroke_fill='#2099e9',anchor='lm')
    d.text((x+a,415),'x',font=big,fill='#ffb42d',stroke_width=3,stroke_fill='#ffdc80',anchor='lm')
    d.text((960,660),'MEDIA CENTER',font=font(65,True),fill='#eef8ff',anchor='mm')
    d.line((480,735,1440,735),fill='#239fdc',width=3)
    d.text((960,813),'Powered by Kodi',font=font(50),fill='#ffcf75',anchor='mm')
    path.parent.mkdir(parents=True,exist_ok=True)
    im.save(path,'WEBP',quality=94)

def patch_every_launch_logo(src):
    """Show the existing Android splash layout before either cached fast path."""
    path=src/'tools/android/packaging/xbmc/src/Splash.java.in'
    text=path.read_text(encoding='utf-8')
    layout='    setContentView(R.layout.activity_splash);\n    mProgress = (ProgressBar) findViewById(R.id.progressBar1);\n    mTextView = (TextView) findViewById(R.id.textView1);\n'
    if text.count(layout)!=1:
        raise ValueError('Unexpected upstream splash layout')
    text=text.replace(layout,'')
    anchor='    super.onCreate(savedInstanceState);\n'
    if text.count(anchor)!=1:
        raise ValueError('Unexpected upstream splash onCreate')
    text=text.replace(anchor,anchor+'\n'+layout+'    mProgress.setVisibility(View.INVISIBLE);\n    mTextView.setText("Loading AIRx Media Center...");\n')
    # A brief, non-blocking window allows a cached launch to paint the logo.
    fast='        startXBMC();\n        return;'
    if text.count(fast)!=1:
        raise ValueError('Unexpected running-app fast path')
    text=text.replace(fast,'        startXBMCWithLogo();\n        return;')
    fast='      startXBMC();\n      return;'
    if text.count(fast)!=1:
        raise ValueError('Unexpected cached-assets fast path')
    text=text.replace(fast,'      startXBMCWithLogo();\n      return;')
    marker='  protected void startXBMC()\n'
    if text.count(marker)!=1:
        raise ValueError('Unexpected native startup method')
    text=text.replace(marker,'''  private void startXBMCWithLogo()
  {
    // Deep links must retain the original immediate handoff.
    if (!Intent.ACTION_MAIN.equals(getIntent().getAction()))
    {
      startXBMC();
      return;
    }
    new Handler(Looper.getMainLooper()).postDelayed(() -> {
      if (!isFinishing() && !isDestroyed())
        startXBMC();
    }, 650);
  }

'''+marker)
    path.write_text(text,encoding='utf-8')
    # Keep the actual launcher artwork at TV resolution rather than shrinking
    # it to the upstream icon-sized source. The packaging Makefile copies it.
    with Image.open(HERE/'branding/airx_splash_mediacenter.webp') as art:
        art.convert('RGB').resize((1920,1080),getattr(Image,'Resampling',Image).LANCZOS).save(src/'media/applaunch_screen.png')
    print('AIRx full-screen splash enabled for cached and already-running launcher paths.')


def patch_native_installer(src):
    # Upstream ignores InstallFromZip parameters. Preserve the normal picker
    # and the unknown-sources policy, while passing the approved local ZIP.
    p=src/'xbmc/addons/gui/GUIWindowAddonBrowser.h'
    text=p.read_text(encoding='utf-8')
    old='static void InstallFromZip();'
    if old not in text: raise ValueError('Unexpected Kodi ZIP installer declaration')
    p.write_text(text.replace(old,'static void InstallFromZip(const std::string& selectedPath = {});'),encoding='utf-8')
    p=src/'xbmc/addons/gui/GUIWindowAddonBrowser.cpp'
    text=p.read_text(encoding='utf-8')
    old='void CGUIWindowAddonBrowser::InstallFromZip()'
    if old not in text: raise ValueError('Unexpected Kodi ZIP installer implementation')
    text=text.replace(old,'void CGUIWindowAddonBrowser::InstallFromZip(const std::string& selectedPath)')
    old='    std::string path;\n    if (CGUIDialogFileBrowser::ShowAndGetFile(shares, "*.zip", g_localizeStrings.Get(24041), path))'
    new='    std::string path = selectedPath;\n    if ((!path.empty() && CGUIDialogYesNo::ShowAndGetInput(CVariant{"AIRx"}, CVariant{"Install this selected ZIP?"}, CVariant{path}, CVariant{""})) ||\n        (path.empty() && CGUIDialogFileBrowser::ShowAndGetFile(shares, "*.zip", g_localizeStrings.Get(24041), path)))'
    if old not in text: raise ValueError('Unexpected Kodi ZIP picker')
    p.write_text(text.replace(old,new),encoding='utf-8')
    p=src/'xbmc/interfaces/builtins/AddonBuiltins.cpp'
    text=p.read_text(encoding='utf-8')
    old='CGUIWindowAddonBrowser::InstallFromZip();'
    if old not in text: raise ValueError('Unexpected Kodi ZIP builtin')
    p.write_text(text.replace(old,'CGUIWindowAddonBrowser::InstallFromZip(params.empty() ? std::string{} : params[0]);'),encoding='utf-8')


def patch_cable_keymaps(src):
    """Route fullscreen channel controls through AIRx's persistent favorite-session index."""
    maps = {
        "keyboard.xml": {"up": ("ChapterOrBigStepForward","next"), "down": ("ChapterOrBigStepBack","prev"),
                         "pageup": ("SkipNext","ch_next"), "pagedown": ("SkipPrevious","ch_prev"),
                         "i": ("Info","info"), "backspace": ("Fullscreen","fullscreen"),
                         "browser_back": ("Fullscreen","fullscreen")},
        "remote.xml": {"up": ("ChapterOrBigStepForward","next"), "down": ("ChapterOrBigStepBack","prev"),
                       "pageplus": ("SkipNext","ch_next"), "pageminus": ("SkipPrevious","ch_prev"),
                       "info": ("Info","info"), "back": ("Back","back"), "guide": ("ActivateWindow(TVGuide)","guide")}
    }
    for name, bindings in maps.items():
        path = src/"system"/"keymaps"/name
        original = path.read_text(encoding="utf-8")
        match = re.search(r"<FullscreenVideo>.*?</FullscreenVideo>",original,re.S)
        if not match:
            raise ValueError("Missing FullscreenVideo mapping in "+name)
        section = match.group()
        for key,(old,action) in bindings.items():
            needle = "<"+key+">"+old+"</"+key+">"
            replacement = "<"+key+">RunScript(special://xbmc/addons/plugin.video.airxelite/cable_remote.py,"+action+")</"+key+">"
            if replacement in section:
                continue
            if section.count(needle)!=1:
                raise ValueError("Unexpected fullscreen binding "+name+":"+key)
            section=section.replace(needle,replacement)
        updated=original[:match.start()]+section+original[match.end():]
        ET.fromstring(updated)
        path.write_text(updated,encoding="utf-8")


def apply(src):
    version=src/'version.txt'; home=src/'addons/skin.estuary/xml/Home.xml'
    for p in [version,home,src/'tools/android/packaging/Makefile.in']:
        if not p.is_file(): raise FileNotFoundError(p)
    render_splash(HERE/'branding/airx_splash_mediacenter.webp')
    patch_native_installer(src)
    patch_cable_keymaps(src)
    patch_every_launch_logo(src)
    patch_version(version)
    enable_unknown_sources(src)
    disable_remote_event_server(src)
    install_elite_addon(src)
    strings=src/'tools/android/packaging/xbmc/strings.xml.in'
    text=strings.read_text(encoding='utf-8')
    if '@APP_NAME@' in text: strings.write_text(text.replace('@APP_NAME@','AIRx Media Center'), encoding='utf-8')
    elif '<string name="app_name">AIRx Media Center</string>' not in text: raise ValueError('Unexpected Android label template')
    ET.parse(HERE/'overlay/Home.xml')
    shutil.copyfile(HERE/'overlay/Home.xml',home)
    media=src/'tools/android/packaging/media'
    for p in media.rglob('ic_launcher.png'): replace_art(p,HERE/'branding/icon.png')
    for p in media.rglob('banner.png'): replace_art(p,HERE/'branding/airx_splash_mediacenter.webp')
    for name,art in [('icon80x80.png','icon.png'),('Splash.png','airx_splash_mediacenter.webp'),('splash.jpg','airx_splash_mediacenter.webp')]:
        p=src/'media'/name
        if p.exists(): replace_art(p,HERE/'branding'/art)
    print('AIRx Android identity, launcher label and five-control home overlay and AIRx/Kodi branding applied; native Kodi library name retained. Other upstream screens remain intact.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);apply(p.parse_args().source)
