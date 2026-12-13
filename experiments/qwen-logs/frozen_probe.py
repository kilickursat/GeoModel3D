"""Frozen-weight diagnostic. Neither the reference labels nor new training data enter this test."""
import json
import re
from pathlib import Path

RUNS = ("kilic-eye-v1", "kilic-eye-v2-r1")


def separate(text):
    """Replace only whitespace before the latitude and longitude labels with a line break."""
    return re.sub(r"[ \t]+(?=(?:北[ \t]*緯|東[ \t]*経)[ \t]*\d)", "\n", text)


def layer_prefix(h, mode):
    # Identical prior rows for both checkpoints, always from the archived v1 reading.
    # Keep numeric fields, material class and order fixed while shortening the narrative text.
    layers = []
    for row in h["layers"]:
        if row["base_depth"] is None:
            continue
        l = {k:row[k] for k in ("top_depth","base_depth","base_level","description","material")}
        if mode=="short":
            l["description"]=l["description"].split("：")[0]
        layers.append(l)
        if len(layers)==3:
            break
    if len(layers)<3:
        return None
    header={k:h[k] for k in ("borehole_id","depth_unit","position_as_printed","coordinate_system_as_printed",
                              "ground_level","final_depth","groundwater_depth")}
    header["layers"]=layers
    body=json.dumps({"boreholes":[header]},separators=(",",":"),ensure_ascii=False)
    return body[:-4]+',{"top_depth":'+str(layers[-1]["base_depth"])+',"base_depth":'


def run(docs, intro):
    import torch, xgrammar as xgr, common
    from transformers import AutoProcessor, AutoModelForImageTextToText
    def archived(name):
        return {r["id"]:r for r in json.loads(Path("/vol/eval",name).read_text())}
    reference=archived("eval-kilic-eye-v1-20261207-073516.json")
    refined=archived("eval-kilic-eye-v2-r1-20261212-111131.json")
    proc=AutoProcessor.from_pretrained("Qwen/Qwen3.5-0.8B",local_files_only=True)
    tok=proc.tokenizer
    schema=Path("/root/schema.json").read_text()
    labels=tok("null", add_special_tokens=False)["input_ids"]
    assert len(labels)==1
    results={"probe":[],"headers":[],"recreated":[]}
    # No image inputs, no network or model uploads. Run the same tokenizer and prompts for both models.
    for model_name in RUNS:
        m=AutoModelForImageTextToText.from_pretrained("/vol/runs/"+model_name+"/final",
                                                     dtype=torch.bfloat16,device_map="cuda").eval()
        def prompt(doc):
            msgs=[{"role":"system","content":[{"type":"text","text":common.SYSTEM}]},
                  {"role":"user","content":[{"type":"text","text":intro+":\n\n"+doc+"\n\nReturn the boreholes as JSON."}]}]
            return proc.apply_chat_template(msgs,enable_thinking=False,add_generation_prompt=True,tokenize=True,
                                            return_dict=True,return_tensors="pt")["input_ids"]
        def probability(ids, prefix):
            tail=tok(prefix,add_special_tokens=False,return_tensors="pt")["input_ids"]
            ctx=torch.cat([ids,tail],dim=1).to(m.device)
            logits=m(input_ids=ctx,use_cache=False,logits_to_keep=1).logits[0,-1].float()
            return {"null":round(logits.softmax(-1)[labels[0]].item(),6),"top":tok.decode([logits.argmax().item()])}
        with torch.inference_mode():
            for k,doc in docs.items():
                if not doc or not k.startswith("jp-"):
                    continue
                x=prompt(doc)
                if x.shape[1]!=reference[k]["extract"]["prompt_tokens"]:
                    print("Skipping mismatched document length", k, flush=True)
                    continue
                if model_name==RUNS[0]:
                    results["recreated"].append(k)
                h=reference[k]["validation"]["boreholes"][0]
                prefixes=[layer_prefix(h,v) for v in ("full","short")]
                if not prefixes[0] or prefixes[0]==prefixes[1]:
                    continue
                results["probe"].append({"id":k,"model":model_name,
                                        "full":probability(x,prefixes[0]),"short":probability(x,prefixes[1])})
        print(model_name, "probes complete",len(results["probe"]),flush=True)
        if model_name==RUNS[1]:
            info=xgr.TokenizerInfo.from_huggingface(tok,vocab_size=m.get_output_embeddings().weight.shape[0])
            grammar=xgr.GrammarCompiler(info).compile_json_schema(schema)
            for k in results["recreated"]:
                doc=docs[k]
                if not re.search(r"ボーリング名.*[)）].*北\s*緯\s*\d",doc):
                    continue
                pair={"id":k}
                for mode,source in (("original",doc),("separate",separate(doc))):
                    assert re.sub(r"\s+","",doc)==re.sub(r"\s+","",source)
                    text,_,_=common.qwen_extract(torch,proc,m,grammar,intro,source,max_new_tokens=110)
                    match=re.search(r'"position_as_printed"\s*:\s*(null|"(?:[^"\\]|\\.)*")',text)
                    name=re.search(r'"borehole_id"\s*:\s*(null|"(?:[^"\\]|\\.)*")',text)
                    pair[mode]={"position":json.loads(match.group(1)) if match else None,
                                "name":json.loads(name.group(1)) if name else None,
                                "complete":bool(name and match)}
                results["headers"].append(pair)
                print("header comparison",len(results["headers"]),flush=True)
        del m
        torch.cuda.empty_cache()
    return results


def continuation(docs, intro):
    """Compare both frozen models on IDENTICAL prefixes either side of one unlocated layer.
    Intervene by dropping only the first unlocated row from history. Predictions are never published.
    """
    import torch, common
    from transformers import AutoProcessor, AutoModelForImageTextToText
    proc=AutoProcessor.from_pretrained("Qwen/Qwen3.5-0.8B",local_files_only=True)
    tok=proc.tokenizer
    null_id,=tok("null",add_special_tokens=False)["input_ids"]
    names=("eval-kilic-eye-v1-20261207-073516.json","eval-kilic-eye-v2-r1-20261212-111131.json")
    samples=[]
    for name in names:
        for r in json.loads(Path("/vol/eval",name).read_text()):
            k=r["id"]
            if not docs.get(k) or not k.startswith("jp-"):
                continue
            h=r["validation"]["boreholes"][0]
            ls=h["layers"]
            empty=lambda l:all(l[p] is None for p in ("top_depth","base_depth","base_level"))
            idx=next((i for i in range(1,len(ls)-1) if empty(ls[i]) and not empty(ls[i-1])),None)
            if idx is None:
                continue
            msgs=[{"role":"system","content":[{"type":"text","text":common.SYSTEM}]},
                  {"role":"user","content":[{"type":"text","text":intro+":\n\n"+docs[k]+"\n\nReturn the boreholes as JSON."}]}]
            ids=proc.apply_chat_template(msgs,enable_thinking=False,add_generation_prompt=True,tokenize=True,
                                         return_dict=True,return_tensors="pt")["input_ids"]
            assert ids.shape[1]==r["extract"]["prompt_tokens"]
            samples.append((r["model"],k,h,idx,ids,empty(ls[idx+1]),len(ls)==60))
    result=[]
    for checkpoint in RUNS:
        model=AutoModelForImageTextToText.from_pretrained("/vol/runs/"+checkpoint+"/final",
                           dtype=torch.bfloat16,device_map="cuda").eval()
        with torch.inference_mode():
            for origin,k,h,idx,ids,followed,cap in samples:
                row={"id":k,"history":origin,"model":checkpoint,"index":idx,"followed":followed,"cap":cap}
                for n,mode in ((idx,"before"),(idx+1,"after")):
                    bh={p:h[p] for p in ("borehole_id","depth_unit","position_as_printed","coordinate_system_as_printed",
                                         "ground_level","final_depth","groundwater_depth")}
                    bh["layers"]=[{p:l[p] for p in ("top_depth","base_depth","base_level","description","material")}
                                  for l in h["layers"][:n]]
                    prefix=json.dumps({"boreholes":[bh]},separators=(",",":"),ensure_ascii=False)[:-4]+',{"top_depth":'
                    complete=prefix+'null,"base_depth":'
                    first=tok(prefix,add_special_tokens=False)["input_ids"]
                    tail=tok(complete,add_special_tokens=False,return_tensors="pt")["input_ids"]
                    assert tail[0,:len(first)].tolist()==first and int(tail[0,len(first)])==null_id
                    ctx=torch.cat([ids,tail],dim=1).to(model.device)
                    indices=torch.tensor([ids.shape[1]+len(first)-1,ctx.shape[1]-1],device=model.device)
                    logits=model(input_ids=ctx,use_cache=False,logits_to_keep=indices).logits[0].float()
                    probs=logits.softmax(-1)[:,null_id].tolist()
                    row[mode]={"top_null":probs[0],"base_if_top_null":probs[1],"joint":probs[0]*probs[1],
                               "both_greedy":bool((logits.argmax(-1)==null_id).all())}
                result.append(row)
        print(checkpoint,len(result),"conditional tests complete",flush=True)
        del model
        torch.cuda.empty_cache()
    return result
