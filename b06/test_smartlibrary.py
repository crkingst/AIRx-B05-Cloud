import unittest
from smartlibrary import merge,rank,search,source_allowed
def row(provider,title="Example",year=2024,kind="movie",path="item"):
    return {"filetype":"file","file":"plugin://"+provider+"/"+path,"title":title,"year":year,"type":kind}
class CatalogTests(unittest.TestCase):
    def test_merge_and_dedup(self):
        a=row("plugin.video.a"); b=row("plugin.video.b")
        out=merge({"plugin.video.a":[a,a],"plugin.video.b":[b]},{"plugin.video.a","plugin.video.b"})
        self.assertEqual(len(out),1); self.assertEqual(len(out[0]["sources"]),2)
    def test_different_year(self):
        self.assertEqual(len(merge({"a":[row("a"),row("a",year=2025,path="other")]},{"a"})),2)
    def test_unknown_identity_separate(self):
        self.assertEqual(len(merge({"a":[row("a",year=0)],"b":[row("b",year=0)]},{"a","b"})),2)
    def test_disabled_and_wrong_provider(self):
        self.assertEqual(merge({"a":[row("b")],"b":[row("b")]},{"a"}),[])
    def test_folders_not_indexed(self):
        x=row("a");x["filetype"]="directory"
        self.assertEqual(merge({"a":[x]},{"a"}),[])
    def test_unsafe_paths(self):
        for p in ["https://example.org/movie","plugin://b/item","plugin://a/item\n","file:///etc/passwd"]:
            self.assertFalse(source_allowed("a",p))
    def test_rank_actual_results(self):
        a=dict(row("a"),provider="a"); b=dict(row("b"),provider="b")
        obs={("a",a["file"]):{"successes":0,"failures":4},("b",b["file"]):{"successes":5,"failures":0,"startup_ms":1000}}
        self.assertEqual(rank([a,b],obs)[0],b)
    def test_rank_latency(self):
        a=dict(row("a"),provider="a"); b=dict(row("b"),provider="b")
        self.assertEqual(rank([a,b],{("b",b["file"]):{"startup_ms":900}})[0],b)
    def test_search_unicode(self):
        g=merge({"a":[row("a",title="Café Film")]},{"a"})
        self.assertEqual(len(search(g,"CAFÉ film")),1); self.assertEqual(search(g,"missing"),[])
if __name__=="__main__":unittest.main()
