import {test,expect,type Browser,type Page} from "@playwright/test";
import {prepare,openInput} from "./helpers";

// An invented log page, printed by Chromium with its own text.
async function inventedLog(browser:Browser){
  const sheet=await browser.newPage();
  try{
    await sheet.setContent(`<style>@page{size:A4;margin:18mm}body{font:11pt Arial}td,th{padding:5px 8px;text-align:left}</style>
      <h2>BOREHOLE LOG</h2><p>Borehole No: BH-7 &nbsp; Ground level 25.40 m &nbsp; Coordinates 533654.0 E; 6909338.8 N (MGA Zone 56)</p>
      <table><tr><th>From (m)</th><th>To (m)</th><th>Description</th><th>SPT</th></tr>
      <tr><td>0.00</td><td>1.20</td><td>Soft brown CLAY</td><td></td></tr>
      <tr><td>1.20</td><td>4.50</td><td>Dense SAND</td><td>2.15 N=12</td></tr></table><p>End of borehole at 4.50 m</p>`);
    return await sheet.pdf({preferCSSPageSize:true});
  }finally{await sheet.close()}
}

async function openReview(page:Page,pdf:Buffer){
  await page.goto("/?backend=webgl#input");await openInput(page);
  await page.locator(".pdf-file").setInputFiles({name:"invented-log.pdf",mimeType:"application/pdf",buffer:pdf});
  await page.getByRole("button",{name:"Agree",exact:true}).click();
  const review=page.getByRole("dialog",{name:"Borehole logs read from documents"});
  const read=review.getByRole("button",{name:"Read selected pages"});
  if(await read.isVisible().catch(()=>false))await read.click();
  return review;
}

test("Kilic-Eye reads the page shown and its reading is used only on request",async({browser,page})=>{
  test.setTimeout(90_000);
  const pdf=await inventedLog(browser);
  await prepare(page);
  // The application and its PDF worker run normally; only Kilic-Eye's worker is replaced, so CI downloads no weights.
  await page.addInitScript(()=>{
    const seen:string[]=[];Object.assign(window,{kilicEyeRequests:seen});
    window.Worker=new Proxy(window.Worker,{
      construct(original,args){
        if(!String(args[0]).includes("kilicEye.worker"))return Reflect.construct(original,args);
        return {
          onmessage:null as ((event:{data:unknown})=>void)|null,
          postMessage(this:{onmessage:((event:{data:unknown})=>void)|null},request:{document:string}){
            seen.push(request.document);
            this.onmessage?.({data:{progress:"Kilic-Eye · fixture · reading"}});
            const answer={boreholes:[{borehole_id:"BH-7",depth_unit:"m",position_as_printed:"533654.0 E; 6909338.8 N",
              coordinate_system_as_printed:"MGA Zone 56",ground_level:25.4,final_depth:4.5,groundwater_depth:null,
              layers:[{top_depth:0,base_depth:1.2,base_level:null,description:"Soft brown CLAY",material:"clay"},
                      {top_depth:1.2,base_depth:4.5,base_level:null,description:"Dense SAND",material:"sand"}],
              spt:[{depth:2.15,n:12,refusal:false}]}]};
            this.onmessage?.({data:{done:{text:JSON.stringify(answer),promptTokens:900,newTokens:200,seconds:1.5,backend:"fixture"}}});
          },
          terminate(){}
        };
      }
    });
  });
  const review=await openReview(page,pdf);
  await review.getByText("Read this page with Kilic-Eye",{exact:true}).click();
  await review.getByRole("button",{name:"Read this page",exact:true}).click();
  await expect(review.getByText(/Kilic-Eye read 1 borehole on page 1/)).toBeVisible();
  await expect(review.locator(".dr-ke-result li")).toHaveText(["BH-7 · 533654, 6909338.8 · 2 layers · 1 SPT"]);
  // The page text went to the model laid out as in training.
  const sent=await page.evaluate(()=>(window as unknown as {kilicEyeRequests:string[]}).kilicEyeRequests);
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatch(/^--- page 1 ---\n/);
  expect(sent[0]).toContain("BH-7");
  await review.getByRole("button",{name:"Use Kilic-Eye's reading for this page"}).click();
  await expect(review.locator("#dr-f-id")).toHaveValue("BH-7");
  await expect(review.locator("#dr-f-x")).toHaveValue("533654");
  await expect(review.locator("#dr-f-ground")).toHaveValue("25.4");
  await expect(review.getByText(/Read by Kilic-Eye, a local AI model/).first()).toBeVisible();
  await expect(review.getByText("read by Kilic-Eye from the page text")).toBeVisible();
});

// The real model: downloads about 636 MiB, so it runs only when asked (KILIC_EYE_REAL=1), e.g. on Modal.
test("Kilic-Eye reads a page with the real model",async({browser,page})=>{
  test.skip(!process.env.KILIC_EYE_REAL,"downloads the model; set KILIC_EYE_REAL=1");
  test.setTimeout(45*60_000);
  const pdf=await inventedLog(browser);
  await prepare(page);
  // prepare() blocks every request but the app's own; this test needs the model's host and its file storage.
  // (The route registered last is asked first.)
  await page.route(/^https:\/\/([a-z0-9-]+\.)*(huggingface\.co|hf\.co)\//,route=>route.continue());
  const review=await openReview(page,pdf);
  await review.getByText("Read this page with Kilic-Eye",{exact:true}).click();
  await review.getByRole("button",{name:"Read this page",exact:true}).click();
  const status=review.locator(".dr-kilic-eye [role=status]");
  await expect(status).toHaveText(/Kilic-Eye (read|found|could not)/,{timeout:40*60_000});
  console.log("KILIC_EYE_STATUS",await status.textContent());
  console.log("KILIC_EYE_RESULT",JSON.stringify(await review.locator(".dr-ke-result li").allTextContents()));
  await page.screenshot({path:"test-results/kilic-eye-real-result.png",fullPage:true});
  await expect(status).toHaveText(/Kilic-Eye read 1 borehole/);
  await review.getByRole("button",{name:"Use Kilic-Eye's reading for this page"}).click();
  await expect(review.locator("#dr-f-id")).toHaveValue("BH-7");
  await page.screenshot({path:"test-results/kilic-eye-real-applied.png",fullPage:true});
});
