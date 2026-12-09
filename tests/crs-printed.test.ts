import {describe,expect,it} from "vitest";
import {crsFromPrinted} from "../src/crs";

const codes=(s:string|null)=>crsFromPrinted(s).map(e=>e.code);
describe("coordinate systems as printed on logs",()=>{
  it("offers both datums for an MGA zone, unless the print names one",()=>{
    expect(codes("MGA Zone 56")).toEqual(["EPSG:7856","EPSG:28356"]);
    expect(codes("GDA94 MGA zone 56")).toEqual(["EPSG:28356"]);
  });
  it("reads Japanese plane rectangular zones in their printed forms",()=>{
    expect(codes("平面直角座標系 第IX系")).toEqual(["EPSG:6677","EPSG:2451","EPSG:30169"]);
    expect(codes("JGD2011 9系")[0]).toBe("EPSG:6677");
  });
  it("names the Belgian, Dutch and British grids",()=>{
    expect(codes("Lambert 72")).toEqual(["EPSG:31370"]);
    expect(codes("Lambert 2008")).toEqual(["EPSG:3812"]);
    expect(codes("RD (Rijksdriehoek)")).toEqual(["EPSG:28992"]);
    expect(codes("British National Grid")).toEqual(["EPSG:27700"]);
  });
  it("takes ITRF96 / TM33 as Türkiye's TUREF zone",()=>{
    expect(codes("ITRF96 / TM33")).toEqual(["EPSG:5255"]);
  });
  it("reads a UTM zone with its datum",()=>{
    expect(codes("WGS84 UTM zone 56S")).toEqual(["EPSG:32756"]);
  });
  it("gives nothing for a print it cannot match",()=>{
    expect(codes(null)).toEqual([]);
    expect(codes("local site grid")).toEqual([]);
  });
});
