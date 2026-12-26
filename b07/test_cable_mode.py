import unittest
from cable_mode import favorite_lineup,next_position,next_untried_position,programme_banner,is_live_channel,active_playlist_position
from smartlibrary import group_id

class CableTests(unittest.TestCase):
    def item(self,n,category="Live TV",url=None):
        return {"key":("test",n),"title":n,"category":category,"sources":[{"provider":"test","file":url or "https://example.test/"+n}]}
    def test_favorites_only_and_dedupe(self):
        a=self.item("a"); b=self.item("b"); c=self.item("c","Movies"); bad=self.item("bad",url="file:///private")
        rows=favorite_lineup([a,a,b,c,bad],[group_id(x) for x in [a,c,bad]])
        self.assertEqual([x["title"] for x in rows],["a"])
    def test_live_sports_channel_is_in_cable_lineup(self):
        item=self.item("ESPN","Sports")
        item["sources"][0]["type"]="live_tv"
        self.assertTrue(is_live_channel(item))
        rows=favorite_lineup([item],[group_id(item)])
        self.assertEqual([row["title"] for row in rows],["ESPN"])

    def test_active_playlist_marker(self):
        rows=[{"key":"a"},{"key":"b"}]
        self.assertEqual(active_playlist_position(rows,2,1,"b",True),1)
        self.assertIsNone(active_playlist_position(rows,2,1,"a",True))
        self.assertIsNone(active_playlist_position(rows,2,1,"b",False))
        self.assertIsNone(active_playlist_position(rows,1,1,"b",True))
        self.assertEqual(active_playlist_position(rows,0,-1,"",False,"b"),1)
        self.assertIsNone(active_playlist_position(rows,2,-1,"",False,"missing"))

    def test_wrap(self):
        self.assertEqual(next_position(2,3,1),0)
        self.assertEqual(next_position(0,3,-1),2)
        self.assertEqual(next_position(0,1,1),0)
        self.assertIsNone(next_position(0,0,1))
    def test_skip_unavailable_favorites(self):
        keys=["news","sports","movies","local"]
        self.assertEqual(next_untried_position(0,keys,["news"]),1)
        self.assertEqual(next_untried_position(1,keys,["news","sports"]),2)
        self.assertIsNone(next_untried_position(3,keys,["news","sports","movies","local"]))
        self.assertEqual(next_untried_position(2,keys,["movies"]),3)
        self.assertEqual(next_untried_position(0,keys,["news","sports","movies"]),3)
    def test_programme(self):
        p={"start":0,"stop":60,"title":"Example"}
        self.assertEqual(programme_banner([p],59),p)
        self.assertIsNone(programme_banner([p],60))
if __name__=="__main__":
    unittest.main()
