import unittest
from smartlibrary import merge,rank,search,source_allowed,category_for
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
        for p in ["https://example.org/movie","plugin://b/item","plugin://a/item\n","file:///etc/passwd"]: self.assertFalse(source_allowed("a",p))
    def test_rank(self):
        a=dict(row("a"),provider="a"); b=dict(row("b"),provider="b")
        obs={("a",a["file"]):{"failures":4},("b",b["file"]):{"successes":5,"startup_ms":500}}
        self.assertEqual(rank([a,b],obs)[0],b)
if __name__=="__main__": unittest.main()
