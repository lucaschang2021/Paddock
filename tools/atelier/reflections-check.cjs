// Compare the two supported rendering paths at identical camera positions.
// The fallback browser advertises no renderable half-float colour targets.
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]),width=640,height=400;
const source=pathToFileURL(path.join(root,'Paddock-Atelier.html')).href;
const poses={front:5,cockpit:4,wing:3,exploded:10};
const frames=9;

async function capture(browser,enabled){
    const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:1,offline:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,300))});
    await page.addInitScript(()=>{
        const proto=WebGL2RenderingContext.prototype,use=proto.useProgram;
        const paths=new WeakMap();
        window.pathPasses=0;
        proto.useProgram=function(program){
            use.call(this,program);
            if(!program)return;
            if(!paths.has(program))paths.set(program,this.getFragDataLocation(program,'keyOutput')===1);
            if(paths.get(program))window.pathPasses++;
        };
    });
    if(!enabled)await page.addInitScript(()=>{
        const proto=WebGL2RenderingContext.prototype,original=proto.getExtension;
        proto.getExtension=function(key){
            return key==='EXT_color_buffer_float'?null:original.call(this,key);
        };
    });
    await page.goto(source+'?team=mercedes&view=5',{timeout:120000});
    await page.waitForSelector('canvas[data-ready=true]',{timeout:120000});
    const active=await page.evaluate(()=>{
        document.querySelector('#expand').click();
        const c=document.querySelector('canvas'),gl=c.getContext('webgl2');
        // Read immediately after a draw, before the browser discards the backbuffer.
        window.readView=()=>{
            const pixels=new Uint8Array(c.width*c.height*4);
            gl.readPixels(0,0,c.width,c.height,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
            if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL error after draw');
            const parts=[];
            for(let i=0;i<pixels.length;i+=16384)
                parts.push(String.fromCharCode(...pixels.subarray(i,i+16384)));
            return btoa(parts.join(''));
        };
        c.addEventListener('pointermove',e=>{if(e.buttons===1)window.motionFrame=window.readView()});
        return !!gl.getExtension('EXT_color_buffer_float');
    });
    assert.equal(active,enabled);
    const pose=async view=>Buffer.from(await page.evaluate(i=>{
        document.querySelector('#views').children[i].click();
        return window.readView();
    },view),'base64');
    const images={};
    for(const [key,view] of Object.entries(poses)){
        images[key]=await pose(view);
        assert.equal(images[key].length,width*height*4);
    }
    await pose(5);
    const cache=await page.evaluate(()=>{
        const c=document.querySelector('canvas'),gl=c.getContext('webgl2');
        const initial=window.pathPasses,lamp=document.querySelector('#lamp'),rail=document.querySelector('#lampSlide');
        const saved=rail.value;
        lamp.click();
        for(const x of [-185,100,205,saved]){
            rail.value=x;
            rail.dispatchEvent(new Event('input'));
        }
        lamp.click();
        if(gl.getError())throw Error('Invalid ray cache');
        return [initial,window.pathPasses];
    });
    assert.equal(cache[0]>0,enabled);
    assert.equal(cache[0],cache[1],'Light changes retraced the same geometry');
    await page.mouse.move(260,200);
    await page.mouse.down();
    for(let i=1;i<=frames;i++){
        await page.mouse.move(260+i,200);
        const frame=await page.evaluate(()=>window.motionFrame);
        images[i]=Buffer.from(frame,'base64');
        assert.equal(images[i].length,width*height*4);
        if(i>1)assert(!images[i].equals(images[i-1]),'Rotation did not change the render');
    }
    assert.equal(await page.evaluate(()=>window.pathPasses),cache[1],'Traced while dragging');
    await page.mouse.up();
    if(enabled)await page.waitForFunction(n=>window.pathPasses>n,cache[1],{timeout:30000});
    assert((await pose(5)).equals(images.front),'Restoring a preset retained a previous reflection');
    assert.deepEqual(errors,[]);
    await page.close();
    return images;
}

async function check(browser){
    const full=await capture(browser,true),fallback=await capture(browser,false);
    const delta={};
    for(const key of Object.keys(full)){
        const a=full[key],b=fallback[key],signal=new Int16Array(width*height);
        for(let i=0;i<signal.length;i++){
            const k=i*4;
            assert.equal(a[k+3],b[k+3],'Reflection changed the silhouette');
            signal[i]=Math.round((a[k]-b[k]+2*(a[k+1]-b[k+1])+a[k+2]-b[k+2])*.25);
        }
        delta[key]=signal;
    }
    const report={width,height,changedPixels:{},orbitFrames:frames,isolatedSpikes:[],rayCache:{lightChanges:4,dragFrames:frames,retracedAfterDrag:true}};
    for(const [key,signal] of Object.entries(delta)){
        const changed=signal.reduce((count,value)=>count+(Math.abs(value)>6),0);
        if(key==='exploded')assert.equal(changed,0);
        else assert(changed>200,'Missing local reflection in '+key);
        report.changedPixels[key]=changed;
    }
    // Count abrupt sign reversals of the *additional* light, not the movement
    // of the underlying markings. Sharp moving edges can still trigger this.
    for(let i=2;i<frames;i++){
        const a=delta[i-1],b=delta[i],c=delta[i+1];
        let spikes=0;
        for(let j=0;j<b.length;j++)
            if(Math.abs(a[j]-c[j])<=5&&Math.abs(b[j]-a[j])>45)spikes++;
        report.isolatedSpikes.push(spikes);
        assert(spikes<width*height*.002,'Unstable local reflections');
    }
    const checks=path.join(root,'Checks');
    fs.mkdirSync(checks,{recursive:true});
    fs.writeFileSync(path.join(checks,'Reflections.json'),JSON.stringify(report,null,2)+'\n');
    console.log('PASS:',report);
}

(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{await check(browser)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
