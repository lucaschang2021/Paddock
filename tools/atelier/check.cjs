// Test the shipped, disconnected WebGL viewer. Usage: node check.cjs path/to/Grid [--track]
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]);
const saved=path.join(root,'Checks');
const track=process.argv.includes('--track');
const manifest=JSON.parse(fs.readFileSync(path.join(__dirname,'../../Paddock/Resources',track?'Track':'','Atelier.json'),'utf8'));
const source=pathToFileURL(path.join(root,track?'Paddock-Track.html':'Paddock-Atelier.html')).href;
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
    await page.goto(source+'?team=mercedes&view=12&coat=metal&lamp=1.30',{timeout:120000});
    await page.waitForSelector('main[data-stills] #startPrint');
    assert.match(await picture.getAttribute('alt'),/W17 · 金属银粉/);
    await page.locator('#startPrint').click();
    await page.locator('#finishDialog').waitFor({state:'visible'});
    assert.equal(await page.locator('#finishA').inputValue(),'2');
    assert.equal(await page.locator('#finishB').inputValue(),'1');
    assert.equal(await page.locator('#coatLeft').evaluate(img=>img.src===document.querySelector('#startPrint img').src),true);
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
    assert.equal(await page.locator('#views button').count(),13);
    assert.equal(await page.locator('#spin').isVisible(),false);
    const capture=async name=>page.screenshot({path:path.join(saved,name+'.png'),timeout:60000});
    // Read pixels in the same task as the draw. Browsers may discard a
    // backbuffer once it is presented. Avoid forcing preserveDrawingBuffer.
    async function draw(action,value){
        if(track&&action==='select'){
            // A plate switch commits only after its local PNG has decoded.
            await page.locator('#teams').selectOption(value);
            await page.waitForFunction(id=>document.querySelector('canvas:not([aria-busy])')?.dataset.plate===id,value);
            action='redraw';
        }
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
    if(track){
        const kits={
            audi:{button:'#sidepod',stock:'#sidepod',view:12,row:9.25},
            aston_martin:{button:'#vents',stock:'#stockVents',view:4,row:4}
        };
        async function checkFit(car,kit){
            const button=page.locator(kit.button),stock=page.locator(kit.stock),canvas=page.locator('canvas');
            async function buffers(){
                return page.evaluate(async()=>{
                    // The last draw at these cameras is the non-shared chassis VAO.
                    const gl=document.querySelector('canvas').getContext('webgl2');
                    const program=gl.getParameter(gl.CURRENT_PROGRAM);
                    const uniform=name=>Array.from(gl.getUniform(program,gl.getUniformLocation(program,name)));
                    const previous=gl.getParameter(gl.ARRAY_BUFFER_BINDING);
                    function read(index){
                        gl.bindBuffer(gl.ARRAY_BUFFER,gl.getVertexAttrib(index,gl.VERTEX_ATTRIB_ARRAY_BUFFER_BINDING));
                        const bytes=new Uint8Array(gl.getBufferParameter(gl.ARRAY_BUFFER,gl.BUFFER_SIZE));
                        gl.getBufferSubData(gl.ARRAY_BUFFER,0,bytes);
                        return bytes;
                    }
                    const vertices=read(0),irradiance=read(2);
                    gl.bindBuffer(gl.ARRAY_BUFFER,previous);
                    const result={settings:uniform('settings'),eye:uniform('eye'),focus:uniform('focus'),geometry:uniform('geometry')};
                    for(const [name,data] of Object.entries({vertices,irradiance})){
                        if(!data.length)throw Error('Missing chassis '+name);
                        result[name]=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)));
                    }
                    return result;
                });
            }
            async function toggle(name){
                await (name==='standard'?stock:button).click();
                await page.waitForFunction(([name,id])=>document.querySelector('canvas').dataset.fit===name&&
                    document.querySelector(id).getAttribute('aria-busy')==='false',[name,kit.button],{timeout:60000});
                assert.equal(await button.getAttribute('aria-pressed'),String(name==='bahrain'));
                if(kit.stock!==kit.button)assert.equal(await stock.getAttribute('aria-pressed'),String(name==='standard'));
                assert.equal(await canvas.getAttribute('data-plate'),car.id);
                return draw('redraw');
            }
            assert.equal(await canvas.getAttribute('data-fit'),'standard');
            const original=await draw('view',kit.view),base=await buffers();
            assert.equal(base.settings[0],car.row);
            if(car.id==='aston_martin'){
                assert.equal(await stock.textContent(),'原版百叶');
                assert.equal(await button.textContent(),'巴林百叶');
                assert.equal(await stock.getAttribute('aria-pressed'),'true');
            }
            // Simulate a local decompression failure once. The original GPU
            // resources must survive, and the next click must retry normally.
            await button.evaluate(el=>{
                const saved=window.DecompressionStream;
                try{
                    window.DecompressionStream=class {constructor(){throw Error('Unavailable test archive')}};
                    el.click();
                }finally{window.DecompressionStream=saved}
            });
            await page.waitForFunction(()=>document.querySelector('#fitStatus').textContent.includes('保留原版'));
            assert.equal(await canvas.getAttribute('data-fit'),'standard');
            assert.deepEqual(await draw('redraw'),original,car.code+' failed fit changed the frame');
            assert.deepEqual(await buffers(),base,car.code+' failed fit changed the resources');
            // Cancel the first valid decode by leaving, then immediately
            // return while the other team's ink and the fitted car are pending.
            await button.evaluate(el=>{
                el.click();
                for(const id of ['next','previous'])document.getElementById(id).click();
            });
            assert.equal(await canvas.getAttribute('data-fit'),'standard');
            const fitted=await toggle('bahrain'),body=await buffers();
            assert.notEqual(fitted.hash,original.hash,car.code+' fit invisible at the same camera');
            assert.notDeepEqual(body.vertices,base.vertices,car.code+' vertices did not change');
            assert.notDeepEqual(body.irradiance,base.irradiance,car.code+' irradiance did not change');
            assert.deepEqual(body.settings,[kit.row,...base.settings.slice(1)]);
            for(const key of ['eye','focus','geometry'])assert.deepEqual(body[key],base[key],key);
            await draw('click','#expand');
            assert.equal(await canvas.getAttribute('data-fit'),'bahrain');
            assert.equal(await button.isVisible(),false);
            assert.equal((await draw('click','#expand')).hash,fitted.hash);
            assert.deepEqual(await toggle('standard'),original,car.code+' original frame was not restored');
            assert.deepEqual(await buffers(),base,car.code+' original resources were not restored');
            assert.deepEqual(await toggle('bahrain'),fitted,'Reinstalling the same car changed its appearance');
        }
        const report=JSON.parse(fs.readFileSync(path.join(root,'Track','Checks','Mobile.json'),'utf8'));
        const desktop=JSON.parse(fs.readFileSync(path.join(root,'Track','Checks','Sweeps.json'),'utf8'));
        assert.equal(desktop.movies.length,11);
        assert.equal(desktop.frameCount,141);assert.equal(desktop.fps,30);
        const panel=path.resolve(__dirname,'../../Paddock/Resources/Track/Stills');
        const views=['hero','front','cockpit','feature','side','angle','survey'];
        const labels=['全车','正面','座舱','特写','侧面','赛道','结构'];
        const photos=new Set(),cars=new Set(),finishes=new Set();
        assert.equal(await page.locator('script[id^=sweep-]').count(),11);
        assert.equal(await page.locator('#modes button').nth(1).textContent(),'赛道涂装');
        for(const car of manifest){
            const code=car.code.replaceAll(' ','-');
            assert.equal((await draw('select',car.id)).code,car.code);
            assert.equal(await page.locator('#sidepod').isVisible(),car.id==='audi');
            for(const id of ['#stockVents','#vents'])
                assert.equal(await page.locator(id).isVisible(),car.id==='aston_martin');
            if(!kits[car.id])assert.equal(await page.locator('canvas').getAttribute('data-fit'),null);
            const race=await draw('mode',1);
            cars.add(race.hash);
            if(kits[car.id])await checkFit(car,kits[car.id]);
            await inspect(car.id,await draw('view',11));
            await draw('view',0);
            await page.locator('#prints').click();
            for(const mix of [false,true]){
                if(mix)await page.locator('#paintPhotos').click();
                const keys=mix?['mix1','mix2','mix3']:views;
                for(const [n,key]of keys.entries()){
                    await page.locator('#printAngles button').nth(n).click();
                    const name=code+'-'+key+'.jpg',meta=report.assets[name];
                    const bytes=fs.readFileSync(path.join(panel,name));
                    const result=await page.locator('#still').evaluate(async(im,ref)=>{
                        await im.decode();
                        return [im.naturalWidth,im.naturalHeight,im.src.endsWith(ref),
                            document.querySelector('#printAngles [aria-pressed=true]')?.textContent];
                    },bytes.toString('base64'));
                    assert.deepEqual(result,[...meta.size,true,mix?car.mixes[n].name:labels[n]],name);
                    if(car.id==='audi')assert((await page.locator('#printFinish').textContent()).includes(
                        key==='angle'||key==='survey'?'巴林侧箱':'原版侧箱'),name);
                    if(car.id==='aston_martin')assert((await page.locator('#printFinish').textContent()).includes(
                        key==='survey'?'巴林弧形百叶':'原版百叶'),name);
                    assert.equal(await page.locator('#albumLink').getAttribute('href'),
                        key==='survey'?'Track/Review.html#'+car.id+'/survey':'Track/Track.html#'+car.id+'/'+key);
                    if(key==='survey'){
                        assert([1080,1279,1281].includes(meta.size[1]),name+' camera proportions');
                        const p=page.locator('#printAngles');
                        assert(await p.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'All seven cameras fit');
                    }
                    photos.add(name);
                }
                if(!mix){
                    const movie=report.assets[code+'-light.mp4'];
                    assert.equal(movie.frames,141);assert.equal(movie.fps,30);
                    // The track viewer links the full local film. Only the iPhone uses the smaller encode.
                    const full=desktop.movies.find(row=>row.name===code);
                    assert.equal(full.video,movie.source,code+' source clip');
                    assert.deepEqual(full.size,[1408,880]);
                    const disk=path.join(root,'Track','Sweeps',code+'.mp4');
                    const actual=require('node:crypto').createHash('sha256').update(fs.readFileSync(disk)).digest('hex');
                    assert.equal(actual,full.video,code+' film checksum');
                    await require('./motion-check.cjs')(page,{
                        code:car.code,size:full.size,local:pathToFileURL(disk).href
                    });
                }
            }
            await page.locator('#closePrint').click();
            await draw('mode',0);
            for(const [k,paint]of car.mixes.entries()){
                const c=await draw('recipe','mix-'+k);
                assert.equal(c.hex,'#'+paint.color.toUpperCase(),code);
                assert.equal(+c.gloss,paint.gloss,code);
                finishes.add(c.hash);
            }
        }
        assert.equal(cars.size,11);assert.equal(finishes.size,33);assert.equal(photos.size,110);
        assert.deepEqual(errors,[]);
        console.log('PASS Track interactive, R26 sidepods, AMR26 vents, 11 cars, 33 colours, 11 lighting rigs, 110 verified pictures, 11 local full-resolution sweeps');
        return;
    }
    const vehicles=[];
    const passes=await page.locator('script[id^=sweep-]').count();
    const filmReport=path.join(root,'Checks','Sweeps.json');
    if(fs.existsSync(filmReport))assert.equal(passes,11);
    const sweeps=passes?JSON.parse(fs.readFileSync(filmReport)).movies:[];
    if(passes)assert.equal(sweeps.length,17);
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
        assert.equal(await page.locator('#playMotion').isVisible(),passes>0||car.id==='mercedes');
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
        if(passes){
            const entry=sweeps.find(row=>row.name===car.code.replaceAll(' ','-'));
            await require('./motion-check.cjs')(page,{code:car.code,size:entry.size});
            await checkPhoto(car,3);
        }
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
    await page.goto(source+'?team=mercedes&view=12&coat=pearl&lamp=0.00');await ready();
    const firstCoat=await draw('current');
    assert.equal(firstCoat.hex,'#7294A7');assert.equal(+firstCoat.recipe,3);assert.equal(+firstCoat.gloss,79);
    assert.equal(firstCoat.active,'侧箱');
    assert.equal(await page.locator('#lampValue').textContent(),'0.00 m');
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
    if(passes)await require('./motion-check.cjs')(page);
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
    for(let i=0;i<13;i++)cameras.push((await draw('view',i)).hash);
    assert.equal(new Set(cameras).size,13);
    await draw('view',11);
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
    console.log('PASS: offline, 11 cars, 22 liveries, 6 finishes, 33 team mixes, 66 swatches, 13 views, 17 moving light checks, 44 factory + 33 mix stills, H.264, gestures, persistence, reduced motion, 5 layouts');
}

(async()=>{
    const b=await chromium.launch(require('./render-options.cjs'));
    try{if(!track)await stillsOnly(b);await run(b)}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
