"""Kilic-Eye playground (Hugging Face Space, free CPU): drop a PDF of borehole logs and see what Kilic-Eye 0.8B reads.

A showcase: real use is GeoModel3D in the browser (https://kilickursat.github.io/GeoModel3D/), where documents never
leave the device. Each page is read through its own text, or PP-OCRv6 for a scan; a page that shows no sign of a
borehole log is skipped. Kilic-Eye writes the boreholes as JSON, its decoding constrained to the schema, and the JSON
is shown as it is written. Every record is then validated: values not printed on the page, depths that do not
increase, a position that cannot be placed are flagged. Ready-made examples (synthetic logs, read by the same code on
a GPU) open at once.
"""
import json
import os
import pathlib
import re
import tempfile
import threading
import time

import gradio as gr
import numpy as np
import pypdfium2 as pdfium
import torch
import xgrammar as xgr
from huggingface_hub import hf_hub_download
from transformers import AutoModelForImageTextToText, AutoProcessor, TextIteratorStreamer

import common

REPO = os.environ.get("KILIC_EYE_REPO", "TUSTResearcher/Kilic-Eye-0.8B")
MAX_PAGES = int(os.environ.get("MAX_PAGES", "1"))   # free CPU (2 vCPU): ~4 tokens/s, 2–6 min per log page (measured)
MAX_NEW = int(os.environ.get("MAX_NEW_TOKENS", "3000"))
MAX_MB = 25
GITHUB, APP_URL = "https://github.com/kilickursat/GeoModel3D", "https://kilickursat.github.io/GeoModel3D/"
INTRO = "Document text (from the PDF's text or OCR; each line placed where it is on the page)"
EXAMPLES = pathlib.Path(__file__).parent / "examples"

torch.set_num_threads(max(1, os.cpu_count() or 2))
schema = json.load(open(hf_hub_download(REPO, "schema.json")))
processor = AutoProcessor.from_pretrained(REPO)
model = AutoModelForImageTextToText.from_pretrained(REPO, dtype=torch.float32).eval()
info = xgr.TokenizerInfo.from_huggingface(processor.tokenizer, vocab_size=model.get_output_embeddings().weight.shape[0])
grammar = xgr.GrammarCompiler(info).compile_json_schema(json.dumps(schema))
ocr = common.PPOCRv6()

# A page must show signs of a borehole log before the model reads it: a log's title or headings, in any of the
# languages Kilic-Eye was trained on, with numbers on the page.
LOG_WORDS = re.compile(r"bore ?hole|boring|log of|drill ?hole|sondaj|柱状図|ボーリング|boorbeschrijving|boorstaat|boring:|"
                       r"forage|bohrprofil|\bSPT\b|N値|depth|derinlik|diepte|深度|標尺|soil description|zemin tanımı|beschrijving", re.I)


def looks_like_log(text):
    return bool(LOG_WORDS.search(text)) and len(re.findall(r"\d+[.,]\d+", text)) >= 5


def tables(checked):
    """The validated boreholes as three tables and a JSON file."""
    header, layers, tests = [], [], []
    for b in checked["boreholes"]:
        pos = b.get("position") or {}
        where = (f"{pos['lat']:.6f}, {pos['lon']:.6f}" if pos.get("kind") == "latlon" else
                 f"{pos['x']:.2f}, {pos['y']:.2f}" if pos.get("kind") == "projected" else "—")
        header.append([b.get("borehole_id"), b.get("position_as_printed") or "—", b.get("coordinate_system_as_printed") or "—", where,
                       b.get("ground_level"), b.get("final_depth"), b.get("groundwater_depth"),
                       "✅ validated" if b["status"] == "validated" else "⚠️ review: " + "; ".join(b["flags"][:4])])
        for l in b["layers"]:
            layers.append([b.get("borehole_id"), l.get("top_depth"), l.get("base"), l.get("material"), l.get("description")])
        for s in b.get("spt", []):
            tests.append([b.get("borehole_id"), s["depth"], s.get("n"), "yes" if s["refusal"] else ""])
    out = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(checked, out, ensure_ascii=False, indent=1); out.close()
    return header, layers, tests, out.name


def read(pdf_file, first_page, progress=gr.Progress()):
    """Outputs: notes, live JSON, boreholes, layers, SPT, JSON file. A generator: the JSON is shown as it is written."""
    if pdf_file is None:
        yield "Drop a PDF first, or open an example.", "", None, None, None, None; return
    if os.path.getsize(pdf_file) > MAX_MB * 1e6:
        yield f"The file is over {MAX_MB} MB.", "", None, None, None, None; return
    pdf = pdfium.PdfDocument(pdf_file)
    first = max(1, int(first_page or 1)); last = min(len(pdf), first + MAX_PAGES - 1)
    texts, notes = [], []
    for n in range(first, last + 1):
        progress((n - first) / (last - first + 1), desc=f"Reading page {n}")
        page = pdf[n - 1]
        scale = min(common.READ_DPI / 72, (common.MAX_READ_PIXELS / (page.get_width() * page.get_height())) ** 0.5)
        lines = common.text_layer_lines(page, scale); src = "PDF text"
        if sum(len(l["text"]) for l in lines) < 30:
            img = np.ascontiguousarray(np.asarray(page.render(scale=scale).to_pil().convert("RGB")))
            lines, src = ocr.read(img), "OCR (PP-OCRv6)"
        text = common.layout_text(lines, page.get_width() * scale)
        if not looks_like_log(text):
            notes.append(f"Page {n}: no sign of a borehole log ({src}); skipped.")
            continue
        notes.append(f"Page {n}: read from {src}.")
        texts.append(f"--- page {n} ---\n{text}")
    if not texts:
        notes.append("No borehole log found: Kilic-Eye reads geotechnical borehole logs only.")
        yield "\n".join(notes), "", None, None, None, None; return
    document = "\n\n".join(texts)
    streamer = TextIteratorStreamer(processor.tokenizer, skip_prompt=True, skip_special_tokens=True)
    result = {}
    def work():
        try:
            result["out"] = common.qwen_extract(torch, processor, model, grammar, INTRO, document, max_new_tokens=MAX_NEW, streamer=streamer)
        except Exception as e:  # noqa: BLE001
            result["error"] = f"{type(e).__name__}: {e}"
            streamer.end()
    worker = threading.Thread(target=work, daemon=True); worker.start()
    t0, written = time.time(), ""
    for piece in streamer:
        written += piece
        yield "\n".join(notes + [f"Kilic-Eye is writing… {time.time() - t0:.0f} s"]), written, None, None, None, None
    worker.join()   # the stream ends just before generate() returns and the answer is stored
    if "error" in result:
        yield "\n".join(notes + [f"Reading failed: {result['error']}"]), written, None, None, None, None; return
    raw = result["out"][0]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        notes.append(f"The answer stopped at the {MAX_NEW}-token limit of this free CPU playground before the JSON closed. "
                     f"Choose fewer pages, or use GeoModel3D: {APP_URL}")
        yield "\n".join(notes), raw, None, None, None, None; return
    checked = common.validate(data, schema, document)
    notes.append(f"Kilic-Eye: {len(data['boreholes'])} borehole(s) in {time.time() - t0:.0f} s on a free CPU.")
    yield ("\n".join(notes), json.dumps(data, ensure_ascii=False, indent=1), *tables(checked))


def show_example(name):
    """A ready-made reading: the synthetic example PDF read by this same code on a GPU (examples/<name>.json)."""
    if not name:
        return None, "", "", None, None, None, None
    ex = json.loads((EXAMPLES / f"{name}.json").read_text())
    notes = "\n".join(ex["notes"] + [f"Ready-made: read by Kilic-Eye with this same code on a GPU in {ex['seconds']} s. "
                                     "Drop the PDF above to read it live on this CPU."])
    return (str(EXAMPLES / f"{name}.png"), notes, json.dumps(ex["data"], ensure_ascii=False, indent=1), *tables(ex["checked"]))


example_names = sorted(p.stem for p in EXAMPLES.glob("*.json")) if EXAMPLES.exists() else []

with gr.Blocks(title="Kilic-Eye — borehole log reader") as demo:
    gr.Markdown(f"""# 🪨 Kilic-Eye 0.8B — borehole log reader
Kilic-Eye reads geotechnical **borehole logs** (boring logs) into structured JSON:
- the borehole name, its coordinates and their system, ground level and final depth;
- the soil and rock layers, the SPT N values and the water level.

Every record is checked against the page, and anything doubtful is flagged for review.

**This playground is a showcase on a free CPU:** it reads {MAX_PAGES} page(s) per run, and a log page takes 2–6 minutes. To
build 3-D ground models from your reports, use [**GeoModel3D**]({APP_URL}) in your browser.

[Model card](https://huggingface.co/{REPO}) · [GeoModel3D on GitHub]({GITHUB}) · [GeoModel3D app]({APP_URL})

> **Privacy:** files you drop here are processed on Hugging Face's servers and are not kept. Do not drop confidential
> reports here: use [GeoModel3D]({APP_URL}), where documents never leave your device. Kilic-Eye reads borehole logs
> only; other pages are skipped.""")
    if example_names:
        with gr.Row():
            ex_pick = gr.Dropdown(example_names, label="Open a ready-made example (synthetic logs)", value=None)
            ex_page = gr.Image(label="Example page", height=320)
    with gr.Row():
        pdf_in = gr.File(label="Borehole log PDF", file_types=[".pdf"], type="filepath")
        with gr.Column():
            first = gr.Number(value=1, precision=0, label=f"First page (up to {MAX_PAGES} pages are read)")
            go = gr.Button("Read the logs", variant="primary")
    notes = gr.Textbox(label="What was read", lines=4)
    live = gr.Code(label="Kilic-Eye's answer (JSON, constrained to the schema)", language="json")
    head = gr.Dataframe(headers=["Borehole", "Position as printed", "Coordinate system", "Position (parsed)", "Ground level",
                                 "Final depth", "Water depth", "Validation"], label="Boreholes", wrap=True)
    lays = gr.Dataframe(headers=["Borehole", "Top", "Base", "Material", "Description"], label="Layers", wrap=True)
    spt = gr.Dataframe(headers=["Borehole", "Depth", "N", "Refusal"], label="SPT tests")
    js = gr.File(label="Validated JSON")
    go.click(read, [pdf_in, first], [notes, live, head, lays, spt, js])
    if example_names:
        ex_pick.change(show_example, ex_pick, [ex_page, notes, live, head, lays, spt, js])

if __name__ == "__main__":
    demo.queue(max_size=8, default_concurrency_limit=1).launch(theme=gr.themes.Soft())   # Gradio 6: theme on launch()
