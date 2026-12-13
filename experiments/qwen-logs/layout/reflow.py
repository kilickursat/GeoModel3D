"""Create a separate, source-derived reading for each complete hole.
No annotation, model response or hole-specific rule is read by this module.
"""
import hashlib
import json
import re
from pathlib import Path

HERE=Path(__file__).resolve().parent
DIR=HERE.parents[2]/".cache"/"kilic-layout"
RAW=DIR/"raw"

def read(path):
    return json.loads(path.read_bytes())

def write(path,x):
    path.write_text(json.dumps(x,ensure_ascii=False,indent=1),encoding="utf-8")

def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def coordinate_rows(pages):
    """Keep only unambiguous measured coordinates on a single-hole metric form."""
    rows=pages[0]["lines"]
    result=[]
    for r in rows:
        s=r["text"].strip()
        if re.fullmatch(r"COORDINATES\s+[\d.]+\s*E;\s*[\d.]+\s*N",s,re.I) or re.fullmatch(r"GRID DATUM\s+MGA Zone\s+\d+",s,re.I):
            result.append(s)
        if re.fullmatch(r"[XY]\s*\(mLambert\):",s,re.I):
            nums=[m.group() for v in rows if 0<v["x0"]-r["x1"]<100 and abs(v["cy"]-r["cy"])<4 and
                  (m:=re.match(r"-?\d+(?:\.\d+)?(?=\s|$)",v["text"]))]
            if len(nums)==1:
                result.append(f"{s} {nums[0]}")
    if len(result)==2 and result[0].startswith("X") and result[1].startswith("Y"):
        return ["   ".join(result)]
    return result if len(result)<=2 else []

def document(h,pages):
    unit=h["unit"]
    lines=["--- page 1 ---","BOREHOLE LOG",f"Borehole No. {h['id']}"]
    if h.get("ground"):
        lines.append(f"Ground elevation: {h['ground']['value']} {unit}")
    if unit=="m":
        lines.extend(coordinate_rows(pages))
    lines.append(f"Final depth: {h['final']} {unit}")
    if h.get("water"):
        lines.append(f"Groundwater depth: {h['water']['depth']} {unit}")
    rl=h["method"]=="scale"
    if unit=="ft":
        lines.append("Depths measured from graphic log, approximate (ft)")
    lines.append("Base R.L. (m)    Material description" if rl else f"From ({unit})    To ({unit})    Description")
    top=0
    for l in h["layers"]:
        desc=" ".join(" ".join(n["text"].split()) for n in l["notes"])
        if not desc:
            desc="—"
        if rl:
            lines.append(f"{l['level']:.2f}    {desc}")
        else:
            end=l["base"]
            # Round only for display to the model. Preserve the original graphic measurements.
            places=1 if unit=="ft" else 2
            lines.append(f"{top:.{places}f}    {end:.{places}f}    {desc}")
            top=end
    if h["spt"]:
        lines.append(f"SPT depth ({unit})    Blow count")
        for test in h["spt"]:
            lines.append(f"{test['depth']:.1f}    {test['literal']}")
    return "\n".join(lines)

def prepare():
    result=[]
    for key in ("us","au","be"):
        item=read(RAW/(key+"-evidence.json"))
        for h in item["holes"]:
            pages=[read(RAW/f"{key}-{n}.json") for n in h["pages"]]
            if any(p["sha"]!=item["sha"] for p in pages):
                raise ValueError("Mismatched evidence pages")
            text=document(h,pages)
            result.append(dict(id=f"case-{len(result)+1:02d}",source=key,pages=h["pages"],
                               document=text,input_sha256=sha(text)))
    write(RAW/"reflow.json",result)
    print("Independent model inputs",len(result),[len(r["document"]) for r in result])

if __name__=="__main__":
    prepare()
