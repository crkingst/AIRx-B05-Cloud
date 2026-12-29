import json
import unittest
from runtime_adapter import (providers, repositories, available_video_addons, media_sources, set_enabled,
                             listing, index_provider, ADDON_ID)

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

    def test_cancel(self):
        self.assertIsNone(index_provider(self.fake, "plugin.video.demo", lambda: True))

if __name__ == "__main__":
    unittest.main()


class AutomaticRefreshPolicyTests(unittest.TestCase):
    def test_new_addon_not_blocked_by_previous_feed_refresh(self):
        from runtime_adapter import due_addon_ids
        now = 200000
        data = {"_last_auto_attempt": now-1, "_addon_checked": {"old": now-10}}
        self.assertEqual(due_addon_ids(["old","new"],data,now),["new"])
    def test_retry_after_failure_and_daily_success(self):
        from runtime_adapter import due_addon_ids
        now = 200000
        data = {"_addon_checked": {"old": now-86400, "recent": now-100},
                "_addon_attempted":{"failed":now-100,"retry":now-901}}
        self.assertEqual(due_addon_ids(["old","recent","failed","retry"],data,now),["old","retry"])
    def test_invalid_timestamp_does_not_block_new_install(self):
        from runtime_adapter import due_addon_ids
        self.assertEqual(due_addon_ids(["new"],{"_addon_checked":{"new":"bad"}},200000),["new"])
