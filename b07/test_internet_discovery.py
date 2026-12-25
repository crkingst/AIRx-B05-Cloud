import unittest
from internet_discovery import parse_media_feed, playlist_epg_urls, DiscoveryError

class LiveTVPlaylistTests(unittest.TestCase):
    def test_m3u_channels_are_live_tv_and_keep_metadata(self):
        raw = b"""#EXTM3U
#EXTINF:-1 tvg-id="news.us" tvg-name="News 24" tvg-country="US" tvg-logo="https://logo.example/news.png" group-title="News",News 24
https://stream.example/news.m3u8
#EXTINF:-1 group-title="Radio",Local Radio
https://radio.example/live.mp3
#EXTINF:-1 tvg-id="music.tv" group-title="Music",Music TV
https://stream.example/music.m3u8
"""
        rows = parse_media_feed(raw, "https://lists.example/channels.m3u")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["type"] == "live_tv" for row in rows))
        self.assertEqual(rows[0]["tvg_id"], "news.us")
        self.assertEqual(rows[0]["country"], "US")
        self.assertEqual(rows[0]["genre"], "News")
        self.assertEqual(rows[1]["title"], "Music TV")

    def test_audio_only_playlist_is_not_imported(self):
        raw = b"""#EXTM3U
#EXTINF:-1 group-title="Radio",Radio One
https://radio.example/live.mp3
"""
        with self.assertRaisesRegex(DiscoveryError, "RADIOx"):
            parse_media_feed(raw, "https://lists.example/radio.m3u")

    def test_non_m3u_audio_formats_are_not_accepted_by_airx(self):
        with self.assertRaisesRegex(DiscoveryError, "RADIOx"):
            parse_media_feed(b"[playlist]\\nFile1=https://radio.example/live.mp3", "https://lists.example/radio.pls")

    def test_single_hls_stream_is_classified_as_live_tv(self):
        rows = parse_media_feed(b"#EXTM3U\\n#EXT-X-VERSION:3\\n#EXTINF:10,segment\\nsegment.ts", "https://stream.example/live.m3u8")
        self.assertEqual(rows[0]["type"], "live_tv")
        self.assertEqual(rows[0]["media_class"], "live_tv")

    def test_large_epg_header_prefers_us_national_locals_and_sports(self):
        raw = (b'#EXTM3U x-tvg-url="https://epg.example/epg_ripper_AL1.xml.gz,'
               b'https://epg.example/epg_ripper_ALL_SOURCES1.xml.gz,'
               b'https://epg.example/epg_ripper_US1.xml.gz,'
               b'https://epg.example/epg_ripper_US_LOCALS2.xml.gz,'
               b'https://epg.example/epg_ripper_US_SPORTS1.xml.gz,'
               b'https://epg.example/epg_ripper_UK1.xml.gz"\\n')
        urls = playlist_epg_urls(raw, "https://lists.example/us.m3u8")
        self.assertEqual(urls, [
            "https://epg.example/epg_ripper_US1.xml.gz",
            "https://epg.example/epg_ripper_US_LOCALS2.xml.gz",
            "https://epg.example/epg_ripper_US_SPORTS1.xml.gz",
        ])

    def test_non_us_epg_lists_are_bounded(self):
        raw = ('#EXTM3U x-tvg-url="' + ','.join(
            "https://epg.example/guide%d.xml.gz" % i for i in range(30)) + '"').encode()
        self.assertEqual(len(playlist_epg_urls(raw, "https://lists.example/all.m3u")), 20)

if __name__ == "__main__":
    unittest.main()
