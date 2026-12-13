"""Read-only corpus statistics on existing Modal training data. No source pages leave the volume."""
import json
from pathlib import Path
import modal

HERE=Path(__file__).resolve().parent
OUT=HERE.parent.parent/".cache"/"kilic-v2"
APP=modal.App("kilic-eye-diagnosis")
VOL=modal.Volume.from_name("geomodel3d-docling")
image=modal.Image.debian_slim(python_version="3.12")


@APP.function(image=image,volumes={"/vol":VOL},timeout=600)
def distribution():
    import statistics as st
    import collections as co
    def load(run):
        return [r for p in sorted(Path("/vol/train",run).glob("*.jsonl"))
                for s in p.read_text().splitlines() if s and "error" not in (r:=json.loads(s))]
    def profile(rows):
        holes=[h for r in rows for h in json.loads(r["target"])["boreholes"]]
        layers=[l for h in holes for l in h['layers']]
        return dict(rows=len(rows),holes=len(holes),layer_count=len(layers),
                    ja=sum(r["facts"]["family"].startswith("ja") for r in rows),
                    scanned=sum(bool(r["facts"].get("scan")) for r in rows),
                    pages2=sum(r["input"].count("--- page")>1 for r in rows),
                    null_base=sum(l["base_depth"] is None and l["base_level"] is None for l in layers),
                    empty=sum(all(l[k] is None for k in ("top_depth","base_depth","base_level")) for l in layers),
                    missing_position=sum(h["position_as_printed"] is None for h in holes),
                    median_characters=st.median(len(r["input"]) for r in rows),
                    median_desc=st.median(len(l["description"]) for l in layers),
                    max_layers=max(len(h["layers"]) for h in holes),
                    language_mix=co.Counter(r["facts"]["family"].split("+")[0].split(":")[0] for r in rows))
    v1=load("v1")
    v2=load("kilic-eye-v2-r1")
    subsets={"v1":v1,"r1":v2,"correction":v2[:1152],"replay":v2[1152:]}
    meta={}
    for k,rows in subsets.items():
        meta[k]=profile(rows)
        meta[k+"_ja"]=profile([r for r in rows if r["facts"]["family"].startswith("ja")])
    return {"stats":meta}


@APP.local_entrypoint()
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    data=distribution.remote()
    (OUT/"distribution.json").write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    print(data["stats"]["v1"])
