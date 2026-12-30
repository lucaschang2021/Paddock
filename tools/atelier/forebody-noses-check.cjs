// Validate the delivered comparison in an offline browser without saving any frames.
'use strict';
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {fileURLToPath,pathToFileURL}=require('node:url');
const runtime=path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
const [file,option]=process.argv.slice(2), uri=pathToFileURL(path.resolve(file)).href;
const options=require('./render-options.cjs');
options.args=['--disable-gpu','--disable-background-networking','--no-first-run'];
const codes=['R26','MAC-26','A526'];
(async()=>{
 const browser=await chromium.launch(options);
 try{
  const page=await browser.newPage({offline:true,viewport:{width:1440,height:980}});
  const failures=[],sheets=new Set(),films=new Set(),assessed=new Set(),readings=new Set();
  const probes=async code=>{
   const record=await page.evaluate(()=>{
    const el=id=>document.getElementById(id),input=el('mark'),points=[],aligned=el('register').getAttribute('aria-pressed');
    const map=el('trace'),side=el('source').textContent.includes('照片 3');
    if(el('probe').hidden||el('probe').scrollWidth>el('probe').clientWidth+1)throw Error('measurement overflow');
    for(let i=0;i<=Number(input.max);i++){
     input.value=i;input.dispatchEvent(new Event('input'));
     const title=el('where').textContent;
     if(!title.includes((i+1)+'/')||map.querySelectorAll('g rect').length!==(side?1:2))throw Error(title);
     const data=el('valuesAt').textContent;
     if(!data.includes('赛道')||!data.includes('展车')||/undefined|NaN|null/.test(data))throw Error(data);
     points.push([title,aligned]);
    }
    el('peak').click();
    if(el('valuesAt').textContent.includes('未覆盖'))throw Error('peak outside visible region');
    const frame=map.getBoundingClientRect();
    const x=frame.left+1,y=frame.top+1;
    el('photoImg').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:x,clientY:y}));
    if(input.value!=='0')throw Error('wrong landmark '+input.value);
    return points;
   });
   for(const [s,t]of record)readings.add(code+' '+s+' '+t);
  };

  page.on('pageerror',err=>failures.push(String(err)));
  page.on('requestfailed',req=>failures.push(req.url().slice(0,110)));
  page.on('request',req=>{if(!/^(file:|data:)/.test(req.url()))failures.push(req.url().slice(0,110))});
  await page.goto(uri,{waitUntil:'load'});
  assert.deepEqual(failures,[]);
  const button=(id,key)=>page.locator('#'+id+' button[data-key="'+key+'"]').click({timeout:6000});
  const check=async(c)=>{
   const r=await page.evaluate(async()=>{
    const imgs=Array.from(document.images).filter(img=>img.closest('figure')&&!img.closest('figure').hidden);
    await Promise.all(imgs.map(img=>img.decode()));
    const sheet=document.querySelector('.sheet'),port=sheet.closest('.port'),ref=document.querySelector('#photoImg');
    const active=document.querySelector('#views [aria-pressed=true]').dataset.key;
    const role=id=>document.getElementById(id);
    return {team:role('code').textContent,route:location.hash,measure:role('position').textContent,ms:role('metrics').textContent,
      selection:active,mobile:role('mobile').hidden?null:role('mobile').href,step:role('step').href,scene:role('project').href,album:role('album').href,sheet:sheet.src,rate:role('caption').textContent,
      count:role('views').children.length,visible:imgs.length,ref:!role('photo').hidden,lines:!role('lines').hidden,
      overflow:document.documentElement.scrollWidth>innerWidth+1,unreadable:/undefined|NaN/.test(document.body.innerText),
      ratio:port.clientWidth?Math.abs(port.clientWidth/port.clientHeight-sheet.naturalWidth/(2*sheet.naturalHeight)):0,
      decoded:imgs.every(i=>i.naturalWidth>150),sliding:!role('blend').hidden,
      full:role('full').href===sheet.src,traces:role('trace').getAttribute('viewBox')};
   });
   assert.equal(r.team,c);assert(!r.overflow&&!r.unreadable&&r.decoded&&r.full&&r.ratio<.023,JSON.stringify(r));
   assert(r.route==='#'+c+'/'+r.selection&&r.measure.endsWith(' / 59'));
   assert(r.sheet.includes(c+'-Nose-'+r.selection+'.webp'));
   assert.equal(r.lines,/^\d+$/.test(r.selection)||c==='A526'&&r.selection==='Side');assert.equal(r.ref,r.lines);
   assert.equal(r.visible,2+Number(r.ref));
   if(r.selection==='Metal'){
    assert.equal(r.mobile,new URL('Mobile.html#'+c+'/NoseLip',uri).href);
    assert(fs.statSync(fileURLToPath(r.mobile)).size>4000);
   }else assert.equal(r.mobile,null);
   assert(r.step.endsWith(c+'-Planform.step')&&r.scene.endsWith(c+'-Planform.blend')&&r.album.endsWith('Photos.html#'+c));
   for(const key of ['step','scene','album','sheet'])assert(fs.statSync(fileURLToPath(r[key])).size>4000);
   if(option==='--print'||option==='--metal'){
    assert.equal(r.count,(c==='A526'?7:6)+Number(option==='--metal'));
    assert(r.rate.includes(r.selection==='Metal'?'iPhone 17 Pro':'正式图'));
   }
   sheets.add(r.sheet);return r;
  };
  for(const width of [1440,1024,812,390,320]){
   await page.setViewportSize({width,height:width===812?392:940});
   for(const code of codes){
    await button('cars',code);
    const tags=await page.locator('#views button').evaluateAll(rows=>rows.map(el=>el.dataset.key));
    assert(tags[0]===({'R26':'1','MAC-26':'2','A526':'6'})[code]);
    for(const k of tags){
     await button('views',k);
     const shot=await check(code);
     const painted=await page.isVisible('#passes');
     if(option==='--metal')assert.equal(painted,['Side','Shoulder','1','2','5','6'].includes(k));
     if(painted){
      const link=await page.locator('#film').getAttribute('href');
      assert.equal(link,'NoseFilm.blend');
      assert(fs.statSync(fileURLToPath(new URL(link,uri))).size>30000);
      for(const state of ['shape','ink','both']){
       await page.locator('#passes button[data-pass="'+state+'"]').click();
       const presentation=await page.evaluate(async()=>{
        const on=document.querySelector('#passes button[aria-pressed=true]').dataset.pass;
        const imgs=Array.from(document.querySelectorAll('.sheet'));
        await Promise.all(imgs.map(i=>i.decode()));
        const [left,right]=imgs;
        const code=i=>[i.src,i.classList.contains('finish'),i.classList.contains('unpainted')];
        return {on,link:document.querySelector('#viewFilm').href,
         photos:imgs.map(code),roles:imgs.map(i=>i.alt),
         copies:[left.naturalWidth,right.naturalWidth],within:document.documentElement.scrollWidth<=innerWidth+1,
         size:[right.clientWidth, right.parentNode.clientWidth]};
       });
       const r=presentation;
       assert.equal(r.on,state);
       assert(r.within&&r.link.includes(code+'-Film-'+k+'.webp'));
       assert.deepEqual(r.photos[0],[shot.sheet,false,state==='ink']);
       assert.deepEqual(r.photos[1],[state==='shape'?shot.sheet:r.link,state!=='shape',false]);
       assert.deepEqual(r.photos.slice(0,2),r.photos.slice(2));
       assert.notEqual(r.roles[0],r.roles[1]);
       const ratio=state==='shape'?1:2;
       assert.equal(r.copies[0],r.copies[1]*ratio);
       assert(Math.abs(r.size[0]*ratio-2*r.size[1])<=2);
       films.add(r.link);
      }
     }
     const limited=code==='A526'&&['5','6'].includes(k);
     assert.equal(await page.isVisible('#limit'),limited);
     if(limited){
      await page.click('#limitJump');
      assert(await page.isVisible('#allowed') && await page.isVisible('#limitGuide'));
      const caption=await page.textContent('#station'),room=await page.textContent('#limitText');
      assert(caption.includes(k==='6'?'70.0 mm':'35.0 mm'));
      assert(room.includes(k==='6'?'57.2 mm':'64.3 mm'));
      await page.click('#quick [data-site="last"]');
      assert(!await page.isVisible('#allowed'));
     }
     if(shot.lines){
      await page.click('#lines');
      assert(await page.isVisible('#trace'));
      const outline=await page.locator('#trace').innerHTML();assert(outline.includes('<circle'));
      await probes(code+' '+k);
      await page.click('#register');
      await probes(code+' '+k);
      const values=await page.locator('#trace').innerHTML();
      assert.notEqual(outline,values);assert(!/NaN|undefined/.test(values));
      await page.click('#lines');
     }
     if(width===1440||k===tags[0]){
      await page.click('#mix');await page.click('#zoom');assert((await check(code)).sliding);
      for(const v of [0,37,100]){
       const state=await page.evaluate(n=>{
        const s=document.querySelector('#slider');s.value=n;s.dispatchEvent(new Event('input'));
        return getComputedStyle(s.parentElement.querySelector('.latest')).clipPath;
       },v);assert(state.startsWith('inset('));
      }
      await page.click('#zoom');await page.click('#mix');
     }
    }
    const points=await page.evaluate(()=>{
     const steps=[],scan=document.querySelector('#scan');
     for(let n=0;n<59;n++){
      scan.value=n;scan.dispatchEvent(new Event('input'));
      const d=Array.from(document.querySelectorAll('#slice path')).map(p=>p.getAttribute('d'));
      const selected=document.querySelector('#position').textContent, values=document.querySelector('#values');
      if(d.length!==2||d.some(p=>!p.endsWith('Z')||p.includes('NaN'))||selected!==(n+1)+' / 59'||values.rows.length!==4)throw Error(selected);
      steps.push(document.querySelector('#station').textContent);
     }
     return steps;
    });
    assert.equal(new Set(points).size,59);
    for(const s of points)assessed.add(code+s);
    for(const b of ['span','narrow','last','deep']){
     await page.click('#quick [data-site="'+b+'"]');
     const which=await page.evaluate(()=>document.querySelector('#station').textContent);
     assert(points.includes(which));
     const delta=await page.evaluate(()=>Array.from(document.querySelectorAll('#values tr')).slice(0,2).map(r=>parseFloat(r.cells[3].innerText.replace('−','-'))));
     if(b==='deep')assert(delta[1]>20);
     if(b==='span')assert(delta[0]>8);
     if(b==='narrow')assert(delta[0]<-20);
    }
    const contour=()=>page.evaluate(()=>document.querySelector('#side path.new').getAttribute('d'));
    const flank=await contour(),at=await page.inputValue('#scan');
    await page.click('#deck');
    assert.notEqual(await contour(),flank);assert.equal(await page.inputValue('#scan'),at);
    assert.equal(await page.isVisible('#shoes'),code==='A526');
    const rect=await page.locator('#side').boundingBox();
    const xy=t=>[rect.x+rect.width*t,rect.y+.5*rect.height];
    await page.mouse.move(...xy(.01));await page.mouse.down();
    assert.equal(await page.inputValue('#scan'),'0');
    await page.mouse.move(...xy(.99),{steps:5});await page.mouse.up();
    assert.equal(await page.inputValue('#scan'),'58');
    await page.click('#flank');assert.equal(await contour(),flank);
    await check(code);
   }
  }
  await page.goto(uri+'#A526/6');await page.reload();assert.equal((await check('A526')).selection,'6');
  assert.equal(readings.size,126);assert.equal(assessed.size,177);assert.deepEqual(failures,[]);
  if(option==='--print')assert.equal(sheets.size,19);
  if(option==='--metal'){assert.equal(sheets.size,22);assert.equal(films.size,10)}
  console.log('Nose comparison passed',sheets.size,'matched pairs,',films.size,'coating views,',assessed.size,'stations,',readings.size,'measurements, 5 responsive sizes and no network');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
