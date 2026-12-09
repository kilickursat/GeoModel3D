import {describe,expect,it} from "vitest";
import {textLine} from "../src/docread/reconstruct";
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
    expect(h.spt).toEqual([{depth:"2.15",blows:"12",penetration:"300",src:[page[6]]},{depth:"3.15",blows:"50",penetration:"",src:[]}]);
  });
  it("converts feet and takes a base given as a level from the ground level",()=>{
    const [f]=kilicEyeDrafts({boreholes:[{borehole_id:"B-1",depth_unit:"ft",position_as_printed:null,coordinate_system_as_printed:null,
      ground_level:10,final_depth:10,groundwater_depth:null,spt:[],
      layers:[{top_depth:0,base_depth:5,base_level:null,description:"Silty SAND",material:"sand"},
              {top_depth:null,base_depth:null,base_level:4,description:"CLAY",material:"clay"}]}]},
      {doc:0,file:"x.pdf",pages:[1],ocr:true,ocrWhy:"a scanned page",lines:[]});
    expect(f.values.final).toBe("3.048");
    expect(f.layers[0].to).toBe("1.524");
    expect(f.layers[1]).toMatchObject({from:"1.524",to:"6",flag:"base from the level 4 and the ground level 10"});
    expect(f.ocr).toBe(true);
  });
  it("rejects an answer without a list of boreholes",()=>{
    expect(()=>parseKilicEyeAnswer('{"layers":[]}')).toThrow(/no list of boreholes/);
  });
});

describe("Kilic-Eye's printed coordinate system",()=>{
  const draft=(printed:string|null)=>kilicEyeDrafts({boreholes:[{borehole_id:"BH-1",depth_unit:"m",position_as_printed:"151269.0 E; 211231.0 N",
    coordinate_system_as_printed:printed,ground_level:null,final_depth:5,groundwater_depth:null,spt:[],
    layers:[{top_depth:0,base_depth:5,base_level:null,description:"CLAY",material:"clay"}]}]},{doc:0,file:"x.pdf",pages:[1],ocr:false,lines:[]})[0];
  it("is kept with the draft and named in the review",async()=>{
    const {checkDraft,printedGrid}=await import("../src/docread/draft");
    const h=draft("Lambert 72");
    expect(h.crsPrinted).toBe("Lambert 72");
    expect(printedGrid([h]).code).toBe("EPSG:31370");
    expect(checkDraft([h]).some(c=>c.level==="note"&&/Belgian Lambert 72 \(EPSG:31370\) is used/.test(c.text))).toBe(true);
  });
  it("is left for the engineer to choose when the print allows several systems",async()=>{
    const {checkDraft,printedGrid}=await import("../src/docread/draft");
    const h=draft("MGA Zone 56");
    expect(printedGrid([h]).code).toBeUndefined();
    expect(checkDraft([h]).find(c=>/MGA Zone 56/.test(c.text))?.text).toMatch(/GDA2020 \/ MGA zone 56 \(EPSG:7856\) or GDA94 \/ MGA zone 56 \(EPSG:28356\): after use, choose it under Coordinates/);
  });
});
