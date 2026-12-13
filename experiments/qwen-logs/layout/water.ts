/** Locate the plotted triangle in a verified Water Level column.
 * Store a review region. Never convert a symbol to a reported water reading.
 */
import {frames,rasterTools,extent,type Sheet,type ReadCrop} from "./chart";

type Tick={y:number;depth:number};
export function interpolate(ticks:Tick[],y:number){
  if(ticks.length<2||ticks.some((t,i)=>i>0&&(t.y<=ticks[i-1].y||t.depth<=ticks[i-1].depth)))throw Error("Bad axis");
  let i=0;
  while(i<ticks.length-2&&y>ticks[i+1].y)i++;
  const a=ticks[i],b=ticks[i+1];
  return Number((a.depth+(y-a.y)*(b.depth-a.depth)/(b.y-a.y)).toFixed(2));
}

export function shapes(t:ReturnType<typeof rasterTools>,x:number,w:number,y0:number,y1:number){
  const bars=t.bands(y0,y1,y=>t.ink(x-.18*w,x+.18*w,y)>.87,1);
  const out=[];
  for(const [i,a] of bars.entries()){
    const b=bars[i+1];
    if(!b)continue;
    const d=b.cy-a.cy;
    if(d<.32*w||d>.56*w)continue;
    let ok=0,empty=0;
    for(let j=1;j<=6;j++){
      const f=j/8,y=Math.round(a.cy+f*d),dx=w*.212*(1-f);
      if(t.ink(x-dx-.052*w,x-dx+.052*w,y)>.2 && t.ink(x+dx-.052*w,x+dx+.052*w,y)>.2)ok++;
      if(f<.6&&t.ink(x-.025*w,x+.025*w,y)<.15)empty++;
    }
    const under=t.bands(b.hi+1,b.hi+w*.2,y=>t.ink(x-.1*w,x+.1*w,y)>.68);
    if(ok<5||empty<3||!under.length)continue;
    out.push({start:a.cy,tip:b.cy,box:extent({x0:x-w*.28,y0:a.lo,x1:x+w*.28,y1:under.at(-1)!.hi+1})});
  }
  return out;
}
export async function marks(p:Sheet,gray:Uint8Array,read:ReadCrop,axes:Map<string,{ticks:Tick[];foot:number}>){
  const found=[];
  for(const f of frames(p)){
    const axis=axes.get(f.id);
    if(!axis)continue;
    const w=f.grid[3]-f.c;
    const rect=(a:number,b:number)=>({x0:f.c+w*a,x1:f.c+w*b,y0:f.head+.16*f.w,y1:f.top-.05*f.w});
    const title=await read(rect(.07,.5),true),unit=await read(rect(.5,.96),true);
    if(title.text.toLowerCase()!=="water"||unit.text.toLowerCase()!=="level"||Math.min(title.conf,unit.conf)<.86)continue;
    const shapesFound=shapes(rasterTools(p,gray),f.c+w*.5,w,axis.ticks[0].y,axis.foot+.05*f.w);
    for(const s of shapesFound)found.push({id:f.id,page:p.page,box:s.box,heading:extent(rect(.07,.96)),
      upper:interpolate(axis.ticks,s.start),lower:interpolate(axis.ticks,s.tip),review:true});
  }
  return found;
}
