import unittest
from live_tv_filters import network_for, filter_choices, filter_channels, local_channels
from internet_discovery import parse_media_feed

def item(name, **meta):
    return {"key": ("test", name), "title": name, "sources": [dict(meta)]}

class LiveTVFiltersTests(unittest.TestCase):
    def test_network_and_alphabetical_sort(self):
        items = [item("FOX Boston"), item("CBS Evening"), item("ABC Albany"), item("CBS Albany")]
        self.assertEqual(filter_choices(items, "network"), ["ABC", "CBS", "FOX"])
        self.assertEqual([i["title"] for i in filter_channels(items, "network", "CBS")], ["CBS Albany", "CBS Evening"])
        self.assertEqual(network_for(item("Independent channel")), "Other / Unidentified")

    def test_local_shared_library_and_exact_market(self):
        items = [item("ABC Watertown"), item("CBC Ottawa"), item("ABC Boston"), item("PBS", zip="13662"), item("NBC")]
        result = local_channels(items, {"zip": "13662", "places": ["Watertown", "Ottawa"]})
        self.assertEqual([i["title"] for i in result], ["ABC Watertown", "CBC Ottawa", "PBS"])
        self.assertIs(result[0], items[0])

    def test_radius_and_missing_metadata(self):
        items = [item("Near", latitude=45, longitude=-75), item("Far", latitude=20, longitude=-75), item("Unknown")]
        self.assertEqual([i["title"] for i in local_channels(items, {"latitude":45, "longitude":-75, "radius":100})], ["Near"])

    def test_playlist_keeps_location_metadata(self):
        rows = parse_media_feed(b'#EXTM3U\n#EXTINF:-1 tvg-network="CBS" tvg-city="Watertown" tvg-zip="13601",Station\nhttps://example.test/stream.m3u8', "https://example.test/list.m3u")
        self.assertEqual(rows[0]["network"], "CBS")
        self.assertEqual(rows[0]["city"], "Watertown")
        self.assertEqual(rows[0]["zip"], "13601")
