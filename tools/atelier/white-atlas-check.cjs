// node white-atlas-check.cjs <Track/White> [--proof]
'use strict';
const path=require('path'),{pathToFileURL}=require('url'),assert=require('assert/strict');
const {chromium}=require('playwright-core');
async function main(){
 const uri=pathToFileURL(path.resolve(process.argv[2],'Index.html')).href;
 const browser=await chromium.launch({...(process.env.EDGE_PATH?{executablePath:process.env.EDGE_PATH}:{channel:'msedge'}),
   headless:true,args:['--disable-background-networking','--disable-extensions','--disable-gpu']});
 try{
  const ctx=await browser.newContext({offline:true,viewport:{width:1440,height:970}});
  const page=await ctx.newPage(),issues=[];
  page.on('pageerror',e=>issues.push(String(e)));
  page.on('requestfailed',r=>{if(r.failure().errorText!=='net::ERR_ABORTED')issues.push(r.url())});
  await page.goto(uri+'#R26');
  assert.equal(await page.locator('h1').textContent(),'R26');
  const metrics=await page.evaluate(async preview=>{
    if(proof!==preview || cars.length!==11) throw Error('state');
    let rows=0,otherRows=0;
    for(const [i,c] of cars.entries()){
      if(c.forms.length!==4||c.forms.some(f=>f.w*2*f.h>16e6||f.rows.length!==10))throw Error('plates');
      $('teams').children[i].click();
      if($('code').textContent!==c.code||$('report').getAttribute('href')!==c.code+'.json'||!location.hash.endsWith(c.code))throw Error('selection');
      if(!proof){
        await $('cover').decode();
        if($('cover').naturalWidth<2880||$('blend').getAttribute('href')!==c.code+'.blend'||$('png').getAttribute('href')!==c.code+'.png')throw Error('still');
      }
      if(!proof){
        $('detail').click();await $('cover').decode();
        if($('cover').naturalWidth<1920||$('png').getAttribute('href')!==c.macro)throw Error('detail');
        $('micro').click();await $('cover').decode();
        if(Boolean(c.optics.hidden)!==Boolean(c.optics.cutaway)||
           (c.optics.hidden&&!$('opticnote').textContent.includes(c.optics.cutaway)))throw Error('unlabelled cutaway');
        const metre=$('rule').getBoundingClientRect().width/$('cover').getBoundingClientRect().width*c.optics.widthMM;
        if($('rule').hidden||$('opticnote').hidden||!$('opticnote').textContent.includes(c.optics.caption)||
           Math.abs(metre-parseInt($('rulervalue').textContent,10))>.05||
           $('cover').naturalWidth!==c.optics.pixels[0]||$('png').getAttribute('href')!==c.code+'-micro.png')throw Error('micro optics');
        $('wide').click();await $('cover').decode();
        if(!$('rule').hidden||!$('opticnote').hidden)throw Error('wide scale');
      }
      if(!proof){
        const label=$('actuation').textContent, span=c.trimSpan;
        if($('travel').hidden||$('travel').getAttribute('href')!=='Travel.html#'+c.code+'/fore/25/f1-f2'||
           $('poses').getAttribute('href')!=='Actuation.json'||$('poses').hidden||
           !label.includes(Math.abs(c.rodAngle[0]).toFixed(1)+'°')||!label.includes(c.mast[0].toFixed(1))||
           !label.includes(span.length===2?'左右分段':'跨过中线'))throw Error('measured parts');
      }
      if(!$('skin').textContent.includes(c.mirror.samples.toLocaleString('en-US'))||$('skin').textContent.includes('undefined')||!$('residuals').textContent.includes('px')||
         $('residuals').textContent.includes('undefined')||$('step').getAttribute('href')!=='../STEP/'+c.code+'.step')throw Error('metrics');
      for(const [k,stack] of c.forms.entries()){
        $('layers').children[k].click();
        await Promise.all([$('base').decode(),$('result').decode()]);
        if($('base').naturalWidth!==stack.w*2||$('result').naturalHeight!==stack.h)throw Error('resolution');
        for(const [j,r] of stack.rows.entries()){
          $('views').children[j].click();
          const frame=$('picture').getBoundingClientRect(),a=$('base').getBoundingClientRect(),b=$('result').getBoundingClientRect();
          const scale=frame.width/stack.w;
          if(Math.abs(frame.height-r.h*scale)>.1||Math.abs(a.top+r.y*scale-frame.top)>.8||
             Math.abs(a.left-b.left-frame.width)>.1||Math.abs(a.top-b.top)>.1||
             b.top>frame.top+.5||b.bottom<frame.bottom-.8)throw Error('row registration '+c.code+' '+r.label);
          rows++;
        }
        const pair=cars[(i+1)%cars.length];
        $('against').value=pair.code;$('against').dispatchEvent(new Event('change'));
        await Promise.all([$('base').decode(),$('result').decode()]);
        if($('base').getAttribute('src')!==pair.forms[k].file||$('result').getAttribute('src')!==stack.file)throw Error('pair paths');
        for(const [j,r] of stack.rows.entries()){
          $('views').children[j].click();
          const frame=$('picture').getBoundingClientRect(),a=$('base').getBoundingClientRect(),b=$('result').getBoundingClientRect();
          if(Math.abs(a.left-b.left)>.1||Math.abs(a.left+frame.width-frame.left)>.1||
             Math.abs(a.top-b.top)>.1||Math.abs(a.top+r.y*frame.width/stack.w-frame.top)>.8||
             !$('base').alt.startsWith(pair.code+' · '+r.label)||!$('scrub').getAttribute('aria-valuetext').includes(pair.code))throw Error('cross '+c.code+' '+r.label);
          otherRows++;
        }
        $('against').value='';$('against').dispatchEvent(new Event('change'));
        await $('base').decode();
        if($('base').classList.contains('other')||$('base').getAttribute('src')!==stack.file)throw Error('return');
      }
      for(const [selector,n] of [['new',0],['old',100],['split',50]]){
        $(selector).click();if(Number($('scrub').value)!==n)throw Error('scrub endpoint');
      }
      $('scrub').value=37;$('scrub').dispatchEvent(new Event('input'));
      if($('picture').style.getPropertyValue('--cut')!=='37%')throw Error('scrub');
    }
    const other=cars[0];
    $('against').value=other.code;$('against').dispatchEvent(new Event('change'));
    $('teams').children[0].click();
    if(opponent()!==cars.at(-1)||mode!==3||view!==9)throw Error('swap');
    await Promise.all([$('base').decode(),$('result').decode()]);
    if(rows!==440||otherRows!==rows)throw Error('coverage');
    return rows;
  },process.argv.includes('--proof'));
  await page.click('#lineup summary');
  const ready=()=>page.waitForFunction(()=>document.querySelectorAll('#contact canvas[data-ready]').length===12,null,{timeout:160000});
  await ready();
  for(const width of [390,320,768,1280,1920]){
    await page.setViewportSize({width,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),String(width));
  }
  const pair=await page.evaluate(()=>{
    if($('contact').querySelectorAll('button:disabled').length!==1)throw Error('right hand model');
    const ref=$('contact').querySelector('canvas');
    if(!ref.dataset.ready.endsWith('/edge/before'))throw Error('wrong original');
    for(const c of $('contact').querySelectorAll('canvas')){
       if(c.width!==ref.width||c.height!==ref.height||c.getBoundingClientRect().width<200)throw Error('contact aspect');
    }
    $('contact').children[3].click();
    return [opponent()?.code,active.code,$('lineup').open,mode,view];
  });
  assert.deepEqual(pair,['MCL40','W17',false,3,9]);
  await page.click('#lineup summary');
  await page.evaluate(()=>{
    $('layers').children[2].click();
    $('layers').children[0].click();
    $('views').children[3].click();
    $('views').children[8].click();
  });
  await ready();
  assert.equal(await page.evaluate(()=>{
     const items=[...$('contact').querySelectorAll('canvas')];
     if(!items.every(x=>x.dataset.ready.includes('/roll/')))throw Error('stale lineup');
     $('contact').children[0].click();
     return $('lineup').open||$('against').value||$('base').classList.contains('other');
  }),false);
  const proofMode=process.argv.includes('--proof');
  if(!proofMode){
    await page.setViewportSize({width:375,height:812});
    const tested=await page.evaluate(async()=>{
      const el=id=>document.getElementById(id);
      let count=0;
      // Local-file canvases cannot be read back in Edge. Measure the actual
      // source rectangles. white_atlas.py checks the corresponding pixels.
      const drawn=new Map(),draw=CanvasRenderingContext2D.prototype.drawImage;
      CanvasRenderingContext2D.prototype.drawImage=function(image,...params){
        if(['closeBefore','closeAfter'].includes(this.canvas.id))
          drawn.set(this.canvas.id,[image.getAttribute('src'),...params]);
        return draw.call(this,image,...params);
      };
      for(const [z,zone] of zones.entries()){
        el('closeZones').children[z].click();
        for(const [m,b] of [...el('closeViews').children].entries()){
          if(b.hidden)continue;
          b.click();
          for(const [i,car] of cars.entries()){
            el('teams').children[i].click();
            await closeups(car);
            const rail=el('closePair'),f=el('closeBefore'),g=el('closeAfter');
            if(rail.dataset.ready!=='#'+car.code+'/'+zone.key+'/'+stylesKey[m]||
               !el('focusKey').textContent.startsWith(car.code)||!el('closeReadout').textContent.includes('→')||
               !el('openSheet').href.endsWith('/'+zone.src))throw Error('edition '+rail.dataset.ready);
            if(document.documentElement.scrollWidth>innerWidth||f.width!==g.width||f.height!==g.height||
               f.getBoundingClientRect().width<300||g.getBoundingClientRect().y<=f.getBoundingClientRect().y)
                throw Error('paired image size '+rail.dataset.key);
            const w=m===3?432:zone.width,h=zone.height;
            for(const [j,cn] of [f,g].entries()){
              const src=[zone.src,350+m*(2*zone.width+32)+j*(w+4),340+i*(h+22),w,h,0,0,w,h];
              if(JSON.stringify(drawn.get(cn.id))!==JSON.stringify(src)||cn.width!==w||cn.height!==h)
                throw Error('bad crop '+rail.dataset.key);
            }
            count++;
          }
        }
      }
      CanvasRenderingContext2D.prototype.drawImage=draw;
      return count;
    });
    assert.equal(tested,143);
    await page.setViewportSize({width:1440,height:970});
    await page.goto(uri+'?check=arm#A526/seats/clay');
    await page.waitForSelector('#closePair[data-ready="#A526/seats/clay"]');
    assert.match(await page.locator('#closeReadout').innerText(),/上叉臂 19 → 0/);
    await page.goto(uri+'?check=local#AMR26/halo/brow');
    await page.waitForSelector('#closePair[data-ready="#AMR26/halo/brow"]');
    assert.equal(await page.evaluate(()=>document.getElementById('closeBefore').getBoundingClientRect().y===
                      document.getElementById('closeAfter').getBoundingClientRect().y),true);
    console.log('143 matched detail pairs and direct links OK.');
  }
  assert.deepEqual(issues,[]);
  console.log('Offline. 11 chassis / '+metrics+' originals + as many cross-chassis plates / 5 viewport widths / 12-up registered contact sheet and controls OK.');
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1});
