"""Small, network-free regression tests for multilingual evaluation and promotion."""
import json
import unittest

import benchmark_r2 as bench
import common
import document_suite
import international
import polyglot


def hole():
    return dict(borehole_id="T2",depth_unit="m",ground_level=4.12,final_depth=3.5,
                groundwater_depth=1.15,position_as_printed=None,coordinate_system_as_printed=None,
                layers=[dict(top_depth=0,base_depth=None,base_level=.62,description="grève",material="gravel")],
                spt=[dict(depth=2,n=50,refusal=True)])


def key():
    return dict(id="fr",split="international",gold=[["T2","m",4.12,3.5,1.15,None,[3.5],["gravel"],[[2,50,True]]]],
                descriptions=["grève"])


def evaluate(c,holes):
    return bench.score(c,dict(valid_json=True,text=json.dumps({"boreholes":holes})))


class MultilingualTests(unittest.TestCase):
    def test_training_and_evaluation_are_disjoint(self):
        generated=polyglot.novel()
        fixtures=international.suite()
        norm=lambda s:"".join(s.casefold().split())
        self.assertEqual(len(generated),448)
        self.assertEqual(len(bench.by_id(fixtures)),62)
        self.assertEqual(len({r["lang"] for r in fixtures}),18)
        self.assertFalse(international.UNSEEN.intersection(polyglot.TERMS))
        self.assertFalse({norm(c["input"]) for c in generated}.intersection(norm(c["document"]) for c in fixtures))
        self.assertGreater(polyglot.describe(generated)["recovery"],90)
        for c in fixtures:
            self.assertEqual(len(c["descriptions"]),sum(len(g[6]) for g in c["gold"]))
            for g in c["gold"]:
                self.assertEqual(len(g[6]),len(g[7]))
                self.assertEqual(g[6],sorted(set(g[6])))
                self.assertEqual(g[6][-1],g[3])
                if g[0] is not None:
                    self.assertIn(g[0],c["document"])

    def test_duplicates_and_wrong_ids_reduce_scores(self):
        clean=bench.aggregate([evaluate(key(),[hole()])])
        dup=bench.aggregate([evaluate(key(),[hole(),hole()])])
        wrong=evaluate(key(),[{**hole(),"borehole_id":"T6"}])
        self.assertEqual(clean["bases_f1"],1)
        self.assertEqual(clean["descriptions"],1)
        self.assertEqual(dup["bases"],1)
        self.assertEqual(dup["unmatched"],1)
        self.assertLess(dup["bases_f1"],1)
        self.assertEqual(wrong["bases"],0)
        self.assertEqual(wrong["tests"],0)
        self.assertEqual(wrong["expected_bases"],1)

    def test_cannot_count_missing_or_truncated_as_abstention(self):
        c={"gold":[],"split":"stress"}
        self.assertEqual(evaluate(c,[])["abstain"],1)
        self.assertEqual(bench.score(c,{"valid_json":False,"text":"{"})["abstain"],0)
        self.assertEqual(evaluate(c,[hole()])["abstain"],0)

    def test_spt_and_water_confusions(self):
        h=hole()
        h["groundwater_depth"]=2.97
        h["spt"][0]["refusal"]=False
        result=evaluate(key(),[h])
        self.assertEqual(result["water"],0)
        self.assertEqual(result["tests"],0)
        self.assertEqual(result["refusal_hit"],0)
        self.assertEqual(result["bases"],1)
        h["depth_unit"]="ft"
        self.assertEqual(evaluate(key(),[h])["bases"],0)

    def test_spt_without_count_is_not_an_automatic_match(self):
        h=hole()
        c=key()
        c["gold"][0][8][0][1]=None
        self.assertEqual(evaluate(c,[h])["tests"],0)
        c["split"]="review"
        self.assertEqual(evaluate(c,[h])["tests"],1)
        h["spt"][0]["n"]=40
        self.assertEqual(evaluate(c,[h])["tests"],0)

    def test_all_answer_fields_are_checked_after_validation(self):
        h=hole()
        h.update(status="validated",flags=[],position=dict(kind="projected",x=400000,y=4010000))
        h["layers"][0]["base"]=3.5
        ref=dict(unit="m",id="T2",layers=[[0,3.5,"gravel"]],spt=[[2,50,True]],position=h["position"],
                 water=1.15,ground=4.12,final=3.5)
        def measure():
            val=dict(boreholes=[h],schema_errors=[])
            return bench.raw_metrics(dict(id="A",validation=val,score=common.score(val,ref)),ref)
        self.assertEqual(measure()["fully_matched"],1)
        h["groundwater_depth"]=2.97
        self.assertEqual(measure()["accepted_wrong"],0)
        self.assertEqual(measure()["validated_with_mismatch"],1)
        abstained=bench.raw_metrics(dict(id="A",validation={"boreholes":[]}),ref)
        self.assertEqual(abstained["matched_bases"],0)
        self.assertEqual(abstained["expected_bases"],1)
        self.assertEqual(abstained["expected_spt"],1)

    def test_no_gain_or_one_regression_prevents_promotion(self):
        test=lambda a,b:bench.check_group(a,b,["water","bases"],["cap"],["water","bases"])["passed"]
        a=dict(water=4,bases=8,cap=0)
        self.assertFalse(test(a,a))
        self.assertTrue(test(a,{**a,"bases":9}))
        self.assertFalse(test(a,{**a,"bases":9,"water":3}))
        self.assertFalse(test(a,{**a,"bases":9,"cap":1}))
        incomplete=bench.release(dict(completed=0,expected=62,groups={},errors={}),
                                 dict(completed=0,expected=115,groups={},details={}))
        self.assertFalse(incomplete["eligible"])

    def test_one_reference_per_unique_page_set(self):
        reports=document_suite.historic_cases()
        self.assertEqual(len(bench.by_id(reports)),9)
        self.assertEqual(sum(len(c["gold"]) for c in reports),11)
        self.assertEqual(sum(len(c["gold"])==2 for c in reports),2)
        self.assertEqual(sum(len(g[6]) for c in reports for g in c["gold"]),77)


if __name__=="__main__":
    unittest.main()
