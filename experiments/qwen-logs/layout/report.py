"""Build a private self-contained report with local page overlays after scoring."""
import base64
import html
import hashlib
import json
import zipfile
import re
from reflow import read,write,RAW,DIR,HERE

esc=lambda v:html.escape(str(v))
z=read(DIR/"layout-results.json")
assert z["unchanged_app"] and len(z["per_hole"])==11 and all(v["valid"] for v in z["per_hole"])
tr=read(DIR/"trace.json")
marks=read(RAW/"water-marks.json")
write(DIR/"water-marks.json",marks)
primary=z["totals"]["all"]
methods={"original":"Original v1 Q4","reflow":"v1 on separate logs","source_id":"v1 with printed ID retained","review":"Layout reader for review"}
def ratio(a,b):
    return f"{a}/{b}" if b else "—"
def table(cols,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(k)+'</th>' for k in cols)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def cells(g):
    return [ratio(g[a],g[b]) for a,b in [("identified","holes"),("bases","expected_bases"),("tests","expected_spt"),
        ("final","final_expected"),("materials","expected_bases"),("missing_base","predicted_rows")]]
comparison=table(["Method","IDs","Layer bases","SPTs","Final depth","Base + material","Rows missing a base"],[[name,*cells(primary[k])] for k,name in methods.items()])
countries=table(["Source","Holes","Original v1","Separate logs","Printed ID","Layout reader","SPTs from layout"],[
   [name,z["totals"][k]["review"]["holes"],*[cells(z["totals"][k][m])[1] for m in methods],cells(z["totals"][k]["review"])[2]]
   for name,k in [("USGS · English, feet","us"),("Queensland · English, metres","au"),("Flanders · Dutch, metres","be"),("All English logs","english")]])
original=[(d["key"],d["metrics"]) for d in z["cases"]]
data={}
for h in tr["primary"]+tr["reserved"]:
    data[h["id"]]=h
names={"us":"USGS","au":"Queensland","be":"Flanders"}
hole_rows=[]
visuals={}
choices=[]
for r in z["per_hole"]:
    k,name=r["source"],r["id"]
    name2=", ".join(r["model_ids"])
    h=data[name]
    ok=sum(c["within"] for c in r["residuals"])
    n=len(r["residuals"])
    hole_rows.append([names[k],name,name2,",".join(map(str,r["pages"])),ratio(ok,n),len(h["spt"]),len(h["layers"])])
    choices.append(dict(key=name,source=k,pages=r["pages"],hits=ok,expected=n,rows=r["residuals"],model=name2))
reserve=z["holdout"]
for r in reserve["rows"]:
    rows=[]
    if r["identified"]:
        for a,b in zip(r["measured"],r["reference"]):
            rows.append(dict(reference=b,measured=a,within=abs(b-a)<=.5000001))
    choices.append(dict(key=r["id"],source="us",pages=r["pages"],hits=r["bases"],expected=r["expected"],rows=rows,model=None))
for c in choices:
    for n in c["pages"]:
        code=c["source"]+"-"+str(n)
        if code in visuals:
            continue
        p=read(RAW/(code+".json"))
        assert p["sha"]==z["sha256"][c["source"]]
        visuals[code]=dict(w=p["rasterWidth"],h=p["rasterHeight"],
           img=base64.b64encode((RAW/(code+".png")).read_bytes()).decode("ascii"))
holdout=table(["USGS ID","PDF sheets","Bases","Outcome"],[[r["id"],", ".join(map(str,r["pages"])),ratio(r["bases"],r["expected"]),"Returned" if r["identified"] else "Withheld"]for r in reserve["rows"]])
cases=table(["Source","Printed ID","Reformatted v1 ID","Pages","Layout matches","Test rows","Layer rows"],hole_rows)
art={"choices":choices,"pages":visuals,"holes":data,"marks":marks}
assert sum(len(r["residuals"]) for r in z["per_hole"])==77
assert (primary["review"]["bases"],primary["review"]["tests"],primary["review"]["materials"],primary["review"]["material_predictions"])==(66,127,42,56)
assert (reserve["matched"],reserve["expected"],reserve["identified"])==(56,75,9)
assert len(marks)==3
template=(DIR/"report-template.html").read_text(encoding="utf-8")   # holds figures from the report: git-ignored
for placeholder,value in dict(COMPARISON=comparison,COUNTRIES=countries,CASES=cases,HOLDOUT=holdout,
                              PAYLOAD=json.dumps(art,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")).items():
    template=template.replace("@@"+placeholder+"@@",value)
assert not re.search(r"@@[A-Z]+@@",template)
(DIR/"Kilic-Eye-layout.html").write_text(template,encoding="utf-8")
print("Generated",len(visuals),"source sheets and",len(choices),"hole selections")
