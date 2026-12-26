// Exercise the shipped local page in an offline browser. No copies of the assets.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {createHash}=require('node:crypto');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright-core');
const root=path.resolve(process.argv[2]);
const read=name=>fs.readFileSync(path.join(root,name));
const digest=name=>createHash('sha256').update(read(name)).digest('hex');
const url=pathToFileURL(path.join(root,'Structure.html')).href;
const src='Checks/Structure.json', report=JSON.parse(read(src));
const cars=Object.keys(report.cars);
assert.equal(cars.length,11);
assert.equal(report.viewer,digest('Structure.html'));
const widths=[1440,1024,820,768,390,320];
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,
  args:['--disable-background-networking','--disable-gpu']});
 try{
  const page=await browser.newPage({offline:true,reducedMotion:'reduce',viewport:{width:1440,height:900}});
  const errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())});
  page.on('request',req=>{if(/^https?:/.test(req.url()))errors.push(req.url())});
  const select=(id,value)=>page.selectOption('#'+id,String(value));
  const click=id=>page.locator('#'+id).click();
  const ready=stem=>page.waitForFunction(s=>document.querySelector('#cut').getAttribute('aria-busy')===null
    && typeof main!=='undefined' && main?.code.replaceAll(' ','-')===s
    && !document.getElementById('position').disabled,stem,{timeout:20000});
  const image=src=>page.waitForFunction(s=>{
   const im=document.getElementById('modelImg');
   return im.getAttribute('src')===s&&im.complete&&im.naturalWidth>=1200
     &&document.getElementById('problem').hidden;
  },src,{timeout:12000});
  await page.goto(url+'#car=W17&x=0&view=side');
  await ready('W17');await image('Structure/W17-side.png');
  const views=await page.locator('#look option').evaluateAll(ns=>ns.map(n=>n.value));
  assert.equal(views.length,18);
  let stations=0,photos=0,overlays=0;
  for(let ci=0;ci<cars.length;ci++){
   const key=cars[ci];
   await select('model',ci);await ready(key);
   assert.equal(await page.locator('#stepLink').getAttribute('href'),'STEP/'+key+'.step');
   for(const view of views){
    await select('look',view);
    await image('Structure/'+key+'-'+view+'.png');photos++;
    if(report.painted&&['side','angle','survey'].includes(view)){
     await click('finish');
     await image(view==='side'?'Profiles/'+key+'.png':'Studio/'+key+'-'+view+'.png');
     photos++;await click('finish');await image('Structure/'+key+'-'+view+'.png');
    }else assert.equal(await page.isDisabled('#finish'),true);
   }
   await select('look','side');await image('Structure/'+key+'-side.png');
   // Advance the same slider a visitor uses. Validate the UI for every
   // station, including near-tangent cuts containing no nonzero curves.
   const scan=await page.evaluate(()=>{
    const fields=[],counts=[];
    let prev=-Infinity,top=0,half=0;
    for(let i=main.sections.length-1;i>=0;i--){
     slider.value=String(i);
     slider.dispatchEvent(new Event('input',{bubbles:true}));
     const row=main.sections[index];
     if(!(station>prev&&row.x===station&&Math.abs(station%50)===0))fields.push('station '+i);
     prev=station;
     const parts=new Set(row.loops.map(a=>a.part));
     if(pick.options.length!==parts.size+1||plan.length!==parts.size)fields.push('count '+i);
     if(row.loops.some(l=>l.method==='mesh')&&document.getElementById('note').hidden)fields.push('method '+i);
     if(i%9===0)draw();
     for(const p of plan){
      if(![p.maxX,p.maxY,p.minX,p.minY].every(Number.isFinite))fields.push('points '+i);
      top=Math.max(top,p.maxY);half=Math.max(half,-p.minX,p.maxX);
     }
     counts.push(plan.length);
    }
    nearest(0);draw();
    if(plan.length<2||rule.hidden||top<900||half<850||top>1300||half>1120)fields.push('axes');
    return {n:counts.length,fields};
   });
   assert.deepEqual(scan.fields,[],key+' station sequence');
   assert.equal(scan.n,report.cars[key].stats.stations);stations+=scan.n;
   const alt=cars[(ci+1)%cars.length];
   await select('compare',alt);await ready(key);
   await page.waitForFunction(s=>second?.code.replaceAll(' ','-')===s&&ghost.length>0,alt);
   overlays++;
   await select('compare','');await ready(key);
   await select('group',0);
   assert.ok(await page.evaluate(()=>plan.length&&plan.every(p=>p.meta.group===0)));
   await select('group',-1);
  }
  await select('model',0);await ready('W17');await image('Structure/W17-side.png');
  await click('left');assert.equal(await page.evaluate(()=>station),50);
  await click('right');assert.equal(await page.evaluate(()=>station),0);
  const id=await page.evaluate(()=>String(plan.at(-1).i));
  await select('pick',id);await click('focus');
  assert.ok(await page.evaluate(()=>zoom>1&&selected>=0));
  await click('reset');await click('zoomIn');await click('zoomOut');
  assert.equal(await page.evaluate(()=>zoom),1);
  await click('measure');
  await page.locator('#plane').click({position:{x:70,y:130}});
  await page.locator('#plane').click({position:{x:190,y:130}});
  assert.ok(await page.evaluate(()=>marks.length===2&&Math.abs((marks[1][0]-marks[0][0])*unit-120)<1.5
     && document.getElementById('part').textContent.includes('mm')));
  await page.keyboard.press('Escape');
  await click('expand');assert.equal(await page.isVisible('#cut'),false);
  await page.keyboard.press('Escape');assert.equal(await page.isVisible('#cut'),true);
  for(const w of widths){
   await page.setViewportSize({width:w,height:w===1440?900:844});
   await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
   const fit=await page.evaluate(()=>{
    const bad=Array.from(document.querySelectorAll('button,select,a,input,canvas,img')).filter(el=>{
     const b=el.getBoundingClientRect();return b.width&&(b.left<-.5||b.right>innerWidth+.5);
    }).map(el=>el.id);
    const buf=ctx.getImageData(0,0,canvas.width,canvas.height).data;
    let ink=0;for(let i=3;i<buf.length;i+=4)ink+=buf[i]>68;
    if(ink<buf.length/400||!img.complete||!img.naturalWidth||rule.hidden)bad.push('view');
    if(document.documentElement.scrollWidth>innerWidth)bad.push('overflow');
    return bad;
   });
   assert.deepEqual(fit,[],'screen '+w);
  }
  await page.goto(url+'#car=R26&view=angle&x=350&compare=AMR26&paint=1');
  await page.reload();await ready('R26');await image((report.painted?'Studio/':'Structure/')+'R26-angle.png');
  assert.ok(await page.evaluate(expected=>station===350&&second.code==='AMR26'&&paint===expected,report.painted));
  assert.deepEqual(errors,[]);
  const result={viewer:report.viewer,report:digest(src),cars:cars.length,stations,photos,overlays,widths,
                offline:true,ruler:true,partSelection:true};
  fs.writeFileSync(path.join(root,'Checks','StructureViews.json'),JSON.stringify(result,null,2)+'\n');
  console.log('PASS',cars.length,'cars,',stations,'stations,',photos,'plates,',overlays,'pairings, six screens');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
