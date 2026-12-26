// Local camera station. No HTTP listener, file URL parameters or shell input.
// The isolated viewer supplies bounded numbers, a known team and an RGB value.
'use strict';
const fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const {spawn}=require('node:child_process');
const {previewSession}=require('./live.cjs');
const {series,track,grid,stem:carStem,locations,selectedCar,modelVariants}=require('./desktop-series.cjs');
const sizes=new Map([[1280,24],[2560,80],[3840,128]]);

function validate(raw){
    const car=selectedCar(raw);
    const {team,colour,gloss,recipe,mode,view,yaw,pitch,centre,span,aspect,edge}=raw;
    const between=(v,min,max)=>Number.isFinite(v)&&v>=min&&v<=max;
    const index=(v,n)=>Number.isInteger(v)&&between(v,0,n);
    if(typeof colour!=='string'||!/^[0-9a-fA-F]{6}$/.test(colour)
        ||(track&&mode===1&&colour.toLowerCase()!==car.base.toLowerCase())
        ||!index(gloss,100)||!index(recipe,5)||!index(mode,1)||!index(view,12)||!sizes.has(edge)
        ||![yaw,pitch].every(n=>between(n,-1e6,1e6))||!Array.isArray(centre)||centre.length!==3
        ||![...centre].every(n=>between(n,-4,4))||!between(span,.1,160)||!between(aspect,.12,12))
        throw Error('Invalid paint or framing');
    const job={team,colour,gloss,recipe,mode,view,yaw,pitch,centre:[...centre],span,aspect,edge};
    if(track||raw.series!==undefined)job.series=series;
    if(Object.hasOwn(raw,'lamp')){
        if(!between(raw.lamp,-3.5,3.5))throw Error('Inspection arch outside the rail');
        job.lamp=raw.lamp;
    }
    return job;
}

function processFile(executable,args){
    return new Promise((resolve,reject)=>{
        const child=spawn(executable,args,{shell:false,windowsHide:true,env:{...process.env,ATELIER_SERIES:series},
            stdio:['ignore','inherit','inherit']});
        child.on('error',reject);
        child.on('exit',code=>code===0?resolve():reject(Error(path.basename(executable)+' exited '+code)));
    });
}

async function bakePaint(folder,job){
    const python=process.env.ATELIER_GEOMETRY;
    if(!python||!path.isAbsolute(python)||!fs.statSync(python).isFile())throw Error('Missing model engine');
    const high=job.edge===3840;
    await processFile(python,['-u',path.join(__dirname,'glb.py'),folder,'--team',job.team,'--colour',job.colour,
        '--finish',String(job.recipe),'--gloss',String(job.gloss),'--size',high?'6144':'4096']);
    const car=selectedCar(job);
    modelVariants(path.join(folder,carStem(car)+'.glb'),car);
}

async function shoot(root,raw,progress){
    const job=validate(raw);
    const stem=carStem(selectedCar(job));
    const {ATELIER_GEOMETRY:python,ATELIER_CYCLES:cycles,ATELIER_HDR:hdr}=process.env;
    if(![python,cycles,hdr].every(f=>f&&path.isAbsolute(f)&&fs.statSync(f).isFile()))
        throw Error('Set ATELIER_GEOMETRY, ATELIER_CYCLES and ATELIER_HDR');
    const output=locations(root).renders;
    fs.mkdirSync(output,{recursive:true});
    const folder=fs.mkdtempSync(path.join(output,stem+'-'+job.colour.toUpperCase()+'-'));
    const file=path.join(folder,'camera.json');
    fs.writeFileSync(file,JSON.stringify(job,null,2)+'\n');
    const model=path.join(folder,stem+'.glb');
    const high=job.edge===3840;
    await progress(high?'正在生成 6K 涂装和材质贴图…':'正在生成 4K 涂装和材质贴图…');
    await bakePaint(folder,job);
    const samples=sizes.get(job.edge);
    await progress('正在计算间接光、反射和阴影，最多 '+samples+' 次采样…');
    await processFile(cycles,['-u',path.join(__dirname,'photography.py'),model,folder,'--save','--microfinish','--frame',file,
        '--width',String(job.edge),'--samples',String(samples),'--hdri',hdr,...(job.mode?[]:['--season'])]);
    const png=fs.readFileSync(path.join(folder,stem+'-custom.png')).toString('base64');
    return {series,team:job.team,directory:path.basename(folder),png};
}

function readPaints(file){
    const paints={};
    if(!fs.existsSync(file))return paints;
    try{
        const data=JSON.parse(fs.readFileSync(file,'utf8'));
        if(data?.series!==undefined&&data.series!==series)return paints;
        for(const car of grid){
            const entry=paintEntry(car,data?.[car.id]);
            if(entry)paints[car.id]=entry;
        }
    }catch(e){console.warn('Could not load the saved colours:',e.message)}
    return paints;
}

function paintEntry(car,entry){
    if(!car||!entry)return;
    const {mode,col,recipe,finish}=entry;
    if((mode===0||mode===1)&&typeof col==='string'&&/^[0-9a-fA-F]{6}$/.test(col)
        &&Number.isInteger(recipe)&&recipe>=0&&recipe<6&&Number.isFinite(finish)&&finish>=0&&finish<=1)
        return {mode:track&&col.toLowerCase()!==car.base.toLowerCase()?0:mode,col,recipe,finish};
}

async function openStudio(browser,root,options={},paintFile,previewOptions={}){
    const source=pathToFileURL(locations(root).viewer).href;
    const page=await browser.newPage({offline:true,viewport:null,...options});
    page.on('popup',popup=>popup.close());
    await page.route('**/*',route=>route.request().url()===source?route.continue():route.abort());
    // Only the dedicated app keeps a palette file. Other browser profile
    // data stays in the temporary, disconnected context.
    if(paintFile){
        const paints=readPaints(paintFile);
        await page.exposeBinding('atelierPalettes',({frame},team,raw)=>{
            if(frame!==page.mainFrame()||frame.url()!==source)throw Error('Wrong window');
            if(team===undefined)return paints;
            const value=paintEntry(grid.find(c=>c.id===team),raw);
            if(!value)throw Error('Invalid paint');
            if(JSON.stringify(paints[team])===JSON.stringify(value))return;
            paints[team]=value;
            fs.mkdirSync(path.dirname(paintFile),{recursive:true});
            fs.writeFileSync(paintFile,JSON.stringify(track?{series,...paints}:paints,null,2)+'\n');
        });
    }
    let working=false;
    const windowRenderer=previewSession(root,grid,bakePaint,previewOptions);
    const own=frame=>frame===page.mainFrame()&&frame.url()===source;
    page.once('close',()=>windowRenderer.stop());
    await page.exposeBinding('atelierWindow',async({frame},raw)=>{
        if(!own(frame))throw Error('Wrong window');
        if(raw===null){await windowRenderer.stop();return null}
        if(working)throw Error('Camera busy');
        const job=validate({...raw,edge:1280});
        const progress=message=>page.evaluate(detail=>window.dispatchEvent(
            new CustomEvent('atelierWindowStage',{detail})),message).catch(()=>{});
        try{return await windowRenderer.render(job,progress)}
        catch(e){console.error(e);throw Error('Preview failed')}
    });
    await page.exposeBinding('atelierCapture',async({frame},job)=>{
        if(working||!own(frame))throw Error('Camera unavailable');
        working=true;
        const progress=message=>page.evaluate(detail=>window.dispatchEvent(
            new CustomEvent('atelierProgress',{detail})),message).catch(()=>{});
        try{await windowRenderer.stop();return await shoot(root,job,progress)}
        catch(e){console.error(e);throw Error('Render failed')}
        finally{working=false}
    });
    await page.goto(source,{timeout:120000});
    await page.waitForSelector('canvas[data-ready=true]',{timeout:120000});
    return page;
}

module.exports={openStudio,validate,shoot,readPaints};
if(require.main===module){
    const {chromium}=require('playwright-core');
    (async()=>{
        const root=path.resolve(process.argv[2]||'.');
        const browser=await chromium.launch({channel:process.env.ATELIER_BROWSER||'msedge',headless:false,
            chromiumSandbox:true,args:['--disable-background-networking','--start-maximized']});
        try{
            const page=await openStudio(browser,root,{},locations(root).paints);
            if(!page.isClosed())await page.waitForEvent('close',{timeout:0});
        }finally{await browser.close()}
    })().catch(e=>{console.error(e);process.exitCode=1});
}
