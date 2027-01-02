// Test every local photo without exporting screenshots or opening any network URL.
'use strict';
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {fileURLToPath,pathToFileURL}=require('node:url');
const runtime=path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
const [file,option]=process.argv.slice(2), uri=pathToFileURL(path.resolve(file)).href;
const options=require('./render-options.cjs');
options.args=['--disable-gpu','--disable-background-networking','--no-first-run'];
const book=path.join(path.dirname(file),'SideMarks.html');
const codes=['W17','SF-26','MCL40','RB22','AMR26','A526','FW48','VCARB-03','VF-26','R26','MAC-26'];

const guide=fs.existsSync(book)?fs.readFileSync(book,'utf8'):'';
const linked=guide.includes('content="Paddock / Registration"')&&codes.every(c=>guide.includes('"code": "'+c+'"'));
const names=['front','angle','hero','side','cockpit','feature','survey','mix1','mix2','mix3'];
(async()=>{
 const browser=await chromium.launch(options);
 try{
  const faults=[],seen=new Set(),movies=new Set();
  const page=await browser.newPage({offline:true,serviceWorkers:'block',viewport:{width:1396,height:890}});
  page.on('pageerror',e=>faults.push(String(e)));
  page.on('requestfailed',req=>faults.push(req.url()));
  page.on('request',req=>{if(!req.url().startsWith('file:'))faults.push(req.url())});
  const expect=async(code,name,n=10)=>{
   const key=code+'-'+name+'.jpg';
   await page.waitForFunction(([key,n])=>document.querySelectorAll('#strip .thumb').length===n&&
       document.querySelector('#shot').src.endsWith(key),[key,n],{timeout:14000});
   const item=await page.evaluate(async()=>{
    const id=k=>document.getElementById(k),img=id('shot');
    await Promise.all(Array.from(document.images,i=>i.decode()));
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    const box=img.getBoundingClientRect(),area=id('stage').getBoundingClientRect();
    return {box:[box.left,box.top,box.width,box.height],area:[area.left,area.top,area.width,area.height],
       screen:[document.documentElement.scrollWidth,innerWidth],car:id('pick').value,uri:img.currentSrc,raw:id('original').href,
       marks:id('sponsors').hidden?'':id('sponsors').href,
       src:id('review').href,nose:id('noses').hidden?'':id('noses').href,film:id('motion').hidden?'':id('motion').href,
       selected:document.querySelector('#strip [aria-current=true] img').currentSrc,
       ok:img.naturalWidth===1920&&Math.abs(box.width/box.height-img.naturalWidth/img.naturalHeight)<.002&&
         box.left>=area.left-1&&box.right<=area.right+1&&box.top>=area.top-1&&box.bottom<=area.bottom+1&&
         document.documentElement.scrollWidth<=innerWidth+1&&id('missing').hidden}
   });
   assert(item.ok&&item.car===code&&item.uri===item.selected&&item.raw===item.uri,JSON.stringify(item));
   assert(item.src.includes('Mobile.html#'+code+'/'));
   assert.equal(item.marks,linked?new URL('SideMarks.html#'+code,uri).href:'');
   if(['R26','MAC-26','A526'].includes(code)){
    assert(item.nose.endsWith('Noses.html#'+code));assert(fs.statSync(fileURLToPath(item.nose)).size>6000);
   }else assert(!item.nose);
   assert(fs.statSync(fileURLToPath(item.uri)).size>1024);
   if(option==='--motion'){
    assert(item.film.endsWith(code+'-light.mp4'));assert(fs.statSync(fileURLToPath(item.film)).size>50000);
    movies.add(item.film);
   }else assert(!item.film);
   seen.add(item.uri);
  };
  const click=(sel,n=0)=>page.locator(sel).nth(n).click();
  await page.goto(uri+'#W17/front');
  await expect(codes[0],names[0]);
  for(const [i,code] of codes.entries()){
   await click('#list button',i);
   await expect(code,i?names.at(-1):names[0]);
   for(const [j,key] of names.entries()){
    await click('#strip button',j);
    await expect(code,key);
   }
  }
  assert.equal(seen.size,110);assert.equal(movies.size,option==='--motion'?11:0);
  await page.keyboard.press('ArrowRight');await expect(codes.at(-1),'front');
  await page.keyboard.press('ArrowDown');await expect('W17','front');
  await click('#same');await expect('W17','front',11);
  for(const [i,code] of codes.entries()){
   await click('#strip button',i);await expect(code,'front',11);
  }
  await click('#zoom');assert.equal(await page.locator('#zoom').getAttribute('aria-pressed'),'true');
  await page.keyboard.press('Escape');await expect(codes.at(-1),'front',11);
  await click('#expand');
  await page.waitForFunction(()=>document.fullscreenElement||document.querySelector('#stage.wide'));
  await click('#exit');await page.waitForFunction(()=>!document.fullscreenElement&&!document.querySelector('#stage.wide'));
  await expect(codes.at(-1),'front',11);
  for(const width of [320,390,812,1080]){
   await page.setViewportSize({width,height:width===812?375:844});
   await page.goto(uri+'#VCARB-03/feature');await expect('VCARB-03','feature');
   await click(width<681?'#nextSmall':'.next');await expect('VCARB-03','survey');
   if(width<1021){await page.locator('#pick').selectOption('R26');await expect('R26','survey')}
   else{await click('#list button',9);await expect('R26','survey')}
   await click('#strip button',3);await expect('R26','side');
   await click('#same');await expect('R26','side',11);
   await click('#strip button',4);await expect('AMR26','side',11);
   await click('#shot');
   assert.equal(await page.locator('#zoom').getAttribute('aria-pressed'),'true');
   await click('#shot');await expect('AMR26','side',11);
  }
  assert.deepEqual(faults,[]);
  console.log('Verified',seen.size,'original JPEGs,',movies.size,'movie links, same-view selection, keyboard, zoom, full screen and 5 sizes.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
