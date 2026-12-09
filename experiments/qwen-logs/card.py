"""The Hugging Face model card and figures for Kilic-Eye, built from saved results only: the training log, and the
benchmark results of the base model and of the fine-tuned one on the same real logs. Nothing here is typed by hand
but the text: every number comes from the files it is given."""
import json

GITHUB = "https://github.com/kilickursat/GeoModel3D"
CODE_REF = "main"   # the branch with this code
APP_URL = "https://kilickursat.github.io/GeoModel3D/"
BLUE, GREY, INK, MUTED = "#0072B2", "#9A9A9A", "#222222", "#666666"  # Okabe–Ito blue, a neutral grey


def frac(s):
    a, b = s.split("/")
    return int(a), int(b)


def rows(summary, group, ref=None):
    """Per field: (label, right, out of) for one group of the benchmark summary (app summarise()). Both models are
    scored on the same cases: a reading that failed (no valid JSON) counts as wrong, so it stays in the total, and the
    boundary and SPT totals come from `ref`, a run of the same cases where every one was scored (same answer key)."""
    g, r = summary[group], (ref or summary)[group]
    n = g["boreholes"] + g.get("errors", 0)
    if ref is not None and (r["boreholes"] + r.get("errors", 0) != n or r.get("errors", 0)):
        raise ValueError("both runs must cover the same cases, and the reference run must have scored every one")
    out = [("Borehole name", g["id"], n), ("Position (coordinates)", g["position"], n), ("Ground level", g["ground"], n),
           ("Final depth", g["final"], n)]
    out += [("Layer boundaries", frac(g["boundaries_found"])[0], frac(r["boundaries_found"])[1]),
            ("SPT N values", frac(g["spt_right"])[0], frac(r["spt_right"])[1])]
    return out


def bar_chart(base, tuned, group, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rb, rt = rows(base, group, ref=tuned), rows(tuned, group, ref=tuned)
    labels = [r[0] for r in rb]
    pb = [100 * r[1] / r[2] if r[2] else 0 for r in rb]
    pt = [100 * r[1] / r[2] if r[2] else 0 for r in rt]
    fig, ax = plt.subplots(figsize=(7.2, 3.9), dpi=200)
    y = range(len(labels))
    h = 0.36
    ax.barh([i + h / 2 for i in y], pb, height=h, color=GREY, label="Qwen3.5-0.8B (base)")
    ax.barh([i - h / 2 for i in y], pt, height=h, color=BLUE, label="Kilic-Eye 0.8B")
    for i in y:
        ax.text(pb[i] + 1, i + h / 2, f"{pb[i]:.0f}%", va="center", fontsize=7, color=MUTED)
        ax.text(pt[i] + 1, i - h / 2, f"{pt[i]:.0f}%", va="center", fontsize=7, color=INK, fontweight="bold")
    ax.set_yticks(list(y), labels, fontsize=8, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 108)
    ax.set_xlabel("Right, % of the answer key", fontsize=8, color=MUTED)
    ax.tick_params(axis="x", labelsize=7, colors=MUTED)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#CCCCCC"); ax.spines["bottom"].set_color("#CCCCCC")
    ax.grid(axis="x", color="#EEEEEE", linewidth=0.6); ax.set_axisbelow(True)
    ax.legend(fontsize=7.5, frameon=False, loc="lower right")
    ax.set_title(title, fontsize=9.5, color=INK, loc="left")
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def loss_chart(log, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.4, 3.0), dpi=200)
    ax.plot([r["examples"] for r in log], [r["loss"] for r in log], color=BLUE, linewidth=1.6)
    ax.set_xlabel("Training examples seen", fontsize=8, color=MUTED); ax.set_ylabel("Loss on the answer", fontsize=8, color=MUTED)
    ax.tick_params(labelsize=7, colors=MUTED)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(color="#EEEEEE", linewidth=0.6); ax.set_axisbelow(True)
    ax.set_title("Kilic-Eye 0.8B fine-tuning", fontsize=9.5, color=INK, loc="left")
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def pipeline_chart(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    steps = [("PDF or scan", "borehole log page"), ("Page text", "PDF text layer,\nor PP-OCRv6 for scans"),
             ("Kilic-Eye 0.8B", "JSON-schema\nconstrained decoding"), ("Validation", "every number found on the page,\ndepths, positions"),
             ("3-D ground model", "validated records, or\nflagged for review")]
    fig, ax = plt.subplots(figsize=(9.6, 2.0), dpi=200)
    ax.set_xlim(0, 10); ax.set_ylim(0, 2); ax.axis("off")
    for k, (head, sub) in enumerate(steps):
        x = 0.15 + k * 2.0
        hl = k == 2
        ax.add_patch(FancyBboxPatch((x, 0.35), 1.7, 1.3, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    facecolor=BLUE if hl else "#F2F5F8", edgecolor=BLUE if hl else "#C9D3DD", linewidth=1))
        ax.text(x + 0.85, 1.28, head, ha="center", va="center", fontsize=9, fontweight="bold", color="white" if hl else INK)
        ax.text(x + 0.85, 0.78, sub, ha="center", va="center", fontsize=6.6, color="white" if hl else MUTED)
        if k < len(steps) - 1:
            ax.annotate("", xy=(x + 2.0, 1.0), xytext=(x + 1.72, 1.0), arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1))
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "–"


def readme(repo, run, train_info, base, tuned, families, n_train):
    """The model card. `base`, `tuned`: benchmark summaries (all / seen / unseen); `train_info`: train() result."""
    def table(group):
        rb, rt = rows(base, group, ref=tuned), rows(tuned, group, ref=tuned)
        lines = ["| Field | Qwen3.5-0.8B (base) | **Kilic-Eye 0.8B** |", "|---|---|---|"]
        for (lab, b, n), (_, t, m) in zip(rb, rt):
            lines.append(f"| {lab} | {b}/{n} ({pct(b, n)}) | **{t}/{m} ({pct(t, m)})** |")
        return "\n".join(lines)
    a = tuned["all"]
    # Absolute "resolve" links: a relative link to a file stored in Git LFS renders as its pointer text, not the image.
    FIG = f"https://huggingface.co/{repo}/resolve/main/figures"
    tags = ["geotechnical-engineering", "borehole-log", "boring-log", "geology", "civil-engineering", "ground-model",
            "document-ai", "information-extraction", "structured-output", "json-schema", "ocr", "spt", "soil", "webgpu",
            "qwen3.5", "japanese", "turkish", "dutch"]
    front = ["---", "license: apache-2.0", "base_model: Qwen/Qwen3.5-0.8B", "base_model_relation: finetune",
             "library_name: transformers", "pipeline_tag: text-generation",
             "language:", "- en", "- ja", "- tr", "- nl", "tags:"] + [f"- {t}" for t in tags] + ["---", ""]
    body = f"""# Kilic-Eye 0.8B: borehole log reader for 3-D ground models

**Kilic-Eye** reads geotechnical **borehole logs** (boring logs) from PDF reports and scans, and writes them out as
**structured JSON**: borehole name, coordinates and coordinate system, ground level, final depth, groundwater, **soil
and rock layers**, and **SPT N values**. It is a fine-tune of [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B)
made for [**GeoModel3D**]({GITHUB}), an open-source app that builds 3-D ground models from borehole logs in the
browser ([try it]({APP_URL})).

Every company and engineer has their own log layout and language. Instead of rules written for each layout, Kilic-Eye
learns to read any of them into one fixed format. Its training data covers Japanese JACIC 柱状図 forms, Australian
AS 1726 logs with reduced levels, English logs in metres or feet, Dutch and Flemish boorbeschrijvingen, and Turkish
sondaj logları.

![Kilic-Eye architecture]({FIG}/architecture.png)

*Kilic-Eye: a log page's text goes in, a JSON-schema mask constrains every decoding step, and validation checks the result against the page before GeoModel3D builds the 3-D ground model.*

## How it is used

1. **Page text:** a log page is turned into text laid out as on the page. Born-digital PDFs use their own text layer;
   scans use [PP-OCRv6](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx).
2. **Extraction:** Kilic-Eye writes the boreholes as JSON, with decoding constrained to a JSON schema
   ([schema.json](schema.json)), so every answer is valid JSON in that format.
3. **Validation:** every number must be printed on the page; depths must increase; the position must parse. A record
   that fails goes to **manual review** instead of the model.

Kilic-Eye copies values as printed. Arithmetic (a depth from a reduced level, degrees-minutes-seconds to decimal) is
done by the validation code, not the model.

## Model architecture

Kilic-Eye is [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) with every language-model weight fine-tuned,
plus **constrained decoding** on a fixed JSON schema. The figure above shows it in three parts.

- **a. Reading a log.** The page text goes in and JSON comes out; validation then sends each borehole to the 3-D
  model or to manual review. A document that is not a borehole log gets `{{"boreholes": []}}`: Kilic-Eye was trained on
  invoices, letters, code and pages carrying injected instructions, with that answer.
- **b. Inside Kilic-Eye.** A hybrid network: in each group of four layers, three **Gated DeltaNet** layers (linear
  attention with a recurrent state) come before one **Gated Attention** layer (full attention). Each is followed by a
  SwiGLU feed-forward network, and the group repeats six times. The language-model head shares its weights with the
  token embedding. The vision encoder is frozen and not used, because Kilic-Eye reads the page text.
- **c. Constrained decoding.** At every step the model scores all 248,320 tokens. The schema mask
  ([xgrammar](https://github.com/mlc-ai/xgrammar), compiled from [schema.json](schema.json)) sets the score of each
  token that would break the schema to −∞, and the highest allowed token is chosen. After `"depth_unit": "` only `m`
  or `ft` can follow. So every answer is valid JSON in the schema, and the model cannot invent a field or a material
  class. Valid is not the same as right, though, which is why validation follows.

| | Kilic-Eye 0.8B |
|---|---|
| Base | Qwen3.5-0.8B (`Qwen3_5ForConditionalGeneration`) |
| Layers | 24 = 6 × (3 × Gated DeltaNet + 1 × Gated Attention), each with a SwiGLU FFN; RMSNorm and a residual around every block |
| Hidden size / FFN | 1,024 / 3,584 |
| Gated DeltaNet | 16 heads × 128, causal convolution of width 4 |
| Gated Attention | 8 query and 2 key-value heads × 256, rotary positions, sigmoid output gate |
| Vocabulary | 248,320 tokens; embedding tied to the output head |
| Parameters | 853 M in all: 752 M language model (fine-tuned), 101 M vision encoder (frozen, not used) |
| Decoding | greedy, masked at every step by the JSON schema (xgrammar) |
| Input / output | page text laid out as on the page / JSON in [schema.json](schema.json) |

## Benchmark on real public logs

Real borehole logs from open public sources that print their position, scored against hand-made answer keys. None of
them were used in training: Kilic-Eye is trained on synthetic logs only.
- **{a['boreholes']} boreholes:** Japan, Belgium, Australia.
- **Two groups:** "seen" is the reports used while writing GeoModel3D's rule-based reader; "unseen" is the rest.

{table('all')}

Both models are scored on the same {a['boreholes'] + a['errors']} boreholes. A reading that failed (no valid JSON within the token limit) counts as wrong: the base model failed {base['all']['errors']}, Kilic-Eye {a['errors']}.

![Benchmark]({FIG}/benchmark_all.png)

| Group | Boreholes | Position | Layer boundaries | SPT N |
|---|---|---|---|---|
| Seen | {tuned['seen']['boreholes']} | {tuned['seen']['position']}/{tuned['seen']['boreholes']} | {tuned['seen']['boundaries_found']} | {tuned['seen']['spt_right']} |
| Unseen | {tuned['unseen']['boreholes']} | {tuned['unseen']['position']}/{tuned['unseen']['boreholes']} | {tuned['unseen']['boundaries_found']} | {tuned['unseen']['spt_right']} |

Records that pass validation: {a['validated']} of {a['boreholes']}; of those, wrong all the same: {a['validated_and_wrong']} (a layer boundary missed or the position wrong, while every number given is printed on the page).
Median extraction time: {a['extract_seconds_median']} s per borehole on one NVIDIA L40S.

## Training

| | |
|---|---|
| Base model | Qwen3.5-0.8B (Apache-2.0) |
| Method | Full supervised fine-tuning of the language model; vision encoder frozen; loss on the answer only |
| Data | {n_train:,} synthetic log pages ({families}). About 40 % are "hard": thin layers, missing values, spaced-out labels, two sheets. Part are degraded scans read by PP-OCRv6. A value the input does not show is null in the answer |
| Optimiser | AdamW, learning rate 2e-5, cosine schedule, effective batch 16, bf16, max 8,192 tokens |
| Compute | {train_info.get('minutes', '–')} minutes on one NVIDIA H100 ([Modal](https://modal.com)) |

![Training loss]({FIG}/training_loss.png)

The generator, training, evaluation and this card are in the GeoModel3D repository:
[experiments/qwen-logs]({GITHUB}/tree/{CODE_REF}/experiments/qwen-logs).

## Quick start

See [example.py](example.py): it loads Kilic-Eye with 🤗 Transformers, constrains decoding to `schema.json` with
[xgrammar](https://github.com/mlc-ai/xgrammar), and prints the boreholes of one page's text.

## Limitations and safe use

- **Passing validation is not proof.** In the benchmark, {a['validated_and_wrong']} of the {a['validated']} records that passed validation were still wrong: layers split too finely, or SPT values on the wrong rows, with every number taken from the page. Validation catches values that are not on the page and depths out of order, not values copied into the wrong place.
- **Every value must be checked by a person.** Kilic-Eye is a reading aid, not a substitute for an engineer's review.
  Use the validation, and the review of flagged records, before any value enters a ground model or a design.
- **Coordinates are copied as printed.** The datum is often not printed (Japanese latitudes and longitudes usually
  omit it).
- **Trained on synthetic layouts.** Layouts far from them may read worse; the benchmark above is the honest measure.
- **Text in, JSON out.** It reads page text, not images; scans need OCR first.

## Licence

Apache-2.0, like the base model. Kilic-Eye 0.8B is a fine-tune of Qwen3.5-0.8B by the Qwen team (Alibaba Cloud).

## Acknowledgements

- **Base model:** [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) by the Qwen team, Apache-2.0.
- **OCR for scanned logs:** [PP-OCRv6 small](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx) by
  PaddlePaddle, Apache-2.0.
- **Training, decoding and rendering tools:**
  - 🤗 [Transformers](https://github.com/huggingface/transformers) (Apache-2.0);
  - [xgrammar](https://github.com/mlc-ai/xgrammar), for constrained decoding (Apache-2.0);
  - [PDFium](https://pdfium.googlesource.com/pdfium/) through [pypdfium2](https://github.com/pypdfium2-team/pypdfium2);
  - Chromium through [Playwright](https://playwright.dev), to render the synthetic logs;
  - Noto CJK, Liberation and DejaVu fonts.
- **Compute:** [Modal](https://modal.com): training on one NVIDIA H100, benchmark on NVIDIA L40S.
- **Architecture figure:** drawn with [schematic-figure](https://github.com/lgwrightlab/schematic-figure) by Jinchen
  Zhao and Logan Wright (LGW Lab, Yale University), MIT licence; see their post
  ["Automating schematic figure making"](https://lgwrightlab.github.io/schematic-figure/) (2026).
- **Logging practice behind the synthetic layouts:**
  - JACIC electronic delivery borehole logs (Japan);
  - JGS 0051 soil classification;
  - AS 1726 (Australia);
  - BS 5930 (United Kingdom);
  - the TS 1500 soil classification and the JMO report format for ground investigations (Türkiye).

  No document from these standards is reproduced.

## Sources

**Benchmark data.** Public borehole logs under open licences, used only to measure the model, never to train it. They
are not redistributed here.
- Geotechnical Borehole Logging, Department of Transport and Main Roads, State of Queensland, 2016: CC BY 3.0 AU.
- Databank Ondergrond Vlaanderen (DOV), Flemish Government, https://www.dov.vlaanderen.be: Modellicentie Gratis
  Hergebruik.
- 栃木県 県土整備部「ボーリング柱状図」(Tochigi Prefecture, BODIK open data, data.bodik.jp): CC BY 2.1 JP.
- 弘前市「オープンデータひろさき 地質・測量」(Hirosaki City open data): CC BY 4.0.
- 能代市「ボーリング柱状図等」(Noshiro City open data): CC BY.
- 愛媛県「ボーリング柱状図」(Ehime Prefecture open data catalogue): CC BY.

**Training data.** Synthetic: generated by the scripts in the GeoModel3D repository. No real or private report was
used in training.

**Source code.** [github.com/kilickursat/GeoModel3D]({GITHUB}), in `experiments/qwen-logs`:
- the generator, `synth.py`;
- training and evaluation, `app.py`;
- the shared reading and validation code, `common.py`;
- this card, `card.py`;
- the architecture figure, `figures/architecture/` (figure source, facts and caption).

## Links

- GitHub: [kilickursat/GeoModel3D]({GITHUB})
- App: [GeoModel3D in the browser]({APP_URL})

```bibtex
@software{{kilic_eye_2026,
  author = {{Kilic, Kursat}},
  title  = {{Kilic-Eye 0.8B: borehole log reader for 3-D ground models}},
  year   = {{2026}},
  url    = {{https://huggingface.co/{repo}}},
  note   = {{Fine-tune of Qwen3.5-0.8B; part of GeoModel3D, {GITHUB}}}
}}
```
"""
    return "\n".join(front) + body
