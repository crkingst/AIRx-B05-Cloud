import json
import unittest
from runtime_adapter import (providers, repositories, available_video_addons, media_sources, set_enabled,
                             listing, index_provider, ADDON_ID, supports_background_index, manual_provider_shortcuts, elementum_series_folder, elementum_status, addon_status, GAIA)

def row(provider, kind="file", path="item", label="Example"):
    return {"file": "plugin://" + provider + "/" + path,
            "filetype": kind, "label": label, "title": label}

class RuntimeTests(unittest.TestCase):
    def fake(self, request):
        q = json.loads(request)
        method = q["method"]
        params = q["params"]
        if method == "Addons.GetAddons":
            if params.get("type") == "xbmc.addon.repository":
                return json.dumps({"result": {"addons": [
                    {"addonid": "repository.demo", "name": "Demo Repo",
                     "version": "1.0", "installed": True, "enabled": True,
                     "broken": False},
                    {"addonid": "repository.off", "name": "Disabled Repo",
                     "version": "1.0", "installed": True, "enabled": False,
                     "broken": False}]}})
            if params.get("installed") is False:
                return json.dumps({"result": {"addons": [
                    {"addonid": "plugin.video.new", "name": "New Video Add-on",
                     "version": "2.0", "installed": False, "enabled": False,
                     "broken": False}]}})
            return json.dumps({"result": {"addons": [
                {"addonid": "plugin.video.demo", "name": "Demo Video",
                 "installed": True, "enabled": True, "broken": False},
                {"addonid": ADDON_ID, "name": "AIRx", "installed": True, "enabled": True}]}})
        if method == "Files.GetSources":
            return json.dumps({"result": {"sources": [
                {"label": "Movies", "file": "smb://nas/movies/"},
                {"label": "USB", "file": "/storage/usb1/"}]}})
        if method == "Addons.SetAddonEnabled":
            return json.dumps({"result": "OK"})
        if method == "Files.GetDirectory":
            path = params["directory"]
            if path == "plugin://plugin.video.demo/":
                rows = [row("plugin.video.demo", "directory", "movies/", "Movies"),
                        {"file": "https://cdn.example.test/live.m3u8", "filetype": "file", "label": "Live Channel"}]
            elif path == "plugin://plugin.video.demo/movies/":
                rows = [row("plugin.video.demo", "directory", "movies/action/", "Action"),
                        {"file": "https://cdn.example.test/movie.mp4", "filetype": "file", "label": "Sample Movie", "title": "Sample Movie", "year": 2024}]
            elif path == "plugin://plugin.video.demo/movies/action/":
                rows = [row("plugin.video.demo", "file", "movies/action/plugin-stream", "Plugin Movie")]
            else:
                rows = []
            return json.dumps({"result": {"files": rows}})
        raise AssertionError("Unexpected method " + method)

    def test_discover_video_provider(self):
        self.assertEqual(providers(self.fake), {"plugin.video.demo": "Demo Video"})

    def test_list_repositories_including_disabled(self):
        values = repositories(self.fake)
        self.assertEqual([x["addonid"] for x in values],
                         ["repository.demo", "repository.off"])

    def test_list_available_video_addons(self):
        values = available_video_addons(self.fake)
        self.assertEqual(values[0]["addonid"], "plugin.video.new")

    def test_list_media_sources(self):
        self.assertEqual(len(media_sources(self.fake)), 2)

    def test_toggle_addon(self):
        self.assertEqual(set_enabled(self.fake, "repository.demo", False), "OK")

    def test_listing_keeps_direct_https_streams(self):
        rows = listing(self.fake, "plugin.video.demo", "plugin://plugin.video.demo/")
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1]["file"].startswith("https://"))

    def test_recursive_index_finds_nested_and_direct_feeds(self):
        rows = index_provider(self.fake, "plugin.video.demo")
        self.assertEqual({x["title"] for x in rows},
                         {"Live Channel", "Sample Movie", "Plugin Movie"})
        self.assertIn("Movies", next(x for x in rows if x["title"] == "Sample Movie")["section"])

    def test_reject_cross_provider_directory(self):
        with self.assertRaises(ValueError):
            listing(self.fake, "plugin.video.demo", "plugin://plugin.video.other/")

    def test_manual_shortcut_only_for_enabled_provider(self):
        self.assertEqual(manual_provider_shortcuts({"plugin.video.demo": "Demo"}), [])
        self.assertEqual(manual_provider_shortcuts({
            "plugin.video.demo": "Demo", "plugin.video.elementum": "Elementum"
        }), [("Elementum", "plugin://plugin.video.elementum/")])

    def test_direct_category_shortcuts(self):
        enabled = {"plugin.video.elementum": "Elementum"}
        self.assertEqual(manual_provider_shortcuts(enabled, "Movies"),
                         [("Elementum Movies", "plugin://plugin.video.elementum/movies/")])
        self.assertEqual(manual_provider_shortcuts(enabled, "TV Series"),
                         [("Elementum TV Series", "plugin://plugin.video.elementum/shows/")])

    def test_gaia_exact_status_and_manual_only(self):
        def execute(request):
            q = json.loads(request)
            self.assertEqual(q["method"], "Addons.GetAddonDetails")
            self.assertEqual(q["params"]["addonid"], GAIA)
            return json.dumps({"result":{"addon":{"addonid":GAIA,
                "installed":True,"enabled":True,"broken":False}}})
        self.assertEqual(addon_status(execute, GAIA)["state"], "enabled")
        self.assertFalse(supports_background_index(GAIA))
        self.assertEqual(index_provider(lambda _: self.fail("Gaia must not run unattended"), GAIA), [])

    def test_exact_elementum_status(self):
        def execute(request):
            q = json.loads(request)
            self.assertEqual(q["method"], "Addons.GetAddonDetails")
            self.assertEqual(q["params"]["addonid"], "plugin.video.elementum")
            return json.dumps({"result":{"addon":{"addonid":"plugin.video.elementum",
                "installed":True,"enabled":True,"broken":False,"version":"1.0"}}})
        self.assertEqual(elementum_status(execute)["state"], "enabled")
    def test_elementum_disabled_status(self):
        def execute(request):
            return json.dumps({"result":{"addon":{"addonid":"plugin.video.elementum",
                "installed":True,"enabled":False,"broken":False}}})
        self.assertEqual(elementum_status(execute)["state"], "disabled")
    def test_elementum_missing_status_not_assumed_from_rpc_error(self):
        def execute(request):
            return json.dumps({"error":{"message":"unknown addon"}})
        self.assertEqual(elementum_status(execute)["state"], "unknown")

    def test_elementum_only_reads_saved_library(self):
        provider = "plugin.video.elementum"
        seen = []
        def execute(request):
            q = json.loads(request)
            self.assertEqual(q["method"], "Files.GetDirectory")
            path = q["params"]["directory"]
            seen.append(path)
            if path == "plugin://" + provider + "/movies/elementum_library":
                rows = [row(provider, "file", "movie/1/play", "Authorized film"),
                        row(provider, "directory", "playtorrent", "Insert file or URL"),
                        row(provider, "file", "library/movie/remove/1", "Remove")]
            elif path == "plugin://" + provider + "/shows/elementum_library":
                rows = [row(provider, "directory", "show/2/seasons", "Authorized series"),
                        row(provider, "directory", "shows/search", "Search")]
            else:
                self.fail("Unexpected route " + path)
            return json.dumps({"result": {"files": rows}})
        result = index_provider(execute, provider)
        self.assertEqual(len(seen), 2)
        self.assertEqual([r["title"] for r in result], ["Authorized film", "Authorized series"])
        self.assertEqual([r["type"] for r in result], ["movie", "tvshow"])
        self.assertTrue(result[1]["browse_only"])
        self.assertTrue(elementum_series_folder(result[1]["file"]))
        self.assertFalse(elementum_series_folder("plugin://plugin.video.elementum/playtorrent"))
        self.assertIsNone(index_provider(execute, provider, lambda: True))

    def test_skip_interactive_directory_and_command_file(self):
        provider = "plugin.video.demo"
        seen = []
        def execute(request):
            path = json.loads(request)["params"]["directory"]
            seen.append(path)
            if path == "plugin://" + provider + "/":
                rows = [row(provider, "directory", "insert/", "[COLOR red]Insert file or URL[/COLOR]"),
                        row(provider, "directory", "menu?action=login", "Connect"),
                        row(provider, "file", "settings", "Settings"),
                        row(provider, "directory", "movies/", "Movies")]
            elif path == "plugin://" + provider + "/movies/":
                rows = [row(provider, "file", "play/example", "Public domain film")]
            else:
                self.fail("Interactive route executed: " + path)
            return json.dumps({"result": {"files": rows}})
        self.assertEqual([x["title"] for x in index_provider(execute, provider)], ["Public domain film"])
        self.assertEqual(len(seen), 2)

    def test_cancel(self):
        self.assertIsNone(index_provider(self.fake, "plugin.video.demo", lambda: True))

if __name__ == "__main__":
    unittest.main()
