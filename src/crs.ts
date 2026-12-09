// Coordinate reference systems. A project's x, y are eastings and northings in metres in its system; geographic
// coordinates (WGS 84 and the national realisations that agree with it to within a metre or two, such as JGD2011,
// ETRS89, GDA2020 and NAD83) are converted to and from it with PROJ definitions.
import proj4 from "proj4";
import registry from "./data/crs.json";

export interface Crs { code?:string; name:string; proj4:string; note?:string }
export interface CrsEntry extends Crs { code:string; region:string; bbox:[number,number,number,number] }
export const crsRegistry=registry as CrsEntry[];

const WGS84="+proj=longlat +datum=WGS84 +no_defs";
const converters=new Map<string,proj4.Converter>();
function converter(def:string){
  let c=converters.get(def);
  if(!c){c=proj4(WGS84,def);converters.set(def,c)}
  return c;
}
export function toProjected(crs:Crs,lon:number,lat:number){const [x,y]=converter(crs.proj4).forward([lon,lat]);return {x,y}}
export function toGeographic(crs:Crs,x:number,y:number){const [lon,lat]=converter(crs.proj4).inverse([x,y]);return {lon,lat}}

const normCode=(c:string)=>{const m=c.trim().match(/^(?:epsg\s*:?\s*)?(\d+)$/i);return m?`EPSG:${m[1]}`:c.trim()};
export const findCrs=(code:string)=>crsRegistry.find(e=>e.code===normCode(code));
// Throws if PROJ cannot use the definition, or it is not a projected system in metres.
export function customCrs(definition:string,name="Custom"):Crs{
  const def=definition.trim();
  if(!/\+proj=/.test(def)||/\+proj=longlat\b/.test(def))throw new Error("A projected PROJ definition is needed, e.g. +proj=tmerc … +units=m");
  if(/\+units=(?!m\b)/.test(def)||/\+to_meter=/.test(def))throw new Error("Coordinates must be in metres (+units=m)");
  try{converter(def).forward([0,0])}catch(e){throw new Error(`PROJ cannot use this definition: ${(e as Error).message}`)}
  return {name,proj4:def};
}
// The system a project declares: a PROJ definition stored with it, or a code from the registry.
export function projectCrs(p:{crs?:string;crsCode?:string;crsProj4?:string}):Crs|null{
  if(p.crsProj4)return {code:p.crsCode,name:p.crs||p.crsCode||"Custom",proj4:p.crsProj4};
  return p.crsCode?findCrs(p.crsCode)??null:null;
}

const inside=(b:CrsEntry["bbox"],lon:number,lat:number)=>lat>=b[1]&&lat<=b[3]&&(b[0]<=b[2]?lon>=b[0]&&lon<=b[2]:lon>=b[0]||lon<=b[2]);
const area=(b:CrsEntry["bbox"])=>((b[2]-b[0]+360)%360||360)*(b[3]-b[1]);
// Superseded datums kept for existing data; offered, but never first.
const LEGACY=/^(Tokyo|JGD2000|DHDN|Monte Mario|MGI|CH1903 \/|TM75|Belge 1972|GDA94|Kandawala)\b/;
function centralMeridian(def:string){
  const zone=def.match(/\+zone=(\d+)/);
  if(zone)return -183+6*Number(zone[1]);
  const m=def.match(/\+lon_0=(-?[\d.]+)/);
  return m?Number(m[1]):NaN;
}
// Systems whose area of use contains the point. Current systems come before superseded ones; among them, the
// country with the most specific system first, then the zone whose central meridian is nearest, then the order of
// the registry, which lists each country's main system first. The WGS 84 / UTM zone comes last.
export function suggestCrs(lon:number,lat:number):CrsEntry[]{
  const national=crsRegistry.filter(e=>e.region!=="World (UTM)"&&inside(e.bbox,lon,lat));
  const specific=new Map<string,number>();
  for(const e of national)specific.set(e.region,Math.min(specific.get(e.region)??Infinity,area(e.bbox)));
  const key=(e:CrsEntry)=>[LEGACY.test(e.name)?1:0,specific.get(e.region)!,Math.abs((centralMeridian(e.proj4)||lon)-lon),crsRegistry.indexOf(e)];
  national.sort((a,b)=>{const p=key(a),q=key(b);return p[0]-q[0]||p[1]-q[1]||p[2]-q[2]||p[3]-q[3]});
  const zone=Math.min(60,Math.max(1,Math.floor((lon+180)/6)+1));
  const utm=findCrs(`EPSG:${(lat<0?32700:32600)+zone}`);
  return [...national,...(utm?[utm]:[])];
}
// The positions that fall outside a system's area of use. Coordinates declared in the wrong system usually do, and a map
// would then show the site elsewhere. (The reverse does not hold: so many systems cover so much of the world that
// eastings and northings alone fit several by chance, so they cannot name their own system.)
export function outsideArea(e:CrsEntry,positions:ReadonlyArray<{lon:number;lat:number}>){
  return positions.filter(p=>!(Number.isFinite(p.lon)&&Number.isFinite(p.lat))||!inside(e.bbox,p.lon,p.lat)).length;
}
// Every whitespace-separated word must appear in the code, name or region.
export function searchCrs(query:string,limit=50):CrsEntry[]{
  const words=query.toLowerCase().split(/\s+/).filter(Boolean);
  if(!words.length)return [];
  return crsRegistry.filter(e=>{const s=`${e.code} ${e.name} ${e.region}`.toLowerCase();return words.every(w=>s.includes(w))}).slice(0,limit);
}

// The systems a log names as printed ("MGA Zone 56", "Lambert 72", "平面直角座標系 第IX系", "ITRF96 / TM33",
// "ED50 / UTM 36N"): the registry entries that match, the most likely first. Several match where the print leaves the
// datum open (GDA2020 or GDA94 for an MGA zone; JGD2011, JGD2000 or Tokyo for a Japanese zone), and the engineer
// chooses; none is returned for a print the registry cannot match.
const ROMAN=["I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII","XIII","XIV","XV","XVI","XVII","XVIII","XIX"];
const byName=(names:string[])=>names.map(n=>crsRegistry.find(e=>e.name===n)).filter((e):e is CrsEntry=>!!e);
export function crsFromPrinted(printed:string|null|undefined):CrsEntry[]{
  if(!printed)return [];
  const t=printed.normalize("NFKC");
  // Japanese plane rectangular zones: 第IX系, IX系, 9系, "CS IX", "zone 9".
  if(/平面直角|座標系|JGD|Japan Plane|系/i.test(t)){
    const m=/第?\s*([IVX]{1,5}|\d{1,2})\s*系/.exec(t)??/(?:CS|zone)\s*([IVX]{1,5}|\d{1,2})\b/i.exec(t);
    if(m){
      const zone=/^\d+$/.test(m[1])?ROMAN[+m[1]-1]:m[1].toUpperCase();
      if(zone)return byName(["JGD2011","JGD2000","Tokyo"].map(d=>`${d} / Japan Plane Rectangular CS ${zone}`));
    }
  }
  const mga=/MGA\s*(?:94|2020)?\s*(?:zone\s*)?(\d{2})\b/i.exec(t);
  if(mga){
    const order=/GDA\s*94/i.test(t)?["GDA94","GDA2020"]:/GDA\s*2020/i.test(t)?["GDA2020","GDA94"]:["GDA2020","GDA94"];
    const found=byName(order.map(d=>`${d} / MGA zone ${mga[1]}`));
    return /GDA\s*(?:94|2020)/i.test(t)?found.slice(0,1):found;
  }
  if(/lambert\s*(?:19)?72|\bBD\s*72\b/i.test(t))return byName(["BD72 / Belgian Lambert 72"]);
  if(/lambert\s*2008/i.test(t))return byName(["ETRS89 / Belgian Lambert 2008"]);
  if(/\bRD\b|rijksdriehoek|amersfoort/i.test(t))return byName(["Amersfoort / RD New"]);
  if(/british national grid|\bOSGB\s*36\b|\bBNG\b/i.test(t))return byName(["OSGB36 / British National Grid"]);
  // Türkiye: TUREF is the national ITRF96 realisation; "TM33" is the 3-degree zone on 33°E.
  const tm=/\bTM\s*(\d{2})\b/i.exec(t);
  if(tm&&/TUREF|ITRF\s*96|Türkiye|Turkey|\bTM\s*\d{2}\b/i.test(t)){const f=byName([`TUREF / TM${tm[1]}`]);if(f.length)return f}
  const utm=/UTM\s*(?:zone\s*)?(\d{1,2})\s*([NS])?\b/i.exec(t);
  if(utm){
    const datum=/ED\s*50/i.test(t)?"ED50":/ETRS\s*89/i.test(t)?"ETRS89":/NAD\s*83/i.test(t)?"NAD83":"WGS 84";
    const hemi=utm[2]?.toUpperCase()??"N";
    const found=byName([`${datum} / UTM zone ${+utm[1]}${hemi}`]);
    if(found.length)return found;
  }
  return [];
}
