#!/usr/bin/env python3
"""Apply the private AIRx development overlay to a pinned Kodi source checkout."""
from pathlib import Path
import argparse, shutil, re, xml.etree.ElementTree as ET
from PIL import Image, ImageOps, ImageDraw, ImageFont, ImageFilter
HERE=Path(__file__).resolve().parent
IDENTITY={"COMPANY_NAME":"AIRx", "DEV_NAME":"AIRx development", "APP_PACKAGE":"com.airx.elite.b072", "PACKAGE_IDENTITY":"AIRx.EliteMediaHub.B072", "PACKAGE_DESCRIPTION":"AIRx Extreme Media Center B09.2 Final - Toshiba Fire TV 32-bit ARMv7 - powered by Kodi.", "VERSION_CODE":"21.3.25"}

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
    for name in ['addon.xml','main.py','runtime_adapter.py','smartlibrary.py','github_manager.py','internet_discovery.py','epg_guide.py','live_tv_filters.py','unified_source.py','cable_mode.py','cable_grid.py','cable_remote.py','service.py','addon_settings.py','world_source_hunter.py','zip_safety.py']:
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
    d.text((960,660),'EXTREME MEDIA CENTER',font=font(56,True),fill='#eef8ff',anchor='mm')
    d.line((480,735,1440,735),fill='#239fdc',width=3)
    d.text((960,813),'Powered by Kodi',font=font(50),fill='#ffcf75',anchor='mm')
    path.parent.mkdir(parents=True,exist_ok=True)
    im.save(path,'WEBP',quality=94)


def render_home_hero(path):
    """Create original high-contrast 1920x540 AIRx artwork for Fire TV's home screen."""
    from math import hypot
    w, h = 1920, 540
    im = Image.new('RGB', (w, h))
    pixels = im.load()
    for y in range(h):
        for x in range(w):
            left = max(0.0, 1.0 - hypot((x-250)/900.0, (y-280)/500.0))
            right = max(0.0, 1.0 - hypot((x-1450)/900.0, (y-270)/520.0))
            pixels[x,y] = (
                min(255, int(3 + 10*left + 5*right)),
                min(255, int(9 + 20*left + 24*right)),
                min(255, int(20 + 34*left + 58*right))
            )
    base = im.convert('RGBA')
    glow = Image.new('RGBA', (w,h), (0,0,0,0))
    gd = ImageDraw.Draw(glow)
    gd.arc((-190,-430,2040,850), 195, 345, fill=(0,155,255,190), width=20)
    gd.arc((-120,-390,2000,820), 15, 165, fill=(255,177,55,170), width=12)
    gd.line((55,520,1870,520), fill=(0,155,255,180), width=7)
    base = Image.alpha_composite(base, glow.filter(ImageFilter.GaussianBlur(20)))
    d = ImageDraw.Draw(base)
    font_dir = Path('/usr/share/fonts/truetype/dejavu')
    def font(size, bold=False):
        name = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
        candidate = font_dir/name
        return ImageFont.truetype(str(candidate), size) if candidate.exists() else ImageFont.load_default()

    d.text((70,18), 'AIR', font=font(104,True), fill='#E8F4FF',
           stroke_width=3, stroke_fill='#258FCB')
    d.text((232,18), 'x', font=font(104,True), fill='#FFC04A',
           stroke_width=3, stroke_fill='#A96A18')
    d.line((355,38,355,150), fill='#D9AD55', width=4)
    d.text((400,45), 'AIRx EXTREME MEDIA CENTER', font=font(48,True), fill='#FFD77E')
    d.text((405,108), 'POWERED BY KODI', font=font(27,True), fill='#E8F4FF')

    d.text((82,205), 'STREAM', font=font(80,True), fill='#F4F8FF',
           stroke_width=2, stroke_fill='#1B6FA5')
    d.text((82,292), 'YOUR WORLD', font=font(72,True), fill='#FFC34E',
           stroke_width=2, stroke_fill='#8A5919')
    d.line((88,385,700,385), fill='#1AB8FF', width=5)
    d.text((92,414), 'MOVIES  |  SERIES  |  LIVE TV  |  SPORTS',
           font=font(20,True), fill='#DDEBFA')

    def panel(box):
        d.rounded_rectangle(box, radius=18, fill=(5,20,39,238),
                             outline='#168FD5', width=4)

    panel((755,176,1010,450))
    d.polygon([(785,202),(982,202),(997,245),(775,245)],
              fill='#253C55', outline='#EAF3FF')
    for x in (810,855,900,945):
        d.line((x,205,x+20,244), fill='#F0F5FA', width=5)
    d.rectangle((800,265,965,410), fill='#7B2529', outline='#E7B95B', width=4)
    d.polygon([(800,265),(965,265),(948,410),(818,410)],
              fill='#9B3131', outline='#E7B95B')
    for x,y in ((820,270),(850,260),(880,274),(912,260),(940,276),(835,292),(900,300)):
        d.ellipse((x,y,x+24,y+18), fill='#FFE7B1', outline='#D59A3E', width=2)
    d.text((822,420), 'MOVIES', font=font(19,True), fill='#F7D27C')

    panel((1025,176,1390,450))
    colors = ['#174D78','#402D65','#1D6C79','#5B3C50','#244F72','#38466D']
    for row in range(3):
        for col in range(4):
            x = 1045 + col*82
            y = 198 + row*66
            c = colors[(row*4+col) % len(colors)]
            d.rounded_rectangle((x,y,x+70,y+52), radius=5,
                                fill=c, outline='#6CBFEA', width=2)
            d.line((x+8,y+39,x+61,y+39), fill='#B9D8EE', width=2)
    d.rounded_rectangle((1120,300,1300,382), radius=10,
                        fill='#06172C', outline='#F0C36A', width=3)
    d.text((1150,318), 'LIVE TV', font=font(27,True), fill='#F3F8FF')
    d.text((1146,352), 'WATCH NOW', font=font(15,True), fill='#71D5FF')

    panel((1405,176,1635,450))
    d.arc((1425,205,1615,370), 190, 350, fill='#B9E9FF', width=7)
    for x in range(1435,1615,24):
        d.line((x,215,x,250), fill='#C5EFFF', width=5)
    d.rectangle((1430,345,1610,410), fill='#164E36', outline='#8AD59A', width=3)
    d.line((1520,345,1520,410), fill='#D6E8CF', width=2)
    d.arc((1485,365,1555,430), 180, 360, fill='#D6E8CF', width=2)
    d.ellipse((1492,270,1572,350), fill='#F4F7F9', outline='#1B2632', width=5)
    d.polygon([(1532,271),(1555,284),(1545,311),(1520,307)], fill='#1C2A3A')
    d.polygon([(1493,309),(1518,306),(1530,331),(1510,349)], fill='#1C2A3A')
    d.text((1460,416), 'SPORTS', font=font(19,True), fill='#F7D27C')

    panel((1650,176,1875,450))
    for row in range(2):
        for col in range(2):
            x = 1670 + col * 92
            y = 205 + row * 98
            d.rounded_rectangle((x,y,x+80,y+82), radius=7,
                                fill=colors[row*2+col], outline='#6CBFEA', width=3)
            d.polygon([(x+29,y+23),(x+29,y+59),(x+56,y+41)], fill='#E8F4FF')
    d.text((1710,416), 'SERIES', font=font(19,True), fill='#F7D27C')

    d.line((65,165,1870,165), fill='#B88B3C', width=2)
    d.line((65,492,1870,492), fill='#147FC0', width=3)
    path.parent.mkdir(parents=True, exist_ok=True)
    base.convert('RGB').save(path, 'JPEG', quality=93, optimize=True)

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
    text=text.replace(anchor,anchor+'\n'+layout+'    mProgress.setVisibility(View.INVISIBLE);\n    mTextView.setText("Loading AIRx Extreme Media Center...");\n')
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
                         "i": ("Info","info"), "backspace": ("Fullscreen","back_key"),
                         "browser_back": ("Fullscreen","back_key")},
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


def patch_tuning_screen(src):
    # Only show a branded cover while a cable tune is pending.
    path = src/'addons/skin.estuary/xml/MyVideoNav.xml'
    text = path.read_text(encoding='utf-8')
    marker = '</controls>\n</window>'
    if text.count(marker) != 1:
        raise ValueError('Unexpected video navigation skin layout')
    cover = '''<control type="group">
        <visible>!String.IsEmpty(Window(Home).Property(AIRx.TuningChannel))</visible>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="FF081524">colors/white.png</texture></control>
        <control type="label"><left>120</left><top>410</top><width>1680</width><height>100</height><font>font37</font><align>center</align><textcolor>FFE7B94E</textcolor><label>AIRx  |  CONNECTING</label></control>
        <control type="label"><left>120</left><top>520</top><width>1680</width><height>90</height><font>font37</font><align>center</align><textcolor>FFEAF4FF</textcolor><label>$INFO[Window(Home).Property(AIRx.TuningChannel)]</label></control>
    </control>
    '''
    updated = text.replace(marker, cover + marker)
    ET.fromstring(updated)
    path.write_text(updated, encoding='utf-8')


def apply(src):
    version=src/'version.txt'; home=src/'addons/skin.estuary/xml/Home.xml'
    for p in [version,home,src/'tools/android/packaging/Makefile.in']:
        if not p.is_file(): raise FileNotFoundError(p)
    render_splash(HERE/'branding/airx_splash_mediacenter.webp')
    render_home_hero(HERE/'branding/airx_extreme_hero.jpg')
    patch_native_installer(src)
    patch_cable_keymaps(src)
    patch_tuning_screen(src)
    patch_every_launch_logo(src)
    patch_version(version)
    enable_unknown_sources(src)
    disable_remote_event_server(src)
    install_elite_addon(src)
    strings=src/'tools/android/packaging/xbmc/strings.xml.in'
    text=strings.read_text(encoding='utf-8')
    if '@APP_NAME@' in text: strings.write_text(text.replace('@APP_NAME@','AIRx Extreme Media Center'), encoding='utf-8')
    elif '<string name="app_name">AIRx Extreme Media Center</string>' not in text: raise ValueError('Unexpected Android label template')
    ET.parse(HERE/'overlay/Home.xml')
    shutil.copyfile(HERE/'overlay/Home.xml',home)
    # Android packaging intentionally strips loose files from skin media/ and keeps only .xbt.
    # Store the AIRx hero in resources/ so it is retained in the APK assets directory.
    skin_resources=src/'addons/skin.estuary/resources'
    skin_resources.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(HERE/'branding/airx_extreme_hero.jpg',skin_resources/'airx_extreme_hero.jpg')
    media=src/'tools/android/packaging/media'
    for p in media.rglob('ic_launcher.png'): replace_art(p,HERE/'branding/icon.png')
    for p in media.rglob('banner.png'): replace_art(p,HERE/'branding/airx_splash_mediacenter.webp')
    for name,art in [('icon80x80.png','icon.png'),('Splash.png','airx_splash_mediacenter.webp'),('splash.jpg','airx_splash_mediacenter.webp')]:
        p=src/'media'/name
        if p.exists(): replace_art(p,HERE/'branding'/art)
    print('AIRx Extreme identity, launcher label, eight-tile TV home and original AIRx/Kodi artwork applied; home hero stored in APK-retained skin resources/. Other upstream screens remain intact.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);apply(p.parse_args().source)
