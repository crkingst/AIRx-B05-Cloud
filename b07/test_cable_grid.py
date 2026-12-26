import unittest
from cable_grid import timeline_cells, selected_cell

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
