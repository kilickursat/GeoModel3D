import type {DraftHole} from "./draft";
import type {ReadWithKilicEye} from "./kilicEyeClient";
import {KILIC_EYE_MODEL} from "./kilicEye";

// The review's Kilic-Eye panel: read the page shown with the local model, see what it read, and use it only on request.
export function reviewKilicEye(host:HTMLElement,apply:(doc:number,page:number,holes:DraftHole[])=>Promise<boolean>){
  host.innerHTML=`<details><summary>Read this page with Kilic-Eye</summary>
    <p>Kilic-Eye, a small AI model trained to read borehole logs, reads this page's text in your browser; the page never
    leaves your device. First use downloads about ${KILIC_EYE_MODEL.downloadMiB} MiB of model weights. Its reading is a
    proposal: every value is flagged for you to check against the page.</p>
    <button type="button" class="dr-ke-run">Read this page</button>
    <button type="button" class="dr-ke-stop" hidden>Stop Kilic-Eye</button>
    <p role="status"></p><ul class="dr-ke-result"></ul>
    <button type="button" class="dr-ke-apply" hidden>Use Kilic-Eye's reading for this page</button></details>`;
  const details=host.querySelector("details")!,status=host.querySelector<HTMLElement>('[role="status"]')!;
  const result=host.querySelector<HTMLElement>(".dr-ke-result")!;
  const run=host.querySelector<HTMLButtonElement>(".dr-ke-run")!,stop=host.querySelector<HTMLButtonElement>(".dr-ke-stop")!;
  const accept=host.querySelector<HTMLButtonElement>(".dr-ke-apply")!;
  let doc=-1,page=-1,read:ReadWithKilicEye|undefined,task:AbortController|undefined,proposal:DraftHole[]|undefined;
  function reset(){
    task?.abort();task=undefined;proposal=undefined;
    status.textContent="";result.replaceChildren();stop.hidden=true;accept.hidden=true;run.disabled=false;
  }
  stop.onclick=()=>{reset();status.textContent="Kilic-Eye stopped."};
  run.onclick=async()=>{
    if(!read||task||host.hidden)return;
    reset();
    const controller=new AbortController();
    task=controller;run.disabled=true;stop.hidden=false;
    const progress=(s:string)=>{if(task===controller)status.textContent=s};
    progress("Preparing the page text…");
    try{
      const r=await read(doc,page,controller.signal,progress);
      if(task!==controller)return;
      progress(r.message);
      for(const h of r.holes??[]){
        const li=document.createElement("li");
        const at=h.values.x&&h.values.y?`${h.values.x}, ${h.values.y}`:h.values.lat&&h.values.lon?`${h.values.lat}, ${h.values.lon}`:"no position";
        li.textContent=`${h.values.id||"(no ID)"} · ${at} · ${h.layers.length} layer${h.layers.length===1?"":"s"} · ${h.spt?.length??0} SPT`;
        result.append(li);
      }
      proposal=r.holes?.length?r.holes:undefined;accept.hidden=!proposal;
    }catch(error){if(task===controller)progress(`Kilic-Eye could not read the page. ${error instanceof Error?error.message:String(error)}`)}
    finally{if(task===controller){task=undefined;run.disabled=false;stop.hidden=true}}
  };
  accept.onclick=async()=>{
    const target=proposal;
    if(!target||accept.disabled)return;
    accept.disabled=true;
    try{
      const applied=await apply(doc,page,target);
      if(target!==proposal)return;
      if(applied)reset();
      else status.textContent="Your draft is unchanged. The reading is still available for review.";
    }finally{accept.disabled=false}
  };
  return {
    show(d:number,p:number,handler:ReadWithKilicEye|undefined,enabled:boolean){
      if(d!==doc||p!==page||!handler||!enabled){reset();if(d!==doc||p!==page)details.open=false}
      doc=d;page=p;read=handler;host.hidden=!handler||!enabled;
    },
    close:reset
  };
}
