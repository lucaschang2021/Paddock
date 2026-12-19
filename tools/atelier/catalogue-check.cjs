// Check local links, dimensions, keyboard controls and the printed contact sheet.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {pathToFileURL,fileURLToPath} = require('node:url');
const {chromium} = require('playwright-core');
const root = path.resolve(process.argv[2]);
const checks = path.join(root,'Checks');
const url = pathToFileURL(path.join(root,'Index.html')).href;

async function verify(browser){
    fs.mkdirSync(checks,{recursive:true});
    const page = await browser.newPage({offline:true,reducedMotion:'reduce',viewport:{width:1440,height:900}});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('requestfailed',r=>errors.push(r.url()));
    page.on('request',r=>{if(r.url().startsWith('http'))errors.push(r.url())});
    await page.goto(url);
    const frames = page.locator('article .frame img');
    const ready = () => frames.evaluateAll(async images=>{
        await Promise.all(images.map(i=>i.decode()));
        return images.every(im=>im.naturalWidth>=2080&&im.naturalHeight*8===im.naturalWidth*5);
    });
    assert.equal(await frames.count(),11);
    assert(await ready());
    const details=page.locator('#details .plates:not(.optics) img');
    assert.equal(await details.count(),3);
    assert(await details.evaluateAll(async images=>{
        await Promise.all(images.map(i=>i.decode()));
        return images.every(i=>i.naturalWidth===2368 && i.naturalHeight===1480);
    }));
    const proof=path.join(checks,'Cameras.json');
    const studies=fs.existsSync(path.join(root,'Studio','Optics'));
    if(studies){
        const pics=page.locator('#optics img');
        assert.equal(await pics.count(),2);
        assert(await pics.evaluateAll(async images=>{
            for(const pic of images){pic.loading='eager';await pic.decode()}
            return images.every(i=>i.naturalWidth===3840 && i.naturalHeight===2400);
        }));
    }
    if(fs.existsSync(proof)){
        const shots=page.locator('#captures img');
        assert.deepEqual(await shots.evaluateAll(async images=>{
            for(const pic of images){pic.loading='eager';await pic.decode()}
            return images.map(i=>[i.naturalWidth,i.naturalHeight]);
        }),JSON.parse(fs.readFileSync(proof,'utf8')).captures.map(f=>[f.width,f.height]));
    }
    for(const [width,height] of [[1440,900],[912,820],[740,960],[390,844],[320,700]]){
        await page.setViewportSize({width,height});
        const status = await page.evaluate(()=>{
            const links=[...document.querySelectorAll('a,button')].filter(x=>x.getBoundingClientRect().width>0);
            const off=links.filter(a=>{
                const r=a.getBoundingClientRect();
                return r.x<-.5 || r.right>innerWidth+.5;
            });
            const over=links.filter((a,i)=>links.slice(i+1).some(b=>{
                const j=a.getBoundingClientRect(),k=b.getBoundingClientRect();
                return Math.min(j.right,k.right)-Math.max(j.left,k.left)>1 &&
                       Math.min(j.bottom,k.bottom)-Math.max(j.top,k.top)>1
            }));
            return {scroll:document.documentElement.scrollWidth>innerWidth,
                    off:off.map(x=>x.innerText),over:over.map(x=>x.innerText)};
        });
        assert.deepEqual(status,{scroll:false,off:[],over:[]},'Layout '+width+' '+JSON.stringify(status));
        if([390,1440].includes(width))
            await page.screenshot({path:path.join(checks,'Index-'+width+'.png')});
    }
    if(fs.existsSync(path.join(root,'Studio','W17-motion.mp4')))await require('./motion-check.cjs')(page);
    for (const [key,view] of [['front',5],['cockpit',4],['feature',11],['hero',0]]) {
        if(key!=='feature'){
            await page.locator('.thumbs [data-angle="'+key+'"]').press('Enter');
            const folder=studies&&key!=='hero'?'Studio/Optics':'Studio';
            assert.equal(await page.locator('.cover').getAttribute('href'),folder+'/W17-'+key+'.png');
            if(studies&&key!=='hero')assert.equal(await page.locator('.cover img').evaluate(async image=>{
                await image.decode();return image.naturalWidth;
            }),3840);
            assert((await page.locator('.cta').getAttribute('href')).endsWith('view='+view));
        }
        await page.locator('.switch [data-angle="'+key+'"]').press('Enter');
        assert(await ready());
        const links=await page.locator('article .viewer').evaluateAll(items=>items.map(x=>x.href));
        assert.equal(links.length,11);
        assert(links.every(x=>x.endsWith('view='+view)));
        const pictures=await frames.evaluateAll(items=>items.map(x=>x.src));
        assert.equal(new Set(pictures).size,11);
        assert(pictures.every(x=>x.endsWith(key+'.png')));
        const projects=await page.locator('article .file a:last-child').evaluateAll(items=>items.map(x=>x.href));
        assert.equal(projects.length,11);
        for(const file of projects){
            assert(fs.existsSync(fileURLToPath(file)));
            if(key==='feature')assert(file.endsWith('-feature.blend'));
        }
        if(key==='feature'){
            await page.setViewportSize({width:2304,height:1920});
            await page.evaluate(()=>document.body.classList.add('sheet'));
            await page.locator('.grid').screenshot({path:path.join(root,'Team-Details.png')});
            await page.evaluate(()=>document.body.classList.remove('sheet'));
        }
    }
    await require('./comparison-check.cjs')(page,checks,false);
    if(fs.existsSync(path.join(root,'Studio','Finishes'))){
        await page.locator('.library summary').click();
        const projects=await page.locator('.library a').evaluateAll(items=>items.map(a=>a.href));
        assert.equal(new Set(projects).size,6);
        for(const project of projects)assert(fs.existsSync(fileURLToPath(project)));
    }
    await page.setViewportSize({width:2304,height:1920});
    await page.goto(url+'?sheet=1');
    assert(await ready());
    await page.locator('.grid').screenshot({path:path.join(root,'Grid-2026.png')});
    // A fixed-size comparison for the six independent, same-pigment takes.
    // Use the full PNGs. The layout stays dormant on phones and tablets.
    await page.setViewportSize({width:2928,height:1600});
    await page.evaluate(()=>document.body.prepend(document.querySelector('#coatPrint').content.cloneNode(true)));
    const filmstrip=page.locator('#coatSheet img');
    assert.equal(await filmstrip.count(),6);
    assert(await filmstrip.evaluateAll(async images=>{
        await Promise.all(images.map(im=>im.decode()));
        return new Set(images.map(im=>im.src)).size===6&&
            images.every(im=>im.naturalWidth===2048&&im.naturalHeight===1280);
    }));
    await page.locator('#coatSheet').screenshot({path:path.join(root,'W17-Finishes.png')});
    await page.locator('#coatSheet').evaluate(el=>el.remove());
    const links=await page.locator('a').evaluateAll(items=>items.map(x=>x.href));
    for(const link of links){
        const file = fileURLToPath(new URL(link));
        assert(fs.statSync(file).size>0,file);
    }
    assert.deepEqual(errors,[]);
    console.log('PASS: '+links.length+' local links, 44 full-size photos, 3 details, '+(studies?2:0)+
                ' 4K studies, 5 layouts, original file index, team and feature sheets');
}

(async()=>{
    const browser=await chromium.launch({channel:process.env.ATELIER_BROWSER||'msedge',headless:true,
        args:['--disable-background-networking']});
    try{await verify(browser)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
