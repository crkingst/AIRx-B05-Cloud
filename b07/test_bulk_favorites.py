import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from smartlibrary import group_id

class Dialog:
    def __init__(self):
        self.mode = -1
        self.selected = None
        self.confirm = True
        self.preselect = []
    def select(self, heading, choices):
        return self.mode
    def multiselect(self, heading, choices, preselect=None):
        self.preselect = preselect
        return self.selected
    def yesno(self, *args):
        return self.confirm
    def ok(self, *args):
        pass

class BulkFavoritesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dialog = Dialog()
        def addon(*args):
            return types.SimpleNamespace(getAddonInfo=lambda *args: self.tmp.name)
        doubles = {
            "xbmc": types.SimpleNamespace(executeJSONRPC=lambda *args: "{}"),
            "xbmcaddon": types.SimpleNamespace(Addon=addon),
            "xbmcgui": types.SimpleNamespace(Dialog=lambda: self.dialog),
            "xbmcplugin": types.SimpleNamespace(),
            "xbmcvfs": types.SimpleNamespace(translatePath=lambda x: x),
        }
        spec = importlib.util.spec_from_file_location("airx_bulk_test", Path(__file__).with_name("main.py"))
        self.app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, doubles), patch.object(sys, "argv", ["plugin://plugin.video.airxelite/", "7", ""]):
            spec.loader.exec_module(self.app)
        self.items = [{"key": ("channel", i), "title": "Channel " + str(i), "sources": []} for i in range(3)]
        self.app.catalog = lambda: list(self.items)
        self.app.notify = lambda *args: None
        self.keys = [group_id(item) for item in self.items]
        self.app.write_cache({"_favorites": [self.keys[0]], "preserve": "existing catalog"})

    def test_add_selected_and_keep_existing(self):
        view = self.app.favorite_view(self.items)
        self.dialog.mode, self.dialog.selected = 0, [1]
        self.app.bulk_favorites(view, self.keys[2])
        self.assertEqual(self.dialog.preselect, [1])
        self.assertEqual(set(self.app.read_cache()["_favorites"]), {self.keys[0], self.keys[2]})
        self.assertEqual(self.app.read_cache()["preserve"], "existing catalog")

    def test_add_all_respects_current_view(self):
        view = self.app.favorite_view([self.items[1]])
        self.dialog.mode = 1
        self.app.bulk_favorites(view)
        self.assertEqual(set(self.app.read_cache()["_favorites"]), set(self.keys[:2]))

    def test_remove_selected(self):
        self.dialog.mode, self.dialog.selected = 2, [0]
        self.app.bulk_favorites()
        self.assertEqual(self.app.read_cache()["_favorites"], [])

    def test_cancel_and_stale_view_do_not_change_data(self):
        self.dialog.mode, self.dialog.selected = 0, None
        self.app.bulk_favorites()
        self.dialog.mode, self.dialog.confirm = 1, False
        self.app.bulk_favorites()
        self.dialog.confirm = True
        self.app.bulk_favorites("stale")
        self.assertEqual(self.app.read_cache()["_favorites"], [self.keys[0]])

if __name__ == "__main__":
    unittest.main()
