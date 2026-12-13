// Run against our own offline viewer with playwright-core and a local Chromium browser.
const {chromium}=require('playwright-core'), path=require('node:path'), {pathToFileURL}=require('node:url'),assert=require('assert');
(async()=>{
 const dir=process.argv[2],browser=await chromium.launch({channel:'msedge',headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 page.on('console',m=>console.log(m.type(),m.text().slice(0,300)));
 page.on('pageerror',e=>console.log(e));
 await page.goto(pathToFileURL(path.join(dir,'Paddock-Atelier.html')).href);
 await page.waitForSelector('canvas[data-ready=true]',{timeout:10000});
 const snap=async name=>{
  const coverage=await page.evaluate(()=>{
   window.onresize();
   const sample=document.createElement('canvas');
   sample.width=120;
   sample.height=64;
   const context=sample.getContext('2d');
   context.drawImage(document.querySelector('canvas'),0,0,120,64);
   const pixels=context.getImageData(0,0,120,64).data;
   let opaque=0;
   for(let i=3;i<pixels.length;i+=4) if(pixels[i]>245)opaque++;
   return opaque/(120*64);
  });
  assert(coverage>.018,name+' empty view');
  console.log(name,Math.round(coverage*100)+'%');
  await page.screenshot({path:path.join(dir,name+'.png')});
 };
 await snap('Studio');
 await page.locator('#views button').nth(3).click();await snap('Suzuka');
 await page.locator('#views button').nth(1).click();await snap('Side');
 for(const [index,name] of [[2,"Top"],[4,"Cockpit"],[5,"Front"],[6,"Rear"],[7,"Floor"]]){
  await page.locator('#views button').nth(index).click();
  await snap(name);
 }
 await page.locator('#reset').click();await page.locator('#theme').click();
 await snap('W17Dark');
 await page.locator('#modes button').first().click();
 await page.locator('#views button').nth(3).click();
 await snap('Season');
 await page.locator('#modes button').last().click();
 assert.equal(await page.locator('#title').innerText(),'铃鹿 · 狼纹');
 for(let w of [1024,768,390]){
  await page.setViewportSize({width:w,height:w===390?844:850});
  assert.equal(await page.locator('h1').innerText(),'W17');
  await page.locator('#reset').click();await snap('Screen-'+w);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 await page.mouse.move(220,302);await page.mouse.down();await page.mouse.move(301,385,{steps:5});await page.mouse.up();
 await page.mouse.wheel(0,-270);await page.locator('.swatches button').nth(3).click();
 await page.locator('#finish').fill("26");await page.locator('#modes button').first().click();
 assert.equal(await page.locator('#hex').innerText(),'#CF2033');await snap('Repaint');
 await page.locator('#theme').click();
 await page.setViewportSize({width:900,height:612});
 await page.locator('#reset').click();
 await page.locator('#modes button').last().click();
 await page.locator('#finish').fill('79');
 console.log('Atelier preview OK');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
