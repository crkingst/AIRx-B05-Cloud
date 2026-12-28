import unittest
from unittest.mock import patch
from epg_guide import combined_channel_programmes, merge_schedule, guide_batch_loader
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
    def test_priority_merge_keeps_adjoining_intervals_and_unsorted_input(self):
        a = {"start":20,"stop":30,"title":"Priority"}
        b = {"start":0,"stop":10,"title":"Earlier"}
        c = {"start":10,"stop":20,"title":"Adjacent"}
        overlap = {"start":15,"stop":25,"title":"Overlap"}
        late = {"start":30,"stop":40,"title":"Late"}
        self.assertEqual(merge_schedule([[a,b],[overlap,late,c]]), [b,c,a,late])
    def test_batch_loader_reuses_success_and_failure(self):
        with patch("epg_guide.load_xmltv", side_effect=[{"programmes":{}}, RuntimeError("Unavailable")]) as load:
            fetch = guide_batch_loader()
            self.assertEqual(fetch("a"), ({"programmes":{}}, ""))
            self.assertEqual(fetch("a"), ({"programmes":{}}, ""))
            self.assertEqual(fetch("b"), (None,"Unavailable"))
            self.assertEqual(fetch("b"), (None,"Unavailable"))
            self.assertEqual(load.call_count, 2)
    def test_alias_index_reused_and_regional_ambiguity_preserved(self):
        rows=[{"start":100,"stop":200,"title":"News"}]
        guides={"a":{"loaded_at":100,"programmes":{"station.us":rows},
                     "name_index":{"station us":"station.us","ambiguous hd":None}}}
        indexes={}
        self.assertEqual(combined_channel_programmes(guides,[],"Station US HD",now=101,alias_indexes=indexes),rows)
        index=indexes["a"]
        self.assertEqual(combined_channel_programmes(guides,[],"Station US 4K",now=101,alias_indexes=indexes),rows)
        self.assertIs(indexes["a"],index)
        self.assertEqual(combined_channel_programmes(guides,[],"Ambiguous SD",now=101,alias_indexes=indexes),[])
if __name__=="__main__":
    unittest.main()
