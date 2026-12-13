// No PDF, OCR weights, benchmark labels or network required.
import {strict as assert} from "node:assert";
import {calibrate,assemble,blow,frames,type Panel,type Sheet} from "./chart";
import {metric} from "./metric";
import {textLine} from "../../../src/docread/reconstruct";

let count=0;
function test(title:string,fn:()=>void){fn();count++;console.log("ok",title)}
const reading=(text:string,conf=1)=>({text,conf});
const labels=["-0","10","20"].map((s,i)=>({y:330+i*120,box:[],...reading(s)}));
const h={title:reading("Depth"),unit:reading("(feet)"),td:reading("T.D. 24.5'"),tests:reading("Blow"),
  testType:reading("count"),labels,tdBox:[]};
const col={foot:624,ticks:labels.map(l=>l.y),origin:330,left:435,height:294};
test("interpolate ruler independently of terminal depth",()=>{
  const scale=calibrate(h,col)!;
  assert.equal(scale.depth(390),5);
  assert.equal(scale.depth(600),22.5);
  assert.equal(scale.final,24.5);
});
test("a metric, doubtful or non-depth column cannot supply a foot scale",()=>{
  assert.equal(calibrate({...h,unit:reading("m")},col),undefined);
  assert.equal(calibrate({...h,title:reading("Depth",.7)},col),undefined);
  assert.equal(calibrate({...h,title:reading("Elevation")},col),undefined);
});
test("missing, misread and displaced ticks stop calibration",()=>{
  for(const change of [{text:"15"},{y:495},{conf:.5}]){
    const ticks=labels.map((l,i)=>i===1?{...l,...change}:l);
    assert.equal(calibrate({...h,labels:ticks},col),undefined);
  }
  assert.equal(calibrate({...h,labels:labels.slice(1,2)},col),undefined);
});
test("end depth must agree with the plotted length, no decimal guessing",()=>{
  assert.equal(calibrate({...h,td:reading("TD 245")},col),undefined);
  assert.equal(calibrate({...h,td:reading("TD 24 5")},col)?.final,undefined);
});
test("an unqualified high count is distinct from a short drive",()=>{
  assert.equal(blow(reading("50"))?.refusal,false);
  assert.equal(blow(reading('50/5"'))?.driveInches,5);
  assert.equal(blow(reading('50/5"'))?.refusal,true);
  assert.equal(blow(reading("0"))?.n,0);
  for(const s of ["50/12","4/27","50/0","50+","8.9","50/5.5","5OO"])
    assert.equal(blow(reading(s)),undefined);
  assert.equal(blow(reading("31",.6)),undefined);
});
const first={page:1,id:"A4",start:0,axisEnd:90,continuation:false,continues:true,
  contacts:[{page:1,base:32,method:"drawn",contact:[2,4],offset:0,box:[1,2,3,4]}],notes:[],
  evidence:{tdBox:[0,1,2,3]},spt:[]} as unknown as Panel;
const last={...first,continuation:true,continues:false,page:2,start:90,axisEnd:120,final:122.5,contacts:[]};
test("a page seam is never emitted as a layer",()=>{
  const [r]=assemble([last,first]);
  assert.deepEqual(r.layers.map(l=>l.base),[32,122.5]);
});
test("orphaned, duplicated and conflicting continuations are withheld",()=>{
  for(const pair of [[last],[first],[first,first,last],[first,{...last,page:3}],
    [first,{...last,id:"B4"}],[first,{...last,start:91}],[first,{...last,continuation:false}]]){
    assert.equal(assemble(pair).length,0);
  }
});
test("reject repeated bases and tests outside the hole",()=>{
  assert.equal(assemble([{...first,contacts:[...first.contacts,...first.contacts]},last]).length,0);
  assert.equal(assemble([first,{...last,spt:[{depth:150} as Panel["spt"][number]]}]).length,0);
});
test("a lab table containing numbers is insufficient",()=>{
  const p={width:900,height:1200,page:1,drawn:[],lines:["NUMBER: 012","Depth","Results","0.2 0.6 sand"]
    .map((s,i)=>({...textLine(s,10,i*30,120,i*30+20),page:1}))} as unknown as Sheet;
  assert.deepEqual(frames(p),[]);
  assert.deepEqual(metric([p]),[]);
});
console.log(count,"chart checks passed");
