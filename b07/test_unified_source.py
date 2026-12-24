import unittest
from unified_source import classify_input, website_zip_links, guide_cells
class UniversalTests(unittest.TestCase):
    def test_titles_and_sources(self):
        for value,kind in [("Example Movie","title"),("https://example.org/repo/","website"),("example.org/repo","website"),("https://github.com/example/demo","github"),("https://example.org/demo.zip","zip"),("https://example.org/list.m3u8?x=1","playlist"),("https://example.org/guide.xml.gz","guide"),("https://example.org/addons.xml","website")]:
            self.assertEqual(classify_input(value)[0],kind)
    def test_unsafe_url(self):
        for url in ("file:///tmp/demo.zip","https://user:pass@example.org/repo","http://example.org/demo.zip"):
            with self.assertRaises(ValueError):
                classify_input(url)
    def test_directory_links(self):
        self.assertEqual(website_zip_links(b'<a href="repo.zip">A</a><a href="repo.zip">A</a><a href="http://example.org/x.zip">B</a>',"https://example.org/repo/"),["https://example.org/repo/repo.zip"])
    def test_guide(self):
        p={"start":900,"stop":3600,"title":"Sample"}
        cells=guide_cells([p],0,3)
        self.assertEqual([c["programme"] for c in cells],[p,p,None])
        self.assertEqual([c["start"] for c in cells],[0,1800,3600])
    def test_guide_no_invented_programmes(self):
        self.assertTrue(all(c["programme"] is None for c in guide_cells([],0)))
    def test_guide_programme_boundary(self):
        first={"start":0,"stop":1800,"title":"First"}
        next={"start":1800,"stop":3600,"title":"Next"}
        self.assertEqual([c["programme"] for c in guide_cells([first,next],0,2)],[first,next])
if __name__=="__main__":
    unittest.main()
