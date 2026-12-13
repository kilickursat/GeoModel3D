"""Paired release evaluation. Reads archived predictions and never runs or uploads a model.

python experiments/qwen-logs/benchmark_r2.py [--progress]
Use --progress only to inspect the common completed subset. Missing cases, malformed
outputs, changed inputs, or failures in a required suite cannot qualify a release.
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata

import common
import compare_runs as paired
import document_suite
import international

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
D=ROOT/".cache"/"kilic-r2"
OLD=ROOT/".cache"/"kilic-v2"
V1="kilic-eye-v1"
R2="kilic-eye-v2-r2"
RUNS=(V1,R2)
read=paired.read


def by_id(rows):
    indexed={r["id"]:r for r in rows}
    if len(indexed)!=len(rows):
        raise ValueError("Duplicate case identifier")
    return indexed


def condition(value,message):
    if not value:
        raise ValueError(message)


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def idnorm(s):
    return re.sub(r"[\s\-_.()（）]","",s or "").lower()


def raw_metrics(row,key):
    # Preserve all denominators for abstentions and errors. The published metric
    # falls back to the first prediction on ID mismatch. Also report ID-gated hits.
    hs=row.get("validation",{}).get("boreholes",[])
    h=next((h for h in hs if idnorm(h["borehole_id"])==idnorm(key["id"])),hs[0] if hs else None)
    if h is None:
        h=dict(borehole_id=None,position=None,depth_unit=None,ground_level=None,final_depth=None,
               groundwater_depth=None,layers=[],spt=[],flags=[],status="review")
        row={**row,"score":common.score({"boreholes":[h]},key)}
    result=paired.real({**row,"validation":{"boreholes":[h]}},key,None)
    if not hs:
        result["water"]=0
    result.update(dict(complete=int(not row.get("error") and not row.get("validation",{}).get("schema_errors")),
                       one=int(len(hs)==1),units=int(h["depth_unit"]==key["unit"]),extra=max(0,len(hs)-1)))
    if len(hs)>1:
        for hole in hs:
            if hole is not h:
                result["usable_bases"]+=sum(l.get("base") is not None for l in hole["layers"])
                result["returned_spt"]+=len(hole["spt"])
    result["all_bases"]=int(result["matched_bases"]==result["expected_bases"]==result["usable_bases"]
                            and result["all_null"]==0 and len(hs)==1 and len(h["layers"])==len(key["layers"])
                            and not result["nonmonotone"])
    result["fully_matched"]=int(all(result[k] for k in ("id","units","pos","ground","final","water","all_bases"))
                                and result["matched_spt"]==result["expected_spt"]==result["returned_spt"]
                                and result["material_depth"]==1)
    result["validated_with_mismatch"]=int(result["validated"] and not result["fully_matched"])
    result["final_short"]=int(h.get("final_depth") is not None and key.get("final") is not None and
                              h["final_depth"]<key["final"]-.05)
    return result


def progress(path,partial):
    if partial and not path.exists():
        return {}
    return by_id(read(path))


def historic(partial=False):
    cases=by_id(read(OLD/"keys.json")+[document_suite.tmr_key()])
    a=by_id(read(OLD/"eval-kilic-eye-v1-20261207-073516.json"))
    b=progress(D/f"{R2}-field-bf16.json",partial)
    condition(set(cases)==set(a) and len(cases)==62,"Unexpected historical keys")
    condition(set(b)<=set(a) and (partial or set(a)==set(b)),"Incomplete BF16 pair")
    groups=defaultdict(list)
    details={}
    for name in sorted(b):
        case=cases[name]
        x,y=a[name],b[name]
        condition(x["model"]==V1 and y["model"]==R2 and x["report"]==y["report"]==case["report"],name)
        if not y.get("error"):
            condition(x["read"]["sources"]==y["read"]["sources"] and
                      x["extract"]["prompt_tokens"]==y["extract"]["prompt_tokens"],"Reader mismatch "+name)
        details[name]=[raw_metrics(row,case["key"]) for row in (x,y)]
        for group in ("published62",case["group"],"scans" if "PP-OCRv6" in x["read"]["sources"] else "native",
                      "multipage" if len(case["pages"])>1 else "single",case["report"],
                      "Japan" if name.startswith("jp-") else "outside-Japan"):
            groups[group].append(name)
        if case["report"]!="tmr":
            groups["paired61"].append(name)
    totals={g:[paired.totals(details[n][i] for n in names) for i in range(2)] for g,names in groups.items()}
    changes={}
    for k in ("legacy_bases","matched_bases","matched_spt","id","pos","material_depth"):
        changes[k]={label:sum(f(v[k]-u[k]) for u,v in details.values()) for label,f in
                    [("win",lambda x:x>0),("tie",lambda x:x==0),("loss",lambda x:x<0)]}
    return dict(groups=totals,changes=changes,details=details,completed=len(b),expected=len(a),
                errors={k:r["error"] for k,r in b.items() if r.get("error")})


def text_norm(s):
    return "".join(unicodedata.normalize("NFKC",s).casefold().split())


def position_ok(expected,actual):
    if expected is None:
        return actual in ("",None)
    pos=common.parse_position(actual)
    if not pos:
        return False
    geo=abs(expected[0])<=90 and abs(expected[1])<=180
    fields=("lat","lon") if geo else ("x","y")
    return all(k in pos and abs(v-pos[k]) < (1e-4 if geo else 1.) for k,v in zip(fields,expected))


def level_base(layer,hole):
    if layer["base_depth"] is not None:
        return layer["base_depth"]
    if layer["base_level"] is not None and hole["ground_level"] is not None:
        return round(hole["ground_level"]-layer["base_level"],6)
    return None


def score(c,row):
    # Invalid output is a miss, including on negatives. An empty valid response can
    # only earn abstention credit when the reference has no boreholes.
    truth=c["gold"]
    field=c["split"]=="field"
    hs=json.loads(row["text"])["boreholes"] if row["valid_json"] else []
    totals=Counter(inputs=1,valid=int(row["valid_json"]),holes=len(truth),predicted=len(hs),
                   negatives=int(not truth),abstain=int(not truth and not hs and row["valid_json"]),
                   count_ok=int(len(truth)==len(hs) and row["valid_json"]),
                   predicted_rows=sum(len(h["layers"]) for h in hs),predicted_tests=sum(len(h["spt"]) for h in hs))
    totals["predicted_refusals"]=sum(t["refusal"] for h in hs for t in h["spt"])
    totals["missing_base"]=sum(level_base(l,h) is None for h in hs for l in h["layers"])
    totals["cap"]=sum(len(h["layers"])>=60 for h in hs)
    totals["nonincreasing"]=0
    for h in hs:
        vals=[v for l in h["layers"] if (v:=level_base(l,h)) is not None]
        totals["nonincreasing"]+=any(a>=b for a,b in zip(vals,vals[1:]))
    totals["water_extra"]=sum(h["groundwater_depth"] is not None for h in hs)
    totals["position_extra"]=sum(bool(h.get("position_as_printed")) for h in hs)
    offset=0
    for name,unit,ground,end,water,xy,bases,mats,tests in truth:
        texts=c.get("descriptions",[])[offset:offset+len(bases)]
        offset+=len(bases)
        totals.update(expected_bases=len(bases),expected_spt=len(tests),internal_expected=max(len(bases)-1,0),
                      text_expected=len(texts),named_expected=int(name is not None),water_expected=int(water is not None),
                      final_expected=int(end is not None),pos_expected=int(xy is not None),ground_expected=int(ground is not None),
                      refusals=sum(t[2] for t in tests))
        selected=next((h for h in hs if h["borehole_id"]==name),None)
        if selected is None:
            continue
        hs.remove(selected)
        totals["named"]+=name is not None
        totals["identified"]+=1
        if selected["depth_unit"]!=unit:
            continue
        totals["unit"]+=1
        w=selected["groundwater_depth"]
        p=selected.get("position_as_printed")
        if water is not None and w is not None:
            totals["water_extra"]-=1
        if xy is not None and p:
            totals["position_extra"]-=1
        def close(value,actual,margin):
            return value is not None and actual is not None and abs(value-actual)<=(margin if field else 0)+1e-7
        totals["water"]+=close(water,w,.1)
        totals["position"]+=xy is not None and position_ok(xy,p)
        totals["ground"]+=close(ground,selected["ground_level"],.05)
        totals["final"]+=close(end,selected["final_depth"],.5 if unit=="ft" else .05)
        layers=selected["layers"]
        def boundary(x,l):
            return close(x,level_base(l,selected),.5 if unit=="ft" else .1)
        def spt(t,out):
            # Only the original synthetic refusal fixtures use null to mean
            # "printed 50 over a short drive". Real counts must match the key.
            count=t[1]==out["n"] or (c["split"] in ("review","challenge") and t[2] and t[1] is None and out["n"]==50)
            return count and t[2]==out["refusal"] and close(t[0],out["depth"],.6 if unit=="ft" else .2)
        totals["bases"]+=paired.match(bases,layers,boundary)
        totals["internal"]+=paired.match(bases[:-1],[l for l in layers if level_base(l,selected)!=end],boundary)
        totals["materials"]+=paired.match(list(zip(bases,mats)),layers,lambda pair,l:boundary(pair[0],l) and pair[1]==l["material"])
        totals["descriptions"]+=paired.match(list(zip(bases,texts)),layers,lambda pair,l:boundary(pair[0],l) and text_norm(pair[1])==text_norm(l["description"]))
        totals["tests"]+=paired.match(tests,selected["spt"],spt)
        totals["refusal_hit"]+=paired.match([t for t in tests if t[2]],selected["spt"],spt)
    totals["unmatched"]=len(hs)
    return totals


def aggregate(rows):
    out=Counter()
    for r in rows:
        out.update(r)
    for k,expected,predicted in (("bases","expected_bases","predicted_rows"),("tests","expected_spt","predicted_tests"),
                                 ("materials","expected_bases","predicted_rows"),("identified","holes","predicted")):
        n=out[expected]+out[predicted]
        if n:
            out[k+"_f1"]=round(2*out[k]/n,6)
    return dict(out)


def cases_for_suite(label):
    extra=international.suite()
    if label=="international":
        return by_id(read(HERE/"regression.json")+extra)
    base=by_id(extra)
    pdf=[{**base[row["source"]],**row} for row in read(D/"rendered.json")]
    samples=pdf+document_suite.historic_cases()
    if (D/"documents.json").exists():
        actual=by_id(read(D/"documents.json"))
        condition(set(actual)=={c["id"] for c in samples},"Document count mismatch")
        for c in samples:
            c["document"]=actual[c["id"]]["document"]
    return by_id(samples)


def group_names(c):
    split=c["split"]
    if split in ("review","challenge"):
        return ["original24",split]
    if split in ("ocr","pdf"):
        return [split]
    if split=="field":
        return ["field",c["layout"]]
    if split=="stress":
        return ["stress"]
    return ["international",c["layout"],"held_out" if c["lang"] in international.UNSEEN else "languages_in_mix",
            "lang-"+c["lang"]]


def q4(partial=False):
    buckets=defaultdict(list)
    detail={}
    input_hashes={}
    metadata=read(D/"dataset.json")
    seen=set(metadata["hashes"])
    schema=read(HERE.parent/"docling-qwen"/"schema.json")
    import jsonschema
    validator=jsonschema.Draft202012Validator(schema)
    for label in ("international","documents"):
        if partial and label=="documents" and not (D/"rendered.json").exists():
            continue
        cases=cases_for_suite(label)
        files=[progress(D/f"{run}-{label}-q4.json",partial) for run in RUNS]
        for data in files:
            condition(set(data)<=set(cases) and (partial or set(data)==set(cases)),f"Missing or extra {label} cases")
        for name,c in cases.items():
            if name in detail:
                raise ValueError("Case repeated across suites")
            if "document" in c:
                expected=digest(c["document"])
                condition(digest("".join(c["document"].casefold().split())) not in seen,"Training input repeated in evaluation")
            else:
                expected=read(D/"document-digests.json")[name]["input_sha256"]
            input_hashes[name]=expected
            if not all(name in data for data in files):
                continue
            rows=[data[name] for data in files]
            condition(rows[0]["prompt_tokens"]==rows[1]["prompt_tokens"],"Prompt length mismatch "+name)
            detail[name]=[]
            for row in rows:
                condition(row["input_sha256"]==expected,"Input digest mismatch "+name)
                try:
                    answer=json.loads(row["text"])
                    valid=validator.is_valid(answer)
                except (ValueError,TypeError):
                    valid=False
                r=score(c,{**row,"valid_json":valid})
                r["at_limit"]=int(row["new_tokens"]>=4000)
                detail[name].append(r)
            for g in group_names(c):
                buckets[g].append(name)
    totals={g:[aggregate(detail[k][i] for k in names) for i in range(2)] for g,names in buckets.items()}
    return dict(groups=totals,details=detail,completed=len(detail),expected=115,input_hashes=input_hashes)


def check_group(a,b,high,low,primary):
    # F1 can be undefined on a report without reference or predicted SPTs.
    def delta(m):
        return (b.get(m) or 0)-(a.get(m) or 0)
    regress=[m for m in high if delta(m)<0]
    regress.extend(m for m in low if delta(m)>0)
    gains=[m for m in primary if delta(m)>0]
    return dict(worse=sorted(set(regress)),better=sorted(set(gains)),passed=not regress and bool(gains))


def release(bf,js):
    # Each suite must improve at least one primary metric while retaining every
    # other metric. A tie at the ceiling can preserve a metric but cannot earn a win.
    incomplete=bf["completed"]!=bf["expected"] or js["completed"]!=js["expected"] or bool(bf["errors"])
    checks={}
    original=["id","pos","ground","final","water","water_hit","legacy_bases","internal_hits","matched_bases","fully_matched",
              "material_depth","bases_f1","legacy_spt","matched_spt","spt_f1","matched_refusals","id_gated_bases","all_bases"]
    bf_risks=["water_missed","water_spurious","accepted_wrong","validated_with_mismatch","all_null","cap","extra",
              "nonmonotone","no_base","first_empty","repeats","final_short"]
    for label in ("published62","paired61","unseen","seen","native","scans","multipage","single","outside-Japan"):
        if label not in bf["groups"]:
            incomplete=True
            continue
        checks["bf16/"+label]=check_group(*bf["groups"][label],
            original+["complete","one","units","bases_precision","spt_precision"],bf_risks,original)
    primary=["named","identified","unit","water","position","final","ground","bases","bases_f1","materials",
             "descriptions","internal","tests","tests_f1","refusal_hit","abstain","count_ok","identified_f1","materials_f1"]
    q4_risks=["unmatched","cap","missing_base","nonincreasing","position_extra","water_extra","at_limit"]
    for label in ("original24","review","challenge","international","held_out","stress","interval","reverse","pdf","ocr",
                  "field","us-usgs-ofr90-90","be-dov-1969-010172","tmr"):
        if label not in js["groups"]:
            incomplete=True
            continue
        checks["q4/"+label]=check_group(*js["groups"][label],primary+["valid"],q4_risks,primary)
    # A stronger aggregate cannot hide a language going backwards or invalid JSON.
    for label,(a,b) in js["groups"].items():
        if label.startswith("lang-") or label=="negative":
            check=check_group(a,b,primary+["valid"],q4_risks,primary)
            if check["worse"]:
                checks["q4/"+label]=check
    errors=sum(rows[1]["valid"]==0 for rows in js["details"].values())
    allowed=bool(checks) and not incomplete and not errors and all(r["passed"] for r in checks.values())
    return dict(eligible=allowed,complete=not incomplete,invalid_q4=errors,benchmarks=checks)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--progress",action="store_true")
    args=parser.parse_args()
    bf=historic(args.progress)
    js=q4(args.progress)
    result=dict(models=RUNS,bf16=bf,q4=js,release=release(bf,js))
    output=D/("progress.json" if args.progress else "results.json")
    output.write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding="utf-8")
    print("BF16",bf["completed"],"of",bf["expected"],"Q4",js["completed"],"of",js["expected"])
    print("Eligible for review as a replacement",result["release"]["eligible"])
    if not args.progress and not result["release"]["eligible"]:
        sys.exit(2)


if __name__=="__main__":
    main()
