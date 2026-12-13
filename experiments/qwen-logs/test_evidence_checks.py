"""Review-only evidence checks. The model and benchmark labels are never changed."""
import copy
import unittest

from evidence_checks import inspect_answer


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.table="A (m)   B (m)    D\n0.0  0.7  грунт\n0.7  1.4  Sand\n1.4  3.9  Sand\n3.9  6.1  Çakıl\n6.1  8.5  岩"
        self.h=dict(depth_unit="m",ground_level=23.9,groundwater_depth=22.3,final_depth=8.5,
            layers=[dict(top_depth=a,base_depth=b,base_level=None)
                    for a,b in [(0.,.7),(.7,1.4),(1.4,3.9),(3.9,None),(None,None),(None,None)]])
        self.answer={"boreholes":[self.h]}

    def test_complete_chain_is_proposed_and_original_is_unchanged(self):
        before=copy.deepcopy(self.answer)
        p=inspect_answer(self.answer,self.table)["interval_proposal"]
        self.assertEqual(p["anchor_count"],3)
        self.assertEqual([r["base"] for r in p["additional"]],[6.1,8.5])
        self.assertEqual(self.answer,before)

    def test_ambiguous_chains_conflicting_units_or_depths(self):
        for s in [self.table+"\n"+self.table,self.table.replace("(m)","(ft)"),
                  self.table.replace("8.5  岩","8.5 ft  岩"),
                  self.table.replace("8.5","8.3"),self.table.replace("1.4","1.5"),
                  self.table.replace("3.9  6.1","4.0  6.1")]:
            self.assertEqual(inspect_answer(self.answer,s),{})
        self.assertEqual(inspect_answer({"boreholes":[self.h,self.h]},self.table),{})

    def test_a_later_numeric_base_disallows_proposal(self):
        self.h["layers"][-1]["base_depth"]=7.02
        self.assertEqual(inspect_answer(self.answer,self.table),{})

    def test_water_depth_and_level_are_distinct(self):
        raw="Wasser 1,60 m (22,30 m AHD)"
        items=inspect_answer(self.answer,raw)["check_water"]
        self.assertEqual((items[0]["depth"],items[0]["elevation"]),(1.6,22.3))
        self.assertEqual(inspect_answer(self.answer,raw.replace("1,60","1,80")),{})
        self.assertEqual(inspect_answer(self.answer,raw.replace("m AHD","ft OD")),{})
        self.assertEqual(inspect_answer(self.answer,raw.replace("1,60 m","1,60 ft")),{})
        self.h["groundwater_depth"]=1.6
        self.assertEqual(inspect_answer(self.answer,raw),{})


if __name__=="__main__":
    unittest.main()
