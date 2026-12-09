import {test,expect,type Page} from "@playwright/test";
import {prepare} from "./helpers";

// The realistic view on the first sample site: it renders on both backends without errors, and switches back.
// Screenshots of both views are kept with the test results (before/after for review).
async function settle(page:Page){await page.waitForTimeout(1500)}

for(const backend of ["webgl","webgpu"])test(`realistic view renders on ${backend} and switches back`,async({page})=>{
  test.setTimeout(120_000);
  const errors:string[]=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("console",m=>{if(m.type()==="error"&&/WebGPU|WebGL|shader|node|TSL|pipeline/i.test(m.text()))errors.push(m.text())});
  await prepare(page);
  await page.goto(`/?backend=${backend}`);
  await expect(page.locator("canvas").first()).toBeVisible();
  await settle(page);
  await page.screenshot({path:`test-results/realistic-${backend}-engineering.png`});
  await page.locator(".view-button").click();
  await page.getByLabel("Realistic",{exact:true}).check();
  await settle(page);
  await page.screenshot({path:`test-results/realistic-${backend}-realistic.png`});
  await page.getByLabel("Realistic",{exact:true}).uncheck();
  await settle(page);
  expect(errors).toEqual([]);
});
