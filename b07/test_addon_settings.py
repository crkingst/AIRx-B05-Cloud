import os
import tempfile
import unittest
from addon_settings import (apply_default_once, overlay_enabled, set_overlay,
                            record_overlay_choice, OVERLAY_ID, ELEMENTUM_ID, MARKER)

class FakeAddon:
    def __init__(self, value="true"):
        self.value = value
        self.writes = []
    def getSetting(self, key):
        assert key == OVERLAY_ID
        return self.value
    def setSetting(self, key, value):
        assert key == OVERLAY_ID
        self.writes.append(value)
        self.value = value

class SettingsTests(unittest.TestCase):
    def test_default_off_and_preserve_later_choice(self):
        with tempfile.TemporaryDirectory() as profile:
            addon = FakeAddon()
            def factory(ident):
                self.assertEqual(ident, ELEMENTUM_ID)
                return addon
            self.assertTrue(apply_default_once(factory, profile))
            self.assertFalse(overlay_enabled(addon))
            self.assertEqual(addon.writes, ["false"])
            set_overlay(addon, True)
            self.assertTrue(apply_default_once(factory, profile))
            self.assertTrue(overlay_enabled(addon))
            self.assertEqual(addon.writes, ["false", "true"])
    def test_not_installed_then_retry(self):
        with tempfile.TemporaryDirectory() as profile:
            def absent(ident):
                raise RuntimeError("not installed")
            self.assertFalse(apply_default_once(absent, profile))
            self.assertFalse(os.path.exists(os.path.join(profile, MARKER)))
            addon = FakeAddon()
            self.assertTrue(apply_default_once(lambda _: addon, profile))
            self.assertFalse(overlay_enabled(addon))
    def test_unknown_setting_never_written(self):
        with tempfile.TemporaryDirectory() as profile:
            addon = FakeAddon("")
            self.assertFalse(apply_default_once(lambda _: addon, profile))
            self.assertEqual(addon.writes, [])
    def test_already_off_no_write(self):
        with tempfile.TemporaryDirectory() as profile:
            addon = FakeAddon("false")
            self.assertTrue(apply_default_once(lambda _: addon, profile))
            self.assertEqual(addon.writes, [])
    def test_manual_choice_before_migration(self):
        with tempfile.TemporaryDirectory() as profile:
            addon = FakeAddon()
            record_overlay_choice(profile)
            self.assertTrue(apply_default_once(lambda _: addon, profile))
            self.assertTrue(overlay_enabled(addon))
