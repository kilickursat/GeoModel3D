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
    stage upload    the ONNX repo TUSTResearcher/Kilic-Eye-0.8B-ONNX (private)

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
         .pip_install("transformers>=5.23.0", "huggingface_hub", "safetensors", "onnx", "onnxruntime", "numpy", "pillow"))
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
                    location=out_path.name + "_data", size_threshold=0)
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
        common = sorted(set(a) & set(b))
        same = [n for n in common if a[n].shape == b[n].shape and np.array_equal(a[n], b[n])]
        diff = [(n, list(a[n].shape), list(b[n].shape), float(np.abs(a[n].astype(np.float64) - b[n].astype(np.float64)).max()) if a[n].shape == b[n].shape else None)
                for n in common if n not in same]
        report[stem] = {"ours": len(a), "theirs": len(b), "common": len(common), "identical": len(same),
                        "only_ours": sorted(set(a) - set(b))[:10], "only_theirs": sorted(set(b) - set(a))[:10], "different": diff[:12]}
    return report


@app.function(**BIG)
def stage_build() -> dict:
    """Kilic-Eye's weights in onnx-community's fp32 graphs (same mapping), then the same 4-bit quantisation."""
    import shutil, onnx
    from onnx import numpy_helper
    from huggingface_hub import hf_hub_download
    state = torch_state(f"/vol/runs/{RUN}/final")
    report = {}
    for stem in GRAPHS:
        m, inits = weights(onnx_with_data(stem))
        mapping = mapping_of(stem)
        replaced = 0
        for t in m.graph.initializer:
            if t.name in mapping:
                k, tn = mapping[t.name]
                arr = TRANSFORMS[tn](state[k], tuple(t.dims)).astype(inits[t.name].dtype)
                t.CopyFrom(numpy_helper.from_array(arr, t.name)); replaced += 1
        fp32 = OUT / "fp32" / f"{stem}.onnx"; fp32.parent.mkdir(parents=True, exist_ok=True)
        for f in fp32.parent.glob(f"{stem}.onnx*"):
            f.unlink()
        onnx.save_model(m, str(fp32), save_as_external_data=True, all_tensors_to_one_file=True, location=f"{stem}.onnx_data", size_threshold=0)
        q4 = quantize(str(fp32), str(OUT / "onnx" / f"{stem}_q4.onnx"), gather=stem == "embed_tokens")
        report[stem] = {"replaced": replaced, "mapped": len(mapping), "q4": q4,
                        "q4_bytes": sum(f.stat().st_size for f in (OUT / "onnx").glob(f"{stem}_q4.onnx*"))}
    for name in META:
        shutil.copy(hf_hub_download(SRC, name, revision=REV), OUT / name)
    gc = json.loads((OUT / "generation_config.json").read_text())
    gc.update({"do_sample": False, "eos_token_id": [248046, 248044], "pad_token_id": 248044})
    for k in ("temperature", "top_k", "top_p"):
        gc.pop(k, None)
    (OUT / "generation_config.json").write_text(json.dumps(gc, indent=2))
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
def stage_check(n_tokens: int = 160) -> dict:
    """Greedy tokens of the ONNX graphs (fp32 and q4) against PyTorch on synthetic logs never used in training."""
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor
    import sys; sys.path.insert(0, "/root")
    proc = AutoProcessor.from_pretrained(BASE)
    model = AutoModelForImageTextToText.from_pretrained(f"/vol/runs/{RUN}/final", dtype=torch.float32).eval()
    rows = [json.loads(l) for l in sorted(pathlib.Path("/vol/train/v1").glob("*.jsonl"))[-1].read_text().splitlines() if l.strip()]
    rows = [r for r in rows if "error" not in r and len(r["input"]) < 3500][:2]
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
    return {"cases": out}


@app.function(**BIG)
def stage_upload(private: bool = True) -> dict:
    """The ONNX folder (q4 graphs, configs, tokenizer, card) to a private Hugging Face repo."""
    from huggingface_hub import HfApi
    api = HfApi()
    card = OUT / "README.md"
    card.write_text(CARD)
    api.create_repo(REPO, exist_ok=True, private=private)
    api.upload_folder(folder_path=str(OUT), repo_id=REPO, allow_patterns=["onnx/*_q4.onnx*", *META, "README.md"],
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
- **Checks:** the export was verified against the PyTorch model token by token (see the GeoModel3D repository,
  `experiments/qwen-logs/onnx_export.py`).

Every value must be checked by a person; see the main model card for the benchmark and limitations.

## Acknowledgements
- Base model: [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) by the Qwen team (Apache-2.0).
- ONNX graphs: [onnx-community/Qwen3.5-0.8B-ONNX-OPT](https://huggingface.co/onnx-community/Qwen3.5-0.8B-ONNX-OPT) (Apache-2.0).
- [ONNX Runtime](https://onnxruntime.ai) for 4-bit quantisation.
"""


@app.local_entrypoint()
def main(stage: str = "map"):
    fn = {"map": stage_map, "quant": stage_quant, "build": stage_build, "check": stage_check, "upload": stage_upload}[stage]
    print(json.dumps(fn.remote(), indent=1, default=str, ensure_ascii=False))
