import unittest
from internet_discovery import _m3u_rows
class VodPlaylistTests(unittest.TestCase):
    def test_movie_series_and_live_groups_are_classified(self):
        text='''#EXTM3U
#EXTINF:-1 group-title="US News" tvg-country="US",US News
https://example.org/live.m3u8
#EXTINF:-1 group-title="VOD Movies" tvg-type="movie",Public Domain Film
https://example.org/movie.mp4
#EXTINF:-1 group-title="TV Series" tvg-type="series",Example Series
https://example.org/series.m3u8
'''
        rows=_m3u_rows(text)
        self.assertEqual([r["section"] for r in rows],["Live TV","Movies","TV Series"])
        self.assertEqual([r["type"] for r in rows],["live_tv","movie","tvshow"])
        self.assertEqual(rows[0]["country"],"US")
        self.assertTrue(rows[0]["is_live"])
        self.assertFalse(rows[1]["is_live"])
        self.assertFalse(rows[2]["is_live"])
if __name__=="__main__":
    unittest.main()
