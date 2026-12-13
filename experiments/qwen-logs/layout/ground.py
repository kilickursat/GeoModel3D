"""Pure review logic for comparing a fixed model with page evidence.
Do not write to GeoModel3D. No annotation access. Every suggestion needs review.
"""
import re
import math
import unicodedata


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC",text or "").casefold().split())


def binding(source,answer):
    """Only compare a single candidate from a single isolated panel.
    A generated prefix is logged as a conflict, never silently normalized in raw scores.
    """
    if len(answer)!=1:
        return "none"
    h=answer[0]
    if h.get("depth_unit")!=source["unit"]:
        return "none"
    if h["borehole_id"]==source["id"]:
        return "exact"
    k=source["id"]
    if k.isascii() and k.isdigit() and h["borehole_id"] in ("B-"+k,"BH-"+k):
        return "prefix conflict"
    return "none"


def model_depth(layer,h):
    if layer.get("base_depth") is not None:
        return layer["base_depth"]
    if layer.get("base_level") is not None and h.get("ground_level") is not None:
        return round(h["ground_level"]-layer["base_level"],6)


def has_box(item):
    b=item.get("box",[])
    return (isinstance(item.get("page"),int) and item["page"]>0 and len(b)==4 and
            all(math.isfinite(x) and x>=0 for x in b) and b[0]<b[2] and b[1]<b[3])



# This independent, conservative rule is only a suggestion. It requires
# a main material noun. A modifier such as "sandy" is insufficient.
NOUN={
    "sand":"sand","zand":"sand","silt":"silt","leem":"silt","clay":"clay","klei":"clay",
    "gravel":"gravel","grind":"gravel","peat":"peat_organic","veen":"peat_organic",
    "sandstone":"rock","mudstone":"rock","granite":"rock","metagreywacke":"rock",
    "limestone":"rock","bedrock":"rock","rock":"rock","topsoil":"topsoil",
    "fill":"made_ground","backfill":"made_ground","made ground":"made_ground",
    "no recovery":"no_recovery"
}

def explicit_material(notes):
    # Give the reviewer the exact noun and box. Withhold mixtures and
    # cross-references instead of propagating a prior layer or guessing.
    if not notes:
        return None
    text=normalized(" ".join(n["text"] for n in notes))
    if re.search(r"^(?:idem|ditto|same|see|as above|interbedded|alternating|layered)\b",text):
        return None
    if re.search(r"[|^_{}]|[a-z]\d[a-z]",text[:32]):
        return None
    head=re.split(r"\s+(?:with|met|containing|trace|traces)\b|[.;\[\]]",text,maxsplit=1)[0]
    words=list(re.finditer(r"\b(?:made ground|no recovery|[a-z]+)\b",head))
    names=[m for m in words if m.group() in NOUN]
    if len(names)!=1:
        return None
    word=names[0].group()
    src=next((n for n in notes if re.search(r"\b"+word+r"\b",normalized(n["text"]))),None)
    if not src or not has_box(src):
        return None
    return dict(noun=word,material=NOUN[word],box=src["box"],page=src["page"])

def propose(h,answers):
    """Retain source geometry. Only attach model classification when a unique,
    verbatim interval in the panel matches its model row. Do not fill missing fields.
    """
    why=binding(h,answers)
    flags=[]
    if not h["id"] or not h.get("review") or not h["layers"] or not h["evidence"]:
        raise ValueError("Missing source evidence")
    if not all(has_box(r) and r["page"] in h["pages"] for r in h["layers"]+h["spt"]):
        raise ValueError("Unlocated measure")
    if h["layers"][-1]["base"]!=h["final"]:
        raise ValueError("Incomplete panel")
    if why!="exact":
        flags.append(why)
    if why=="exact":
        m=answers[0]
        if m.get("final_depth")!=h["final"]:
            flags.append("end depth conflict")
        if m.get("groundwater_depth")!=(h.get("water") or {}).get("depth"):
            flags.append("water conflict")
    else:
        m={}
    if len(m.get("layers",[]))>=60:
        flags.append("model layer limit")
    layers=[]
    prev=0
    for row in h["layers"]:
        base=row["base"]
        if not math.isfinite(base) or base<=prev:
            raise ValueError("Nonincreasing depths")
        desc=" ".join(n["text"] for n in row["notes"])
        matches=[]
        for candidate in m.get("layers",[]):
            d=model_depth(candidate,m)
            # A level is checked against both the original level and the surface.
            if row.get("level") is not None:
                same=(candidate.get("base_level")==row["level"] and candidate.get("base_depth") is None and
                      m.get("ground_level")==h["ground"]["value"] and d==base)
            else:
                digits=1 if h["unit"]=="ft" else 2
                same=(candidate.get("base_depth")==round(base,digits) and candidate.get("base_level") is None and
                      candidate.get("top_depth")==round(prev,digits))
            if same and desc and normalized(desc)==normalized(candidate.get("description")):
                matches.append(candidate)
        material=matches[0]["material"] if len(matches)==1 else None
        term=explicit_material(row["notes"])
        layers.append({**row,"copy_check":material,"term":term,
                       "material_proposal":term["material"] if term else None})
        prev=base
    return {**h,"layers":layers,"model_binding":why,"flags":flags,"review":True}
