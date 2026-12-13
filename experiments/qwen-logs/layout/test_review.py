"""Regression checks for the isolated proposal step, without labels, PDFs or weights."""
import unittest
import copy
from ground import propose, binding, explicit_material
from reflow import document


def fixture():
    scope=dict(page=3,box=[1,3,14,25])
    row=dict(base=2.45,notes=[dict(text="described silt",**scope)],**scope)
    return dict(id="00042",unit="ft",pages=[3],evidence=[scope],final=2.45,layers=[row],
                review=True,spt=[],method="chart")


def model():
    return dict(borehole_id="00042",depth_unit="ft",final_depth=2.45,groundwater_depth=None,
                layers=[dict(top_depth=0,base_depth=2.5,base_level=None,description="described silt",material="silt")])


class ReviewChecks(unittest.TestCase):
    def test_only_an_explicit_noun_can_supply_a_suggestion(self):
        def classify(s):
            return explicit_material([dict(text=s,box=[12,13,26,25],page=1)])
        self.assertEqual(classify("Sandy SILT with gravel")["material"],"silt")
        self.assertEqual(classify("bruine zandhoudende klei")["material"],"clay")
        for s in ("idem, tot sterk zandhoudende klei","Clay and sand","sandy","interbedded clay",""):
            self.assertIsNone(classify(s))

    def test_never_edits_either_input(self):
        h,m=fixture(),model()
        original=copy.deepcopy((h,m))
        r=propose(h,[m])
        self.assertEqual((h,m),original)
        self.assertEqual(r["layers"][0]["copy_check"],"silt")
        self.assertEqual(r["layers"][0]["base"],2.45)
        self.assertTrue(r["review"])

    def test_prefix_stays_a_conflict(self):
        for name in ("BH-00042","B-00042"):
            h,m=fixture(),model()
            m["borehole_id"]=name
            self.assertEqual(binding(h,[m]),"prefix conflict")
            result=propose(h,[m])
            self.assertEqual(result["id"],"00042")
            self.assertEqual(m["borehole_id"],name)
            self.assertIsNone(result["layers"][0]["copy_check"])

    def test_no_coercion_of_different_ids_units_and_extra_holes(self):
        h,m=fixture(),model()
        for bad in ([],[m,m],[dict(m,borehole_id="B-42")],[dict(m,borehole_id="00043")],[dict(m,depth_unit="m")]):
            self.assertEqual(binding(h,bad),"none")
            self.assertIsNone(propose(h,bad)["layers"][0]["copy_check"])

    def test_duplicate_or_rewritten_descriptions_are_withheld(self):
        for field,val in (("description","gravel"),("top_depth",1),("base_depth",4),("base_level",.7)):
            h,m=fixture(),model()
            m["layers"][0][field]=val
            self.assertIsNone(propose(h,[m])["layers"][0]["copy_check"])
        h,m=fixture(),model()
        m["layers"]*=2
        self.assertIsNone(propose(h,[m])["layers"][0]["copy_check"])

    def test_unlocated_pages_and_bad_chains_are_rejected(self):
        for field,value in (("page",4),("box",[0,2,0,2]),("base",4)):
            h=fixture()
            h["layers"][0][field]=value
            with self.assertRaises(ValueError):
                propose(h,[])
        h=fixture()
        h["layers"]*=2
        with self.assertRaises(ValueError):
            propose(h,[])

    def test_reduced_levels_are_preserved(self):
        h,m=fixture(),model()
        h.update(method="scale",ground={"value":1.0},unit="m")
        h["layers"][0]["level"]=-1.45
        m.update(depth_unit="m",ground_level=1.)
        m["layers"][0].update(base_level=-1.45,base_depth=None)
        self.assertEqual(propose(h,[m])["layers"][0]["copy_check"],"silt")
        m["ground_level"]=2.
        self.assertIsNone(propose(h,[m])["layers"][0]["copy_check"])
        self.assertIn("-1.45    described silt",document(h,[{"lines":[]}]))

    def test_censored_count_remains_censored(self):
        h=fixture()
        h["spt"].append(dict(depth=2.,literal="N<1",n=None,refusal=False,page=3,box=[1,2,9,7]))
        self.assertIn("N<1",document(h,[]))
        self.assertIsNone(propose(h,[])["spt"][0]["n"])

    def test_datum_value_cannot_replace_water_depth(self):
        h,m=fixture(),model()
        h["water"]={"depth":1.3,"level":.12}
        m["groundwater_depth"]=.12
        result=propose(h,[m])
        self.assertIn("water conflict",result["flags"])
        self.assertEqual(result["water"]["depth"],1.3)

if __name__=="__main__":
    unittest.main()
