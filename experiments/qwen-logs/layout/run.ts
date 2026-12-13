// Offline experiment only. Reads rendered pages with positions, writes review evidence.
import {readFileSync,writeFileSync} from "node:fs";
import {resolve} from "node:path";
import {measure,assemble,type Panel,type Sheet} from "./chart";
import {recognizer} from "./recognizer";
import {metric} from "./metric";
import {readDocument} from "../../../src/docread/reconstruct";

const [dir,key,selection,mode,out]=process.argv.slice(2);
if(!out||!/^[a-z0-9_-]+$/.test(key)||!["chart","native"].includes(mode))throw Error("Expected directory, PDF stem, selected pages, chart/native and output");
const base=resolve(dir,key);
const selected=selection.split(",").map(Number);
if(!selected.length||selected.some((v,i)=>!Number.isInteger(v)||v<1||(i>0&&selected[i-1]>=v)))throw Error("Invalid page order");
const pages:Sheet[]=selected.map(n=>JSON.parse(readFileSync(base+"-"+n+".json","utf8")));
if(pages.some((p,i)=>p.page!==selected[i]||p.sha!==pages[0].sha))throw Error("Page order or document hash mismatch");
const panels:Panel[]=[];
if(mode==="chart"){
  const r=await recognizer(".cache/ocr-models");
  try{
    for(const p of pages){
      if(!p.drawn.length)continue;
      const gray=readFileSync(base+"-"+p.page+".gray");
      panels.push(...await measure(p,gray,r.forPage(gray,p.rasterWidth,p.rasterHeight)));
    }
  } finally {await r.close()}
}
const holes=mode==="chart"?assemble(panels):metric(pages);
const baseline=readDocument(pages).logs.map(h=>({id:h.id,final:h.final,pages:h.pages,bases:h.layers.map(l=>l.to)}));
const result={sha:pages[0].sha,pages:selected,baseline,holes,
  unassembled:panels.filter(p=>!holes.some(h=>h.id===p.id)).map(p=>p.page)};
writeFileSync(out,JSON.stringify(result,null,2));
console.log(key,holes.length,"review candidates",holes.reduce((n,h)=>n+h.layers.length,0),"bases",holes.reduce((n,h)=>n+h.spt.length,0),"test rows",result.unassembled.length,"unjoined sheets");
