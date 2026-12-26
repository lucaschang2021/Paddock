// Offline Edge audit. No real HTTP request may escape the browser context.
// node audit-track-check.cjs <Track> [--data-only] [--require-studio] [--shots <directory>] [--references <private TrackStudy>]
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {pathToFileURL} = require('node:url');
const runtime = path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {createHash} = require('node:crypto');
const {Script}=require('node:vm');
const digest=data=>createHash('sha256').update(data).digest('hex');
const [directory,...args] = process.argv.slice(2);
assert(directory, 'Specify the Track directory');
const option = key => args.includes(key) ? args[args.indexOf(key)+1] : null;
const shots=option('--shots'), refs=option('--references');
if (shots) fs.mkdirSync(shots,{recursive:true});
const read = (dir,name) => JSON.parse(fs.readFileSync(path.join(dir,name+'.json'),'utf8'));
const checks=path.join(directory,'Checks');
const reports = ['Side','Angles'].map(name=>read(checks,name));
if(fs.existsSync(path.join(checks,'Contacts.json'))) reports.push(read(checks,'Contacts'));
const pagePath = path.join(directory,'Alignment.html');
const url = pathToFileURL(pagePath).href;
const markup = fs.readFileSync(pagePath,'utf8');
const data = JSON.parse(markup.match(/<script id="data" type="application\/json">(.+)<\/script>/)[1]);
const keys = data.cars.map(d=>d.id);
assert.equal(new Set(keys).size,11);
assert.equal(data.schema,2);
const labels=data.stages.map(s=>s.key);
const last=labels.length-1, middle=labels.indexOf('Pass8');
const predecessors=['Base','Pass1','Pass2','Pass4','Pass8','Pass10','Pass11','Pass12','Pass13'];
if(Number(labels[last].slice(4))>58)predecessors.push("Pass19","Pass58");
else if(labels.length===predecessors.length+2)predecessors.push(Number(labels[last].slice(4))>19?'Pass19':'Pass18');
if(Number(labels[last].slice(4))>59){
    predecessors.push('Pass59');
    assert.equal(data.stages[labels.indexOf('Pass59')].mesh,'34e2e90bff320bdda1445b097fdeacc53dcafda0565b3b338d8c4d464bf20001');
}
if(Number(labels[last].slice(4))>60){
    predecessors.push('Pass60');
    assert.equal(data.stages[labels.indexOf('Pass60')].mesh,'306c4b282d905dc782be39c98057075758edfdf19e995deae43b02a758f049f6');
}
if(Number(labels[last].slice(4))>61){
    predecessors.push('Pass61');
    assert.equal(data.stages[labels.indexOf('Pass61')].mesh,'01eeedeb73231758c793af7400968fa9300efc6b6ebda6f6c4b5c8206e1506e9');
}
assert.deepEqual(labels.slice(0,last),predecessors);
assert.match(labels[last],/^Pass\d+$/);assert(Number(labels[last].slice(4))>=18);
assert.equal(new Set(labels).size,labels.length);
assert.equal(data.stages[last].mesh,data.mesh);
assert.equal(data.stages[last].side,reports[0].meanPercent);
assert.equal(data.stages[last].angle,reports[1].meanPixels);
const fixture=fs.readFileSync(path.join(__dirname,'calibration_axles.json'),'utf8').replace(/\r\n/g,'\n');
assert.equal(data.calibration,digest(fixture));
assert([digest(fixture),digest(fixture.replace(/\n/g,'\r\n'))].includes(reports[1].calibration));
assert.equal(reports[0].landmarks,198);assert.equal(reports[1].landmarks,97);
assert(!data.preview || args.includes('--data-only'),'A draft is for --data-only checks only');
assert(reports[2] || data.preview);
const script=markup.split('<script>').at(-1).split('</script>')[0];
new Script(script,{filename:'Alignment.html'});
const htmlIDs=[...markup.matchAll(/\bid="([^"]+)"/g)].map(match=>match[1]);
assert.equal(new Set(htmlIDs).size,htmlIDs.length,'Duplicate DOM id');
for(const match of script.matchAll(/(?<!\.)(?:\$|link|toggle|visible)\('([a-zA-Z]+)'/g)){
  assert(htmlIDs.includes(match[1]),'Missing DOM id '+match[1]);
}
assert(!/<(?:img|iframe|script|source)\b[^>]*\bsrc\s*=\s*["']https?:/i.test(markup),'Remote embed');
let pictures=0, studioImages=0, wheelRows=0;
for(const report of reports)assert.equal(report.mesh,data.mesh);
const files = new Map();
if(refs)for(const source of ['technical','gp','sources']){
  for(const item of read(refs,source))files.set(item.url,path.join(refs,item.file));
}
let comparisons=0, projections=0, localPhotos=0, mockRequests=0;
const unexpected=[], errors=[];
const modes=['side','angle'];
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const rounded=(a,b)=>assert(Math.abs(a-b)<.000501, a+' differs from '+b);
for(const car of data.cars){
  const current=reports[0].cars.find(c=>c.id===car.id);
  assert.equal(current.code,car.code);
  if(reports[2])assert.equal(car.parts,reports[2].cars.find(c=>c.code===car.code).connected);
  else assert.equal(car.parts,null);
  assert.deepEqual(car.side[last].fit,current.matched);
  assert.equal(car.side[last].mask,digest(JSON.stringify(current.rows)));
  const tilted=reports[1].cars.find(c=>c.id===car.id);
  const points=tilted.points;
  assert.deepEqual(car.angle[last].fit,points.map(p=>p.matched));
  assert.equal(car.angle[last].mountedTyrePixels,tilted.mountedTyrePixels);
  const rawAngle=read(__dirname,'oblique').find(r=>r.id===car.id);
  assert.equal(car.base.angle.boundaries,rawAngle.tyres.flat().filter(Number.isFinite).length);
  assert.equal(car.base.angle.page,rawAngle.url);
  assert.deepEqual(car.base.angle.points,points.map(p=>p.observed));
  for(const view of modes){
    const ref=car.base[view];
    assert.equal(ref.names.length,ref.points.length);
    const studio='Studio/'+car.code.replaceAll(' ','-')+'-'+view+'.png';
    assert.equal(car.studio[view],studio);
    if(args.includes('--require-studio')){
      const filename=path.join(directory,studio);
      const fd=fs.openSync(filename,'r');
      try{
        const buf=Buffer.alloc(24);
        assert.equal(fs.readSync(fd,buf),24);
        assert.equal(buf.subarray(0,8).toString('hex'),'89504e470d0a1a0a',filename);
        assert.equal(buf.subarray(12,16).toString(),'IHDR');
        assert(buf.readUInt32BE(16)>0 && buf.readUInt32BE(20)>0);
        studioImages++;
      }finally{fs.closeSync(fd);}
    }
    assert.equal(car[view].length,labels.length);
    for(const [idx,trial] of car[view].entries()){
      if(trial.image){
        assert.equal(digest(trial.image),trial.sha);
        const image=Buffer.from(trial.image,'base64');
        assert.equal(image.subarray(0,4).toString(),'RIFF');
        assert.equal(image.subarray(8,12).toString(),'WEBP');
        pictures++;
      }else{
        assert(data.preview);
        if(view==='side')assert.equal(digest(JSON.stringify(trial.outline)),trial.mask);
      }
      const wheels=view==='angle'&&idx>=labels.indexOf('Pass13');
      assert.equal(Object.hasOwn(trial,'mountedTyrePixels'),wheels);
      if(wheels){
        assert(Number.isFinite(trial.mountedTyrePixels)&&trial.mountedTyrePixels>=0);
        wheelRows++;
      }
      const errors=trial.fit.map((pos,i)=>dist(pos,ref.points[i]));
      assert.equal(errors.length,ref.points.length);
      const average=errors.reduce((a,b)=>a+b)/errors.length;
      rounded(trial.mean,average);
      rounded(trial.peak,Math.max(...errors));
      if(view==='side')rounded(trial.percent,average*100/dist(ref.front,ref.rear));
      comparisons+=errors.length;
    }
  }
}
assert.equal(comparisons,(198+97)*labels.length);
assert.equal(wheelRows,11*(labels.length-labels.indexOf('Pass13')));
if(!data.preview)assert.equal(pictures,22*labels.length);
const mean=f=>data.cars.reduce((sum,c)=>sum+f(c),0)/data.cars.length;
for(const [i,stage] of data.stages.entries()){
  assert(Math.abs(mean(c=>c.side[i].percent)-stage.side)<=.0000501);
  rounded(stage.angle,mean(c=>c.angle[i].mean));
  if(i>=labels.indexOf('Pass13'))rounded(stage.mountedTyrePixels,mean(c=>c.angle[i].mountedTyrePixels));
}
assert(data.stages.some((s,i)=>i>0&&s.angle>data.stages[i-1].angle));
assert(data.stages.some((s,i)=>i>middle&&s.side>data.stages[i-1].side));

async function run(){
  const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
  const browser=await chromium.launch({
    ...(process.env.EDGE_PATH?{executablePath:process.env.EDGE_PATH}:{channel:'msedge'}),
    headless:true,args:['--disable-background-networking','--disable-extensions','--disable-gpu']
  });
  try{
    const context=await browser.newContext({viewport:{width:1440,height:980},
      locale:'zh-CN',serviceWorkers:'block',reducedMotion:'reduce',hasTouch:true});
    const page=await context.newPage();
    const tick=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
    const ready=async()=>{
      await page.waitForSelector('#board[data-state=ready]');
      await tick();
    };
    const shot=async name=>{
      if(shots) await page.screenshot({path:path.join(shots,name+'.png')});
    };
    const ok=selector=>page.waitForSelector(selector);
    const text=id=>page.textContent('#'+id);
    const tap=id=>page.click('#'+id);
    const layout=async()=>{
      const broken=await page.evaluate(()=>{
        const nodes=document.querySelectorAll('header,.select,.stats dd,#tools,.meta,#readout,#photos,.point,.plot button,.metrics,#sources,#studio,#criterion,#change,#tyres,footer');
        return Array.from(nodes).filter(el=>el.scrollWidth>el.clientWidth+2 ||
          el.getBoundingClientRect().right>innerWidth+.5).map(el=>el.id||el.className||el.tagName);
      });
      assert.deepEqual(broken,[], 'Layout overflow at '+page.viewportSize().width+' '+broken);
    };
    page.setDefaultTimeout(20000);
    page.on('pageerror',error=>errors.push(String(error)));
    // Record source crop rectangles without reading or exporting any photograph.
    await page.addInitScript(()=>{
      const original=CanvasRenderingContext2D.prototype.drawImage;
      CanvasRenderingContext2D.prototype.drawImage=function(image,...args){
        if(this.canvas.id==='board'&&args.length===8) window.lastCrop=args;
        return original.call(this,image,...args);
      };
    });
    let allowMock='';
    await context.route(/^https?:/,async route=>{
      const address=route.request().url();
      if(address!==allowMock){unexpected.push(address); return route.abort();}
      mockRequests++;
      await route.fulfill({status:200,contentType:'image/svg+xml',body:
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1500"><rect width="1200" height="1500" fill="gray"/></svg>'});
    });
    await page.goto(url+'#mercedes/side'); await ready();
    assert.equal(await page.locator('#roster option').count(),11);
    assert.equal(await page.locator('#plot button').count(),labels.length);
    assert.equal(await text('phase'),'赛道版 · P'+labels[last].slice(4));
    await shot('Side-1440');
    for(const car of data.cars){
      await page.selectOption('#roster',car.id);
      for(const mode of modes){
        await tap(mode); await ready();
        const ref=car.base[mode];
        assert.equal(await text('model'),car.code);
        assert.equal(await text('team'),car.team);
        assert.equal(await page.getAttribute('#back','href'),'Track.html#'+car.id+'/'+mode);
        assert.equal(await page.getAttribute('#link','href'),ref.page);
        assert.equal(await page.getAttribute('#official','href'),car.official);
        assert.equal(await page.getAttribute('#studioSide','href'),car.studio.side);
        assert.equal(await page.getAttribute('#studioAngle','href'),car.studio.angle);
        assert.equal(await page.locator('#tyres').isVisible(),mode==='angle');
        assert.equal(await page.locator('.point').count(),ref.points.length);
        for(const [idx,record] of car[mode].entries()){
          await page.locator('#plot button').nth(idx).click();
          await ready();
          const result=await page.evaluate(()=>{
            const board=document.querySelector('#board');
            const pixels=board.getContext('2d').getImageData(0,0,board.width,board.height).data;
            let light=0;
            for(let i=0;i<pixels.length;i+=104) if(pixels[i]>85) light++;
            return {light, rows:[...document.querySelectorAll('.point')].map(el=>el.children[2].textContent)};
          });
          assert(result.light>55,'Blank projection '+car.id+' '+mode+' '+idx);
          assert.equal(await text('score'),record.mean.toFixed(3));
          if(mode==='angle')assert.equal(await text('tyreValue'),
            record.mountedTyrePixels===undefined?'该版未记录':record.mountedTyrePixels.toFixed(3)+' px');
          assert.equal(await page.locator('#baseline').isDisabled(),idx===0);
          assert.equal(await text('peak'),record.peak.toFixed(3));
          assert.deepEqual(result.rows,record.fit.map((p,i)=>dist(p,ref.points[i]).toFixed(3)));
          projections++;
        }
        if(car.id==='mercedes' && mode==='angle')await shot('Angle-1440');
        if(refs){
          const local=files.get(ref.page);
          assert(local,ref.page);
          await page.evaluate(()=>{window.lastCrop=null;});
          await page.setInputFiles('#file',local);
          await ok('#viewer.loaded'); await tick();
          const crop=await page.evaluate(()=>window.lastCrop);
          const [w,h]=ref.frame;
          assert.deepEqual(crop,mode==='side'?[0,(ref.row-1)*h,w,h,0,0,w,h]:[0,0,...car.size,0,0,w,h]);
          localPhotos++;
          await tap('online'); await ok('#viewer:not(.loaded)');
        }
      }
    }
    assert.equal(projections,22*labels.length);
    for(const baseline of ['p8','previous','base']){
      await page.selectOption('#baseline',baseline);await ready();
      const n=baseline==='p8'?middle:baseline==='base'?0:last-1;
      const selected=data.cars.at(-1);
      const vals=await page.locator('.point').evaluateAll(rows=>rows.map(el=>el.children[1].textContent));
      assert.deepEqual(vals,selected.angle[n].fit.map((p,i)=>dist(p,selected.base.angle.points[i]).toFixed(3)));
      assert.equal(await text('fromColumn'),n?'P'+labels[n].slice(4):'创意版');
      const fleetDeltas=await page.locator('#fleetRows .mono small').evaluateAll(items=>items.map(el=>Number(el.textContent)));
      assert.deepEqual(fleetDeltas,data.cars.flatMap(c=>[
        +((c.side[last].percent-c.side[n].percent).toFixed(4)),
        +((c.angle[last].mean-c.angle[n].mean).toFixed(3))
      ]));
    }
    await page.locator('#chart').scrollIntoViewIfNeeded();
    const plot=await page.locator('#chart').boundingBox();
    await page.mouse.click(plot.x+(middle+.5)*plot.width/labels.length,plot.y+plot.height/2);await ready();
    assert.equal(await text('phase'),'第 8 轮');
    await page.locator('#plot button').last().click();await ready();
    assert.equal(mockRequests,0);
    assert.deepEqual(unexpected,[]);
    await page.selectOption('#roster','rb'); await tap('side'); await ready();
    for(const width of [1160,900,768,701,500,375,320]){
      await page.setViewportSize({width,height:812}); await tick(); await layout();
    }
    await page.setViewportSize({width:375,height:812}); await ready();
    await page.evaluate(()=>window.scrollTo(0,0));
    await shot('Side-375');
    await page.tap('#next'); await ready(); assert.equal(await text('model'),'VF-26');
    await page.tap('#prev'); await ready(); assert.equal(await text('model'),'VCARB 03');
    await page.tap('#angle'); await ready(); await layout();
    await shot('Angle-375');
    await page.tap('#sort');
    const sorted=await page.locator('.point').evaluateAll(rows=>rows.map(row=>Number(row.children[2].textContent)));
    assert.deepEqual(sorted,[...sorted].sort((a,b)=>b-a));
    await page.locator('.point').first().tap(); await tick();
    assert.notEqual(await text('fit'),'1×');
    await shot('Detail-375');
    await page.tap('#fit'); await tick(); assert.equal(await text('fit'),'1×');
    const box=await page.locator('#board').boundingBox();
    const center=[box.x+box.width/2, box.y+box.height/2];
    await page.mouse.move(...center); await page.mouse.wheel(0,-280);
    await page.waitForFunction(()=>document.getElementById('fit').textContent!=='1×');
    await page.mouse.down(); await page.mouse.move(center[0]+25,center[1]+5); await page.mouse.up();
    await page.locator('#board').press('0'); await tick();
    assert.equal(await text('fit'),'1×');
    const touch=await context.newCDPSession(page);
    const gesture=(type,spread)=>touch.send('Input.dispatchTouchEvent',{type,touchPoints:
      !spread?[]:[-1,1].map((direction,n)=>({id:n+1,x:center[0]+direction*spread,y:center[1]}))});
    await gesture('touchStart',26);await gesture('touchMove',55);await gesture('touchEnd');
    await page.waitForFunction(()=>document.getElementById('fit').textContent!=='1×');
    await tap('fit');await tick();
    const pin=data.cars.find(c=>c.id==='rb').base.angle.points[1];
    const scale=Math.min(box.width*.96/768,(box.height-70)/432);
    await page.touchscreen.tap(center[0]+(pin[0]-384)*scale,center[1]-10+(pin[1]-216)*scale);
    assert.equal(await page.getAttribute('.point[aria-pressed=true]','data-index'),'1');
    for(const id of ['before','pins','now']){
      await page.tap('#'+id);
      assert.equal(await page.getAttribute('#'+id,'aria-pressed'),'false');
      await page.tap('#'+id);
    }
    await page.tap('#fleet summary');
    assert.equal(await page.locator('#fleetRows button').count(),11);
    await page.locator('#fleetRows button').first().tap();await ready();
    assert.equal(await text('model'),'W17');
    assert.equal(await page.getAttribute('#angle','aria-pressed'),'true');
    // A deliberate remote-button click is answered in-memory, never over the network.
    await tap('side'); await ready();
    allowMock=await page.getAttribute('#link','href');
    await tap('online');await ok('#viewer.loaded');await tick();
    assert.equal(mockRequests,1);
    await page.locator('#mix').press('End');assert.equal(await text('value'),'100%');
    await tap('next'); await ready(); await ok('#viewer:not(.loaded)');
    allowMock='';
    await page.setInputFiles('#file',{name:'wrong.png',mimeType:'image/png',buffer:Buffer.from(
       'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64')});
    await ok('#message.warn');
    assert.deepEqual(unexpected,[]);assert.deepEqual(errors,[]);
    console.log(JSON.stringify({viewports:[320,375,500,701,768,900,1160,1440],
      teams:keys.length,projections,comparisons,localPhotos,mockRequests,externalRequests:unexpected.length}));
  }finally{await browser.close();}
}
if(args.includes('--data-only')){
  console.log(JSON.stringify({preview:data.preview,teams:keys.length,stages:labels,comparisons,pictures,wheelRows,studioImages}));
}else run().catch(e=>{console.error(e); process.exitCode=1;});
