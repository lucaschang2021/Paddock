// node tools/atelier/track-review-check.cjs <Track> [--private <local.html>] [--data-only] [--draft] [--shots <folder>]
// The non-browser pass verifies the original coordinate tables and all local
// image references. A private check never saves screenshots of original photos.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {fileURLToPath,pathToFileURL} = require('node:url');
const {Script} = require('node:vm');
const {crc32,deflateSync} = require('node:zlib');

const [track,...args] = process.argv.slice(2);
assert(track, 'Provide the Track directory');
const option = flag => {
  if (!args.includes(flag)) return null;
  const value = args[args.indexOf(flag)+1];
  assert(value && !value.startsWith('--'), 'Missing argument for ' + flag);
  return path.resolve(value);
};
const draft = args.includes('--draft');
const shots = option('--shots');
const privateCopy = option('--private');
assert(!privateCopy || !shots, 'Do not save private photographs in screenshots');
const local = name => path.resolve(track,name);
const read = name => fs.readFileSync(name,'utf8').replace(/^\uFEFF/,'');
const content = name => JSON.parse(read(path.resolve(__dirname,name)));
const target = privateCopy || local('Review.html');
const html = read(target);
const data = JSON.parse(html.match(/<script id="data" type="application\/json">(.+)<\/script>/)[1]);
const js = html.split('<script>').at(-1).split('</script>')[0];
new Script(js, {filename:'Review.html'});
const idList = [...html.matchAll(/\bid="([\w-]+)"/g)].map(m => m[1]);
assert.equal(idList.length,new Set(idList).size);
for (const [,id] of js.matchAll(/\$\('([\w-]+)'\)/g)) assert(idList.includes(id),'Missing element ' + id);
assert.equal(data.private,!!privateCopy);
if (!draft) assert(!data.draft, 'Trial images in strict review');
assert.match(html,/connect-src 'none'/);
assert.doesNotMatch(html,/<(?:img|iframe|source|video|script|link)\b[^>]*\b(?:src|href|poster)=["']https?:/i);
assert.doesNotMatch(html,/\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(|@import\s|url\(\s*['"]?https?:/i);
assert.doesNotMatch(html,/data:image\/[a-z]+;base64,/i);
if (!privateCopy) assert.doesNotMatch(html,/file:[/]{3}|[a-z]:[\\/]Users[\\/]|\\TrackStudy\\/i);
else assert(path.relative(local(''), target).startsWith('..') || path.isAbsolute(path.relative(local(''),target)));

const survey = content('bahrain.json'), angles = content('oblique.json');
const notes = content('side_review.json'), roster = content('same_number.json');
const sequence = ['mercedes','ferrari','mclaren','redbull','aston_martin','alpine',
                  'williams','rb','haas','audi','cadillac'];
const drivers = ['63','44','81','3','14','10','55','30','51','5','11'];
const results = {cars:0,views:0,stills:0,photos:0,points:0,adjusted:0,alternates:0,private:data.private};
assert.deepEqual(data.cars.map(c => c.id),sequence);
assert.equal(data.sheets.length,2);
assert.equal(data.outlines.scale,3);
for(const c of data.cars)for(const view of ['side','angle','survey']){
  const row = data.outlines.cars[c.id][view];
  assert.deepEqual(row.frame,c[view].frame);
  assert(row.reading[0]>=7 && row.reading[1]>=0);
  assert(row.inside.length>1000 && row.outside.length>1000);
}
const used = new Set(), known = new Set();
function link(url,name) {
  assert.equal(url,privateCopy ? pathToFileURL(local(name)).href : name);
}
function asset(item,name,frame,exact=false) {
  assert(item,'No render ' + name);
  link(item.url,name);
  const fd = fs.openSync(local(name),'r'), h = Buffer.alloc(24);
  try { assert.equal(fs.readSync(fd,h,0,24,0),24); } finally { fs.closeSync(fd); }
  assert.equal(h.subarray(0,8).toString('hex'),'89504e470d0a1a0a',name);
  assert.equal(h.toString('ascii',12,16),'IHDR',name);
  const size = [h.readUInt32BE(16),h.readUInt32BE(20)];
  assert.deepEqual(item.size,size);
  if (exact) assert.deepEqual(size,frame);
  assert(Math.abs(size[0]/size[1]-frame[0]/frame[1])<.005);
  assert(!known.has(name)); known.add(name);
  results.stills++;
}
function sha256(file) {
  return createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}
function photo(item,host) {
  const remote = new URL(item.url);
  assert.equal(remote.protocol,'https:');
  assert.equal(remote.host,host);
  assert.match(item.sha256,/^[a-f0-9]{64}$/);
  if (privateCopy) {
    assert.match(item.photo,/^file:[/]{3}/);
    const image = fileURLToPath(item.photo);
    assert.match(image,/\.(webp|jpg)$/i);
    assert.equal(sha256(image),item.sha256,path.basename(image));
    results.photos++;
  } else assert.equal(item.photo,null);
}
for (const [id,name] of [['gallery','Track.html'],['alignment','Alignment.html'],['structure','Structure.html']]) {
  link(data[id],name);
  if (!draft) assert(fs.statSync(local(name)).isFile());
}
data.sheets.forEach(sheet => photo(sheet,'livedoor.blogimg.jp'));
assert.notEqual(data.sheets[0].url,data.sheets[1].url);
assert.equal(new Set([...data.sheets,...data.cars.flatMap(c => [c.angle,c.survey])].map(s => s.sha256)).size,24);
for (const [i,c] of data.cars.entries()) {
  const stem = c.code.replaceAll(' ','-');
  assert.equal(c.code,roster[c.id].code);
  assert.equal(c.number,roster[c.id].number);
  assert.deepEqual(c.notes,notes[c.id]);
  assert(c.notes.changes.every(value => typeof value === 'string' && value.trim()));
  if (!draft) assert(c.notes.changes.length,'Missing changes for ' + c.code);
  if (c.notes.changes.length) results.adjusted++;
  for (const field of ['observation','angleObservation','surveyObservation','remaining']) assert.match(c.notes[field],/\p{Script=Han}/u);
  const study = survey.studies.find(r => r.id === c.id);
  for (const field of ['plate','row','frame']) assert.deepEqual(c.side[field],study[field]);
  assert.deepEqual(c.side.frame,[1200,study.plate === 1 ? 300 : 250]);
  assert(study.row >= 1 && study.row*study.frame[1] <= 1500);
  used.add(study.plate + '/' + study.row);
  assert.equal(c.side.source,survey.source);
  assert.deepEqual(c.angle.frame,[768,432]);
  assert.equal(c.angle.url,angles.find(r => r.id === c.id).url);
  assert.equal(c.angle.number,drivers[i]);
  assert(c.angle.driver && c.angle.event);
  assert.equal(new URL(c.angle.source).origin,'https://www.formula1.com');
  photo(c.angle,'media.formula1.com');
  const support = content('support_views.json').find(r => r.id === c.id);
  assert.equal(c.survey.url,support.url);
  assert.equal(c.survey.sha256,c.notes.surveySHA256);
  assert.deepEqual(c.survey.frame,support.frame);
  assert.equal(new URL(c.survey.source).origin,'https://www.formula1.com');
  photo(c.survey,'media.formula1.com');
  for (const view of ['side','angle','survey']) {
    const ref = c[view], horizontal = view === 'side';
    const points = horizontal ? c.notes.points : c.notes[view+'Points'];
    assert(points.length);
    for (const [name,x,y] of points) {
      assert(name.trim() && Number.isInteger(x) && x >= 0 && x < ref.frame[0]);
      assert(Number.isInteger(y) && y >= 0 && y < ref.frame[1]);
      results.points++;
    }
    const trial = view === 'survey' ? 'Structure/'+stem+'-survey.png' : 'Checks/Proofs/' + stem + (horizontal ? '-profile-01.png' : '-angle-01.png');
    const final = horizontal ? 'Profiles/' + stem + '.png' : 'Studio/' + stem + '-' + view + '.png';
    asset(ref.first,trial,ref.frame,horizontal);
    asset(ref.final,final,ref.frame);
    if (!draft && horizontal) assert.deepEqual(ref.final.size,ref.frame.map(n => n*3));
    if (fs.statSync(local(trial)).size === fs.statSync(local(final)).size)
      assert.notEqual(sha256(local(trial)),sha256(local(final)),'Identical early and final frames for ' + c.code);
    if (view === 'angle' && c.id === 'rb') {
      const blocked = sha256(local(trial)) === '26f9cfcf8ef2bdf5fd10ce26749f3edd7bcc4c757d7860300e3bfa40ab3989a9';
      assert.equal(!!ref.obstructed,blocked);
      const second = 'Checks/Proofs/VCARB-03-angle-02.png';
      if (blocked && fs.existsSync(local(second))) {
        asset(ref.second,second,ref.frame);
        results.alternates++;
      }
    } else assert(!ref.obstructed && !ref.second);
    results.views++;
  }
  results.cars++;
}
assert.equal(used.size,11);
assert.equal(results.stills,66 + results.alternates);
assert.equal(results.photos,privateCopy ? 24 : 0);
if (args.includes('--data-only')) {
  console.log(JSON.stringify(results));
  process.exit(0);
}

// Deterministic test stripes, never original photographs.
function testImage(w,h) {
  function chunk(type,bytes) {
    const buf = Buffer.alloc(bytes.length+12);
    buf.writeUInt32BE(bytes.length); buf.write(type,4); bytes.copy(buf,8);
    buf.writeUInt32BE(crc32(buf.subarray(4,-4)) >>> 0,bytes.length+8);
    return buf;
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(w); header.writeUInt32BE(h,4); header[8] = 8;
  const raw = Buffer.alloc((w+1)*h);
  for (let y=0;y<h;y++) raw.fill(25 + Math.floor(196*y/h),y*(w+1)+1,(y+1)*(w+1));
  return {
    name:'sample-'+w+'x'+h+'.png',mimeType:'image/png',
    buffer:Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),chunk('IHDR',header),
      chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))])
  };
}

async function run() {
  const runtime = path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
  const {chromium} = require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
  const browser = await chromium.launch({
    ...(process.env.EDGE_PATH ? {executablePath:process.env.EDGE_PATH} : {channel:'msedge'}),
    headless:true,args:['--disable-background-networking','--disable-extensions','--disable-gpu']
  });
  const failures = [], network = [];
  try {
    const ctx = await browser.newContext({offline:true,viewport:{width:1440,height:970},colorScheme:'light'});
    const page = await ctx.newPage();
    page.setDefaultTimeout(18000);
    page.on('pageerror',error => failures.push(String(error)));
    page.on('request',request => {
      if (/^https?:/i.test(request.url())) network.push(request.url());
    });
    const click = id => page.locator('#'+id).click();
    const goto = hash => page.goto(pathToFileURL(target).href + '#' + hash);
    const shot = async name => {
      if (!shots) return;
      fs.mkdirSync(shots,{recursive:true});
      await page.screenshot({path:path.join(shots,name+'.png'),fullPage:true});
    };
    const reference = '[data-slot="reference"] .field';
    const first = '[data-slot="first"] .field';
    const final = '[data-slot="final"] .field';
    const imported = new Set();
    async function ready(c,view) {
      await page.waitForFunction(({code,view}) => document.getElementById('code').textContent === code &&
        document.getElementById(view).getAttribute('aria-pressed') === 'true' &&
        document.querySelectorAll('#deck .field[data-state="loading"]').length === 0 &&
        [...document.querySelectorAll('#deck img')].every(i => i.complete && i.naturalWidth > 0),{code:c.code,view});
      for (const [selector,item] of [[first,c[view].first],[final,c[view].final]]) {
        assert.equal(await page.locator(selector).getAttribute('data-state'),'ready',c.code + ' ' + view);
        assert.equal(await page.locator(selector+' img').getAttribute('src'),item.url);
      }
      if(view!=='survey')assert(await page.locator('#surveyLight').isHidden());
      const expected = !!privateCopy || (view === 'side' && imported.has(c.side.plate));
      assert.equal(await page.locator(reference).getAttribute('data-state'),expected ? 'ready' : 'missing');
      const links = await page.evaluate(() => ['original','origin','alignment','gallery'].map(
        id => document.getElementById(id).getAttribute('href')));
      const suffix = '#' + c.id + '/' + view;
      const target = view === 'survey' ? data.structure+'#car='+c.code.replaceAll(' ','-')+'&view=survey' : data.alignment+suffix;
      assert.deepEqual(links,[view === 'side' ? data.sheets[c.side.plate-1].url : c[view].url,
        c[view].source,target,data.gallery+'#'+c.id+(view === 'side' ? '/profile' : '/angle')]);
      assert.equal(await page.locator('#edits li').count(),c.notes.changes.length);
      assert.equal(await page.locator('#observation').textContent(),view === 'side' ? c.notes.observation : c.notes[view+'Observation']);
    }
    async function layout() {
      const size = await page.evaluate(() => ({
        viewport:document.documentElement.clientWidth,total:document.documentElement.scrollWidth,
        bad:[...document.querySelectorAll('#deck .field.ready')].filter(node => {
          const r = node.getBoundingClientRect();
          return r.width < 70 || r.height < 40 || r.x < -1 || r.right > window.innerWidth+1;
        }).length
      }));
      assert(size.total <= size.viewport+1,JSON.stringify(size));
      assert.equal(size.bad,0);
    }
    async function upload(w,h) {
      await page.locator('#photos').setInputFiles(testImage(w,h));
      await page.waitForFunction(() => !!document.getElementById('message').textContent);
    }
    async function meter(c, custom=false) {
      if (draft && !c.survey.light) return;
      const q = c.survey.light;
      const panel=page.locator('#surveyLight');
      await panel.waitFor({state:'visible'});
      await page.locator('#surveyLight>summary').click();
      for (const kind of ['tyres','wings','paint','structure','road']) {
        const i=q.order.indexOf(kind);
        await page.selectOption('#lightArea',kind);
        assert.deepEqual(await page.locator('#levels tr').evaluateAll(rows=>rows.map(
          row=>[row.children[0].textContent,row.children[2].textContent,row.children[3].textContent])),
          q.levels.map((level,k)=>[Math.round(level*100)+'%',q.reference[i][k].toFixed(1),q.observed[i][k].toFixed(1)]));
      }
      await page.selectOption('#lightArea','paint');
      assert.equal(await page.locator('#levels .strip i').count(),10);
      assert.equal(await page.locator('#localDelta div').count(),Object.keys(q.local).length);
      await layout();
      await page.locator('#surveyLight>summary').click();
      if (custom) {
        await upload(...c.survey.frame);
        await page.waitForFunction(()=>document.getElementById('surveyLight').hidden &&
          !document.getElementById('clear').hidden && !document.querySelector('#levels tr'));
        await click('clear');
        await ready(c,'survey');
        await panel.waitFor({state:'visible'});
      }
    }
    async function inspectPoints(c,view) {
      const list = view === 'side' ? c.notes.points : c.notes[view+'Points'];
      const [w,h] = c[view].frame;
      for (let i=0;i<list.length;i++) {
        await page.locator('#focuses button').nth(i).click();
        const [,x,y] = list[i];
        assert.equal(await page.locator('#cursor').inputValue(),String(x));
        const probes = await page.locator('#deck .ready').evaluateAll(fields => fields.map(field =>
          ['--u','--v'].map(k => parseFloat(field.style.getPropertyValue(k)))));
        for (const [u,v] of probes) {
          assert(Math.abs(u/100-(x+.5)/w)<.0001);
          assert(Math.abs(v/100-(y+.5)/h)<.0001);
        }
      }
      await click('reset');
    }
    async function modes(c,view) {
      await click('wipe');
      assert.equal(await page.locator('#deck').getAttribute('data-mode'),'wipe');
      const pair = page.locator('.field.wipe');
      await pair.scrollIntoViewIfNeeded();
      const r = await pair.boundingBox();
      await page.mouse.move(r.x + r.width*.5,r.y+r.height*.52);
      await page.mouse.down();
      await page.mouse.move(r.x + r.width*.72,r.y+r.height*.52,{steps:3});
      await page.mouse.up();
      const w = c[view].frame[0];
      assert(Math.abs(Number(await page.locator('#cursor').inputValue())/w-.72)<.02);
      assert.equal(await pair.locator('.mask img').getAttribute('src'),c[view].first.url);
      assert.equal(await pair.locator(':scope > .surface img').getAttribute('src'),c[view].final.url);
      await click('rows');
      await click('traces');
      assert.equal(await page.locator('#traces').getAttribute('aria-pressed'),'true');
      const original = await page.locator(reference+'.ready').count()!==0;
      assert.equal(await page.locator('#match').isEnabled(),original);
      assert.equal(await page.locator('.tracing').count(),original ? 2 : 1);
      assert.equal(await page.locator('[data-slot="first"] svg').count(),0);
      const layer = data.outlines.cars[c.id][view];
      const finalPath = page.locator('[data-slot="final"] .tracing');
      assert.deepEqual((await finalPath.getAttribute('viewBox')).split(' ').map(Number),
                       [0,0,...c[view].frame.map(n=>n*3)]);
      assert.equal(await finalPath.locator('path.outside').getAttribute('d'),layer.outside);
      assert.equal(await finalPath.locator('path.inside').getAttribute('d'),layer.inside);
      const note = await page.locator('#traceMetric').textContent();
      assert(note.includes(layer.reading[1].toFixed(2)) || note.includes('自选照片'));
      if (original) {
        await click('match');
        assert.equal(await page.locator('.panel').count(),1);
        const match = page.locator('[data-slot="overlay"] .field.wipe');
        assert.equal(await match.locator(':scope > .surface img').getAttribute('src'),c[view].final.url);
        assert.equal(await match.locator('.tracing path.outside').count(),2);
        await match.scrollIntoViewIfNeeded();
        const box=await match.boundingBox();
        await page.mouse.click(box.x+.32*box.width,box.y+.36*box.height);
        assert(Math.abs(Number(await page.locator('#cursor').inputValue())/w-.32)<.02);
      }
      await click('detail');
      assert.equal(await page.locator('.panel').count(),3);
      await click('plus');
      assert.equal(await page.locator('#magnification').textContent(),'4×');
      const frames = await page.locator('.tracing').evaluateAll(items => items.map(o=>{
        const line=o.getBoundingClientRect(),frame=o.parentElement.getBoundingClientRect();
        return Math.max(...['x','y','width','height'].map(attr=>Math.abs(line[attr]-frame[attr])));
      }));
      assert(frames.length && frames.every(e=>e<.5));
      await click('traces');
      assert.equal(await page.locator('.tracing').count(),0);
      assert.equal(await page.locator('#nose').isHidden(),false);
      {
        const oldX=await page.locator('#cursor').inputValue();
        await click('nose');
        assert.equal(await page.locator('#nose').getAttribute('aria-pressed'),'true');
        assert.equal(await page.locator('#deck').getAttribute('data-mode'),'detail');
        assert.equal(await page.locator('[data-slot="first"]').isHidden(),true);
        assert.equal(await finalPath.locator('.clear').getAttribute('d'),layer.tip.clear);
        assert.equal(await finalPath.locator('.prior').getAttribute('d'),layer.tip.prior);
        assert.equal(await page.locator('#occluded').isVisible(),!!layer.tip.behind);
        if (layer.tip.behind) {
          assert.equal(await finalPath.locator('.behind').getAttribute('d'),layer.tip.behind);
        }
        const label = await page.locator('#traceMetric').textContent();
        if (view==='survey') {
          assert(label.includes('轮廓对照'));
          assert((await page.locator('#traceFoot').innerText()).includes('只统计轮胎'));
          assert.equal(await finalPath.locator('.mark,.ray,.hit').count(),0);
          assert(!(await page.locator('#sight').isVisible()));
        } else if (!label.includes('自选照片')) {
          assert(label.includes(layer.tip.errors.map(n=>n.toFixed(2)).join(' → ')));
          assert.equal(await finalPath.locator('circle.mark').count(),layer.tip.points.length);
          assert.equal(await page.locator('#sight').isVisible(),view==='angle');
          if (view==='side' && data.bands) {
            const selector=page.locator('#band');
            assert(await selector.isVisible());
            for(const key of ['upper','halo','pitot']){
              const item=data.bands[c.id][key];
              await selector.selectOption(key);
              assert.equal(await finalPath.locator('circle.sample.target').count(),item.points.filter(x=>x[2]).length);
              assert.equal(await finalPath.locator('circle.sample.new').count(),item.points.filter(x=>x[1]).length);
              assert.equal(await finalPath.locator('circle.sample.old').count(),item.points.filter(x=>x[0]).length);
              assert((await page.locator('#traceMetric').innerText()).includes(item.means.map(v=>v.toFixed(2)).join(' → ')));
              assert(!(await page.locator('#occluded').isVisible()));
            }
            await selector.selectOption('body');
            assert.equal(await finalPath.locator('circle.mark').count(),layer.tip.points.length);
          }
          if (view==='angle') {
            const rays = layer.tip.sights;
            assert.equal(rays.length,layer.tip.points.length);
            const pick = page.locator('#markPick');
            assert.equal(await pick.inputValue(),'-1');
            for (const [k,r] of rays.entries()) {
              await pick.selectOption(String(k));
              const active = finalPath.locator('.mark.active');
              assert.equal(+(await active.getAttribute('cx')),layer.tip.points[k][0]*3);
              assert.equal(+(await active.getAttribute('cy')),layer.tip.points[k][1]*3);
              assert.equal(+(await finalPath.locator('.hit').getAttribute('cx')),r.hit[0]*3);
              assert.equal(+(await finalPath.locator('.hit').getAttribute('cy')),r.hit[1]*3);
              const reading = await page.locator('#markReading').textContent();
              assert(reading.includes([r.prior,r.offset].map(v=>Math.abs(v).toFixed(2)).join(' → ')));
              if (r.reading==='limit') assert(reading.includes('截取范围末端'));
              if (r.first==='Nose quarter turn screw land') assert(reading.includes('快拆螺钉座'));
            }
            await pick.selectOption('-1');
            assert.equal(await finalPath.locator('.ray,.hit,.active').count(),0);
          }
        } else {
          assert(!(await page.locator('#sight').isVisible()));
          assert.equal(await finalPath.locator('.mark,.ray,.hit').count(),0);
        }
        for (const area of view==='survey'?['hoop','body']:['hoop','rim']) {
          const region=area==='hoop'?layer.hoop:layer.tip;
          await page.locator('#band').selectOption(area);
          const prior=area==='rim'?region.seated:region.prior;
          assert.equal(await finalPath.locator('.prior').getAttribute('d'),prior);
          assert.equal(await finalPath.locator('.clear').getAttribute('d'),region.clear);
          assert.equal(await finalPath.locator('.mark,.ray,.hit,.sample').count(),0);
          assert.equal(await page.locator('#occluded').isVisible(),!!region.behind);
          if(region.behind) assert.equal(await finalPath.locator('.behind').getAttribute('d'),region.behind);
          assert((await page.locator('#traceMetric').innerText()).includes('轮廓对照'));
          assert(!(await page.locator('#sight').isVisible()));
          assert.equal(await page.locator('#deck').getAttribute('data-mode'),'detail');
        }
        await click('nose');
        assert.equal(await page.locator('.tracing').count(),0);
        assert.equal(await page.locator('#cursor').inputValue(),oldX);
        assert.equal(await page.locator('#magnification').textContent(),'4×');
      }
      await click('minus');
      await click('lines');
      assert.equal(await page.locator('#lines').getAttribute('aria-pressed'),'false');
      await click('reset');
      const x = Number(await page.locator('#cursor').inputValue());
      await page.keyboard.press('ArrowRight');
      assert.equal(Number(await page.locator('#cursor').inputValue()),x+1);
      await layout();
      await click('rows');
    }
    await goto('mercedes/side');
    for (const c of data.cars) {
      await page.locator('[data-team="'+c.id+'"]').click();
      await ready(c,'side');
      const kit=c.id==='audi'&&data.bahrain?data.bahrain+'#rear':
              c.id==='aston_martin'&&data.vents?data.vents+'#survey':null;
      assert.equal(await page.locator('#optionCompare').getAttribute('href'),kit);
      assert.equal(await page.locator('#optionNote').evaluate(e=>!e.hidden),!!kit);
      if (data.sections) {
        const code = c.code.replaceAll(' ','-');
        assert.equal(await page.locator('#ks-b').textContent(),code);
        if (data.longitudinal) assert.equal(await page.locator('#sectionLink').getAttribute('href'),data.longitudinal+'#'+code+'/axis/tip/both/70');
        const report = data.sections[code];
        const cuts = await page.evaluate(() => Array.from(document.querySelectorAll('#ks-index button'),button=>{
          button.click();
          const cells = Array.from(document.querySelectorAll('#ks-metrics span'),el=>el.textContent);
          return [cells[1],cells[2],cells[5],cells[6],cells[9],cells[10]];
        }));
        assert.deepEqual(cuts,report.beforeMM.map((p,i)=>p.flatMap((x,j)=>[x.toFixed(2),report.afterMM[i][j].toFixed(2)])));
      }
      if (!privateCopy && !imported.has(c.side.plate)) {
        await upload(1200,1500);
        imported.add(c.side.plate);
        await ready(c,'side');
      }
      const crop = await page.locator(reference+' img').evaluate(img => [parseFloat(img.style.top),parseFloat(img.style.height)]);
      assert.equal(crop[0]+0,-100*(c.side.row-1)+0);
      assert.equal(crop[1],100*1500/c.side.frame[1]);
      await layout(); await inspectPoints(c,'side');
      if (c.id === 'mercedes') {
        await modes(c,'side');
        await shot('Review-side');
        if (!privateCopy) {
          await upload(...c.side.frame);
          await page.waitForFunction(() => document.querySelector('[data-slot="reference"] img')?.style.height === '100%');
          await click('clear');
          await page.waitForFunction(() => document.querySelector('[data-slot="reference"] img')?.style.height === '500%');
        }
      }
      await click('angle');
      await ready(c,'angle'); await inspectPoints(c,'angle');
      if (c.angle.second) {
        await click('alternate');
        await page.waitForFunction(url => document.querySelector('[data-slot="first"] img')?.getAttribute('src') === url,c.angle.second.url);
        await click('alternate'); await ready(c,'angle');
      }
      if (c.id === 'mercedes') {
        await modes(c,'angle');
        if (!privateCopy) {
          await upload(640,480);
          assert.equal(await page.locator(reference).getAttribute('data-state'),'missing');
          await page.locator('#photos').setInputFiles(testImage(768,432));
          await page.waitForSelector(reference+'.ready');
          await click('clear'); await ready(c,'angle');
        }
      }
      await click('survey'); await ready(c,'survey'); await inspectPoints(c,'survey');
      await meter(c,c.id==='mercedes');
      await layout();
      if (c.id === 'aston_martin') await modes(c,'survey');
      await click('side'); await ready(c,'side');
    }
    await page.setViewportSize({width:375,height:812});
    await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
    await goto('aston_martin/side');
    const am = data.cars.find(c => c.id === 'aston_martin');
    await ready(am,'side'); await layout();
    if (data.sections) {
      await page.locator('#noseCuts>summary').click();
      await page.selectOption('#ks-other','RB22');
      await layout();
      assert.equal(await page.locator('#ks-a').textContent(),'RB22');
      await page.selectOption('#ks-other','');
      await page.locator('#noseCuts>summary').click();
    }
    await shot('Review-side-375');
    await modes(am,'side');
    await click('survey'); await ready(am,'survey'); await layout(); await meter(am);
    await click('angle'); await ready(am,'angle'); await layout();
    await modes(am,'angle');
    await click('fullscreen');
    await page.waitForSelector('html.focus');
    await layout();
    await click('fullscreen');
    await page.waitForSelector('html:not(.focus)');
    await page.keyboard.press('BracketRight');
    await ready(data.cars[5],'angle');
    await page.keyboard.press('BracketLeft');
    await ready(am,'angle');
    if (data.inspection) {
      assert(privateCopy,'Only the local page can link to private plates');
      const plate = page.locator('#plate');
      const crop = page.locator('#crop');
      const verify = async (c, title) => {
        const stem = c.code.replaceAll(' ','-');
        await plate.selectOption({label:title});
        await page.waitForFunction(key => document.querySelector('#crop').dataset.loaded === key,stem+'/'+title);
        const sheet = data.inspection.sheets.find(item => item.label===title);
        assert((await page.locator('#white').getAttribute('href')).includes('?car='+stem+'&'));
        assert.equal(await page.locator('#whole').getAttribute('href'),sheet.src);
        const [w,h] = await crop.evaluate(c => [c.width,c.height]);
        if (sheet.step) assert.equal(h,sheet.head+sheet.step);
        assert(w>=1400);
        await layout();
      };
      await page.locator('#inspection summary').click();
      await verify(am,'全车侧照');
      await verify(am,'尾翼端板');
      await verify(am,'鼻翼支脚');
      await click('pixel');
      assert(await page.locator('#paper').evaluate(el => el.scrollWidth > el.clientWidth));
      await layout();
      await click('pixel');
      for (const c of data.cars) {
        if (!['rb','redbull','audi','mercedes'].includes(c.id)) continue;
        await goto(c.id+'/side');
        await ready(c,'side');
        if (!(await page.locator('#inspection').evaluate(el => el.open))) await page.locator('#inspection summary').click();
        if (data.inspection.front) {
          assert.equal(await page.locator('#forebody').getAttribute('href'),
            data.inspection.front+'#'+c.code.replaceAll(' ','-')+'/nose/after');
        }
        const eligible = data.inspection.sheets.filter(s => s.cars.includes(c.code.replaceAll(' ','-')));
        assert.equal(await page.locator('#plate option').count(),eligible.length);
        for (const sheet of eligible) if (c.id==='mercedes' || sheet.cars.length<11 || sheet.label==='鼻翼支脚')
          await verify(c,sheet.label);
      }
      results.plates=data.inspection.sheets.length;
    } else assert(!(await page.locator('#inspection').isVisible()));
    assert.deepEqual(network,[]);
    assert.deepEqual(failures,[]);
    console.log(JSON.stringify({...results,viewports:[1440,375],externalRequests:network.length}));
  } finally {
    await browser.close();
  }
}
run().catch(err => {console.error(err);process.exitCode=1;});
