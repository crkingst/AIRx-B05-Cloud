import io
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch
import github_manager

MANIFEST = b'''<?xml version="1.0"?>
<addon id="repository.demo" name="Demo Repository" version="1.2.3">
  <extension point="xbmc.addon.repository"><dir><info>https://example.test/addons.xml</info></dir></extension>
</addon>'''

class FakeResponse:
    def __init__(self, payload):
        self.data = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload))}
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def geturl(self): return "https://codeload.github.com/owner/repo/zip/refs/heads/main"
    def read(self, size=-1): return self.data.read(size)

class GitHubManagerTests(unittest.TestCase):
    def test_parse_github_repository_url(self):
        self.assertEqual(github_manager.parse_repository_url("https://github.com/owner/repo/tree/main"),
                         "owner/repo")
        self.assertIsNone(github_manager.parse_repository_url("http://github.com/owner/repo"))
        self.assertIsNone(github_manager.parse_repository_url("https://example.com/owner/repo"))

    def test_manifest_requires_repository_extension(self):
        info = github_manager._manifest(MANIFEST, "repository.demo/addon.xml")
        self.assertEqual(info["addon_id"], "repository.demo")
        bad = b'<addon id="plugin.video.bad" version="1"><extension point="xbmc.python.pluginsource"/></addon>'
        self.assertIsNone(github_manager._manifest(bad, "plugin.video.bad/addon.xml"))

    def test_search_filters_archived_repositories(self):
        payload = {"items": [
            {"full_name": "owner/good", "description": "Kodi repository", "default_branch": "main",
             "stargazers_count": 7, "updated_at": "2026-01-01", "html_url": "https://github.com/owner/good"},
            {"full_name": "owner/old", "archived": True}
        ]}
        with patch.object(github_manager, "_api", return_value=payload) as api:
            results = github_manager.search_repositories("video")
        self.assertEqual([r["full_name"] for r in results], ["owner/good"])
        self.assertIn("kodi", api.call_args.args[0].lower())

    def test_package_only_selected_repository_addon(self):
        source = io.BytesIO()
        with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("repo-main/repository.demo/addon.xml", MANIFEST)
            z.writestr("repo-main/repository.demo/default.py", "value = 1")
            z.writestr("repo-main/plugin.video.other/addon.xml", "<addon/>")
            z.writestr("repo-main/README.md", "not part of repository add-on")
        info = {"full_name": "owner/repo", "branch": "main", "addon_id": "repository.demo",
                "version": "1.2.3", "addon_path": "repository.demo"}
        with tempfile.TemporaryDirectory() as td:
            with patch.object(github_manager, "urlopen", return_value=FakeResponse(source.getvalue())):
                result = github_manager.package_repository(info, td)
            with zipfile.ZipFile(result) as z:
                names = set(z.namelist())
                self.assertEqual(names, {"repository.demo/addon.xml", "repository.demo/default.py"})
                self.assertEqual(z.testzip(), None)
        self.assertFalse(os.path.exists(os.path.join(td, "github-source.zip")))

if __name__ == "__main__":
    unittest.main()
