import json
import unittest
from runtime_adapter import providers, listing, selected_rows, ADDON_ID
def row(p,kind="file"):
    return {"file":"plugin://"+p+"/item","filetype":kind,"label":"Example"}
class RuntimeAdapterTests(unittest.TestCase):
    def fake(self,req):
        q=json.loads(req); method=q["method"]
        if method=="Addons.GetAddons":
            self.assertTrue(q["params"]["enabled"])
            return json.dumps({"result":{"addons":[{"addonid":p,"name":p,"installed":True,"enabled":e} for p,e in [("a",True),("b",False),(ADDON_ID,True)]]}})
        path=q["params"]["directory"]
        files=[row("a"),row("a","directory"),row("b")] if path=="plugin://a/" else [row("a")]
        return json.dumps({"result":{"files":files}})
    def test_discover_enabled_excludes_self(self):
        self.assertEqual(providers(self.fake),{"a":"a"})
    def test_filters_cross_provider(self):
        self.assertEqual(len(listing(self.fake,"a","plugin://a/")),2)
    def test_cross_provider_path_rejected(self):
        with self.assertRaises(ValueError):listing(self.fake,"a","plugin://b/")
    def test_root_selection(self):
        self.assertEqual(selected_rows(self.fake,"a",lambda x:-1),[row("a")])
    def test_folder_selection(self):
        self.assertEqual(selected_rows(self.fake,"a",lambda x:0),[row("a")])
    def test_cancel(self):
        self.assertIsNone(selected_rows(self.fake,"a",lambda x:None))
    def test_rpc_failure(self):
        with self.assertRaises(RuntimeError):listing(lambda x:'{"error":{}}',"a","plugin://a/")
if __name__=="__main__":unittest.main()
