import json,unittest
from runtime_adapter import providers,listing,selected_rows,ADDON_ID
def row(p,kind="file"): return {"file":"plugin://"+p+"/item","filetype":kind,"label":"Example"}
class RuntimeTests(unittest.TestCase):
 def fake(self,req):
  q=json.loads(req)
  if q["method"]=="Addons.GetAddons":
   return json.dumps({"result":{"addons":[{"addonid":"a","name":"A","installed":True,"enabled":True},{"addonid":ADDON_ID,"installed":True,"enabled":True}]}})
  path=q["params"]["directory"]
  return json.dumps({"result":{"files":[row("a"),row("a","directory")] if path=="plugin://a/" else [row("a")]}})
 def test_discover(self): self.assertEqual(providers(self.fake),{"a":"A"})
 def test_listing(self): self.assertEqual(len(listing(self.fake,"a","plugin://a/")),2)
 def test_reject_cross_provider(self):
  with self.assertRaises(ValueError): listing(self.fake,"a","plugin://b/")
 def test_selected_folder(self): self.assertEqual(selected_rows(self.fake,"a",lambda _:0),[row("a")])
 def test_cancel(self): self.assertIsNone(selected_rows(self.fake,"a",lambda _:None))
if __name__=="__main__": unittest.main()
