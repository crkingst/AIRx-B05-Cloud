import unittest
from world_source_hunter import (
    queries_for, classify_path, extract_readme_links, is_us_channel,
    has_country_metadata, filter_us_rows, playlist_counts, region_hint,
    _raw_url, _blocked
)
class WorldHunterTests(unittest.TestCase):
    def test_search_plan_covers_requested_media(self):
        q=queries_for("all"); joined=" ".join(q).casefold()
        for token in ("iptv","m3u","plugin.video","public domain movies","xmltv","kodi repository"):
            self.assertIn(token,joined)
        self.assertLessEqual(len(q),10)
    def test_categories(self):
        self.assertEqual(classify_path("countries/us.m3u"),"playlist")
        self.assertEqual(classify_path("playlists/usa.m3u8"),"playlist")
        self.assertEqual(classify_path("epg/us.xml.gz"),"guide")
        self.assertEqual(classify_path("repository.sample/addon.xml"),"addon_manifest")
        self.assertEqual(classify_path("plugin.video.sample/addon.xml"),"addon_manifest")
        self.assertEqual(classify_path("random/readme.md"),"readme")
        self.assertEqual(classify_path("movie.mp4"),"")
    def test_readme_links(self):
        raw=b"Playlist https://raw.githubusercontent.com/a/b/main/us.m3u and EPG https://example.org/xmltv.xml.gz. Ignore http://bad.example/a.m3u and https://example.org/page."
        self.assertEqual(extract_readme_links(raw),["https://raw.githubusercontent.com/a/b/main/us.m3u","https://example.org/xmltv.xml.gz"])
    def test_us_country_metadata(self):
        self.assertTrue(is_us_channel({"country":"US"}))
        self.assertTrue(is_us_channel({"tvg_country":"United States"}))
        self.assertFalse(is_us_channel({"country":"CA"}))
        self.assertFalse(is_us_channel({"country":""}))
        self.assertFalse(has_country_metadata({"country":""}))
    def test_filter_keeps_vod_and_us_only_channels(self):
        us={"type":"live_tv","media_class":"live_tv","country":"US"}
        ca={"type":"live_tv","media_class":"live_tv","country":"CA"}
        unknown={"type":"live_tv","media_class":"live_tv"}
        movie={"type":"movie","media_class":"video","section":"Movies"}
        self.assertEqual(filter_us_rows([us,ca,unknown,movie]),[us,movie])
        self.assertEqual(filter_us_rows([us,ca,unknown,movie],True),[us,unknown,movie])
        self.assertEqual(playlist_counts([us,ca,unknown,movie]),{"total":4,"live":3,"us":1,"untagged":1,"other_country":1,"movies_series":1})
    def test_raw_url_and_region(self):
        self.assertEqual(_raw_url("a/b","main","folder/us list.m3u"),"https://raw.githubusercontent.com/a/b/main/folder/us%20list.m3u")
        self.assertEqual(region_hint("iptv-org/iptv","US playlist","countries/us.m3u"),"US candidate")
    def test_excludes_terms(self):
        self.assertTrue(_blocked({"full_name":"x/adult-tv","description":"Kodi"}))
        self.assertFalse(_blocked({"full_name":"iptv-org/iptv","description":"Public TV playlist"}))
if __name__=="__main__":
    unittest.main()
