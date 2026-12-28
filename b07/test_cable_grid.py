import unittest
import sys
import types
from unittest.mock import patch
from cable_grid import timeline_cells, selected_cell, show_grid

class CableGridTests(unittest.TestCase):
    def test_no_epg_is_one_unknown_row(self):
        self.assertEqual(timeline_cells([],0,7200),[(0,7200,"",False)])
    def test_clip_and_gap(self):
        rows=[{"start":-300,"stop":900,"title":"News"},{"start":1800,"stop":9000,"title":"Film"}]
        self.assertEqual(timeline_cells(rows,0,7200),[(0,900,"News",True),(900,1800,"",False),(1800,7200,"Film",True)])
    def test_overlapping_programmes_do_not_overlap_cells(self):
        rows=[{"start":0,"stop":3600,"title":"A"},{"start":1800,"stop":5400,"title":"B"}]
        self.assertEqual(timeline_cells(rows,0,7200),[(0,3600,"A",True),(3600,5400,"B",True),(5400,7200,"",False)])
    def test_selection(self):
        rows=timeline_cells([],0,7200)
        self.assertEqual(selected_cell(rows,1800),0)
        self.assertEqual(selected_cell(rows,7200),-1)


    def test_scrolling_reuses_existing_guide_controls(self):
        instances = []
        schedule_calls = []

        class FakeControl:
            def __init__(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs
                self.visible = True
                self.label = ""
                self.color = kwargs.get("colorDiffuse", "")
            def setLabel(self, value, *args, **kwargs):
                self.label = value
            def setImage(self, value, *args, **kwargs):
                self.image = value
            def setColorDiffuse(self, value):
                self.color = value
            def setPosition(self, *args):
                self.position = args
            def setWidth(self, value):
                self.width = value
            def setHeight(self, value):
                self.height = value
            def setVisible(self, value):
                self.visible = value

        class FakeAction:
            def __init__(self, action_id):
                self.action_id = action_id
            def getId(self):
                return self.action_id

        class FakeWindowDialog:
            actions = [4, 4, 4, 4, 4, 4, 4]
            def __new__(cls):
                obj = super().__new__(cls)
                obj.added_controls = []
                obj.add_controls_calls = 0
                obj.add_control_calls = 0
                instances.append(obj)
                return obj
            def getWidth(self):
                return 1280
            def getHeight(self):
                return 720
            def addControls(self, controls):
                self.add_controls_calls += 1
                self.added_controls.extend(controls)
            def addControl(self, control):
                self.add_control_calls += 1
                self.added_controls.append(control)
            def close(self):
                pass
            def doModal(self):
                for action_id in self.actions:
                    self.onAction(FakeAction(action_id))
                self.add_control_calls_after_scroll = self.add_control_calls

        fake_gui = types.SimpleNamespace(
            WindowDialog=FakeWindowDialog,
            ControlImage=FakeControl,
            ControlLabel=FakeControl
        )
        fake_smart = types.SimpleNamespace(group_id=lambda item: item["key"])
        fake_epg = types.SimpleNamespace(clean_guide_text=lambda value: value)

        items = [{"key": str(i), "title": "Channel " + str(i)} for i in range(12)]
        metadata = lambda item: {
            "name": item["title"], "logo": "", "network": "",
            "genre": "", "location": "", "country": ""
        }
        modules = {
            "xbmcgui": fake_gui,
            "smartlibrary": fake_smart,
            "epg_guide": fake_epg
        }
        with patch.dict(sys.modules, modules):
            def schedules(item):
                schedule_calls.append(item["key"])
                return []
            show_grid(items, "Test", metadata, schedules, {}, set(), "white")

        dialog = instances[-1]
        self.assertEqual(dialog.add_controls_calls, 1)
        self.assertEqual(dialog.row, 7)
        self.assertEqual(dialog.page, 6)
        self.assertEqual(len(schedule_calls), 12)
        self.assertEqual(dialog.add_control_calls_after_scroll, dialog.add_control_calls)
        self.assertGreater(len(dialog.added_controls), 0)
