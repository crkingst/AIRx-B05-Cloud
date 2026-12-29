import json
import tempfile
import unittest
from pathlib import Path
from firetv_diagnostics import device_report, addon_report, format_report

class DiagnosticsTests(unittest.TestCase):
    def test_abi(self):
        device = device_report(lambda key: "armeabi-v7a" if key.endswith("abilist") else "")
        self.assertEqual(device["ro.product.cpu.abilist"], "armeabi-v7a")
        self.assertIn(device["process_bits"], (32, 64))
        self.assertIn("OS supported ABIs", format_report(device))
    def test_dependencies(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "addon.xml").write_text('<addon><requires><import addon="required"/><import addon="optional" optional="true"/></requires><extension point="xbmc.service"/></addon>')
            def execute(payload):
                self.assertEqual(json.loads(payload)["params"]["addonid"], "required")
                return json.dumps({"result":{"addon":{"enabled":False}}})
            report = addon_report({"name":"Test","version":"1"}, td, execute)
            self.assertIn("required (disabled)", report["disabled"])
            self.assertEqual(report["services_declared"], "1")
            self.assertIn("not verified", report["status"])
    def test_missing_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            report = addon_report({}, td, lambda _: "")
            self.assertIn("unknown", report["dependency_check"])
