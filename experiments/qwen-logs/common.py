"""Shared by the synthetic data, the training and the evaluation: the extraction prompt, the page text as the model
sees it (the PDF's text layer, or PP-OCRv6 small ported from src/docread/ocr.ts), Qwen's constrained extraction, the
validation and the scoring. Taken from experiments/docling-qwen/pipeline.py."""
import json
import re
import time


SYSTEM = """You read geotechnical borehole logs that a document parser has converted to text and tables, and you return
the data as JSON following the given schema. Rules:
- Use only what the document prints. Copy numbers exactly as printed. Never compute, convert or guess a value.
- One entry per borehole. A log over several sheets is one borehole.
- position_as_printed: the borehole's coordinates exactly as printed (e.g. "北緯 36° 19' 54" 東経 139° 49' 23"",
  "533654.0 E; 6909338.8 N", "X: 151269.0 Y: 211231.0"); null if none is printed.
- coordinate_system_as_printed: the coordinate system or grid datum as printed (e.g. "MGA Zone 56", "Lambert"); null if none.
- ground_level: the elevation of the ground surface at the borehole (e.g. 孔口標高, SURFACE RL, Z, maaiveld, Kuyu Ağız Kotu).
- final_depth: the depth the borehole was drilled to (e.g. 総掘進長, "completed at", end of hole, Sondaj Derinliği, Kuyu sonu).
- layers: from the top down. top_depth and base_depth are depths below ground as printed. If the log gives a layer's
  boundary only as a reduced level or elevation (R.L., 標高), put that level in base_level and leave base_depth null.
  description: the soil or rock name and its description, as printed. material: the main material of the layer.
- spt: each standard penetration test: its depth and its N value; refusal true when the test stopped short (e.g. 50/12).
- groundwater_depth: the water level depth in the hole (e.g. 孔内水位, Grondwaterstand, Yeraltı Su Seviyesi), null if none.
- If the document contains no borehole log, return {"boreholes": []}."""


def stop_ids(tokenizer, model):
    """Token ids that end the answer: the chat turn's end (<|im_end|>, the only end the schema grammar allows after the
    JSON closes) and the model's saved eos (<|endoftext|> for Qwen3.5). With the saved eos alone, generation ran on to
    max_new_tokens after every answer (found 2026-12-07)."""
    eos = model.generation_config.eos_token_id
    eos = list(eos) if isinstance(eos, (list, tuple)) else ([eos] if eos is not None else [])
    return sorted({tokenizer.convert_tokens_to_ids("<|im_end|>"), *eos})


def qwen_extract(torch, proc, model, grammar, intro, document_text, max_new_tokens=6000, streamer=None):
    """Qwen3.5 0.8B reads the document and writes the boreholes; xgrammar keeps every token inside the schema.
    `streamer` (a transformers TextIteratorStreamer) receives the text as it is written (the Space shows it live)."""
    import xgrammar as xgr
    messages = [{"role": "system", "content": [{"type": "text", "text": SYSTEM}]},
                {"role": "user", "content": [{"type": "text", "text":
                    intro + ":\n\n" + document_text + "\n\nReturn the boreholes as JSON."}]}]
    kw = dict(add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt")
    try:
        inputs = proc.apply_chat_template(messages, enable_thinking=False, **kw)
    except TypeError:
        inputs = proc.apply_chat_template(messages, **kw)
    inputs = inputs.to(model.device)
    lp = xgr.contrib.hf.LogitsProcessor(grammar)
    with torch.inference_mode():
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, logits_processor=[lp], streamer=streamer,
                             eos_token_id=stop_ids(proc.tokenizer, model), pad_token_id=proc.tokenizer.eos_token_id)
    new = out[0, inputs["input_ids"].shape[1]:]
    return proc.decode(new, skip_special_tokens=True), int(inputs["input_ids"].shape[1]), int(new.shape[0])


PPOCR = {"det": ("PaddlePaddle/PP-OCRv6_small_det_onnx", "28fe5895c24fd108c19eb3e8479f4ab385fbfc62"),
         "rec": ("PaddlePaddle/PP-OCRv6_small_rec_onnx", "b8f84f0b80c529de40b4fbb3544b84fa7233a513")}


READ_DPI, MAX_READ_PIXELS = 150, 6e6


class PPOCRv6:
    """A port of src/docread/ocr.ts and the reading loop of ocr.worker.ts: the same models (pinned as in
    scripts/fetch-ocr-models.mjs), the same pre- and post-processing."""

    def __init__(self):
        import onnxruntime as ort, yaml
        from huggingface_hub import hf_hub_download
        files = {k: (hf_hub_download(r, "inference.onnx", revision=v), hf_hub_download(r, "inference.yml", revision=v))
                 for k, (r, v) in PPOCR.items()}
        det_yml = yaml.safe_load(open(files["det"][1])); rec_yml = yaml.safe_load(open(files["rec"][1]))
        post = det_yml["PostProcess"]
        norm = next(o["NormalizeImage"] for o in det_yml["PreProcess"]["transform_ops"] if "NormalizeImage" in o)
        self.thresh, self.box_thresh, self.unclip = post["thresh"], post["box_thresh"], post["unclip_ratio"]
        self.mean, self.std = norm["mean"], norm["std"]
        self.classes = ["", *map(str, rec_yml["PostProcess"]["character_dict"]), " "]
        opts = ort.SessionOptions(); opts.intra_op_num_threads = 8
        self.det = ort.InferenceSession(files["det"][0], opts, providers=["CPUExecutionProvider"])
        self.rec = ort.InferenceSession(files["rec"][0], opts, providers=["CPUExecutionProvider"])

    def recognise(self, img):
        import cv2, numpy as np
        h, w = img.shape[:2]
        rw = max(1, min(3200, int(np.ceil(48 * w / h)))); width = max(320, rw)
        px = cv2.resize(img, (rw, 48), interpolation=cv2.INTER_LINEAR)[:, :, ::-1]  # RGB -> BGR
        x = np.zeros((1, 3, 48, width), np.float32)
        x[0, :, :, :rw] = ((px.astype(np.float32) / 255 - 0.5) / 0.5).transpose(2, 0, 1)
        out = self.rec.run(None, {self.rec.get_inputs()[0].name: x})[0][0]  # T × C
        best = out.argmax(1); text, prev, conf, k = "", 0, 0.0, 0
        for t, c in enumerate(best):
            if c != 0 and c != prev:
                text += self.classes[c] if c < len(self.classes) else ""; conf += float(out[t, c]); k += 1
            prev = c
        return text.strip(), (conf / k if k else 0.0)

    def read_box(self, img):
        import numpy as np
        both = lambda: max((self.recognise(np.rot90(img, 1)), self.recognise(np.rot90(img, -1))), key=lambda r: r[1])
        tall = img.shape[0] / img.shape[1]
        r = both() if tall >= 1.5 else self.recognise(img)
        if 0.8 < tall < 1.5 and r[1] < 0.8:
            t = both()
            if t[0] and t[1] > r[1] + 0.1:
                r = t
        return r

    def read(self, img):
        """Lines with their boxes, in page pixels, sorted top to bottom."""
        import cv2, numpy as np
        from scipy import ndimage
        H, W = img.shape[:2]
        w, h = max(32, round(W / 32) * 32), max(32, round(H / 32) * 32)
        px = cv2.resize(img, (w, h), interpolation=cv2.INTER_LINEAR)[:, :, ::-1].astype(np.float32) / 255
        x = ((px - np.array(self.mean, np.float32)) / np.array(self.std, np.float32)).transpose(2, 0, 1)[None]
        prob = self.det.run(None, {self.det.get_inputs()[0].name: x})[0][0, 0]
        labels, n = ndimage.label(prob > self.thresh)
        lines = []
        for i, sl in enumerate(ndimage.find_objects(labels), start=1):
            if sl is None:
                continue
            y0, y1, x0, x1 = sl[0].start, sl[0].stop - 1, sl[1].start, sl[1].stop - 1
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            if min(bw, bh) < 3 or prob[sl][labels[sl] == i].mean() < self.box_thresh:
                continue
            d = bw * bh * self.unclip / (2 * (bw + bh))
            bx0, by0 = max(0, (x0 - d) / w * W), max(0, (y0 - d) / h * H)
            bx1, by1 = min(W, (x1 + 1 + d) / w * W), min(H, (y1 + 1 + d) / h * H)
            c = img[int(by0):int(np.ceil(by1)), int(bx0):int(np.ceil(bx1))]
            if c.shape[0] < 1 or c.shape[1] < 1:
                continue
            text, conf = self.read_box(np.ascontiguousarray(c))
            if text:
                lines.append({"text": text, "conf": round(conf, 3), "x0": bx0, "y0": by0, "x1": bx1, "y1": by1})
        return sorted(lines, key=lambda l: (l["y0"], l["x0"]))


def text_layer_lines(page, scale):
    """The PDF's own text as runs with their boxes, in page pixels at `scale`. Built from the characters and their
    boxes, as the app builds lines from PDF.js items: a PDF may place every glyph on its own (Chromium's do), which
    text rectangles would spread out letter by letter. Characters of one run follow each other on one line with gaps
    under a character's height (a wider gap within that is a space); a glyph drawn twice at one place (synthetic bold)
    counts once."""
    tp = page.get_textpage(); H = page.get_height(); n = tp.count_chars()
    chars = []
    for i in range(n):
        ch = tp.get_text_range(i, 1)
        if not ch or ch in "\r\n\x02￾":
            continue
        l, b, r, t = tp.get_charbox(i, loose=True)  # the glyph's advance, not its ink: "38.39" stays one word
        if ch == " " or r - l <= 0 or t - b <= 0:
            chars.append((" ", l, b, r, t)); continue
        chars.append((ch, l, b, r, t))
    runs, cur = [], None
    for ch, l, b, r, t in chars:
        if ch == " ":
            if cur:
                cur["space"] = True
            continue
        h = max(t - b, 1.0)
        if cur is not None:
            same_line = abs((b + t) / 2 - cur["cy"]) < 0.5 * max(h, cur["h"])
            gap = l - cur["r"]
            if same_line and -0.3 * h < gap < 1.0 * max(h, cur["h"]):
                if cur["text"] and cur["text"][-1] == ch and abs(l - cur["lastl"]) < 0.3 * (r - l + 1e-6) + 0.5:
                    continue  # the same glyph again at the same place
                if cur.get("space") or gap > 0.25 * h:
                    cur["text"] += " "
                cur["text"] += ch; cur["r"] = max(cur["r"], r); cur["lastl"] = l
                cur["b"] = min(cur["b"], b); cur["t"] = max(cur["t"], t); cur["space"] = False
                continue
            runs.append(cur)
        cur = {"text": ch, "l": l, "r": r, "b": b, "t": t, "cy": (b + t) / 2, "h": h, "lastl": l, "space": False}
    if cur:
        runs.append(cur)
    lines = [{"text": u["text"].strip(), "x0": u["l"] * scale, "y0": (H - u["t"]) * scale, "x1": u["r"] * scale, "y1": (H - u["b"]) * scale}
             for u in runs if u["text"].strip()]
    return sorted(lines, key=lambda l: (l["y0"], l["x0"]))


def layout_text(lines, width, cols=160):
    """The lines laid out as on the page, in monospaced text: rows of lines at one height, each placed at its column."""
    if not lines:
        return ""
    hs = sorted(l["y1"] - l["y0"] for l in lines); h = hs[len(hs) // 2] or 10
    rows, cur, top = [], [], None
    for l in sorted(lines, key=lambda l: ((l["y0"] + l["y1"]) / 2, l["x0"])):
        cy = (l["y0"] + l["y1"]) / 2
        if top is not None and cy - top > 0.6 * h:
            rows.append(cur); cur = []
        if not cur:
            top = cy
        cur.append(l)
    rows.append(cur)
    out = []
    for row in rows:
        s = ""
        for l in sorted(row, key=lambda l: l["x0"]):
            col = int(l["x0"] / width * cols)
            s += (" " * max(1, col - len(s)) if s else " " * col) + l["text"]
        out.append(s.rstrip())
    return "\n".join(out)


NUM = re.compile(r"[-−+]?\d+(?:[.,]\d+)?")


def numbers_in(text):
    return {round(float(m.replace("−", "-").replace(",", ".")), 4) for m in NUM.findall(text)}


def parse_position(text):
    """Latitude and longitude (DMS or decimal), or a projected pair, from the position as printed."""
    if not text:
        return None
    t = text.replace("′", "'").replace("’", "'").replace("″", '"').replace("”", '"').replace("゜", "°").replace("゚", "°")
    dms = re.findall(r"(\d{1,3})\s*[°度]\s*(\d{1,2})\s*['分]\s*(\d{1,2}(?:\.\d+)?)", t)
    if len(dms) >= 2:
        (a, b, c), (d, e, f) = dms[:2]
        return {"kind": "latlon", "lat": round(int(a) + int(b) / 60 + float(c) / 3600, 7),
                "lon": round(int(d) + int(e) / 60 + float(f) / 3600, 7)}
    # Turkish practice: Y (easting) before X (northing), "Y: 512345.67 X: 4512345.12".
    yx = re.search(r"Y\)?\s*[:=]\s*(\d{5,7}(?:\.\d+)?).{0,30}?X\)?\s*[:=]\s*(\d{6,8}(?:\.\d+)?)", t)
    if yx:
        return {"kind": "projected", "x": float(yx.group(1)), "y": float(yx.group(2))}
    prefix = re.search(r"\b(?:Easting|E)\s*[:=]?\s*(-?\d{4,8}(?:\.\d+)?)\s*(?:m?E\b)?[\s;,/]*(?:Northing|N)\s*[:=]?\s*(-?\d{4,8}(?:\.\d+)?)",t,re.I)
    if prefix:
        return {"kind": "projected", "x":float(prefix[1]), "y":float(prefix[2])}
    en = re.search(r"(\d{5,7}(?:\.\d+)?)\s*m?E\b[\s;,/]*(\d{6,8}(?:\.\d+)?)\s*m?N\b", t)
    if en:
        return {"kind": "projected", "x": float(en.group(1)), "y": float(en.group(2))}
    xy = re.search(r"X[^0-9\-]{0,24}(-?\d{4,7}(?:\.\d+)?).{0,80}?Y[^0-9\-]{0,24}(-?\d{4,8}(?:\.\d+)?)", t, re.S)
    if xy:
        return {"kind": "projected", "x": float(xy.group(1)), "y": float(xy.group(2))}
    dec = re.findall(r"(-?\d{1,3}\.\d{3,})", t)
    if len(dec) >= 2:
        return {"kind": "latlon", "lat": float(dec[0]), "lon": float(dec[1])}
    return None


def validate(data, schema, document):
    """Schema, consistency and grounding checks. A borehole passes only with a position, consistent depths and every
    number found in the parsed document; otherwise it goes to manual review with its reasons."""
    import jsonschema
    schema_errors = [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(data)]
    printed = numbers_in(document)
    out = []
    for b in data.get("boreholes", []):
        flags, rec = [], dict(b)
        pos = parse_position(b.get("position_as_printed"))
        rec["position"] = pos
        if not pos:
            flags.append("no position that can be placed on the map")
        g = b.get("ground_level")
        layers = []
        for k, l in enumerate(b.get("layers", [])):
            base = l.get("base_depth")
            if base is None and l.get("base_level") is not None:
                if g is None:
                    flags.append(f"layer {k + 1}: base given as a level, but no ground level")
                else:
                    base = round(g - l["base_level"], 2)  # the arithmetic is done here, not by the model
            layers.append({**l, "base": base})
        rec["layers"] = layers
        bases = [l["base"] for l in layers]
        if not layers:
            flags.append("no layers")
        if any(v is None for v in bases):
            flags.append("a layer without a base depth")
        clean = [v for v in bases if v is not None]
        if any(b2 <= b1 for b1, b2 in zip(clean, clean[1:])):
            flags.append("layer bases do not increase down the log")
        for k in range(1, len(layers)):
            t, prev = layers[k].get("top_depth"), layers[k - 1]["base"]
            if t is not None and prev is not None and abs(t - prev) > 0.02:
                flags.append(f"gap or overlap between layers {k} and {k + 1}")
        fd = b.get("final_depth")
        if fd is not None and clean and fd + 0.02 < clean[-1]:
            flags.append("final depth above the base of the last layer")
        for s in b.get("spt", []):
            if fd is not None and s["depth"] > fd + 0.5:
                flags.append(f"SPT at {s['depth']} below the final depth")
            if s.get("n") is not None and not 0 <= s["n"] <= 300:
                flags.append(f"SPT N {s['n']} out of range")
        w = b.get("groundwater_depth")
        if w is not None and fd is not None and w > fd:
            flags.append("water level below the hole")
        # Grounding: every number the model gives must be printed in the parsed document.
        given = [("ground level", g), ("final depth", fd), ("water depth", w)]
        given += [(f"layer {k + 1} base", l.get("base_depth")) for k, l in enumerate(b.get("layers", []))]
        given += [(f"layer {k + 1} level", l.get("base_level")) for k, l in enumerate(b.get("layers", []))]
        given += [(f"SPT {k + 1} depth", s["depth"]) for k, s in enumerate(b.get("spt", []))]
        given += [(f"SPT {k + 1} N", s.get("n")) for k, s in enumerate(b.get("spt", [])) if s.get("n")]
        ungrounded = [name for name, v in given if v is not None and round(float(v), 4) not in printed]
        if ungrounded:
            flags.append(f"{len(ungrounded)} values not found in the document: " + ", ".join(ungrounded[:8]))
        rec["flags"] = flags
        rec["status"] = "validated" if not flags and not schema_errors else "review"
        out.append(rec)
    return {"schema_errors": schema_errors, "boreholes": out}


COARSE = {"made_ground": "made_ground", "topsoil": "made_ground", "clay": "fines", "silt": "fines", "clay_or_silt": "fines",
          "sand": "sand", "gravel": "gravel", "cobbles_boulders": "gravel", "peat_organic": "organic", "rock": "rock",
          "volcanic_ash": "volcanic_ash", "coal": "coal", "no_recovery": "no_recovery", "other": "other"}


def score(validation, truth):
    norm = lambda s: re.sub(r"[\s\-_.()（）]", "", (s or "")).lower()
    bs = validation["boreholes"]
    b = next((x for x in bs if norm(x.get("borehole_id")) == norm(truth["id"])), bs[0] if bs else None)
    if b is None:
        return {"borehole_found": False}
    tol = 0.5 if truth["unit"] == "ft" else 0.1
    close = lambda a, t, d: a is not None and t is not None and abs(a - t) <= d
    pos, tp = b.get("position"), truth.get("position")
    if pos and tp and pos["kind"] == tp["kind"] == "latlon":
        pos_ok = abs(pos["lat"] - tp["lat"]) < 1e-4 and abs(pos["lon"] - tp["lon"]) < 1e-4
    elif pos and tp and pos["kind"] == tp["kind"] == "projected":
        pos_ok = abs(pos["x"] - tp["x"]) < 1 and abs(pos["y"] - tp["y"]) < 1
    else:
        pos_ok = False
    pb = [l["base"] for l in b["layers"] if l["base"] is not None]
    tb = [l[1] for l in truth["layers"]]
    hit = sum(any(abs(p - t) <= tol for p in pb) for t in tb)
    good = sum(any(abs(p - t) <= tol for t in tb) for p in pb)
    # Material by depth: the main material of the predicted layer at each 1 cm of the logged depth.
    right = total = 0
    for top, base, mat in truth["layers"]:
        z = top + 0.005
        while z < base:
            prev = 0.0
            pm = None
            for l in b["layers"]:
                if l["base"] is not None and prev <= z < l["base"]:
                    pm = COARSE.get(l["material"]); break
                prev = l["base"] if l["base"] is not None else prev
            total += 1; right += pm == COARSE.get(mat)
            z += 0.01
    spt_hit = sum(any(abs(s["depth"] - d) <= 0.2 * (3 if truth["unit"] == "ft" else 1) and s.get("n") == n for s in b.get("spt", []))
                  for d, n, _ in truth["spt"])
    return {"borehole_found": True, "id": b.get("borehole_id"), "id_right": norm(b.get("borehole_id")) == norm(truth["id"]),
            "position_right": pos_ok, "ground_right": close(b.get("ground_level"), truth.get("ground"), 0.05),
            "final_right": close(b.get("final_depth"), truth.get("final"), 0.05 if truth["unit"] == "m" else 0.5),
            "water_right": (b.get("groundwater_depth") is None) == (truth.get("water") is None) and
                           (truth.get("water") is None or close(b.get("groundwater_depth"), truth.get("water"), 0.1)),
            "boundaries": {"truth": len(tb), "read": len(pb), "found": hit, "correct": good},
            "material_by_depth": round(right / total, 3) if total else None,
            "spt": {"truth": len(truth["spt"]), "read": len(b.get("spt", [])), "right": spt_hit},
            "status": b["status"], "flags": b["flags"]}
