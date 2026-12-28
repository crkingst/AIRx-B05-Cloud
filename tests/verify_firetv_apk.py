#!/usr/bin/env python3
"""Verify the AIRx native APK is packaged for the Toshiba V35 Fire TV ABI."""
import sys
import zipfile
from pathlib import Path

apk = Path(sys.argv[1])
with zipfile.ZipFile(apk) as archive:
    names = set(archive.namelist())
    required = [
        "AndroidManifest.xml",
        "classes.dex",
        "lib/armeabi-v7a/libkodi.so",
        "assets/addons/skin.estuary/xml/Home.xml",
        "assets/addons/plugin.video.airxelite/addon.xml",
        "assets/addons/plugin.video.airxelite/main.py",
        "assets/addons/plugin.video.airxelite/runtime_adapter.py",
        "assets/addons/plugin.video.airxelite/smartlibrary.py",
        "assets/addons/plugin.video.airxelite/github_manager.py",
        "assets/addons/plugin.video.airxelite/internet_discovery.py",
        "assets/addons/plugin.video.airxelite/epg_guide.py",
        "assets/addons/plugin.video.airxelite/live_tv_filters.py",
        "assets/addons/plugin.video.airxelite/unified_source.py",
        "assets/addons/plugin.video.airxelite/cable_mode.py",
        "assets/addons/plugin.video.airxelite/cable_grid.py",
        "assets/addons/plugin.video.airxelite/cable_remote.py",
        "assets/addons/plugin.video.airxelite/service.py",
        "assets/addons/plugin.video.airxelite/addon_settings.py",
        "assets/addons/plugin.video.airxelite/world_source_hunter.py",
        "assets/addons/plugin.video.airxelite/zip_safety.py",
        "assets/addons/skin.estuary/resources/airx_extreme_hero.jpg",
    ]
    missing = [item for item in required if item not in names]
    if missing:
        raise SystemExit("APK missing expected Fire TV artifacts: " + ", ".join(missing))
    native_abis = {
        name.split("/")[1]
        for name in names
        if name.startswith("lib/") and name.endswith(".so") and len(name.split("/")) >= 3
    }
    if "armeabi-v7a" not in native_abis:
        raise SystemExit("No 32-bit ARMv7 native libraries found")
    if "arm64-v8a" in native_abis:
        raise SystemExit("Unexpected ARM64 libraries in the Toshiba-specific APK")
    if not any(
        name.startswith("assets/python3") and "/lib/" in name and name.endswith(".py")
        for name in names
    ):
        raise SystemExit("No embedded Python standard library assets found")
    home_xml = archive.read("assets/addons/skin.estuary/xml/Home.xml").decode("utf-8")
    hero_asset = "assets/addons/skin.estuary/resources/airx_extreme_hero.jpg"
    hero_texture = "special://xbmc/addons/skin.estuary/resources/airx_extreme_hero.jpg"
    if "AIRx EXTREME MEDIA CENTER" not in home_xml or hero_texture not in home_xml or hero_asset not in names:
        raise SystemExit("AIRx Extreme home overlay or APK-retained hero artwork missing")
    if archive.read(hero_asset)[:2] != bytes((255, 216)):
        raise SystemExit("AIRx hero artwork is not a valid JPEG")
    import xml.etree.ElementTree as ET
    manifest = ET.fromstring(archive.read("assets/addons/plugin.video.airxelite/addon.xml"))
    if manifest.attrib.get("name") != "AIRx Extreme Media Center":
        raise SystemExit("Wrong AIRx product name")
    if manifest.attrib.get("version") != "0.8.9":
        raise SystemExit("Wrong AIRx add-on version")
    if archive.testzip():
        raise SystemExit("APK CRC verification failed")

print("APK contains 32-bit ARMv7 Kodi engine, embedded Python, AIRx home and required add-on assets.")
print("Static package verification only; Fire TV installation and runtime still require physical-device testing.")
