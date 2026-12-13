"""Corrective text examples for Kilic-Eye. No real documents or benchmark answers enter training."""
import json
import random
import re
from pathlib import Path

RUN = "kilic-eye-v2-r1"
LABELS = {
    "en": ("BOREHOLE LOG", "Borehole No.", "Ground elevation", "Final depth", "Water depth", "Description", "SPT depth"),
    "ja": ("ボーリング柱状図", "ボーリング名", "孔口標高", "総掘進長", "孔内水位", "土質区分     記事", "標準貫入試験 深度"),
    "tr": ("SONDAJ LOGU", "Sondaj No", "Kuyu Ağız Kotu", "Sondaj Derinliği", "Yeraltı Su Seviyesi", "Zemin Tanımı", "SPT Derinlik"),
    "nl": ("BOORBESCHRIJVING", "Boring nr.", "Maaiveld", "Einddiepte", "Grondwaterstand", "Beschrijving", "SPT diepte"),
}
MATERIALS = ("made_ground", "topsoil", "clay", "silt", "sand", "gravel", "peat_organic", "rock")
TERMS = {
    "en": ("Fill|FILL|Made ground", "Topsoil", "Clay|Stiff CLAY|Soft clay|Sandy clay", "Silt|Clayey silt", "Sand|Silty sand|Dense sand|Fine sand", "Gravel|Sandy gravel", "Peat", "Sandstone|Granite|Mudstone"),
    "ja": ("盛土|埋土", "表土", "粘土|粘性土|砂混じり粘土", "シルト|砂質シルト", "砂|細砂|シルト質砂", "砂礫|礫", "腐植土|泥炭", "砂岩|花崗岩|泥岩"),
    "tr": ("Dolgu|Moloz dolgu", "Bitkisel toprak", "kil|katı kil|kumlu kil|yumuşak kil|siltli kil", "silt|kumlu silt", "kum|sıkı kum|çakıllı kum|killi kum", "çakıl|kumlu çakıl", "turba", "kumtaşı|marn|kireçtaşı"),
    "nl": ("ophoging", "teelaarde|bouwvoor", "klei|zandige klei", "leem|silt", "zand|fijn zand|kleiig zand", "grind", "veen", "kalksteen"),
}
COLOURS = {"en": ["grey", "dark brown", "ochre", "red", "light tan", "blue-grey"],
           "ja": ["灰色", "暗褐色", "緑灰色", "褐色", "赤褐色", "灰白色"],
           "tr": ["Kahverengi", "Koyu gri", "Yeşil", "Açık kahverengi", "Gri"],
           "nl": ["grijze", "bruine", "lichtgele", "zwarte", "groene"]}


def description(r, lang, mat):
    name = r.choice(TERMS[lang][MATERIALS.index(mat)].split("|"))
    if r.random() < .28 and lang in ("en", "tr"):
        name = name.replace("i", "İ").upper() if lang == "tr" else name.upper()
    if r.random() < .46:
        return name
    c = r.choice(COLOURS[lang])
    if lang == "ja":
        return name + " " + c
    if lang == "tr":
        return c + r.choice([", ", " "]) + name
    if lang == "nl":
        return c + " " + name
    return r.choice([c.title()+" "+name, name+", "+c, name+" - "+c])


def sample(seed):
    import synth
    r = random.Random(seed)
    lang = r.choices(list(LABELS), [40, 20, 27, 13])[0]
    title, id_label, ground_label, end_label, water_label, desc, test = LABELS[lang]
    holes, lines = [], ["--- page 1 ---"]
    count = 2 if r.random() < .19 else 1
    prefix = r.choice(["BH", "B", "SK", "K", "SB", "TP", "AB", "P"])
    for i in range(count):
        bid = f"{prefix}-{r.randint(10,899)}{chr(65+i) if count>1 else ''}"
        ft = lang == "en" and r.random() < .28
        rl = lang == "en" and not ft and r.random() < .24
        unit = "ft" if ft else "m"
        pos, crs = None, None
        if r.random() < .56:
            pos, crs, _ = synth.position(r, lang)
            if lang == "nl":
                crs = r.choice(["Lambert 72", "Lambert 2008"]) if pos else None
        ground = round(r.uniform(20, 750), 2) if rl or r.random() < .74 else None
        n = r.randint(2, 4 if count>1 else 7)
        layers, spt, top = [], [], 0.0
        gap = " " * r.randint(3, 14)
        for j in range(n):
            mat = r.choice(list(MATERIALS[:2]) if not j and r.random()<.5 else list(MATERIALS[2:6])+[r.choice(MATERIALS[2:])])
            thick = r.uniform(.04,.19) if r.random()<.15 else r.uniform(.32,5)
            base = round(top+thick*(3 if ft else 1),2)
            text = description(r, lang, mat)
            layers.append(dict(top_depth=None if rl else top,base_depth=None if rl else base,
                               base_level=round(ground-base,2) if rl else None,description=text,material=mat))
            top = base
        end = top if r.random()<.9 else None
        water = round(r.uniform(.1,top*.92),2) if r.random()<.46 else None
        lines.append(title + gap + id_label + ": " + bid)
        if pos:
            lines.append(pos + (gap+crs if crs else ""))
        fields = ((ground_label if not rl else "SURFACE RL",ground),(end_label,end),(water_label,water))
        lines.append(gap.join(f"{key}: {v:.2f} {unit}" for key,v in fields if v is not None))
        header = ("BASE R.L. (m)" if rl else f"From ({unit})  To ({unit})") + gap + desc
        lines.append(header)
        sep = r.choice([gap," - "," – ","～" if lang=="ja" else gap])
        for j,l in enumerate(layers):
            if count==1 and j==n//2 and n>=4 and r.random()<.13:
                lines.extend(["", "--- page 2 ---", title + gap + id_label + ": " + bid, header])
            interval = f"{l['base_level']:.2f}" if rl else f"{l['top_depth']:.2f}{sep}{l['base_depth']:.2f}"
            lines.append(interval + gap + l["description"].replace(" ",gap) if lang=="ja" else interval + gap + l["description"])
        if r.random()<.7:
            lines.append(test+f" ({unit})"+gap+("Ｎ値" if lang=="ja" else "N"))
            d = 5.0 if ft else r.choice([1.,1.15,1.5])
            while d < top and len(spt)<6:
                refusal = r.random() < .16
                value = 50 if refusal else (0 if r.random()<.12 else r.randint(1,49))
                raw = f"50/{r.randint(4,24)} cm REFUSAL" if refusal else str(value)
                spt.append(dict(depth=d,n=value,refusal=refusal))
                lines.append(f"{d:.2f}{gap}{raw}")
                d = round(d+(5. if ft else r.choice([1.,1.5,2.])),2)
        holes.append(dict(borehole_id=bid,depth_unit=unit,position_as_printed=pos,coordinate_system_as_printed=crs,
                          ground_level=ground,final_depth=end,groundwater_depth=water,layers=layers,spt=spt))
        lines.append("")
    if seed % 13==0:
        heads = ["LABORATORY INDEX TESTS\nHole   Depth   Plasticity index   Moisture",
                 "PROPOSED BOREHOLE LOCATIONS / target depths only\nID   Easting   Northing  Planned depth",
                 "NUMUNE DENEY SONUÇLARI\nSondaj No   Derinlik   Wn   PI", "試験結果一覧\n孔番  試料深度  液性限界  塑性限界"]
        lines=["--- page 1 ---", r.choice(heads)] + [f"BH-{r.randrange(100)}    {r.uniform(1,19):.2f}   {r.randrange(90)}   {r.randrange(45)}" for _ in range(4)]
        holes=[]
    document="\n".join(lines).strip()
    for h in holes:
        assert all(" ".join(l["description"].split()) in " ".join(document.split()) for l in h["layers"])
        assert not h["coordinate_system_as_printed"] or h["coordinate_system_as_printed"] in document
    return {"seed":seed,"facts":{"family":lang if holes else "negative","holes":len(holes)},
            "input":document,"target":json.dumps({"boreholes":holes},ensure_ascii=False,separators=(",",":"))}


def build():
    """Mix short corrective examples and longer v1 samples with evidence in the text layer."""
    rows=[sample(i) for i in range(8420000,8421152)]
    replay=[]
    for file in sorted(Path("/vol/train/v1").glob("*.jsonl")):
        for line in file.read_text().splitlines():
            row=json.loads(line)
            if "error" in row or row["facts"].get("scan"):
                continue
            target=json.loads(row["target"])
            doc=re.sub(r"\s+","",row["input"])
            if any(re.sub(r"\s+","",h.get("borehole_id") or "") not in doc for h in target["boreholes"]):
                continue
            for h in target["boreholes"]:
                if re.sub(r"\s+","",h.get("coordinate_system_as_printed") or "") not in doc:
                    h["coordinate_system_as_printed"]=None
            row["target"]=json.dumps(target,ensure_ascii=False,separators=(",",":"))
            replay.append(row)
    rows+=random.Random(438).sample(replay,512)
    return rows
