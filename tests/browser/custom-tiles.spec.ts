import {test,expect} from "@playwright/test";
import {prepare} from "./helpers";

// Custom tiles: a provider of the user's choosing, kept in the browser, validated before use.
test("a custom tile source is checked, used and removed",async({page})=>{
  await prepare(page);
  await page.goto("/?backend=webgl");
  await page.locator(".view-button").click();
  const select=page.locator(".map-source");
  await select.selectOption("__custom");
  const dialog=page.getByRole("dialog",{name:"Custom tiles"});
  await dialog.getByLabel("Tile address").fill("http://tiles.example.com/{z}/{x}/{y}.png");
  await dialog.getByLabel("Attribution",{exact:true}).fill("© OpenStreetMap contributors");
  await dialog.getByRole("button",{name:"Use these tiles"}).click();
  await expect(dialog.getByRole("alert")).toContainText("https");
  await dialog.getByLabel("Tile address").fill("https://tiles.example.com/{z}/{x}/{y}.png");
  await dialog.getByRole("button",{name:"Use these tiles"}).click();
  await expect(dialog).toHaveCount(0);
  await expect(select).toHaveValue("custom");
  await expect(select.locator("option[value=custom]")).toHaveText("Custom tiles (tiles.example.com)");
  await select.selectOption("__custom");
  await page.getByRole("dialog",{name:"Custom tiles"}).getByRole("button",{name:"Remove"}).click();
  await expect(select.locator("option[value=custom]")).toHaveCount(0);
  await expect(select).toHaveValue("osm");
});
