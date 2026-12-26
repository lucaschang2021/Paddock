// node tools/atelier/track-book-check.cjs <Track> [--data-only] [--shots <directory>]
// With --data-only, use Node only. Without it, load every still in Edge offline.
'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const os=require('node:os');
const {pathToFileURL}=require('node:url');
const {Script}=require('node:vm');
const {crc32,deflateSync}=require('node:zlib');
const [folder,...args]=process.argv.slice(2);
assert(folder,'Specify a complete Track directory');
const local=name=>path.resolve(folder,name);
const read=file=>fs.readFileSync(file,'utf8').replace(/^\uFEFF/,'');
const shots=args.includes('--shots') ? args[args.indexOf('--shots')+1] : null;
const pagePath=local('Track.html');
const markup=read(pagePath);
const payload=markup.match(/<script id="data" type="application\/json">(.+)<\/script>/);
assert(payload,'Missing embedded catalog');
const data=JSON.parse(payload[1]);
const js=markup.split('<script>').at(-1).split('</script>')[0];
new Script(js,{filename:'Track.html'});
const ids=[...markup.matchAll(/\bid="([\w-]+)"/g)].map(m=>m[1]);
assert.equal(ids.length,new Set(ids).size,'Duplicate id');
for (const m of js.matchAll(/\$\('([\w-]+)'\)/g)) assert(ids.includes(m[1]),'Unknown id '+m[1]);
assert.match(markup,/connect-src 'none'/);
assert.doesNotMatch(markup,/<(?:img|script|video|source|link|iframe)\b[^>]*\b(?:src|href|poster)=["']https?:/i);
assert.doesNotMatch(markup,/\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(|@import\s|url\(\s*['"]?https?:/i);
const report=JSON.parse(read(local('Checks/Impressions.json')));
const side=JSON.parse(read(path.join(__dirname,'bahrain.json')));
const angles=JSON.parse(read(path.join(__dirname,'oblique.json')));
const sameNumber=JSON.parse(read(path.join(__dirname,'same_number.json')));
const raceNumbers={mercedes:'63',ferrari:'44',mclaren:'1',redbull:'3',aston_martin:'14',
  alpine:'43',williams:'55',rb:'41',haas:'31',audi:'27',cadillac:'11'};
assert.deepEqual(Object.keys(sameNumber).sort(),Object.keys(raceNumbers).sort());
assert.equal(new Set(Object.values(sameNumber).map(row=>row.image)).size,11);
assert.equal(data.journal,side.source);
assert.equal(data.f1,side.second);
const teams={
  mercedes:'W17',ferrari:'SF-26',mclaren:'MCL40',redbull:'RB22',aston_martin:'AMR26',
  alpine:'A526',williams:'FW48',rb:'VCARB 03',haas:'VF-26',audi:'R26',cadillac:'MAC-26'
};
const views=['hero','front','cockpit','feature','side','angle','mix1','mix2','mix3'];
assert.deepEqual(data.views,views);
assert.deepEqual(data.cars.map(c=>c.id),Object.keys(teams));
function address(value) {
  const url=new URL(value);
  assert.equal(url.protocol,'https:');
  assert(!url.username && !url.password);
  return url;
}
function asset(actual,expected) {
  assert.equal(actual,expected);
  const info=fs.statSync(local(actual));
  assert(info.isFile() && info.size>0,expected);
}
function png(file) {
  const fd=fs.openSync(local(file),'r');
  const header=Buffer.alloc(24);
  try { assert.equal(fs.readSync(fd,header),24,file); } finally { fs.closeSync(fd); }
  assert.equal(header.subarray(0,8).toString('hex'),'89504e470d0a1a0a',file);
  assert.equal(header.toString('ascii',12,16),'IHDR',file);
  const w=header.readUInt32BE(16),h=header.readUInt32BE(20);
  assert(w && h,file);
  return {w,h};
}
for (const [key,file] of Object.entries({alignment:'Alignment.html',structure:'Structure.html',sections:'Sections.html',longitudinal:'Longitudinal.html',bahrain:'R26-Bahrain.html',vents:'AMR26-Vents.html',gallery:'../Index.html',
  viewer:'../Paddock-Track.html',launcher:'../Paddock-Track.cmd'})) asset(data[key],file);
const finishes=new Set(),plates=new Set(),sizes=new Map();
const proofFiles=fs.readdirSync(local('Checks/Proofs'));
const metrics={teams:data.cars.length,sameNumber:Object.keys(sameNumber).length,images:0,scenes:0,
  proofs:0,trials:0,profiles:0,sideTrials:0,paints:0,credits:0,sweeps:0};
const hasProfiles=fs.existsSync(local('Checks/Profiles.json')) ||
  (fs.existsSync(local('Profiles')) && fs.readdirSync(local('Profiles')).some(f=>/\.(png|blend|json)$/i.test(f)));
if (hasProfiles) {
  asset(data.profiles,'Checks/Profiles.json');
  assert(JSON.parse(read(local(data.profiles))));
} else assert.equal(data.profiles,null);
for (const c of data.cars) {
  assert.equal(c.code,teams[c.id]);
  assert.equal(c.number,raceNumbers[c.id]);
  const {detail,...actual}=c.sameNumber;
  assert.match(detail,/\p{Script=Han}/u);
  assert.deepEqual(actual,sameNumber[c.id]);
  assert.deepEqual([actual.id,actual.code,actual.number],[c.id,c.code,c.number]);
  assert(actual.driver && actual.driverZh && actual.credit && actual.event);
  assert.match(actual.date,/^2026-\d{2}-\d{2}$/);
  assert.equal(address(actual.image).hostname,'media.formula1.com');
  assert.match(actual.image,/\/trackside-images\/2026\/[^/]+\/\d+\.webp$/);
  for (const field of ['source','driverUrl','numberUrl']) {
    assert.equal(address(actual[field]).hostname,'www.formula1.com');
  }
  assert.match(actual.source,/\/en\/latest\/article\//);
  assert.match(actual.driverUrl,/\/en\/drivers\//);
  assert.match(actual.numberUrl,/\/en\/results\/2026\/races\//);
  assert.match(c.title,/\p{Script=Han}/u);
  assert(c.team && c.note);
  const stem=c.code.replaceAll(' ','-');
  asset(c.step,'STEP/'+stem+'.step');
  asset(c.glb,'GLB/'+stem+'.glb');
  for (const [key,ext] of [['video','mp4'],['sweep','blend']]) {
    const expected='Sweeps/'+stem+'.'+ext;
    if (fs.existsSync(local(expected))) asset(c[key],expected);
    else assert.equal(c[key],null);
  }
  if (c.video) metrics.sweeps++;
  assert.equal(c.paints.length,4);
  for (const [i,p] of c.paints.entries()) {
    assert.match(p.name,/\p{Script=Han}/u);
    assert.match(p.color,/^[0-9a-f]{6}$/i);
    assert(p.type);
    if (i) {
      finishes.add(p.name);
      metrics.paints++;
      assert.equal(p.name,c.scenes['mix'+i].label);
    }
  }
  const plate=side.studies.find(r=>r.id===c.id);
  assert.deepEqual(c.ref.frame,plate.frame);
  assert.equal(c.ref.row,plate.row);
  assert.equal(c.ref.plate,plate.plate);
  assert.equal(address(c.ref.side).hostname,'livedoor.blogimg.jp');
  assert.equal(c.ref.angle,angles.find(item=>item.id===c.id).url);
  assert.equal(address(c.ref.angle).hostname,'media.formula1.com');
  assert.equal(address(c.ref.official).hostname,'www.formula1.com');
  assert(c.ref.event && c.ref.angleNo);
  plates.add(c.ref.side+':'+c.ref.row);
  if (hasProfiles) {
    const size={w:3600,h:plate.plate===1?900:750};
    assert.deepEqual(plate.frame.map(n=>n*3),[size.w,size.h]);
    assert.deepEqual([c.profile.width,c.profile.height],[size.w,size.h]);
    for (const ext of ['png','blend','json']) asset(c.profile[ext],'Profiles/'+stem+'.'+ext);
    assert(JSON.parse(read(local(c.profile.json))));
    assert.deepEqual(png(c.profile.png),size,c.id+' calibrated frame');
    sizes.set(c.profile.png,size);
    metrics.profiles++;
  } else assert.equal(c.profile,null);
  const early=proofFiles.find(f=>f.toLowerCase()===stem.toLowerCase()+'-side-02.png');
  if (early) {
    asset(c.sideProof,'Checks/Proofs/'+early);
    assert.deepEqual(png(c.sideProof),{w:1056,h:660});
    metrics.sideTrials++;
  } else assert.equal(c.sideProof,null);
  const listed=report.vehicles[c.id].map(s=>report.artwork[s].url);
  assert(listed.length);
  if(c.id==='haas')listed.push('https://www.haasf1team.com/partners/mphasis');
  if(c.id==='aston_martin')listed.push('https://commons.wikimedia.org/wiki/File:Celsius_Energy_Drink_logo.png');
  assert.deepEqual(c.marks.map(m=>m.url).sort(),[...new Set(listed)].sort(),c.id+' mark sources');
  for (const mark of c.marks) {
    assert(mark.name);
    assert.equal(mark.site,address(mark.url).hostname.replace(/^www\./,''));
    metrics.credits++;
  }
  assert.deepEqual(Object.keys(c.scenes),views);
  for (const [i,v] of views.entries()) {
    const shot=c.scenes[v],id=stem+'-'+v;
    assert.equal(shot.mix,Math.max(0,i-5));
    asset(shot.png,'Studio/'+id+'.png');
    asset(shot.blend,'Studio/'+id+'.blend');
    const size=png(shot.png);
    assert(Math.abs(size.w/size.h-(v==='angle'?16/9:1.6))<.005,id+' image aspect');
    sizes.set(shot.png,size);
    metrics.images++;
    metrics.scenes++;
    if (v==='angle' || (stem==='W17' && ['front','cockpit'].includes(v))) {
      asset(shot.proof,'Checks/Proofs/'+id+'-01.png');
      png(shot.proof);
      metrics.proofs++;
    } else assert.equal(shot.proof,null);
    const more=[];
    if (shot.proof) {
      for (const run of (v==='angle' ? [2,3] : [7,8,9,10])) {
        const file=id+'-'+String(run).padStart(2,'0')+'.png';
        const match=proofFiles.find(f=>f.toLowerCase()===file.toLowerCase());
        if (!match) continue;
        more.push({run,png:'Checks/Proofs/'+match});
        png('Checks/Proofs/'+match);
        metrics.trials++;
      }
    }
    assert.deepEqual(shot.extras,more);
  }
}
assert.equal(plates.size,11);
assert.equal(finishes.size,33);
assert.equal(metrics.images,99);
assert.equal(metrics.proofs,13);
assert.equal(metrics.profiles,hasProfiles ? 11 : 0);

// A disposable grayscale row sheet to exercise the local crop. No camera image is copied.
function syntheticPlate() {
  const uint=n=>{ const b=Buffer.alloc(4); b.writeUInt32BE(n); return b; };
  const chunk=(key,bytes=Buffer.alloc(0))=>{
    const body=Buffer.concat([Buffer.from(key),bytes]);
    return Buffer.concat([uint(bytes.length),body,uint(crc32(body))]);
  };
  const pixels=Buffer.alloc(1201*1500);
  for (let i=0;i<1500;i++) pixels.fill(Math.floor(i/250)*40,1201*i+1,1201*(i+1));
  const buffer=Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),
    chunk('IHDR',Buffer.concat([uint(1200),uint(1500),Buffer.from([8,0,0,0,0])])),
    chunk('IDAT',deflateSync(pixels)),chunk('IEND')]);
  return {name:'sheet.png',mimeType:'image/png',buffer};
}

async function run() {
  const runtime=path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
  const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
  const browser=await chromium.launch({
    ...(process.env.EDGE_PATH ? {executablePath:process.env.EDGE_PATH} : {channel:'msedge'}),
    headless:true,args:['--disable-background-networking','--disable-extensions','--disable-gpu']
  });
  const errors=[],external=[],tested=new Set(),profilesSeen=new Set();
  if (shots) fs.mkdirSync(shots,{recursive:true});
  try {
    const context=await browser.newContext({viewport:{width:1440,height:960},locale:'zh-CN',
      hasTouch:true,reducedMotion:'reduce',serviceWorkers:'block',colorScheme:'light'});
    await context.route(/^https?:/,route=>{external.push(route.request().url()); return route.abort();});
    const page=await context.newPage();
    page.setDefaultTimeout(30000);
    page.on('pageerror',e=>errors.push(e.message));
    const url=pathToFileURL(pagePath).href;
    const tick=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
    const text=id=>page.textContent('#'+id);
    const click=id=>page.click('#'+id);
    const pressed=selector=>page.getAttribute(selector,'aria-pressed');
    const ready=async(c,view)=>{
      const img=view==='profile' ? {...c.profile,mix:0} : c.scenes[view];
      const {w,h}=sizes.get(img.png);
      await page.waitForFunction(({src,w,h})=>{
        const photo=document.getElementById('photo');
        return !photo.hidden && photo.complete && photo.getAttribute('src')===src &&
          photo.naturalWidth===w && photo.naturalHeight===h;
      },{src:img.png,w,h});
      const result=await page.evaluate(()=>{
        const href=id=>document.getElementById(id).getAttribute('href');
        return {
          model:document.getElementById('model').textContent,
          mix:document.querySelector('#palette [aria-pressed=true]').dataset.mix,
          selected:document.querySelector('#thumbs [aria-pressed=true]')?.dataset.view || null,
          structure:href('structure'),sections:href('sections'),longitudinal:href('longitudinal'),
          step:href('step'),glb:href('glb'),png:href('png'),blend:href('blend'),
          side:href('sideLink'),angle:href('angleLink'),survey:href('toSurvey'),optional:href('toBahrain'),alignment:href('toAlignment'),
          profile:[href('profilePng'),href('profileBlend'),href('profileJson'),href('profileReport')],
          profileActive:document.getElementById('profileView').getAttribute('aria-pressed')==='true',
          same:href('sameLink'),source:href('sameSource'),driver:href('driverLink'),number:href('numberLink'),
          credit:document.getElementById('credit').textContent,
          marks:document.querySelectorAll('#marks a').length,hash:location.hash
        };
      });
      assert.deepEqual(result,{
        model:c.code,mix:String(img.mix),selected:img.mix || view==='profile' ? null : view,step:c.step,glb:c.glb,
        png:img.png,blend:img.blend,side:c.ref.side,angle:c.ref.angle,survey:'Review.html#'+c.id+'/survey',optional:c.id==='audi'?'R26-Bahrain.html':c.id==='aston_martin'?'AMR26-Vents.html':null,
        same:c.sameNumber.image,source:c.sameNumber.source,driver:c.sameNumber.driverUrl,
        number:c.sameNumber.numberUrl,credit:c.sameNumber.credit,
        profile:[c.profile?.png||null,c.profile?.blend||null,c.profile?.json||null,data.profiles],
        profileActive:view==='profile',
        structure:'Structure.html#car='+c.code.replaceAll(' ','-'),sections:'Sections.html',
        longitudinal:'Longitudinal.html#'+c.code.replaceAll(' ','-')+'/axis/tip/both/70',
        alignment:'Alignment.html#'+c.id+'/'+(['side','profile'].includes(view)?'side':'angle'),
        marks:c.marks.length,hash:'#'+c.id+'/'+view
      });
      (view==='profile' ? profilesSeen : tested).add(img.png);
    };
    const snapshot=async(name)=>{
      if (shots) {
        await tick();
        await page.screenshot({path:path.join(shots,name+'.png')});
      }
    };
    const layout=async()=>{
      await tick();
      const bad=await page.evaluate(()=>{
        const nodes=document.querySelectorAll('body,#nav,.top,#heading,#model,#palette,#toolbar,#compareBar,'+
          '#fullTop,#fullBottom,#inspect,footer,dialog[open],#refPanel,#refTabs,.sourceChoice,#room,#viewer,#profileStrip');
        return Array.from(nodes).filter(el=>{
          const box=el.getBoundingClientRect();
          return box.width>0 && (box.right>innerWidth+1 || box.left< -1 || el.scrollWidth>el.clientWidth+2);
        }).map(el=>[el.id||el.tagName,el.clientWidth,el.scrollWidth]);
      });
      assert.deepEqual(bad,[],'Layout overflow at '+page.viewportSize().width+' '+JSON.stringify(bad));
    };
    const changeSize=async(width,height)=>{
      await page.setViewportSize({width,height});
      await layout();
    };
    const pickLocal=async(id,file)=>{
      const [chooser]=await Promise.all([page.waitForEvent('filechooser'),click(id)]);
      await chooser.setFiles(file);
      await page.waitForSelector('#viewer.split #prior');
      await page.waitForSelector('#refSlot #refPanel');
    };
    const [first,second]=data.cars;
    const preferredSide=hasProfiles?'profile':'side';
    await page.goto(url);
    await ready(first,'front');
    await layout();
    await snapshot('Track-1440');
    await click('import');
    await page.waitForSelector('#photoPicker[open] #sameLink');
    assert.equal(await pressed('#liveryRef'),'true');
    await layout();
    await snapshot('Track-same-number');
    await click('shapeRef');
    await page.waitForSelector('#photoPicker[open] #angleLink');
    assert.equal(await pressed('#shapeRef'),'true');
    await pickLocal('fileSide',syntheticPlate());
    await ready(first,preferredSide);
    await page.waitForSelector('#priorBox.crop');
    await click('stopCompare');
    await click('import');
    await click('liveryRef');
    await pickLocal('fileLivery',syntheticPlate());
    await ready(first,preferredSide);
    await page.waitForSelector('#priorBox:not(.crop)');
    await click('stopCompare');
    await click('import');
    await click('shapeRef');
    await pickLocal('fileAngle',local(first.scenes.angle.png));
    await ready(first,'angle');
    await click('stopCompare');
    await click('liveryRef');
    await page.click('#palette [data-mix="2"]');
    await ready(first,'mix2');
    await pickLocal('fileLivery',local(first.scenes.front.png));
    await ready(first,'hero');
    await click('stopCompare');
    await page.click('#thumbs [data-view="front"]');
    await ready(first,'front');
    await page.evaluate(()=>window.scrollTo(0,0));
    for (const theme of ['light','dark','system']) {
      await click('theme');
      assert.equal(await page.getAttribute('html','data-theme'),theme);
      if (theme==='dark') await snapshot('Track-dark');
    }
    await click('teamBrowser');
    assert.equal(await page.locator('#cars button').count(),11);
    await snapshot('Track-teams');
    await page.click('#cars [data-team=ferrari]');
    await ready(second,'front');
    await click('prev');
    await ready(first,'front');
    const plate=syntheticPlate();
    let comparisons=0,trials=0,sideTrials=0;
    for (const c of data.cars) {
      await page.goto(url+'#'+c.id+'/hero');
      await ready(c,'hero');
      for (const v of views) {
        const item=c.scenes[v];
        if (v!=='hero') {
          await page.click(item.mix ? '#palette [data-mix="'+item.mix+'"]' : '#thumbs [data-view="'+v+'"]');
          await ready(c,v);
        }
        if (v==='side') {
          if (c.sideProof) {
            await click('proof');
            await page.waitForSelector('#viewer.wipe #prior');
            assert.equal(await page.getAttribute('#prior','src'),c.sideProof);
            assert.equal(await page.isVisible('#trial'),false);
            assert.match(await text('origin'),/早期/);
            await click('stopCompare');
            sideTrials++;
          }
          assert.equal(await page.isVisible('#profileStrip'),hasProfiles);
          if (hasProfiles) {
            await click('profileView');
            await ready(c,'profile');
            await page.click('#thumbs [data-view="side"]');
            await ready(c,'side');
          }
          await click('import');
          await click('shapeRef');
          await pickLocal('fileSide',plate);
          await ready(c,preferredSide);
          await page.waitForSelector('#viewer.split #priorBox.crop');
          const crop=await page.locator('#priorBox').evaluate(el=>{
            const img=el.querySelector('img');
            const rect=el.getBoundingClientRect();
            return {ratio:rect.width/rect.height,top:(rect.top-img.getBoundingClientRect().top)/rect.height};
          });
          assert(Math.abs(crop.ratio-c.ref.frame[0]/c.ref.frame[1])<.01,c.id+' cropped aspect');
          assert(Math.abs(crop.top-(c.ref.row-1))<.01,c.id+' cropped row');
          if (hasProfiles) {
            const firstPane=await page.locator('#sourcePane').boundingBox();
            const secondPane=await page.locator('#finalPane').boundingBox();
            assert(firstPane.y+firstPane.height<=secondPane.y+.5,c.id+' top and bottom profile pair');
            assert.equal(firstPane.width,secondPane.width);
            if (c===first) await snapshot('Track-profile-pair');
            await click('wipeMode');
            await page.waitForSelector('#viewer.wipe');
            await tick();
            const source=await page.locator('#priorBox').boundingBox();
            const model=await page.locator('#finalPane').boundingBox();
            for (const field of ['x','y','width','height']) {
              assert(Math.abs(source[field]-model[field])<1.2,c.id+' profile frame '+field);
            }
            await page.locator('#slider').press('Home');
            assert.equal(await text('percentage'),'0%');
            await page.locator('#slider').press('End');
            assert.equal(await text('percentage'),'100%');
            await click('splitMode');
          }
          await click('uncrop');
          await page.waitForSelector('#priorBox:not(.crop)');
          await click('uncrop');
          await page.waitForSelector('#priorBox.crop');
          await click('stopCompare');
          assert.equal(await page.getAttribute('#prior','src'),null);
        }
        if (item.proof) {
          await click('proof');
          await page.waitForSelector('#viewer.wipe #prior');
          assert.equal(await page.getAttribute('#prior','src'),item.proof);
          await page.locator('#slider').press('End');
          assert.equal(await text('percentage'),'100%');
          await page.locator('#slider').press('Home');
          assert.equal(await text('percentage'),'0%');
          await page.locator('#viewer').scrollIntoViewIfNeeded();
          const box=await page.locator('#viewer').boundingBox();
          const y=box.y+box.height/2;
          await page.mouse.move(box.x+box.width*.23,y);
          await page.mouse.down();
          await page.mouse.move(box.x+box.width*.58,y,{steps:3});
          await page.mouse.up();
          assert.equal(await text('percentage'),'58%');
          assert.equal(await page.isVisible('#trial'),item.extras.length>0);
          for (const trial of item.extras) {
            await page.selectOption('#trial',String(trial.run));
            await page.waitForFunction(src=>{
              const prior=document.getElementById('prior');
              return prior.getAttribute('src')===src && !prior.hidden && prior.complete && prior.naturalWidth>0;
            },trial.png);
            assert.equal(await text('percentage'),'58%');
            assert.equal(await page.inputValue('#trial'),String(trial.run));
            trials++;
          }
          if (c===first && v==='front') await snapshot('Track-wipe');
          await click('splitMode');
          await page.waitForSelector('#viewer.split');
          assert.equal(await pressed('#splitMode'),'true');
          await click('stopCompare');
          comparisons++;
        }
      }
      await page.click('#palette [data-mix="0"]');
      await ready(c,'angle');
      await layout();
    }
    assert.equal(tested.size,99);
    assert.equal(comparisons,13);
    assert.equal(trials,metrics.trials);
    assert.equal(profilesSeen.size,metrics.profiles);
    assert.equal(sideTrials,metrics.sideTrials);
    await page.goto(url+'#mercedes/feature');
    await ready(first,'feature');
    await click('proof'); // This shot has no proof. Open the matching track pair instead.
    await ready(first,'angle');
    await page.waitForSelector('#viewer.wipe');
    await click('openFull');
    await page.waitForSelector('#room.isFull');
    await tick();
    await snapshot('Track-full-wipe');
    await click('more');
    assert.equal(await text('fit'),'1.5×');
    await page.keyboard.press('0');
    assert.equal(await text('fit'),'1×');
    await click('actual');
    assert.match(await text('fit'),/×$/);
    await click('fit');
    await page.keyboard.press('ArrowLeft');
    await ready(first,'side');
    assert.equal(await page.isVisible('#sourcePane'),false);
    await page.keyboard.press('ArrowDown');
    await ready(second,'side');
    await page.keyboard.press('2');
    await ready(second,'front');
    await page.keyboard.press('Escape');
    await page.waitForSelector('#room:not(.isFull)');
    await page.goto(url+'#rb/angle');
    const rb=data.cars.find(c=>c.id==='rb');
    await ready(rb,'angle');
    for (const width of [1160,921,920,768,681,530,391,375,320]) await changeSize(width,812);
    await changeSize(375,812);
    await page.evaluate(()=>window.scrollTo(0,0));
    await snapshot('Track-375');
    if (hasProfiles) {
      await page.goto(url+'#rb/profile');
      await ready(rb,'profile');
      await layout();
      await snapshot('Track-profile-375');
      await page.goto(url+'#rb/angle');
      await ready(rb,'angle');
    }
    await page.tap('#import');
    await page.tap('#liveryRef');
    await page.waitForSelector('#photoPicker[open] #sameLink');
    await layout();
    await snapshot('Track-same-number-375');
    await page.tap('#shapeRef');
    await layout();
    await snapshot('Track-shape-375');
    await page.tap('#closePicker');
    await page.waitForSelector('#refSlot #refPanel');
    await page.tap('#teamBrowser');
    await layout();
    await page.tap('#cars [data-team=mercedes]');
    await ready(first,'angle');
    await page.setInputFiles('#file',{
      name:'invalid.png',mimeType:'image/png',buffer:Buffer.from('not an image')
    });
    await page.waitForSelector('#message');
    await page.setInputFiles('#file',local(first.scenes.front.png));
    await page.waitForSelector('#viewer.split #prior');
    assert.equal(await page.isVisible('#message'),false);
    assert.equal(await page.locator('#priorBox').evaluate(el=>el.classList.contains('crop')),false);
    const before=await page.locator('#sourcePane').boundingBox();
    const after=await page.locator('#finalPane').boundingBox();
    assert(before.y+before.height<=after.y+.5);
    await snapshot('Track-pair-375');
    await page.tap('#wipeMode');
    await page.tap('#openFull');
    await page.waitForSelector('#room.isFull #viewer.wipe');
    await layout();
    await snapshot('Track-full-375');
    await page.tap('#stopCompare');
    await tick();
    const rect=await page.locator('#viewer').boundingBox();
    const touch=await context.newCDPSession(page);
    const gesture=(type,d)=>touch.send('Input.dispatchTouchEvent',{type,touchPoints:!d ? [] :
      [-1,1].map((s,i)=>({id:i+1,x:rect.x+rect.width/2+s*d,y:rect.y+rect.height/2}))});
    await gesture('touchStart',27);
    await gesture('touchMove',60);
    await gesture('touchEnd');
    await page.waitForFunction(()=>document.getElementById('fit').textContent!=='1×');
    await page.tap('#fit');
    await page.tap('#actual');
    await page.tap('#fit');
    await page.tap('#nextView');
    await ready(first,'mix1');
    await changeSize(320,740);
    await changeSize(812,375);
    await page.tap('#exit');
    await page.waitForSelector('#room:not(.isFull)');
    await changeSize(375,812);
    await page.tap('#next');
    await ready(second,'mix1');
    assert.equal(await page.locator('#sourcePane').isVisible(),false);
    await page.tap('#sources summary');
    assert(await page.locator('#marks a').first().isVisible());
    await layout();
    assert.deepEqual(errors,[]);
    assert.deepEqual(external,[]);
    console.log(JSON.stringify({...metrics,decoded:tested.size,comparisons,decodedTrials:trials,localSheets:11,external:external.length}));
  } finally { await browser.close(); }
}
if (args.includes('--data-only')) console.log(JSON.stringify(metrics));
else run().catch(error=>{console.error(error);process.exitCode=1;});
