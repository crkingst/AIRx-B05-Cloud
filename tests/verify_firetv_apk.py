#!/usr/bin/env python3
"""Verify the AIRx native APK is packaged for the selected Fire TV ABI."""
import sys
import zipfile
from pathlib import Path

apk = Path(sys.argv[1])
expected_abi = sys.argv[2] if len(sys.argv) > 2 else "armeabi-v7a"
if expected_abi not in ("armeabi-v7a", "arm64-v8a"):
    raise SystemExit("Unsupported expected ABI")
with zipfile.ZipFile(apk) as archive:
    names = set(archive.namelist())
    required = [
        "AndroidManifest.xml",
        "classes.dex",
        f"lib/{expected_abi}/libkodi.so",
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
        "assets/addons/plugin.video.airxelite/firetv_diagnostics.py",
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
    if native_abis != {expected_abi}:
        raise SystemExit(f"Unexpected native libraries: {native_abis}; expected {expected_abi}")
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
    home = ET.fromstring(home_xml)
    buttons = home.findall(".//control[@type='button']")
    expected_labels = {"MOVIES", "TV SERIES", "LIVE TV & GUIDE", "SPORTS",
                       "FAVORITES", "SEARCH", "ADD SOURCE", "SETTINGS"}
    if len(buttons) != 8 or {b.findtext("label") for b in buttons} != expected_labels:
        raise SystemExit("B10.0 must contain exactly the eight approved main-menu tiles")
    ids = {b.get("id") for b in buttons}
    if len(ids) != 8 or any(b.findtext(k) not in ids for b in buttons
                            for k in ("onleft", "onright", "onup", "ondown")):
        raise SystemExit("B10.0 main-menu remote focus map is incomplete")
    if archive.read(hero_asset)[:2] != bytes((255, 216)):
        raise SystemExit("AIRx hero artwork is not a valid JPEG")
    import xml.etree.ElementTree as ET
    manifest = ET.fromstring(archive.read("assets/addons/plugin.video.airxelite/addon.xml"))
    if manifest.attrib.get("name") != "AIRx Extreme Media Center":
        raise SystemExit("Wrong AIRx product name")
    if manifest.attrib.get("version") != "1.0.0":
        raise SystemExit("Wrong AIRx add-on version")
    if archive.testzip():
        raise SystemExit("APK CRC verification failed")

print("APK contains matching ABI Kodi engine, embedded Python, AIRx home and required add-on assets.")
print("Static package verification only; Fire TV installation and runtime still require physical-device testing.")
