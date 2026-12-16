// Run from the repository root with Node and Playwright installed for development.
const {chromium} = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const read = name => fs.readFileSync("app/assets/"+name,"utf8");

async function test(page) {
  await page.route("https://gallery.test/**", route => route.fulfill({
    contentType:"image/svg+xml",
    body:'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="400"><rect x="100" y="100" width="320" height="240" fill="none" stroke="#E27EC9" stroke-width="5"/></svg>'
  }));
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.setContent('<style>'+read("styles.css")+read("gallery.css")+'</style>'+read("gallery.html"));
  await page.addScriptTag({type:"module", content:read("gallery.js").replace("export default function", "window.render = function")});
  await page.waitForFunction(()=>window.render);
  await page.evaluate(() => {
    const palette = ["Продольные","Поперечные","Сетчатые","Другие","Ямы"].map(
      label=>({label,color:"#E27EC9"}));
    const photos = Array.from({length:64}, (_,i)=>({
      file:i+'.jpg',name:"Тест "+i+".jpg",size:[800,400],
      boxes:i%2 ? [] : [{class_id:4,confidence:.912,bbox:[100,100,420,340]}]
    }));
    photos[12].boxes.push({class_id:4,confidence:.994,bbox:[450,100,620,340]});
    photos[24].boxes[0].confidence = .987;
    window.render({parentElement:document.body,data:{photos,palette,base:"https://gallery.test/"}});
  });
  const first = page.locator(".rv-preview .rv-card").first();
  await first.waitFor();
  assert.deepEqual(await page.locator(".rv-preview .rv-file").allTextContents(),
                   ["Тест 12.jpg","Тест 24.jpg","Тест 0.jpg"]);
  assert.equal(await first.locator(".rv-score").textContent(),"99.4%");
  await first.locator("img").evaluate(img=>img.decode());
  const motion = () => page.locator(".rv-gallery").evaluate(el=>getComputedStyle(el).animationName);
  assert.equal(await motion(),"rv-enter");
  await page.emulateMedia({reducedMotion:"reduce"});
  assert.equal(await motion(),"none");
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.locator(".rv-gallery").evaluate(el=>Promise.all(el.getAnimations().map(a=>a.finished)));
  const thumbnail = await first.locator("img").boundingBox();
  await page.mouse.move(thumbnail.x+thumbnail.width/8,thumbnail.y+thumbnail.height/2);
  await first.locator(".rv-tooltip").waitFor({timeout:3000});
  assert.ok(await page.locator(".rv-preview .rv-card").count() < 6);
  await first.click();
  assert.equal(await page.locator(".rv-name").textContent(),"Тест 12.jpg");
  await page.keyboard.press("ArrowRight");
  assert.equal(await page.locator(".rv-name").textContent(),"Тест 24.jpg");
  await page.locator('.rv-stage img[data-direction="next"]').waitFor();
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.keyboard.press("ArrowLeft");
  const previous = page.locator('.rv-stage img[data-direction="prev"]');
  await previous.waitFor();
  assert.equal(await previous.evaluate(el=>getComputedStyle(el).animationName),"none");
  await page.keyboard.press("Escape");
  await page.locator(".rv-all").click();
  const cards = page.locator(".rv-catalog .rv-card");
  assert.equal(await page.locator("select").inputValue(),"yes");
  assert.equal(await page.locator(".rv-count").textContent(),"32 из 64");
  assert.equal(await cards.nth(1).getAttribute("title"),"Тест 2.jpg");
  await page.locator("select").selectOption("all");
  assert.equal(await cards.count(),24);
  assert.equal(await cards.first().getAttribute("title"),"Тест 0.jpg");
  await page.locator(".rv-more").click();
  assert.equal(await cards.count(),48);
  await page.locator(".rv-catalog .rv-key").first().click();
  assert.equal(await page.locator(".rv-count").textContent(),"32 из 64");
  await page.locator("select").selectOption("no");
  assert.equal(await page.locator(".rv-count").textContent(),"32 из 64");
  await page.locator(".rv-reset").click();
  assert.equal(await page.locator("select").inputValue(),"yes");
  await page.locator("input").fill("тЕсТ 1.");
  await page.locator(".rv-show-all").click();
  assert.equal(await page.locator(".rv-count").textContent(),"64 из 64");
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
  await page.evaluate(html => {
    document.body.innerHTML = html;
    const palette = Array.from({length:5}, (_,i)=>({label:String(i),color:"#888"}));
    const photos = [{file:"clean.jpg",name:"Без дефектов",size:[800,400],boxes:[]}];
    window.render({parentElement:document.body,data:{photos,palette,base:"https://gallery.test/"}});
  },read("gallery.html"));
  await page.locator(".rv-all").click();
  assert.equal(await cards.count(),0);
  assert.equal(await page.locator(".rv-count").textContent(),"0 из 1");
  await page.locator(".rv-show-all").click();
  assert.equal(await cards.count(),1);
  console.log("Gallery checks passed");
}

(async()=>{
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try { await test(await browser.newPage()); } finally { await browser.close(); }
})().catch(err=>{ console.error(err); process.exitCode=1; });
