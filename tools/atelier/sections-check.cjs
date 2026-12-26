// Exercise every station and both team selectors in the offline drawing.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL,fileURLToPath}=require('node:url');
const {chromium}=require('playwright-core');
const root=path.resolve(process.argv[2]);
const reports=path.join(root,'Checks');
const href=pathToFileURL(path.join(root,'Sections.html')).href;
const sections=JSON.parse(fs.readFileSync(path.join(reports,'Sections.json'),'utf8'));
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking']});
 try{
    const page=await browser.newPage({offline:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push(r.url())});
    await page.goto(href);
    assert.equal(await page.locator('#a option').count(),11);
    assert.equal(await page.locator('#b option').count(),11);
    for(const [width,height] of [[1440,995],[936,990],[768,1024],[390,844],[320,740]]){
        await page.setViewportSize({width,height});
        const issues=await page.evaluate(async()=>{
            await Promise.all([...document.images].map(img=>img.decode()));
            const off=[...document.querySelectorAll('nav,main,select,svg,output,td,th,a')].filter(e=>{
                const r=e.getBoundingClientRect();
                return r.left<-.5||r.right>innerWidth+.5
            });
            return [document.documentElement.scrollWidth,off.map(e=>e.tagName),document.querySelectorAll('#cut path[d]').length]
        });
        assert.deepEqual(issues,[width,[],11]);
        if(width===1440||width===390)await page.screenshot({path:path.join(reports,'Index-Sections-'+width+'.png'),fullPage:true});
    }
    const all=new Set();
    for(const [i,c] of sections.models.entries()){
        const other=sections.models[(i+1)%11];
        await page.selectOption('#a',c.id);
        await page.selectOption('#b',other.id);
        const data=await page.evaluate(async()=>{
            const q=s=>document.querySelector(s);
            const paths=new Set();
            await Promise.all([...document.images].map(img=>img.decode()));
            const slider=q('#position');
            const measure=i=>+q('tbody tr').children[i].textContent;
            for(let x=25;x<=+slider.max;x+=25){
                slider.value=x;
                slider.dispatchEvent(new Event('input'));
                const current=q('#cut .a').getAttribute('d');
                if(current===q('#cut .b').getAttribute('d')||!current.endsWith('Z'))throw Error('Pair mismatch');
                if(!q('output').textContent.includes(x+' mm')||+q('#plane').getAttribute('x1')!==x)throw Error('Plane');
                if(Math.abs(measure(1)-measure(2)-measure(3))>.001)throw Error('Delta');
                paths.add(current)
            }
            return {n:paths.size,ids:[q('#a').value,q('#b').value],links:[...document.links].map(a=>a.href)}
        });
        assert.equal(data.n,Math.min(c.planes,other.planes));assert.deepEqual(data.ids,[c.id,other.id]);
        for(const link of data.links)all.add(fileURLToPath(link));
    }
    for(const file of all)assert(fs.existsSync(file),file);
    await page.selectOption('#b',await page.locator('#a').inputValue());
    assert.notEqual(await page.locator('#a').inputValue(),await page.locator('#b').inputValue());
    await page.goto(href+'?a=audi&b=ferrari&x=25');
    assert.equal(await page.locator('#a').inputValue(),'audi');
    assert.equal(await page.locator('#b').inputValue(),'ferrari');
    await page.locator('#position').press('ArrowRight');
    assert.equal(await page.locator('output').textContent(),'X = 50 mm');
    assert.deepEqual(errors,[]);
    console.log('PASS 11 teams, '+sections.curves+' sections, paired contours, numeric differences, swapping, links, keyboard, five layouts');
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
