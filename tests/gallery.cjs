// Run from the repository root with Node and Playwright installed for development.
const {chromium} = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const read = name => fs.readFileSync("app/assets/"+name,"utf8");

async function test(page) {
  await page.setContent('<style>'+read("styles.css")+read("gallery.css")+'</style>'+read("gallery.html"));
  await page.addScriptTag({type:"module", content:read("gallery.js").replace("export default function", "window.render = function")});
  await page.waitForFunction(()=>window.render);
  await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width=800; canvas.height=400;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle="#778899"; ctx.fillRect(0,0,800,400);
    ctx.strokeStyle="#ff3b30"; ctx.lineWidth=5; ctx.strokeRect(100,100,320,240);
    const palette = ["Продольные","Поперечные","Сеточные","Другие","Ямы"].map(
      label=>({label,color:"#ff3b30"}));
    const photos = Array.from({length:64}, (_,i)=>({
      file:canvas.toDataURL(),name:"Тест "+i+".jpg",size:[800,400],
      boxes:i%2 ? [] : [{class_id:4,confidence:.912,bbox:[100,100,420,340]}]
    }));
    window.render({parentElement:document.body,data:{photos,palette,base:""}});
  });
  // The lightbox loads the full image directly from the data URL.
  const first = page.locator(".rv-preview .rv-card").first();
  await first.waitFor();
  assert.ok(await page.locator(".rv-preview .rv-card").count() < 6);
  await page.locator(".rv-all").click();
  const cards = page.locator(".rv-catalog .rv-card");
  assert.equal(await cards.count(),24);
  await page.locator(".rv-more").click();
  assert.equal(await cards.count(),48);
  await page.locator(".rv-catalog .rv-key").first().click();
  assert.equal(await page.locator(".rv-count").textContent(),"32 из 64");
  await page.locator("select").selectOption("no");
  assert.equal(await page.locator(".rv-count").textContent(),"32 из 64");
  await page.locator(".rv-reset").click();
  await page.locator("input").fill("тЕсТ 0.");
  assert.equal(await cards.count(),1);
  await cards.first().click();
  const img = page.locator(".rv-stage img");
  const rect = await img.boundingBox();
  await page.mouse.move(rect.x+rect.width/8,rect.y+rect.height/2);
  const tip = page.locator(".rv-stage .rv-tooltip");
  await tip.waitFor({timeout:3000});
  assert.equal(await tip.textContent(),"Ямы · 91%");
  await page.keyboard.press("Escape");
  await page.locator(".rv-back").click();
  await page.locator(".rv-all").click();
  assert.equal(await cards.count(),1);
  console.log("Gallery checks passed");
}

(async()=>{
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try { await test(await browser.newPage()); } finally { await browser.close(); }
})().catch(err=>{ console.error(err); process.exitCode=1; });
