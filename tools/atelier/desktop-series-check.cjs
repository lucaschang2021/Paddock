// Node-only protocol check. With a Grid argument, inspect its installed assets.
// Without one, exercise both filename and variant logic with temporary headers.
// No browser, Blender process, network access or rendering is required.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const {series,track,grid,stem,locations,modelVariants}=require('./desktop-series.cjs');
const {openStudio,validate,readPaints}=require('./desktop.cjs');
const {installedModel}=require('./live.cjs');
const other=track?'studio':'track';

function header(car,collection){
    const extras=collection==='track'?{atelierSeries:'track',code:car.code}:undefined;
    const variants=[{name:car.special},{name:'Season'},...car.mixes.map(m=>({name:m.name,extras:m}))];
    const payload=Buffer.from(JSON.stringify({asset:{version:'2.0',extras},scene:0,scenes:[{name:car.team+' '+car.code}],
        extensions:{KHR_materials_variants:{variants}}}));
    const length=Math.ceil(payload.length/4)*4;
    const buffer=Buffer.alloc(length+28,32);
    buffer.write('glTF');buffer.writeUInt32LE(2,4);buffer.writeUInt32LE(buffer.length,8);
    buffer.writeUInt32LE(length,12);buffer.write('JSON',16);payload.copy(buffer,20);
    buffer.writeUInt32LE(0,length+20);buffer.write('BIN\0',length+24);
    return buffer;
}

function camera(car){
    return {series,team:car.id,mode:1,colour:car.base,gloss:car.gloss,recipe:car.finish,
        view:5,yaw:-Math.PI/2,pitch:-.00285,centre:[-1.62,.468,0],span:2.24,aspect:1.6,edge:1280};
}

function checkCar(root,car){
    const job=camera(car),file=path.join(locations(root).models,stem(car)+'.glb');
    assert.deepEqual(validate({...job,model:'ignored'}),job);
    const legacy={...job};delete legacy.series;
    assert.deepEqual(validate(legacy),track?job:legacy);
    assert.throws(()=>validate({...job,series:other}));
    assert.throws(()=>validate({...job,team:'../wrong'}));
    assert.throws(()=>validate({...job,centre:new Array(3)}));
    assert.deepEqual(installedModel(root,car,job),{model:file,mix:null});
    assert.deepEqual(installedModel(root,car,{...job,mode:0}),{model:file,mix:null});
    for(const [i,mix] of car.mixes.entries()){
        const paint=validate({...job,mode:0,colour:mix.color,gloss:mix.gloss,recipe:mix.recipe});
        assert.deepEqual(installedModel(root,car,paint),{model:file,mix:i+1});
    }
    const custom={...job,colour:'123abc',gloss:52,recipe:4};
    if(track)assert.throws(()=>validate(custom));
    assert.equal(installedModel(root,car,validate({...custom,mode:0})),undefined);
    if(track&&car.id==='mercedes'){
        assert.equal(installedModel(root,car,{...job,mode:0,colour:'7294a7',recipe:3,gloss:79}),undefined);
    }
}

async function testBindings(root,paintFile){
    // Register the real host callbacks against a minimal page interface.
    // Only palette calls and rejected foreign-window requests are exercised.
    const handlers={},source=pathToFileURL(locations(root).viewer).href;
    const frame={url:()=>source},foreign={frame:{url:()=>source}};
    let route,popup;
    const page={
        on(event,fn){if(event==='popup')popup=fn},
        once(){},mainFrame:()=>frame,route:(_,fn)=>{route=fn},
        exposeBinding:(name,fn)=>{handlers[name]=fn},goto:url=>assert.equal(url,source),
        waitForSelector:selector=>assert.equal(selector,'canvas[data-ready=true]')
    };
    await openStudio({newPage:opts=>{assert(opts.offline);return page}},root,{},paintFile);
    const allows=(url,type='document',origin=frame)=>route({
        request:()=>({url:()=>url,resourceType:()=>type,frame:()=>origin}),continue:()=>true,abort:()=>false});
    const opens=url=>{
        let closed=false;
        popup({url:()=>url,close:async()=>{closed=true}});
        return !closed;
    };
    const book=path.join(root,'Forebody','Checks','Mobile.json');
    const album=path.join(root,'Forebody','Photos.html'),href=pathToFileURL(album).href;
    assert(!opens(href+'?foreign'));assert(!opens('https://example.invalid'));
    assert(!allows(href));assert(!allows(href,'media'));
    if(track&&fs.existsSync(book)&&fs.existsSync(album)){
        const index=JSON.parse(fs.readFileSync(album,'utf8').match(/^const index=(.+);$/m)[1]);
        if(index.lights){
            assert(opens(href+'#W17/hero'));
            for(const car of grid){
                const clip=new URL(index.folder+stem(car)+'-light.mp4',href).href;
                assert(allows(clip,'media'));
                assert(!allows(clip));assert(!allows(clip,'script'));
                assert(!allows(clip,'media',foreign.frame));assert(!allows(clip+'?more','media'));
            }
        }
    }else assert(!opens(href));
    assert(allows(source));assert(!allows(source+'?series='+other));assert(!allows('https://example.invalid'));
    assert.throws(()=>handlers.atelierPalettes(foreign));
    await assert.rejects(handlers.atelierWindow(foreign,null));
    await assert.rejects(handlers.atelierCapture(foreign,camera(grid[0])));
    await assert.rejects(handlers.atelierWindow({frame},{...camera(grid[0]),series:other}));
    for(const car of grid){
        handlers.atelierPalettes({frame},car.id,{mode:1,col:car.base,recipe:car.finish,finish:car.gloss/100});
    }
    const custom={mode:0,col:'a7153b',recipe:4,finish:.62};
    handlers.atelierPalettes({frame},grid[0].id,custom);
    const paints=readPaints(paintFile);
    assert.deepEqual(handlers.atelierPalettes({frame}),paints);
    assert.equal(Object.keys(paints).length,11);
    assert.deepEqual(paints[grid[0].id],custom);
    fs.writeFileSync(paintFile,JSON.stringify({series:other,...paints}));
    assert.deepEqual(readPaints(paintFile),{});
}

async function check(){
    const temp=fs.mkdtempSync(path.join(os.tmpdir(),'Paddock collection '));
    const installed=!!process.argv[2],root=installed?path.resolve(process.argv[2]):temp;
    const {viewer,models,renders,paints,checks}=locations(root);
    const local=track?path.join(root,'Track'):root;
    const scratch=path.join(temp,'palette.json'),wrong=path.join(temp,'wrong.glb');
    const files=[scratch,wrong];
    try{
        assert.equal(viewer,path.join(root,track?'Paddock-Track.html':'Paddock-Atelier.html'));
        assert.equal(models,path.join(local,'GLB'));assert.equal(renders,path.join(local,'Renders'));
        assert.equal(paints,path.join(renders,'paint.json'));assert.equal(checks,path.join(local,'Checks'));
        if(installed){
            const source=fs.openSync(viewer,'r');
            try{
                const head=Buffer.alloc(1024);
                fs.readSync(source,head);
                assert(head.toString('utf8').includes(track?'2026 赛道版':'2026 车模馆'),'Wrong HTML collection');
            }finally{fs.closeSync(source)}
        }else fs.mkdirSync(models,{recursive:true});
        fs.writeFileSync(wrong,header(grid[0],other));
        assert.throws(()=>modelVariants(wrong,grid[0]));
        for(const car of grid){
            if(!installed){
                const file=path.join(models,stem(car)+'.glb');
                files.push(file);
                fs.writeFileSync(file,header(car,series));
            }
            checkCar(root,car);
        }
        await testBindings(root,scratch);
        console.log('PASS',series,installed?'installed models':'metadata fixtures',
            '• 11 cars • 33 mixes • custom paint • isolated routes and palettes');
    }finally{
        for(const file of files)if(fs.existsSync(file))fs.unlinkSync(file);
        if(!installed){
            if(fs.existsSync(models))fs.rmdirSync(models);
            if(track&&fs.existsSync(local))fs.rmdirSync(local);
        }
        fs.rmdirSync(temp);
    }
}
check().catch(error=>{console.error(error);process.exitCode=1});
