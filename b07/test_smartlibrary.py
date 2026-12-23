import unittest
from smartlibrary import merge,rank,search,source_allowed,category_for,CATEGORIES
def row(provider,title="Example",year=2024,kind="movie",path="item",genre=""):
    return {"filetype":"file","file":"plugin://"+provider+"/"+path,"title":title,"year":year,"type":kind,"genre":genre}
class CatalogTests(unittest.TestCase):
    def test_merge_deduplicates_known_movies(self):
        a=row("plugin.video.a"); b=row("plugin.video.b")
        out=merge({"plugin.video.a":[a,a],"plugin.video.b":[b]},{"plugin.video.a","plugin.video.b"})
        self.assertEqual(len(out),1); self.assertEqual(len(out[0]["sources"]),2)
    def test_unknown_identity_not_merged(self):
        self.assertEqual(len(merge({"a":[row("a",year=0)],"b":[row("b",year=0)]},{"a","b"})),2)
    def test_categories(self):
        self.assertEqual(category_for(row("a",genre="Documentary")),"Documentaries")
        self.assertEqual(category_for(row("a",kind="episode")),"TV Series")
        self.assertEqual(category_for(row("a",genre="Sports")),"Sports")
        self.assertEqual(category_for(row("a",genre="Children")),"Kids & Family")
        self.assertEqual(category_for(row("a",genre="Music")),"Music & Concerts")
    def test_search_category(self):
        groups=merge({"a":[row("a",genre="Documentary")]},{"a"})
        self.assertEqual(len(search(groups,"documentaries")),1)
    def test_disabled_and_wrong_provider(self):
        self.assertEqual(merge({"a":[row("b")],"b":[row("b")]},{"a"}),[])
    def test_unsafe_paths(self):
        for p in ["plugin://b/item","plugin://a/item\n","file:///etc/passwd"]: self.assertFalse(source_allowed("a",p))
    def test_direct_https_stream_is_kept(self):
        rows={"plugin.video.a":[{"filetype":"file","file":"https://cdn.example.test/movie.m3u8","title":"Movie","section":"Movies"}]}
        out=merge(rows,{"plugin.video.a"})
        self.assertEqual(len(out),1)
        self.assertEqual(out[0]["category"],"Movies")
    def test_http_stream_allowed_but_bad_schemes_rejected(self):
        self.assertTrue(source_allowed("plugin.video.a","http://cdn.example.test/live.m3u8","file"))
        self.assertFalse(source_allowed("plugin.video.a","file:///etc/passwd","file"))
        self.assertFalse(source_allowed("plugin.video.a","https://user:pass@example.test/a","file"))
        self.assertFalse(source_allowed("plugin.video.a","https://cdn.example.test/a","directory"))
    def test_section_categorization(self):
        self.assertEqual(category_for({"title":"Episode 1","section":"TV Series / Drama"}),"TV Series")
        self.assertEqual(category_for({"title":"Channel One","section":"Live TV"}),"Live TV")
    def test_live_tv_channels_merge_across_playlist_sources_by_tvg_id(self):
        a={"filetype":"file","file":"https://a.example/live.m3u8","title":"News 24","type":"live_tv","media_class":"live_tv","tvg_id":"news.us","country":"US","genre":"News"}
        b=dict(a,file="https://b.example/live.m3u8")
        out=merge({"playlist.a":[a],"playlist.b":[b]},{"playlist.a","playlist.b"})
        self.assertEqual(len(out),1)
        self.assertEqual(out[0]["category"],"Live TV")
        self.assertEqual(len(out[0]["sources"]),2)
    def test_live_tv_fallback_deduplicates_by_title_and_country(self):
        a={"filetype":"file","file":"https://a.example/live.m3u8","title":"Channel One","type":"live_tv","country":"US"}
        b=dict(a,file="https://b.example/live.m3u8")
        out=merge({"playlist.a":[a],"playlist.b":[b]},{"playlist.a","playlist.b"})
        self.assertEqual(len(out),1)
        self.assertEqual(len(out[0]["sources"]),2)
    def test_audio_is_not_in_airx_video_catalog(self):
        audio={"filetype":"file","file":"https://radio.example/live.mp3","title":"Radio One","type":"audio","section":"Radio"}
        self.assertEqual(merge({"playlist.a":[audio]},{"playlist.a"}),[])
        self.assertNotIn("Radio & Podcasts",CATEGORIES)
    def test_live_tv_is_not_reclassified_by_group_genre(self):
        row={"title":"Sports Channel","type":"live_tv","media_class":"live_tv","genre":"Sports"}
        self.assertEqual(category_for(row),"Live TV")
    def test_rank(self):
        a=dict(row("a"),provider="a"); b=dict(row("b"),provider="b")
        obs={("a",a["file"]):{"failures":4},("b",b["file"]):{"successes":5,"startup_ms":500}}
        self.assertEqual(rank([a,b],obs)[0],b)
if __name__=="__main__": unittest.main()
