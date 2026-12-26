'use strict';
// Private, file-based photographic comparison. No embedded or published references.
const {chromium}=require('playwright-core');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const index=JSON.parse(fs.readFileSync(path.join(__dirname,'alternate_views.json'),'utf8'));
const cases=Object.keys(index);

async function check(page,code){
    return page.evaluate(async code=>{
        const el=id=>document.getElementById(id);
        await Promise.all(Array.from(document.images,i=>i.decode()));
        const box=el('stage').getBoundingClientRect();
        const pic=el('photo').getBoundingClientRect();
        const ratio=el('photo').naturalWidth/el('photo').naturalHeight;
        const mode=document.querySelector('#mode [aria-pressed=true]').textContent;
        if(!el('banner').hidden||el('model').textContent!==code.replace('-03',' 03'))throw Error(code);
        if(Math.abs(pic.width/pic.height-ratio)>.002)throw Error('stretched image '+code+' '+pic.width+' / '+pic.height+' vs '+ratio);
        if(document.documentElement.scrollWidth>document.documentElement.clientWidth+1)throw Error('page overflow');
        if(box.width<274||pic.height<box.height*.69)throw Error('image size '+code);
        if(el('stage').dataset.part!=='all'){
            if(pic.x>box.x+.7||pic.y>box.y+.7||pic.bottom<box.bottom-.7||pic.right<box.right-.7)
                throw Error('cropped incorrectly '+code);
        }
        if(mode==='原片'){
            if(el('traces').childElementCount!==0||el('photo').style.opacity!=='1')throw Error('unobscured original');
        }else{
            if(!document.querySelectorAll('#traces path').length)throw Error('no paths');
            if(el('traces').innerHTML.match(/NaN|Infinity|undefined/))throw Error('overlay coordinates');
        }
        return {mode,view:el('stage').dataset.part,mask:el('visibility').value,
            path:decodeURI(el('photo').src),rows:el('samples').rows.length};
    },code);
}
(async()=>{
    const root=process.argv[2];
    const url=pathToFileURL(path.resolve(root,'Alternate.html')).href;
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        const ctx=await browser.newContext({offline:true,viewport:{width:1370,height:962}});
        const fail=[],photos=new Set();
        const p=await ctx.newPage();
        p.on('pageerror',e=>fail.push(e.message));
        p.on('request',r=>{if(!r.url().startsWith('file:'))fail.push(r.url())});
        await p.goto(url+'#W17/nose/seen/both');
        assert.equal(await p.locator('nav button').count(),11);
        for(const [i,code]of cases.entries()){
            await p.locator('#cars button').nth(i).click();
            for(const [j,part]of ['nose','halo','all'].entries()){
                await p.locator('#part button').nth(j).click();
                const save=await check(p,code);
                assert.equal(save.view,part);
                assert(save.path.endsWith('/'+index[code].file));
                if(j<2)assert.equal(save.rows,index[code][part].length);
                photos.add(save.path);
            }
        }
        assert.equal(photos.size,11);
        await p.locator('#cars button').nth(1).click();
        await p.locator('#part button').nth(0).click();
        assert(Number(await p.locator('#last').innerText())<7);
        await p.selectOption('#visibility','isolated');
        assert(Number(await p.locator('#last').innerText())>16);
        for(const width of [320,390,650,940,1024,1440]){
            await p.setViewportSize({width,height:916});
            for(let j=0;j<5;j++){
                await p.locator('#mode button').nth(j).click();
                await check(p,'SF-26');
            }
            const box=await p.locator('#stage').boundingBox();
            await p.mouse.click(box.x+box.width*.28,box.y+box.height*.42);
            const cursor=await p.locator('#split').inputValue();
            assert(Math.abs(Number(cursor)-28)<2);
            assert(await p.evaluate(()=>{
                const x=document.getElementById('prior').width.baseVal.value;
                const y=document.getElementById('current').width.baseVal.value;
                return Math.abs(x/(x+y)-.28)<.02;
            }));
        }
        await p.goto(url+'#A526/halo/seen/after');
        await p.waitForFunction(()=>document.getElementById('model').textContent==='A526');
        const d=await check(p,'A526');
        assert.equal(d.view,'halo');assert.equal(d.mask,'seen');assert.equal(d.mode,'精修后');
        await p.locator('#stage').click();await p.keyboard.press('ArrowRight');
        await check(p,'FW48');
        assert.deepEqual(fail,[]);
        console.log('PASS 11 held frames, 3 crops, material versus first hit, 5 modes, divider, 320–1440 px, local photos only');
    }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
