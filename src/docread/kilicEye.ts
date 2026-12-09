// Kilic-Eye in the app: the page text it reads, its pinned model, and its answer as an import draft.
// Kilic-Eye (TUSTResearcher/Kilic-Eye-0.8B) is Qwen3.5-0.8B fine-tuned to read a borehole log's text into one JSON
// schema. It runs in the browser (WebGPU, or WebAssembly on the CPU) like the app's other local Qwen, from a pinned
// revision of its ONNX export. Its answer is a proposal: every value goes to the review, flagged, and nothing is used
// until the engineer accepts it.
import type {TextLine} from "./reconstruct";
import {unitFor,type DraftHole,type DraftLayer,type DraftSpt,type Field} from "./draft";

export const KILIC_EYE_MODEL={id:"kilic-eye-0.8b",label:"Kilic-Eye 0.8B",repo:"TUSTResearcher/Kilic-Eye-0.8B-ONNX",
  revision:"4454f8e787f9d12d42601083f1d2fbb65857545f",downloadMiB:636,
  dtype:{embed_tokens:"q4",decoder_model_merged:"q4"}} as const;
export const KILIC_EYE_CACHE="geomodel3d-kilic-eye";
// The user message exactly as in training: an introduction, the page text, and the request.
export const KILIC_EYE_INTRO="Document text (from the PDF's text or OCR; each line placed where it is on the page)";
export const kilicEyeUserMessage=(document:string)=>`${KILIC_EYE_INTRO}:\n\n${document}\n\nReturn the boreholes as JSON.`;
// Qwen3.5 ends a turn with <|im_end|>; its saved end token is <|endoftext|>. Both stop the answer.
export const KILIC_EYE_STOP=[248046,248044] as const;
export const KILIC_EYE_VOCAB=248320;
export const KILIC_EYE_MAX_NEW_TOKENS=4000;

// The text Kilic-Eye was trained on: each page's lines laid out as on the page in monospaced text, rows of lines at
// one height, each line at its column (the same rule as experiments/qwen-logs/common.py layout_text).
export function layoutText(lines:readonly Pick<TextLine,"text"|"x0"|"y0"|"x1"|"y1">[],width:number,cols=160):string{
  if(!lines.length)return "";
  const hs=lines.map(l=>l.y1-l.y0).sort((a,b)=>a-b),h=hs[Math.floor(hs.length/2)]||10;
  const sorted=[...lines].sort((a,b)=>(a.y0+a.y1)/2-(b.y0+b.y1)/2||a.x0-b.x0);
  const rows:typeof sorted[]=[];let cur:typeof sorted=[],top:number|undefined;
  for(const l of sorted){
    const cy=(l.y0+l.y1)/2;
    if(top!==undefined&&cy-top>0.6*h){rows.push(cur);cur=[]}
    if(!cur.length)top=cy;
    cur.push(l);
  }
  rows.push(cur);
  return rows.map(row=>{
    let s="";
    for(const l of [...row].sort((a,b)=>a.x0-b.x0)){
      const col=Math.trunc(l.x0/width*cols);
      s+=(s?" ".repeat(Math.max(1,col-s.length)):" ".repeat(Math.max(0,col)))+l.text;
    }
    return s.trimEnd();
  }).join("\n");
}

export interface KilicEyePage {page:number;width:number;lines:readonly TextLine[]}
export const kilicEyeDocument=(pages:readonly KilicEyePage[])=>
  pages.map(p=>`--- page ${p.page} ---\n${layoutText(p.lines,p.width)}`).join("\n\n");

// The answer, as the schema (schema.json of the model repo) defines it.
export interface KilicEyeLayer {top_depth:number|null;base_depth:number|null;base_level:number|null;description:string;material:string}
export interface KilicEyeSpt {depth:number;n:number|null;refusal:boolean}
export interface KilicEyeBorehole {
  borehole_id:string|null;depth_unit:"m"|"ft";position_as_printed:string|null;coordinate_system_as_printed:string|null;
  ground_level:number|null;final_depth:number|null;groundwater_depth:number|null;layers:KilicEyeLayer[];spt:KilicEyeSpt[];
}
export interface KilicEyeAnswer {boreholes:KilicEyeBorehole[]}

export function parseKilicEyeAnswer(text:string):KilicEyeAnswer{
  const data=JSON.parse(text) as KilicEyeAnswer;
  if(!data||typeof data!=="object"||!Array.isArray(data.boreholes))throw new Error("Kilic-Eye returned no list of boreholes.");
  return data;
}

// A position as printed, read into a grid pair or latitude and longitude. Japanese plane rectangular grids
// (平面直角座標系) print X as the northing; UTM northings are the values in millions. Either swap is flagged.
export type ReadPosition={x:number;y:number;flag?:string}|{lat:number;lon:number;flag?:string};
export function readPrintedPosition(text:string|null|undefined,system?:string|null):ReadPosition|undefined{
  if(!text)return;
  const t=text.replace(/[′’]/g,"'").replace(/[″”]/g,'"').replace(/[゜゚]/g,"°");
  const DMS=/(\d{1,3})\s*[°度]\s*(\d{1,2})\s*['分]\s*(\d{1,2}(?:\.\d+)?)/g,dms=[...t.matchAll(DMS)];
  if(dms.length>=2){
    const deg=(m:RegExpMatchArray)=>+(+m[1]+ +m[2]/60+ +m[3]/3600).toFixed(7);
    const south=/南\s*緯|\bS\b/.test(t),west=/西\s*経|\bW\b/.test(t);
    return {lat:(south?-1:1)*deg(dms[0]),lon:(west?-1:1)*deg(dms[1])};
  }
  // Turkish practice: Y (Sağa, the easting) before X (Yukarı, the northing).
  const yx=/Y\)?\s*[:=]\s*(\d{5,7}(?:\.\d+)?).{0,30}?X\)?\s*[:=]\s*(\d{6,8}(?:\.\d+)?)/s.exec(t);
  if(yx)return {x:+yx[1],y:+yx[2]};
  const en=/(\d{5,7}(?:\.\d+)?)\s*m?E\b[\s;,/]*(\d{6,8}(?:\.\d+)?)\s*m?N\b/.exec(t);
  if(en)return {x:+en[1],y:+en[2]};
  const xy=/X[^0-9-]{0,24}(-?\d{4,7}(?:\.\d+)?).{0,80}?Y[^0-9-]{0,24}(-?\d{4,8}(?:\.\d+)?)/s.exec(t);
  if(xy){
    const X=+xy[1],Y=+xy[2];
    if(/平面直角|座標系|JGD|Japan Plane/i.test(`${system??""} ${t}`))return {x:Y,y:X,flag:"Japanese plane rectangular grid: X is the northing, so X and Y were swapped"};
    if(X>=1e6&&Y<1e6)return {x:Y,y:X,flag:"the value in millions was taken as the northing (UTM), so X and Y were swapped"};
    return {x:X,y:Y};
  }
  const dec=[...t.matchAll(/(-?\d{1,3}\.\d{3,})/g)];
  if(dec.length>=2&&Math.abs(+dec[0][1])<=90&&Math.abs(+dec[1][1])<=180)return {lat:+dec[0][1],lon:+dec[1][1]};
}

// The page line that prints a value, for the review's source highlight: the first line whose numbers include it.
function sourceOf(value:number|null|undefined,lines:readonly TextLine[]):TextLine|undefined{
  if(value===null||value===undefined||!Number.isFinite(value))return;
  return lines.find(l=>(l.text.match(/[-−+]?\d+(?:[.,]\d+)?/g)??[]).some(s=>Math.abs(+s.replace("−","-").replace(",",".")-value)<5e-4));
}
const str=(v:number|null|undefined)=>v===null||v===undefined||!Number.isFinite(v)?"":String(+v.toFixed(3));
const FLAG="read by Kilic-Eye: check it against the page";
const NOT_PRINTED="read by Kilic-Eye, but this number is not on the page: check it";

// Kilic-Eye's boreholes as import drafts. Depths in feet are converted to metres, as the review's tables are in metres.
// Every value keeps the line that prints it where one is found, and a flag; layers whose base is given only as a level
// get it from the ground level, here, not from the model.
export function kilicEyeDrafts(answer:KilicEyeAnswer,at:{doc:number;file:string;pages:number[];ocr:boolean;ocrWhy?:string;lines:readonly TextLine[]}):DraftHole[]{
  const {lines}=at;
  return answer.boreholes.map(b=>{
    const k=b.depth_unit==="ft"?0.3048:1,m=(v:number|null)=>v===null?null:v*k;
    const values={id:"",x:"",y:"",lat:"",lon:"",ground:"",final:"",water:""} as Record<Field,string>;
    const flags:Partial<Record<Field,string>>={},src:Partial<Record<Field,TextLine>>={};
    const put=(f:Field,v:number|null,printed:number|null=v)=>{
      values[f]=str(v);
      if(values[f]==="")return;
      const line=sourceOf(printed,lines);
      if(line)src[f]=line;
      flags[f]=line?FLAG:NOT_PRINTED;
    };
    values.id=b.borehole_id??"";if(values.id)flags.id=FLAG;
    const pos=readPrintedPosition(b.position_as_printed,b.coordinate_system_as_printed);
    if(pos&&"x" in pos){put("x",pos.x);put("y",pos.y);if(pos.flag)flags.x=flags.y=pos.flag}
    else if(pos){put("lat",pos.lat);put("lon",pos.lon);if(pos.flag)flags.lat=flags.lon=pos.flag}
    else if(b.position_as_printed){flags.x=`Kilic-Eye read the position as “${b.position_as_printed}”, which could not be read as coordinates`}
    put("ground",b.ground_level);put("final",m(b.final_depth),b.final_depth);put("water",m(b.groundwater_depth),b.groundwater_depth);
    const layers:DraftLayer[]=[];let previous:number|null=0;
    for(const l of b.layers){
      let base=m(l.base_depth),why:string|undefined;
      if(base===null&&l.base_level!==null&&b.ground_level!==null){base=+(b.ground_level-l.base_level).toFixed(3);why=`base from the level ${l.base_level} and the ground level ${b.ground_level}`}
      const top=l.top_depth!==null?m(l.top_depth):previous;
      const printed=l.base_depth??l.base_level,line=sourceOf(printed,lines);
      const unit=unitFor(l.description);
      layers.push({from:str(top),to:str(base),unit,description:l.description,autoUnit:true,src:line?[line]:[],
        flag:why??(printed!==null&&!line?NOT_PRINTED:FLAG)});
      previous=base;
    }
    const spt:DraftSpt[]=b.spt.map(s=>{const line=sourceOf(s.depth,lines);return {depth:str(m(s.depth)),blows:s.n===null?"":String(s.n),
      // A full test is 300 mm; a refusal stops short, and its penetration is in the printed “50/12”, not in the answer.
      penetration:s.refusal?"":"300",src:line?[line]:[]}});
    return {use:true,doc:at.doc,file:at.file,pages:at.pages,kind:"table",layout:"kilic-eye",ocr:at.ocr,...(at.ocrWhy?{ocrWhy:at.ocrWhy}:{}),
      ...(b.coordinate_system_as_printed?{crsPrinted:b.coordinate_system_as_printed}:{}),
      values,flags,src,layers,...(spt.length?{spt}:{})} satisfies DraftHole;
  });
}
