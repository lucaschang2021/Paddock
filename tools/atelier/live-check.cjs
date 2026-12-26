// Use the actual isolated desktop window and renderer. No HTTP fixtures.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {chromium}=require('playwright-core');
const {openStudio}=require('./desktop.cjs');
const {installedModel}=require('./live.cjs');
const root=path.resolve(process.argv[2]);
const cpu=process.argv.includes('--cpu');
const samples=cpu?{device:'CPU',threads:3,samples:6,width:576}:{};
const {series,track,grid:cars,locations}=require('./desktop-series.cjs');
const proofs=locations(root).checks;

async function run(browser){
    const p=await openStudio(browser,root,{viewport:{width:1280,height:932},reducedMotion:'reduce'},null,samples);
    const errors=[],log=[];
    fs.mkdirSync(proofs,{recursive:true});
    p.setDefaultTimeout(180000);
    p.on('pageerror',e=>errors.push(String(e)));
    p.on('request',r=>{if(/^https?:/.test(r.url()))errors.push(r.url())});
    const snap=name=>p.screenshot({path:path.join(proofs,'Cycles-View-'+name+'.png')});
    const click=sel=>p.locator(sel).click();
    const view=i=>p.locator('#views button').nth(i).click();
    const slide=(key,value)=>p.locator(key).evaluate((el,x)=>{el.value=x;el.dispatchEvent(new Event('input'));},value);
    const ready=async (name,check)=>{
        await p.waitForFunction(()=>!document.querySelector('#tracePicture').hidden||
                document.querySelector('#traceStop span').textContent.includes('未完成'));
        const state=await p.locator('#tracePicture').evaluate(img=>({
            title:document.querySelector('#traceStop').title,visible:!img.hidden,raw:img.dataset.job,
            reused:img.dataset.reused==='true',seconds:Number(img.dataset.runtime),
            width:img.naturalWidth,height:img.naturalHeight,src:img.src.slice(img.src.indexOf(',')+1)
        }));
        const {src,raw,...detail}=state;
        assert(state.visible,JSON.stringify(detail));
        const job=JSON.parse(raw);
        assert.equal(job.series??'studio',series);
        for(const [key,val] of Object.entries(check))assert.deepEqual(job[key],val,key);
        assert.equal(Math.max(detail.width,detail.height),samples.width||1280);
        assert(Math.abs(detail.width/detail.height-job.aspect)<.01);
        const bytes=Buffer.from(src,'base64');
        const sha256=createHash('sha256').update(bytes).digest('hex');
        fs.writeFileSync(path.join(proofs,'Cycles-View-'+name+'.jpg'),bytes);
        assert(!log.some(prior=>prior.sha256===sha256),'Different view kept a previous camera frame');
        log.push({name,job,...detail,sha256});
        console.log(name,detail.title,detail.seconds,detail.reused?'warm':'cold');
        return detail;
    };
    await p.evaluate(()=>{
        const picture=document.querySelector('#tracePicture');
        window.developed=[];
        new MutationObserver(()=>{
            if(!picture.hidden)window.developed.push(JSON.parse(picture.dataset.job));
        }).observe(picture,{attributes:true,attributeFilter:['hidden']});
    });
    await click('#theme');
    await view(12);await click('#lamp');await slide('#lampSlide',-100);
    await click('#shoot');
    await p.waitForFunction(()=>document.querySelector('#cameraFrame').naturalWidth>0);
    await snap('Setup');
    await click('#autoTrace');
    const silver=cars.find(c=>c.id==='mercedes');
    const first=await ready('Sidepod',{team:'mercedes',view:12,lamp:-1,gloss:silver.gloss,colour:silver.base,mode:1});
    assert(!first.reused);
    await snap('Ready');
    await slide('#lampSlide',180);
    assert(await p.locator('#tracePicture').isHidden());
    await p.waitForFunction(()=>document.querySelector('#traceStop span').textContent==='正在追踪光线');
    await slide('#lampSlide',30);
    const moved=await ready('Shift',{team:'mercedes',view:12,lamp:.3});
    assert(moved.reused,'The moving arch unnecessarily rebuilt the vehicle');
    const old=await p.evaluate(()=>window.developed.filter(item=>item.lamp===1.8));
    assert.equal(old.length,0,'A superseded frame was presented');
    await p.mouse.move(625,365);await p.mouse.down();await p.mouse.move(679,388,{steps:7});
    assert(await p.locator('#tracePicture').isHidden());
    await p.mouse.up();
    const rotated=await ready('Orbit',{view:12});
    assert(rotated.reused);
    await p.setViewportSize({width:421,height:874});
    await view(4);
    await ready('Overhead',{view:4});
    await snap('Narrow');
    await p.setViewportSize({width:1280,height:932});
    await p.selectOption('#teams','audi');
    await p.waitForFunction(()=>!document.querySelector('canvas').hasAttribute('aria-busy')&&
        document.querySelector('#team').textContent==='Audi');
    await view(11);
    const replacement=await ready('Audi',{team:'audi',view:11});
    assert(!replacement.reused);
    if(process.argv.includes('--custom')){
        if(track)await p.locator('input[type=color]').fill('#a95037');
        await slide('#finish',64);
        await ready('Custom',{team:'audi',view:11,gloss:64,...(track?{mode:0,colour:'a95037'}:{})});
    }
    await click('#traceStop');
    assert(await p.locator('#tracePicture').isHidden());
    assert(await p.locator('#traceStop').isHidden());
    assert.deepEqual(errors,[]);
    const file=path.join(proofs,'Viewport.json');
    fs.writeFileSync(file,JSON.stringify(log,null,2)+'\n');
    await p.close();
    console.log('Verified',log.length,'local ray-traced views');
}

(async()=>{
    for(const car of cars){
        const job={series,team:car.id,mode:1,gloss:car.gloss,recipe:car.finish,colour:car.base};
        assert.equal(installedModel(root,car,job)?.mix,null);
        for(const [i,m] of car.mixes.entries()){
            const custom={series,team:car.id,mode:0,gloss:m.gloss,recipe:m.recipe,colour:m.color};
            assert.equal(installedModel(root,car,custom)?.mix,i+1);
        }
    }
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{await run(browser)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
