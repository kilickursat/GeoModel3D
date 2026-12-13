// Diagnose an abstention without re-running or adjusting calibration.
import {readFileSync} from "node:fs";
import {frames,locate,readHead,rasterTools,calibrate,trace} from "./chart";
import {recognizer} from "./recognizer";
const [folder,key,numbers]=process.argv.slice(2);
const r=await recognizer(".cache/ocr-models");
for(const n of numbers.split(",")){
  const path=folder+"/"+key+"-"+Number(n);
  const p=JSON.parse(readFileSync(path+".json","utf8")),gray=readFileSync(path+".gray");
  const t=rasterTools(p,gray);
  const ocr=r.forPage(gray,p.rasterWidth,p.rasterHeight);
  console.log(n,"panels",frames(p).length);
  for(const f of frames(p)){
    const col=locate(f,t);
    if(!col){console.log(f.id,"column not verified");continue}
    const head=await readHead(f,col,ocr);
    const s=calibrate(head,col);
    console.log(f.id,head.title.text,head.unit.text,head.labels.map(v=>v.text).join(","),head.td.text,head.td.conf.toFixed(2),
      s?"contacts "+trace(f,col,s,t,p.drawn)?.length:"calibration rejected");
  }
}
await r.close();
