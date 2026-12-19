// Layout and saved finishes across isolated studio windows. No render required.
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const {openStudio,readPaints}=require('./desktop.cjs');

async function test(browser,root){
    const temp=fs.mkdtempSync(path.join(os.tmpdir(),'AtelierTest-'));
    const file=path.join(temp,'paint.json');
    const opt={viewport:{width:780,height:600},reducedMotion:'reduce'};
    const first=await openStudio(browser,root,opt,file);
    first.setDefaultTimeout(120000);
    await first.selectOption('#recipe','4');
    await first.locator('input[type=color]').fill('#bf193c');
    await first.locator('#modes button').first().click();
    // Wait for the same binding that handles the writes.
    const colours=await first.evaluate(()=>window.atelierPalettes());
    assert.deepEqual(colours.mercedes,{mode:0,col:'bf193c',finish:.79,recipe:4});
    assert.deepEqual(readPaints(file),colours);
    await first.close();
    const page=await openStudio(browser,root,opt,file);
    page.setDefaultTimeout(120000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    assert.equal(await page.locator('#recipe').inputValue(),'4');
    assert.equal(await page.locator('#hex').textContent(),'#BF193C');
    assert.equal(await page.locator('#modes button').first().getAttribute('aria-pressed'),'true');
    await page.locator('#expand').click();
    await page.locator('#shoot').click();
    assert.match(await page.locator('#shotLabel').textContent(),/BF193C/);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('body.clean').count(),1);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('body.clean').count(),0);
    await page.selectOption('#teams','rb');
    assert.equal(await page.locator('#team').innerText(),'Racing Bulls');
    for(const [width,height] of [[320,700],[390,844],[515,760],[768,990],[925,721],[1344,840]]){
        await page.setViewportSize({width,height});
        const result=await page.evaluate(()=>{
            const areas=['.brand','#shoot','#prints','.teamSwitch','#theme'].map(
                key=>document.querySelector(key).getBoundingClientRect()).filter(r=>r.width>0);
            const overlap=areas.some((r,i)=>i&&areas[i-1].right>r.left+.5);
            return {overlap,overflow:areas.some(r=>r.left<-.5||r.right>innerWidth+.5)};
        });
        assert.deepEqual(result,{overlap:false,overflow:false},'Header at '+width+': '+JSON.stringify(result));
        await page.locator('#shoot').click();
        const panel=page.locator('#capture');
        assert.equal(await panel.evaluate(p=>p.scrollWidth<=p.clientWidth+1),true,'Panel '+width);
        await page.waitForFunction(()=>!document.querySelector('#captureNow').disabled);
        assert(await page.locator('#cameraFrame').evaluate(async img=>{
            await img.decode();
            const canvas=document.querySelector('canvas');
            return img.naturalWidth===canvas.width&&img.naturalHeight===canvas.height;
        }),'Camera preview uses current canvas at '+width);
        for(const edge of ['1280','2560','3840']){
            await page.locator('#resolution').selectOption(edge);
            const dims=(await page.locator('#outputSize').textContent()).match(/\d+/g).map(Number);
            assert.equal(Math.max(...dims),Number(edge));
        }
        await page.locator('#closeCapture').click();
    }
    assert.deepEqual(errors,[]);
    console.log('PASS: isolated palette saved and restored, 6 widths, 3 crop sizes, fullscreen keyboard controls');
}
(async()=>{
    const b=await chromium.launch(require('./render-options.cjs'));
    try{await test(b,path.resolve(process.argv[2]))}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
