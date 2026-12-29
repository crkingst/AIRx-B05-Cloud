"""Read-only Android device and installed add-on diagnostics. No engine launch."""
import os
import platform
import struct
import subprocess
from xml.etree import ElementTree as ET
from runtime_adapter import rpc

PROPS = ("ro.product.manufacturer", "ro.product.model", "ro.build.version.release",
         "ro.build.version.sdk", "ro.build.display.id", "ro.product.cpu.abilist",
         "ro.product.cpu.abi")

def getprop(key):
    try:
        return subprocess.check_output(["/system/bin/getprop", key], timeout=2,
                                       stderr=subprocess.DEVNULL).decode("utf-8", "replace").strip()[:160]
    except (OSError, subprocess.SubprocessError):
        return ""

def device_report(read_prop=getprop):
    result = {key: read_prop(key) or "Unavailable" for key in PROPS}
    result["kernel"] = platform.release()
    result["machine"] = platform.machine()
    result["process_bits"] = struct.calcsize("P") * 8
    result["native_note"] = "OS-supported ABIs and current process may differ from CPU capabilities."
    return result

def addon_report(entry, path, execute):
    result = {"name": str(entry.get("name") or entry.get("addonid")),
              "version": str(entry.get("version") or "Unknown"),
              "enabled": str(entry.get("enabled", "Unknown")),
              "broken": str(entry.get("broken", "Unknown")),
              "status": "Engine startup not verified; inspect device logs after opening add-on."}
    manifest = os.path.join(path, "addon.xml")
    missing, present, unknown = [], [], []
    try:
        if os.path.getsize(manifest) > 1024 * 1024:
            raise ValueError("Manifest too large")
        root = ET.parse(manifest).getroot()
        for node in root.findall("./requires/import")[:100]:
            ident = node.get("addon", "")
            if not ident or node.get("optional", "").lower() == "true":
                continue
            try:
                data = rpc(execute, "Addons.GetAddonDetails",
                           {"addonid": ident, "properties": ["enabled", "version"]})
                detail = data.get("addon", {})
                if detail.get("enabled") is False:
                    missing.append(ident + " (disabled)")
                elif detail.get("enabled") is True:
                    present.append(ident)
                else:
                    unknown.append(ident)
            except (RuntimeError, ValueError, TypeError):
                unknown.append(ident)
        result["dependency_check"] = "Required enabled: " + str(len(present))
        result["disabled"] = ", ".join(missing) or "None detected"
        result["unverified"] = ", ".join(unknown) or "None detected"
        result["services_declared"] = str(len(root.findall("./extension[@point='xbmc.service']")))
    except (OSError, ET.ParseError, ValueError):
        result["dependency_check"] = "Manifest unreadable; dependency status unknown"
    return result

def format_report(device, addon=None):
    labels = {"ro.product.manufacturer":"Manufacturer", "ro.product.model":"Model",
              "ro.build.version.release":"Android release", "ro.build.version.sdk":"API",
              "ro.build.display.id":"Firmware build", "ro.product.cpu.abilist":"OS supported ABIs",
              "ro.product.cpu.abi":"Primary ABI", "kernel":"Linux kernel",
              "machine":"Kernel machine", "process_bits":"AIRx process bits"}
    lines = ["Device compatibility — read-only"]
    lines.extend(labels.get(k,k) + ": " + str(v) for k,v in device.items())
    if addon:
        lines.extend(["", "Installed add-on"] + [k + ": " + str(v) for k,v in addon.items()])
    lines.extend(["", "No changes made. A declared service is not proof of a running engine."])
    return "\n".join(lines)
