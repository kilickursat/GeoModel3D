"""Replay archived Kilic-Eye evaluations locally. No GPU or network is used here.

Usage: python compare_runs.py PATH
PATH should contain keys.json from app.eval_cases()[0], eval-kilic-eye-v1-20261207-073516.json,
eval-kilic-eye-v2-r1-20261212-111131.json, and both JS suite output files. See diagnosis.py for
distribution.json and app.py --stage probe for replay-text.json and frozen-probe.json.
Running app.py --stage continuation adds the matched-prefix comparison.
"""
import json
import random
import re
import statistics as st
import sys
import unicodedata as ud
from collections import Counter
from pathlib import Path

import common


def read(p):
    return json.loads(p.read_bytes())


def norm(s):
    return "".join(x for x in ud.normalize("NFKC", s or "").casefold() if x.isalnum())


def match(expected, actual, ok):
    """Maximum cardinality bipartite match. No prediction gets reused."""
    owner = {}
    def place(i, visited):
        for j, a in enumerate(actual):
            if j in visited or not ok(expected[i], a):
                continue
            visited.add(j)
            if j not in owner or place(owner[j], visited):
                owner[j] = i
                return True
        return False
    for i in range(len(expected)):
        place(i, set())
    return len(owner)


def field_repair(h, source):
    """Counterfactual repair only if printed ID and both angles can be found on the source page."""
    if h.get("position_as_printed") or not source:
        return h
    parts = re.fullmatch(r"(.+?)\s*[：:]\s*(北\s*緯.+?東\s*経.+)", h.get("borehole_id") or "")
    if not parts or not common.parse_position(parts[2]):
        return h
    coords = re.split(r"(?=東\s*経)", parts[2])
    clean = lambda s: re.sub(r"\s+", "", s).replace("’","'").replace("”",'"').replace("′","'").replace("″",'"')
    if all(clean(p) in clean(source) for p in [parts[1],*coords]):
        return {**h, "borehole_id":parts[1].strip(), "position_as_printed":parts[2], "position":common.parse_position(parts[2])}
    return h


def transitions(layers):
    """A row with text but no top, base depth or base elevation is unlocated."""
    empty=[all(l[p] is None for p in ("top_depth","base_depth","base_level")) for l in layers]
    pairs=Counter(zip(empty,empty[1:]))
    longest=run=0
    for state in empty:
        run=run+1 if state else 0
        longest=max(longest,run)
    return (empty.index(True) if any(empty) else len(empty)), dict(
        all_null=sum(empty),has_empty=int(any(empty)),first_empty=int(bool(empty and empty[0])),
        ends_empty=int(bool(empty and empty[-1])),ten_empty=int(longest>=10),
        enter=pairs[(False,True)],stay=pairs[(True,True)],recover=pairs[(True,False)])


def real(r, key, source):
    holes = r.get("validation", {}).get("boreholes", [])
    # The two archived runs each provide one result per single-target input.
    if len(holes)!=1:
        raise ValueError(f"Expected one recorded hole for paired diagnosis of {r['id']}")
    h = holes[0]
    s = common.score({"boreholes":[h]},key)
    old = r["score"]
    for name in ("id_right","position_right","final_right","boundaries","spt"):
        assert s[name]==old[name], (r["id"],name)
    repaired = field_repair(h,source)
    t = common.score({"boreholes":[repaired]},key)
    layers = h["layers"]
    first,seq = transitions(layers)
    prefix = common.score({"boreholes":[{**h,"layers":layers[:first]}]},key)["boundaries"]["found"]
    bases = [l["base"] for l in layers if l["base"] is not None]
    truth = [l[1] for l in key["layers"]]
    unit = h["depth_unit"]==key["unit"]
    base_ok = lambda x,y: unit and abs(x-y) <= (.5 if key["unit"]=="ft" else .1)+1e-9
    test_ok = lambda x,y: unit and abs(x[0]-y["depth"]) <= (.6 if key["unit"]=="ft" else .2)+1e-9 and x[1]==y["n"] and x[2]==y["refusal"]
    p=key.get("final")
    internal=[b for b in bases if p is None or abs(b-p)>1e-6]
    hits=match(truth,bases,base_ok)
    cols=dict(holes=1, id=s["id_right"], pos=s["position_right"], fixed_id=t["id_right"],fixed_pos=t["position_right"],
              ground=s["ground_right"], final=s["final_right"],water=s["water_right"],
              water_expected=key["water"] is not None,
              water_hit=key["water"] is not None and s["water_right"],
              water_missed=key["water"] is not None and h["groundwater_depth"] is None,
              water_spurious=key["water"] is None and h["groundwater_depth"] is not None,
              material_depth=s["material_by_depth"], legacy_bases=s["boundaries"]["found"],legacy_spt=s["spt"]["right"],
              expected_bases=len(truth), layers=len(layers), usable_bases=len(bases), matched_bases=hits,
              id_gated_bases=hits if s["id_right"] else 0,internal_expected=len(truth[:-1]),
              internal_hits=match(truth[:-1],internal,base_ok),expected_spt=len(key["spt"]),returned_spt=len(h["spt"]),
              matched_spt=match(key["spt"],h["spt"],test_ok), total_refusals=sum(t[2] for t in key["spt"]),
              matched_refusals=match([t for t in key["spt"] if t[2]],h["spt"],test_ok),
              hits_before_empty=prefix, extra_hits_after_empty=s["boundaries"]["found"]-prefix, **seq,
              repeats=sum(l==m for l,m in zip(layers,layers[1:])),cap=len(layers)==60, no_base=not bases,
              above20=len(layers)>20, nonmonotone=any(q<=p for p,q in zip(bases,bases[1:])),
              validated=h["status"]=="validated",
              accepted_wrong=h["status"]=="validated" and not(s["position_right"] and s["boundaries"]["found"]==len(truth)))
    return Counter({k:(int(v) if isinstance(v,bool) else v) for k,v in cols.items()})


def totals(rows):
    s = Counter()
    for row in rows:
        s.update(row)
    if s["holes"]:
        s["material_depth"] = round(s["material_depth"]/s["holes"],5)
        for k, denom in (("bases","usable_bases"),("spt","returned_spt")):
            n,p,t = s["matched_"+k],s[denom],s["expected_"+k]
            for metric, num, den in (("precision",n,p),("recall",n,t),("f1",2*n,p+t)):
                s[k+"_"+metric]=round(num/den,5) if den else None
    return dict(s)


def short_case(c,raw):
    result = Counter(inputs=1, complete=int(raw["valid_json"]), expected=len(c["gold"]), negatives=int(not c["gold"]))
    holes=json.loads(raw["text"])["boreholes"] if raw["valid_json"] else []
    result["returned"]=len(holes)
    result["abstained"]=int(not c["gold"] and not holes and raw["valid_json"])
    n=0
    for name,unit,ground,end,water,pos,bases,mats,tests in c["gold"]:
        text=c["descriptions"][n:n+len(bases)]
        n+=len(bases)
        result.update(named=int(name is not None),layers=len(bases),tests=len(tests),ground_printed=int(ground is not None))
        h=next((h for h in holes if h["borehole_id"]==name),None)
        if h is None:
            continue
        holes.remove(h)
        result["named_hit"]+=name is not None
        result["identified"]+=1
        if h["depth_unit"]!=unit:
            continue
        result["final_hit"]+=h["final_depth"]==end
        result["ground_hit"]+=ground is not None and h["ground_level"]==ground
        result["source_descriptions"]+=match(text,h["layers"],lambda x,y:norm(x)==norm(y["description"]))
        result["rows_in_matched"]+=len(h["layers"])
        result["test_hit"]+=match(tests,h["spt"],lambda x,y:abs(x[0]-y["depth"])<1e-6 and x[2]==y["refusal"] and
                                  (x[1]==y["n"] or (x[2] and x[1] is None and y["n"]==50)))
        def base(l):
            if l["base_depth"] is not None: return l["base_depth"]
            if l["base_level"] is not None and h["ground_level"] is not None: return round(h["ground_level"]-l["base_level"],6)
        result["base_hit"]+=match(bases,h["layers"],lambda x,y:x==base(y))
        result["base_text_hit"]+=match(list(zip(bases,text)),h["layers"],lambda x,y:x[0]==base(y) and norm(y["description"])==norm(x[1]))
        result["base_mat_hit"]+=match(list(zip(bases,mats)),h["layers"],lambda x,y:x[0]==base(y) and y["material"]==x[1])
    result["unmatched_predictions"]=len(holes)
    return result


def sensitivity(reports):
    """Resample whole source reports, keeping both readings of every log together."""
    rng=random.Random(438)
    def delta(rows):
        return round(100*sum(b["legacy_bases"]-a["legacy_bases"] for a,b in rows)/
                     sum(a["expected_bases"] for a,b in rows),3)
    changes=sorted(delta(rng.choices(reports,k=len(reports))) for _ in range(10000))
    omitted=[delta(reports[:i]+reports[i+1:]) for i in range(len(reports))]
    return dict(reports=len(reports),bootstrap_pp=[changes[249],changes[9749]],
                omit_one_pp=[min(omitted),max(omitted)])


def probes(d,raw):
    names=["kilic-eye-v1","kilic-eye-v2-r1"]
    result={}
    if (d/"frozen-probe.json").exists():
        p=read(d/"frozen-probe.json")
        result["fourth_base"]=[dict(count=len(a),**{t:st.mean(r[t]["null"] for r in a) for t in ("full","short")})
                               for a in [[r for r in p["probe"] if r["model"]==name] for name in names]]
        headers=p["headers"]
        for r in headers:
            h=raw[1][r["id"]]["validation"]["boreholes"][0]
            assert r["original"]["complete"] and (r["original"]["name"],r["original"]["position"])==(h["borehole_id"],h["position_as_printed"])
        result["headers"]=dict(count=len(headers),**{m:sum(bool(r[m]["position"]) and
                common.parse_position(r[m]["position"])==raw[0][r["id"]]["validation"]["boreholes"][0]["position"]
                for r in headers) for m in ("original","separate")})
    if (d/"continuation.json").exists():
        rows=read(d/"continuation.json")
        sets=[{(r["id"],r["history"]):r for r in rows if r["model"]==name} for name in names]
        assert sets[0].keys()==sets[1].keys() and len(sets[0])*2==len(rows)
        for origin in ["all",*names]:
            ids=[k for k in sets[0] if origin=="all" or k[1]==origin]
            pairs=[(sets[0][k]["after"],sets[1][k]["after"]) for k in ids]
            result[origin]=dict(n=len(ids),documents=len({k[0] for k in ids}),
                checkpoints=[{m:dict(joint=st.mean(s[k][m]["joint"] for k in ids),
                                     both=sum(s[k][m]["both_greedy"] for k in ids)) for m in ("before","after")} for s in sets],
                higher=sum(b["joint"]>a["joint"] for a,b in pairs),
                switched_to=sum(b["both_greedy"] and not a["both_greedy"] for a,b in pairs),
                switched_from=sum(a["both_greedy"] and not b["both_greedy"] for a,b in pairs))
    return result


def audit(d):
    keys={r["id"]:r for r in read(d/"keys.json")}
    docs=read(d/"distribution.json")
    replay=read(d/"replay-text.json")
    assert replay and all(item["tokens"]==item["archived"] for item in replay.values())
    texts={k:v["text"] for k,v in replay.items()}
    runs=["kilic-eye-v1","kilic-eye-v2-r1"]
    files=["eval-kilic-eye-v1-20261207-073516.json","eval-kilic-eye-v2-r1-20261212-111131.json"]
    raw=[{r["id"]:r for r in read(d/f)} for f in files]
    if not all(set(keys)<=set(r) for r in raw):
        raise ValueError("Missing result for a required paired case")
    assert all(not r[k]["validation"]["schema_errors"] for r in raw for k in keys)
    assert all(raw[0][k]["read"]["sources"]==raw[1][k]["read"]["sources"] and
               raw[0][k]["extract"]["prompt_tokens"]==raw[1][k]["extract"]["prompt_tokens"] for k in keys)
    pairs={k:[real(v[k],case["key"],texts.get(k)) for v in raw] for k,case in keys.items()}
    groups={}
    for k,c in keys.items():
        v1,r1=pairs[k]
        for g in ("all",c["group"],c["report"],"multi" if len(c["pages"])>1 else "one",
                  "both_empty" if v1["has_empty"] and r1["has_empty"] else "other_empty",
                  "scan" if "PP-OCRv6" in raw[0][k]["read"]["sources"] else "native",
                  "r1_cap" if r1["cap"] else "below_cap", "both_below" if not r1["cap"] and not v1["cap"] else "either_cap",
                  "lost_coordinate" if v1["pos"] and not r1["pos"] else "other_position"):
            groups.setdefault(g,[]).append(k)
    grouped={g:[totals(pairs[k][i] for k in ids) for i in range(2)] for g,ids in groups.items()}
    tests=read(Path(__file__).with_name("regression.json"))
    q4={}
    for model in runs:
        rawq={r["id"]:r for r in read(d/f"{model}-q4.json")}
        q4[model]={}
        for g in ("review","challenge","all"):
            s=Counter()
            for c in tests:
                if g=="all" or g==c["split"]:
                    s.update(short_case(c,rawq[c["id"]]))
            q4[model][g]=dict(s)
    changes={k:{name:sum(func(y[k]-x[k]) for x,y in pairs.values()) for name,func in
                       (("better",lambda d:d>0),("same",lambda d:d==0),("worse",lambda d:d<0))}
             for k in ("id","pos","matched_bases","legacy_bases","matched_spt","ground","final","material_depth")}
    assert set(replay)==set(groups["native"])
    reports=[grouped[k] for k in sorted({c["report"] for c in keys.values()})]
    return {"runs":runs,"profiles":docs["stats"],"real_median_chars":st.median(len(doc) for doc in texts.values()),
            "probes":probes(d,raw),"sensitivity":sensitivity(reports),
            "real":grouped,"changes":changes,"q4":q4,"detail":pairs}


if __name__=="__main__":
    d=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/".cache"/"kilic-v2"
    result=audit(d)
    (d/"paired-scores.json").write_text(json.dumps(result,indent=1,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"real":result["real"]["all"],"changes":result["changes"],
                      "synthetic":{k:r["all"] for k,r in result["q4"].items()}}))
