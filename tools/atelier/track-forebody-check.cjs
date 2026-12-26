// node track-forebody-check.cjs <latest/audit/FrontStudy.html>
// Headless, local file URLs only. Original photographs never leave the review folder.
'use strict';
const fs=require("node:fs"),{fileURLToPath}=require("node:url");

const path=require("node:path"),assert=require("node:assert/strict"),os=require("node:os");
const runtime=path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
(async()=>{
const browser=await chromium.launch({headless:true,channel:'msedge',args:['--disable-gpu','--disable-background-networking','--disable-component-update','--disable-dev-shm-usage']});
try{
const context=await browser.newContext({offline:true,viewport:{width:1512,height:984}});
const page=await context.newPage(),errors=[];
page.on('request',r=>{if(/^https?:/i.test(r.url()))errors.push(r.url())});
page.on('pageerror',e=>errors.push(e.message));page.on('requestfailed',e=>{if(!String(e.failure()?.errorText).includes('ABORTED'))errors.push(e.url())});
await page.goto(require('node:url').pathToFileURL(process.argv[2]).href+'#AMR26/nose/after');
assert.equal(await page.locator('#title').innerText(),'AMR26');
await page.check('#trace');
const report=[];
const article=JSON.parse(fs.readFileSync(path.join(__dirname,'bahrain.json'),'utf8')).source;
assert.equal(new URL(article).protocol,'https:');
assert.equal(await page.locator('footer #article').getAttribute('href'),article);
for(const url of await page.locator('footer a:not(#article)').evaluateAll(a=>a.map(item=>item.href))){
  assert(fs.statSync(fileURLToPath(url)).isFile(),url);
}
for(const width of [1512,375]){
 await page.setViewportSize({width,height:width===375?812:984});
 await page.emulateMedia({colorScheme:width===375?'dark':'light'});
 const plate=await page.evaluate(async()=>{
 let total=0,mark=0,links=0,miss=0;const fail=m=>{throw new Error(m+' '+location.hash)};
 const all=sel=>Array.from(document.querySelectorAll(sel));
 for(const car of all('#cars button')){
  car.click();
  for(const zone of all('#zones button')){
    zone.click();
    const code=document.getElementById('title').textContent;
    if(document.getElementById('inspect').textContent!==code ||
       !document.getElementById('studio').href.endsWith('/'+code+'-hero.png'))fail('wrong car');
    if(!document.getElementById('white').hidden) {
      const region=['nose','halo','pitot'][all('#zones button').indexOf(zone)];
      if(document.getElementById('white').hash!=='#'+code+'/'+region+'/clay'||
         document.getElementById('seat').hash!=='#'+code+'/seats/clay')fail('wrong panel');
    }
    await Promise.all(all('img').map(i=>i.decode()));
    if(document.body.scrollWidth>innerWidth||document.querySelector('#warning').offsetWidth>0)fail('width/image');
    const size=document.getElementById('actual').getBoundingClientRect();
    const replica=document.getElementById('render').getBoundingClientRect();
    if(Math.abs(size.width-replica.width)>1||Math.abs(size.height-replica.height)>1||size.width<300||size.height<80)fail('crop');
    for(const button of all('#stages button')){
      button.click();
      const input=document.getElementById('split'),split=button===all('#stages button')[2];
      if(!!input.offsetWidth!==split)fail('range');
      if(split){
        for(const v of [0,33,100,50]){
          input.value=v;input.dispatchEvent(new Event('input'));
          if(document.getElementById('depth').textContent!==v+'%')fail('value');
        }
      }
      if(all('#dots circle').length===0||all('#measures circle').length===0)fail('empty');
      if(all('#metrics dt').length!==4||all('#stations tbody tr').length!==3)fail('counts');
      for(const image of all('img')){
        if(image.hidden)continue;
        const bounds=image.parentElement.getBoundingClientRect(),shot=image.getBoundingClientRect();
        if(!image.complete||!image.naturalWidth||!image.naturalHeight)fail('load');
        if(shot.x>bounds.x+.25||shot.y>bounds.y+.25||shot.right<bounds.right-.25||shot.bottom<bounds.bottom-.25)fail('blank stripe');
        const ratio=shot.width/shot.height/(image.naturalWidth/image.naturalHeight);
        if(Math.abs(ratio-1)>.003)fail('aspect');
      }
      if(!split)for(const dot of all('#measures circle')){
        const rect=dot.getBoundingClientRect();
        if(rect.right<replica.left||rect.left>replica.right||rect.top>replica.bottom||rect.bottom<replica.top)miss++;
      }
      total++;
    }
    mark+=all('#dots circle').length;
    all('#stages button')[1].click();
    if (zone===all('#zones button')[0]){
      document.getElementById('columns').click();
      if(document.getElementById('evidence').hidden||all('#dots circle').length!==9||!document.getElementById('trace').disabled)fail('legacy');
      document.getElementById('columns').click();
    }
  }
 }
 for(const a of all('footer a')){if(a.href.startsWith('file:'))links++}
 return {total,mark,links,miss}
 });
 assert.equal(plate.total,99,JSON.stringify(plate));assert.equal(plate.mark,358);assert.equal(plate.links,5);assert.equal(plate.miss,0,JSON.stringify(plate));
 await page.locator('#allCars > summary').click();
 assert.equal(await page.locator('#gridStats tbody tr').count(),11);
 await page.locator('#gridStats a').nth(4).click();
 assert.equal(await page.locator('#title').innerText(),'AMR26');
 assert.equal(await page.locator('#gridStats [aria-current] th').innerText(),'AMR26');
 await page.locator('#openCar > summary').click();
 assert.equal(await page.locator('#openers code').count(),4);
 assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
 await page.locator('#openCar > summary').click();
 await page.locator('#allCars > summary').click();
 await page.locator('#cars button').last().click();
 report.push({width,...plate});
}
await page.click('#next');assert.equal(await page.locator('#title').innerText(),'W17');
await page.click('#prev');assert.equal(await page.locator('#title').innerText(),'MAC-26');
for (const button of await page.locator('#cars button').all()){
  await button.click();
  const files=await page.locator('#openers code').allTextContents();
  assert.equal(files.length,4);
  for(const name of files)assert(fs.statSync(name).isFile(),name);
  const urls=await page.locator('.jump a:visible').evaluateAll(nodes=>nodes.map(n=>n.href));
  for(const url of urls)assert(fs.statSync(fileURLToPath(url)).isFile(),url);
}
assert.deepEqual(errors,[]);
console.log(report);
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
