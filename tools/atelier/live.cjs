// One opt-in, local Cycles process. Only the main viewer can request a
// validated camera and paint. Paths and the command line stay on the host.
'use strict';
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const {series,track,stem,locations,selectedCar,modelVariants}=require('./desktop-series.cjs');
const coatings=['enamel','satin','metal','pearl','flip','chrome'];

// Reject stale or swapped packages before giving paths to the Blender worker.
// If the installation lacks a matching layer, bake it from the selected source.
function installedModel(root,car,job){
    const selected=selectedCar(job);
    if(car?.id!==selected.id||car.code!==selected.code||car.plate!==selected.plate)
        throw Error('Wrong model catalogue');
    const file=path.join(locations(root).models,stem(car)+'.glb');
    const colour=job.colour.toLowerCase();
    const factory=colour===car.base.toLowerCase()&&job.recipe===car.finish&&job.gloss===car.gloss;
    const match=m=>m?.color?.toLowerCase()===colour&&m.recipe===job.recipe&&m.gloss===job.gloss;
    const mix=job.mode===0?car.mixes.findIndex(match):-1;
    if((factory||mix>=0)&&fs.existsSync(file)){
        const variants=modelVariants(file,car);
        if(factory)return {model:file,mix:null};
        if(match(variants[mix+2]?.extras))return {model:file,mix:mix+1};
    }
    if(!track&&job.team==='mercedes'&&colour==='7294a7'&&job.gloss===79){
        const model=path.join(root,'Finishes',coatings[job.recipe]+'.glb');
        if(fs.existsSync(model)){
            modelVariants(model,car);
            return {model,mix:null};
        }
    }
}

function start(options){
    const {ATELIER_CYCLES:python,ATELIER_HDR:hdr}=process.env;
    if(![python,hdr].every(x=>x&&path.isAbsolute(x)&&fs.statSync(x).isFile()))throw Error('Missing engine');
    const folder=fs.mkdtempSync(path.join(os.tmpdir(),'Paddock-'+series+'-view-'));
    const jpg=path.join(folder,'frame.jpg');
    const args=['-u',path.join(__dirname,'live_cycles.py'),jpg,hdr];
    for(const key of ['device','samples','width','threads'])
        if(options[key]!==undefined)args.push('--'+key,String(options[key]));
    const child=spawn(python,args,{shell:false,windowsHide:true,env:{...process.env,ATELIER_SERIES:series},
        stdio:['pipe','pipe','inherit']});
    const lines=createInterface({input:child.stdout,crlfDelay:Infinity});
    const files=new Set([jpg]);
    let waiting=null,timeout,stopped=false,closed=false,occupied=false,custom,finish;
    const done=new Promise(resolve=>{finish=resolve});
    function failure(error){
        if(!waiting)return;
        waiting.reject(error);
        waiting=null;
    }
    function cleanup(){
        if(occupied||!closed)return;
        // Only files created by this preview session, never user captures.
        for(const file of files){
            if(path.dirname(file)===folder&&fs.existsSync(file))fs.unlinkSync(file);
        }
        if(fs.existsSync(folder)&&!fs.readdirSync(folder).length)fs.rmdirSync(folder);
        finish();
    }
    child.once('close',()=>{
        closed=stopped=true;
        clearTimeout(timeout);
        failure(Error('Preview worker exited'));
        cleanup();
    });
    child.on('error',e=>failure(e));
    child.stdin.on('error',e=>failure(e));
    lines.on('line',line=>{
        if(!line.startsWith('ATELIER_VIEW ')||!waiting)return;
        try{
            const info=JSON.parse(line.slice('ATELIER_VIEW '.length));
            if(info.error||!Number.isFinite(info.seconds)||(info.series!==undefined&&info.series!==series)
                ||(info.team!==undefined&&info.team!==waiting.team))throw Error('Render failed');
            const image=fs.readFileSync(jpg);
            if(image[0]!==255||image[1]!==216)throw Error('Missing frame');
            const {reused,device,samples,width,height,seconds,setupSeconds}=info;
            waiting.resolve({series,team:waiting.team,reused,device,samples,width,height,seconds,setupSeconds,
                jpeg:image.toString('base64')});
            waiting=null;
        }catch(error){failure(error)}
    });
    function stop(){
        clearTimeout(timeout);
        if(!stopped){
            stopped=true;
            if(waiting)child.kill();
            else child.stdin.end();
        }
        return done;
    }
    async function render(root,car,job,bake,progress){
        if(stopped||occupied)throw Error('Preview unavailable');
        occupied=true;
        clearTimeout(timeout);
        try{
            let model=installedModel(root,car,job);
            if(!model){
                // Both livery modes are stored in the same freshly baked GLB.
                const key=JSON.stringify([series,job.team,job.colour.toLowerCase(),job.recipe,job.gloss]);
                const target=path.join(folder,stem(car)+'.glb');
                if(custom!==key){
                    custom=null;
                    files.add(target);
                    await progress('正在生成涂装');
                    if(stopped)return null;
                    await bake(folder,job);
                    custom=key;
                }
                model={model:target,mix:null};
            }
            if(stopped)return null;
            await progress('正在追踪光线');
            if(stopped)return null;
            // A worker that reports success without writing a file must
            // never display the previous team's frame.
            if(fs.existsSync(jpg))fs.unlinkSync(jpg);
            return await new Promise((resolve,reject)=>{
                waiting={resolve,reject,team:job.team};
                child.stdin.write(JSON.stringify({job,...model})+'\n');
            });
        }finally{
            occupied=false;
            if(!stopped)timeout=setTimeout(stop,120000).unref();
            cleanup();
        }
    }
    return {render,stop,get stopped(){return stopped}};
}

function previewSession(root,cars,bake,options={}){
    let current;
    return {
        async render(job,progress){
            selectedCar(job);
            const car=cars.find(c=>c.id===job.team);
            if(!car)throw Error('Missing car');
            if(!current||current.stopped)current=start(options);
            const session=current;
            try{return await session.render(root,car,job,bake,progress)}
            catch(err){
                if(session.stopped&&session!==current)return null;
                throw err;
            }
        },
        stop(){
            const last=current;
            current=null;
            return last?.stop();
        }
    };
}
module.exports={installedModel,previewSession};
