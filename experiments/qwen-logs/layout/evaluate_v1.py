"""Inference only. Reuse the existing readonly v1 Q4 export on Modal.
Run locally with Python in the Modal environment. Do not upload the input directory.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import onnx_export as remote
from reflow import RAW,DIR,read,sha,write

def main():
    data=read(RAW/"reflow.json")
    hashes={c["id"]:sha(c["document"]) for c in data}
    if len(data)!=len(hashes) or not data or any(c["input_sha256"]!=hashes[c["id"]] for c in data):
        raise ValueError("Input integrity failed")
    path=RAW/"v1-layout-q4.json"
    rows=read(path) if path.exists() else []
    done={r["id"] for r in rows}
    if len(done)!=len(rows) or any(hashes.get(r["id"])!=r["input_sha256"] for r in rows):
        raise ValueError("Previous output has different inputs")
    cases=[dict(id=c["id"],document=c["document"]) for c in data if c["id"] not in done]
    if not cases:
        return
    import modal
    name="kilic-eye-v1"
    with modal.enable_output(),remote.app.run():
        snapshot=remote.export_digests.remote()[name]
        ref=read(DIR.parent/"kilic-r2"/"export-hashes.json")[name]
        if snapshot!=ref or len(snapshot)!=13:
            raise ValueError("The export no longer matches the reviewed 13 v1 files")
        write(DIR/"v1-files.json",snapshot)
        batches=[cases[i::8] for i in range(min(len(cases),8))]
        for chunk in remote.js_batch.map([name]*len(batches),batches,order_outputs=False):
            for result in chunk:
                if result["id"] in done:
                    raise ValueError("Duplicate result")
                result["input_sha256"]=hashes[result["id"]]
                done.add(result["id"])
            rows.extend(chunk)
            write(path,rows)
            print(len(rows),"of",len(data),flush=True)
    if done!=set(hashes):
        raise ValueError("Incomplete evaluation")

if __name__=="__main__":
    main()
