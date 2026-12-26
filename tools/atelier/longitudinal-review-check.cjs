'use strict';
// Offline DXF viewer checks. Never mount a web server or retrieve assets.
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const crypto=require('node:crypto');
function sha(file){
    return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}
(async()=>{
    const dir=path.resolve(process.argv[2]);
    const url=pathToFileURL(path.join(dir,'Longitudinal.html')).href;
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        const ctx=await browser.newContext({offline:true,viewport:{width:1370,height:898}});
        const err=[];
        const p=await ctx.newPage();
        p.on('pageerror',e=>err.push(e.message));
        p.on('request',r=>{if(!r.url().startsWith('file:'))err.push(r.url())});
        await p.goto(url);
        const catalog=await p.evaluate(()=>{
            const d=JSON.parse(document.getElementById('data').textContent);
            return Object.fromEntries(Object.entries(d.cars).map(([k,c])=>[k,{hash:c.dxf,id:c.team}]));
        });
        assert.equal(Object.keys(catalog).length,11);
        for(const [code,r] of Object.entries(catalog)){
            await p.selectOption('#car',code);
            const dxf=await p.locator('#file').getAttribute('href');
            assert.equal(dxf,'DXF/'+code+'-nose.dxf');
            assert.equal(sha(path.join(dir,dxf)),r.hash);
            assert.equal(await p.locator('#review').getAttribute('href'),'Review.html#'+r.id+'/side/section');
            const report=await p.evaluate(code=>{
                const el=id=>document.getElementById(id);
                const select=(id,v)=>document.querySelector('#'+id+' [data-id="'+v+'"]').click();
                const data=JSON.parse(el('data').textContent).cars[code];
                const table=()=>Array.from(el('rows').rows,x=>Array.from(x.cells,c=>c.textContent));
                let n=0;
                for(const b of [...el('stations').children]){
                    el('stations').children[n].click();
                    const cells=table();
                    for(const [j,phase] of ['before','after'].entries()){
                        const [x,u,v]=data[phase].readings[n];
                        if(el('distance').value!==String(x))throw Error('Wrong station '+x);
                        for(const [i,q]of [v,u,v-u].entries())if(Math.abs(Number(cells[i][j+1])-q)>.0052)throw Error(code+' '+x+' '+i);
                    }
                    n++;
                }
                for(const [idx,mode]of ['axis','pylon','foil'].entries()){
                    select('cut',mode);
                    select('area','bridge');
                    for(const state of ['after','before','both']){
                        select('state',state);
                        const groups=[...document.querySelectorAll('[data-phase]')];
                        if(groups.length!==(state==='both'?2:1))throw Error('Overlay '+code+' '+mode);
                        for(const g of groups){
                            const phase=g.dataset.phase;
                            if(state!=='both'&&phase!==state)throw Error(phase);
                            const count=data[phase].planes[idx].loops.length;
                            if(g.childElementCount!==count)throw Error('Missing loops '+code+' '+mode);
                            for(const path of g.children){
                                if(!path.getAttribute('d').endsWith('Z')||!Number.isFinite(path.getTotalLength())||path.getTotalLength()<=0)throw Error('Bad path');
                            }
                        }
                    }
                    for(const opt of [...el('which').options]){
                        const s=el('which');
                        s.value=opt.value;s.dispatchEvent(new Event('change'));
                        if(s.value!==opt.value)throw Error('Part change');
                    }
                }
                return n;
            },code);
            assert.equal(report,8);
        }
        for(const width of [320,375,540,650,850,1051,1320,1680]){
            await p.setViewportSize({width,height:920});
            await p.goto(url+'#MCL40/pylon/bridge/both/140/1');
            await p.waitForFunction(()=>document.querySelector('#datum').textContent.includes('2 个区间'));
            for(const panel of ['tip','axle','bridge']){
                await p.locator('#area button[data-id="'+panel+'"]').click();
                const dims=await p.evaluate(()=>{
                    const doc=document.documentElement;
                    const a=document.querySelector('#map').getScreenCTM();
                    return {overflow:doc.scrollWidth-doc.clientWidth,scale:a.a/a.d};
                });
                assert(dims.overflow<=1,'Horizontal overflow at '+width+' by '+dims.overflow);
                assert(Math.abs(dims.scale-1)<1e-6);
            }
            const rect=await p.locator('#map').boundingBox();
            await p.mouse.click(rect.x+rect.width*.55,rect.y+rect.height*.55);
            const d=Number(await p.locator('#distance').inputValue());
            assert(d>325&&d<516);
            const hash=new URL(p.url()).hash;
            await p.reload();
            assert.equal(await p.locator('#distance').inputValue(),String(d));
            assert.equal(hash,new URL(p.url()).hash);
            await p.locator('#next').click();
            assert.equal(await p.locator('#model').innerText(),'RB22');
        }
        assert.deepEqual(err,[]);
        console.log('PASS 11 DXF signatures, 176 table readings, closed curves in 3 cuts and modes, pointer, restored views, 320–1680 px');
    }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
