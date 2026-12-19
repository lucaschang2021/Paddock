// Shared checks for the full-size PNG diptych and the self-contained gallery.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {fileURLToPath}=require('node:url');

module.exports=async function compare(page,checks,inDialog,width=2048){
    const view=page.viewportSize();
    const selection=page.locator('#finishA');
    const other=page.locator('#finishB');
    const slider=page.locator('#coatRange');
    const frame=page.locator('#finishLab .compareArea');
    if(inDialog)await page.locator('#compareCoats').click();
    else await page.locator('nav [href="#finishes"]').click();
    await frame.waitFor();
    assert.equal(await selection.locator('option').count(),6);
    assert.equal(await other.locator('option').count(),6);
    const hashes=new Set();
    for(let i=0;i<6;i++){
        await selection.selectOption(String(i));
        await other.selectOption(String(5-i));
        const info=await page.locator('#finishLab').evaluate(async lab=>{
            const images=[lab.querySelector('#coatLeft'),lab.querySelector('#coatRight')];
            await Promise.all(images.map(im=>im.decode()));
            return {
                dims:images.map(im=>[im.naturalWidth,im.naturalHeight]),
                match:images.every((im,i)=>im.alt.endsWith(lab.querySelectorAll('select')[i].selectedOptions[0].label)),
                links:[...lab.querySelectorAll('a[href]')].map(a=>a.href),
                source:images[0].currentSrc
            };
        });
        assert.deepEqual(info.dims,Array(2).fill([width,width*5/8]));
        assert(info.match);
        // Local pages cannot read other file: images back through canvas.
        // Validate decoded dimensions above and hash the original bytes.
        const bytes=inDialog?Buffer.from(info.source.split(',')[1],'base64'):fs.readFileSync(fileURLToPath(info.source));
        hashes.add(createHash('sha256').update(bytes).digest('hex'));
        assert.equal(info.links.length,inDialog?0:4);
        for(const href of info.links)assert(fs.statSync(fileURLToPath(href)).size>0,href);
    }
    assert.equal(hashes.size,6);
    await selection.selectOption('1');await other.selectOption('5');
    await slider.press('Home');assert.equal(await slider.inputValue(),'0');
    await slider.press('End');assert.equal(await slider.inputValue(),'100');
    await slider.scrollIntoViewIfNeeded();
    const box=await slider.boundingBox();
    const y=box.y+box.height*.5;
    await page.mouse.move(box.x+box.width*.65,y);
    await page.mouse.down();await page.mouse.move(box.x+box.width*.38,y,{steps:5});await page.mouse.up();
    assert(Math.abs(+await slider.inputValue()-38)<=1);
    assert.equal(await slider.evaluate(s=>s.parentNode.style.getPropertyValue('--x')),await slider.inputValue()+'%');
    for(const [w,h] of [[1280,860],[390,844],[320,670],[844,390]]){
        await page.setViewportSize({width:w,height:h});
        const okay=await page.evaluate(inDialog=>{
            const scope=document.querySelector(inDialog?'#finishDialog':'#finishLab');
            const r=scope.getBoundingClientRect();
            const area=document.querySelector('#finishLab .compareArea').getBoundingClientRect();
            return {width:scope.scrollWidth<=scope.clientWidth+1&&r.left>=-1&&r.right<=innerWidth+1,
                    height:!inDialog||scope.scrollHeight<=scope.clientHeight+1,
                    fit:area.height>100&&Math.abs(area.width/area.height-(inDialog&&innerWidth<=innerHeight*.8?1:1.6))<.01,
                    pane:area.bottom<=document.querySelector('#finishLab .pair').getBoundingClientRect().top+1};
        },inDialog);
        assert.deepEqual(okay,{width:true,height:true,fit:true,pane:true},'Compare '+w+' '+JSON.stringify(okay));
        if(inDialog&&w===390)await page.screenshot({path:path.join(checks,'Stills-Compare-390.png')});
        if(!inDialog&&w===1280)await page.locator('#finishes').screenshot({path:path.join(checks,'Index-Finishes.png')});
    }
    if(inDialog){
        await page.keyboard.press('Escape');
        await page.locator('#finishDialog').waitFor({state:'hidden'});
        assert(await page.locator('#gallery').isVisible());
    }
    await page.setViewportSize(view);
    console.log('PASS: six independent finish samples, matching labels, keyboard, wipe, four layouts');
};
