"""Kilic-Eye in the ONNX layout the GeoModel3D app already loads (onnx-community/Qwen3.5-0.8B-ONNX-OPT), on Modal.

The app runs onnx-community's export of Qwen3.5-0.8B with Transformers.js on WebGPU: embed_tokens (q4,
GatherBlockQuantized) + decoder_model_merged (q4, MatMulNBits, 4 bits, blocks of 32, zero points). Kilic-Eye has the
same architecture, so its ONNX model is that graph with Kilic-Eye's weights. Nothing about the graph changes, so it
runs wherever the app's model runs.

    stage map       find, for every weight of onnx-community's fp32 graphs, the PyTorch tensor and transform it comes
                    from; the match is exact, so rebuilding the graphs from the base Qwen3.5-0.8B gives their weights
    stage quant     prove the 4-bit settings: quantising the base fp32 graphs must give onnx-community's q4 weights
    stage build     Kilic-Eye's weights through the same mapping and quantisation -> /vol/onnx/kilic-eye-v1/
    stage check     greedy decoding with ONNX Runtime (fp32 and q4) against PyTorch on synthetic logs
    stage upload    the ONNX repo TUSTResearcher/Kilic-Eye-0.8B-ONNX (public: the app downloads it in the browser)

    ~/.venvs/modal-cli/bin/modal run experiments/qwen-logs/onnx_export.py --stage map
"""
import json
import pathlib

import modal

SRC, REV = "onnx-community/Qwen3.5-0.8B-ONNX-OPT", "9a4c21d8f724176b0a7edaaed36303044451886e"
BASE = "Qwen/Qwen3.5-0.8B"
RUN = "kilic-eye-v1"
OUT = pathlib.Path(f"/vol/onnx/{RUN}")
SRC_DIR = pathlib.Path("/vol/onnx/source")
REPO = "TUSTResearcher/Kilic-Eye-0.8B-ONNX"
GRAPHS = ("decoder_model_merged", "embed_tokens")
META = ["config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json", "chat_template.jinja",
        "preprocessor_config.json", "processor_config.json"]

image = (modal.Image.debian_slim(python_version="3.12")
         .pip_install("torch", "torchvision", index_url="https://download.pytorch.org/whl/cpu")
         .pip_install("transformers>=5.23.0", "huggingface_hub", "safetensors", "onnx", "onnx-ir", "onnxruntime", "numpy", "pillow", "xgrammar"))
VOL = modal.Volume.from_name("geomodel3d-docling")
SECRETS = [modal.Secret.from_name("huggingface-secret-2")]
app = modal.App("kilic-eye-onnx", image=image)
ENV = {"HF_HOME": "/vol/hf"}
BIG = dict(cpu=8, memory=65536, timeout=3 * 3600, volumes={"/vol": VOL}, secrets=SECRETS, env=ENV)


def onnx_with_data(stem):
    """An ONNX graph of the source repo with its external data files, as real files (onnx refuses external data
    reached through the symbolic links of the Hugging Face cache); returns its local path."""
    from huggingface_hub import snapshot_download
    snapshot_download(SRC, revision=REV, allow_patterns=[f"onnx/{stem}.onnx", f"onnx/{stem}.onnx_data*"], local_dir=str(SRC_DIR))
    return str(SRC_DIR / "onnx" / f"{stem}.onnx")


def torch_state(path_or_repo):
    """The text model's tensors as float32 numpy arrays (exact for bfloat16 checkpoints), keyed by checkpoint name."""
    from huggingface_hub import snapshot_download
    from safetensors import safe_open
    p = pathlib.Path(path_or_repo)
    d = p if p.exists() else pathlib.Path(snapshot_download(path_or_repo, allow_patterns=["*.safetensors", "*.json"]))
    out = {}
    for f in sorted(d.glob("*.safetensors")):
        with safe_open(str(f), "pt") as s:
            for k in s.keys():
                if "visual" in k or k.startswith("mtp"):
                    continue
                out[k] = s.get_tensor(k).float().numpy()
    return out


def _bf16(t):
    import torch
    return torch.from_numpy(t).to(torch.bfloat16).float().numpy()


TRANSFORMS = {
    "id": lambda t, shape: t.reshape(shape),
    "T": lambda t, shape: t.T.reshape(shape) if t.ndim == 2 else None,
    "plus1": lambda t, shape: (1.0 + t).reshape(shape),
    "negexp": lambda t, shape: (-__import__("numpy").exp(t)).reshape(shape),
    # a float32 checkpoint tensor rounded to bfloat16 by the exporter (the gated norm of Gated DeltaNet)
    "bf16": lambda t, shape: _bf16(t).reshape(shape),
}


def find_mapping(inits, state):
    """For each initializer: (torch key, transform) whose result equals it. Candidates must share the layer index
    when the initializer's name carries one; values are compared on a sample first, then in full."""
    import re, numpy as np
    by_size = {}
    for k, v in state.items():
        by_size.setdefault(v.size, []).append(k)
    layer = lambda s: (re.search(r"layers[._](\d+)[._/]", s + "/") or [None, None])[1]
    mapping, unmatched = {}, []
    for name, arr in inits.items():
        if arr.size < 2 or arr.dtype.kind not in "f":
            continue
        cands = by_size.get(arr.size, [])
        li = layer(name)
        if li is not None:
            cands = [k for k in cands if layer(k) == li] or cands
        rng = np.random.default_rng(0); idx = rng.integers(0, arr.size, size=min(256, arr.size))
        flat, hit = arr.reshape(-1), None
        for k in cands:
            for tn, tf in TRANSFORMS.items():
                try:
                    r = tf(state[k], arr.shape)
                except Exception:  # noqa: BLE001
                    continue
                if r is None or not np.allclose(r.reshape(-1)[idx], flat[idx], rtol=1e-5, atol=1e-6):
                    continue
                if np.allclose(r, arr, rtol=1e-5, atol=1e-6):
                    hit = (k, tn); break
            if hit:
                break
        if hit:
            mapping[name] = hit
        else:
            unmatched.append((name, list(arr.shape)))
    return mapping, unmatched


def mapping_of(stem):
    return json.loads((OUT / f"mapping_{stem}.json").read_text())


def quantize(model_path, out_path, gather=False):
    """onnx-community's 4-bit form: MatMulNBits (or GatherBlockQuantized for the embedding), 4 bits, blocks of 32,
    asymmetric (zero points), weights in one external data file next to the graph."""
    import onnx
    from onnxruntime.quantization import QuantFormat
    from onnxruntime.quantization.matmul_nbits_quantizer import DefaultWeightOnlyQuantConfig, MatMulNBitsQuantizer
    m = onnx.load(model_path, load_external_data=True)
    cfg = DefaultWeightOnlyQuantConfig(block_size=32, is_symmetric=False, accuracy_level=None, quant_format=QuantFormat.QOperator,
                                       op_types_to_quantize=("Gather",) if gather else ("MatMul",),
                                       quant_axes=(("Gather", 1),) if gather else (("MatMul", 0),))
    q = MatMulNBitsQuantizer(m, algo_config=cfg)
    q.process()
    out_path = pathlib.Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    for f in (out_path, out_path.with_name(out_path.name + "_data")):
        f.unlink(missing_ok=True)
    onnx.save_model(q.model.model, str(out_path), save_as_external_data=True, all_tensors_to_one_file=True,
                    location=out_path.name + "_data", size_threshold=1024)   # small tensors inline: ONNX Runtime reads shape constants while loading
    return str(out_path)


def weights(path):
    import onnx
    from onnx import numpy_helper
    m = onnx.load(path, load_external_data=True)
    return m, {t.name: numpy_helper.to_array(t) for t in m.graph.initializer}


@app.function(**BIG)
def stage_map() -> dict:
    """Map onnx-community's fp32 weights to the base checkpoint (exact matches only)."""
    import collections
    state = torch_state(BASE)
    report = {}
    OUT.mkdir(parents=True, exist_ok=True)
    for stem in GRAPHS:
        _, inits = weights(onnx_with_data(stem))
        mapping, unmatched = find_mapping(inits, state)
        report[stem] = {"initializers": len(inits), "mapped": len(mapping), "unmatched": unmatched,
                        "transforms": collections.Counter(t for _, t in mapping.values())}
        (OUT / f"mapping_{stem}.json").write_text(json.dumps(mapping, indent=0))
    VOL.commit()
    return report


def q4_blocks(w, variant):
    """4-bit asymmetric block quantisation along the last axis in blocks of 32: returns (q in 0..15, scales, zero
    points). `variant` picks the conventions to test against onnx-community's files: whether the range includes 0,
    and how zero points and values are rounded."""
    import numpy as np
    rows, k = w.shape
    b = w.reshape(rows, k // 32, 32).astype(np.float32)
    lo, hi = b.min(-1), b.max(-1)
    if variant["zero_in_range"]:
        lo, hi = np.minimum(lo, 0), np.maximum(hi, 0)
    scale = ((hi - lo) / 15).astype(np.float32)
    safe = np.where(scale == 0, 1, scale).astype(np.float32)
    rnd = (lambda x: np.floor(x + 0.5)) if variant["half_up"] else np.rint
    zp = np.clip(rnd(-lo / safe), 0, 15)
    if variant["q_after_zp"]:
        q = np.clip(rnd(b / safe[..., None] + zp[..., None]), 0, 15)
    else:
        q = np.clip(rnd(b / safe[..., None]) + zp[..., None], 0, 15)
    return q.astype(np.uint8), scale, zp.astype(np.uint8)


def pack4(x):
    """Two 4-bit values per byte along the last axis, the first in the low nibble."""
    import numpy as np
    x = x.reshape(*x.shape[:-1], -1, 2)
    return (x[..., 0] | (x[..., 1] << 4)).astype(np.uint8)


VARIANTS = [{"zero_in_range": z, "half_up": h, "q_after_zp": a} for z in (True, False) for h in (False, True) for a in (False, True)]


def quant_plan(fp32_path, q4_path):
    """For each 4-bit tensor of onnx-community's q4 graph, the fp32 weight it was made from (by node name) and the
    shapes of its quantised value, scale and zero-point tensors."""
    import onnx
    f = onnx.load(fp32_path, load_external_data=False); q = onnx.load(q4_path, load_external_data=False)
    # node names differ between the two graphs; tensor names line up: "x_weight_quant" is the 4-bit form of "x.weight"
    fnames = {t.name.replace(".", "_"): t.name for t in f.graph.initializer}
    wname = lambda qn: fnames.get((qn[:-len("_quant")] if qn.endswith("_quant") else qn).replace(".", "_"))
    plan = []
    for n in q.graph.node:
        if n.op_type == "MatMulNBits":
            plan.append({"kind": "matmul", "node": n.name, "weight": wname(n.input[1]), "q": n.input[1], "scales": n.input[2], "zp": n.input[3]})
        elif n.op_type == "GatherBlockQuantized":
            plan.append({"kind": "gather", "node": n.name, "weight": wname(n.input[0]), "q": n.input[0], "scales": n.input[2], "zp": n.input[3]})
    missing = [p["q"] for p in plan if p["weight"] is None]
    if missing:
        raise ValueError(f"no fp32 weight for {len(missing)} 4-bit tensors, e.g. {missing[:3]}")
    return plan


def quantize_like(kind, w, variant, shapes):
    """Kilic-Eye's (or the base model's) fp32 weight in onnx-community's 4-bit tensors: MatMulNBits stores the
    transposed weight [N, K] as [N, K/32, 16] packed values, scales and packed zero points; GatherBlockQuantized
    stores the embedding [V, H] as [V, H/2] packed values, [V, H/32] scales and packed zero points."""
    import numpy as np
    m = w.T if kind == "matmul" else w
    q, sc, zp = q4_blocks(m, variant)
    rows = m.shape[0]
    qv = pack4(q.reshape(rows, -1)).reshape(shapes["q"])
    zpv = pack4(np.concatenate([zp, np.zeros((rows, zp.shape[1] % 2), np.uint8)], 1) if zp.shape[1] % 2 else zp).reshape(shapes["zp"])
    return qv, sc.reshape(shapes["scales"]).astype(np.float32), zpv


@app.function(**BIG)
def stage_quant_exact() -> dict:
    """Find the conventions that reproduce onnx-community's q4 tensors exactly from their fp32 weights."""
    import numpy as np
    from huggingface_hub import snapshot_download
    snapshot_download(SRC, revision=REV, allow_patterns=[f"onnx/{s}_q4.onnx*" for s in GRAPHS], local_dir=str(SRC_DIR))
    report = {}
    for stem in GRAPHS:
        _, fw = weights(onnx_with_data(stem))
        _, qw = weights(str(SRC_DIR / "onnx" / f"{stem}_q4.onnx"))
        plan = quant_plan(onnx_with_data(stem), str(SRC_DIR / "onnx" / f"{stem}_q4.onnx"))
        tested = {}
        for v in VARIANTS:
            exact = 0
            for p in plan:
                shapes = {k: qw[p[k]].shape for k in ("q", "scales", "zp")}
                qv, sc, zp = quantize_like(p["kind"], fw[p["weight"]], v, shapes)
                exact += int(np.array_equal(qv, qw[p["q"]]) and np.array_equal(sc, qw[p["scales"]]) and np.array_equal(zp, qw[p["zp"]]))
            tested[json.dumps(v)] = f"{exact}/{len(plan)}"
            if exact == len(plan):
                break
        report[stem] = {"tensors": len(plan), "unmapped": [p["node"] for p in plan if not p["weight"]][:5], "variants": tested}
        exact = [k for k, r in tested.items() if r == f"{len(plan)}/{len(plan)}"]
        report[stem]["exact"] = exact[0] if exact else None
    found = {report[s]["exact"] for s in GRAPHS}
    if len(found) == 1 and None not in found:
        OUT.mkdir(parents=True, exist_ok=True); (OUT / "q4_variant.json").write_text(found.pop()); VOL.commit()
    return report


@app.function(**BIG)
def stage_quant_diff() -> dict:
    """Which of onnx-community's 4-bit tensors the found conventions do not reproduce, and how they differ."""
    import numpy as np
    v = {"zero_in_range": True, "half_up": False, "q_after_zp": True}
    stem = "decoder_model_merged"
    _, fw = weights(onnx_with_data(stem))
    q4 = str(SRC_DIR / "onnx" / f"{stem}_q4.onnx")
    _, qw = weights(q4)
    out = []
    for p in quant_plan(onnx_with_data(stem), q4):
        shapes = {k: qw[p[k]].shape for k in ("q", "scales", "zp")}
        qv, sc, zp = quantize_like(p["kind"], fw[p["weight"]], v, shapes)
        same = {k: bool(np.array_equal(a, qw[p[k]])) for k, a in (("q", qv), ("scales", sc), ("zp", zp))}
        if not all(same.values()):
            w = fw[p["weight"]]
            out.append({"tensor": p["q"], "weight": p["weight"], "fp32_shape": list(w.shape), "same": same,
                        "q_bytes_differing": float(np.mean(qv != qw[p["q"]])), "scales_max_rel": float(np.max(np.abs(sc - qw[p["scales"]]) / (np.abs(qw[p["scales"]]) + 1e-12))),
                        "theirs_scales_dtype": str(qw[p["scales"]].dtype), "w_dtype": str(w.dtype),
                        "w_is_bf16_exact": bool(np.array_equal(w, _bf16(w)))})
    return {"differing": out}


@app.function(**BIG)
def stage_quant() -> dict:
    """Quantise onnx-community's own fp32 graphs and compare every 4-bit weight with their q4 files."""
    import numpy as np
    from huggingface_hub import snapshot_download
    snapshot_download(SRC, revision=REV, allow_patterns=[f"onnx/{s}_q4.onnx*" for s in GRAPHS], local_dir=str(SRC_DIR))
    report = {}
    for stem in GRAPHS:
        ours = quantize(onnx_with_data(stem), f"/tmp/quant/{stem}_q4.onnx", gather=stem == "embed_tokens")
        _, a = weights(ours)
        _, b = weights(str(SRC_DIR / "onnx" / f"{stem}_q4.onnx"))
        # ONNX Runtime's quantiser names its tensors "x.weight_Q4 / _scales / _zero_points", onnx-community's tool
        # "x_weight_quant / _scales / _zp": compare the same weights under one naming
        norm = lambda n: n.replace(".", "_").replace("_Q4", "_quant").replace("_zero_points", "_zp")
        a = {norm(n): v for n, v in a.items()}; b = {norm(n): v for n, v in b.items()}
        common = sorted(set(a) & set(b))
        same = [n for n in common if a[n].shape == b[n].shape and np.array_equal(a[n], b[n])]
        diff = [(n, list(a[n].shape), list(b[n].shape), float(np.abs(a[n].astype(np.float64) - b[n].astype(np.float64)).max()) if a[n].shape == b[n].shape else None)
                for n in common if n not in same]
        report[stem] = {"ours": len(a), "theirs": len(b), "common": len(common), "identical": len(same),
                        "only_ours": sorted(set(a) - set(b))[:10], "only_theirs": sorted(set(b) - set(a))[:10], "different": diff[:12]}
    return report


@app.function(**BIG)
def stage_build(variant: str = "", run: str = RUN) -> dict:
    """Kilic-Eye's weights in onnx-community's graphs: the fp32 graphs (for the check), and their own q4 graphs with
    every weight replaced by name, the 4-bit tensors made with the conventions that reproduce theirs exactly."""
    import shutil, onnx, numpy as np
    from onnx import numpy_helper
    from huggingface_hub import hf_hub_download, snapshot_download
    output = pathlib.Path("/vol/onnx") / run
    output.mkdir(parents=True, exist_ok=True)
    if run != RUN:
        for source in ("schema.json","system_prompt.txt"):
            shutil.copy(OUT / source, output / source)
    snapshot_download(SRC, revision=REV, allow_patterns=[f"onnx/{s}_q4.onnx*" for s in GRAPHS], local_dir=str(SRC_DIR))
    v = json.loads(variant) if variant else json.loads((output / "q4_variant.json").read_text())
    state = torch_state(f"/vol/runs/{run}/final")
    report = {}
    for stem in GRAPHS:
        mapping = mapping_of(stem)
        m, inits = weights(onnx_with_data(stem))
        kilic = {}
        for t in m.graph.initializer:
            if t.name in mapping:
                k, tn = mapping[t.name]
                kilic[t.name] = TRANSFORMS[tn](state[k], tuple(t.dims)).astype(inits[t.name].dtype)
                t.CopyFrom(numpy_helper.from_array(kilic[t.name], t.name))
        fp32 = output / "fp32" / f"{stem}.onnx"; fp32.parent.mkdir(parents=True, exist_ok=True)
        for f in fp32.parent.glob(f"{stem}.onnx*"):
            f.unlink()
        onnx.save_model(m, str(fp32), save_as_external_data=True, all_tensors_to_one_file=True, location=f"{stem}.onnx_data", size_threshold=1024)   # small tensors inline: ONNX Runtime reads shape constants while loading
        del m
        q4_src = str(SRC_DIR / "onnx" / f"{stem}_q4.onnx")
        plan = quant_plan(onnx_with_data(stem), q4_src)
        qm, qw = weights(q4_src)
        new = {}
        for p in plan:
            shapes = {k: qw[p[k]].shape for k in ("q", "scales", "zp")}
            new[p["q"]], new[p["scales"]], new[p["zp"]] = quantize_like(p["kind"], kilic[p["weight"]], v, shapes)
        for name, arr in kilic.items():   # weights the q4 graph keeps in float (norms, convolutions, decay rates)
            if name in qw and name not in new:
                new[name] = arr
        replaced = 0
        for t in qm.graph.initializer:
            if t.name in new:
                assert new[t.name].shape == qw[t.name].shape and new[t.name].dtype == qw[t.name].dtype, t.name
                t.CopyFrom(numpy_helper.from_array(new[t.name], t.name)); replaced += 1
        q4 = output / "onnx" / f"{stem}_q4.onnx"; q4.parent.mkdir(parents=True, exist_ok=True)
        for f in q4.parent.glob(f"{stem}_q4.onnx*"):
            f.unlink()
        onnx.save_model(qm, str(q4), save_as_external_data=True, all_tensors_to_one_file=True, location=f"{stem}_q4.onnx_data", size_threshold=1024)   # small tensors inline: ONNX Runtime reads shape constants while loading
        float_left = sorted(n for n, a in qw.items() if a.dtype.kind == "f" and a.size > 1 and n not in new)
        report[stem] = {"q4_tensors": len(plan), "replaced": replaced, "float_kept_from_source": float_left[:6],
                        "q4_bytes": sum(f.stat().st_size for f in q4.parent.glob(f"{stem}_q4.onnx*"))}
    for name in META:
        shutil.copy(hf_hub_download(SRC, name, revision=REV), output / name)
    gc = json.loads((output / "generation_config.json").read_text())
    gc.update({"do_sample": False, "eos_token_id": [248046, 248044], "pad_token_id": 248044})
    for k in ("temperature", "top_k", "top_p"):
        gc.pop(k, None)
    (output / "generation_config.json").write_text(json.dumps(gc, indent=2))
    (output/"build-report.json").write_text(json.dumps(report))
    VOL.commit()
    return report


def ort_greedy(embed_path, dec_path, ids, n):
    """Greedy decoding with the exported graphs, as Transformers.js feeds them: embeddings, a position for each of the
    three rotary sections, and the recurrent, convolution and key/value states carried from step to step."""
    import numpy as np, onnxruntime as ort
    so = ort.SessionOptions(); so.intra_op_num_threads = 8
    se = ort.InferenceSession(embed_path, so, providers=["CPUExecutionProvider"])
    sd = ort.InferenceSession(dec_path, so, providers=["CPUExecutionProvider"])
    state = {}
    for i in sd.get_inputs():
        if i.name.startswith("past_conv"):
            state[i.name] = np.zeros((1, 6144, 3), np.float32)
        elif i.name.startswith("past_recurrent"):
            state[i.name] = np.zeros((1, 16, 128, 128), np.float32)
        elif i.name.startswith("past_key_values"):
            state[i.name] = np.zeros((1, 2, 0, 256), np.float32)
    outs_names = [o.name for o in sd.get_outputs()]
    back = lambda o: o.replace("present_conv", "past_conv").replace("present_recurrent", "past_recurrent").replace("present.", "past_key_values.")
    total, cur, out = 0, list(ids), []
    for _ in range(n):
        emb = se.run(None, {"input_ids": np.array([cur], np.int64)})[0]
        seq = len(cur)
        pos = np.tile(np.arange(total, total + seq, dtype=np.int64)[None, None, :], (3, 1, 1))
        feeds = {"inputs_embeds": emb, "attention_mask": np.ones((1, total + seq), np.int64), "position_ids": pos,
                 "num_logits_to_keep": np.array(1, np.int64), **state}
        res = sd.run(None, feeds)
        for name, val in zip(outs_names[1:], res[1:]):
            state[back(name)] = val
        total += seq
        nxt = int(np.argmax(res[0][0, -1]))
        out.append(nxt); cur = [nxt]
        if nxt in (248046, 248044):
            break
    return out


@app.function(**BIG)
def stage_check(n_tokens: int = 160, logs_only: bool = False) -> dict:
    """Greedy tokens of the ONNX graphs (fp32 and q4) against PyTorch on synthetic logs never used in training."""
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor
    import sys; sys.path.insert(0, "/root")
    proc = AutoProcessor.from_pretrained(BASE)
    model = AutoModelForImageTextToText.from_pretrained(f"/vol/runs/{RUN}/final", dtype=torch.float32).eval()
    rows = [json.loads(l) for l in sorted(pathlib.Path("/vol/train/v1").glob("*.jsonl"))[-1].read_text().splitlines() if l.strip()]
    rows = [r for r in rows if "error" not in r and len(r["input"]) < 3500][:2]
    if logs_only:   # the held-out logs (long answers), without making the reference again
        rows = extra_rows()
    system = (pathlib.Path(f"/vol/hf-publish/{RUN}/system_prompt.txt")).read_text()
    intro = "Document text (from the PDF's text or OCR; each line placed where it is on the page)"
    out = []
    for r in rows:
        msgs = [{"role": "system", "content": [{"type": "text", "text": system}]},
                {"role": "user", "content": [{"type": "text", "text": intro + ":\n\n" + r["input"] + "\n\nReturn the boreholes as JSON."}]}]
        inp = proc.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt", enable_thinking=False)
        ids = inp["input_ids"][0].tolist()
        with torch.inference_mode():
            pt = model.generate(**inp, max_new_tokens=n_tokens, do_sample=False, eos_token_id=[248046, 248044])[0, len(ids):].tolist()
        res = {"family": r["facts"]["family"], "prompt_tokens": len(ids), "pytorch": len(pt)}
        for kind, emb, dec in (("fp32", OUT / "fp32" / "embed_tokens.onnx", OUT / "fp32" / "decoder_model_merged.onnx"),
                               ("q4", OUT / "onnx" / "embed_tokens_q4.onnx", OUT / "onnx" / "decoder_model_merged_q4.onnx")):
            ox = ort_greedy(str(emb), str(dec), ids, n_tokens)
            agree = next((i for i, (a, b) in enumerate(zip(pt, ox)) if a != b), min(len(pt), len(ox)))
            res[kind] = {"tokens": len(ox), "same_prefix": agree, "identical": ox == pt[:len(ox)] and len(ox) == len(pt),
                         "text_first_diff": proc.tokenizer.decode(ox[max(0, agree - 8):agree + 8]) if agree < len(pt) else ""}
        res["pytorch_text"] = proc.tokenizer.decode(pt[:60])
        out.append(res)
    if logs_only:
        return {"cases": out}
    # The reference for the JavaScript check: PyTorch's schema-constrained answer for each page, as the app will ask.
    import xgrammar as xgr
    from huggingface_hub import hf_hub_download
    schema = pathlib.Path(hf_hub_download("TUSTResearcher/Kilic-Eye-0.8B", "schema.json")).read_text()
    info = xgr.TokenizerInfo.from_huggingface(proc.tokenizer, vocab_size=model.get_output_embeddings().weight.shape[0])
    grammar = xgr.GrammarCompiler(info).compile_json_schema(schema)
    ref = []
    for k, r in enumerate(rows_ref := [r for r in rows] + extra_rows()):
        msgs = [{"role": "system", "content": [{"type": "text", "text": system}]},
                {"role": "user", "content": [{"type": "text", "text": intro + ":\n\n" + r["input"] + "\n\nReturn the boreholes as JSON."}]}]
        inp = proc.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt", enable_thinking=False)
        with torch.inference_mode():
            g = model.generate(**inp, max_new_tokens=3000, do_sample=False, eos_token_id=[248046, 248044],
                               logits_processor=[xgr.contrib.hf.LogitsProcessor(grammar)])
        ref.append({"id": f"case{k}-{r['facts']['family']}", "document": r["input"],
                    "text": proc.tokenizer.decode(g[0, inp["input_ids"].shape[1]:], skip_special_tokens=True)})
    (OUT / "reference.json").write_text(json.dumps(ref, ensure_ascii=False))
    (OUT / "schema.json").write_text(schema); (OUT / "system_prompt.txt").write_text(system)
    VOL.commit()
    return {"cases": out, "reference_cases": len(ref)}


def extra_rows():
    """Synthetic logs never used in training (seeds from 6,000,000), one per layout family, for the reference."""
    return [json.loads(l) for f in sorted(pathlib.Path("/vol/train/heldout").glob("*.jsonl")) for l in f.read_text().splitlines() if l.strip() and "error" not in l] \
        if pathlib.Path("/vol/train/heldout").exists() else []


node_image = (modal.Image.debian_slim(python_version="3.12").apt_install("curl", "ca-certificates")
              .run_commands("curl -fsSL https://deb.nodesource.com/setup_22.x | bash -", "apt-get install -y nodejs")
              .add_local_file(str(pathlib.Path(__file__).parent / "jscheck" / "package.json"), "/opt/jscheck/package.json", copy=True)
              .env({"ONNXRUNTIME_NODE_INSTALL": "skip"})   # skip optional GPU downloads; the CPU runtime ships in the package
              .run_commands("cd /opt/jscheck && npm install --omit=dev --no-audit --no-fund")
              .add_local_file(str(pathlib.Path(__file__).parent / "jscheck" / "check.mjs"), "/opt/jscheck/check.mjs"))


@app.function(image=node_image, cpu=8, memory=32768, timeout=3600, volumes={"/vol": VOL})
def stage_js() -> dict:
    """The app's Transformers.js and xgrammar's WebAssembly build read the reference pages with the 4-bit export and the
    schema mask; every answer must be valid JSON, and is compared with PyTorch's."""
    import shutil, subprocess
    d = pathlib.Path("/tmp/models/kilic-eye"); (d / "onnx").mkdir(parents=True, exist_ok=True)
    for f in META:
        shutil.copy(OUT / f, d / f)
    for f in (OUT / "onnx").glob("*_q4.onnx*"):
        shutil.copy(f, d / "onnx" / f.name)
    ref = json.loads((OUT / "reference.json").read_text())
    pathlib.Path("/tmp/cases.json").write_text(json.dumps([{"id": r["id"], "document": r["document"]} for r in ref], ensure_ascii=False))
    p = subprocess.run(["node", "/opt/jscheck/check.mjs", str(d), str(OUT / "schema.json"), str(OUT / "system_prompt.txt"), "/tmp/cases.json"],
                       capture_output=True, text=True, cwd="/opt/jscheck")
    rows = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]
    by = {r["id"]: r for r in ref}
    out = []
    for r in rows:
        want = by[r["id"]]["text"]
        same = r["text"] == want
        try:
            a, b = json.loads(r["text"]), json.loads(want)
            fields = sum(1 for k in ("borehole_id", "ground_level", "final_depth", "groundwater_depth", "position_as_printed")
                         if a["boreholes"][:1] and b["boreholes"][:1] and a["boreholes"][0].get(k) == b["boreholes"][0].get(k))
            layers = (len(a["boreholes"][0]["layers"]), len(b["boreholes"][0]["layers"])) if a["boreholes"] and b["boreholes"] else None
        except Exception:  # noqa: BLE001
            fields, layers = None, None
        out.append({"id": r["id"], "valid_json": r["valid_json"], "identical_to_pytorch": same, "header_fields_equal": fields,
                    "layers_js_vs_pytorch": layers, "new_tokens": r["new_tokens"], "seconds": r["seconds"]})
    return {"stderr": p.stderr[-1500:], "returncode": p.returncode, "cases": out}



@app.function(**BIG)
def check_access():
    """Confirm account and artifact availability. Never return secret values."""
    from huggingface_hub import HfApi
    api = HfApi()
    return {"owner":api.whoami()["name"],
            "heads":{r:api.model_info(r).sha for r in (REPO, REPO.removesuffix("-ONNX"))},
            "maps":{g:len(mapping_of(g)) for g in GRAPHS}}


@app.function(image=modal.Image.debian_slim(python_version="3.12"),volumes={"/vol":VOL},timeout=240)
def export_digests():
    """Read the actual runtime graph, weights, tokenizer and prompt on the test volume."""
    import hashlib
    result={}
    for name in (RUN,"kilic-eye-v2-r2"):
        root=pathlib.Path("/vol/onnx")/name
        files=[root/f for f in [*META,"schema.json","system_prompt.txt"]]
        files.extend(sorted((root/"onnx").glob("*_q4.onnx*")))
        result[name]={}
        for path in files:
            with path.open("rb") as fp:
                result[name][path.relative_to(root).as_posix()]=hashlib.file_digest(fp,"sha256").hexdigest()
    return result


@app.function(image=node_image, cpu=4, memory=10240, timeout=2400, max_containers=8, volumes={"/vol":VOL})
def js_batch(run: str, cases: list) -> list:
    """Run the app's actual masked decoder on text, keeping answers separate from the prompts."""
    import subprocess, shutil, tempfile
    src = pathlib.Path("/vol/onnx") / run
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        dest = root / "model"
        (dest/"onnx").mkdir(parents=True)
        for name in META:
            shutil.copy(src/name, dest/name)
        for f in (src/"onnx").glob("*_q4.onnx*"):
            shutil.copy(f, dest/"onnx"/f.name)
        path = root/"cases.json"
        path.write_text(json.dumps([{"id":c["id"],"document":c["document"]} for c in cases], ensure_ascii=False))
        p = subprocess.run(["node","/opt/jscheck/check.mjs",str(dest),str(src/"schema.json"),
                            str(src/"system_prompt.txt"),str(path)], cwd="/opt/jscheck",capture_output=True,text=True)
        if p.returncode:
            raise RuntimeError(p.stderr[-1800:])
        rows=[json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
        if [r["id"] for r in rows]!=[c["id"] for c in cases]:
            raise RuntimeError("Incomplete JS batch")
        return rows

@app.function(**BIG)
def stage_upload(private: bool = False) -> dict:
    """The ONNX folder (q4 graphs, configs, tokenizer, prompt, schema, card) to a public Hugging Face repo (owner 12-09)."""
    from huggingface_hub import HfApi
    api = HfApi()
    card = OUT / "README.md"
    card.write_text(CARD)
    api.create_repo(REPO, exist_ok=True, private=private)
    api.upload_folder(folder_path=str(OUT), repo_id=REPO, allow_patterns=["onnx/*_q4.onnx*", *META, "README.md", "schema.json", "system_prompt.txt"],
                      commit_message=f"Kilic-Eye {RUN} in ONNX (q4) for Transformers.js / WebGPU")
    info = api.model_info(REPO, files_metadata=True)
    return {"repo": f"https://huggingface.co/{REPO}", "private": info.private, "revision": info.sha,
            "files": sorted((s.rfilename, s.size) for s in info.siblings)}


CARD = """---
license: apache-2.0
base_model: TUSTResearcher/Kilic-Eye-0.8B
base_model_relation: quantized
library_name: transformers.js
pipeline_tag: text-generation
tags:
- onnx
- webgpu
- borehole-log
- geotechnical-engineering
- information-extraction
- structured-output
---

# Kilic-Eye 0.8B (ONNX, 4-bit) for the browser

[Kilic-Eye 0.8B](https://huggingface.co/TUSTResearcher/Kilic-Eye-0.8B) in ONNX for
[Transformers.js](https://huggingface.co/docs/transformers.js) on WebGPU, as used by
[GeoModel3D](https://github.com/kilickursat/GeoModel3D). It reads the text of a borehole log page and writes the
boreholes as JSON in the [schema](https://huggingface.co/TUSTResearcher/Kilic-Eye-0.8B/blob/main/schema.json).

- **Layout:** the same graphs as [onnx-community/Qwen3.5-0.8B-ONNX-OPT](https://huggingface.co/onnx-community/Qwen3.5-0.8B-ONNX-OPT),
  with Kilic-Eye's weights: `embed_tokens_q4` and `decoder_model_merged_q4` (4-bit, blocks of 32, with zero points).
  Text only: the vision encoder is not included.
- **Use:** `Qwen3_5ForCausalLM.from_pretrained(repo, {dtype: {embed_tokens: "q4", decoder_model_merged: "q4"}, device: "webgpu"})`,
  greedy decoding, the system prompt of the main model, and a JSON-schema constraint on the logits.
- **Checks** (GeoModel3D repository, `experiments/qwen-logs/onnx_export.py`):
  - every weight of the graphs maps exactly to the PyTorch checkpoint; the fp32 export gives PyTorch's tokens exactly
    (5 held-out synthetic logs, 400 tokens each);
  - the 4-bit tensors are made as onnx-community makes theirs (the embedding and 186 of 187 decoder tensors of their
    Qwen3.5-0.8B export reproduced bit for bit); the 4-bit model gives PyTorch's tokens for 400 tokens on 3 of the 5
    logs, and on the other 2 departs inside a layer description (at tokens 268 and 238);
  - with Transformers.js 4.3.2 and xgrammar's WebAssembly build (as in GeoModel3D), all 7 test pages (5 logs, 2 pages
    that are not logs) give valid JSON in the schema, 5 of them identical to PyTorch's answer and the other 2 with the
    same header fields and number of layers.

Every value must be checked by a person; see the main model card for the benchmark and limitations.

## Acknowledgements
- Base model: [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) by the Qwen team (Apache-2.0).
- ONNX graphs: [onnx-community/Qwen3.5-0.8B-ONNX-OPT](https://huggingface.co/onnx-community/Qwen3.5-0.8B-ONNX-OPT) (Apache-2.0).
- [ONNX Runtime](https://onnxruntime.ai) for 4-bit quantisation.
"""


# The conventions that reproduce onnx-community's q4 tensors: the embedding and 186 of the decoder's 187 bit for bit; the
# 187th (layer 0 in_proj_qkv) differs in 0.17 % of its bytes where their source values differ, not by convention.
Q4_VARIANT = {"zero_in_range": True, "half_up": False, "q_after_zp": True}


@app.local_entrypoint()
def main(stage: str = "map", run: str = RUN):
    if not __import__("re").fullmatch(r"kilic-eye-v[1-9][0-9]*(?:-r[1-9][0-9]*)?",run):
        raise ValueError("Use a versioned Kilic-Eye run name")
    if run != RUN and stage not in {"build","suite","international","documents"}:
        raise ValueError("Only build and suite support candidate runs. No candidate can be uploaded here.")
    if stage == "access":
        print(check_access.remote())
        return
    if stage=="digests":
        cache=pathlib.Path(__file__).resolve().parents[2]/".cache"
        data=export_digests.remote()
        (cache/"kilic-r2"/"export-hashes.json").write_text(json.dumps(data,indent=1),encoding="utf-8")
        ref=json.loads((cache/"kilic-eye-review"/"artifacts.json").read_bytes())["onnx"]
        diff=[f for f,d in data[RUN].items() if d!=ref["files"][f]["sha256"]]
        print("v1",ref["revision"],len(data[RUN]),"files, differences",diff)
        return
    if stage in ("suite","international","documents"):
        import hashlib
        here=pathlib.Path(__file__).resolve().parent
        out=here.parents[1]/".cache"/("kilic-v2" if stage=="suite" else "kilic-r2")
        if stage=="documents":
            cases=json.loads((out/"documents.json").read_bytes())
        else:
            cases = json.loads((here/"regression.json").read_text(encoding="utf-8"))
            if stage=="international":
                from international import suite
                cases+=suite()
        if len({r["id"] for r in cases})!=len(cases):
            raise ValueError("Duplicate case id")
        # Never pass labels or descriptions to a model worker.
        cases=[dict(id=c["id"],document=c["document"]) for c in cases]
        hashes={c["id"]:hashlib.sha256(c["document"].encode()).hexdigest() for c in cases}
        path=out/(f"{run}-q4.json" if stage=="suite" else f"{run}-{stage}-q4.json")
        rows=[]
        if stage!="suite" and path.exists():
            rows=json.loads(path.read_bytes())
            if any(hashes.get(r["id"])!=r["input_sha256"] for r in rows):
                raise ValueError("Evaluation inputs changed. Use a new benchmark directory.")
            complete={r["id"] for r in rows}
            cases=[c for c in cases if c["id"] not in complete]
        if not cases:
            print("Complete",len(rows))
            return
        batches = [cases[i::8] for i in range(8) if cases[i::8]]
        out.mkdir(exist_ok=True, parents=True)
        for result in js_batch.map([run]*len(batches),batches,order_outputs=False):
            for r in result:
                r["input_sha256"]=hashes[r["id"]]
            rows.extend(result)
            print(run, len(rows), "of",len(hashes), flush=True)
            path.write_text(json.dumps(rows, ensure_ascii=False),encoding="utf-8")
        return
    if stage == "check-logs":
        print(json.dumps(stage_check.remote(n_tokens=400, logs_only=True), indent=1, default=str, ensure_ascii=False)); return
    if stage == "build":
        print(json.dumps(stage_build.remote(variant=json.dumps(Q4_VARIANT), run=run), indent=1, default=str)); return
    fn = {"map": stage_map, "quant": stage_quant, "build": stage_build, "check": stage_check, "js": stage_js, "upload": stage_upload, "quant-exact": stage_quant_exact, "quant-diff": stage_quant_diff}[stage]
    print(json.dumps(fn.remote(), indent=1, default=str, ensure_ascii=False))
