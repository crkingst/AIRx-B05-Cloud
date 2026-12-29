"""Local, read-only device and add-on diagnostics; never starts or stops engines."""
import os
import platform
import re
import struct
import subprocess
from xml.etree import ElementTree as ET

PROPERTIES = ("ro.product.manufacturer", "ro.product.model", "ro.build.version.release",
              "ro.build.version.sdk", "ro.build.display.id", "ro.product.cpu.abilist",
              "ro.product.cpu.abi")
TARGET = "plugin.video.elementum"
MAX_LOG = 128 * 1024
MAX_MANIFEST = 256 * 1024

def getprop(key):
    if key not in PROPERTIES:
        return ""
    try:
        return subprocess.check_output(["/system/bin/getprop", key],
                                       timeout=2, stderr=subprocess.DEVNULL).decode(
                                           "utf-8", "replace").strip()[:180]
    except (OSError, subprocess.SubprocessError):
        return ""

def device_report(prop=getprop, machine=platform.machine, release=platform.release,
                  bits=lambda: struct.calcsize("P") * 8):
    data = {key: prop(key) or "Unavailable" for key in PROPERTIES}
    data["kernel_machine"] = machine()
    data["kernel_release"] = release()
    data["process_bits"] = bits()
    data["runtime_abi"] = runtime_abi(data["kernel_machine"], data["process_bits"])
    return data

def runtime_abi(machine, bits):
    machine = machine.lower()
    if machine.startswith(("arm", "aarch64")):
        return "arm64-v8a" if bits == 64 else "armeabi-v7a" if bits == 32 else "Unknown"
    return "Unknown"

def dependency_status(path, installed):
    try:
        with open(path, "rb") as source:
            raw = source.read(MAX_MANIFEST + 1)
        if len(raw) > MAX_MANIFEST or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            return None
        root = ET.fromstring(raw)
    except (OSError, ValueError, ET.ParseError):
        return None
    out = []
    for node in root.findall("./requires/import")[:64]:
        ident = node.get("addon", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", ident):
            continue
        if ident.startswith(("xbmc.", "kodi.")):
            state = "Kodi-provided; not checked"
        else:
            item = installed.get(ident)
            state = ("Missing" if item is None else
                     "Disabled" if item.get("enabled") is False else
                     "Installed; version " + str(item.get("version", "unknown"))[:40])
        out.append((ident, node.get("version", "")[:40], node.get("optional") == "true", state))
    return out

def log_signals(path):
    """Return only categorized indicators; never expose raw paths, tokens or URLs."""
    try:
        with open(path, "rb") as source:
            source.seek(max(0, os.fstat(source.fileno()).st_size - MAX_LOG))
            data = source.read(MAX_LOG).decode("utf-8", "replace").lower()
    except OSError:
        return None
    counts = {"Engine exit or signal": 0, "Permission error": 0,
              "Binary or architecture error": 0, "Connection or timeout error": 0}
    terms = (("Engine exit or signal", ("signal: killed", "signal 9", "exit status", "segmentation fault")),
             ("Permission error", ("permission denied", "operation not permitted")),
             ("Binary or architecture error", ("exec format error", "wrong elf", "cannot execute", "not executable")),
             ("Connection or timeout error", ("connection refused", "timed out", "timeout")))
    for line in data.splitlines():
        if "elementum" not in line:
            continue
        for label, needles in terms:
            if any(needle in line for needle in needles):
                counts[label] += 1
    return counts

def format_report(device, addon, deps, signals):
    text = [
        "Device: " + device["ro.product.manufacturer"] + " " + device["ro.product.model"],
        "Android: " + device["ro.build.version.release"] + " / API " + device["ro.build.version.sdk"],
        "Firmware build: " + device["ro.build.display.id"],
        "OS ABIs: " + device["ro.product.cpu.abilist"],
        "Primary ABI: " + device["ro.product.cpu.abi"],
        "Kernel: " + device["kernel_release"] + " (" + device["kernel_machine"] + ")",
        "AIRx process: " + str(device["process_bits"]) + "-bit / " + device["runtime_abi"],
        "", "Installed add-on: " + TARGET,
    ]
    if addon is None:
        text.append("Not found (or Kodi inventory unavailable).")
    else:
        text.extend(("Version: " + str(addon.get("version", "Unknown")),
                     "Enabled: " + str(addon.get("enabled", "Unknown")),
                     "Broken: " + str(addon.get("broken", "Unknown"))))
        text.append("Dependencies (presence only; minimum versions shown):")
        if deps is None:
            text.append("Manifest unavailable.")
        else:
            text.extend(ident + " >= " + ver + (" (optional)" if optional else "") + ": " + state
                        for ident, ver, optional, state in deps)
    text.append("")
    text.append("Recent Kodi log indicators (not a live engine check):")
    if signals is None:
        text.append("Log unavailable.")
    else:
        text.extend(label + ": " + str(count) for label, count in signals.items())
    text.append("No settings changed. No engine started/stopped. Zero indicators do not prove engine health.")
    return "\n".join(text)


def addon_registration(condition, addon_id):
    """Distinguish installed and enabled; unknown errors are not success."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", addon_id):
        return "unknown"
    try:
        installed = bool(condition("System.HasAddon(" + addon_id + ")"))
        enabled = bool(condition("System.AddonIsEnabled(" + addon_id + ")"))
    except Exception:
        return "unknown"
    if enabled:
        return "enabled"
    return "disabled" if installed else "missing"


def select_install_candidate(rows, addon_id):
    """An exact available ID can be selected even if already in the repo index."""
    for row in rows:
        if isinstance(row, dict) and row.get("addonid") == addon_id and not row.get("broken"):
            return row
    return None
