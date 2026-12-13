"""Fine-tuning Qwen3.5 0.8B to read borehole logs into schema.json, on Modal.

    gen       synthetic logs (synth.py) printed to PDF by Chromium; the model's input is the page text as the app reads it:
              the PDF's text layer, or for a share of the logs a degraded scan read by PP-OCRv6 (common.PPOCRv6)
    train     full fine-tuning of the language model (the vision encoder frozen), loss on the answer only
    eval      real public logs that print their position, scored against the answer keys in git history; base or
              fine-tuned model, the same prompt, constrained decoding and validation

Everything runs on Modal (Volume geomodel3d-docling). Only logs, scores and small samples come back.

    ~/.venvs/modal-cli/bin/modal run --detach experiments/qwen-logs/app.py --stage gen --n 6000
    ~/.venvs/modal-cli/bin/modal run --detach experiments/qwen-logs/app.py --stage train --run ft1
    ~/.venvs/modal-cli/bin/modal run --detach experiments/qwen-logs/app.py --stage eval --run ft1   (or --run base)
"""
import json
import pathlib
import random
import subprocess
import time

import modal

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent.parent
APP = modal.App("geomodel3d-qwen-logs")
VOL = modal.Volume.from_name("geomodel3d-docling", create_if_missing=True)
QWEN = "Qwen/Qwen3.5-0.8B"
SECRETS = [modal.Secret.from_name("huggingface-secret-2")]

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libgl1", "libglib2.0-0", "fonts-noto-cjk", "fonts-liberation", "fonts-dejavu-core")
    .pip_install("torch", "torchvision", "transformers>=5.23.0", "accelerate", "pillow", "pypdfium2", "xgrammar",
                 "jsonschema", "requests", "onnxruntime", "opencv-python-headless", "scipy", "pyyaml", "numpy",
                 "huggingface_hub", "playwright", "matplotlib")
    .run_commands("playwright install --with-deps chromium")
    # TRITON_DEFAULT_FP_FUSION=1 keeps Triton's current default (fusion on) fixed, so results do not change when
    # Triton 3.10 turns it off by default; it also silences the warning.
    .env({"HF_HOME": "/vol/hf", "TOKENIZERS_PARALLELISM": "false", "PYTHONPATH": "/root", "TRITON_DEFAULT_FP_FUSION": "1"})
    .add_local_file(HERE / "common.py", "/root/common.py")
    .add_local_file(HERE / "synth.py", "/root/synth.py")
    .add_local_file(HERE / "refinement.py", "/root/refinement.py")
    .add_local_file(HERE / "polyglot.py", "/root/polyglot.py")
    .add_local_file(HERE / "document_suite.py", "/root/document_suite.py")
    .add_local_file(HERE / "frozen_probe.py", "/root/frozen_probe.py")
    .add_local_file(HERE.parent / "docling-qwen" / "schema.json", "/root/schema.json")
    .add_local_file(HERE / "card.py", "/root/card.py")
    .add_local_file(HERE / "example.py", "/root/example.py")
    .add_local_file(HERE / "figures" / "architecture.png", "/root/architecture.png")
)

INTRO = "Document text (from the PDF's text or OCR; each line placed where it is on the page)"


# ---------- synthetic data ----------

def degrade(img, rng, difficulty):
    """A scan's faults: blur, noise, a slight skew, JPEG; rougher for hard logs."""
    import cv2, numpy as np
    blur = {"easy": 0.3, "medium": 0.7, "hard": 1.3}[difficulty] * rng.random()
    if blur > 0.2:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    noise = {"easy": 3, "medium": 8, "hard": 16}[difficulty] * rng.random()
    img = np.clip(img.astype(np.float32) + np.random.default_rng(rng.randint(0, 2**31)).normal(0, noise, img.shape), 0, 255).astype(np.uint8)
    angle = rng.uniform(-1, 1) * {"easy": 0.3, "medium": 0.8, "hard": 2.0}[difficulty]
    h, w = img.shape[:2]
    img = cv2.warpAffine(img, cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0), (w, h), borderValue=(255, 255, 255))
    q = rng.randint(*{"easy": (75, 95), "medium": (50, 85), "hard": (30, 65)}[difficulty])
    return cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1], cv2.IMREAD_COLOR)


def only_what_is_printed(answer, document):
    """The answer as the model can know it from its input: a number the input does not hold (lost by the OCR, or a
    refusal printed as "N=R") becomes null, and a test whose depth is lost is left out. So the model learns to leave out
    what it cannot read, not to make it up."""
    import common
    printed = common.numbers_in(document)
    ok = lambda v: v is None or round(float(v), 4) in printed
    dropped = 0
    for b in answer["boreholes"]:
        for k in ("ground_level", "final_depth", "groundwater_depth"):
            if not ok(b[k]):
                b[k] = None; dropped += 1
        for l in b["layers"]:
            for k in ("top_depth", "base_depth", "base_level"):
                if l[k] not in (None, 0, 0.0) and not ok(l[k]):
                    l[k] = None; dropped += 1
        keep = []
        for s in b["spt"]:
            if not ok(s["depth"]):
                dropped += 1; continue
            if s["n"] and not ok(s["n"]):
                s["n"] = None; dropped += 1
            keep.append(s)
        b["spt"] = keep
    return answer, dropped


@APP.function(image=image, volumes={"/vol": VOL}, timeout=7200, cpu=4, memory=8192)
def gen_shard(start: int, count: int, out: str, guard: bool = False) -> dict:
    import cv2, numpy as np, pypdfium2 as pdfium
    from playwright.sync_api import sync_playwright
    import common, synth
    ocr, rows, t0 = None, [], time.time()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        for seed in range(start, start + count):
            try:
                doc, answer, facts = (synth.render_guard if guard else synth.render)(seed)
                page.set_content(doc, wait_until="load")
                pdf = pdfium.PdfDocument(page.pdf(format="A4", print_background=True, prefer_css_page_size=True))
                rng = random.Random(seed * 7919 + 1)
                scan = rng.random() < {"easy": 0.15, "medium": 0.3, "hard": 0.55}[facts["difficulty"]]
                texts = []
                for i in range(len(pdf)):
                    pg = pdf[i]
                    scale = common.READ_DPI / 72
                    if scan:
                        if ocr is None:
                            ocr = common.PPOCRv6()
                        # A scan at 100–200 dpi, brought to the 150 dpi the app reads at, with a scan's faults.
                        dpi = rng.choice([100, 120, 150, 150, 200] if facts["difficulty"] == "hard" else [150, 200])
                        img = np.asarray(pg.render(scale=dpi / 72).to_pil().convert("RGB"))
                        if dpi != common.READ_DPI:
                            h, w = img.shape[:2]
                            img = cv2.resize(img, (round(w * common.READ_DPI / dpi), round(h * common.READ_DPI / dpi)), interpolation=cv2.INTER_LINEAR)
                        img = np.ascontiguousarray(degrade(img[:, :, ::-1], rng, facts["difficulty"])[:, :, ::-1])
                        lines = ocr.read(img)
                    else:
                        lines = common.text_layer_lines(pg, scale)
                        # Some PDFs map ligatures to other characters ("s7ff", "so&"): a few born-digital logs keep that fault.
                        if facts["family"] in ("en", "au") and rng.random() < 0.08:
                            for l in lines:
                                l["text"] = l["text"].replace("ti", "7").replace("ft", "&")
                    texts.append(f"--- page {i + 1} ---\n" + common.layout_text(lines, pg.get_width() * scale))
                document = "\n\n".join(texts)
                answer, dropped = only_what_is_printed(answer, document)
                rows.append({"seed": seed, "facts": {**facts, "scan": scan, "dropped": dropped}, "input": document,
                             "target": json.dumps(answer, ensure_ascii=False, separators=(",", ":"))})
            except Exception as e:  # keep the shard: the sample is skipped and counted
                rows.append({"seed": seed, "error": f"{type(e).__name__}: {e}"})
        browser.close()
    d = pathlib.Path(f"/vol/train/{out}"); d.mkdir(parents=True, exist_ok=True)
    (d / f"shard_{start:07d}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    VOL.commit()
    return {"start": start, "ok": sum("error" not in r for r in rows), "errors": [r["error"] for r in rows if "error" in r][:3],
            "seconds": round(time.time() - t0)}


# ---------- training ----------

@APP.function(image=image, volumes={"/vol": VOL}, timeout=900)
def make_refinement(multilingual: bool = False) -> dict:
    import hashlib, refinement, jsonschema
    if multilingual:
        import polyglot as refinement
    rows = refinement.build()
    schema = jsonschema.Draft202012Validator(json.loads(pathlib.Path("/root/schema.json").read_text()))
    for r in rows:
        schema.validate(json.loads(r["target"]))
    path = pathlib.Path("/vol/train") / refinement.RUN / "examples.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows).encode()
    if path.exists() and path.read_bytes()!=body:
        raise ValueError("Use a new run ID for changed training data")
    path.write_bytes(body)
    VOL.commit()
    return {"count":len(rows),"sha256":hashlib.sha256(body).hexdigest(),
            **(refinement.describe(rows) if multilingual else {})}


@APP.function(image=image, gpu="H100", volumes={"/vol": VOL}, secrets=SECRETS, timeout=86400, memory=65536)
def train(data: str, run: str, epochs: float = 1.0, lr: float = 2e-5, max_len: int = 8192, accum: int = 16,
          resume: str = "", ckpt_every: int = 100, multilingual: bool = False) -> dict:
    import math, torch
    if (pathlib.Path("/vol/runs") / run / "final").exists():
        raise ValueError("Run already completed. Choose a new run name.")
    torch.manual_seed(438)
    from transformers import AutoModelForImageTextToText, AutoProcessor
    import common
    proc = AutoProcessor.from_pretrained(QWEN)
    model = AutoModelForImageTextToText.from_pretrained(resume or QWEN, dtype=torch.float32, device_map="cuda")
    frozen = 0
    for name, p in model.named_parameters():
        if "visual" in name or "vision" in name:
            p.requires_grad = False; frozen += p.numel()
    model.gradient_checkpointing_enable(); model.config.use_cache = False
    tok = proc.tokenizer
    end = tok("<|im_end|>\n", add_special_tokens=False)["input_ids"]
    # Examples: the prompt as at inference, then the answer and the end of the turn; loss on the answer only.
    rows = []
    for f in sorted(pathlib.Path(f"/vol/train/{data}").glob("*.jsonl")):
        rows += [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    rows = [r for r in rows if "error" not in r]
    examples, skipped, dev = [], 0, []
    devrows = []
    if multilingual:
        import polyglot
        # Separate synthetic seeds. Original examples here measure retention only.
        devrows=[polyglot.make(lang,19200000+i) for i,lang in enumerate(polyglot.TERMS)]
        used={r["input"] for r in rows}
        candidates=[v for p in sorted(pathlib.Path("/vol/train/v1").glob("*.jsonl"))
                    for line in p.read_text().splitlines() if line and "error" not in (v:=json.loads(line))
                    and v["input"] not in used and len(v["input"])<9000 and json.loads(v["target"])["boreholes"]]
        devrows.extend(random.Random(901).sample(candidates,len(devrows)))
        assert not used.intersection(r["input"] for r in devrows)
    for index,r in enumerate(rows+devrows):
        messages = [{"role": "system", "content": [{"type": "text", "text": common.SYSTEM}]},
                    {"role": "user", "content": [{"type": "text", "text": INTRO + ":\n\n" + r["input"] + "\n\nReturn the boreholes as JSON."}]}]
        try:
            prompt = proc.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, enable_thinking=False, return_dict=True)["input_ids"]
        except TypeError:
            prompt = proc.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, return_dict=True)["input_ids"]
        if hasattr(prompt, "tolist"):
            prompt = prompt.tolist()
        if prompt and isinstance(prompt[0], list):
            prompt = prompt[0]
        answer = tok(r["target"], add_special_tokens=False)["input_ids"] + end
        if len(prompt) + len(answer) > max_len:
            if index>=len(rows):
                raise ValueError("Dev example exceeds context budget")
            skipped += 1; continue
        (examples if index<len(rows) else dev).append((prompt,answer))
    rng = random.Random(0)
    steps_total = math.ceil(len(examples) * epochs / accum)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, betas=(0.9, 0.95), weight_decay=0.0)
    warm = max(1, int(0.03 * steps_total))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / warm) * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1, s / steps_total)))))
    outdir = pathlib.Path(f"/vol/runs/{run}"); outdir.mkdir(parents=True, exist_ok=True)
    log, t0, seen, step, run_loss, run_n = [], time.time(), 0, 0, 0.0, 0
    order = []
    while len(order) < len(examples) * epochs:
        e = list(range(len(examples))); rng.shuffle(e); order += e
    order = order[: int(len(examples) * epochs)]
    # Checkpoint every `ckpt_every` optimizer steps (model, optimizer, schedule, position in the fixed order); a
    # restarted call (pre-emption) resumes from it instead of starting over. Only the latest checkpoint is kept.
    ckpt, start = outdir / "ckpt" / "state.pt", 0
    if ckpt.exists():
        state = torch.load(ckpt, map_location="cpu", weights_only=False)
        model.load_state_dict(state["model"]); opt.load_state_dict(state["opt"]); sched.load_state_dict(state["sched"])
        step, seen, log, start = state["step"], state["seen"], state["log"], state["i"] + 1
        t0 = time.time() - state["minutes"] * 60
        del state
        print(f"resumed from step {step} ({seen} examples)", flush=True)
    model.train()
    # Preserve the original trainer for v1/R1. In R2 give longer answers more
    # influence, capped for noisy OCR, and retain a development loss trace.
    scales=[min(2.0,math.sqrt(len(answer)/500)) for _,answer in examples] if multilingual else [1.0]*len(examples)
    mean_scale=sum(scales)/len(scales)
    validation=[]
    def monitor():
        model.eval()
        values=[]
        with torch.inference_mode(),torch.autocast("cuda",dtype=torch.bfloat16):
            for prompt,answer in dev:
                ids=torch.tensor([prompt+answer],device="cuda")
                labels=torch.tensor([[-100]*len(prompt)+answer],device="cuda")
                values.append(float(model(input_ids=ids,labels=labels).loss))
        split=len(values)//2
        row={"step":step,"new":sum(values[:split])/split,"retention":sum(values[split:])/split}
        validation.append(row)
        print("development",row,flush=True)
        model.train()
    if dev:
        monitor()
    for i, k in enumerate(order):
        if i < start:
            continue
        prompt, answer = examples[k]
        ids = torch.tensor([prompt + answer], device="cuda")
        labels = torch.tensor([[-100] * len(prompt) + answer], device="cuda")
        with torch.autocast("cuda", dtype=torch.bfloat16):
            loss = model(input_ids=ids, labels=labels).loss / accum * (scales[k]/mean_scale)
        loss.backward()
        run_loss += loss.item() * accum; run_n += 1; seen += 1
        if (i + 1) % accum == 0 or i == len(order) - 1:
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step(); sched.step(); opt.zero_grad(set_to_none=True); step += 1
            if dev and (step%24==0 or step==steps_total):
                monitor()
            if step % 10 == 0 or step == steps_total:
                log.append({"step": step, "of": steps_total, "examples": seen, "loss": round(run_loss / run_n, 4),
                            "lr": sched.get_last_lr()[0], "minutes": round((time.time() - t0) / 60, 1)})
                (outdir / "log.json").write_text(json.dumps(log, indent=0)); VOL.commit()
                print(log[-1], flush=True)
                run_loss = run_n = 0
            if step % ckpt_every == 0 and step < steps_total:
                ckpt.parent.mkdir(exist_ok=True); tmp = ckpt.with_suffix(".tmp")
                torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "step": step,
                            "seen": seen, "log": log, "i": i, "minutes": (time.time() - t0) / 60}, tmp)
                tmp.replace(ckpt); VOL.commit()
    model.config.use_cache = True
    model.to(torch.bfloat16).save_pretrained(outdir / "final"); proc.save_pretrained(outdir / "final")
    (outdir / "log.json").write_text(json.dumps(log, indent=0))
    result = {"run": run, "examples": len(examples), "skipped_too_long": skipped, "steps": step, "frozen_params": frozen,
              "minutes": round((time.time() - t0) / 60, 1), "last": log[-3:]}
    if dev:
        result.update(validation=validation,lr=lr,resume=resume)
    (outdir / "train_result.json").write_text(json.dumps(result))
    if ckpt.exists():
        ckpt.unlink()   # the final weights are saved; the ~9 GB checkpoint is no longer needed
    VOL.commit()
    return result


# ---------- evaluation on real public logs ----------

@APP.function(image=image, gpu="H100", volumes={"/vol": VOL}, timeout=1200)
def attribution(docs: dict, continuation: bool = False):
    import frozen_probe
    if continuation:
        return frozen_probe.continuation(docs, INTRO)
    return frozen_probe.run(docs, INTRO)

@APP.function(image=image, volumes={"/vol": VOL}, timeout=900)
def replay_text(cases: list) -> dict:
    """Reconstruct native inputs with the same fonts, PDF engine and processor as Reader."""
    import common, pypdfium2 as pdfium
    from transformers import AutoProcessor
    proc=AutoProcessor.from_pretrained(QWEN,local_files_only=True)
    original={r["id"]:r for r in json.loads(pathlib.Path("/vol/eval/eval-kilic-eye-v1-20261207-073516.json").read_text())}
    out={}
    for case in cases:
        k=case["id"]
        if "PP-OCRv6" in original[k]["read"]["sources"]:
            continue
        texts=[]
        with pdfium.PdfDocument(f"/vol/pdfs-eval/{case['report']}/{case['file']}") as pdf:
            for n in case["pages"]:
                page=pdf[n-1]
                scale=min(common.READ_DPI/72,(common.MAX_READ_PIXELS/(page.get_width()*page.get_height()))**.5)
                texts.append(f"--- page {n} ---\n"+common.layout_text(common.text_layer_lines(page,scale),page.get_width()*scale))
        doc="\n\n".join(texts)
        msgs=[{"role":"system","content":[{"type":"text","text":common.SYSTEM}]},
              {"role":"user","content":[{"type":"text","text":INTRO+":\n\n"+doc+"\n\nReturn the boreholes as JSON."}]}]
        ids=proc.apply_chat_template(msgs,enable_thinking=False,add_generation_prompt=True,tokenize=True,
                                     return_dict=True,return_tensors="pt")["input_ids"]
        out[k]={"tokens":ids.shape[1],"archived":original[k]["extract"]["prompt_tokens"],"text":doc}
    return out

@APP.function(image=image, volumes={"/vol": VOL}, timeout=3600)
def fetch_eval(sources: list[dict]) -> dict:
    import io, zipfile, requests
    out = {}
    for s in sources:
        d = pathlib.Path(f"/vol/pdfs-eval/{s['report']}"); d.mkdir(parents=True, exist_ok=True)
        need = [f for f in s["files"] if not (d / f).exists()]
        if need:
            for url in sorted({s["urls"][f] for f in need}):
                data = requests.get(url, timeout=300, headers={"User-Agent": "Mozilla/5.0 (research client)"}).content
                if url.endswith(".zip"):
                    with zipfile.ZipFile(io.BytesIO(data)) as z:
                        for name in z.namelist():
                            base = name.split("/")[-1]
                            if base in s["files"]:
                                (d / base).write_bytes(z.read(name))
                else:
                    f = next(f for f in need if s["urls"][f] == url)
                    (d / f).write_bytes(data)
        out[s["report"]] = sorted(p.name for p in d.iterdir())
    VOL.commit()
    return out


@APP.cls(image=image, gpu="L40S", volumes={"/vol": VOL}, secrets=SECRETS, timeout=7200, max_containers=5)
class Reader:
    model_path: str = modal.parameter(default="base")

    @modal.enter()
    def load(self):
        import torch, xgrammar as xgr
        from transformers import AutoModelForImageTextToText, AutoProcessor
        import common
        src = QWEN if self.model_path == "base" else f"/vol/runs/{self.model_path}/final"
        self.torch = torch
        self.proc = AutoProcessor.from_pretrained(QWEN)
        self.model = AutoModelForImageTextToText.from_pretrained(src, dtype=torch.bfloat16, device_map="cuda")
        self.schema = json.loads(pathlib.Path("/root/schema.json").read_text())
        info = xgr.TokenizerInfo.from_huggingface(self.proc.tokenizer, vocab_size=self.model.get_output_embeddings().weight.shape[0])
        self.grammar = xgr.GrammarCompiler(info).compile_json_schema(json.dumps(self.schema))
        self.ocr = common.PPOCRv6()

    @modal.method()
    def read(self, case: dict) -> dict:
        import numpy as np, pypdfium2 as pdfium
        import common
        res = {"id": case["id"], "report": case["report"], "group": case["group"], "model": self.model_path}
        try:
            pdf = pdfium.PdfDocument(f"/vol/pdfs-eval/{case['report']}/{case['file']}")
            texts, sources, t0 = [], [], time.time()
            for n in case["pages"]:
                page = pdf[n - 1]
                scale = min(common.READ_DPI / 72, (common.MAX_READ_PIXELS / (page.get_width() * page.get_height())) ** 0.5)
                lines = common.text_layer_lines(page, scale); src = "text layer"
                if sum(len(l["text"]) for l in lines) < 30:
                    img = np.ascontiguousarray(np.asarray(page.render(scale=scale).to_pil().convert("RGB")))
                    lines, src = self.ocr.read(img), "PP-OCRv6"
                texts.append(f"--- page {n} ---\n" + common.layout_text(lines, page.get_width() * scale)); sources.append(src)
            res["read"] = {"seconds": round(time.time() - t0, 1), "sources": sources}
            document = "\n\n".join(texts)
            t0 = time.time()
            raw, pt, ot = common.qwen_extract(self.torch, self.proc, self.model, self.grammar, INTRO, document, max_new_tokens=6000)
            res["extract"] = {"seconds": round(time.time() - t0, 1), "prompt_tokens": pt, "output_tokens": ot}
            data = json.loads(raw)
            res["validation"] = common.validate(data, self.schema, document)
            res["score"] = common.score(res["validation"], case["key"]) if case.get("key") else None
        except Exception as e:
            res["error"] = f"{type(e).__name__}: {e}"
        return res


@APP.function(image=image, volumes={"/vol":VOL}, timeout=900, cpu=4)
def render_benchmark(fixtures: list, public: list, usgs: bytes):
    import document_suite
    fields=document_suite.field_inputs(public,usgs)
    return fields,document_suite.synthetic_pdfs(fixtures)


# ---------- the real test set: logs that print their position, with answer keys from git history ----------

def eval_cases():
    """Every keyed borehole with a printed position (bench/annotations and bench/manifest at 0.31.0), and the TMR
    example log (its key in the git-ignored .cache/docling-qwen/keys.json). Groups: 'seen' for the reports I worked
    on while writing the reader's rules (dev split and the TMR log), 'unseen' for the others."""
    git = lambda path: subprocess.run(["git", "show", f"f4c891c:{path}"], capture_output=True, text=True, check=True, cwd=ROOT).stdout
    manifest = {r["id"]: r for r in json.loads(git("bench/manifest/sources.json"))["reports"]}
    names = subprocess.run(["git", "ls-tree", "--name-only", "f4c891c", "bench/annotations/"], capture_output=True, text=True, cwd=ROOT).stdout.split()
    cases, sources = [], {}
    for f in names:
        a = json.loads(git(f)); rid = a["report_id"]; m = manifest[rid]
        for b in a["boreholes"]:
            p = b.get("position") or {}
            if not p.get("kind"):
                continue
            docs = sorted({s["doc"] for s in b["pages"]})
            for doc in docs[:1]:
                file = m["files"][doc]["name"]
                pages = [s["page"] for s in b["pages"] if s["doc"] == doc]
                gw = (b.get("groundwater") or {}).get("readings") or []
                key = {"id": b["id"], "unit": b.get("depth_unit", "m"),
                       "position": {"kind": "latlon", "lat": p["lat"], "lon": p["lon"]} if p["kind"] == "latlon" else {"kind": "projected", "x": p["x"], "y": p["y"]},
                       "ground": (b.get("ground_elevation") or {}).get("value"), "final": (b.get("final_depth") or {}).get("value"),
                       "water": gw[0]["depth"] if gw else None,
                       "layers": [[l["top"], l["base"], l["principal"]] for l in b["layers"]],
                       "spt": [[s["depth"], s.get("n"), bool(s.get("refusal"))] for s in b.get("spt", [])]}
                cases.append({"id": f"{rid}:{b['id']}", "report": rid, "group": "seen" if m["split"] == "dev" else "unseen",
                              "file": file, "pages": pages, "key": key})
                src = sources.setdefault(rid, {"report": rid, "files": [], "urls": {}})
                if file not in src["files"]:
                    src["files"].append(file); src["urls"][file] = m["files"][doc]["url"]
    local = ROOT / ".cache" / "docling-qwen" / "keys.json"
    if local.exists():
        key = json.loads(local.read_text())["tmr-bh-cc-01"]
        url = "https://www.tmr.qld.gov.au/-/media/busind/techstdpubs/Geotechnical/Geotech-Borehole-Logging/Geotechnical-Borehole-Logging.pdf"
        cases.append({"id": "tmr:BH-CC-01", "report": "tmr", "group": "seen", "file": "Geotechnical-Borehole-Logging.pdf", "pages": [29, 30], "key": key})
        sources["tmr"] = {"report": "tmr", "files": ["Geotechnical-Borehole-Logging.pdf"], "urls": {"Geotechnical-Borehole-Logging.pdf": url}}
    return cases, list(sources.values())


def summarise(results):
    out = {}
    for group in ("seen", "unseen", "all"):
        rs = [r for r in results if (group == "all" or r["group"] == group) and r.get("score")]
        if not rs:
            continue
        s = lambda k: sum(1 for r in rs if r["score"].get(k))
        b = [r["score"]["boundaries"] for r in rs]; t = [r["score"]["spt"] for r in rs]
        mats = [r["score"]["material_by_depth"] for r in rs if r["score"].get("material_by_depth") is not None]
        out[group] = {"boreholes": len(rs), "errors": sum(1 for r in results if (group == "all" or r["group"] == group) and r.get("error")),
                      "id": s("id_right"), "position": s("position_right"), "ground": s("ground_right"), "final": s("final_right"), "water": s("water_right"),
                      "boundaries_found": f"{sum(x['found'] for x in b)}/{sum(x['truth'] for x in b)}",
                      "boundaries_read_correct": f"{sum(x['correct'] for x in b)}/{sum(x['read'] for x in b)}",
                      "material_by_depth": round(sum(mats) / len(mats), 3) if mats else None,
                      "spt_right": f"{sum(x['right'] for x in t)}/{sum(x['truth'] for x in t)}", "spt_read": sum(x["read"] for x in t),
                      "validated": sum(1 for r in rs if r["score"].get("status") == "validated"),
                      "validated_and_wrong": sum(1 for r in rs if r["score"].get("status") == "validated" and not (
                          r["score"].get("position_right") and r["score"]["boundaries"]["found"] == r["score"]["boundaries"]["truth"])),
                      "extract_seconds_median": sorted(r["extract"]["seconds"] for r in rs)[len(rs) // 2]}
    return out


@APP.function(image=image, volumes={"/vol": VOL}, timeout=10800)
def evaluate(run: str, cases: list, sources: list) -> dict:
    """The whole benchmark as one call, spawned on the deployed app (launch.py eval) so no local process can cancel it:
    fetch the public logs, read every case with Reader(model_path=run), keep the results on the Volume."""
    print("fetched:", {k: len(v) for k, v in fetch_eval.remote(sources).items()}, flush=True)
    results = list(Reader(model_path=run).read.map(cases, return_exceptions=True))
    results = [r if isinstance(r, dict) else {"id": "?", "group": "?", "error": str(r)} for r in results]
    name = f"eval/eval-{run}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    p = pathlib.Path("/vol") / name; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(results, ensure_ascii=False, indent=1)); VOL.commit()
    return {"file": name, "summary": summarise(results)}


# ---------- publishing to Hugging Face ----------

@APP.function(image=image, volumes={"/vol": VOL}, timeout=600)
def store(path: str, data) -> str:
    """A result file kept on the Volume (the evaluation results, for the card)."""
    p = pathlib.Path("/vol") / path; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False)); VOL.commit()
    return str(p)


@APP.function(image=image, volumes={"/vol": VOL}, secrets=SECRETS, timeout=3600, memory=16384)
def publish(run: str, repo: str, base_eval: str, tuned_eval: str, train_data: str, upload: bool = False, private: bool = True) -> dict:
    """The model folder for Hugging Face: weights and tokenizer of the run, the card and figures built from the saved
    results only, the schema, the system prompt and the example. Uploaded only with upload=True (private by default)."""
    import shutil, collections
    import card, common
    out = pathlib.Path(f"/vol/hf-publish/{run}"); figs = out / "figures"
    if out.exists():
        shutil.rmtree(out)
    figs.mkdir(parents=True)
    base = summarise(json.loads(pathlib.Path(f"/vol/{base_eval}").read_text()))
    tuned = summarise(json.loads(pathlib.Path(f"/vol/{tuned_eval}").read_text()))
    log = json.loads(pathlib.Path(f"/vol/runs/{run}/log.json").read_text())
    info = json.loads(pathlib.Path(f"/vol/runs/{run}/train_result.json").read_text())
    fam = collections.Counter()
    for f in pathlib.Path(f"/vol/train/{train_data}").glob("*.jsonl"):
        for l in f.read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                if "facts" in r:
                    fam[r["facts"]["family"].split("+")[0].split(":")[0]] += 1
    names = {"ja": "Japanese JACIC forms", "au": "Australian reduced-level logs", "en": "English logs (m / ft)",
             "nl": "Dutch / Flemish tables", "tr": "Turkish sondaj logları", "off_topic": "pages that are not logs",
             "none": "laboratory tables (not logs)"}
    families = ", ".join(f"{names.get(k, k)} {v:,}" for k, v in fam.most_common())
    card.bar_chart(base, tuned, "all", figs / "benchmark_all.png", f"Real public borehole logs ({tuned['all']['boreholes']} boreholes)")
    card.loss_chart(log, figs / "training_loss.png")
    shutil.copy("/root/architecture.png", figs / "architecture.png")   # figures/architecture/ (schematic-figure)
    (out / "README.md").write_text(card.readme(repo, run, info, base, tuned, families, sum(fam.values())))
    for f in pathlib.Path(f"/vol/runs/{run}/final").iterdir():
        shutil.copy(f, out / f.name)
    gc = out / "generation_config.json"   # stop at the end of the chat turn as well (see common.stop_ids)
    cfg = json.loads(gc.read_text()) if gc.exists() else {}
    eos = cfg.get("eos_token_id"); eos = eos if isinstance(eos, list) else [eos] if eos is not None else []
    cfg["eos_token_id"] = sorted({248046, *eos}); cfg.setdefault("pad_token_id", 248046)
    gc.write_text(json.dumps(cfg, indent=2))
    shutil.copy("/root/schema.json", out / "schema.json"); shutil.copy("/root/example.py", out / "example.py")
    (out / "system_prompt.txt").write_text(common.SYSTEM)
    VOL.commit()
    done = {"folder": str(out), "files": sorted(p.name for p in out.rglob("*") if p.is_file()), "readme_chars": len((out / "README.md").read_text())}
    if upload:
        from huggingface_hub import HfApi
        api = HfApi()
        api.create_repo(repo, exist_ok=True, private=private)
        api.upload_folder(folder_path=str(out), repo_id=repo, commit_message=f"Kilic-Eye {run}")
        done["uploaded"] = f"https://huggingface.co/{repo}"
    return done


# ---------- the playground Space (free CPU, showcase) ----------

SPACE = "TUSTResearcher/Kilic-Eye-playground"
MODEL = "TUSTResearcher/Kilic-Eye-0.8B"
GRADIO = "6.33.0"   # pinned: the version the `test` stage passes with (also the Space's sdk_version)
EXAMPLES = {"Japanese JACIC log (synthetic)": "ja", "Turkish sondaj log (synthetic)": "tr", "English log in feet (synthetic)": "en"}

space_image = (modal.Image.debian_slim(python_version="3.12")
               .apt_install("libgl1", "libglib2.0-0")
               .pip_install_from_requirements(str(HERE / "space" / "requirements.txt"))
               .pip_install(f"gradio=={GRADIO}")
               .add_local_dir(HERE / "space", "/root/space"))


@APP.function(image=image, gpu="L40S", volumes={"/vol": VOL}, secrets=SECRETS, timeout=3600)
def space_examples(start: int = 5_000_000) -> dict:
    """Ready-made readings for the Space, made exactly as the Space reads a PDF (text layer, layout, Kilic-Eye, validation)."""
    import time, torch, xgrammar as xgr, pypdfium2 as pdfium
    from playwright.sync_api import sync_playwright
    from transformers import AutoModelForImageTextToText, AutoProcessor
    import common, synth
    out = pathlib.Path("/vol/space-examples"); out.mkdir(parents=True, exist_ok=True)
    proc = AutoProcessor.from_pretrained(QWEN)
    model = AutoModelForImageTextToText.from_pretrained("/vol/runs/kilic-eye-v1/final", dtype=torch.bfloat16, device_map="cuda")
    schema = json.loads(pathlib.Path("/root/schema.json").read_text())
    info = xgr.TokenizerInfo.from_huggingface(proc.tokenizer, vocab_size=model.get_output_embeddings().weight.shape[0])
    grammar = xgr.GrammarCompiler(info).compile_json_schema(json.dumps(schema))
    intro = "Document text (from the PDF's text or OCR; each line placed where it is on the page)"
    want, made, seed = dict(EXAMPLES), {}, start
    with sync_playwright() as pw:
        page = pw.chromium.launch().new_page()
        while want and seed < start + 400:
            doc, answer, facts = synth.render(seed); seed += 1
            name = next((n for n, f in want.items() if facts["family"] == f), None)
            if not name or facts["difficulty"] == "easy" or (facts["family"] == "en" and "ft" not in json.dumps(answer)):
                continue
            page.set_content(doc, wait_until="load")
            pdf_bytes = page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
            pdf = pdfium.PdfDocument(pdf_bytes)
            if len(pdf) != 1:
                continue   # the Space reads one page per run
            pg = pdf[0]; scale = common.READ_DPI / 72
            text = common.layout_text(common.text_layer_lines(pg, scale), pg.get_width() * scale)
            document = f"--- page 1 ---\n{text}"
            t0 = time.time()
            raw, _, n_out = common.qwen_extract(torch, proc, model, grammar, intro, document, max_new_tokens=3000)
            data = json.loads(raw)
            checked = common.validate(data, schema, document)
            (out / f"{name}.pdf").write_bytes(pdf_bytes)
            pg.render(scale=110 / 72).to_pil().convert("RGB").save(out / f"{name}.png", optimize=True)
            (out / f"{name}.json").write_text(json.dumps({"seed": seed - 1, "notes": ["Page 1: read from PDF text."], "data": data,
                                                          "checked": checked, "seconds": round(time.time() - t0, 1),
                                                          "output_tokens": n_out}, ensure_ascii=False))
            made[name] = {"seed": seed - 1, "seconds": round(time.time() - t0, 1), "tokens": n_out,
                          "status": [b["status"] for b in checked["boreholes"]]}
            del want[name]
    VOL.commit()
    return made


@APP.function(image=space_image, volumes={"/vol": VOL}, secrets=SECRETS, cpu=2.0, memory=16384, timeout=3600)
def space_test() -> dict:
    """The Space app as the Space runs it: build the page, open a ready-made example, read one example PDF live."""
    import os, shutil, sys, time
    shutil.copytree("/vol/space-examples", "/root/space/examples", dirs_exist_ok=True)
    os.chdir("/root/space"); sys.path.insert(0, "/root/space")
    import importlib.util   # by path: in this container the name `app` is already this training module
    spec = importlib.util.spec_from_file_location("space_app", "/root/space/app.py")
    space = importlib.util.module_from_spec(spec)
    t0 = time.time(); spec.loader.exec_module(space)   # loads the private model with HF_TOKEN, compiles the grammar
    load = round(time.time() - t0, 1)
    names = space.example_names
    shown = space.show_example(names[0])
    pdf = f"/root/space/examples/{names[0]}.pdf"
    t0 = time.time(); last = None
    for last in space.read(pdf, 1, progress=lambda *a, **k: None):
        pass
    return {"load_s": load, "examples": names, "example_notes": shown[1][:200], "live_seconds": round(time.time() - t0, 1),
            "live_notes": last[0][-300:], "boreholes_rows": len(last[2] or [])}


@APP.function(image=space_image, volumes={"/vol": VOL}, secrets=SECRETS, timeout=1800)
def space_deploy() -> dict:
    """A private Space on free CPU hardware, the app files, the examples and the token secret."""
    import os, re, shutil
    from huggingface_hub import HfApi
    api = HfApi()
    d = pathlib.Path("/tmp/space"); shutil.copytree("/root/space", d)
    shutil.copytree("/vol/space-examples", d / "examples", dirs_exist_ok=True)
    readme = (d / "README.md").read_text()
    readme = re.sub(r"^sdk: gradio\n", f"sdk: gradio\nsdk_version: {GRADIO}\n", readme, count=1, flags=re.M)
    (d / "README.md").write_text(readme)
    # Public (owner 12-09: free plan, no private Spaces); the model stays private until the owner publishes it, so
    # the Space reads it with HF_TOKEN, a secret visitors cannot see (use a read-only token; delete it once public).
    api.create_repo(SPACE, repo_type="space", space_sdk="gradio", private=False, exist_ok=True)
    api.add_space_secret(SPACE, "HF_TOKEN", os.environ.get("HF_TOKEN") or os.environ["HUGGING_FACE_HUB_TOKEN"])
    api.upload_folder(folder_path=str(d), repo_id=SPACE, repo_type="space", commit_message="Kilic-Eye playground")
    rt = api.get_space_runtime(SPACE)
    return {"space": f"https://huggingface.co/spaces/{SPACE}", "stage": rt.stage, "hardware": rt.hardware,
            "private": api.space_info(SPACE).private, "files": sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())}


@APP.local_entrypoint()
def main(stage: str = "gen", n: int = 6000, shard: int = 100, data: str = "v1", run: str = "ft1", epochs: float = 1.0,
         lr: float = 2e-5, start: int = 0, only: str = "", guard: bool = False, repo: str = "TUSTResearcher/Kilic-Eye-0.8B",
         base_eval: str = "", tuned_eval: str = "", upload: bool = False, public: bool = False, file: str = ""):
    out = ROOT / ".cache" / "qwen-logs"; out.mkdir(parents=True, exist_ok=True)
    if stage == "continuation":
        base = ROOT / ".cache" / "kilic-v2"
        rows = json.loads((base/"replay-text.json").read_text(encoding="utf-8"))
        result = attribution.remote({k:v["text"] for k,v in rows.items()}, continuation=True)
        (base/"continuation.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        print(len(result)//2,"paired prefixes")
    elif stage == "probe":
        base = ROOT / ".cache" / "kilic-v2"
        cases,_=eval_cases()
        base.mkdir(parents=True,exist_ok=True)
        cases=[case for case in cases if case["report"]!="tmr"]
        (base/"keys.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
        rows = replay_text.remote([{k:c[k] for k in ("id","file","report","pages")} for c in cases])
        (base/"replay-text.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        pairs=[(v["tokens"],v["archived"]) for v in rows.values()]
        print("Token lengths agree", sum(i==j for i,j in pairs),len(pairs),pairs[:5],flush=True)
        if not pairs or any(i!=j for i,j in pairs):
            raise ValueError("Check processor, fonts and PDF engine before probing")
        result = attribution.remote({k:v["text"] for k,v in rows.items()})
        (base/"frozen-probe.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        print({k:len(v) for k,v in result.items()})
    elif stage == "render":
        import document_suite, international, hashlib, urllib.request
        base=ROOT/".cache"/"kilic-r2"
        base.mkdir(exist_ok=True,parents=True)
        US=pathlib.Path(file).read_bytes() if file else urllib.request.urlopen(document_suite.URL,timeout=60).read()
        if hashlib.sha256(US).hexdigest()!=document_suite.USGS:
            raise ValueError("USGS source hash mismatch")
        items=[{"id":c["id"],"document":c["document"]} for c in international.suite()
               if c["layout"]=="interval" and c["lang"] in ("en","tr","nl","fr","de","es","zh","ko","ru","vi")]
        public=[{k:c[k] for k in ("id","layout","file","sha256","pages")} for c in document_suite.historic_cases()]
        field,rendered=render_benchmark.remote(items,public,US)
        (base/"rendered.json").write_text(json.dumps(rendered,ensure_ascii=False),encoding="utf-8")
        (base/"documents.json").write_text(json.dumps(rendered+field,ensure_ascii=False),encoding="utf-8")
        print([(r["id"],len(r["document"])) for r in field+rendered])
    elif stage == "regress":
        import document_suite, polyglot
        if run!=polyglot.RUN:
            raise ValueError("Specify the isolated R2 run")
        base=ROOT/".cache"/"kilic-r2"
        base.mkdir(exist_ok=True,parents=True)
        cases=[c for c in eval_cases()[0] if c["report"]!="tmr"]+[document_suite.tmr_key()]
        if len(cases)!=62 or len(set(c["id"] for c in cases))!=62:
            raise ValueError("Expected exactly 62 unique cases")
        path=base/f"{run}-field-bf16.json"
        rows=json.loads(path.read_bytes()) if path.exists() else []
        done={r["id"] for r in rows if not r.get("error")}
        rows=[r for r in rows if r["id"] in done]
        missing=[c for c in cases if c["id"] not in done]
        for result in Reader(model_path=run).read.map(missing,order_outputs=False):
            rows.append(result)
            print(run,len(rows),"/",len(cases),result.get("error",""),flush=True)
            path.write_text(json.dumps(rows,ensure_ascii=False),encoding="utf-8")
        print(summarise(rows))
    elif stage == "multilingual":
        import polyglot
        base=ROOT/".cache"/"kilic-r2"
        base.mkdir(exist_ok=True,parents=True)
        meta=make_refinement.remote(True)
        (base/"dataset.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
        print({k:v for k,v in meta.items() if k!="hashes"},flush=True)
        if meta["count"]!=1152 or meta["scans"]<220 or meta["recovery"]<97:
            raise ValueError("R2 training mix failed preflight")
        result=train.remote(polyglot.RUN,polyglot.RUN,resume="/vol/runs/kilic-eye-v1/final",lr=2.3e-6,
                            ckpt_every=36,multilingual=True)
        (base/"training.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
        print(result,flush=True)
    elif stage == "refine":
        import refinement
        print(make_refinement.remote(), flush=True)
        print(train.remote(refinement.RUN, refinement.RUN, resume="/vol/runs/kilic-eye-v1/final", lr=6e-6, ckpt_every=60))
    elif stage == "gen":
        starts = list(range(start, start + n, shard))
        stats = list(gen_shard.map(starts, [min(shard, start + n - s) for s in starts], [data] * len(starts), [guard] * len(starts)))
        print(json.dumps({"samples": sum(s["ok"] for s in stats), "errors": [e for s in stats for e in s["errors"]][:10],
                          "shard_seconds_max": max(s["seconds"] for s in stats)}, ensure_ascii=False))
    elif stage == "store":
        print(store.remote(f"eval/{pathlib.Path(file).name}", json.loads(pathlib.Path(file).read_text())))
    elif stage == "publish":
        print(json.dumps(publish.remote(run, repo, base_eval, tuned_eval, data, upload=upload, private=not public), indent=1))
    elif stage == "train":
        print(json.dumps(train.remote(data, run, epochs=epochs, lr=lr), indent=1))
    elif stage in ("space-examples", "space-test", "space-deploy"):
        fn = {"space-examples": space_examples, "space-test": space_test, "space-deploy": space_deploy}[stage]
        print(json.dumps(fn.remote(), indent=1, ensure_ascii=False))
    elif stage == "eval":
        cases, sources = eval_cases()
        if only:
            cases = [c for c in cases if any(o in c["id"] for o in only.split(","))]
        print("fetched:", {k: len(v) for k, v in fetch_eval.remote(sources).items()})
        reader = Reader(model_path=run)
        results = list(reader.read.map(cases, return_exceptions=True))
        results = [r if isinstance(r, dict) else {"id": "?", "group": "?", "error": str(r)} for r in results]
        path = out / f"eval-{run}-{time.strftime('%Y%m%d-%H%M%S')}.json"
        path.write_text(json.dumps(results, ensure_ascii=False, indent=1))
        print("saved", path, "and", store.remote(f"eval/{path.name}", results))
        print(json.dumps(summarise(results), indent=1, ensure_ascii=False))
