// Reading a page with Kilic-Eye: its text laid out as in training goes to the worker; the answer comes back as import
// drafts for the review. The caller owns the page and decides whether the drafts are used.
import type {PageText} from "./pdfpage";
import type {DraftHole} from "./draft";
import {kilicEyeDocument,kilicEyeDrafts,parseKilicEyeAnswer} from "./kilicEye";
import type {KilicEyeRequest,KilicEyeResponse} from "./kilicEye.worker";

export interface KilicEyeReading {message:string;holes?:DraftHole[];seconds?:number;backend?:string}
export type ReadWithKilicEye=(doc:number,page:number,signal:AbortSignal,progress:(s:string)=>void)=>Promise<KilicEyeReading>;

export async function readPageWithKilicEye(source:PageText,at:{doc:number;file:string;ocr:boolean;ocrWhy?:string},
  signal:AbortSignal,progress:(s:string)=>void):Promise<KilicEyeReading>{
  signal.throwIfAborted();
  if(!source.lines.length)return {message:"This page has no text yet: read it by OCR first."};
  const request:KilicEyeRequest={document:kilicEyeDocument([{page:source.page,width:source.width,lines:source.lines}])};
  const worker=new Worker(new URL("./kilicEye.worker.ts",import.meta.url),{type:"module"});
  let abort:()=>void=()=>{};
  try{
    const done=await new Promise<Extract<KilicEyeResponse,{done:unknown}>["done"]>((resolve,reject)=>{
      abort=()=>reject(new DOMException("Kilic-Eye stopped.","AbortError"));
      signal.addEventListener("abort",abort,{once:true});
      worker.onerror=e=>reject(new Error(e.message||"The Kilic-Eye worker stopped."));
      worker.onmessageerror=()=>reject(new Error("The Kilic-Eye worker returned an unreadable message."));
      worker.onmessage=({data}:MessageEvent<KilicEyeResponse>)=>{
        if(signal.aborted)return;
        if("progress" in data)progress(data.progress);
        else if("error" in data)reject(new Error(data.error));
        else resolve(data.done);
      };
      worker.postMessage(request);
    });
    const answer=parseKilicEyeAnswer(done.text);
    const holes=kilicEyeDrafts(answer,{doc:at.doc,file:at.file,pages:[source.page],ocr:at.ocr,...(at.ocrWhy?{ocrWhy:at.ocrWhy}:{}),lines:source.lines});
    const n=holes.length;
    return {holes,seconds:done.seconds,backend:done.backend,
      message:n?`Kilic-Eye read ${n} borehole${n===1?"":"s"} on page ${source.page} in ${done.seconds} s (${done.backend}). Every value is flagged: check it against the page.`
        :`Kilic-Eye found no borehole log on page ${source.page}.`};
  }finally{
    signal.removeEventListener("abort",abort);worker.onmessage=null;worker.terminate();
  }
}
