"""Apply only the approved Elementum overlay preference."""
import os

ELEMENTUM_ID = "plugin.video.elementum"
OVERLAY_ID = "enable_overlay_status"
MARKER = "elementum_overlay_b088_applied"
OVERLAY_SETTINGS = {ELEMENTUM_ID: OVERLAY_ID, "plugin.video.torrest": "overlay", "plugin.video.jacktorr": "overlay"}

def marker_for(addon_id):
    if addon_id == ELEMENTUM_ID:
        return MARKER
    if addon_id not in OVERLAY_SETTINGS:
        raise ValueError("Unknown overlay setting")
    return addon_id + "_overlay_b089_applied"

def overlay_enabled(addon, addon_id=ELEMENTUM_ID):
    value = addon.getSetting(OVERLAY_SETTINGS[addon_id]).strip().lower()
    if value not in ("true", "false"):
        raise ValueError("Elementum overlay setting is unavailable in this version")
    return value == "true"

def set_overlay(addon, enabled, addon_id=ELEMENTUM_ID):
    overlay_enabled(addon, addon_id)
    addon.setSetting(OVERLAY_SETTINGS[addon_id], "true" if enabled else "false")
    if overlay_enabled(addon, addon_id) != bool(enabled):
        raise RuntimeError("Elementum did not save the overlay setting")

def record_overlay_choice(profile, addon_id=ELEMENTUM_ID):
    os.makedirs(profile, exist_ok=True)
    with open(os.path.join(profile, marker_for(addon_id)), "w", encoding="utf-8") as out:
        out.write("applied\n")

def apply_default_once(addon_factory, profile, addon_id=ELEMENTUM_ID):
    """Retry if not installed yet; never reset a later user choice."""
    if os.path.isfile(os.path.join(profile, marker_for(addon_id))):
        return True
    try:
        addon = addon_factory(addon_id)
        if overlay_enabled(addon, addon_id):
            set_overlay(addon, False, addon_id)
        record_overlay_choice(profile, addon_id)
        return True
    except Exception:
        return False
