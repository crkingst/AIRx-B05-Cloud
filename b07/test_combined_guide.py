import unittest
from epg_guide import combined_channel_programmes
class CombinedGuideTests(unittest.TestCase):
    def test_exact_cross_source_id(self):
        rows=[{"start":100,"stop":200,"title":"News"}]
        guides={"a":{"loaded_at":100,"programmes":{"station.us":rows},"name_index":{}}}
        self.assertEqual(combined_channel_programmes(guides,[{"provider":"b","tvg_id":"station.us"}],"Station",now=101),rows)
    def test_ambiguous_name_no_guess(self):
        rows=[{"start":100,"stop":200,"title":"News"}]
        guides={x:{"loaded_at":100,"programmes":{x:rows},"name_index":{"station":x}} for x in ("a","b")}
        self.assertEqual(combined_channel_programmes(guides,[{"provider":"c"}],"Station",now=101),[])
    def test_stale_no_guess(self):
        guides={"a":{"loaded_at":1,"programmes":{"station.us":[{"title":"Old"}]}}}
        self.assertEqual(combined_channel_programmes(guides,[{"provider":"a","tvg_id":"station.us"}],"Station",now=200000),[])
    def test_fresh_guide_keeps_seven_day_future_listing(self):
        rows = [{"start": 6*86400, "stop": 6*86400+3600, "title": "Future Show"}]
        guides = {"a":{"loaded_at":100,"programmes":{"station.us":rows}}}
        self.assertEqual(combined_channel_programmes(guides,[{"provider":"a","tvg_id":"station.us"}],"Station",now=101),rows)
    def test_malformed_fresh_rows_are_skipped(self):
        guides = {"a":{"loaded_at":100,"programmes":{"station.us":[{"title":"Malformed"}]}}}
        self.assertEqual(combined_channel_programmes(guides,[{"provider":"a","tvg_id":"station.us"}],"Station",now=101),[])
if __name__=="__main__":
    unittest.main()
