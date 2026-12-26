// node white-review-check.cjs <private inspection folder> [--final]
'use strict';
const path=require('path'),{pathToFileURL}=require('url'),assert=require('assert/strict');
const {chromium}=require('playwright-core');
async function main(){
  const file=pathToFileURL(path.resolve(process.argv[2],'Review.html')).href;
  const requireAll=process.argv.includes('--final');
  const browser=await chromium.launch({...(process.env.EDGE_PATH ? {executablePath:process.env.EDGE_PATH}:{channel:'msedge'}),
    headless:true,args:['--disable-background-networking','--disable-extensions','--disable-gpu']});
  try {
    const ctx=await browser.newContext({offline:true,viewport:{width:1440,height:970}});
    const page=await ctx.newPage(),fail=[];
    page.on('pageerror',e=>fail.push(String(e)));
    page.on('requestfailed',r=>{if(r.failure().errorText!=='net::ERR_ABORTED')fail.push(r.url())});
    await page.goto(file);
    const results=await page.evaluate(async()=>{
      const rows=[];
      const check=async id=>{await $(id).decode();if(!$(id).naturalHeight)throw Error('No image '+$(id).src)};
      $('photoWrap').open=true;
      for(let i=0;i<list.length;i++){
        $('model').value=i;$('model').dispatchEvent(new Event('change'));
        let layerCount=0;
        const count=list[i].done.length;
        await Promise.all(['profile','p0','p1'].map(check));
        for(const view of Object.keys(cameras)){
          $('btn'+view).click();
          if(!$('btnclay').disabled)$('btnclay').click();
          const layers=cameras[view][2]?['clay','zebra','wire']:['clay'];
          for(const layer of layers){
            $('btn'+layer).click();
            await check('before');
            if(!$('after').hidden){
              await check('after');
              if($('after').naturalWidth!==$('before').naturalWidth)throw Error('Scale');
              $('slide').value=38;$('slide').dispatchEvent(new Event('input'));
              if($('divider').style.width!=='38%')throw Error('Drag');
            }
            layerCount++;
          }
        }
        rows.push([list[i].code,count,layerCount]);
      }
      return rows;
    });
    assert.equal(results.length,11);
    assert.ok(results.every(([,v,k])=>k===52&&(!requireAll||v===20)));
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=390));
    assert.deepEqual(fail,[]);
    console.log('11 cars, 33 photo slots, 572 plates, '+results.reduce((n,r)=>n+r[1],0)+' compared views. Offline / 390 px OK');
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1});
