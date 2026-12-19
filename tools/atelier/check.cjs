// Test the shipped, disconnected WebGL viewer. Usage: node check.cjs path/to/Grid
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]);
const saved=path.join(root,'Checks');
const manifest=JSON.parse(fs.readFileSync(path.join(__dirname,'../../Paddock/Resources/Atelier.json'),'utf8'));
const source=pathToFileURL(path.join(root,'Paddock-Atelier.html')).href;
fs.mkdirSync(saved,{recursive:true});

async function run(b){
    const page=await b.newPage({viewport:{width:720,height:580},offline:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,260))});
    page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('External request '+r.url())});
    await page.goto(source);
    async function ready(){
        await page.waitForSelector('canvas[data-ready=true]',{timeout:60000});
        assert.deepEqual(errors,[]);
    }
    await ready();
    assert.equal(await page.locator('#teams option').count(),11);
    assert.equal(await page.locator('#recipe option').count(),6);
    assert.equal(await page.locator('#views button').count(),11);
    assert.equal(await page.locator('#spin').isVisible(),false);
    const capture=async name=>page.screenshot({path:path.join(saved,name+'.png'),timeout:60000});
    // Read pixels in the same task as the draw. Browsers may discard a
    // backbuffer once it is presented. Avoid forcing preserveDrawingBuffer.
    async function draw(action,value){
        const info=await page.evaluate(([action,value])=>{
            const q=s=>document.querySelector(s);
            const c=q('canvas'),gl=c.getContext('webgl2');
            if(action==='select'){
                q('#teams').value=value;
                q('#teams').dispatchEvent(new Event('change'));
            }else if(action==='recipe'){
                q('#recipe').value=value;
                q('#recipe').dispatchEvent(new Event('change'));
            }else if(action==='gloss'){
                q('#finish').value=value;
                q('#finish').dispatchEvent(new Event('input'));
            }else if(action==='click')q(value).click();
            else if(action==='view')q('#views').children[value].click();
            else if(action==='mode')q('#modes').children[value].click();
            else window.onresize();
            const sample=document.createElement('canvas');
            sample.width=256;sample.height=144;
            const ctx=sample.getContext('2d');
            ctx.drawImage(c,0,0,sample.width,sample.height);
            const data=ctx.getImageData(0,0,sample.width,sample.height).data;
            let visible=0,hash=0;
            for(let i=0;i<data.length;i+=4){
                if(data[i+3]<248)continue;
                visible++;
                hash=(Math.imul(hash,16777619)^(data[i]<<16|data[i+1]<<8|data[i+2]))>>>0;
            }
            return {visible,hash,code:q('h1').textContent,title:q('#title').textContent,
                hex:q('#hex').textContent,gloss:q('#finish').value,recipe:q('#recipe').value,
                active:q('#views [aria-pressed=true]')?.textContent,err:gl.getError()};
        },[action,value]);
        assert.equal(info.err,0,'WebGL error');
        assert(info.visible>340,'Empty rendering '+JSON.stringify(info));
        assert.deepEqual(errors,[]);
        return info;
    }
    async function checkPhoto(car,angle){
        const info=await page.evaluate(async()=>{
            const im=document.getElementById('still');
            await im.decode();
            return [document.querySelector('#gallery').open,im.alt,im.naturalWidth,im.naturalHeight,
                document.querySelector('#printAngles [aria-pressed=true]')?.textContent];
        });
        const name=['全车','正面','座舱'][angle];
        const w=car.id==='mercedes'?2688:2080;
        assert.deepEqual(info,[true,car.team+'  '+car.code+' · '+name,w,w*5/8,name]);
    }
    const vehicles=[];
    for (const [i,car] of manifest.entries()){
        const selected=await draw('select',car.id);
        assert.equal(selected.code,car.code);
        assert.equal(selected.title,car.special);
        assert.equal(selected.hex,'#'+car.base.toUpperCase());
        assert.equal(+selected.recipe,car.finish);
        assert.equal(+selected.gloss,car.gloss);
        vehicles.push(selected.hash);
        await page.locator('#prints').click();
        await checkPhoto(car,0);
        await page.keyboard.press('ArrowRight');
        await checkPhoto(car,1);
        await page.locator('#printAngles button').nth(2).click();
        await checkPhoto(car,2);
        await page.keyboard.press('Escape');
        await page.locator('#gallery').waitFor({state:'hidden'});
        if(!i)await draw('view',3);
        const season=await draw('mode',0);
        assert.equal(season.title,'赛季涂装');
        const special=await draw('mode',1);
        assert.notEqual(special.hash,season.hash,car.id+' identical variants');
        if(!i)await draw('view',0);
        console.log(car.code,selected.visible,'samples, two different liveries');
    }
    assert.equal(new Set(vehicles).size,manifest.length);
    assert.equal((await draw('click','#next')).code,'W17');
    const recipes=[];
    for(let i=0;i<6;i++)recipes.push((await draw('recipe',i)).hash);
    assert.equal(new Set(recipes).size,6,'Identical finishes');
    assert.notEqual((await draw('gloss',5)).hash,(await draw('gloss',92)).hash);
    const red=await draw('click','.swatches button:nth-child(4)');
    assert.equal(red.hex,'#CF2033');
    assert.equal((await draw('click','#next')).hex,'#E10B19');
    assert.equal((await draw('click','#previous')).hex,'#CF2033');
    await page.reload();await ready();
    const prefs=await draw('current');
    assert.equal(+prefs.recipe,5);assert.equal(+prefs.gloss,92);assert.equal(prefs.hex,'#CF2033');
    await draw('view',4);
    await page.locator('#prints').click();
    await checkPhoto(manifest[0],2);
    await require('./comparison-check.cjs')(page,saved,true);
    await checkPhoto(manifest[0],2);
    await page.locator('#magnify').click();
    await page.locator('#lightTable.enlarged').waitFor();
    await page.mouse.move(340,250);await page.mouse.down();await page.mouse.move(385,310);await page.mouse.up();
    assert.match(await page.locator('#still').evaluate(el=>el.style.transform),/translate\(45px, 60px\)/);
    await page.locator('#lightTable').dblclick();
    assert.equal(await page.locator('#lightTable.enlarged').count(),0);
    await page.locator('#closePrint').click();
    const original=await draw('current');
    assert.equal(original.active,'座舱');assert.equal(original.hex,prefs.hex);assert.equal(original.recipe,prefs.recipe);
    assert.equal((await draw('click','.swatches button:first-child')).hex,'#C4CBD0');
    const cameras=[];
    for(let i=0;i<11;i++)cameras.push((await draw('view',i)).hash);
    assert.equal(new Set(cameras).size,11);
    await page.locator('#expand').click();
    assert(await page.locator('body.clean').count());
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('body.clean').count(),0);
    await page.locator('#theme').click();
    await page.locator('#reset').click();
    for(const [width,height] of [[1440,900],[1024,768],[768,980],[390,844],[320,710]]){
        await page.setViewportSize({width,height});
        const info=await draw('current');
        assert.equal(info.code,'W17');
        const layout=await page.evaluate(()=>{
            const visible=['#team','#expand','#previous','#next','#recipe','#finish','canvas','#hex','.swatches label','#modes','#prints','#theme'];
            return {overflow:document.documentElement.scrollWidth>innerWidth,
                bad:visible.filter(s=>{
                    const r=document.querySelector(s).getBoundingClientRect();
                    return r.left<-1||r.right>innerWidth+1||r.width<2||r.height<2;
                })};
        });
        assert.deepEqual(layout,{overflow:false,bad:[]},'Layout '+width+' '+JSON.stringify(layout));
        if([1440,390,320].includes(width))await capture('Viewer-'+width);
        await page.locator('#prints').click();
        await checkPhoto(manifest[0],0);
        const bounds=await page.locator('#gallery').evaluate(d=>[d.scrollWidth-d.clientWidth,d.scrollHeight-d.clientHeight]);
        assert.deepEqual(bounds,[0,0],'Lightbox overflow '+width+' '+JSON.stringify(bounds));
        if(width===390)await capture('Stills-'+width);
        await page.locator('#closePrint').click();
    }
    const pane=await page.locator('canvas').boundingBox();
    const x=pane.x+pane.width*.46,y=pane.y+pane.height*.56;
    await page.mouse.move(x,y);await page.mouse.down();
    await page.mouse.move(x+53,y+22,{steps:2});await page.mouse.up();
    await page.mouse.wheel(0,-145);
    assert.equal((await draw('current')).active,undefined);
    await page.mouse.dblclick(x,y);
    assert.equal((await draw('current')).active,'全车');
    await page.emulateMedia({reducedMotion:'no-preference'});
    await page.locator('#spin').click();
    assert.equal(await page.locator('#spin').getAttribute('aria-pressed'),'true');
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.waitForSelector('#spin[aria-pressed=false]',{state:'attached'});
    await page.goto(source+'?team=audi&view=5&photo=front');await ready();
    await checkPhoto(manifest.find(car=>car.id==='audi'),1);
    await page.locator('#closePrint').click();
    assert.equal(await page.locator('h1').innerText(),'R26');
    assert.equal(await page.locator('#views [aria-pressed=true]').textContent(),'正面');
    assert.deepEqual(errors,[]);
    console.log('PASS: offline, 11 cars, 22 liveries, 6 finishes, 11 views, 33 stills, gestures, persistence, reduced motion, 5 layouts');
}

(async()=>{
    const b=await chromium.launch({channel:process.env.ATELIER_BROWSER||'msedge',headless:true,
        args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']});
    try{await run(b)}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
