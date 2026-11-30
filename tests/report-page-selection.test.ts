import {describe,expect,it} from "vitest";
import {indexReportPage,initialPageSelection,linkPageRuns,needsPageSelection,pageSelectionSummary,recordPageAssessment} from "../src/docread/pageSelectionIndex";
import {reportPageExcerpts} from "../src/docread/reportQwen";

describe("local report page index",()=>{
  const log=(n:number)=>indexReportPage(n,["BOREHOLE LOG BH-01","Depth (m)","Description of strata","0.0 2.0 4.0 7.0","Grey clay over sand"]);
  const schedule=indexReportPage(2,["Table 3. Borehole locations","Borehole ID","Easting","Northing","BH-01 523351 181002","BH-03 525000 181222"]);
  it("identifies logs and coordinate schedules while keeping opaque and partial continuation sheets selected",()=>{
    const contents=indexReportPage(1,["Contents","1 Borehole locations ........ 10","2 Borehole logs ......... 22","Appendix 3"]);
    const uncertain=indexReportPage(4,["BH-01 continued from the previous sheet","Blue grey silty sand below gravel"]);
    const scan=indexReportPage(5,[]);
    const pages=[contents,schedule,log(3),uncertain,scan];
    expect(pages.map(p=>p.role)).toEqual(["report","schedule","log","unknown","scan"]);
    expect(needsPageSelection(pages)).toBe(true);
    expect([...initialPageSelection(pages)]).toEqual([2,3,4,5]);
    expect(schedule.lines.join(" ")).toContain("BH-01 523351 181002");
    expect(scan.lines).toEqual([]);
  });
  it("fast-tracks log-only PDFs and prompts before OCR of unclassified multipage scans",()=>{
    expect(needsPageSelection([log(1),log(2)])).toBe(false);
    const scan=indexReportPage(1,[]);
    expect(needsPageSelection([scan])).toBe(false);
    expect(needsPageSelection([scan,indexReportPage(2,[])])).toBe(true);
  });
  it("keeps interpreted Dutch formation tables out of the measured-log fast path",()=>{
    const interpreted=["DOV Boorrapport","Informele stratigrafie - 15/11/1969","Van(m) Tot(m) Beschrijving",
      "0.00 3.25 Quartair","3.25 8.25 Tertiair - Scaldisiaan","8.25 22.75 Tertiair - Antwerpiaan"];
    const appendix=indexReportPage(2,interpreted),measured=indexReportPage(1,[...interpreted,"Lithologische beschrijving","0.0 0.50 bruine zandhoudende klei"]);
    expect([measured.role,appendix.role]).toEqual(["log","interpreted"]);
    expect(needsPageSelection([measured,appendix])).toBe(true);
    expect([...initialPageSelection([measured,appendix])]).toEqual([1]);
  });
  it("applies each completed evidence question independently and preserves unasked questions",()=>{
    const collar=recordPageAssessment(undefined,"schedule","schedule");
    expect(collar).toEqual({schedule:true});
    const layers=recordPageAssessment(collar,"log","log");
    expect(layers).toEqual({log:true,schedule:true});
    expect(recordPageAssessment(layers,"log","other")).toEqual({log:false,schedule:true});
    expect(recordPageAssessment(layers,"both","other")).toEqual({log:false,schedule:false});
    expect(collar).toEqual({schedule:true});
  });
  it("keeps datum and groundwater context even where a long page otherwise looks like prose",()=>{
    const narrative=Array(6).fill("These measurements were made in the field as part of the site investigation.");
    const survey=indexReportPage(3,[...narrative,"The vertical datum is NAVD 88."]);
    const water=indexReportPage(4,[...narrative,"Water-level measurements at BH-03 were taken three days after drilling."]);
    expect([survey.role,water.role]).toEqual(["datum","water"]);
    expect([...initialPageSelection([survey,water])]).toEqual([3,4]);
  });
  it("labels proposed coordinates explicitly while allowing review of other evidence on the same page",()=>{
    const page=indexReportPage(4,["Borehole locations","Planned eastings and northings below",
      "Planned easting (m)","Planned northing (m)","BH-01 523351 181002","BH-03 525000 181222"]);
    expect(page.role).toBe("planned");
    expect(page.excerpt).toMatch(/planned easting/i);
    expect(initialPageSelection([page]).has(4)).toBe(true);
  });
  it("passes the indexed field/value window to Qwen without a second lossy sampling step",()=>{
    const prose=Array.from({length:55},(_,i)=>`Field work paragraph ${i+1} describes access and construction activities.`);
    const location=["As-drilled collar","Hole ID BH-12","Longitude (WGS84) 18.423617","Latitude (WGS84) -33.925429"];
    const p=indexReportPage(6,[...prose,...location,...prose]);
    const [{text}]=reportPageExcerpts([p]);
    expect(text).toBe(p.lines.join("\n"));
    expect(text).toContain(location.join("\n"));
    expect(text.length).toBeLessThan(prose.join("\n").length);
  });
  it("reads sheets that repeat a log's printed headings as its continuation",()=>{
    const form=["Project: invented test site","Client: example authority","Drilling method: rotary core","Logged by: A. Tester",
      "Checked by: B. Tester","Core recovery","Sample type","Remarks"];
    const rows=["Stiff brown sandy clay with occasional fine gravel and rootlets near the top",
      "Medium dense grey fine to medium sand with thin silt partings throughout",
      "Very stiff grey silty clay with shell fragments and occasional sand lenses",
      "Dense grey gravelly sand with cobbles and some boulders recovered as broken core",
      "Weathered grey mudstone recovered as stiff clay with relict rock structure"];
    const first=indexReportPage(3,["BOREHOLE LOG BH-07",...form,"Depth (m)","Description of strata","0.0 2.0 4.0 7.0","Grey clay over sand"]);
    const second=indexReportPage(4,[...form,"Sheet 2 of 3",...rows,"7.0 9.5 12.0 14.5"]);
    const third=indexReportPage(5,[...form,"Sheet 3 of 3",...rows,"14.5 16.0 18.5 20.0"]);
    expect([first.role,second.role,third.role]).toEqual(["log","report","report"]);
    const pages=linkPageRuns([first,second,third]);
    expect(pages.map(p=>p.role)).toEqual(["log","log","log"]);
    expect(pages[1].excerpt).toMatch(/^Continues the log on page 3 · /);
    expect(pages[2].excerpt).toMatch(/^Continues the log on page 4 · /);
    expect(needsPageSelection(pages)).toBe(false);
  });
  it("finds a log title in capitals after a legend block but not a log named in running text",()=>{
    const legend=["Key to symbols","Clay","Silt","Sand","Gravel","Peat","Made ground","Mudstone","Undisturbed sample","Disturbed sample","Core run"];
    expect(indexReportPage(3,[...legend,"BOREHOLE LOG BH-12","Depth (m)","0.0 2.0 4.0 7.0","Grey clay over sand"]).role).toBe("log");
    const prose=Array.from({length:11},(_,i)=>`Paragraph ${i+1} describes the drilling and the testing completed at the site.`);
    expect(indexReportPage(4,[...prose,"The borehole log for BH-12 records the depth of each layer.","0.0 2.0 4.0 7.0"]).role).toBe("report");
  });
  it("keeps report text that shares only a page header with the log before it",()=>{
    const header=["Invented Consultants","Ground investigation report","Invented test site","Draft for comment","Prepared for example authority"];
    const prose=Array.from({length:5},(_,i)=>`Paragraph ${i+1} describes the access, the drilling and the testing completed at the site.`);
    const pages=linkPageRuns([indexReportPage(3,[...header,"BOREHOLE LOG BH-07","Depth (m)","Description of strata","0.0 2.0 4.0 7.0","Grey clay over sand"]),
      indexReportPage(4,[...header,...prose])]);
    expect(pages.map(p=>p.role)).toEqual(["log","report"]);
    expect([...initialPageSelection(pages)]).toEqual([3]);
  });
  it("leaves scans after a photograph heading unselected up to the next page with text, and counts them apart",()=>{
    const heading=indexReportPage(5,["Appendix D","Site visit and core box photographs"]);
    const pages=linkPageRuns([log(4),heading,indexReportPage(6,[]),indexReportPage(7,[]),log(8),indexReportPage(9,[])]);
    expect(pages.map(p=>p.role)).toEqual(["log","unknown","photos","photos","log","scan"]);
    expect(pages[2].excerpt).toBe("Image-only page in the photograph section from page 5. Preview to check.");
    const chosen=initialPageSelection(pages);
    expect([...chosen]).toEqual([4,5,8,9]);
    expect(pageSelectionSummary(pages,chosen)).toBe("4 of 6 pages selected · 2 excluded scans are in a photograph section");
    chosen.delete(9);
    expect(pageSelectionSummary(pages,chosen))
      .toBe("3 of 6 pages selected · 2 excluded scans are in a photograph section · 1 excluded page has no usable indexed text");
  });
  it("starts a photograph section at a captioned scan but not at a long page that mentions photographs",()=>{
    const caption=indexReportPage(2,["Photo 3"]);
    expect(caption.role).toBe("scan");
    expect(linkPageRuns([log(1),caption,indexReportPage(3,[])]).map(p=>p.role)).toEqual(["log","photos","photos"]);
    const notes=indexReportPage(2,Array.from({length:7},(_,i)=>`Note ${i+1}: photographs of each core box were taken before sampling.`));
    expect(linkPageRuns([log(1),notes,indexReportPage(3,[])]).map(p=>p.role)).toEqual(["log","report","scan"]);
  });
});
