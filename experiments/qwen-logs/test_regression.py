"""Local tests for paired analysis. No GPU, network or model weights needed."""
import html
import json
import re
import unittest
from pathlib import Path

import common
import compare_runs as paired
import frozen_probe
import synth


class RegressionTests(unittest.TestCase):
    def test_prediction_can_only_match_once(self):
        close = lambda x,y: abs(x-y) <= .100000001
        self.assertEqual(paired.match([1.,1.08],[1.04],close),1)
        self.assertEqual(paired.match([1.,1.08],[1.04,.91],close),2)
        self.assertEqual(paired.match([1.,1.08],[],close),0)

    def test_ordered_runs_ignore_descriptions_and_respect_elevations(self):
        def layer(base=None,level=None):
            return dict(top_depth=None,base_depth=base,base_level=level,description="clay")
        first,r = paired.transitions([layer(1),layer(),layer(),layer(level=6),layer()])
        self.assertEqual(first,1)
        self.assertEqual([r[k] for k in ("enter","recover","stay","ends_empty","all_null")],[2,1,1,1,3])
        self.assertEqual(paired.transitions([])[1]["first_empty"],0)

    def test_field_split_requires_printed_fragments(self):
        name="No.2(A)"
        pos="北緯 36° 04’ 15” 東経 139° 02’ 28”"
        hole={"borehole_id":name+"："+pos,"position_as_printed":None}
        for source in [None,name,pos,name+" "+pos[:-4]]:
            self.assertIs(paired.field_repair(hole,source),hole)
        result=paired.field_repair(hole,name+"\n"+pos.replace("北緯","北 緯"))
        self.assertEqual(result["borehole_id"],name)
        self.assertEqual(result["position_as_printed"],pos)
        self.assertIsNone(hole["position_as_printed"])

    def test_whitespace_probe_preserves_content(self):
        doc = "ボーリング名 No.1(東)    北 緯 36° 04’ 15” 東経 139° 02’ 28”"
        split = frozen_probe.separate(doc)
        self.assertEqual(split.count("\n"),2)
        self.assertEqual(doc.split(),split.split())

    def test_column_order_and_missing_crs(self):
        found=0
        for seed in range(125):
            page,answer,facts=synth.render(seed)
            source=re.sub(r"\s+","",html.unescape(re.sub(r"<[^>]+>"," ",page)))
            for hole in answer["boreholes"]:
                crs=hole["coordinate_system_as_printed"]
                if crs:
                    self.assertIn(re.sub(r"\s+","",crs),source)
                    found+=facts["family"]=="ja"
                if hole["position_as_printed"]:
                    self.assertIsNotNone(common.parse_position(hole["position_as_printed"]))
        self.assertGreater(found,0)

    def test_wrong_unit_identity_and_refusal(self):
        c={"gold":[["A","m",0,1,None,None,[1],["clay"],[[1,50,True]]]],"descriptions":["Clay"]}
        h=dict(borehole_id="A",depth_unit="m",ground_level=0,final_depth=1,
               layers=[dict(base_depth=1,description="Clay",material="clay")],
               spt=[dict(depth=1,n=50,refusal=False)])
        def check(**updates):
            return paired.short_case(c,dict(valid_json=True,text=json.dumps({"boreholes":[{**h,**updates}]})))
        self.assertEqual(check()["test_hit"],0)
        self.assertEqual(check()["base_text_hit"],1)
        self.assertEqual(check(depth_unit="ft")["base_hit"],0)
        self.assertEqual(check(borehole_id="B")["base_hit"],0)
        self.assertEqual(check(spt=[dict(depth=1,n=20,refusal=True)])["test_hit"],0)

    def test_short_suite_has_independent_ids_and_aligned_labels(self):
        cases=json.loads(Path(__file__).with_name("regression.json").read_bytes())
        self.assertEqual(len({c["id"] for c in cases}),len(cases))
        for c in cases:
            self.assertEqual(len(c["descriptions"]),sum(len(r[6]) for r in c["gold"]))


if __name__=="__main__":
    unittest.main()
