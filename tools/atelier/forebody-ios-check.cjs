// Verify the crops and wipe controls offline, including the narrow phone layout.
'use strict';
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {fileURLToPath,pathToFileURL}=require('node:url');
const runtime=path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
const [file,option]=process.argv.slice(2), uri=pathToFileURL(path.resolve(file)).href;
const options=require('./render-options.cjs');
options.args=['--disable-gpu','--disable-background-networking','--no-first-run'];
const codes=['W17','SF-26','MCL40','RB22','AMR26','A526','FW48','VCARB-03','VF-26','R26','MAC-26'];
const variants=['RB22','AMR26','VF-26','R26'];
const views=['Track','NoseLip','NoseRoot','Hoop','Camera'];
const temp=option==='--preview'?path.resolve(process.env.ATELIER_WORK_ROOT,'latest/preview'):null;
(async()=>{
 const browser=await chromium.launch(options);
 try{
  const errors=[];
  const page=await browser.newPage({offline:true,serviceWorkers:'block',viewport:{width:1440,height:976}});
  page.on('pageerror',e=>errors.push(String(e)));
  page.on('requestfailed',r=>errors.push(r.url()));
  const id=k=>page.locator('#'+k);
  const wait=async k=>{
   await page.waitForFunction(v=>document.body.dataset.ready===v||!document.getElementById('error').hidden,k,{timeout:16000});
   assert(!await id('error').isVisible(),k);
  };
  await page.goto(uri+'#W17/NoseLip');await wait('W17/NoseLip');
  assert.deepEqual(await page.evaluate(()=>Array.from(document.querySelector('select').options,o=>o.value)),codes);
  for(const width of [1440,390,320]){
   await page.setViewportSize({width,height:width>400?976:844});
   let n=0;
   for(const code of codes){
    await id('cars').selectOption(code);
    await page.waitForFunction(k=>document.body.dataset.ready.startsWith(k+'/'),code);
    const nose=['A526','R26','MAC-26'].includes(code);
    assert.equal(await id('noses').isVisible(),nose);
    if(nose)assert.equal(await id('noses').getAttribute('href'),new URL('Noses.html#'+code+'/Metal',uri).href);
    const fit=variants.includes(code), keys=fit?[...views,'Fit']:views;
    assert.deepEqual(await page.locator('nav button').evaluateAll(bs=>bs.map(b=>b.dataset.part)),keys);
    for(const part of keys){
     const k=code+'/'+part, module=part==='Fit';
     await page.locator('[data-part="'+part+'"]').click({timeout:4000});await wait(k);
     const state=await page.evaluate(()=>{
      const $=q=>document.querySelector(q);
      return {
       active:$('nav button[aria-pressed=true]').dataset.part,
       overflow:document.documentElement.scrollWidth-innerWidth,
       paint:['real','proof','hero'].map(k=>{const c=$('#'+k);return [c.width,c.height,c.offsetWidth]}),
       top:$('#kitControl').hidden,measures:document.querySelectorAll('dd').length,
       page:$('#inspect').href,album:$('#album').href,alert:!$('#error').hidden
      };
     });
     assert(!state.alert&&state.active===part&&state.overflow<=1,k+' '+JSON.stringify(state));
     assert(state.paint.every(([w,h,r])=>w>=125&&h>=62&&r>=286),k+' '+JSON.stringify(state.paint));
     assert.equal(state.top,!module);assert.equal(state.measures,4);
     const target=module?'Track':part==='Camera'?'CameraTest':part;
     const album=new URL(state.album);
     assert(album.protocol==='file:'&&album.hash.startsWith('#'+code+'/'));
     assert.equal(fileURLToPath(album),path.join(path.dirname(path.resolve(file)),'Photos.html'));
     assert(fs.existsSync(fileURLToPath(album)));
     const link=new URL(state.page);
     assert.deepEqual([link.protocol,link.hash],['file:','#'+code+'/Edition/'+target]);
     assert(['Forebody.html','Detail.html'].includes(path.basename(fileURLToPath(link))));
     assert(fs.statSync(fileURLToPath(link)).size>1e6);
     if(module||part==='Hoop'){
      const pane=module?'kit':'side', panel=module?'metal':'pair';
      if(!module)await id('mode').click();
      assert(await id(pane+'Layer').isVisible());
      const slider=id(pane+'Control').locator('input');
      await slider.press('Home');await slider.press('ArrowRight');
      assert.equal(await id(panel).evaluate(e=>e.style.getPropertyValue('--pos')),'1%');
      await slider.press('End');
      assert.equal(await id(panel).evaluate(e=>e.style.getPropertyValue('--pos')),'100%');
      await slider.evaluate(e=>{e.value=50;e.dispatchEvent(new Event('input'))});
      if(!module)await id('mode').click();
     }
     if(option==='--preview'&&code==='AMR26'&&part==='Camera'&&width>=390){
      const dest=path.join(temp,'native-'+width+'.png');
      assert(path.basename(temp)==='preview'&&!fs.lstatSync(temp).isSymbolicLink());
      assert(!fs.existsSync(dest)||!fs.lstatSync(dest).isSymbolicLink());
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.screenshot({path:dest,fullPage:true,animations:'disabled'});
     }
     n++;
    }
   }
   await id('next').click();await wait('W17/Camera');
   await id('prev').click();await wait('MAC-26/Camera');
   assert.equal(n,59);
   console.log(width,n,'views');
  }
  const files=await page.locator('a').evaluateAll(as=>as.map(a=>a.href));
  for(const file of files){
   if(file.startsWith('file:'))assert(fs.statSync(fileURLToPath(file)).size>1000);
   else assert(/^https:\/\/github.com\/lucaschang2021\/Paddock\/actions\/runs\/\d+$/.test(file));
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
