import {describe,expect,it} from "vitest";
import {customTileSource,tileUrl} from "../src/tiles";

describe("a custom tile source",()=>{
  it("takes an https XYZ template with its attribution",()=>{
    const s=customTileSource({url:"https://tiles.example.com/osm/{z}/{x}/{y}.png",attribution:"© OpenStreetMap contributors",zoom:18});
    expect(s).toMatchObject({id:"custom",name:"Custom tiles (tiles.example.com)",zoom:18,link:"https://tiles.example.com/"});
    expect(tileUrl(s,15,29100,12900)).toBe("https://tiles.example.com/osm/15/29100/12900.png");
  });
  it("refuses plain http, a template without its placeholders, and a missing attribution",()=>{
    expect(()=>customTileSource({url:"http://tiles.example.com/{z}/{x}/{y}.png",attribution:"x"})).toThrow(/https/);
    expect(()=>customTileSource({url:"https://tiles.example.com/{z}/{x}.png",attribution:"x"})).toThrow(/\{z\}, \{x\} and \{y\}/);
    expect(()=>customTileSource({url:"https://tiles.example.com/{z}/{x}/{y}.png",attribution:" "})).toThrow(/attribution/);
    expect(()=>customTileSource({url:"https://tiles.example.com/{z}/{x}/{y}.png",attribution:"x",zoom:30})).toThrow(/between 1 and 22/);
  });
});
