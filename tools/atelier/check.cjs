// Test the shipped, disconnected WebGL viewer. Usage: node check.cjs path/to/Grid
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]);
const saved=path.join(root,'Checks');
const manifest=JSON.parse(fs.readFileSync(path.join(__dirname,'../../Paddock/Resources/Atelier.json'),'utf8'));
const source=pathToFileURL(path.join(root,'Paddock-Atelier.html')).href;
fs.mkdirSync(saved,{recursive:true});

// The packed lightbox should remain useful on a machine without WebGL.
// Catch early DOM regressions without depending on GPU compilation timing.
async function stillsOnly(browser){
    const page=await browser.newPage({viewport:{width:1280,height:800},offline:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>{
        const original=HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext=function(type,...args){
            return type==='webgl2'?null:original.call(this,type,...args);
        };
    });
    await page.goto(source+'?team=mercedes&view=5',{timeout:120000});
    await page.waitForSelector('main[data-stills] #startPrint');
    const picture=page.locator('#startPrint img');
    assert.match(await picture.getAttribute('alt'),/W17 · 正面/);
    for(const width of [1280,390,320,812]){
        await page.setViewportSize({width,height:width===812?375:width===1280?800:740});
        await picture.evaluate(im=>im.decode());
        const valid=await page.evaluate(()=>{
            const box=s=>document.querySelector(s).getBoundingClientRect();
            const header=box('header'),image=box('#startPrint'),text=box('.warn span');
            const right=box('#next').right;
            return [getComputedStyle(document.querySelector('main')).backgroundColor==='rgb(9, 9, 9)',
                    right<=innerWidth+1,image.top>=header.bottom-1,text.bottom<=innerHeight+1,
                    document.documentElement.scrollWidth<=innerWidth+1];
        });
        assert(valid.every(Boolean),'Offline image browser '+width+' '+JSON.stringify(valid));
        if(width===1280||width===390)await page.screenshot({path:path.join(saved,'Stills-Offline-'+width+'.png')});
    }
    await page.setViewportSize({width:390,height:844});
    await page.locator('#next').click();
    assert.match(await picture.getAttribute('alt'),/SF-26 · 正面/);
    await page.locator('#startPrint').click();
    await page.locator('#printAngles button').nth(2).click();
    assert.match(await page.locator('#still').getAttribute('alt'),/SF-26 · 座舱/);
    await page.locator('#paintPhotos').click();
    await page.locator('#printAngles button').nth(2).click();
    assert((await page.locator('#still').getAttribute('alt')).includes(manifest[1].mixes[2].name));
    await page.locator('#closePrint').click();
    await page.locator('#teams').selectOption('audi');
    assert.match(await picture.getAttribute('alt'),/R26 · 正面/);
    await page.locator('#prints').click();
    assert.match(await page.locator('#still').getAttribute('alt'),/R26 · 正面/);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('PASS: offline prints, teams, alternate angles and paint sets without WebGL');
}

async function run(b){
    const page=await b.newPage({viewport:{width:720,height:580},offline:true,reducedMotion:'reduce'});
    page.setDefaultNavigationTimeout(120000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,260))});
    page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('External request '+r.url())});
    await page.goto(source);
    async function ready(){
        await page.waitForSelector('canvas[data-ready=true]',{timeout:120000});
        assert.equal(await page.locator('main[aria-busy=true],.warn img').count(),0);
        assert.deepEqual(errors,[]);
    }
    await ready();
    assert.equal(await page.locator('#shoot').isVisible(),false,'Standalone viewer must remain independent');
    assert.equal(await page.locator('#teams option').count(),11);
    assert.equal(await page.locator('#recipe optgroup:first-child option').count(),6);
    assert.equal(await page.locator('#recipe optgroup:last-child option').count(),3);
    assert.equal(new Set(manifest.flatMap(c=>c.swatches)).size,66);
    assert.equal(new Set(manifest.flatMap(c=>c.mixes.map(m=>m.name))).size,33);
    assert.equal(await page.locator('#views button').count(),12);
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
            }else if(action==='lamp'){
                q('#lampSlide').value=value;
                q('#lampSlide').dispatchEvent(new Event('input'));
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
    async function inspect(name,unlit){
        const lamp=page.locator('#lamp'),slider=page.locator('#lampSlide');
        assert.equal(await lamp.getAttribute('aria-pressed'),'false');
        await draw('click','#lamp');
        assert.equal(await slider.isVisible(),true);
        const forward=await draw('lamp',-100),centre=await draw('lamp',0),aft=await draw('lamp',100);
        assert.equal(new Set([forward.hash,centre.hash,aft.hash,unlit.hash]).size,4,'Static inspection lamp '+name);
        assert.equal(await slider.getAttribute('aria-valuetext'),'+1.00 m');
        assert.equal((await draw('click','#lamp')).hash,unlit.hash,'Lamp off did not restore '+name);
        assert.equal(await slider.isVisible(),false);
    }
    async function checkPhoto(car,angle,paints=false){
        const info=await page.evaluate(async()=>{
            const im=document.getElementById('still');
            await im.decode();
            return [document.querySelector('#gallery').open,im.alt,im.naturalWidth,im.naturalHeight,
                document.querySelector('#printAngles [aria-pressed=true]')?.textContent];
        });
        const name=paints?car.mixes[angle].name:['全车','正面','座舱','特写'][angle];
        const w=paints?2560:angle===3?2160:(car.id==='mercedes'?(angle===0?2688:3840):2080);
        assert.deepEqual(info,[true,car.team+'  '+car.code+' · '+name,w,w*5/8,name]);
        if(paints){
            const mix=car.mixes[angle],caption=await page.locator('#printFinish').textContent();
            assert(caption.includes('#'+mix.color.toUpperCase())&&caption.includes(mix.gloss+'%'));
            const bytes=fs.readFileSync(path.join(__dirname,'../../Paddock/Resources/AtelierStills',
                car.code.replaceAll(' ','-')+'-mix'+(angle+1)+'.jpg'));
            assert(await page.locator('#still').evaluate((im,src)=>im.src.endsWith(src),bytes.toString('base64')),
                   'Wrong Cycles file '+car.code+' '+name);
        }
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
        assert.equal(await page.locator('#playMotion').isVisible(),car.id==='mercedes');
        if(!i){
            await require('./motion-check.cjs')(page);
            await checkPhoto(car,0);
        }
        await page.keyboard.press('ArrowRight');
        await checkPhoto(car,1);
        await page.locator('#printAngles button').nth(2).click();
        await checkPhoto(car,2);
        await page.keyboard.press('ArrowRight');
        await checkPhoto(car,3);
        assert((await page.locator('#printFinish').textContent()).includes(car.signature));
        await page.locator('#paintPhotos').click();
        await checkPhoto(car,0,true);
        await page.locator('#magnify').click();
        const zoom=await page.locator('#still').evaluate(el=>el.style.transform);
        await page.keyboard.press('ArrowRight');
        await checkPhoto(car,1,true);
        await page.locator('#printAngles button').nth(2).click();
        await checkPhoto(car,2,true);
        assert(zoom.includes('scale(2.8)'));
        assert.equal(await page.locator('#still').evaluate(el=>el.style.transform),zoom);
        await page.locator('#paintPhotos').click();
        await checkPhoto(car,3);
        assert.equal(await page.locator('#lightTable.enlarged').count(),0);
        await page.keyboard.press('ArrowRight');
        await checkPhoto(car,0);
        await page.keyboard.press('Escape');
        await page.locator('#gallery').waitFor({state:'hidden'});
        await inspect(car.id,await draw('view',11));
        await draw('view',i?0:3);
        const season=await draw('mode',0);
        assert.equal(season.title,'赛季涂装');
        assert.deepEqual(await page.locator('.swatches button').evaluateAll(
            buttons=>buttons.slice(1).map(b=>b.title)),car.swatches.map(hex=>'#'+hex.toUpperCase()));
        const colours=new Set();
        for(const [k,mix] of car.mixes.entries()){
            const selectedMix=await draw('recipe','mix-'+k);
            assert.equal(+selectedMix.gloss,mix.gloss);
            assert.equal(+selectedMix.recipe,mix.recipe);
            assert.equal(selectedMix.hex,'#'+mix.color.toUpperCase());
            assert.equal(selectedMix.title,season.title);
            assert.equal(await page.locator('#pigmentName').textContent(),mix.name);
            if(!i&&!k){
                await draw('gloss',mix.gloss-1);
                assert.equal(await page.locator('#pigmentName').textContent(),'车身色');
                await draw('gloss',mix.gloss);
                assert.equal(await page.locator('#pigmentName').textContent(),mix.name);
            }
            colours.add(selectedMix.hash);
        }
        assert.equal(colours.size,3);
        assert.equal((await draw('click','.swatches button:first-child')).hash,season.hash);
        const special=await draw('mode',1);
        assert.notEqual(special.hash,season.hash,car.id+' identical variants');
        if(!i)await draw('view',0);
        console.log(car.code,selected.visible,'samples, two different liveries');
    }
    assert.equal(new Set(vehicles).size,manifest.length);
    assert.equal((await draw('click','#next')).code,'W17');
    const recipes=[];
    for(let i=0;i<6;i++){
        const res=await draw('recipe',i);
        recipes.push(res.hash);
        await inspect('finish '+i,res);
    }
    assert.equal(new Set(recipes).size,6,'Identical finishes');
    assert.notEqual((await draw('gloss',5)).hash,(await draw('gloss',92)).hash);
    const red=await draw('click','.swatches button:nth-child(4)');
    assert.equal(red.hex,'#CF2033');
    assert.equal((await draw('click','#next')).hex,'#E10B19');
    assert.equal((await draw('click','#previous')).hex,'#CF2033');
    await page.reload();await ready();
    const prefs=await draw('current');
    assert.equal(+prefs.recipe,5);assert.equal(+prefs.gloss,92);assert.equal(prefs.hex,'#CF2033');
    await page.goto(source+'?team=mercedes&view=11&lamp=-0.65');await ready();
    const arch=await draw('current');
    assert.equal(arch.active,'特写');assert.equal(arch.hex,'#C4CBD0');
    assert.equal(await page.locator('#lampValue').textContent(),'-0.65 m');
    assert.equal(await page.locator('#lampSlide').inputValue(),'-65');
    assert.equal(await page.locator('#lampSlide').isVisible(),true);
    await page.goto(source+'?team=mercedes&mix=0&lamp=3.51');await ready();
    assert.equal(await page.locator('#lampSlide').isVisible(),false);
    const visit=await draw('current');
    assert.equal(visit.hex,'#9DB5C6');assert.equal(+visit.gloss,83);assert.equal(+visit.recipe,2);
    assert.equal(visit.title,'赛季涂装');
    await page.locator('#prints').click();
    await checkPhoto(manifest[0],0,true);
    await page.locator('#closePrint').click();
    await page.goto(source);await ready();
    const originalPaint=await draw('current');
    assert.equal(originalPaint.hex,prefs.hex);assert.equal(originalPaint.recipe,prefs.recipe);assert.equal(originalPaint.gloss,prefs.gloss);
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
    for(let i=0;i<12;i++)cameras.push((await draw('view',i)).hash);
    assert.equal(new Set(cameras).size,12);
    const ferrariDetail=await draw('select','ferrari');
    assert.equal(ferrariDetail.active,'特写');
    assert.equal(ferrariDetail.hash,(await draw('view',11)).hash);
    assert.equal((await draw('select','mercedes')).hash,cameras[11]);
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
        await page.emulateMedia({reducedMotion:'no-preference'});
        await draw('click','#lamp');
        await draw('lamp',-350);
        assert.equal(await page.locator('#lampValue').textContent(),'-3.50 m');
        const gaps=await page.evaluate(()=>{
            const box=s=>document.querySelector(s).getBoundingClientRect();
            const slider=box('#lampSlide'),label=box('#lampTray'),menu=box('#views');
            return [label.left,innerWidth-label.right,slider.width-58,menu.width-65,
                    box('#lamp').left-menu.right,box('#spin').width-34,innerWidth-box('#expand').right,
                    menu.top-label.bottom,box('#lampValue').left-slider.right];
        });
        assert(gaps.every(v=>v>=-1),'Lamp layout '+width+' '+JSON.stringify(gaps));
        if(width===390||width===1440)await capture('Inspection-'+width);
        await draw('click','#lamp');
        await page.emulateMedia({reducedMotion:'reduce'});
        await page.locator('#prints').click();
        await checkPhoto(manifest[0],0);
        const bounds=await page.locator('#gallery').evaluate(d=>[d.scrollWidth-d.clientWidth,d.scrollHeight-d.clientHeight]);
        assert.deepEqual(bounds,[0,0],'Lightbox overflow '+width+' '+JSON.stringify(bounds));
        if(width===390)await capture('Stills-'+width);
        await page.locator('#paintPhotos').click();
        assert.deepEqual(await page.locator('#gallery').evaluate(d=>[d.scrollWidth-d.clientWidth,d.scrollHeight-d.clientHeight]),
                         [0,0],'Paint prints overflow at '+width);
        if(width===390||width===1440)await capture('Stills-Paints-'+width);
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
    console.log('PASS: offline, 11 cars, 22 liveries, 6 finishes, 33 team mixes, 66 swatches, 12 views, 17 moving light checks, 44 factory + 33 mix stills, H.264, gestures, persistence, reduced motion, 5 layouts');
}

(async()=>{
    const b=await chromium.launch(require('./render-options.cjs'));
    try{await stillsOnly(b);await run(b)}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
