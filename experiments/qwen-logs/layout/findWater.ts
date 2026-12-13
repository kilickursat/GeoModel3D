import {readFileSync,writeFileSync} from "node:fs";
import {marks} from "./water";
import {recognizer} from "./recognizer";
const [dir]=process.argv.slice(2);
const read=(path:string)=>JSON.parse(readFileSync(path,"utf8"));
const r=await recognizer(".cache/ocr-models");
const evidence=read(dir+"/us-evidence.json"),found=[];
for(const n of evidence.pages){
  const path=dir+"/us-"+n;
  const p=read(path+".json"),gray=readFileSync(path+".gray");
  const axes=new Map();
  for(const h of evidence.holes)for(const a of h.evidence)if(a.page===n)axes.set(h.id,a);
  found.push(...await marks(p,gray,r.forPage(gray,p.rasterWidth,p.rasterHeight),axes));
}
await r.close();
console.log("Regions to review",found.map(v=>[v.id,v.page,v.upper,v.lower]));
writeFileSync(dir+"/water-marks.json",JSON.stringify(found,null,2));
