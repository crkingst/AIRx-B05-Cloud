import os
import tempfile
import unittest
from firetv_diagnostics import device_report, runtime_abi, dependency_status, log_signals, format_report

class FireTVTests(unittest.TestCase):
    def test_64_bit_kernel_32_bit_app(self):
        d = device_report(lambda k: "armeabi-v7a" if k.endswith("abilist") else "",
                          lambda: "aarch64", lambda: "4.9", lambda: 32)
        self.assertEqual(d["runtime_abi"], "armeabi-v7a")
        self.assertEqual(d["ro.product.cpu.abilist"], "armeabi-v7a")
        self.assertEqual(runtime_abi("aarch64", 64), "arm64-v8a")
        self.assertEqual(runtime_abi("x86_64", 64), "Unknown")
    def test_manifest_and_optional(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "addon.xml")
            with open(p, "w") as f:
                f.write('<addon><requires><import addon="xbmc.python" version="3.0.1"/><import addon="script.test" version="1"/><import addon="script.optional" optional="true"/></requires></addon>')
            d = dependency_status(p, {"script.test":{"enabled":False,"version":"1"}})
            self.assertEqual(d[0][3], "Kodi-provided; not checked")
            self.assertEqual(d[1][3], "Disabled")
            self.assertTrue(d[2][2])
            self.assertEqual(d[2][3], "Missing")
            with open(p, "w") as f: f.write('<!DOCTYPE addon><addon/>')
            self.assertIsNone(dependency_status(p, {}))
    def test_log_is_bounded_and_private(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td,"kodi.log")
            with open(p,"w") as f:
                f.write("Other: permission denied\nElementum: signal: killed https://private.test/token\n")
            s = log_signals(p)
            self.assertEqual(s["Engine exit or signal"], 1)
            self.assertEqual(s["Permission error"], 0)
            d = device_report(lambda k:"", lambda:"aarch64",lambda:"4.9",lambda:64)
            report = format_report(d, None, None, s)
            self.assertNotIn("private.test", report)
            self.assertIn("not a live engine check", report)
            self.assertIsNone(log_signals(p + ".missing"))

class InstallStateTests(unittest.TestCase):
    def test_registration(self):
        from firetv_diagnostics import addon_registration
        ident = "plugin.video.test"
        self.assertEqual(addon_registration(lambda q: q.startswith("System.HasAddon"), ident), "disabled")
        self.assertEqual(addon_registration(lambda q: True, ident), "enabled")
        self.assertEqual(addon_registration(lambda q: False, ident), "missing")
        self.assertEqual(addon_registration(lambda q: True, "bad)"), "unknown")
        def unavailable(q):
            raise RuntimeError("unavailable")
        self.assertEqual(addon_registration(unavailable, ident), "unknown")
    def test_exact_candidate_from_existing_index(self):
        from firetv_diagnostics import select_install_candidate
        rows = [{"addonid": "plugin.video.other"}, {"addonid": "plugin.video.test", "version": "1"}]
        self.assertEqual(select_install_candidate(rows, "plugin.video.test"), rows[1])
        self.assertIsNone(select_install_candidate(rows, "plugin.video.missing"))
        self.assertIsNone(select_install_candidate([dict(rows[1], broken="incompatible")], "plugin.video.test"))


if __name__ == "__main__":
    unittest.main()
