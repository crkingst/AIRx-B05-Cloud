import unittest
from cable_mode import favorite_lineup,next_position,programme_banner
from smartlibrary import group_id

class CableTests(unittest.TestCase):
    def item(self,n,category="Live TV",url=None):
        return {"key":("test",n),"title":n,"category":category,"sources":[{"provider":"test","file":url or "https://example.test/"+n}]}
    def test_favorites_only_and_dedupe(self):
        a=self.item("a"); b=self.item("b"); c=self.item("c","Movies"); bad=self.item("bad",url="file:///private")
        rows=favorite_lineup([a,a,b,c,bad],[group_id(x) for x in [a,c,bad]])
        self.assertEqual([x["title"] for x in rows],["a"])
    def test_wrap(self):
        self.assertEqual(next_position(2,3,1),0)
        self.assertEqual(next_position(0,3,-1),2)
        self.assertEqual(next_position(0,1,1),0)
        self.assertIsNone(next_position(0,0,1))
    def test_programme(self):
        p={"start":0,"stop":60,"title":"Example"}
        self.assertEqual(programme_banner([p],59),p)
        self.assertIsNone(programme_banner([p],60))
if __name__=="__main__":
    unittest.main()
