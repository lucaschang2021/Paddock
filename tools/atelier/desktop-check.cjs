// Exercise the real offline connection all the way to a packed Blender scene.
'use strict';
const assert=require('node:assert/strict');
const path=require('node:path'),fs=require('node:fs');
const {chromium}=require('playwright-core');
const {openStudio,validate}=require('./desktop.cjs');

async function run(browser,root){
    const folder=path.join(root,'Checks');
    fs.mkdirSync(folder,{recursive:true});
    const page=await openStudio(browser,root,{viewport:{width:1280,height:932},reducedMotion:'reduce'});
    const errors=[];
    page.setDefaultTimeout(70000);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('External request')});
    const capture=name=>page.screenshot({path:path.join(folder,'Cycles-'+team+'-'+view+'-'+name+'.png')});
    const click=selector=>page.locator(selector).click();
    const size=process.argv[3]||'1280';
    const team=process.argv[4]||'mercedes';
    const view=Number(process.argv[5]||0);
    const season=process.argv[6]==='season';
    const colour=process.argv[7]||'94acbd';
    const recipe=process.argv[8]||'2';
    const lamp=process.argv[9]===undefined?undefined:Number(process.argv[9]);
    await page.selectOption('#teams',team);
    if(season)await click('#modes button:first-child');
    await page.locator('input[type=color]').fill('#'+colour);
    await page.selectOption('#recipe',recipe);
    await page.locator('#finish').evaluate(el=>{
        el.value=83;el.dispatchEvent(new Event('input',{bubbles:true}));
    });
    await page.locator('#views button').nth(view).click();
    if(view===0){
        await page.mouse.move(680,370);await page.mouse.down();
        await page.mouse.move(714,385);await page.mouse.up();
    }
    if(lamp!==undefined){
        await click('#lamp');
        await page.locator('#lampSlide').evaluate((el,station)=>{
            el.value=Math.round(station*100);el.dispatchEvent(new Event('input',{bubbles:true}));
        },lamp);
    }
    await click('#shoot');
    if(lamp!==undefined)assert((await page.locator('#shotLabel').innerText()).includes('检漆灯 '+(lamp>0?'+':'')+lamp.toFixed(2)+' m'));
    await page.selectOption('#resolution',size);
    await page.waitForFunction(()=>document.querySelector('#cameraFrame').naturalWidth>0);
    assert(await page.locator('#cameraFrame').evaluate(async img=>{
        await img.decode();
        const sampler=document.createElement('canvas');sampler.width=96;sampler.height=60;
        const ctx=sampler.getContext('2d');ctx.drawImage(img,0,0,96,60);
        const data=ctx.getImageData(0,0,96,60).data;
        const visible=data.filter((x,i)=>i%4===3&&x>32);
        const colours=data.filter((x,i)=>i%4===1);
        return visible.length>100&&Math.max(...colours)-Math.min(...colours)>48;
    }),'The camera preview should contain the rendered car');
    assert.equal(await page.locator('#outputSize').innerText(),size+' × '+Math.round(size*.625)+' px');
    await capture('Setup');
    await click('#captureNow');
    await page.waitForFunction(()=>document.querySelector('#gallery.developed[open] #still')?.naturalWidth>0
        ||document.querySelector('#renderProgress').innerText.includes('未完成'),null,{timeout:1800000});
    assert.equal(await page.locator('#gallery.developed[open]').count(),1,'Cycles job failed');
    await page.waitForFunction(()=>document.querySelector('#still').complete);
    await capture('Result');
    const dimensions=await page.locator('#still').evaluate(img=>[img.naturalWidth,img.naturalHeight]);
    assert.deepEqual(dimensions,[Number(size),Math.round(size*.625)]);
    assert.equal(await page.locator('#printAngles').isVisible(),false);
    assert.equal(await page.locator('#compareCoats').isVisible(),false);
    const name=(await page.locator('#printFinish').innerText()).split(' / ').pop();
    const dir=path.join(root,'Renders',name),job=JSON.parse(fs.readFileSync(path.join(dir,'camera.json')));
    assert.equal(job.team,team);assert.equal(job.view,view);assert.equal(job.colour,colour);
    assert.equal(job.gloss,83);assert.equal(job.recipe,Number(recipe));assert.equal(job.mode,+!season);
    if(view===0)assert.ok(Math.abs(job.yaw+.733)>.15,'Free orbit was lost');
    assert.equal(job.lamp,lamp);
    assert.deepEqual(validate(job),job);
    for(const position of [-3.5,0,3.5])assert.equal(validate({...job,lamp:position}).lamp,position);
    for(const position of [-3.51,3.51,Infinity,NaN,'0',null])assert.throws(()=>validate({...job,lamp:position}));
    for(const bad of [{mode:3},{team:'not-a-team'},{edge:1e6},{yaw:Infinity},{colour:'#000'},{centre:[]}]){
        assert.throws(()=>validate({...job,...bad}));
    }
    for(const suffix of ['-custom.png','-custom.blend','.glb']){
        const files=fs.readdirSync(dir).filter(f=>f.endsWith(suffix));
        assert.equal(files.length,1);
        assert.ok(fs.statSync(path.join(dir,files[0])).size>40000);
    }
    await click('#magnify');
    await page.waitForSelector('#lightTable.enlarged');
    await click('#proofViews button:first-child');
    assert(await page.locator('#still').evaluate(async img=>{
        await img.decode();return img.src===document.querySelector('#cameraFrame').src;
    }));
    await click('#proofViews button:last-child');
    assert.equal(await page.locator('#still').evaluate(async img=>{
        await img.decode();return img.naturalWidth;
    }),Number(size));
    assert.equal(await page.locator('#lightTable.enlarged').count(),1);
    await click('#closePrint');
    assert.equal(await page.locator('#hex').innerText(),'#'+colour.toUpperCase());
    await click('#prints');
    assert.equal(await page.locator('#printAngles').isVisible(),true);
    assert.equal(await page.locator('#proofViews').isVisible(),false);
    await click('#closePrint');
    assert.deepEqual(errors,[]);
    console.log('PASS camera, physical finish, zoom, original album and packed output',dir);
}
(async()=>{
    const b=await chromium.launch(require('./render-options.cjs'));
    try{await run(b,path.resolve(process.argv[2]))}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
