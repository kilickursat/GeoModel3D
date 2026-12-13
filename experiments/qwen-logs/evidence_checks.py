"""Read-only evidence checks for Kilic-Eye drafts. No benchmark labels are used.

Depth suggestions are separate from the answer. They never repair predictions,
affect release metrics, or modify application tables.
"""
import re
from decimal import Decimal

DEC = r"\d+(?:[.,]\d+)?"
PAIR = re.compile(rf"^\s*({DEC})(?:\s*[-–—~～]\s*|\s+)({DEC})\s+(?:(m|ft)\s+)?([^\W\d_].*)$",re.U|re.I)
DATUM = re.compile(rf"(?<![\d.,−-])({DEC})\s*(?P<unit>m|ft)?\s*\(\s*([-−+]?{DEC})\s*(m|ft)\s*(TAW|AHD|AOD|OD|NAP|ASL|SL|MSL|PD)\s*\)",re.I)


def dec(s):
    return Decimal(str(s).replace(",",".").replace("−","-"))


def interval_proposal(hole,text):
    """Require a long unlocated suffix, a unique full printed table and >=3 anchors."""
    layers=hole["layers"]
    first=next((i for i,l in enumerate(layers) if l["base_depth"] is None),len(layers))
    if first<3 or len(layers)-first<3 or hole["final_depth"] is None:
        return None
    if any(l["base_level"] is not None or l["base_depth"] is not None for l in layers[first:]):
        return None
    if any(l["top_depth"] is not None for l in layers[first+1:]):
        return None
    if layers[first]["top_depth"] not in (None,layers[first-1]["base_depth"]):
        return None
    if any(l["top_depth"] is None or l["base_level"] is not None for l in layers[:first]):
        return None
    anchors=[(dec(l["top_depth"]),dec(l["base_depth"])) for l in layers[:first]]
    end=dec(hole["final_depth"])
    candidates=[]
    block=[]
    lines=text.splitlines()
    for lineno,s in enumerate(lines+[""],1):
        m=PAIR.fullmatch(s)
        if m and m[3] and m[3].casefold()!=hole["depth_unit"]:
            return None
        row=(dec(m[1]),dec(m[2]),lineno) if m else None
        if row is None or (block and row[0]!=block[-1][1]) or row[0]>=row[1]:
            if (len(block)>first and block[0][0]==0 and block[-1][1]==end and
                [(a,b) for a,b,_ in block[:first]]==anchors):
                candidates.append(block)
            block=[]
        if row and row[0]<row[1] and (block or row[0]==0):
            block.append(row)
    if len(candidates)!=1:
        return None
    rows=candidates[0]
    # Require the depth unit near the column headings. Never use the log's terminal
    # depth alone to guess which of two adjacent tables describes the strata.
    heading="\n".join(lines[max(0,rows[0][2]-4):rows[0][2]-1])
    units=set(s.casefold() for s in re.findall(r"\b(m|ft)\b",heading,re.I))
    if units!={hole["depth_unit"]}:
        return None
    return dict(anchor_count=first,printed_intervals=len(rows),
                additional=[dict(top=float(a),base=float(b),source_line=n) for a,b,n in rows[first:]])


def check_water(hole,text):
    """Flag a depth that equals a bracketed datum elevation. Show both printed numbers."""
    water=hole["groundwater_depth"]
    ground=hole["ground_level"]
    if water is None or ground is None:
        return []
    conflicts=[]
    for line,s in enumerate(text.splitlines(),1):
        for m in DATUM.finditer(s):
            depth,elevation=dec(m[1]),dec(m[3])
            if m["unit"] and m["unit"].lower()!=hole["depth_unit"]:
                continue
            if m[4].lower()!=hole["depth_unit"] or elevation!=dec(water) or depth==elevation:
                continue
            if abs(dec(ground)-depth-elevation)>Decimal("0.011"):
                continue
            conflicts.append(dict(source_line=line,depth=float(depth),elevation=float(elevation),datum=m[5]))
    return conflicts


def inspect_answer(answer,text):
    if len(answer.get("boreholes",[]))!=1:
        return {}
    h=answer["boreholes"][0]
    result={}
    if proposed:=interval_proposal(h,text):
        result["interval_proposal"]=proposed
    if conflicts:=check_water(h,text):
        result["check_water"]=conflicts
    return result
