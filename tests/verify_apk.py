#!/usr/bin/env python3
import sys, zipfile
from pathlib import Path
p=Path(sys.argv[1])
with zipfile.ZipFile(p) as z:
    names=set(z.namelist())
    required=['AndroidManifest.xml','classes.dex','lib/arm64-v8a/libkodi.so','assets/addons/skin.estuary/xml/Home.xml','assets/addons/plugin.video.airxelite/addon.xml','assets/addons/plugin.video.airxelite/main.py','assets/addons/plugin.video.airxelite/runtime_adapter.py','assets/addons/plugin.video.airxelite/smartlibrary.py']
    missing=[x for x in required if x not in names]
    if missing: raise SystemExit('APK missing expected artifacts: '+', '.join(missing))
    if not any(n.startswith('assets/python3') and '/lib/' in n and n.endswith('.py') for n in names): raise SystemExit('No embedded Python standard library assets found')
    if b'AIRx' not in z.read('assets/addons/skin.estuary/xml/Home.xml'): raise SystemExit('AIRx home overlay missing')
    if z.testzip(): raise SystemExit('APK CRC verification failed')
print('APK contains native ARM64 engine, embedded Python assets, AIRx home and Android manifest. Runtime behavior not yet tested.')
