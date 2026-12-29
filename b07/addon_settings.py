"""Apply Elementum's quiet playback defaults without disabling its stream engine."""
import os

ELEMENTUM_ID = "plugin.video.elementum"
QUIET_SETTINGS = {
    "do_not_disturb": "true",
    "enable_overlay_status": "false",
    "disable_bg_progress": "true",
    "disable_bg_progress_playback": "true",
}
MARKER = "elementum_quiet_ui_b095_applied"


def read_quiet_settings(addon):
    """Read and validate every setting before writing any of them."""
    values = {}
    for key in QUIET_SETTINGS:
        value = str(addon.getSetting(key)).strip().lower()
        if value not in ("true", "false"):
            raise ValueError("Elementum setting unavailable: " + key)
        values[key] = value
    return values


def apply_quiet_settings(addon):
    """Disable notices, playback overlays and both background progress dialogs."""
    current = read_quiet_settings(addon)
    for key, desired in QUIET_SETTINGS.items():
        if current[key] != desired:
            addon.setSetting(key, desired)
    verified = read_quiet_settings(addon)
    if verified != QUIET_SETTINGS:
        raise RuntimeError("Elementum quiet playback settings did not persist")
    return True


def record_quiet_choice(profile):
    os.makedirs(profile, exist_ok=True)
    with open(os.path.join(profile, MARKER), "w", encoding="utf-8") as out:
        out.write("applied\n")


def apply_default_once(addon_factory, profile):
    """Retry until Elementum exists; never overwrite a later user choice."""
    if os.path.isfile(os.path.join(profile, MARKER)):
        return True
    try:
        addon = addon_factory(ELEMENTUM_ID)
        apply_quiet_settings(addon)
        record_quiet_choice(profile)
        return True
    except Exception:
        return False
