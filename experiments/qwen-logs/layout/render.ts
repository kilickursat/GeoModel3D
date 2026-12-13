// Local-only inspection of a report. The output is private scratch material.
import {readFileSync,writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {resolve} from "node:path";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs";
import {createCanvas} from "@napi-rs/canvas";
import {extractPageText, READ_SCALE} from "../../../src/docread/pdfpage";
import {imageRules} from "../../../src/docread/ruling";
import {readDocument} from "../../../src/docread/reconstruct";

const [dir,key,selection,mode]=process.argv.slice(2);
if(!dir||!key||!/^[a-z0-9_-]+$/.test(key)||!selection) throw Error("Expected a scratch directory, PDF stem and page list");
const base=resolve(dir,key);
const data=new Uint8Array(readFileSync(base+".pdf"));
const sha=createHash("sha256").update(data).digest("hex");
const task=pdfjs.getDocument({data,cMapUrl:"node_modules/pdfjs-dist/cmaps/",cMapPacked:true,
  standardFontDataUrl:"node_modules/pdfjs-dist/standard_fonts/",wasmUrl:"node_modules/pdfjs-dist/wasm/",verbosity:1});
const doc=await task.promise;
const pages=selection==="all"?Array.from({length:doc.numPages},(_,i)=>i+1):selection.split(",").map(Number);
for (const n of pages){
  const pg=await doc.getPage(n);
  const t=await extractPageText(pg,pdfjs.OPS);
  const p=base+"-"+n;
  const vp=pg.getViewport({scale:READ_SCALE});
  const cv=createCanvas(Math.ceil(vp.width),Math.ceil(vp.height));
  await pg.render({canvas:cv as any,canvasContext:cv.getContext("2d") as any,viewport:vp}).promise;
  const ctx=cv.getContext("2d");
  const pixels=ctx.getImageData(0,0,cv.width,cv.height);
  const rules=imageRules(pixels,Math.max(20,Math.round(cv.width*.02)));
  if(mode==="inspect"){
    const preview=createCanvas(850,Math.round(850*cv.height/cv.width));
    preview.getContext("2d").drawImage(cv,0,0,preview.width,preview.height);
    writeFileSync(p+".png",preview.toBuffer("image/png"));
  }
  // The US scans have OCR labels but require a separate measurement on the image.
  if(t.scanned || mode==="raster"){
    const ink=Buffer.alloc(cv.width*cv.height);
    for(let i=0;i<ink.length;i++)ink[i]=pixels.data[i*4+1];
    writeFileSync(p+".gray",ink);
  }
  for(const l of t.lines)l.page=n;
  const baseline=readDocument([t]).logs.map(h=>({id:h.id,ground:h.ground,final:h.final,bases:h.layers.map(r=>r.to)}));
  writeFileSync(p+".json",JSON.stringify({...t,sha,rasterWidth:cv.width,rasterHeight:cv.height,drawn:rules,baseline}));
  console.log(key,n,t.layer,t.lines.length,t.rules?.length??0,rules.length,JSON.stringify(baseline).slice(0,160));
  pg.cleanup();
}
await task.destroy();
