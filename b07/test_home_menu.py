import ast
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "b07" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)

def function(name):
    return next(node for node in TREE.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)

def folder_items(name):
    found = []
    for node in ast.walk(function(name)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "folder":
            continue
        label = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
        action = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else None
        kwargs = {kw.arg: kw.value.value for kw in node.keywords
                  if kw.arg and isinstance(kw.value, ast.Constant)}
        found.append((label, action, kwargs))
    return found

class HomeMenuTests(unittest.TestCase):
    def test_plugin_root_is_exactly_eight_simple_destinations(self):
        self.assertEqual(folder_items("root"), [
            ("MOVIES", "media_folder", {"name": "Movies"}),
            ("TV SERIES", "media_folder", {"name": "TV Series"}),
            ("LIVE TV & GUIDE", "easy_guide", {}),
            ("SPORTS", "media_folder", {"name": "Sports"}),
            ("FAVORITES", "simple_favorites", {}),
            ("SEARCH", "search_center", {}),
            ("ADD SOURCE", "add_source_center", {}),
            ("SETTINGS", "settings_center", {}),
        ])

    def test_search_keeps_existing_browse_and_discovery_features(self):
        source = ast.get_source_segment(MAIN, function("search_center"))
        for expected in ("quick_search", "browse_everything", "auto_github",
                         "github_search", "world_source_hunter", "more_video_menu"):
            self.assertIn(expected, source)

    def test_settings_consolidates_manual_management_and_refresh(self):
        source = ast.get_source_segment(MAIN, function("settings_center"))
        for expected in ("manage_internet_sources", "addons_menu", "refresh",
                         "refresh_guide_data", "firetv_compatibility_report",
                         "ActivateWindow(settings)"):
            self.assertIn(expected, source)

    def test_add_source_does_not_duplicate_settings(self):
        source = ast.get_source_segment(MAIN, function("add_source_center"))
        self.assertNotIn("Manage saved sources", source)
        for expected in ("preloaded_test_sources", "movie_test_addons",
                         "simple_source", "local_zip", "add_public_tv"):
            self.assertIn(expected, source)

    def test_skin_has_exact_eight_labels_and_valid_focus_links(self):
        root = ET.parse(ROOT / "overlay" / "Home.xml").getroot()
        buttons = root.findall(".//control[@type='button']")
        labels = {button.findtext("label") for button in buttons}
        self.assertEqual(labels, {"MOVIES", "TV SERIES", "LIVE TV & GUIDE", "SPORTS",
                                  "FAVORITES", "SEARCH", "ADD SOURCE", "SETTINGS"})
        ids = {button.get("id") for button in buttons}
        self.assertEqual(len(buttons), 8)
        self.assertEqual(len(ids), 8)
        for button in buttons:
            for direction in ("onleft", "onright", "onup", "ondown"):
                self.assertIn(button.findtext(direction), ids)

if __name__ == "__main__":
    unittest.main()
