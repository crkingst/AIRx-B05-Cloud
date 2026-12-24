import gzip
import unittest
from datetime import datetime, timezone

from epg_guide import parse_xmltv, parse_xmltv_time, channel_programmes, now_next
from internet_discovery import DiscoveryError, playlist_epg_url


class XmltvGuideTests(unittest.TestCase):
    def test_m3u_header_guide_url_is_detected(self):
        raw = b'#EXTM3U x-tvg-url="https://guide.example/epg.xml"\n#EXTINF:-1,News\nhttps://cdn.example/news.m3u8\n'
        self.assertEqual(playlist_epg_url(raw, "https://lists.example/channels.m3u"),
                         "https://guide.example/epg.xml")

    def test_relative_guide_url_is_resolved(self):
        raw = b'#EXTM3U url-tvg="../guide/us.xml"\n'
        self.assertEqual(playlist_epg_url(raw, "https://lists.example/playlists/us.m3u"),
                         "https://lists.example/guide/us.xml")

    def test_invalid_guide_url_is_ignored(self):
        raw = b'#EXTM3U url-tvg="file:///etc/passwd"\n'
        self.assertEqual(playlist_epg_url(raw, "https://lists.example/channels.m3u"), "")

    def test_timezone_offset_is_converted_to_utc(self):
        value = parse_xmltv_time("20261223190000 -0500")
        expected = int(datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(value, expected)

    def test_xmltv_now_next_and_channel_name_matching(self):
        now = int(datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc).timestamp())
        xml = b"""<?xml version="1.0"?>
        <tv>
          <channel id="news.us"><display-name>News 24</display-name></channel>
          <programme start="20261223193000 +0000" stop="20261223203000 +0000" channel="news.us">
            <title>Evening Headlines</title><desc>Latest world news</desc>
          </programme>
          <programme start="20261223203000 +0000" stop="20261223213000 +0000" channel="news.us">
            <title>Weather</title>
          </programme>
        </tv>"""
        epg = parse_xmltv(xml, now=now)
        rows = channel_programmes(epg, tvg_name="News 24")
        current, upcoming = now_next(rows, now=now)
        self.assertEqual(current["title"], "Evening Headlines")
        self.assertEqual(upcoming["title"], "Weather")
        self.assertEqual(current["desc"], "Latest world news")

    def test_gzip_xmltv_is_supported(self):
        now = int(datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc).timestamp())
        xml = b'<tv><channel id="a"><display-name>Channel A</display-name></channel><programme start="20261223190000 +0000" stop="20261223210000 +0000" channel="a"><title>Show</title></programme></tv>'
        epg = parse_xmltv(gzip.compress(xml), now=now)
        self.assertEqual(epg["programme_count"], 1)

    def test_bad_xmltv_is_reported(self):
        with self.assertRaises(DiscoveryError):
            parse_xmltv(b"<tv><programme", now=1)


if __name__ == "__main__":
    unittest.main()
