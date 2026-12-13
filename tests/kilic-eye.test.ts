import {describe,expect,it} from "vitest";
import {textLine} from "../src/docread/reconstruct";
import {checkDraft,draftTables} from "../src/docread/draft";
import {projectFromTables} from "../src/tables";
import {kilicEyeDocument,kilicEyeDrafts,kilicEyeUserMessage,layoutText,parseKilicEyeAnswer,readPrintedPosition,type KilicEyeAnswer} from "../src/docread/kilicEye";

// Invented lines on an invented page; nothing here comes from a real report.
const page=[
  textLine("BH-7",40,20,90,34),textLine("GL 25.40 m",400,21,520,35),
  textLine("1.20",40,80,80,94),textLine("Soft brown CLAY",160,81,360,95),
  textLine("4.50",40,140,80,154),textLine("Dense SAND",160,141,300,155),textLine("SPT 2.15 N=12",600,142,760,156),
];

describe("Kilic-Eye page text",()=>{
  it("lays lines out at their columns, row by row, as in training",()=>{
    // The expected text is what experiments/qwen-logs/common.py layout_text gives for the same lines.
    expect(layoutText(page,1600)).toBe([
      "    BH-7                                GL 25.40 m",
      "    1.20        Soft brown CLAY",
      "    4.50        Dense SAND                                  SPT 2.15 N=12"].join("\n"));
  });
  it("numbers the pages and asks for the boreholes as in training",()=>{
    const doc=kilicEyeDocument([{page:3,width:1600,lines:page.slice(0,2)}]);
    expect(doc.startsWith("--- page 3 ---\n    BH-7")).toBe(true);
    expect(kilicEyeUserMessage("X")).toBe("Document text (from the PDF's text or OCR; each line placed where it is on the page):\n\nX\n\nReturn the boreholes as JSON.");
  });
});

describe("Kilic-Eye positions as printed",()=>{
  it("reads degrees, minutes and seconds",()=>{
    expect(readPrintedPosition("北緯 36° 19' 54\" 東経 139° 49' 23\"")).toEqual({lat:36.3316667,lon:139.8230556});
  });
  it("reads a Turkish Y (easting) before X (northing)",()=>{
    expect(readPrintedPosition("Sağa (Y): 384711.37 Yukarı (X): 4127369.01")).toEqual({x:384711.37,y:4127369.01});
  });
  it("reads eastings and northings with their letters",()=>{
    expect(readPrintedPosition("533654.0 E; 6909338.8 N")).toEqual({x:533654,y:6909338.8});
    expect(readPrintedPosition("Easting: 523641.50 Northing: 5691448.25")).toEqual({x:523641.5,y:5691448.25});
    expect(readPrintedPosition("E 654312 N 151234")).toEqual({x:654312,y:151234});
  });
  it("keeps X as the easting on Belgian and Dutch grids",()=>{
    expect(readPrintedPosition("X: 151269.0 Y: 211231.0","Lambert 72")).toEqual({x:151269,y:211231});
  });
  it("swaps X and Y on a Japanese plane rectangular grid, and says so",()=>{
    const p=readPrintedPosition("X = -12345.6 Y = 23456.7","平面直角座標系 第IX系");
    expect(p).toMatchObject({x:23456.7,y:-12345.6});
    expect(p?.flag).toMatch(/northing/);
  });
  it("gives nothing for text that is no position",()=>{
    expect(readPrintedPosition("see the location plan")).toBeUndefined();
  });
});

describe("Kilic-Eye answers as drafts",()=>{
  const answer:KilicEyeAnswer=parseKilicEyeAnswer(JSON.stringify({boreholes:[{
    borehole_id:"BH-7",depth_unit:"m",position_as_printed:"533654.0 E; 6909338.8 N",coordinate_system_as_printed:"MGA Zone 56",
    ground_level:25.4,final_depth:4.5,groundwater_depth:null,
    layers:[{top_depth:0,base_depth:1.2,base_level:null,description:"Soft brown CLAY",material:"clay"},
            {top_depth:1.2,base_depth:4.5,base_level:null,description:"Dense SAND",material:"sand"}],
    spt:[{depth:2.15,n:12,refusal:false},{depth:3.15,n:50,refusal:true}]}]}));
  const [h]=kilicEyeDrafts(answer,{doc:0,file:"log.pdf",pages:[3],ocr:false,lines:page});
  it("fills the header and links each value to the line that prints it",()=>{
    expect(h.values).toMatchObject({id:"BH-7",x:"533654",y:"6909338.8",ground:"25.4",final:"4.5",water:""});
    expect(h.src.ground?.text).toBe("GL 25.40 m");
    expect(h.flags.ground).toMatch(/Kilic-Eye/);
    expect(h.layout).toBe("kilic-eye");
  });
  it("flags a number the page does not print",()=>{
    expect(h.flags.x).toMatch(/not on the page/);
  });
  it("turns layers and tests into the review's rows",()=>{
    expect(h.layers.map(l=>[l.from,l.to,l.description])).toEqual([["0","1.2","Soft brown CLAY"],["1.2","4.5","Dense SAND"]]);
    expect(h.spt).toEqual([{depth:"2.15",blows:"12",penetration:"300",src:[page[6]]},{depth:"3.15",blows:"50",penetration:"",refusal:true,verifyPair:true,src:[]}]);
    expect(checkDraft([h]).some(c=>c.level==="error"&&c.text.includes("SPT 2"))).toBe(true);
    expect(()=>draftTables([h],["log.pdf"])).toThrow(/SPT 2/);
  });
  it("converts feet and takes a base given as a level from the ground level",()=>{
    const [f]=kilicEyeDrafts({boreholes:[{borehole_id:"B-1",depth_unit:"ft",position_as_printed:null,coordinate_system_as_printed:null,
      ground_level:10,final_depth:10,groundwater_depth:null,spt:[],
      layers:[{top_depth:0,base_depth:5,base_level:null,description:"Silty SAND",material:"sand"},
              {top_depth:null,base_depth:null,base_level:4,description:"CLAY",material:"clay"}]}]},
      {doc:0,file:"x.pdf",pages:[1],ocr:true,ocrWhy:"a scanned page",lines:[textLine("CLAY",5,2,50,12)]});
    expect(f.values.final).toBe("3.048");
    expect(f.layers[0].to).toBe("1.524");
    expect(f.values.ground).toBe("3.048");
    expect(f.layers[1]).toMatchObject({from:"1.524",to:"1.829",flag:"base from the level 4 and the ground level 10"});
    expect(f.ocr).toBe(true);
  });
  it("rejects an answer without a list of boreholes",()=>{
    expect(()=>parseKilicEyeAnswer('{"layers":[]}')).toThrow(/no list of boreholes/);
  });
});

describe("Kilic-Eye source checks through project creation",()=>{
  const draft=(lines:string[],overrides:Partial<KilicEyeAnswer["boreholes"][number]>={})=>kilicEyeDrafts({boreholes:[{
    borehole_id:"TEST-10",depth_unit:"m",position_as_printed:null,coordinate_system_as_printed:null,ground_level:5,
    final_depth:5,groundwater_depth:null,layers:[{top_depth:0,base_depth:5,base_level:null,description:"Sand",material:"sand"}],
    spt:[],...overrides}]},{doc:0,file:"test.pdf",pages:[1],ocr:false,lines:lines.map((s,i)=>textLine(s,0,12*i,500,12*i+10))})[0];
  it("uses a unique printed interval over an invented material or remark",()=>{
    const d=draft(["0.00 - 5.00   kahverengi katı kil"]);
    expect(d.layers[0].description).toBe("kahverengi katı kil");
    expect(d.layers[0].unit).not.toBe("Sand");
    const conflict=draft(["0.00 - 5.00  Clay","0.00 - 5.00  Gravel"]);
    expect(conflict.layers[0]).toMatchObject({description:"Sand",verifyDescription:true});
    expect(()=>draftTables([conflict],["test.pdf"])).toThrow(/verified description/);
  });
  it("keeps verified positions and blocks a position that could not be parsed",()=>{
    const d=draft(["0 5 Sand"],{position_as_printed:"grid 1234:see map"});
    expect(()=>draftTables([d],["test.pdf"])).toThrow(/position/);
    d.values.x="10000";d.values.y="20000";
    expect(draftTables([d],["test.pdf"]).rows.boreholes[0].slice(1,3)).toEqual(["10000","20000"]);
  });
  it("separates Japanese coordinates from a merged ID when all parts are printed",()=>{
    const merged={borehole_id:"BR-12(東)：北緯 35° 36’ 12” 東経 139° 42’ 18”"};
    const d=draft(["ボーリング名 BR-12(東)    北 緯 35° 36’ 12”","東 経 139° 42’ 18”","0 5 Sand"],merged);
    expect(d.values).toMatchObject({id:"BR-12(東)",lat:"35.6033333",lon:"139.705"});
    expect(d.flags.id).toContain("separated");
    expect(draft(["BR-12(東)","0 5 Sand"],merged).values.lat).toBe("");
  });
  it.each([["12 cm",120],["75 mm",75],["4 in",101.6]] as const)("preserves 50 blows over %s from the matching row", (raw,mm)=>{
    const d=draft(["0 5 Gravel","1.50   50/8 cm","4.50   50/"+raw+" REFUSAL"],{spt:[{depth:4.5,n:50,refusal:true}]});
    expect(projectFromTables(draftTables([d],["test.pdf"])).project.boreholes[0].spt).toEqual([{depth:4.5,blows:50,penetration:mm}]);
  });
  it("requires manual resolution of ambiguous refusal units and wrong-row blows",()=>{
    const d=draft(["0 5 Sand","4.50   50/12"],{spt:[{depth:4.5,n:50,refusal:true}]});
    expect(()=>draftTables([d],["test.pdf"])).toThrow(/actual penetration/);
    const swapped=draft(["0 5 Sand","1.50    6","3.00    10"],{spt:[{depth:1.5,n:10,refusal:false}]});
    expect(()=>draftTables([swapped],["test.pdf"])).toThrow(/blow count/);
  });
  it("converts ground level and depth to metres and respects explicitly mixed units",()=>{
    const fields={depth_unit:"ft" as const,ground_level:642,final_depth:20};
    const d=draft(["Ground elevation: 642 ft","0 5 Sand"],fields);
    expect(d.values).toMatchObject({ground:"195.682",final:"6.096"});
    expect(projectFromTables(draftTables([d],["test.pdf"])).project.boreholes[0].z).toBe(195.682);
    expect(draft(["Ground elevation: 642 m","0 5 Sand"],fields).values.ground).toBe("642");
  });
  it("preserves two depths and the full proposed text for human review if the claimed row disagrees",()=>{
    const layers=[{top_depth:0,base_depth:2,base_level:null,material:"sand",description:"Sand"},
      {top_depth:2,base_depth:5,base_level:null,material:"sand",description:"Sand"}];
    const split=draft(["0 5 Sand"],{layers});
    expect(split.layers.every(l=>l.verifyDescription)).toBe(true);
    expect(()=>draftTables([split],["test.pdf"])).toThrow(/verified description/);
    expect(draft(["5 Weathered SANDSTONE"]).layers[0].verifyDescription).toBe(true);
    const wrapped=draft(["0 5 Sand","with clay"],{layers:[{...layers[0],base_depth:5,description:"Sand with clay"}]});
    expect(wrapped.layers[0]).toMatchObject({description:"Sand with clay",verifyDescription:true});
    expect(draft(["0 5 Sand U100 Seepage"]).layers[0].verifyDescription).toBe(true);
    expect(draft(["0 5 Sand 0 5 Clay"]).layers[0].verifyDescription).toBe(true);
  });
  it("keeps SPT columns separate and gives the explicit N priority over drive increments",()=>{
    const count=(n:number)=>[{depth:1.5,n,refusal:false}];
    const log=["0 5 Sand","1.50 12 15 18 N=33"];
    expect(draft(log,{spt:count(12)}).spt![0].verifyPair).toBe(true);
    expect(draft(log,{spt:count(33)}).spt![0].verifyPair).toBeUndefined();
    expect(draft(["1.50 12 15 18"],{spt:count(12)}).spt![0].verifyPair).toBe(true);
    expect(draft(["1.50 12 CLAY"],{spt:count(12)}).spt![0].verifyPair).toBe(true);
    const side=draft(["0 5 Sand 1.50 N=12"],{spt:count(12)});
    expect(side.layers[0].description).toBe("Sand");
    expect(draftTables([side],["test.pdf"]).rows.spt[0]).toEqual(["TEST-10","1.5","12","300"]);
  });
  it("accepts a full printed drive or a correction to a wrongly predicted refusal",()=>{
    const spt=[{depth:3,n:14,refusal:true}];
    const full=draft(["0 5 Sand","3.00 14/30 cm"],{spt});
    expect(full.spt![0].refusal).toBeUndefined();
    expect(draftTables([full],["test.pdf"]).rows.spt[0][3]).toBe("300");
    const corrected=draft(["0 5 Sand","3.00 14"],{spt});
    expect(corrected.spt![0].penetration).toBe("");
    corrected.spt![0].penetration="300";
    expect(draftTables([corrected],["test.pdf"]).rows.spt[0][3]).toBe("300");
  });
  it("identifies SPT depth errors by test index",()=>{
    const d=draft(["0 5 Sand","6.00 14"],{spt:[{depth:6,n:14,refusal:false}]});
    expect(checkDraft([d]).find(c=>c.spt===0)?.text).toMatch(/below the final depth/);
  });
  it("reads labelled decimal latitude and longitude and explicitly projected metres",()=>{
    expect(readPrintedPosition("E 28.987654 N 41.012345")).toEqual({lon:28.987654,lat:41.012345});
    expect(readPrintedPosition("Lon 28.987654 Lat 41.012345")).toEqual({lon:28.987654,lat:41.012345});
    expect(readPrintedPosition("Easting: 512345.00 m Northing: 4123456.00 m")).toEqual({x:512345,y:4123456});
    expect(readPrintedPosition("E: 512345,12 N: 4123456,78")).toEqual({x:512345.12,y:4123456.78});
    expect(draft(["0 5 Sand"],{position_as_printed:"See the plan"}).unresolvedPosition).toBeUndefined();
  });
  it("recognizes the ground unit in a heading or datum label",()=>{
    expect(draft(["Elevation (ft): 1680"],{ground_level:1680}).values.ground).toBe("512.064");
    expect(draft(["Ground level: 12.35 mOD"],{ground_level:12.35,depth_unit:"ft"}).values.ground).toBe("12.35");
  });
});
