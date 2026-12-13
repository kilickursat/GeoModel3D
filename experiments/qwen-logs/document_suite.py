"""Create out-of-training fixtures without retaining reports. Use the existing Modal volume."""
from pathlib import Path
import hashlib
import json
import subprocess

TMR="1441e36a8cf28603310923e5f1d5d2b4a126d22fe5259755d1d91239b95ce3a5"
USGS="5cf3ab96af0d07c3bc452ce7ab701bd2d640c23387949f86f2ad7402a17a0b45"
URL="https://pubs.usgs.gov/of/1990/0090/report.pdf"
# DOV generates a new report on request. Check the actual model input against
# the archived v1 page, even when the container bytes have changed.
DOV_TEXT="6b6b1968eeb256d6c6c015739aabcbca7e1b85f980cde0777415ea589a43a1c2"
KEYS=Path(__file__).resolve().parents[2]/".cache"/"docling-qwen"/"keys.json"


def historic_cases():
    root=Path(__file__).resolve().parents[2]
    # Locally available draft labels. Group by PDF pages, so two logs on one
    # page are evaluated in one call and never counted as independent readings.
    cases={}
    for report,lang in [("us-usgs-ofr90-90","en"),("be-dov-1969-010172","nl")]:
        raw=subprocess.check_output(["git","show",f"f4c891c:bench/annotations/{report}.json"],cwd=root)
        ref=json.loads(raw)
        for b in ref["boreholes"]:
            pages=[x["page"] for x in b["pages"]]
            name=report+"-"+"-".join(map(str,pages))
            row=cases.setdefault(name,dict(id=name,lang=lang,layout=report,pages=pages,gold=[],split="field",
                sha256=ref["documents"][0]["sha256"],file=ref["documents"][0]["file"]))
            water=(b.get("groundwater") or {}).get("readings") or []
            p=b.get("position") or {}
            row["gold"].append([b["id"],b.get("depth_unit","m"),(b.get("ground_elevation") or {}).get("value"),
                (b.get("final_depth") or {}).get("value"),water[0]["depth"] if water else None,
                [p["x"],p["y"]] if p else None,[l["base"] for l in b["layers"]],[l["principal"] for l in b["layers"]],
                [[s["depth"],s.get("n"),bool(s.get("refusal"))] for s in b.get("spt",[])]])
    # TMR 2016, pages 29–30. Boundaries are surface RL minus printed reduced levels; N<1 uses the
    # legacy integer convention 0 for scoring only. Its key stays out of git, in the same local file
    # app.eval_cases() reads, so nothing derived from the report is committed.
    if KEYS.exists():
        k=json.loads(KEYS.read_text(encoding="utf-8"))["tmr-bh-cc-01"]
        p=k["position"]
        cases["tmr:BH-CC-01"]=dict(id="tmr:BH-CC-01",lang="en",layout="tmr",pages=[29,30],sha256=TMR,split="field",
            file="Geotechnical-Borehole-Logging.pdf",gold=[[k["id"],k["unit"],k["ground"],k["final"],k["water"],
                 [p["x"],p["y"]],[l[1] for l in k["layers"]],[l[2] for l in k["layers"]],[list(s) for s in k["spt"]]]])
    return list(cases.values())


def tmr_key():
    case=next((c for c in historic_cases() if c["layout"]=="tmr"),None)
    if case is None:
        raise FileNotFoundError(f"The TMR BH-CC-01 key is not in {KEYS} (git-ignored; see app.eval_cases)")
    bid,unit,ground,end,water,xy,bases,materials,tests=case["gold"][0]
    return dict(id=case["id"],report="tmr",file=case["file"],pages=case["pages"],group="seen",
                key=dict(id=bid,unit=unit,ground=ground,final=end,water=water,
                         position=dict(kind="projected",x=xy[0],y=xy[1]),
                         layers=[list(r) for r in zip([0]+bases,bases,materials)],spt=tests))


def synthetic_pdfs(items):
    import common, html, pypdfium2 as pdfium, numpy as np
    from playwright.sync_api import sync_playwright
    ocr=common.PPOCRv6()
    results=[]
    with sync_playwright() as engine:
        browser=engine.chromium.launch()
        page=browser.new_page()
        for c in items:
            body=html.escape(c["document"].split("\n",1)[1])
            page.set_content('<meta charset="utf-8"><style>@page{size:A4;margin:16mm}pre{font:11pt/2 "Liberation Mono","Noto Sans CJK SC",monospace}</style><pre>'+body+'</pre>')
            with pdfium.PdfDocument(page.pdf(format="A4",prefer_css_page_size=True)) as pdf:
                assert len(pdf)==1
                p=pdf[0]
                scale=common.READ_DPI/72
                im=np.ascontiguousarray(np.asarray(p.render(scale=scale).to_pil().convert("RGB")))
                for mode,lines in (("pdf",common.text_layer_lines(p,scale)),("ocr",ocr.read(im))):
                    layout=common.layout_text(lines,p.get_width()*scale)
                    results.append(dict(id=mode+"-"+c["id"],source=c["id"],split=mode,document="--- page 1 ---\n"+layout))
        browser.close()
    return results


def field_inputs(items,usgs):
    import common, pypdfium2 as pdfium
    results=[]
    for item in items:
        raw=usgs if item["layout"].startswith("us-") else (Path("/vol/pdfs-eval")/item["layout"]/item["file"]).read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        dov=item["layout"]=="be-dov-1969-010172"
        if digest!=item["sha256"] and not dov:
            raise ValueError(f"PDF digest changed for {item['id']}")
        pages=[]
        with pdfium.PdfDocument(raw) as pdf:
            for n in item["pages"]:
                p=pdf[n-1]
                scale=min(common.READ_DPI/72,(common.MAX_READ_PIXELS/(p.get_width()*p.get_height()))**.5)
                lines=common.text_layer_lines(p,scale)
                pages.append(f"--- page {n} ---\n"+common.layout_text(lines,p.get_width()*scale))
        text="\n\n".join(pages)
        if dov and hashlib.sha256(text.encode()).hexdigest()!=DOV_TEXT:
            raise ValueError("DOV reader input differs from the archived v1 text")
        results.append(dict(id=item["id"],document=text,pdf_sha256=digest,verification="text" if dov else "file"))
    return results
