/** Review-only reconstruction of a ruled vertical log. No filenames, answer keys,
 * model values or page numbers participate in chart detection or calibration.
 * Positions are in the same 150 dpi, top-left coordinates as PDF.js. */
import type {TextLine} from "../../../src/docread/reconstruct";
import type {Rule} from "../../../src/docread/ruling";
import type {Reading,Box} from "../../../src/docread/ocr";

export type Sheet={page:number;lines:TextLine[];width:number;height:number;drawn:Rule[];
  rasterWidth:number;rasterHeight:number;sha:string};
export type ReadCrop=(box:Box,turn?:boolean)=>Promise<Reading>;
const mid=(a:number,b:number)=>(a+b)/2;
const median=(xs:number[])=>{
  if (!xs.length) throw Error("Median of empty list");
  const s=[...xs].sort((a,b)=>a-b);
  return mid(s[Math.floor((s.length-1)/2)],s[Math.floor(s.length/2)]);
};
const round=(v:number)=>Number(v.toFixed(3));
const box=(x0:number,y0:number,x1:number,y1:number)=>({x0,y0,x1,y1});
export const extent=(l:Box)=>[l.x0,l.y0,l.x1,l.y1].map(round);
export function clusters<T>(list:T[],by:(v:T)=>number,gap:number){
  const groups:T[][]=[];
  for(const v of [...list].sort((a,b)=>by(a)-by(b))){
    const last=groups.at(-1);
    if(last && by(v)-by(last[0])<=gap)last.push(v);
    else groups.push([v]);
  }
  return groups;
}

const NUMBER=/^(?:NUMBER|BORING\s+(?:NO[.]?|NUMBER)|BOREHOLE\s+(?:NO[.]?|NUMBER))\s*:\s*([A-Z0-9][A-Z0-9./_-]*?)\s*(\(cont(?:inued)?[.]?\))?$/i;
export function frames(p:Sheet){
  const ids=p.lines.filter(l=>NUMBER.test(l.text.trim())).sort((a,b)=>a.cy-b.cy);
  const W=p.width;
  return ids.flatMap((label,i)=>{
    const [,id,continuation]=NUMBER.exec(label.text.trim())!;
    const bottom=ids[i+1]?.y0??p.height;
    const head=p.drawn.filter(r=>r.y0>label.y1 && r.y0<bottom && r.y0-label.y1<W*.25 &&
      Math.abs(r.x0-label.x0)<.08*W && r.x1-r.x0>.6*W).sort((a,b)=>a.y0-b.y0)[0];
    if(!head || !/\d/.test(id))return [];
    const headings=p.lines.filter(l=>l.cy>=label.cy&&l.cy<head.y0);
    if(!headings.some(l=>/^GROUND\s+ELEVATION\b/i.test(l.text)) ||
       !headings.some(l=>/^(?:SITE|INVESTIGATOR)\s*:/i.test(l.text)))return [];
    const rules=p.drawn.filter(r=>Math.abs(r.y0-head.y0)<.012*W && (r.y1-r.y0)>.05*W && r.y1<bottom);
    const groups=clusters(rules,r=>r.x0,.008*W);
    const grid=groups.map(rs=>median(rs.map(r=>r.x0)));
    const [x,b,c]=grid,w=c-b;
    if(grid.length<5 || b-x<.32*W || w<.04*W || w>.13*W || Math.abs(x-head.x0)>.02*W)return [];
    const top=median(rules.map(r=>r.y1));
    return [{id,continuation:!!continuation,page:p.page,idBox:extent(label),head:head.y0,top,bottom,x,b,c,w,grid}];
  });
}
export type Frame=ReturnType<typeof frames>[number];

export function rasterTools(p:Sheet,pixels:Uint8Array){
  const W=p.rasterWidth,H=p.rasterHeight;
  if(pixels.length!==W*H)throw Error("Invalid page raster size");
  const dark=(x:number,y:number)=>x>=0&&y>=0&&x<W&&y<H&&pixels[Math.round(y)*W+Math.round(x)]<155;
  function bands(from:number,to:number,ok:(y:number)=>boolean,join=1){
    const out:Array<{lo:number;hi:number;cy:number}>=[];
    for(let y=Math.max(0,Math.ceil(from));y<=Math.min(H-1,to);y++)if(ok(y)){
      const tail=out.at(-1);
      if(!tail||y-tail.hi>join)out.push({lo:y,hi:y,cy:y});
      else {tail.hi=y;tail.cy=mid(tail.lo,y)}
    }
    return out;
  }
  function ink(x0:number,x1:number,y:number){
    let sum=0;
    for(let x=Math.ceil(x0);x<x1;x++)if(dark(x,y))sum++;
    return sum/Math.max(1,x1-x0);
  }
  return {dark,bands,ink};
}
type Tools=ReturnType<typeof rasterTools>;

// A ruler runs immediately beside the hatched column. Its upper and lower
// horizontal edges and long right edge must agree before the chart is used.
export function locate(f:Frame,t:Tools){
  const {b,w,top,bottom}=f;
  const edge=t.bands(top+1,bottom,y=>t.ink(b-.06*w,b+.06*w,y)>.14,Math.ceil(.05*w))
    .find(v=>v.lo-top<.3*w && v.hi-v.lo>w);
  if(!edge)return;
  const ticks=t.bands(top+1,edge.hi+.12*w,y=>t.ink(b+.09*w,b+.26*w,y)>.72,2)
    .filter(r=>r.hi-r.lo<w*.11).map(r=>r.cy);
  const stripes=t.bands(top+1,edge.hi+.07*w,y=>t.ink(b-1.04*w,b-.1*w,y)>.92,1);
  if(!ticks.length||!stripes.length||Math.abs(edge.lo-ticks[0])>.1*w)return;
  const last=stripes.at(-1)!.hi;
  if(Math.abs(edge.hi-last)>.32*w) return;
  const foot=last-1;
  const lefts:number[]=[];
  for(let i=0;i<48;i++){
    const y=edge.lo+(foot-edge.lo)*(i+.5)/48;
    for(let x=b-w*1.55;x<b-w*.86;x++)if(t.dark(x,y)&&t.dark(x,y-2)&&t.dark(x,y+2)){
      lefts.push(x);break;
    }
  }
  if(lefts.length<24)return;
  const left=median(lefts);
  return {ticks,foot,left,origin:ticks[0],height:foot-ticks[0]};
}
export type Column=NonNullable<ReturnType<typeof locate>>;

export async function readHead(f:Frame,col:Column,read:ReadCrop){
  const {head,top,b,c,w,grid}=f;
  const cell=async(x0:number,x1:number)=>read(box(x0,head+.16*w,x1,top-.04*w),true);
  const title=await cell(b+.1*w,b+.535*w);
  const unit=await cell(b+.53*w,c-.05*w);
  const tdBox=box(col.left-.18*w,col.foot+.03*w,b+.24*w,col.foot+.35*w);
  const td=await read(tdBox);
  const tests=await cell(grid[3]+.05*w,grid[3]+(grid[4]-grid[3])*.33);
  const testType=await cell(grid[3]+.33*(grid[4]-grid[3]),grid[3]+.64*(grid[4]-grid[3]));
  const labels=[];
  for(const y of col.ticks){
    const crop=box(b+.28*w,y-.128*w,b+.91*w,y+.15*w);
    labels.push({...await read(crop),y,box:extent(crop)});
  }
  return {title,unit,td,tdBox:extent(tdBox),tests,testType,labels};
}

type ChartHead=Awaited<ReturnType<typeof readHead>>;
const tidy=(s:string)=>s.normalize("NFKC").replace(/[\s().]/g,"").toLowerCase();
const num=(v:Reading)=>v.conf>=.8 && /^[-–—]?\d{1,4}$/.test(v.text.trim())?Number(v.text.trim().replace(/^[-–—]/,"")):NaN;

// Independently read the ruler ticks. A hyphen in this very narrow crop can be
// the end of the tick itself. Accept it only on a coherent *depth* ruler.
export function calibrate(head:ChartHead,col:Column){
  if(tidy(head.title.text)!=="depth"||!["feet","ft"].includes(tidy(head.unit.text))||
     Math.min(head.unit.conf,head.title.conf)<.85)return;
  const labels=head.labels,values=labels.map(num);
  if(labels.length<2 || values.some(v=>!Number.isFinite(v)))return;
  const step=values[1]-values[0];
  if(step<=0 || values.some((v,i)=>v!==values[0]+i*step))return;
  const jumps=labels.slice(1).map((v,i)=>v.y-labels[i].y);
  const pitch=median(jumps);
  if(pitch<20 || jumps.some(v=>Math.abs(v-pitch)>.09*pitch))return;
  const depth=(y:number)=>{
    let i=0;
    while(i<labels.length-2 && y>labels[i+1].y)i++;
    return values[i]+step*(y-labels[i].y)/jumps[i];
  };
  // A terminal depth is a second source, never a scale fitted to the expected answer.
  const m=/^T\.?\s*D\.?\s*(\d{1,4}(?:[.]\d+)?)\s*['’′]?\s*[-–]?$/i.exec(head.td.text.trim());
  const final=m&&head.td.conf>.8?Number(m[1]):undefined;
  const estimate=depth(col.foot);
  // Allow half of a one-foot reading plus a two-pixel edge width. Preserve
  // the residual for review instead of snapping a contact to the end.
  const endTolerance=.5+2*step/pitch;
  if(final!==undefined && (final<=values[0]||Math.abs(final-estimate)>endTolerance))return;
  return {depth,start:values[0],step,pitch,values,estimate,final};
}
export type Scale=NonNullable<ReturnType<typeof calibrate>>;

// Follow a separator through the bend before the hatched column. A label can
// sit well above or below its contact. The endpoint on the column is the measurement.
function follow(t:Tools,col:Column,f:Frame,y:number){
  const {left}=col;
  const path:number[]=[];
  for(let x=Math.round(left-.82*f.w);x<Math.floor(left)-2;x++){
    const runs=t.bands(y-5,y+5,i=>t.dark(x,i));
    const closest=runs.sort((a,b)=>Math.abs(a.cy-y)-Math.abs(b.cy-y))[0];
    if(closest && closest.hi-closest.lo<7 && Math.abs(closest.cy-y)<3)y=closest.cy;
    else if(!closest)continue;
    path.push(y);
  }
  if(path.length<.55*f.w)return;
  return median(path.slice(-3));
}
export function trace(f:Frame,col:Column,s:Scale,t:Tools,rules:Rule[]){
  const width=col.left-f.x;
  const horizontals=rules.filter(r=>r.y0>col.origin+.035*s.pitch && r.y0<col.foot-.03*s.pitch &&
    Math.abs(r.x0-f.x)<.12*width && r.x1>f.x+.64*width && r.x1<=f.b+.55*f.w &&
    Math.abs(r.y1-r.y0)<.09*f.w);
  const contacts=[];
  for(const group of clusters(horizontals,r=>mid(r.y0,r.y1),.085*f.w)){
    const start=median(group.map(r=>r.y1));
    const y=follow(t,col,f,start);
    if(y===undefined)return;
    const measured=s.depth(y);
    if(measured<=s.start || measured>=s.estimate || Math.abs(y-start)>.58*f.w)return;
    contacts.push({base:round(measured),page:f.page,method:"drawn",box:extent(box(f.x,Math.min(start,y)-2,col.left,Math.max(start,y)+2)),
      contact:[round(col.left),round(y)],offset:round(y-start)});
  }
  return contacts;
}

export type FieldTest={depth:number;n:number|null;refusal:boolean;page:number;box:number[];literal:string;confidence:number;driveInches?:number};
export function blow(reading:Reading){
  const literal=reading.text.trim();
  if(reading.conf<.9)return;
  const m=/^(\d{1,3})(?:\s*\/\s*(\d{1,2})\s*(?:"|”|″|''|in\.?)?)?$/.exec(literal);
  if(!m || Number(m[1])>300)return;
  if(m[2]!==undefined && (+m[2]<=0||+m[2]>=12))return;
  return {literal,n:+m[1],refusal:m[2]!==undefined,...(m[2]===undefined?{}:{driveInches:+m[2]})};
}
async function tests(f:Frame,col:Column,h:ChartHead,s:Scale,t:Tools,read:ReadCrop){
  const found:FieldTest[]=[];
  if(tidy(h.tests.text)!=="blow"||tidy(h.testType.text)!=="count"||Math.min(h.tests.conf,h.testType.conf)<.88)return found;
  const a=f.grid[3],b=f.grid[4],x0=a+.06*(b-a),x1=b-.06*(b-a);
  const groups=t.bands(col.origin-.1*s.pitch,col.foot+.1*s.pitch,y=>t.ink(x0,x1,y)>.022,2);
  for(const g of groups){
    if(g.hi-g.lo<.05*s.pitch || g.hi-g.lo>.2*s.pitch)continue;
    let rect=box(x0,g.lo-3,x1,g.hi+4);
    let r=await read(rect),value=blow(r);
    if(!value){
      const xs=[];
      for(let x=Math.ceil(x0);x<x1;x++){
        for(let y=g.lo;y<=g.hi;y++)if(t.dark(x,y)){xs.push(x);break}
      }
      if(xs.length<3)continue;
      rect=box(xs[0]-4,g.lo-3,xs.at(-1)!+5,g.hi+4);
      r=await read(rect);
      value=blow(r);
    }
    if(!value)continue;
    const depth=s.depth(g.cy);
    if(depth<s.start-.25||depth>(s.final??s.estimate)+.3)continue;
    found.push({...value,depth:round(depth),page:f.page,box:extent(rect),confidence:round(r.conf)});
  }
  return found;
}

export async function measure(p:Sheet,pixels:Uint8Array,read:ReadCrop){
  const t=rasterTools(p,pixels);
  const panels=[];
  for(const f of frames(p)){
    const col=locate(f,t);
    if(!col)continue;
    const h=await readHead(f,col,read);
    const scale=calibrate(h,col);
    if(!scale || (scale.start!==0)!==f.continuation)continue;
    const contacts=trace(f,col,scale,t,p.drawn);
    if(!contacts)continue;
    const continues=p.lines.some(l=>l.cy>col.foot&&l.cy<f.bottom && /continued\s+on\s+next\s+page/i.test(l.text));
    if(continues!==(scale.final===undefined))continue;
    if(continues && Math.abs(scale.estimate-scale.values.at(-1)!)>.55)continue;
    const spt=await tests(f,col,h,scale,t,read);
    const evidence={page:p.page,idBox:f.idBox,axisBox:extent(box(f.b,f.head,f.c,f.top)),unit:h.unit.text,
      ticks:h.labels.map((l,i)=>({y:l.y,depth:scale.values[i],box:l.box})),foot:col.foot,
      estimatedEnd:round(scale.estimate),printedEnd:scale.final,tdBox:h.tdBox,
      testHeader:extent(box(f.grid[3],f.head,f.grid[4],f.top))};
    const notes=p.lines.filter(l=>l.x0>f.x-.075*f.w && l.cx<col.left && l.x1<col.left+.15*f.w &&
      l.cy>col.origin-.02*f.w && l.cy<col.foot && /\p{L}/u.test(l.text) && !/see previous page/i.test(l.text))
      .sort((a,b)=>a.cy-b.cy||a.x0-b.x0).map(l=>({page:p.page,box:extent(l),text:l.text,cy:l.cy}));
    const printedGround=p.lines.find(l=>l.cy>f.idBox[3]&&l.cy<f.head&&/^ground elevation\s*:/i.test(l.text));
    const gm=printedGround?.text.match(/:\s*(-?\d+(?:\.\d+)?)\s*['′’]\s*$/);
    const ground=gm && printedGround?{value:Number(gm[1]),box:extent(printedGround),page:p.page}:undefined;
    panels.push({id:f.id,notes,ground,page:p.page,continuation:f.continuation,continues,start:scale.start,
      axisEnd:scale.values.at(-1)!,final:scale.final,contacts,spt,evidence});
  }
  return panels;
}
export type Panel=Awaited<ReturnType<typeof measure>>[number];

export function assemble(panels:Panel[]){
  const holes=[];
  for(const id of new Set(panels.map(p=>p.id))){
    const parts=panels.filter(p=>p.id===id).sort((a,b)=>a.page-b.page);
    const last=parts.at(-1)!;
    if(parts[0].continuation || last.continues || last.final===undefined)continue;
    if(parts.some((p,i)=>i>0 && (!p.continuation||!parts[i-1].continues||
      parts[i-1].page+1!==p.page || parts[i-1].axisEnd!==p.start)))continue;
    const layers=[...parts.flatMap(p=>p.contacts),{base:last.final,page:last.page,method:"printed total",box:last.evidence.tdBox}];
    if(layers.some((l,i)=>l.base<=(layers[i-1]?.base??0)))continue;
    const assigned=layers.map((l,i)=>{
      const prev=layers[i-1];
      const notes=parts.flatMap(p=>p.notes).filter(n=>{
        if(n.page>l.page || (prev&&n.page<prev.page))return false;
        if(n.page===l.page&&n.cy>=l.box[1])return false;
        if(prev&&n.page===prev.page&&n.cy<=prev.box[3])return false;
        return true;
      });
      return {...l,notes};
    });
    const end=last.final;
    const spt=parts.flatMap(p=>p.spt);
    if(spt.some((t,i)=>t.depth<0 || t.depth>end+.3 || (i>0 && t.depth<=spt[i-1].depth)))continue;
    holes.push({id,unit:"ft" as const,final:last.final,layers:assigned,spt,ground:parts[0].ground,evidence:parts.map(p=>p.evidence),
      review:true,method:"chart",pages:parts.map(p=>p.page)});
  }
  return holes;
}
