"""Score completed outputs. Labels enter here only after inference.
python experiments/qwen-logs/layout/score_layout.py
"""
import csv
import json
import hashlib
import sys
from collections import Counter
from pathlib import Path

import jsonschema

from reflow import read,write,DIR,HERE,RAW,sha
from ground import propose,model_depth,binding
sys.path.insert(0,str(HERE.parent))
import benchmark_r2 as bench
import document_suite
from compare_runs import match

OLD=DIR.parent/"kilic-r2"
Q4="kilic-eye-v1"
V1="original"
REFLOW="reflow"
LOCKED="source_id"
REVIEW="review"
VERSIONS=[V1,REFLOW,LOCKED,REVIEW]

def source_answer(h):
    """Compatibility representation used only for scoring extracted measurements."""
    return dict(borehole_id=h["id"],depth_unit=h["unit"],final_depth=h["final"],
      ground_level=(h.get("ground") or {}).get("value"),groundwater_depth=(h.get("water") or {}).get("depth"),
      position_as_printed=None,layers=[dict(base_depth=r["base"],base_level=None,material=r.get("material_proposal"),
        description="") for r in h["layers"]],
      spt=[dict(depth=r["depth"],n=0 if r["literal"].replace(" ","").upper()=="N<1" else r["n"],refusal=r["refusal"]) for r in h["spt"]])

def metrics(c,hs,valid=True):
    r=bench.score(c,dict(text=json.dumps(dict(boreholes=hs)),valid_json=valid))
    summ=Counter({k:r[k] for k in ("holes","identified","unit","predicted","bases","expected_bases",
        "internal","internal_expected","materials","ground","ground_expected","final","final_expected","water",
        "water_expected","water_extra","predicted_rows","missing_base","cap","nonincreasing","predicted_tests",
        "tests","expected_spt","refusal_hit","refusals","unmatched")})
    summ["material_predictions"]=sum(bool(l.get("material")) for h in hs for l in h["layers"])
    summ["usable_rows"]=r["predicted_rows"]-r["missing_base"]
    return summ

def stats(rows):
    x=Counter()
    for r in rows:
        x.update(r)
    for k,m,a in (("bases","expected_bases","predicted_rows"),("tests","expected_spt","predicted_tests")):
        for name,num,den in (("recall",x[k],x[m]),("precision",x[k],x[a]),("f1",2*x[k],x[m]+x[a])):
            x[k+"_"+name]=round(num/den,6) if den else None
    return dict(x)

def residuals(h,ref):
    """Distinct alignment for the diagnostics, without changing the official matcher."""
    got=[l["base"] for l in h["layers"]]
    tol=.5 if h["unit"]=="ft" else .1
    if len(got)!=len(ref):
        return []
    return [dict(measured=x,reference=y,delta=round(x-y,4),within=abs(x-y)<=tol+1e-7)
              for x,y in zip(got,ref)]

def portable(h):
    result={**h,"layers":[]}
    for l in h["layers"]:
        result["layers"].append({**l,"notes":[dict(page=n["page"],box=n["box"],sha256=sha(n["text"])) for n in l["notes"]]})
    return result

def score():
    locked=read(DIR/"frozen.json")
    for name,h in locked["files"].items():
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==h
    assert read(DIR/"v1-files.json")==read(OLD/"export-hashes.json")[Q4]
    validator=jsonschema.Draft202012Validator(read(HERE.parents[1]/"docling-qwen"/"schema.json"))
    previous=bench.by_id(read(OLD/(Q4+"-documents-q4.json")))
    orig_digests=read(OLD/"document-digests.json")
    docs={k:read(RAW/(k+"-evidence.json")) for k in ("us","be","au","nsw","reserve","us-neg")}
    assert docs["us"]["sha"]==docs["reserve"]["sha"]==docs["us-neg"]["sha"]==document_suite.USGS
    assert docs["au"]["sha"]==document_suite.TMR
    assert docs["nsw"]["sha"]=="e82797eba83a5b2d679c98302872373c9cdaa6e51b1b5191ce637ec4715dd7d3"
    assert all(hashlib.sha256((RAW/(key+".pdf")).read_bytes()).hexdigest()==docs[key]["sha"] for key in ("us","be","au","nsw"))
    inputs=bench.by_id(read(RAW/"reflow.json"))
    rows=bench.by_id(read(RAW/"v1-layout-q4.json"))
    sources=[(k,h) for k in ("us","au","be") for h in docs[k]["holes"]]
    assert len(rows)==len(sources)==len(inputs)==11 and set(rows)==set(inputs)
    records=[]
    proposals=[]
    copy_diagnostics=[]
    for i,(k,h) in enumerate(sources,1):
        alias=f"case-{i:02d}"
        r=rows[alias]
        src=inputs[alias]
        assert src["source"]==k and src["pages"]==h["pages"]
        assert r["input_sha256"]==src["input_sha256"]==sha(src["document"])
        try:
            ans=json.loads(r["text"])
            valid=validator.is_valid(ans)
        except ValueError:
            valid=False
        answers=ans["boreholes"] if valid else []
        draft=propose(h,answers)
        bound=[dict(m,borehole_id=h["id"]) for m in answers] if binding(h,answers)=="prefix conflict" else answers
        proposals.append(draft)
        copy_diagnostics.append({**draft,"layers":[{**l,"material_proposal":l["copy_check"]} for l in draft["layers"]]})
        records.append(dict(source=k,pages=h["pages"],id=h["id"],model_ids=[m["borehole_id"] for m in answers],
          valid=valid,alias=alias,input_sha256=r["input_sha256"],binding=draft["model_binding"],
          flags=draft["flags"],answers={REFLOW:answers,LOCKED:bound,REVIEW:[source_answer(draft)]}))
    assert len({r["id"] for r in records})==11
    write(RAW/"review.json",proposals)
    # No reference material is read before the candidate proposals have been written.
    cases=document_suite.historic_cases()
    detail=[]
    for case in cases:
        k="us" if case["layout"].startswith("us-") else "be" if case["layout"].startswith("be-") else "au"
        key=case["id"]
        group=[r for r in records if r["source"]==k and r["pages"]==case["pages"]]
        if not group:raise ValueError("Missing group")
        prior=previous[key]
        assert prior["input_sha256"]==orig_digests[key]["input_sha256"]
        a=json.loads(prior["text"])
        assert validator.is_valid(a)
        results={V1:metrics(case,a["boreholes"])}
        for method in [REFLOW,LOCKED,REVIEW]:
            results[method]=metrics(case,[h for r in group for h in r["answers"][method]])
        detail.append(dict(key=key,source=k,pages=case["pages"],reference_ids=[g[0] for g in case["gold"]],metrics=results))
    assert sum(len(d["reference_ids"]) for d in detail)==11
    totals={name:{v:stats(d["metrics"][v] for d in detail if d["source"] in include) for v in VERSIONS}
        for name,include in [("all",["us","au","be"]),("english",["us","au"]),("us",["us"]),("au",["au"]),("be",["be"])]}
    old=read(OLD/"results.json")["q4"]["groups"]["field"][0]
    for k in ("bases","identified","expected_bases","tests","predicted_tests","predicted_rows","missing_base","final","unit"):
        assert old[k]==totals["all"][V1][k]
    actual={g[0]:g for c in cases for g in c["gold"]}
    copy_matches=0
    for h in copy_diagnostics:
        if h["id"] in actual:
            copy_matches+=metrics({"gold":[actual[h["id"]]],"split":"field"},[source_answer(h)])["materials"]
    copy_proposed=sum(l.get("material_proposal") is not None for h in copy_diagnostics for l in h["layers"])
    for h,r in zip(proposals,records):
        r.pop("answers")
        r["residuals"]=residuals(h,actual[h["id"]][6])
    held=read(DIR/"reserved.json")   # draft readings from the report: git-ignored
    assert held["sha256"]==docs["reserve"]["sha"] and held["picked"]==locked["pages"]
    assert sorted(held["picked"]+held["continuation_context"])==docs["reserve"]["pages"]
    items=docs["reserve"]["holes"]
    assert len({h["id"] for h in items})==len(items)
    reserve=[]
    for name,pages,bases in held["holes"]:
        h=next((h for h in items if h["id"]==name and h["pages"]==pages and h["unit"]=="ft"),None)
        pred=[l["base"] for l in h["layers"]] if h else []
        ok=lambda a,b:abs(a-b)<=held["tolerance"]+1e-7
        reserve.append(dict(id=name,pages=pages,bases=match(bases,pred,ok),expected=len(bases),
          reference=bases,measured=pred,identified=bool(h),final=bool(h and ok(h["final"],bases[-1]))))
    trial=dict(holes=len(reserve),reported=len(items),identified=sum(r["identified"] for r in reserve),
      expected=sum(r["expected"] for r in reserve),matched=sum(r["bases"] for r in reserve),
      emitted=sum(len(h["layers"]) for h in items),final=sum(r["final"] for r in reserve),rows=reserve)
    controls={k:{"pages":docs[k]["pages"],"emitted":len(docs[k]["holes"])} for k in ("us-neg","nsw")}
    out=dict(totals=totals,cases=detail,per_hole=records,holdout=trial,controls=controls,
        copy_check={"matched":copy_matches,"proposed":copy_proposed},
        sha256={k:d["sha"] for k,d in docs.items()},reader=locked,model=Q4,review_required=True,
        original_pdf_be_sha256=orig_digests["be-dov-1969-010172-1"]["pdf_sha256"],
        unchanged_app=read(DIR/"unchanged.json")=={k:hashlib.sha256((HERE.parents[2]/k).read_bytes()).hexdigest() for k in read(DIR/"unchanged.json")})
    write(DIR/"layout-results.json",out)
    write(DIR/"trace.json",dict(primary=[portable(h) for h in proposals],reserved=[portable(h) for h in items]))
    with (DIR/"comparison.csv").open("w",encoding="utf-8-sig",newline="") as fh:
        rows=[dict(source=r["source"],pages="p"+",".join(map(str,r["pages"])),method=m,**r["metrics"][m]) for r in detail for m in VERSIONS]
        writer=csv.DictWriter(fh,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("All references scored. App unchanged",out["unchanged_app"])
    for v,x in totals["all"].items():
        print(v,*[k+"="+str(x[k]) for k in ("identified","final","bases","internal","tests","materials","material_predictions","predicted_rows","missing_base")])
    print("reserved",trial["matched"],trial["expected"],"negative controls",sum(r["emitted"] for r in controls.values()))

if __name__=="__main__":
    score()
