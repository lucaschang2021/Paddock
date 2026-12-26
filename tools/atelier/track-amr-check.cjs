'use strict';
// Local-only proof. Optional second argument is a directory of registered
// photographs. Never contact a photo server or grant access to other files.
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');

(async()=>{
  const root=path.resolve(process.argv[2]);
  const url=pathToFileURL(path.join(root,'AMR26-Vents.html')).href;
  const browser=await chromium.launch(require('./render-options.cjs'));
  const problems=[];
  try {
    const ctx=await browser.newContext({offline:true,viewport:{width:1440,height:965}});
    const p=await ctx.newPage();
    p.on('pageerror',e=>problems.push(String(e)));
    p.on('request',r=>{if(/^https?:/.test(r.url()))problems.push(r.url())});
    await p.goto(url+'#survey');
    const checkImages=()=>p.evaluate(async()=>{
      const images=[...document.images];
      await Promise.all(images.map(img=>img.decode()));
      return images.map(img=>[img.naturalWidth,img.naturalHeight]);
    });
    const [w,h]=await p.evaluate(()=>[data.width,data.height]);
    assert(w>=1280&&h===Math.round(.625*w));
    assert.equal(await p.locator('#tabs [aria-pressed=true]').getAttribute('data-mode'),'survey');
    for (const mode of ['rear','survey','opposite','clay','zebra','wire']) {
      await p.click('[data-mode="'+mode+'"]');
      assert.deepEqual(await checkImages(),[[w,h],[w,h]]);
      assert.equal(await p.evaluate(()=>$('before').src!==$('after').src),true);
      const canCompare=['opposite','survey'].includes(mode);
      assert.equal(await p.isVisible('#upload'),canCompare);
      if(canCompare&&process.argv[3]){
        const photo=path.join(process.argv[3],{opposite:'bahrain-01-aston_martin',survey:'bahrain-16-aston_martin'}[mode]+'.webp');
        await p.setInputFiles('#photo',photo);
        await p.waitForFunction(()=>!$('detach').hidden||$('error').textContent);
        assert.equal(await p.textContent('#error'),'');
        assert.equal(await p.textContent('#left'),'实拍');
        assert.deepEqual(await checkImages(),[[w,h],[w,h]]);
        await p.click('#detach');
        assert.equal(await p.evaluate(()=>$('before').src===data.images[active].before),true);
      }
    }
    await p.click('#oldOnly');assert.equal(await p.inputValue('#cut'),'100');
    await p.click('#newOnly');assert.equal(await p.inputValue('#cut'),'0');
    await p.click('#mid');assert.equal(await p.inputValue('#cut'),'50');
    await p.locator('#stage').scrollIntoViewIfNeeded();
    const box=await p.locator('#stage').boundingBox();
    await p.mouse.move(box.x+box.width*.5,box.y+box.height*.42);
    await p.mouse.down();
    await p.mouse.move(box.x+box.width*.235,box.y+box.height*.42,{steps:5});
    await p.mouse.up();
    assert(Math.abs(+await p.inputValue('#cut')-23.5)<1.5);
    const count=await p.evaluate(()=>new Set(cuts.map((d,i)=>{
        show(i);
        const rect=$('svg').getBBox();
        if(rect.x< -3||rect.y< -3||rect.x+rect.width>369||rect.y+rect.height>292)throw Error('Clipped cross section '+d[0]);
        if(!$('x').textContent.includes(d[0]+' mm'))throw Error(d[0]);
        const paths=$('svg').querySelectorAll(':scope > path');
        if(paths.length!==4||paths[0].getAttribute('d')===paths[1].getAttribute('d'))throw Error('Body rings');
        if(!$('width').textContent.includes('mm')||!$('extent').textContent.includes('mm'))throw Error('Widths');
        return paths[3].getAttribute('d');
    })).size);
    assert.equal(count,14);
    await p.click('#back');assert.equal(await p.inputValue('#position'),'12');
    await p.locator('#position').press('Home');assert.equal(await p.inputValue('#position'),'0');
    assert.equal(await p.locator('tbody tr').count(),4);
    for(const width of [1370,932,748,393,320]){
       await p.setViewportSize({width,height:800});
       assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow '+width);
       for(const a of await p.locator('a[href]').all()){
          const f=await a.getAttribute('href');
          if(!f||/^(data:|https:|#)/.test(f)||f.startsWith('Track.html'))continue;
          assert(fs.statSync(path.join(root,f)).size>0,f);
       }
    }
    if(process.argv[3]){
      await p.click('[data-mode="opposite"]');
      await p.setInputFiles('#photo',path.join(process.argv[3],'bahrain-16-aston_martin.webp'));
      await p.waitForFunction(()=>!!$('error').textContent);
      assert(await p.isHidden('#detach'));
    }
    assert.deepEqual(problems,[]);
    console.log('AMR26',w,h,'six registered pairs, 14 twin sections, 5 widths, optional local files',!!process.argv[3]);
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
