import os
import tempfile
import unittest
from addon_settings import (
    apply_default_once, apply_quiet_settings, read_quiet_settings,
    QUIET_SETTINGS, ELEMENTUM_ID, MARKER
)


class FakeAddon:
    def __init__(self, values=None):
        self.values = dict(values or {})
        self.writes = []

    def getSetting(self, key):
        return self.values.get(key, "")

    def setSetting(self, key, value):
        self.values[key] = value
        self.writes.append((key, value))


class ElementumQuietSettingsTests(unittest.TestCase):
    def test_all_background_notices_and_overlays_are_disabled(self):
        addon = FakeAddon({key: ("true" if key == "enable_overlay_status" else "false") for key in QUIET_SETTINGS})
        self.assertTrue(apply_quiet_settings(addon))
        self.assertEqual(read_quiet_settings(addon), QUIET_SETTINGS)
        self.assertEqual(set(addon.writes), set(QUIET_SETTINGS.items()))

    def test_defaults_apply_once_and_survive_restart(self):
        with tempfile.TemporaryDirectory() as profile:
            addon = FakeAddon({key: "false" for key in QUIET_SETTINGS})
            factory_calls = []
            def factory(ident):
                factory_calls.append(ident)
                self.assertEqual(ident, ELEMENTUM_ID)
                return addon
            self.assertTrue(apply_default_once(factory, profile))
            self.assertTrue(os.path.isfile(os.path.join(profile, MARKER)))
            # A later user choice is not repeatedly overwritten at each service poll.
            addon.setSetting("enable_overlay_status", "true")
            before = list(addon.writes)
            self.assertTrue(apply_default_once(factory, profile))
            self.assertEqual(addon.writes, before)
            self.assertEqual(addon.getSetting("enable_overlay_status"), "true")
            self.assertEqual(factory_calls, [ELEMENTUM_ID])

    def test_retry_when_elementum_is_not_installed_yet(self):
        with tempfile.TemporaryDirectory() as profile:
            def absent(_):
                raise RuntimeError("Elementum not installed")
            self.assertFalse(apply_default_once(absent, profile))
            self.assertFalse(os.path.exists(os.path.join(profile, MARKER)))
            addon = FakeAddon({key: "false" for key in QUIET_SETTINGS})
            self.assertTrue(apply_default_once(lambda _: addon, profile))
            self.assertEqual(read_quiet_settings(addon), QUIET_SETTINGS)

    def test_unknown_setting_fails_before_partial_writes(self):
        with tempfile.TemporaryDirectory() as profile:
            addon = FakeAddon({key: "false" for key in QUIET_SETTINGS})
            addon.values.pop("disable_bg_progress")
            self.assertFalse(apply_default_once(lambda _: addon, profile))
            self.assertEqual(addon.writes, [])
            self.assertFalse(os.path.exists(os.path.join(profile, MARKER)))

    def test_already_quiet_settings_need_no_writes(self):
        addon = FakeAddon(QUIET_SETTINGS)
        self.assertTrue(apply_quiet_settings(addon))
        self.assertEqual(addon.writes, [])
