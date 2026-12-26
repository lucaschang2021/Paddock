// Local inspection of the rolling before/after light table. No network or image copies.
'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs');
const [folder,preview]=process.argv.slice(2);
assert(folder);
const file=pathToFileURL(path.resolve(folder,'Keel.html')).href;
async function measure(page){
    const proof=await page.evaluate(async()=>{
        const active=Array.from(document.images).filter(im=>im.getAttribute('src'));
        await Promise.all(active.map(img=>img.decode()));
        const viewport=document.documentElement.clientWidth;
        const key=document.querySelector('#shot').selectedOptions[0].textContent;
        const invalid=[];
        for(const img of active){
            const p=img.parentElement.getBoundingClientRect();
            const box=img.getBoundingClientRect();
            if(!img.naturalWidth||box.x>p.x+.2||box.y>p.y+.2||box.right<p.right-.2||
                    box.bottom<p.bottom-.2||Math.abs(box.width/box.height-img.naturalWidth/img.naturalHeight)>.002){
                invalid.push([img.alt,p.width,p.height,box.width,box.height]);
            }
        }
        return {key,invalid,text:document.body.innerText.match(/NaN|undefined|Infinity/),hidden:document.querySelector('#fail').hidden,
            overflow:document.documentElement.scrollWidth-viewport,asset:active[0].getAttribute('src')};
    });
    assert(proof.overflow<=1&&proof.hidden&&proof.invalid.length===0&&!proof.text,JSON.stringify(proof));
    return proof.asset;
}
(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        const pages=await browser.newContext({offline:true});
        const page=await pages.newPage();
        const failed=[];
        page.on('pageerror',e=>failed.push(e.message));
        page.on('request',r=>{if(!r.url().startsWith('file:'))failed.push(r.url())});
        await page.goto(file+'#RB22/nose/0/split');
        await page.setViewportSize({width:1440,height:930});
        assert.equal(await measure(page),'Keel-Turn.webp');
        if(preview){
            const target=path.resolve(preview);
            assert.equal(path.basename(target),'Keel-UI.png');
            assert(fs.existsSync(path.dirname(target)));
            await page.screenshot({path:target});
        }
        const nav=page.locator('#teams button');
        assert.equal(await nav.count(),11);
        const bounds=await page.locator('#mainFrame').boundingBox();
        await page.mouse.move(bounds.x+bounds.width*.40,bounds.y+bounds.height/2);
        await page.mouse.down();
        await page.mouse.move(bounds.x+bounds.width*.69,bounds.y+bounds.height/2);
        await page.mouse.up();
        assert.equal(await page.locator('#slider').inputValue(),'69');
        const families=new Set();
        for(let i=0;i<3;i++){
            await page.locator('#area button').nth(i).click();
            const count=await page.locator('#shot option').count();
            for(let j=0;j<count;j++){
                await page.selectOption('#shot',String(j));
                families.add(await measure(page));
            }
        }
        assert(families.size===7||families.size===9);
        await page.locator('#area button').nth(0).click();
        await page.locator('#noseCuts>summary').click();
        assert.equal(await page.locator('#ks-index button').count(),8);
        await page.locator('#ks-index button').first().press('End');
        assert.match(await page.locator('#ks-pos').textContent(),/300 mm$/);
        await page.locator('#ks-index button').last().press('Home');
        assert.match(await page.locator('#ks-pos').textContent(),/5 mm$/);
        await page.locator('#noseCuts details>summary').click();
        const codes=new Set();
        for(let i=10;i>=0;i--){
            await nav.nth(i).click();
            const code=await nav.nth(i).textContent();
            assert.equal(await page.locator('#code').textContent(),code);
            codes.add(code);
            if(await page.locator('#motion').isVisible()){
                const motion=await page.locator('#motion').getAttribute('href');
                assert(motion.endsWith('White/Travel.html#'+code+'/fore/25/f1-f2'));
            }
            if(fs.existsSync(path.join(folder,'Instruments.json'))){
                const rig=page.locator('#instrumentBench');
                const mounted=['W17','R26','VF-26'].includes(code);
                assert.equal(await rig.isVisible(),mounted);
                if(mounted){
                    await page.locator('#benchTitle').click();
                    const imgs=await page.evaluate(async()=>{
                        const pair=Array.from(document.querySelectorAll('#instrumentGrid img'));
                        await Promise.all(pair.map(im=>im.decode()));
                        return pair.map(im=>[im.naturalWidth,im.getAttribute('src')]);
                    });
                    assert.deepEqual(imgs,[[1920,code+'-rack.png'],[1920,code+'-probe.png']]);
                    await measure(page);
                    await page.locator('#benchTitle').click();
                }
            }
            assert.equal(await page.locator('#ks-b').textContent(),code);
            const inspected=await page.evaluate(()=>{
                let paths=new Set();
                const at=id=>document.getElementById('ks-'+id);
                for(const b of at('index').children){
                    b.click();
                    const p=at('current');
                    const box=p.getBBox();
                    if(box.x<0||box.y<0||box.x+box.width>360||box.y+box.height>218||
                       !(p.getTotalLength()>200&&p.getTotalLength()<1600)||
                       at('rays').querySelectorAll('circle').length!==6||
                       !document.querySelector('#thickness tr').querySelector('.hot')||
                       document.querySelector('#thickness tr .hot').textContent!==b.textContent||
                       p.getAttribute('d').match(/NaN|undefined|Infinity/))return -1;
                    paths.add(p.getAttribute('d'));
                }
                return paths.size;
            });
            assert.equal(inspected,8);
            await measure(page);
        }
        assert.equal(codes.size,11);
        await page.selectOption('#ks-other','RB22');
        assert.equal(await page.locator('#ks-a').textContent(),'RB22');
        const compared=await page.locator('#ks-prior').getAttribute('d');
        await nav.nth(3).click();
        assert.equal(await page.locator('#ks-current').getAttribute('d'),compared);
        assert.equal(await page.locator('#ks-other').inputValue(),'W17');
        await page.selectOption('#ks-other','');
        await nav.first().click();
        for(const width of [1024,768,540,402,375,320]){
            await page.setViewportSize({width,height:886});
            assert.equal(await page.locator('#keelScan').evaluate(node=>node.scrollWidth<=node.clientWidth+1),true);
            for(const key of ['1','2L','2R','2']){
                await page.selectOption('#scale',key);
                await measure(page);
            }
        }
        for(const k of [2,0,1]){
            await page.locator('#mode button').nth(k).click();
            assert.equal(await page.locator('#seam').isVisible(),k===1);
        }
        assert.deepEqual(failed,[]);
        console.log('PASS',codes.size,'cars, 176 sections',families.size,'boards, layouts 320–1440, all zoom and comparison modes, no external requests');
    }finally{
        await browser.close();
    }
})().catch(e=>{console.error(e);process.exitCode=1});
