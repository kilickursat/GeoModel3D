"""R2 training inputs. Uses only synthetic documents and stratified v1 replay.
This module has no dependency on the evaluation fixtures, labels, or predictions.
"""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import random
import re

RUN="kilic-eye-v2-r2"
MATS="made_ground topsoil clay silt sand gravel rock peat_organic".split()
# Local headings followed by example lithology descriptions.
TERMS = {
 "en": "BOREHOLE RECORD|Hole ref.|Ground elevation|Depth drilled|Water depth|From|To|Soil / rock description|Fill with brick|Brown topsoil|Grey plastic clay|Fine silt|Medium sand|Sandy gravel|Weathered limestone|Peat",
 "tr": "SONDAJ LOGU|Sondaj No|Kuyu ağız kotu|Sondaj derinliği|Yeraltı su seviyesi|Başlangıç|Bitiş|Litoloji|Yapay dolgu|Bitkisel toprak|Katı gri kil|Kumlu silt|Orta sıkı kum|Kumlu çakıl|Ayrışmış kireçtaşı|Turba",
 "nl": "BOORSTAAT|Boring|Maaiveld|Einddiepte|Grondwaterstand|Van|Tot|Grondsoort|Ophoging|Teelaarde|Stevige klei|Grijze leem|Fijn zand|Fijn grind|Kalksteen|Donker veen",
 "de": "SCHICHTENVERZEICHNIS|Bohrung|Geländehöhe|Endteufe|Grundwasserstand|von|bis|Bodenart|Auffüllung|Mutterboden|Ton steif|Schluff sandig|Mittelsand|Feinkies|Kalkstein|Torf",
 "fr": "COUPE DE SONDAGE|Sondage|Altitude du terrain|Profondeur finale|Niveau d'eau|De|À|Nature du terrain|Remblai|Terre végétale|Argile grise|Limon sableux|Sable fin|Gravier fin|Calcaire altéré|Tourbe",
 "es": "REGISTRO DE SONDEO|Sondeo|Cota del terreno|Profundidad final|Nivel freático|Desde|Hasta|Descripción|Relleno|Tierra vegetal|Arcilla firme|Limo arenoso|Arena fina|Grava arenosa|Caliza fracturada|Turba",
 "pt": "PERFIL DE SONDAGEM|Furo|Cota do terreno|Profundidade final|Nível de água|De|Até|Descrição do solo|Aterro|Solo vegetal|Argila cinza|Silte arenoso|Areia fina|Cascalho|Rocha alterada|Turfa",
 "it": "STRATIGRAFIA|Sondaggio|Quota terreno|Profondità finale|Falda|Da|A|Litologia|Riporto|Terreno vegetale|Argilla grigia|Limo sabbioso|Sabbia fine|Ghiaia|Calcare|Torba",
 "pl": "KARTA OTWORU|Otwór|Rzędna terenu|Głębokość końcowa|Woda gruntowa|Od|Do|Opis gruntu|Nasyp|Gleba|Ił szary|Pył|Piasek drobny|Żwir|Wapień|Torf",
 "ru": "ЖУРНАЛ БУРЕНИЯ|Скважина|Отметка устья|Глубина скважины|Уровень грунтовых вод|От|До|Описание пород|Насыпной грунт|Почва|Серая глина|Алеврит|Песок мелкий|Гравий|Известняк|Торф",
 "zh": "工程钻孔柱状图|孔号|孔口标高|终孔深度|地下水埋深|起始深度|终止深度|岩性描述|素填土|表土|灰色黏土|粉土|中砂|砾石|风化石灰岩|泥炭",
 "ko": "시추 주상도|공번|지반고|시추 심도|지하수위|시작|끝|지층 설명|매립토|표토|회색 점토|실트|세립 모래|자갈|석회암|이탄",
 "ar": "سجل الجسات|رقم الجسة|منسوب الأرض|العمق النهائي|عمق المياه|من|إلى|وصف التربة|ردم|تربة سطحية|طين رمادي|غرين|رمل ناعم|حصى|حجر جيري|خث",
 "id": "LOG BOR|Nomor bor|Elevasi tanah|Kedalaman akhir|Muka air tanah|Dari|Sampai|Deskripsi tanah|Timbunan|Tanah atas|Lempung kaku|Lanau|Pasir halus|Kerikil|Batu kapur|Gambut",
}
assert all(len(row.split("|"))==8+len(MATS) for row in TERMS.values())


def make(lang,seed):
    rng=random.Random(seed)
    title,number,glabel,endlabel,wlabel,lo,hi,desc,*soils=TERMS[lang].split("|")
    # Rendering styles are randomized independently of lithology, layer count, and language.
    style=rng.choice(["table","table","range","depth","columns","rl" if lang=="en" else "range"])
    ft=lang=="en" and style!="rl" and rng.random()<.46
    unit="ft" if ft else "m"
    decimal="," if lang in {"de","fr","es","it","pt","nl","pl","tr","ru","id"} and rng.random()<.5 else "."
    fmt=lambda n:f"{n:.2f}".replace(".",decimal)
    gap=" "*rng.randint(4,16)
    lines=["--- page 1 ---"]
    holes=[]
    count=2 if seed%9==0 else 1
    for i in range(count):
        bid=rng.choice(["BA","BH","G","K","ST","ZK","B","S","PZ","SP","TR","C"])+rng.choice(["-","/"," "])+str(rng.randrange(11,990))+("AB"[i] if count>1 else "")
        ground=round(rng.uniform(-1,423),2) if style=="rl" or rng.random()<.85 else None
        length=rng.randrange(2,6 if count>1 else 14)
        raw,top=[],0.
        for j in range(length):
            mat=rng.choice([0,1,2,4] if j==0 else [2,3,4,5,2,3,4,5,6,7])
            text=soils[mat]
            if rng.random()<.22:
                text=text.upper()
            base=round(top+(3 if ft else 1)*rng.uniform(.12,4.75),2)
            raw.append((top,base,text,MATS[mat]))
            top=base
        end=top if rng.random()<.92 else None
        water=round(rng.uniform(.03,.9*top),2) if rng.random()<.68 else None
        ground_fields=[k+": "+fmt(v)+" "+unit for k,v in [(glabel,ground),(endlabel,end),(wlabel,water)] if v is not None]
        rng.shuffle(ground_fields)
        heading=title+gap+number+rng.choice([": "," "," # "])+bid
        pos=crs=None
        if rng.random()<.68:
            e,n=rng.randint(210000,734999),rng.randint(1200000,8199999)
            pos=rng.choice([f"E {e} N {n}",f"X: {e} Y: {n}",f"{e} E  {n} N",f"Easting {e} Northing {n}"])
            crs=rng.choice([None,None,"UTM Zone 32N","UTM Zone 36N"])
        lines.append(heading)
        if pos:
            loc=pos+((gap+crs) if crs else "")
            if rng.random()<.35:
                lines[-1]+=gap+loc
            else:
                lines.append(loc)
        lines.extend([gap.join(ground_fields)] if rng.random()<.5 else ground_fields)
        colhead=("BASE R.L." if style=="rl" else hi if style=="depth" else lo+gap+hi)+f" ({unit})"+gap+desc
        if style=="columns":
            colhead+=" "*16+"SPT ("+unit+")   N"
        lines.append(colhead)
        layers,tests,testlines=[],[],[]
        # A damaged row does not remove subsequent valid depths.
        damage=rng.randrange(1,length-1) if length>=4 and rng.random()<.24 else -1
        for j,(a,b,text,material) in enumerate(raw):
            if count==1 and length>=6 and j==length//2 and seed%4==0:
                lines.extend(["","--- page 2 ---",heading,colhead])
            lower=round(ground-b,2) if style=="rl" else None
            left=None if style in ("depth","rl") else a
            right=None if style=="rl" else b
            if damage==j:
                lower=left=right=None
            prefix=("—"+gap+"—" if damage==j else fmt(lower) if style=="rl" else fmt(b) if style=="depth"
                    else fmt(a)+(rng.choice([" - "," – "," ~ "]) if style=="range" else gap)+fmt(b))
            lines.append(prefix+gap+text)
            layers.append(dict(top_depth=left,base_depth=right,base_level=lower,description=text,material=material))
            if j!=damage and rng.random()<.48:
                z=round((a+b)/2,2)
                refusal=rng.random()<.18
                n=rng.choice([30,50,50,50,60]) if refusal else rng.randrange(0,53)
                raw_n=(f"{n}/{rng.randrange(1,10)} in" if ft else rng.choice([f"{n}/{rng.randrange(5,27)} cm",f"{n}/{rng.randrange(45,230)} mm"])) if refusal else str(n)
                tests.append(dict(depth=z,n=n,refusal=refusal))
                if style=="columns":
                    lines[-1]=lines[-1].ljust(68)+"  "+fmt(z)+"  N="+raw_n
                else:
                    testlines.append(fmt(z)+gap+rng.choice(["","N="])+raw_n)
        if testlines:
            lines.extend([f"SPT ({unit})"+gap+"N",*testlines])
        if seed%5==0:
            lines.extend(["","LL (%)    PL (%)     PI       SAMPLE ID",f"39        21         18       {bid}/U3"])
        holes.append(dict(borehole_id=bid,depth_unit=unit,position_as_printed=pos,coordinate_system_as_printed=crs,
                          ground_level=ground,final_depth=end,groundwater_depth=water,layers=layers,spt=tests))
        lines.append("")
    return dict(seed=seed,input="\n".join(lines).strip(),target=json.dumps({"boreholes":holes},ensure_ascii=False,separators=(",",":")),
                facts=dict(family=lang,style=style,scan=False,novel=True))

def novel():
    return [make(lang,17300000+1000*i+j) for i,lang in enumerate(TERMS) for j in range(32)]


def replay(rows,n=704):
    groups=defaultdict(list)
    for row in rows:
        if "error" in row:
            continue
        f=row["facts"]
        groups[(f["family"],bool(f.get("scan")),row["input"].count("--- page")>=2)].append(row)
    total=sum(map(len,groups.values()))
    if total<n:
        raise ValueError("Insufficient replay rows")
    size={key:len(g)*n/total for key,g in groups.items()}
    quota={k:int(x) for k,x in size.items()}
    for k in sorted(size,key=lambda k:size[k]-quota[k],reverse=True)[:n-sum(quota.values())]:
        quota[k]+=1
    rng=random.Random(7831)
    return [r for k,g in sorted(groups.items()) for r in rng.sample(g,quota[k])]


def build():
    prior=[json.loads(line) for p in sorted(Path("/vol/train/v1").glob("*.jsonl")) for line in p.read_text().splitlines() if line]
    rows=replay(prior)
    for r in rows:
        target=json.loads(r["target"])
        for h in target["boreholes"]:
            crs=h.get("coordinate_system_as_printed")
            if crs and re.sub(r"\s+","",crs) not in re.sub(r"\s+","",r["input"]):
                h["coordinate_system_as_printed"]=None
        r["target"]=json.dumps(target,ensure_ascii=False,separators=(",",":"))
    return rows+novel()


def describe(rows):
    holes=[h for r in rows for h in json.loads(r["target"])["boreholes"]]
    def missing(l):
        return all(l[p] is None for p in ("top_depth","base_depth","base_level"))
    return dict(examples=len(rows),scans=sum(bool(r["facts"].get("scan")) for r in rows),
                new=sum(bool(r["facts"].get("novel")) for r in rows),multi_page=sum("--- page 2 ---" in r["input"] for r in rows),
                families=Counter(r["facts"]["family"] for r in rows),
                recovery=sum(missing(l) and not missing(m) for h in holes for l,m in zip(h["layers"],h["layers"][1:])),
                hashes=[hashlib.sha256("".join(r["input"].casefold().split()).encode()).hexdigest() for r in rows])
