// The review of the boreholes read from PDFs: each borehole's values and layers beside the page they were read from,
// with a box on the page around the text of every value. Pointing at a value lights its box, and pointing at a box
// lights its value; focusing a value turns the page to it. Values the reader is unsure of are marked with the reason,
// until they are edited or confirmed. The checks run as values are edited, and "Use these boreholes" hands the
// boreholes to the Input data tables, which check them again as typed data.
import type {Doc} from "./pdftext";
import {reviewQwenColumns,type SuggestColumns} from "./reviewQwenColumns";
import {reviewKilicEye} from "./reviewKilicEye";
import type {ReadWithKilicEye} from "./kilicEyeClient";
import {DraftHole,Check,FIELDS,Field,checkDraft,draftTables,captureDraftEvidence,evidenceField,unitFor,pageRanges,num} from "./draft";
import {FEET_DEPTH_REASON,type TextLine,type ColumnMapping} from "./reconstruct";
import {clearedPositionFields,decideSchedule,drilledLengthIssue,drilledLengthRow,hasPendingSchedule,positionBasis,positionFields,rowSelectionIssue,scheduleValueLines,useDrilledLength} from "./reviewSchedule";
import "./scheduleReview.css";
import {lithologyRules,japaneseLithologyRules} from "../rules";
import type {EditorTables} from "../tables";
import {newEvidenceId,changeEvidenceField,acceptEvidenceField,EvidenceSource,EvidenceRecord} from "../evidence";

export interface ReviewHost { onUse(tables:EditorTables,message:string,notes:string[]):boolean|void; onClose():void }
// A page no log was read from: a scanned image, a page that looked like a log but could not be read, or any other.
// `text`: the page was read from its own text, so it can be read by OCR on request.
export interface Unread { doc:number; page:number; id?:string; error:string; scanned?:boolean; log?:boolean; text?:boolean }
// A page read by OCR, and why ("a scanned page", "unusable PDF text (2 % of it reads as words)").
export interface OcrRead { doc:number; page:number; why:string }
// Reads a page of a document by OCR on request, and gives the document's logs read again.
// The columns a reviewer points out on a page: the page's lines to point at, and the document read again with them.
export interface Mapper {
  lines(doc:number,page:number):TextLine[]|undefined;
  read(doc:number,page:number,m:ColumnMapping,pageOnly?:boolean):ReturnType<Rereader>;
  suggest?:SuggestColumns;
  // Reads the page with Kilic-Eye, the local borehole-log model (kilicEye.ts).
  kilicEye?:ReadWithKilicEye;
}
export type Rereader=(doc:number,page:number)=>Promise<{holes:DraftHole[];unread:Unread[];ocr:OcrRead[]}>;

const esc=(s:string)=>s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]!));
const plural=(n:number,word:string)=>`${n} ${word}${n===1?"":"s"}`;
const ZOOMS=[1,1.5,2,3,4];
const RULE_UNITS=[...new Set([...lithologyRules,...japaneseLithologyRules].map(r=>r.unit))];

export function createReview(host:ReviewHost){
  const docs:Doc[]=[],sources:EvidenceSource[]=[],sizes=new Map<string,{width:number;height:number}>(),closing:Array<()=>void>=[];
  let holes:DraftHole[]=[],checks:Check[]=[],unread:Unread[]=[],problems:string[]=[];
  let current=0,active="",edited=false,closed=false,ready=false,timer:ReturnType<typeof setTimeout>|undefined;
  const view={doc:0,page:1,zoom:0};
  let job:{cancel():void}|null=null,shown="",renderKey="",saving=false,busy=false;
  let rereader:Rereader|null=null,mapper:Mapper|null=null;
  // Columns being pointed out on a page: its lines, and the depth tapped first.
  let mapping:{doc:number;page:number;lines:TextLine[];depth?:TextLine}|null=null;
  // The pages read by OCR, by `doc#page`, and why.
  const ocrDone=new Map<string,string>();
  const selectedPages=new Map<number,Set<number>>();
  let captureJob:{cancel():void}|null=null;

  const el=document.createElement("section");
  el.className="dr";
  el.setAttribute("role","dialog");
  el.setAttribute("aria-modal","true");
  el.setAttribute("aria-label","Borehole logs read from documents");
  el.innerHTML=`<header class="dr-head"><div class="dr-title"><b>Borehole logs from documents</b><span class="dr-sub" aria-live="polite">Opening…</span></div>
<span class="dr-say" aria-live="assertive"></span><button class="dr-cancel">Cancel</button><button class="dr-use" disabled>Use these boreholes</button></header>
<div class="dr-main">
  <div class="dr-side"><div class="dr-checks"></div><div class="dr-tabs" role="tablist" aria-label="Boreholes read"></div><div class="dr-hole" role="tabpanel"></div><div class="dr-unread"></div></div>
  <div class="dr-view"><div class="dr-bar"><button class="dr-prev" aria-label="Previous page">‹</button><span class="dr-pageno"></span><button class="dr-next" aria-label="Next page">›</button>
    <span class="dr-readby"></span><button class="dr-ocr" title="Read this page by OCR instead of its own text" hidden>Read by OCR</button><button class="dr-map" title="Tap a depth and then a description on this page; pages laid out alike are read the same way" hidden>Map columns</button>
    <span class="dr-gap"></span><button class="dr-zoom" data-zoom="-1" aria-label="Zoom out">−</button><button class="dr-zoom" data-zoom="0">Fit width</button><button class="dr-zoom" data-zoom="1" aria-label="Zoom in">+</button></div>
    <div class="dr-column-check" hidden></div>
    <div class="dr-kilic-eye" hidden></div>
    <div class="dr-scroll"><div class="dr-sheet"><canvas></canvas><div class="dr-boxes"></div></div><p class="dr-page-note"></p></div></div>
</div><datalist id="dr-units"></datalist>`;
  const $=<T extends Element>(s:string)=>el.querySelector<T&HTMLElement>(s)!;
  const sub=$(".dr-sub"),sayEl=$(".dr-say"),useButton=$<HTMLButtonElement>(".dr-use"),checksEl=$(".dr-checks"),tabs=$(".dr-tabs"),panel=$(".dr-hole"),unreadEl=$(".dr-unread");
  const scroller=$(".dr-scroll"),sheet=$(".dr-sheet"),boxes=$(".dr-boxes"),pageNo=$(".dr-pageno"),pageNote=$(".dr-page-note");
  const readBy=$(".dr-readby"),ocrButton=$<HTMLButtonElement>(".dr-ocr"),mapButton=$<HTMLButtonElement>(".dr-map");
  const say=(text:string)=>{sayEl.textContent=text};
  const columnReview=reviewQwenColumns($(".dr-column-check"),async(doc,page,c)=>{
    if(!mapper||busy||saving||closed||view.doc!==doc||view.page!==page)return;
    await applyMapping(c,{doc,page,lines:mapper.lines(doc,page)??[]},true);
  });
  closing.push(columnReview.close);
  const kilicEyeReview=reviewKilicEye($(".dr-kilic-eye"),async(doc,page,drafts)=>applyKilicEye(doc,page,drafts));
  closing.push(kilicEyeReview.close);

  // ---------- the side: checks, boreholes, the borehole shown, pages not read ----------

  const label=(h:DraftHole)=>h.values.id.trim()||"(no ID)";
  const where=(c:Check)=>c.field?`f:${c.field}`:c.layer!==undefined?`l:${c.layer}`:c.spt!==undefined?`s:${c.spt}`:"";
  function renderChecks(){
    const used=holes.filter(h=>h.use).length;
    const shown=checks.filter(c=>c.level!=="note"),errors=checks.filter(c=>c.level==="error").length;
    const summary=!holes.length?"<p><b>No borehole log was read.</b> Logs drawn with a depth scale (with the depths of their boundaries, or of their samples at the start of the descriptions), and logs set out as tables with From and To columns, are read from digital PDFs. You can type the boreholes in under Input data.</p>"
      :`<p><b>${plural(holes.length,"borehole")} read</b>${used<holes.length?`, ${used} to use`:""}. ${errors?`<span class="dr-n-error">${plural(errors,"problem")}</span> to fix before use. `:""}${shown.length-errors?`${plural(shown.length-errors,"value")} to check against the page.`:errors?"":"Nothing marked: still compare the values with the page."}</p>`;
    const item=(c:Check)=>`<li class="${c.level}"><button data-hole="${c.hole}" data-go="${where(c)}"><b>${esc(label(holes[c.hole]))}</b> ${esc(c.text)}</button></li>`;
    const order={error:0,warn:1,note:2},list=[...checks].sort((a,b)=>order[a.level]-order[b.level]||a.hole-b.hole);
    checksEl.innerHTML=summary+(list.length?`<ul>${list.slice(0,5).map(item).join("")}</ul>${list.length>5?`<details><summary>${list.length-5} more</summary><ul>${list.slice(5).map(item).join("")}</ul></details>`:""}`:"");
    useButton.disabled=!used||busy||saving;
  }
  function renderTabs(){
    tabs.innerHTML=holes.map((h,i)=>{
      const n=checks.filter(c=>c.hole===i&&c.level!=="note").length,file=docs.length>1?`${docs[h.doc].name}, `:"";
      return `<div class="dr-tab${i===current?" on":""}${h.use?"":" off"}"><input type="checkbox" data-use="${i}"${h.use?" checked":""} aria-label="Use ${esc(label(h))}" title="Use this borehole"><button role="tab" data-hole="${i}" aria-selected="${i===current}">${esc(label(h))}<small>${esc(file)}p. ${pageRanges(h.pages)}</small>${n&&h.use?`<i title="${plural(n,"value")} to check">${n}</i>`:""}</button></div>`;
    }).join("");
  }
  // A description box is as tall as its text.
  const fit=(t:HTMLTextAreaElement)=>{t.style.height="auto";t.style.height=`${t.scrollHeight+2}px`};
  function schedulePanel(h:DraftHole){
    const s=h.schedule;
    if(!s)return "";
    const changed=s.originalBasis!==positionBasis(h),pending=hasPendingSchedule(h);
    const chosen=s.decision&&typeof s.decision.choice==="number"?s.match.candidates[s.decision.choice]:undefined;
    const state=s.decision&&!pending?(chosen?`Using the ${chosen.coordinateKind??"collar"} position for ${chosen.id} on page ${chosen.page}.`:"Kept current fields."):
      changed?"The ID or position fields have changed. Compare them with the source before using this borehole.":
      ({ambiguous:"Multiple records share this ID. Compare the source rows before choosing one.",conflict:s.match.candidates.some(r=>r.coordinateConflict)?"The schedule gives conflicting positions. Choose which position to use.":"Check the schedule values against the log.",
        proposed:"A schedule row supplies collar fields for this log.",confirmed:"The schedule agrees with the log.",missing:""}[s.match.status]);
    const notesForAll=new Set([...s.match.notes,...s.match.candidates[0].notes.filter(n=>s.match.candidates.every(candidate=>candidate.notes.includes(n)))]);
    const rows=s.match.candidates.map((row,i)=>{
      const issue=rowSelectionIssue(h,row),notes=row.notes.filter(n=>!notesForAll.has(n)).map(n=>`<li>${esc(n)}</li>`).join("");
      const values=FIELDS.filter(f=>positionFields.some(k=>k===f.key)).map(f=>{
        const cell=row.fields[f.key as typeof positionFields[number]];
        if(!cell)return "";
        return `<tr><th scope="row">${esc(f.label)}</th><td>${esc(h.values[f.key])||"—"}</td><td>${esc(String(cell.value))}</td></tr>`;
      }).join("");
      const clear=clearedPositionFields(row).filter(k=>h.values[k].trim()).map(k=>FIELDS.find(f=>f.key===k)!.label);
      const converted=row.projectedFromGeographic;
      return `<div class="dr-schedule-row" data-key="r:${i}"><strong>${esc(row.id)} · page ${row.page}${row.coordinateKind?` · ${esc(row.coordinateKind)}`:""}</strong>
<table class="dr-layers"><thead><tr><th>Field</th><th>Current</th><th>Schedule</th></tr></thead><tbody>${values}</tbody></table>
${converted?`<p>The printed angles give a calculated easting of ${converted.x.toFixed(2)} m and northing of ${converted.y.toFixed(2)} m in ${esc(row.crsCode??"")}.</p>`:""}
${clear.length?`<p>Choosing this row clears the previous ${esc(clear.join(" and "))}.</p>`:""}
${notes?`<ul>${notes}</ul>`:""}${issue?`<p>${esc(issue)}</p>`:""}
<button type="button" data-schedule-view="${i}">View row on page ${row.page}</button>
<button type="button" data-schedule-use="${i}"${issue?" disabled":""}>${row.coordinateConflict?`Use ${esc(row.coordinateKind??"these")} coordinates`:"Use this row"}</button></div>`;
    }).join("");
    const depthRow=drilledLengthRow(h),depth=depthRow?.finalDepth;
    let drilled="";
    if(depthRow&&depth){
      const issue=drilledLengthIssue(h,depthRow);
      const replace=h.values.final.trim()&&num(h.values.final)!==depth.value;
      drilled=`<div class="dr-schedule-row" data-key="d:final"><strong>Drilled length · page ${depthRow.page}</strong>
<p>${esc(depthRow.id)} has a printed drilled length of ${depth.value} m. The current final depth is ${h.values.final.trim()?`${esc(h.values.final)} m`:"unknown"}.</p>
${issue?`<p>${esc(issue)}</p>`:""}<button type="button" data-depth-view>View drilled length on page ${depthRow.page}</button>
<button type="button" data-depth-use${issue?" disabled":""}>${replace?"Replace final depth with drilled length":"Use drilled length"}</button></div>`;
    }
    return `<section class="dr-schedule" aria-label="Collar schedule"><h3>Collar schedule</h3>
<p>Log ${esc(s.sourceId)} · ${h.pages.length===1?"page":"pages"} ${pageRanges(h.pages)}. ${esc(state)}</p>
${notesForAll.size?`<ul>${[...notesForAll].map(n=>`<li>${esc(n)}</li>`).join("")}</ul>`:""}${rows}
<button type="button" data-schedule-keep>Keep current fields</button>${drilled}</section>`;
  }
  function renderHole(){
    const h=holes[current];
    if(!h){panel.innerHTML="";return}
    const field=(f:typeof FIELDS[number])=>{
      const flag=h.flags[f.key],key=`f:${f.key}`;
      return `<div class="dr-field${flag?" flag":""}" data-key="${key}"><label for="dr-f-${f.key}">${f.label}</label><input id="dr-f-${f.key}" data-field="${f.key}" value="${esc(h.values[f.key])}"${f.numeric?' inputmode="decimal"':""} spellcheck="false" placeholder="${h.src[f.key]?"":"not read"}">${
        flag?`<small class="dr-flag">${esc(flag)} <button class="dr-ok" data-ok="${key}">Looks right</button></small>`:""}</div>`;
    };
    const layer=(l:DraftHole["layers"][number],k:number)=>{
      const key=`l:${k}`,name={from:"From (m)",to:"To (m)",unit:"Unit"};
      const cellOf=(c:"from"|"to"|"unit",extra="")=>`<td data-label="${name[c]}"><input data-layer="${k}" data-c="${c}" value="${esc(l[c])}" aria-label="Layer ${k+1}, ${name[c]}"${extra} spellcheck="false"></td>`;
      return `<tr class="dr-row${l.flag?" flag":""}" data-key="${key}"><td class="dr-n">${k+1}</td>${cellOf("from",' inputmode="decimal"')}${cellOf("to",' inputmode="decimal"')}${cellOf("unit",' list="dr-units"')}
<td><textarea data-layer="${k}" data-c="description" rows="1" aria-label="Layer ${k+1}, description">${esc(l.description)}</textarea></td>
<td class="dr-acts"><button class="dr-ins" data-layer="${k}" title="Add a layer below" aria-label="Add a layer below layer ${k+1}">+</button><button class="dr-del" data-layer="${k}" title="Delete this layer" aria-label="Delete layer ${k+1}">×</button></td></tr>${
        l.flag?`<tr class="dr-why" data-key="${key}"><td></td><td colspan="5">${esc(l.to)} m: ${esc(l.flag)} <button class="dr-ok" data-ok="${key}">Looks right</button></td></tr>`:""}${l.verifyDescription?`<tr class="dr-why" data-verify-row="${k}"><td></td><td colspan="5">Check the proposed description and interval against the page. <button type="button" class="dr-ok" data-verify-description="${k}">Verified on page</button></td></tr>`:""}`;
    };
    panel.innerHTML=`<div class="dr-fields">${FIELDS.map(field).join("")}</div>${h.schedule?`<div class="dr-schedule-slot">${schedulePanel(h)}</div>`:""}
<div class="dr-layers-head"><b>Layers</b><span>${h.layout==="kilic-eye"?"read by Kilic-Eye from the page text":h.rangeLabels?"read from labelled depth ranges in the graphic log":h.kind==="table"?"read from the From and To columns of a table":h.samples?"read from the sample depths that start the descriptions, by the depth scale on the page":"read by the depth scale on the page"}${h.ocr?`, by OCR (${esc(h.ocrWhy??"a scanned page")})`:""}</span><button class="dr-add">Add layer</button></div>
<div class="dr-table-wrap"><table class="dr-layers"><thead><tr><th></th><th>From (m)</th><th>To (m)</th><th>Unit</th><th>Description</th><th></th></tr></thead><tbody>${h.layers.map(layer).join("")}</tbody></table>${
      h.layers.length?"":'<p class="dr-empty">No layers: add them, or leave this borehole out.</p>'}</div>${spt(h)}${core(h)}`;
    $("#dr-units").innerHTML=[...new Set([...holes.flatMap(h=>h.layers.map(l=>l.unit.trim())),...RULE_UNITS])].filter(Boolean).map(u=>`<option value="${esc(u)}">`).join("");
    panel.querySelectorAll("textarea").forEach(fit);
  }
  // The borehole's penetration tests, as the SPT table of Input data takes them.
  function spt(h:DraftHole){
    if(!h.spt?.length)return "";
    const name={depth:"Depth (m)",blows:"Blows",penetration:"Penetration (mm)"};
    const cellOf=(k:number,c:"depth"|"blows"|"penetration")=>`<td data-label="${name[c]}"><input data-spt="${k}" data-c="${c}" value="${esc(h.spt![k][c])}" inputmode="decimal" aria-label="Test ${k+1}, ${name[c]}" spellcheck="false"></td>`;
    const rows=h.spt.map((t,k)=>`<tr class="dr-row" data-key="s:${k}"><td class="dr-n">${k+1}</td>${cellOf(k,"depth")}${cellOf(k,"blows")}${cellOf(k,"penetration")}<td class="dr-acts"><button class="dr-sdel" data-spt="${k}" title="Delete this test" aria-label="Delete test ${k+1}">×</button></td></tr>${
      t.verifyPair?`<tr class="dr-why" data-key="s:${k}"><td></td><td colspan="4">Check depth, blows and penetration against this test on the page. <button type="button" class="dr-ok" data-verify-spt="${k}">Verified on page</button></td></tr>`:""}`).join("");
    return `<div class="dr-core"><div class="dr-layers-head"><b>Penetration tests (SPT)</b><span>read beside the log: blows over the penetration; 300 mm for a complete test</span></div>
<div class="dr-table-wrap"><table class="dr-layers dr-spt"><thead><tr><th></th><th>Depth (m)</th><th>Blows</th><th>Penetration (mm)</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }
  // The runs of the borehole's rock core logs: records to compare with the page, not layers, and not used in the model.
  function core(h:DraftHole){
    const c=h.core;
    if(!c)return "";
    const v=(n:number|undefined,unit="")=>n===undefined?"–":`${n}${unit}`;
    const notes=(r:typeof c.runs[number])=>r.notes.length>2?`${esc(r.notes.slice(0,2).join("; "))}; <small>${r.notes.length-2} more</small>`:esc(r.notes.join("; "));
    const rows=c.runs.map((r,k)=>`<tr class="dr-run" data-key="c:${k}" tabindex="0" title="${esc(r.notes.join("\n"))}"><td>${esc(r.run)}</td><td>${v(r.from)}</td><td>${v(r.to)}</td><td>${v(r.tcr," %")}</td><td>${v(r.scr," %")}</td><td>${v(r.rqd," %")}</td><td>${notes(r)}</td></tr>`).join("");
    return `<div class="dr-core"><div class="dr-layers-head"><b>Rock core runs</b><span>from the rock core log, ${c.pages.length===1?"page":"pages"} ${pageRanges(c.pages)}: for review, not used in the model</span></div>
<div class="dr-table-wrap"><table class="dr-layers dr-runs"><thead><tr><th>Run</th><th>From (m)</th><th>To (m)</th><th>TCR</th><th>SCR</th><th>RQD</th><th>Notes</th></tr></thead><tbody>${rows}</tbody></table>${
      c.runs.length?"":'<p class="dr-empty">No runs were read from the core log.</p>'}</div>${c.text?`<p class="dr-core-text"><b>The rock on the core log:</b> ${esc(c.text)}</p>`:""}</div>`;
  }
  function renderUnread(){
    const parts:string[]=[...problems.map(p=>`<li class="error">${esc(p)}</li>`)];
    docs.forEach((d,i)=>{
      const of=unread.filter(u=>u.doc===i),name=docs.length>1?`${d.name}: `:"";
      const go=(u:Unread)=>`<button data-doc="${i}" data-page="${u.page}">page ${u.page}</button>`;
      const scanned=of.filter(u=>u.scanned),logs=of.filter(u=>!u.scanned&&u.log),other=of.filter(u=>!u.scanned&&!u.log).map(u=>u.page);
      for(const why of new Set(scanned.map(u=>u.error))){
        const pages=scanned.filter(u=>u.error===why).map(u=>u.page);
        parts.push(`<li>${esc(name)}${pages.length===1?"Page":"Pages"} ${pageRanges(pages)}: scanned, not read: ${esc(why)}.</li>`);
      }
      for(const u of logs)parts.push(`<li>${esc(name)}${go(u)}${u.id?` (${esc(u.id)})`:""}: looks like a log, but ${esc(u.error)}.${
        u.text&&rereader&&u.error!==FEET_DEPTH_REASON?` <button class="dr-ocr-page" data-reread-doc="${i}" data-reread-page="${u.page}">Read by OCR</button>`:""}${
        mapper&&u.error!==FEET_DEPTH_REASON?` <button data-doc="${i}" data-page="${u.page}" data-map>Map columns</button>`:""}</li>`);
      if(other.length)parts.push(`<li>${esc(name)}${other.length===1?"Page":"Pages"} ${pageRanges(other)}: no borehole log found${mapper?". If one is there, open the page and use Map columns":""}.</li>`);
    });
    const n=unread.length;
    // The pages read by OCR, grouped by why: a reason with a share in it ("2 % of it reads as words") gives the range.
    const read:string[]=[];
    docs.forEach((d,i)=>{
      const name=docs.length>1?`${d.name}: `:"",groups=new Map<string,{pages:number[];shares:number[]}>();
      for(const [k,why] of ocrDone){
        const [doc,page]=k.split("#").map(Number);
        if(doc!==i)continue;
        const share=/(\d+) %/.exec(why),g=why.replace(/\d+ %/,"#");
        const e=groups.get(g)??{pages:[],shares:[]};e.pages.push(page);if(share)e.shares.push(+share[1]);groups.set(g,e);
      }
      for(const [g,e] of groups){
        const lo=Math.min(...e.shares),hi=Math.max(...e.shares),why=e.shares.length?g.replace("#",lo===hi?`${lo} %`:`${lo}–${hi} %`):g;
        read.push(`<li>${esc(name)}${e.pages.length===1?"Page":"Pages"} ${pageRanges(e.pages)}: ${esc(why)}.</li>`);
      }
    });
    const m=ocrDone.size;
    unreadEl.innerHTML=(read.length?`<details><summary>${plural(m,"page")} read by OCR</summary><ul>${read.join("")}</ul></details>`:"")+
      (parts.length?`<details${!holes.length||unread.some(u=>u.error===FEET_DEPTH_REASON)?" open":""}><summary>${n?`${plural(n,"page")} not read`:"Not read"}</summary><ul>${parts.join("")}</ul></details>`:"");
  }
  function renderAll(){checks=checkDraft(holes);renderChecks();renderTabs();renderHole();renderUnread()}
  // The checks follow the typing, without redrawing the field being typed in.
  function recheck(){clearTimeout(timer);timer=setTimeout(()=>{checks=checkDraft(holes);renderChecks();renderTabs()},250)}

  // ---------- the page ----------

  const key=(doc:number,page:number)=>`${doc}#${page}`;
  // The lines a value was read from.
  function evidence(h:DraftHole,k:string):TextLine[]{
    if(k==="d:final"){
      const row=drilledLengthRow(h),d=row?.finalDepth;
      return row&&d?[d.line,d.heading,row.idLine]:[];
    }
    if(k.startsWith("r:")){
      const row=h.schedule?.match.candidates[Number(k.slice(2))];
      return row?scheduleValueLines(row):[];
    }
    if(k.startsWith("f:")){const s=h.src[k.slice(2) as Field];return s?[s]:[]}
    if(k.startsWith("l:"))return h.layers[Number(k.slice(2))]?.src??[];
    if(k.startsWith("c:"))return h.core?.runs[Number(k.slice(2))]?.src??[];
    if(k.startsWith("s:"))return h.spt?.[Number(k.slice(2))]?.src??[];
    return [];
  }
  function showPage(){
    const d=docs[view.doc];
    if(!d||closed)return;
    view.page=Math.min(Math.max(1,view.page),d.pages);
    pageNo.textContent=`Page ${view.page} of ${d.pages}${docs.length>1?` · ${d.name}`:""}`;
    $<HTMLButtonElement>(".dr-prev").disabled=view.page<=1;
    $<HTMLButtonElement>(".dr-next").disabled=view.page>=d.pages;
    // How this page was read: by OCR, and why; or from its own text, which can be read by OCR instead.
    const by=ocrDone.get(key(view.doc,view.page));
    const excluded=selectedPages.has(view.doc)&&!selectedPages.get(view.doc)!.has(view.page);
    readBy.textContent=excluded?"Excluded from extraction":by?`Read by OCR: ${by}`:"";
    ocrButton.hidden=excluded||!!by||!rereader||d.kind!=="pdf"||unread.some(u=>u.doc===view.doc&&u.page===view.page&&u.error===FEET_DEPTH_REASON);
    ocrButton.disabled=busy;
    // Columns can be pointed out on a page with no borehole read from it.
    if(mapping&&(mapping.doc!==view.doc||mapping.page!==view.page))mapping=null;
    const readHere=holes.some(h=>h.doc===view.doc&&h.pages.includes(view.page));
    mapButton.hidden=!mapper||excluded||readHere&&!mapping;
    mapButton.textContent=mapping?"Stop mapping":"Map columns";
    mapButton.disabled=busy;
    columnReview.show(view.doc,view.page,mapper?.suggest,ready&&!excluded&&!busy&&!saving&&!mapping);
    kilicEyeReview.show(view.doc,view.page,mapper?.kilicEye,ready&&!excluded&&!busy&&!saving&&!mapping);
    const size=sizes.get(key(view.doc,view.page))??{width:1275,height:1650};
    const fit=Math.max(240,scroller.clientWidth-24),css=Math.round(fit*(ZOOMS[view.zoom]??1));
    sheet.style.width=`${css}px`;
    sheet.style.aspectRatio=`${size.width} / ${size.height}`;
    const now=key(view.doc,view.page),target=`${now}/${css}/${window.devicePixelRatio}`;
    drawBoxes();
    if(renderKey===target)return;
    renderKey=target;
    const canvas=document.createElement("canvas");
    // Another page clears at once; the same page, zoomed, stays until it is drawn again.
    if(now!==shown)sheet.querySelector("canvas")!.replaceWith(document.createElement("canvas"));
    shown=now;
    job?.cancel();
    const j=d.render(view.page,canvas,css);
    job=j;
    j.done.then(()=>{if(job===j&&!closed)sheet.querySelector("canvas")!.replaceWith(canvas)},err=>{
      if(job===j&&!closed){renderKey="";pageNote.textContent=`This page could not be drawn: ${(err as Error).message}`}
    });
  }
  function drawBoxes(){
    const h=holes[current],size=sizes.get(key(view.doc,view.page));
    pageNote.textContent="";
    // Pointing out columns: every line of the page can be tapped.
    if(mapping&&mapping.doc===view.doc&&mapping.page===view.page){
      const m=mapping;
      boxes.innerHTML=size?m.lines.map((read,i)=>{const l=read.shown??read;return `<div class="dr-box map${read===m.depth?" on":""}" data-line="${i}" title="${esc(read.text)}" style="left:${(l.x0/size.width*100).toFixed(3)}%;top:${(l.y0/size.height*100).toFixed(3)}%;width:${((l.x1-l.x0)/size.width*100).toFixed(3)}%;height:${((l.y1-l.y0)/size.height*100).toFixed(3)}%"></div>`}).join(""):"";
      pageNote.textContent=m.depth?"Now tap a description of a layer.":"Tap a depth written beside a layer: a base, a top or a range.";
      return;
    }
    if(!h||!size||h.doc!==view.doc){boxes.innerHTML="";return}
    const out:string[]=[];
    const box=(read:TextLine,k:string,flag:boolean,title:string)=>{
      if(read.page!==view.page)return;
      // A line of a page read turned is shown where it is on the page.
      const l=read.shown??read;
      out.push(`<div class="dr-box${flag?" flag":""}${k===active?" on":""}" data-key="${k}" title="${esc(title)}" style="left:${(l.x0/size.width*100).toFixed(3)}%;top:${(l.y0/size.height*100).toFixed(3)}%;width:${((l.x1-l.x0)/size.width*100).toFixed(3)}%;height:${((l.y1-l.y0)/size.height*100).toFixed(3)}%"></div>`);
    };
    for(const f of FIELDS){const s=h.src[f.key];if(s)box(s,`f:${f.key}`,!!h.flags[f.key],`${f.label}: ${h.values[f.key]}`)}
    if(active.startsWith("r:")||active==="d:final")for(const line of evidence(h,active))box(line,active,false,line.text);
    h.layers.forEach((l,k)=>l.src.forEach(s=>box(s,`l:${k}`,!!l.flag,`Layer ${k+1}: ${l.from}–${l.to} m${l.unit?`, ${l.unit}`:""}`)));
    h.core?.runs.forEach((r,k)=>r.src.forEach(s=>box(s,`c:${k}`,false,`Core run ${r.run}: ${r.from??"?"}–${r.to??"?"} m`)));
    h.spt?.forEach((t,k)=>t.src.forEach(s=>box(s,`s:${k}`,false,`SPT at ${t.depth} m: ${t.blows} blows${t.penetration?` over ${t.penetration} mm`:""}`)));
    boxes.innerHTML=out.join("");
    if(!out.length)pageNote.textContent=h.pages.includes(view.page)?"":`Nothing of ${label(h)} was read on this page.`;
  }
  // Lights a value and its boxes; `turn` also brings its first box into view, turning the page where needed.
  function setActive(k:string,turn=false){
    const redraw=active.startsWith("r:")||k.startsWith("r:")||active==="d:final"||k==="d:final";
    active=k;
    if(redraw)drawBoxes();
    for(const e of el.querySelectorAll<HTMLElement>("[data-key]"))e.classList.toggle("on",!!k&&e.dataset.key===k);
    if(!turn||!k)return;
    const h=holes[current],first=evidence(h,k).find(l=>l.page!==undefined);
    if(!first)return;
    if(view.doc!==h.doc||view.page!==first.page){view.doc=h.doc;view.page=first.page!;showPage()}
    const b=boxes.querySelector<HTMLElement>(`[data-key="${k}"]`);
    if(b){
      const s=scroller.getBoundingClientRect(),r=b.getBoundingClientRect();
      if(r.top<s.top+30||r.bottom>s.bottom-30)scroller.scrollBy({top:r.top-s.top-s.height/3,behavior:"smooth"});
      if(r.left<s.left||r.right>s.right)scroller.scrollBy({left:r.left-s.left-24,behavior:"smooth"});
    }
  }
  function select(i:number){
    current=i;active="";
    const h=holes[i];
    renderTabs();renderHole();
    if(h){view.doc=h.doc;view.page=h.pages[0];showPage();scroller.scrollTo({top:0})}
  }
  // Goes to a value: its borehole, its field or row (focused), and its box.
  function go(hole:number,k:string){
    if(hole!==current)select(hole);
    if(!k)return;
    const target=k.startsWith("f:")?panel.querySelector<HTMLElement>(`[data-field="${k.slice(2)}"]`):panel.querySelector<HTMLElement>(`tr[data-key="${k}"] input`);
    target?.focus();
    setActive(k,true);
  }
  new ResizeObserver(()=>{if((ready||shown)&&scroller.clientWidth)showPage()}).observe(scroller);

  // ---------- editing ----------

  function accept(k:string){
    const h=holes[current];
    if(k.startsWith("f:")){
      const f=k.slice(2) as Field,r=f==="water"?h.waterEvidence:h.evidence;
      if(r)acceptEvidenceField(r,f==="water"?"depth":evidenceField(f));
    }else{
      const r=h.layers[Number(k.slice(2))]?.evidence;
      if(r)acceptEvidenceField(r,"to");
    }
  }
  function unflag(k:string){
    const h=holes[current];
    if(k.startsWith("f:"))delete h.flags[k.slice(2) as Field];
    else delete h.layers[Number(k.slice(2))].flag;
    for(const e of panel.querySelectorAll<HTMLElement>(`[data-key="${k}"]`)){e.classList.remove("flag");e.querySelector(".dr-flag")?.remove();if(e.classList.contains("dr-why"))e.remove()}
    for(const b of boxes.querySelectorAll(`[data-key="${k}"]`))b.classList.remove("flag");
  }
  function insertLayer(at:number){
    const h=holes[current],before=h.layers[at-1],after=h.layers[at];
    h.layers.splice(at,0,{from:before?.to??"0",to:after?.from&&after.from!==before?.to?after.from:"",unit:"",description:"",autoUnit:true,src:[]});
    edited=true;renderAll();
    panel.querySelector<HTMLInputElement>(`tr[data-key="l:${at}"] input[data-c="${before?"to":"from"}"]`)?.focus();
  }
  el.addEventListener("click",e=>{
    const t=e.target as HTMLElement,b=t.closest<HTMLButtonElement>("button");
    const boxEl=t.closest<HTMLElement>(".dr-box");
    if(boxEl){if(boxEl.dataset.line!==undefined){void pick(Number(boxEl.dataset.line));return}go(current,boxEl.dataset.key!);return}
    if(!b)return;
    if(b.classList.contains("dr-cancel")){cancel();return}
    if(b.classList.contains("dr-ocr")){void reread(view.doc,view.page);return}
    if(b.classList.contains("dr-map")){startMapping();return}
    if(b.dataset.map!==undefined){view.doc=Number(b.dataset.doc);view.page=Number(b.dataset.page);mapping=null;startMapping();scroller.scrollTo({top:0});return}
    if(b.dataset.rereadPage){void reread(Number(b.dataset.rereadDoc),Number(b.dataset.rereadPage));return}
    if(b.classList.contains("dr-use")){void use();return}
    if(b.hasAttribute("data-depth-view")){setActive("d:final",true);return}
    if(b.hasAttribute("data-depth-use")){
      const h=holes[current];
      try{useDrilledLength(h,page=>sizes.get(key(h.doc,page)))}
      catch(error){say((error as Error).message);return}
      edited=true;renderAll();setActive("d:final",true);say("Drilled length applied to final depth.");return;
    }
    if(b.dataset.scheduleView!==undefined){setActive(`r:${b.dataset.scheduleView}`,true);return}
    if(b.dataset.scheduleUse!==undefined||b.hasAttribute("data-schedule-keep")){
      const h=holes[current],choice=b.dataset.scheduleUse===undefined?"keep":Number(b.dataset.scheduleUse);
      try{decideSchedule(h,choice,page=>sizes.get(key(h.doc,page)))}
      catch(error){say((error as Error).message);return}
      edited=true;renderAll();
      if(choice!=="keep")setActive(`r:${choice}`,true);else drawBoxes();
      say(choice==="keep"?"Current collar fields retained.":"Selected collar schedule values applied.");
      return;
    }
    if(b.dataset.go!==undefined){go(Number(b.dataset.hole),b.dataset.go);return}
    if(b.dataset.hole!==undefined){select(Number(b.dataset.hole));return}
    if(b.dataset.verifyDescription!==undefined){
      const layer=holes[current].layers[Number(b.dataset.verifyDescription)];
      if(layer){
        delete layer.verifyDescription;
        if(layer.evidence)acceptEvidenceField(layer.evidence,"description");
        edited=true;renderAll();drawBoxes();
      }
      return;
    }
    if(b.dataset.verifySpt!==undefined){
      const test=holes[current].spt?.[Number(b.dataset.verifySpt)];
      if(test){delete test.verifyPair;edited=true;renderAll();drawBoxes()}
      return;
    }
    if(b.dataset.ok){accept(b.dataset.ok);unflag(b.dataset.ok);edited=true;recheck();return}
    if(b.dataset.page){view.doc=Number(b.dataset.doc);view.page=Number(b.dataset.page);showPage();scroller.scrollTo({top:0});return}
    if(b.classList.contains("dr-prev")||b.classList.contains("dr-next")){view.page+=b.classList.contains("dr-next")?1:-1;showPage();scroller.scrollTo({top:0});return}
    if(b.dataset.zoom!==undefined){const z=Number(b.dataset.zoom);view.zoom=z?Math.min(ZOOMS.length-1,Math.max(0,view.zoom+z)):0;showPage();return}
    if(b.classList.contains("dr-add")){insertLayer(holes[current].layers.length);return}
    if(b.classList.contains("dr-ins")){insertLayer(Number(b.dataset.layer)+1);return}
    if(b.classList.contains("dr-del")){holes[current].layers.splice(Number(b.dataset.layer),1);edited=true;active="";renderAll();drawBoxes();return}
    if(b.classList.contains("dr-sdel")){holes[current].spt?.splice(Number(b.dataset.spt),1);edited=true;active="";renderAll();drawBoxes();return}
  });
  el.addEventListener("change",e=>{
    const t=e.target as HTMLInputElement;
    if(t.dataset.use===undefined)return;
    holes[Number(t.dataset.use)].use=t.checked;edited=true;
    checks=checkDraft(holes);renderChecks();renderTabs();
  });
  el.addEventListener("input",e=>{
    const t=e.target as HTMLInputElement|HTMLTextAreaElement,h=holes[current];
    if(!h)return;
    if(t.dataset.field){
      const f=t.dataset.field as Field;
      const r=f==="water"?h.waterEvidence:h.evidence;
      if(r)changeEvidenceField(r,f==="water"?"depth":evidenceField(f),t.value,"Edited in document review");
      if(f==="id")for(const row of [h.waterEvidence,...h.layers.map(l=>l.evidence)])if(row)changeEvidenceField(row,"boreholeId",t.value,"Borehole renamed in document review");
      h.values[f]=t.value;
      if(f==="final"&&h.schedule)delete h.schedule.depthForId;
      if(h.schedule&&(f==="id"||f==="final"||positionFields.some(k=>k===f))){
        const slot=panel.querySelector<HTMLElement>(".dr-schedule-slot");
        if(slot)slot.innerHTML=schedulePanel(h);
      }
      if(h.flags[f])unflag(`f:${f}`);
    }else if(t.dataset.layer!==undefined){
      const k=Number(t.dataset.layer),l=h.layers[k],c=t.dataset.c as "from"|"to"|"unit"|"description";
      if(l.evidence)changeEvidenceField(l.evidence,c,t.value,"Edited in document review");
      l[c]=t.value;
      if(c==="unit")l.autoUnit=false;
      // A unit the rules gave follows its description.
      if(c==="description"&&l.autoUnit){l.unit=unitFor(t.value);if(l.evidence)changeEvidenceField(l.evidence,"unit",l.unit,"Unit rules applied to the edited description");const u=panel.querySelector<HTMLInputElement>(`input[data-layer="${k}"][data-c="unit"]`);if(u)u.value=l.unit}
      if(t instanceof HTMLTextAreaElement)fit(t);
      if(c==="description"&&l.verifyDescription){
        delete l.verifyDescription;
        panel.querySelector(`[data-verify-row="${k}"]`)?.remove();
      }
      if(c==="to"&&l.flag)unflag(`l:${k}`);
      if(c==="to"&&h.schedule)panel.querySelector<HTMLElement>(".dr-schedule-slot")!.innerHTML=schedulePanel(h);
    }else if(t.dataset.spt!==undefined){
      const test=h.spt?.[Number(t.dataset.spt)];
      if(!test)return;
      test[t.dataset.c as "depth"|"blows"|"penetration"]=t.value;
      if(t.dataset.c==="penetration"&&test.refusal&&(num(t.value)??0)>=300)delete test.refusal;
    }else return;
    edited=true;
    recheck();
  });
  el.addEventListener("focusin",e=>{const k=(e.target as HTMLElement).closest<HTMLElement>(".dr-hole [data-key]")?.dataset.key;if(k&&k!==active)setActive(k,true)});
  el.addEventListener("pointerover",e=>{
    const k=(e.target as HTMLElement).closest<HTMLElement>(".dr-hole [data-key],.dr-box")?.dataset.key;
    if(k&&k!==active)setActive(k);
  });
  el.addEventListener("keydown",e=>{if(e.key==="Escape"&&!(e.target as Element).closest("input,textarea,select")){e.stopPropagation();cancel()}});

  // ---------- reading a page again by OCR ----------

  // The page is read by OCR and the document's logs read again; the corrections made to its boreholes are lost, so
  // that is asked first where any were made.
  async function reread(doc:number,page:number){
    if(!rereader||busy||saving||selectedPages.has(doc)&&!selectedPages.get(doc)!.has(page))return;
    if(edited&&holes.some(h=>h.doc===doc)&&!confirm(`Read page ${page} by OCR? The boreholes of ${docs[doc].name} are read again, and the corrections made to them are lost.`))return;
    busy=true;$(".dr-side").inert=true;useButton.disabled=true;showPage();say(`Reading page ${page} of ${docs[doc].name} by OCR…`);
    try{
      const r=await rereader(doc,page);
      if(closed)return;
      holes=[...holes.filter(h=>h.doc<doc),...r.holes,...holes.filter(h=>h.doc>doc)];
      unread=[...unread.filter(u=>u.doc!==doc),...r.unread].sort((a,b)=>a.doc-b.doc||a.page-b.page);
      for(const k of [...ocrDone.keys()])if(k.startsWith(`${doc}#`))ocrDone.delete(k);
      for(const o of r.ocr)ocrDone.set(key(o.doc,o.page),o.why);
      captureDraftEvidence(r.holes,sources,(d,p)=>sizes.get(key(d,p)));
      busy=false;
      renderAll();
      const at=holes.findIndex(h=>h.doc===doc&&h.pages.includes(page));
      if(at>=0)select(at);else{current=Math.min(current,Math.max(0,holes.length-1));renderTabs();renderHole();view.doc=doc;view.page=page;showPage()}
      say(at>=0?`Page ${page} read by OCR: ${label(holes[at])} read again.`:`Page ${page} read by OCR: no borehole log found on it.`);
    }catch(err){if(!closed)say(`Page ${page} could not be read by OCR: ${(err as Error).message}`)}
    finally{busy=false;if(!closed){$(".dr-side").inert=false;renderChecks();showPage()}}
  }

  // ---------- columns pointed out ----------

  // A page whose log was not read: the reviewer taps a depth and then a description, and the document is read again with
  // those two columns, on that page and on every page laid out alike.
  function startMapping(){
    if(!mapper||busy)return;
    if(mapping){mapping=null;showPage();say("Mapping stopped.");return}
    const lines=mapper.lines(view.doc,view.page);
    if(!lines?.length){say("This page has no text to point at: read it by OCR first.");return}
    mapping={doc:view.doc,page:view.page,lines};
    showPage();
    say("Tap a depth, then a description.");
  }
  const DEPTH=/^\s*\d+(?:[.,]\d+)?(?:\s*(?:-|–|—|~|〜|to)\s*\d+(?:[.,]\d+)?)?\s*(?:m\.?)?\s*$/i;
  async function pick(i:number){
    const m=mapping,l=m?.lines[i];
    if(!m||!l||busy)return;
    if(!m.depth){
      if(!DEPTH.test(l.text)){say("That is not a depth: tap a number such as 2.40, or a range such as 1.20–2.40.");return}
      m.depth=l;drawBoxes();say("Now tap a description.");return;
    }
    if(!/\p{L}/u.test(l.text)){say("Tap a line of description, with words in it.");return}
    const size=sizes.get(key(m.doc,m.page));
    if(size)await applyMapping({depth:{x0:m.depth.x0,x1:m.depth.x1},text:{x0:l.x0,x1:l.x1},width:size.width});
  }
  async function applyMapping(c:ColumnMapping,m=mapping,pageOnly=false){
    if(!mapper||!m||busy)return;
    const {doc,page}=m;
    if(edited&&holes.some(h=>h.doc===doc)&&!confirm(pageOnly
      ?`Apply these columns to page ${page}? This replaces corrections on boreholes whose source pages change or include this page.`
      :`Read ${docs[doc].name} again with these columns? The corrections made to its boreholes are lost.`))return;
    busy=true;$(".dr-side").inert=true;useButton.disabled=true;say(`Reading ${docs[doc].name} with these columns…`);
    try{
      const r=await mapper.read(doc,page,c,pageOnly);
      if(closed)return;
      if(pageOnly)columnReview.close();
      // Preserve edits on unrelated holes with the same source pages and header.
      const other=pageOnly?holes.filter(h=>h.doc===doc&&!h.pages.includes(page)):[];
      const fresh:DraftHole[]=[];
      const next=r.holes.map(h=>{
        const i=h.pages.includes(page)?-1:other.findIndex(old=>old.pages.join(",")===h.pages.join(",")&&old.src.id?.cx===h.src.id?.cx&&old.src.id?.cy===h.src.id?.cy);
        if(i>=0)return other.splice(i,1)[0];
        fresh.push(h);return h;
      });
      holes=[...holes.filter(h=>h.doc<doc),...next,...holes.filter(h=>h.doc>doc)];
      unread=[...unread.filter(u=>u.doc!==doc),...r.unread].sort((a,b)=>a.doc-b.doc||a.page-b.page);
      captureDraftEvidence(fresh,sources,(d,p)=>sizes.get(key(d,p)));
      const mapped=r.holes.filter(h=>h.layout==="mapped"),at=holes.findIndex(h=>h.doc===doc&&h.pages.includes(page));
      // Where nothing was read, other lines can be pointed at.
      mapping=at>=0||pageOnly?null:{doc,page,lines:m.lines};
      busy=false;
      renderAll();
      if(at>=0)select(at);else showPage();
      say(at>=0&&pageOnly?`Applied the reviewed Qwen column selection to page ${page}.`:at>=0?`Read with these columns: ${plural(mapped.length,"borehole")} on ${plural(new Set(mapped.flatMap(h=>h.pages)).size,"page")}.`
        :"Nothing could be read with these columns: tap another depth, then a description.");
    }catch(err){if(!closed)say(`These columns could not be read: ${(err as Error).message}`)}
    finally{busy=false;if(!closed){$(".dr-side").inert=false;renderChecks();showPage()}}
  }

  // Kilic-Eye's reading of a page replaces the boreholes read from that page (asking first if they were corrected).
  async function applyKilicEye(doc:number,page:number,drafts:DraftHole[]){
    if(busy||saving||closed||view.doc!==doc||view.page!==page)return false;
    const replaced=holes.filter(h=>h.doc===doc&&h.pages.includes(page));
    const multi=replaced.some(h=>h.pages.length>1);
    if(replaced.length&&(multi||edited)){
      const loss=[multi?"This removes the other sheets from the multi-page draft.":"",edited?"This also removes your corrections to the replaced logs.":""].filter(Boolean).join(" ");
      if(!confirm(`Replace ${plural(replaced.length,"borehole")} with Kilic-Eye's reading of page ${page}? ${loss}`))return false;
    }
    const keep=holes.filter(h=>!replaced.includes(h));
    const before=keep.filter(h=>h.doc<doc||h.doc===doc&&Math.min(...h.pages)<page),after=keep.filter(h=>!before.includes(h));
    holes=[...before,...drafts,...after];
    unread=unread.filter(u=>!(u.doc===doc&&u.page===page));
    captureDraftEvidence(drafts,sources,(d,p)=>sizes.get(key(d,p)));
    renderAll();select(before.length);showPage();
    say(`Using Kilic-Eye's reading for page ${page}: ${plural(drafts.length,"borehole")}. Check every flagged value against the page.`);
    return true;
  }

  // ---------- leaving ----------

  function cancel(){
    if(edited&&!confirm("Close the review? The corrections made in it are lost."))return;
    close();
  }
  async function sourcePages(used:DraftHole[]):Promise<EvidenceSource[]>{
    const selected=new Map<number,Set<number>>();
    for(const h of used){
      const pages=selected.get(h.doc)??new Set<number>();
      for(const r of [h.evidence,h.values.water.trim()?h.waterEvidence:undefined,...h.layers.map(l=>l.evidence)])if(r)
        for(const f of Object.values(r.fields))for(const box of f.boxes)pages.add(box.page);
      if(!pages.size&&h.pages[0])pages.add(h.pages[0]);
      selected.set(h.doc,pages);
    }
    const out:EvidenceSource[]=sources.map(s=>({...s,pages:[]})),max=1200;
    let total=0;
    for(const [doc,pages] of selected)for(const page of [...pages].sort((a,b)=>a-b)){
      if(closed)throw new Error("The review was closed.");
      const dimensions=sizes.get(key(doc,page));
      if(!dimensions)throw new Error(`${docs[doc].name}, page ${page}: its dimensions are unavailable.`);
      say(`Keeping source page ${page} of ${docs[doc].name}…`);
      const scale=Math.min(1,max/Math.max(dimensions.width,dimensions.height));
      const width=Math.max(1,Math.round(dimensions.width*scale)),height=Math.max(1,Math.round(dimensions.height*scale));
      const canvas=document.createElement("canvas"),ratio=Math.min(window.devicePixelRatio||1,3);
      // Doc.render multiplies CSS width by the display ratio. Divide it here so saved evidence stays bounded on
      // phones as well as desktops, then resample explicitly to the target size.
      const drawing=docs[doc].render(page,canvas,width/ratio);captureJob=drawing;await drawing.done;
      if(closed)throw new Error("The review was closed.");
      const snapshot=document.createElement("canvas");snapshot.width=width;snapshot.height=height;
      const draw=()=>{const ctx=snapshot.getContext("2d")!;ctx.fillStyle="#fff";ctx.fillRect(0,0,snapshot.width,snapshot.height);ctx.drawImage(canvas,0,0,snapshot.width,snapshot.height)};
      draw();let image=snapshot.toDataURL("image/png");
      // High-detail photographs compress less well than log text. Reduce the snapshot, preserving its proportions,
      // until it fits the portable evidence limit; the original document itself is never embedded.
      while(image.length>1_350_000&&Math.max(snapshot.width,snapshot.height)>320){
        snapshot.width=Math.max(1,Math.round(snapshot.width*0.75));snapshot.height=Math.max(1,Math.round(snapshot.height*0.75));draw();image=snapshot.toDataURL("image/png");
      }
      if(image.length>1_350_000)throw new Error(`${docs[doc].name}, page ${page}: the source snapshot is too large to save.`);
      total+=(image.length-image.indexOf(",")-1)*0.75;
      if(total>30*1024*1024)throw new Error("These source pages exceed 30 MB. Read fewer documents together.");
      out[doc].pages.push({page,width:snapshot.width,height:snapshot.height,image});
    }
    captureJob=null;
    return out;
  }
  async function use(){
    if(saving||busy)return;
    checks=checkDraft(holes);
    renderChecks();renderTabs();
    const errors=checks.filter(c=>c.level==="error");
    if(errors.length){say(`Fix the ${plural(errors.length,"problem")} marked first.`);go(errors[0].hole,where(errors[0]));return}
    const used=holes.filter(h=>h.use),files=docs.map(d=>d.name);
    const notes=checks.filter(c=>c.level!=="error").map(c=>`${label(holes[c.hole])}: ${c.text}`);
    if(used.some(h=>Number.isFinite(num(h.values.x)??NaN)))notes.push("Check the project coordinate system against the source of each easting and northing. An unassigned grid stays local until you set it under Project.");
    const names=[...new Set(used.map(h=>docs[h.doc].name))];
    saving=true;
    const controls=[...el.querySelectorAll<HTMLInputElement|HTMLButtonElement|HTMLTextAreaElement>("input,button,textarea")].filter(c=>!c.classList.contains("dr-cancel"));
    const disabled=controls.map(c=>c.disabled);controls.forEach(c=>c.disabled=true);
    try{
      const evidence=await sourcePages(used);
      if(closed)return;
      const accepted=host.onUse(draftTables(holes,files,evidence),`${plural(used.length,"borehole")} read from ${names.join(", ")}: check the tables, then build the model.`,notes);
      if(accepted===false){say("Workspace replacement cancelled. Your review remains open.");return}
      close();
    }catch(error){if(!closed)say(`The source pages could not be kept: ${(error as Error).message} Your review is still open; retry or cancel.`)}
    finally{saving=false;if(!closed)controls.forEach((c,i)=>c.disabled=disabled[i])}
  }
  function close(){
    if(closed)return;
    closed=true;
    clearTimeout(timer);job?.cancel();captureJob?.cancel();
    for(const f of closing)f();
    for(const d of docs)void d.close();
    el.remove();
    host.onClose();
  }

  return {
    element:el,
    get closed(){return closed},
    progress(text:string){sub.textContent=text},
    // What to stop when the review closes (the reading model in the middle of a page).
    onClose(f:()=>void){closing.push(f)},
    selectedPages(doc:number,pages:ReadonlySet<number>){selectedPages.set(doc,new Set(pages))},
    addDoc(d:Doc,source?:EvidenceSource){docs.push(d);sources.push(source??{id:newEvidenceId(),name:d.name,pages:[]});return docs.length-1},
    size(doc:number,page:number,width:number,height:number){
      sizes.set(key(doc,page),{width,height});
      // A scan's dimensions are known before its text. Let the reader inspect the source while OCR runs.
      if(!ready&&doc===view.doc&&page===view.page)showPage();
    },
    // The pages of a document read by OCR, and why.
    ocrRead(read:OcrRead[]){for(const o of read)ocrDone.set(key(o.doc,o.page),o.why)},
    // How to read a page again by OCR, once all documents are read.
    onReread(f:Rereader){rereader=f},
    // How to read a document again with columns pointed out on one of its pages.
    onMap(f:Mapper){mapper=f},
    show(read:DraftHole[],notRead:Unread[],failed:string[]){
      holes=read;unread=notRead;problems=failed;ready=true;
      captureDraftEvidence(holes,sources,(doc,page)=>sizes.get(key(doc,page)));
      const pages=docs.reduce((s,d)=>s+d.pages,0);
      sub.textContent=docs.length?`${docs.map(d=>d.name).join(", ")} · ${plural(pages,"page")}`:"Nothing could be read";
      renderAll();
      if(holes.length)select(0);
      else if(docs.length){view.doc=0;view.page=1;showPage()}
      (el.querySelector<HTMLElement>(".dr-tab button")??$(".dr-cancel")).focus();
    }
  };
}
