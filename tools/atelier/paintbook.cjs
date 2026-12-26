// Compare fixed Cycles exposures with the same lens in the shipped WebGL UI.
// The optional cache only depends on the live geometry, UI, shaders and lighting.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]);
const source=path.join(__dirname,'../../Paddock/Resources');
const grid=JSON.parse(fs.readFileSync(path.join(source,'Atelier.json'),'utf8'));
const finishes=['高光清漆','丝缎哑光','金属银粉','珍珠釉','双色变色漆','液态铬'];
const url=name=>pathToFileURL(path.join(root,name)).href;

function folder(){
    if(!process.argv[3])return;
    const hash=crypto.createHash('sha256');
    hash.update(JSON.stringify(require('./render-options.cjs')));
    for(const f of ['Atelier.json','Atelier.mesh','Atelier.light','Atelier.ibl','Atelier.shade','Atelier.look','Atelier.field','Atelier.wet','Atelier.coat','Atelier.rays','Insignia.png',
        'AtelierStills/hero-stage.jpg','AtelierStills/front-stage.jpg'])hash.update(fs.readFileSync(path.join(source,f)));
    for(const f of ['paintbook.cjs','build.py','grid.py','lights.py','preview.html','surface.glsl','liveries.glsl',
        'finishes.glsl','microsurface.glsl','secondary.glsl','ray.js','ray.glsl','cone.glsl','floor.glsl','plate.glsl','reflections.glsl','wings.glsl','wet.glsl'])
        hash.update(fs.readFileSync(path.join(__dirname,f)));
    const dir=path.resolve(process.argv[3],hash.digest('hex').slice(0,18));
    fs.mkdirSync(dir,{recursive:true});
    return dir;
}

async function frames(browser){
    const cache=folder(), result=[];
    let page;
    for(const car of grid){
        const file=cache&&path.join(cache,car.id+'.json');
        if(file&&fs.existsSync(file)){
            const prior=JSON.parse(fs.readFileSync(file,'utf8'));
            if(prior.length===3&&prior.every(p=>p.startsWith('data:image/jpeg;base64,'))){
                result.push(prior);continue;
            }
        }
        if(!page){
            page=await browser.newPage({viewport:{width:896,height:560},deviceScaleFactor:2,offline:true,reducedMotion:'reduce'});
            await page.goto(url('Paddock-Atelier.html'),{timeout:120000});
            await page.waitForSelector('canvas[data-ready=true]',{timeout:120000});
        }
        const photos=await page.evaluate(car=>{
            const q=s=>document.querySelector(s),c=q('canvas');
            if(!document.body.classList.contains('clean'))q('#expand').click();
            if(!document.body.classList.contains('dark'))q('#theme').click();
            q('#teams').value=car.id;
            q('#teams').dispatchEvent(new Event('change'));
            q('#modes button:first-child').click();
            const sheet=document.createElement('canvas');
            sheet.width=896;sheet.height=560;
            const ctx=sheet.getContext('2d',{willReadFrequently:true});
            ctx.imageSmoothingQuality='high';
            if(c.width!==1792||c.height!==1120)throw Error('Unexpected render target '+c.width+' × '+c.height);
            return car.mixes.map((m,k)=>{
                q('#recipe').value='mix-'+k;
                q('#recipe').dispatchEvent(new Event('change'));
                if(q('#pigmentName').textContent!==m.name||q('#hex').textContent!=='#'+m.color.toUpperCase()||
                   Number(q('#recipe').value)!==m.recipe||Number(q('#finish').value)!==m.gloss||
                   q('#title').textContent!=='赛季涂装')throw Error('Wrong paint for '+car.id+' '+k+': '+
                       [q('#pigmentName').textContent,q('#hex').textContent,q('#recipe').value,
                        q('#finish').value,q('#title').textContent].join(' '));
                if(c.getContext('webgl2').getError())throw Error('WebGL error');
                ctx.fillStyle='#141417';ctx.fillRect(0,0,sheet.width,sheet.height);
                ctx.drawImage(c,0,0,sheet.width,sheet.height);
                const pixels=ctx.getImageData(0,0,sheet.width,sheet.height).data;
                let highlights=0;
                for(let i=0;i<pixels.length;i+=16)if(pixels[i]+pixels[i+1]+pixels[i+2]>560)highlights++;
                if(highlights<50)throw Error('Blank exposure on '+car.id);
                return sheet.toDataURL('image/jpeg',.953);
            });
        },car);
        assert.equal(new Set(photos).size,3);
        if(file)fs.writeFileSync(file,JSON.stringify(photos));
        result.push(photos);
        console.log(car.code,photos.map(v=>Math.round(v.length/1024)+'K').join(' '));
    }
    if(page)await page.close();
    assert.equal(new Set(result.flat()).size,33);
    return result;
}

async function prints(browser){
    const photos=[];
    const page=await browser.newPage({offline:true});
    try{
        for(const car of grid){
            const row=[];
            for(const k of car.mixes.keys()){
                const name=car.code.replaceAll(' ','-')+'-mix'+(k+1);
                const jpg=fs.readFileSync(path.join(source,'AtelierStills',name+'.jpg'));
                const png=fs.readFileSync(path.join(root,'Paints',name+'.png'));
                assert.equal(png.readUInt32BE(16),2560);
                assert.equal(png.readUInt32BE(20),1600);
                row.push(await page.evaluate(async base64=>{
                    const image=new Image();
                    image.src='data:image/jpeg;base64,'+base64;
                    await image.decode();
                    if(image.naturalWidth!==2560||image.naturalHeight!==1600)throw Error('Mismatched print');
                    const c=document.createElement('canvas');
                    c.width=896;c.height=560;
                    const ctx=c.getContext('2d');
                    ctx.imageSmoothingQuality='high';
                    ctx.drawImage(image,0,0,c.width,c.height);
                    return c.toDataURL('image/jpeg',.953);
                },jpg.toString('base64')));
            }
            photos.push(row);
        }
    }finally{await page.close()}
    assert.equal(new Set(photos.flat()).size,33);
    return photos;
}

function publish(images,plates){
    const csv=['车队,车型,配方,颜色,漆面,光泽百分比,涂装'];
    const sections=grid.map((car,row)=>{
        const options=car.mixes.map((m,k)=>{
            const color='#'+m.color.toUpperCase(),material=finishes[m.recipe];
            csv.push([car.team,car.code,m.name,color,material,m.gloss,'赛季'].join(','));
            const file=car.code.replaceAll(' ','-')+'-mix'+(k+1)+'.png';
            return '<div class="option"><a class="trial" href="Paddock-Atelier.html?team='+car.id+'&amp;mix='+k+'">'+
                '<span class="preview"><img alt="'+car.code+' '+m.name+'" src="'+plates[row][k]+'">'+
                '<img alt="" src="'+images[row][k]+'"></span>'+
                '<span class="caption"><span class="pigment"><i style="--color:'+color+'"></i>'+m.name+'</span>'+
                '<span class="mono">'+color+'</span></span><span class="details">'+material+
                '<span class="mono">'+m.gloss+'%</span></span></a>'+
                '<a class="original" href="Paints/'+file+'" aria-label="查看'+car.code+' '+m.name+'光追原图">光追原图 ↗</a></div>';
        }).join('');
        return '<section id="'+car.id+'"><div class="line"><h2>'+car.code+'<span>'+car.team+
               '</span></h2><span class="mono">'+String(row+1).padStart(2,'0')+' / 11</span></div>'+
               '<div class="row">'+options+'</div></section>';
    });
    const template=fs.readFileSync(path.join(__dirname,'paintbook.html'),'utf8');
    fs.writeFileSync(path.join(root,'Paints.html'),template.replace('__CONTENT__',sections.join('\n')));
    fs.mkdirSync(path.join(root,'Checks'),{recursive:true});
    fs.writeFileSync(path.join(root,'Checks','Paints.csv'),'\ufeff'+csv.join('\r\n')+'\r\n');
}

async function layout(browser){
    const page=await browser.newPage({viewport:{width:1920,height:1200},offline:true,reducedMotion:'reduce'});
    await page.goto(url('Paints.html'));
    const links=await page.locator('main a.trial').evaluateAll(items=>items.map(a=>a.href));
    const originals=await page.locator('main a.original').evaluateAll(items=>items.map(a=>a.href));
    assert.equal(originals.length,33);
    assert.equal(links.length,33);
    for(const [i,href] of links.entries()){
        const params=new URL(href).searchParams;
        assert.equal(params.get('team'),grid[Math.floor(i/3)].id);
        assert.equal(Number(params.get('mix')),i%3);
        const code=grid[Math.floor(i/3)].code.replaceAll(' ','-');
        assert.equal(originals[i],url('Paints/'+code+'-mix'+(i%3+1)+'.png'));
    }
    assert(await page.evaluate(async()=>{
        const images=Array.from(document.images);
        await Promise.all(images.map(img=>img.decode()));
        return images.length===66&&images.every(img=>img.naturalWidth===896&&img.naturalHeight===560);
    }));
    for(const width of [320,390,768,1180,1920]){
        await page.setViewportSize({width,height:1100});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
            Array.from(document.querySelectorAll('a')).every(a=>a.getBoundingClientRect().right<=innerWidth+.5)),
            'Horizontal overflow at '+width);
        for(const mode of ['live','cycles']){
            await page.locator('#'+mode).click();
            const shown=await page.locator('.preview').first().evaluate(el=>Array.from(el.children,
                im=>getComputedStyle(im).opacity));
            assert.deepEqual(shown,mode==='cycles'?['1','0']:['0','1']);
            assert(await page.evaluate(()=>Array.from(document.querySelectorAll('.option')).every(card=>{
                const a=card.querySelector('.details').getBoundingClientRect();
                const b=card.querySelector('.original').getBoundingClientRect();
                return a.right<=b.left+1||a.bottom<=b.top+1;
            })),'Overlapping labels at '+width);
        }
        if(width===390)await page.screenshot({path:path.join(root,'Checks','Index-Paints-390.png')});
    }
    await page.evaluate(()=>document.body.classList.add('sheet'));
    await page.screenshot({path:path.join(root,'Team-Paints.png'),fullPage:true,timeout:120000});
    console.log('PASS 33 distinct Cycles prints, 33 live previews, 5 layouts, links, poster and CSV');
}

(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        publish(await frames(browser),await prints(browser));
        await layout(browser);
    }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
