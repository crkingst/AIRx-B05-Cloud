"""Apply only the approved Elementum overlay preference."""
import os

ELEMENTUM_ID = "plugin.video.elementum"
OVERLAY_ID = "enable_overlay_status"
MARKER = "elementum_overlay_b088_applied"

def overlay_enabled(addon):
    value = addon.getSetting(OVERLAY_ID).strip().lower()
    if value not in ("true", "false"):
        raise ValueError("Elementum overlay setting is unavailable in this version")
    return value == "true"

def set_overlay(addon, enabled):
    overlay_enabled(addon)
    addon.setSetting(OVERLAY_ID, "true" if enabled else "false")
    if overlay_enabled(addon) != bool(enabled):
        raise RuntimeError("Elementum did not save the overlay setting")

def record_overlay_choice(profile):
    os.makedirs(profile, exist_ok=True)
    with open(os.path.join(profile, MARKER), "w", encoding="utf-8") as out:
        out.write("applied\n")

def apply_default_once(addon_factory, profile):
    """Retry if not installed yet; never reset a later user choice."""
    if os.path.isfile(os.path.join(profile, MARKER)):
        return True
    try:
        addon = addon_factory(ELEMENTUM_ID)
        if overlay_enabled(addon):
            set_overlay(addon, False)
        record_overlay_choice(profile)
        return True
    except Exception:
        return False
