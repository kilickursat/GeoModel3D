/** Inspect native PDF tables and reduced-level columns. Reuse the app reader
 * without writing to its drafts. Each proposal has independent page evidence. */
import {readDocument,type ReadLog,type TextLine} from "../../../src/docread/reconstruct";
import {extent,type Sheet} from "./chart";
type Point={page:number;box:number[];text:string};
const point=(l:TextLine):Point=>({page:l.page!,box:extent(l),text:l.text});
const near=(a:number,b:number)=>Math.abs(a-b)<.001;
const num=(s:string)=>Number(s.replace(",",".").replace("−","-"));
const sameRow=(a:TextLine,b:TextLine)=>Math.abs(a.cy-b.cy)<.45*Math.max(1,Math.min(a.y1-a.y0,b.y1-b.y0));
function one<T>(rows:T[]){return rows.length===1?rows[0]:undefined}
function evidence(log:ReadLog,field:"id"|"ground"|"final"){
  const line=log.src?.[field];
  return line?{page:line.page,box:extent(line)}:undefined;
}

function water(lines:TextLine[],ground:number,end:number){
  const key=one(lines.filter(l=>/^water op\s*\(m\)\s*:/i.test(l.text)));
  if(!key)return;
  const value=one(lines.filter(l=>l.x0>key.x1&&sameRow(l,key)&&/^\d/.test(l.text)));
  const pair=value?.text.match(/^(\d+(?:[.,]\d+)?)\s*\(\s*([-−+]?\d+(?:[.,]\d+)?)\s*m\s*(TAW|NAP|AHD)\s*\)$/i);
  if(!value||!pair)return;
  const depth=num(pair[1]),level=num(pair[2]);
  if(depth>end||Math.abs(ground-depth-level)>.011)return;
  return {depth,level,datum:pair[3],page:value.page,box:extent(value),labelBox:extent(key)};
}

function table(log:ReadLog,p:Sheet){
  const lines=p.lines;
  const lith=one(lines.filter(l=>/^Lithologische beschrijving\b/i.test(l.text)));
  if(!lith||log.final===undefined||log.ground===undefined)return;
  const end=Math.min(p.height,...lines.filter(l=>l.cy>lith.cy&&/stratigrafie|interpretatie\s*-/i.test(l.text)).map(l=>l.cy));
  const area=lines.filter(l=>l.cy>lith.cy&&l.cy<end);
  const start=one(area.filter(l=>/^Van\s*\(m\)/i.test(l.text)));
  const to=one(area.filter(l=>/^Tot\s*\(m\)/i.test(l.text)));
  const desc=one(area.filter(l=>/^Beschrijving$/i.test(l.text)));
  if(!start||!to||!desc||!sameRow(start,to)||!sameRow(to,desc)||!(start.cx<to.cx&&to.cx<desc.cx))return;
  const cell=(hd:TextLine)=>area.filter(l=>l.cy>hd.y1&&Math.abs(l.cx-hd.cx)<.36*(to.cx-start.cx)&&
    /^\d+(?:[.,]\d+)?$/.test(l.text)).sort((a,b)=>a.cy-b.cy);
  const a=cell(start),b=cell(to);
  if(a.length!==log.layers.length||a.length!==b.length)return;
  const layers=[];
  for(const [i,l] of log.layers.entries()){
    if(!sameRow(a[i],b[i])||!near(num(a[i].text),l.from)||!near(num(b[i].text),l.to))return;
    const printed=area.filter(z=>z.x0>=desc.x0-5&&sameRow(z,b[i])&&/\p{L}/u.test(z.text));
    if(!printed.length)return;
    layers.push({base:l.to,page:p.page,method:"printed interval",box:extent(b[i]),fromBox:extent(a[i]),notes:printed.map(point)});
  }
  return {layers,water:water(lines,log.ground,log.final),spt:[],
    evidence:[{page:p.page,heading:extent(lith),from:extent(start),to:extent(to),description:extent(desc)}]};
}

function elevations(log:ReadLog,pages:Sheet[]){
  if(log.ground===undefined || log.final===undefined)return;
  const columns=[];
  for(const [i,p] of pages.entries()){
    const rl=one(p.lines.filter(l=>/^(?:R[.]?L[.]?|Reduced Level)$/i.test(l.text)));
    const scale=one(p.lines.filter(l=>/^depth\s*\(m\)$/i.test(l.text)));
    const ground=one(p.lines.filter(l=>/^surface\s+R[.]?L[.]?\s*[-−+]?\d+(?:[.,]\d+)?\s*m$/i.test(l.text)));
    const sheet=one(p.lines.filter(l=>/^sheet\s+\d+\s+of\s+\d+$/i.test(l.text)));
    const collar=one(p.lines.filter(l=>l.text.trim()===log.id));
    const index=sheet?.text.match(/\d+/g);
    if(!scale||!ground||!rl||!collar||!index||+index[0]!==i+1||+index[1]!==pages.length)return;
    if(!near(num(ground.text.match(/[-−+]?\d+(?:[.,]\d+)?/)![0]),log.ground))return;
    const ticks=p.lines.filter(l=>l.cy>scale.y1&&Math.abs(l.cx-scale.cx)<.55*Math.abs(rl.cx-scale.cx)&&/^\d+$/.test(l.text)).sort((a,b)=>a.cy-b.cy);
    if(ticks.length<3||ticks.slice(1).some((l,k)=>num(l.text)-num(ticks[k].text)!==1))return;
    const per=(ticks.at(-1)!.cy-ticks[0].cy)/(ticks.length-1);
    const depth=(cy:number)=>num(ticks[0].text)+(cy-ticks[0].cy)/per;
    if(per<=0||ticks.some(t=>Math.abs(depth(t.cy)-num(t.text))>.05))return;
    const values=p.lines.filter(l=>l.cy>rl.y1&&Math.abs(l.cx-rl.cx)<.4*Math.abs(rl.cx-scale.cx)&&/^[-−+]?\d+[.,]\d+$/.test(l.text));
    columns.push({p,rl,ground,scale,collar,ticks,depth,values});
  }
  const printed=pages.flatMap(p=>p.lines).filter(l=>/^borehole completed at\s+[\d.,]+\s*m/i.test(l.text));
  if(printed.length!==1 || !near(num(printed[0].text.match(/[\d.,]+/)![0]),log.final))return;
  const layers=[];
  for(const l of log.layers){
    const match=one(columns.flatMap(c=>c.values.filter(v=>near(log.ground!-num(v.text),l.to)&&
      Math.abs(c.depth(v.cy)-l.to)<.22)));
    if(!match)return;
    const notes=l.src.filter(v=>/\p{L}/u.test(v.text)&&!/\b(?:SPT|N[=<]|borehole completed|continued on)\b/i.test(v.text)).map(point);
    layers.push({base:l.to,page:match.page!,method:"ground minus level",level:num(match.text),box:extent(match),notes});
  }
  const spt=[];
  for(const s of log.spt??[]){
    const label=one(s.src.filter(l=>/^N\s*(?:=\s*\d+|<\s*1)$/i.test(l.text)));
    const counts=one(s.src.filter(l=>l.text.includes(",")));
    if(!label||!counts||label.page!==counts.page)continue;
    const col=columns.find(c=>c.p.page===label.page);
    if(!col||!near(Math.round(col.depth(counts.cy)*100)/100,s.depth)||
        !col.p.lines.some(l=>/^SPT$/i.test(l.text)&&l.cx>label.cx&&Math.abs(col.depth(l.cy)-s.depth)<.35))continue;
    // Preserve the censored value. Only the compatibility scorer represents it as zero.
    spt.push({depth:s.depth,n:label.text.includes("<")?null:s.blows,refusal:false,page:label.page!,box:extent(label),
      countBox:extent(counts),literal:label.text,confidence:1});
  }
  return {layers,spt,evidence:columns.map(c=>({page:c.p.page,ground:extent(c.ground),axisBox:extent(c.scale),
    level:extent(c.rl),idBox:extent(c.collar),ticks:c.ticks.map(l=>({box:extent(l),depth:num(l.text)}))}))};
}

export function metric(pages:Sheet[]){
  const result=readDocument(pages);
  const holes=[];
  for(const log of result.logs){
    if(!log.id||!log.src?.id||!log.src.ground||!log.src.final||log.final===undefined||log.ground===undefined||
       !log.layers.length||!near(log.layers.at(-1)!.to,log.final)||
       log.layers.some((r,i)=>r.to<=r.from||!near(r.from,log.layers[i-1]?.to??0)))continue;
    const group=pages.filter(p=>log.pages.includes(p.page));
    const grounded=log.kind==="table"&&group.length===1?table(log,group[0]):log.kind==="scale"?elevations(log,group):undefined;
    if(!grounded)continue;
    holes.push({id:log.id,unit:"m" as const,final:log.final,ground:{value:log.ground,...evidence(log,"ground")},pages:log.pages,
      method:log.kind,review:true,idEvidence:evidence(log,"id"),finalEvidence:evidence(log,"final"),...grounded});
  }
  return holes;
}
