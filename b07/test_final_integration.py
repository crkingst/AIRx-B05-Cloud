import unittest
from internet_discovery import _m3u_rows, playlist_epg_urls
from epg_guide import combine_epgs, combined_channel_programmes, clean_guide_text
from smartlibrary import merge
from world_source_hunter import is_us_channel, filter_us_rows, is_us_sports

class FinalIntegrationTests(unittest.TestCase):
    def test_multiple_guide_urls(self):
        raw=b'#EXTM3U x-tvg-url="https://guide.example/a.xml,https://guide.example/b.xml.gz"'
        self.assertEqual(playlist_epg_urls(raw,"https://example.org/lineup.m3u"),
            ["https://guide.example/a.xml","https://guide.example/b.xml.gz"])

    def test_merge_guides_without_duplicate_or_overlapping_programs(self):
        first={"start":100,"stop":200,"title":"News"}
        nextshow={"start":200,"stop":300,"title":"Weather"}
        conflict={"start":150,"stop":250,"title":"Wrong"}
        guides=[{"loaded_at":100,"programmes":{"a.us":[first]},"channels":{},"name_index":{}},
                {"loaded_at":101,"programmes":{"a.us":[first,conflict,nextshow]},"channels":{},"name_index":{}}]
        self.assertEqual(combine_epgs(guides)["programmes"]["a.us"],[first,nextshow])
        self.assertEqual(combined_channel_programmes({"x":guides[0],"y":guides[1]},
            [{"provider":"x","tvg_id":"a.us"}],"A",now=102),[first,nextshow])

    def test_readable_title(self):
        self.assertEqual(clean_guide_text("[COLOR red]News[/COLOR]\nTonight"), "News Tonight")

    def test_import_and_category_without_refresh(self):
        raw='''#EXTM3U
#EXTINF:-1 tvg-id="film.us" group-title="Movies",US Cinema Channel
https://example.org/live.m3u8
#EXTINF:-1 tvg-type="movie" group-title="VOD Movies",Film (2020)
https://example.org/film.mp4
#EXTINF:-1 group-title="TV Series",Show S01E02
https://example.org/series.mp4
#EXTINF:-1 tvg-country="CA",Canada TV
https://example.org/ca.m3u8
'''
        rows=filter_us_rows(_m3u_rows(raw))
        groups=merge({"feed.a":rows},{"feed.a"})
        self.assertEqual({g["category"] for g in groups},{"Live TV","Movies","TV Series"})
        self.assertEqual(len(groups),3)
        self.assertTrue(is_us_channel({"tvg_id":"film.us"}))

    def test_dedup_us_quality_variant_preserves_alternates(self):
        a={"filetype":"file","file":"https://example.org/one.m3u8","title":"News HD","type":"live_tv","country":"US","tvg_id":"news.us"}
        b=dict(a,title="News SD",file="https://example.org/two.m3u8",tvg_id="")
        out=merge({"a":[a],"b":[b]},{"a","b"})
        self.assertEqual(len(out),1)
        self.assertEqual(len(out[0]["sources"]),2)
        self.assertTrue(out[0]["_previous_ids"])

    def test_distinct_station_ids_not_collapsed(self):
        a={"filetype":"file","file":"https://example.org/one.m3u8","title":"ABC","type":"live_tv","country":"US","tvg_id":"abc1.us"}
        b=dict(a,file="https://example.org/two.m3u8",tvg_id="abc2.us")
        self.assertEqual(len(merge({"a":[a],"b":[b]},{"a","b"})),2)


    def test_us_sports_folder(self):
        def channel(country, title, genre, ident=""):
            return {"category":"Live TV","sources":[{"country":country,"title":title,"genre":genre,"tvg_id":ident}]}
        self.assertTrue(is_us_sports(channel("US","Sports Channel","Sports")))
        self.assertTrue(is_us_sports(channel("","ESPN","", "espn.us")))
        self.assertFalse(is_us_sports(channel("CA","Sports Channel","Sports")))
        self.assertFalse(is_us_sports(channel("US","News Channel","News")))
        self.assertFalse(is_us_sports(channel("","Sports Channel","Sports")))
        self.assertTrue(is_us_sports({"category":"Sports","sources":[{"country":"US","title":"Baseball Replay"}]}))
