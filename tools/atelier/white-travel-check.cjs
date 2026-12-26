'use strict';
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const fs=require('node:fs');

(async()=>{
    const dir=path.resolve(process.argv[2]);
    const uri=pathToFileURL(path.join(dir,'Travel.html')).href;
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        const ctx=await browser.newContext({offline:true,viewport:{width:1280,height:860}});
        const page=await ctx.newPage(),errors=[];
        page.on('pageerror',e=>errors.push(e.message));
        page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
        await page.goto(uri+'#A526/fore/25/f1-f2');
        assert.equal(await page.locator('#readout').textContent(),'1.62 mm');
        const tested=await page.evaluate(()=>{
            const el=id=>document.getElementById(id);
            const file=JSON.parse(el('motion').textContent);
            let n=0;
            const cars=[];
            for(const [code,car]of Object.entries(file.cars)){
                const choice=el('car');choice.value=code;
                choice.dispatchEvent(new Event('change'));
                const file=el('blend').getAttribute('href');
                if(file!==code+'.blend'||el('return').getAttribute('href')!=='Index.html#'+code||
                    !el('long').getAttribute('href').startsWith('../Longitudinal.html#'+code+'/'))throw Error('Link '+code);
                cars.push(file);
                for(const button of el('section').children){
                    button.click();
                    const id=button.dataset.key;
                    const view=el('plot').querySelector('[data-pose=view]');
                    const layers=[...view.children];
                    if(layers.length!==Object.keys(car.planes[id]).length)throw Error('Section '+id);
                    for(let j=0;j<25;j++){
                        el('frame').value=j+1;
                        el('frame').dispatchEvent(new Event('input'));
                        for(const node of layers){
                            if(node.getTotalLength()<=0||node.getAttribute('d').includes('NaN'))throw Error('Invalid cut '+code+' '+id);
                        }
                        for(const pair of el('pairs').children){
                            const row=car.gaps[pair.dataset.key][j];
                            if(Number(pair.querySelector('b').textContent)!==Number(row[0].toFixed(2)))throw Error('Incorrect clearance');
                            n++;
                        }
                    }
                    for(const p of el('pairs').children){
                        p.click();
                        const key=p.dataset.key;
                        el('closest').click();
                        const rows=car.gaps[key];
                        const min=Math.min(...rows.map(q=>q[0]));
                        if(rows[Number(el('frame').value)-1][0]!==min)throw Error('Bad minimum '+code);
                        if(parseFloat(el('readout').textContent)!==Number(min.toFixed(2)))throw Error('Bad result '+code);
                    }
                }
            }
            return {cars,n};
        });
        assert.equal(tested.n,2200);assert.equal(tested.cars.length,11);
        for(const file of tested.cars)assert(fs.existsSync(path.join(dir,file)));
        for(const w of [320,375,622,890,1024,1432]){
            await page.setViewportSize({width:w,height:900});
            await page.goto(uri+'#W17/nose/18/shell-f2');
            await page.waitForFunction(()=>document.getElementById('title').textContent==='W17');
            for(const id of ['nose','fore','aft']){
                await page.locator('#section [data-key="'+id+'"]').click();
                const fit=await page.evaluate(()=>{
                    const m=document.getElementById('plot'),a=m.getScreenCTM();
                    const paths=[...m.querySelectorAll('[data-pose=view] path:not([data-role=shell])')];
                    return document.documentElement.scrollWidth<=document.documentElement.clientWidth+1&&
                        Math.abs(a.a/a.d-1)<1e-5&&paths.every(p=>{
                            const r=p.getBBox();return r.y>0&&r.y+r.height<m.clientHeight-17;
                        });
                });
                assert(fit,id+' at '+w);
            }
        }
        await page.locator('#grid [data-code=VCARB-03]').click();
        await page.locator('#section [data-key=fore]').click();
        await page.locator('#play').click();
        await page.waitForFunction(()=>document.getElementById('play').textContent==='播放');
        assert.equal(await page.locator('#frame').inputValue(),'25');
        await page.locator('#back').click();
        await page.reload();
        assert.equal(await page.locator('#frame').inputValue(),'24');
        assert.equal(await page.locator('#car').inputValue(),'VCARB-03');
        assert.deepEqual(errors,[]);
        console.log('PASS 11 cars, 3 planes, 25 frames, 2200 clearances, minima, pose replay, 320–1432 px');
    }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
