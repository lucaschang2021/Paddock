// Validate the local MP4 decoder, registered frames, controls and responsive layouts.
'use strict';
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]);
const shots=path.join(root,'Checks');
const pair=process.argv.includes('--pair');
const single=process.argv.includes('--single')||pair;
fs.mkdirSync(shots,{recursive:true});
async function run(browser){
    const p=await browser.newPage({viewport:{width:1440,height:900},offline:true,reducedMotion:'reduce'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('External URL '+r.url())});
    const url=pathToFileURL(path.join(root,'Inspection.html')).href;
    const click=s=>p.locator(s).click();
    const capture=name=>p.screenshot({path:path.join(shots,'Sweep-'+name+'.png'),fullPage:true});
    await p.goto(url);
    const {teams,coats,positions,fps}=await p.evaluate(()=>JSON.parse(document.querySelector('#data').textContent));
    assert.equal(teams.length,11);assert.equal(coats.length,6);
    assert.deepEqual(positions,Array.from({length:141},(_,i)=>5*i-350));
    const data=single?null:JSON.parse(fs.readFileSync(path.join(shots,'Sweeps.json')));
    const dims=single?(process.argv.includes('--pilot')?[640,400]:[1600,1000]):data.movies[0].size;
    async function wait(n,ids){
        try{
            await p.waitForFunction(([n,count,fps])=>{
                const clips=[...document.querySelectorAll('video:not([hidden])')];
                return clips.length===count&&clips.every(v=>v.readyState>=2&&v.paused&&!v.seeking&&
                    Math.floor(v.currentTime*fps+.00001)===n&&Number(v.dataset.frame)===n);
            },[n,ids.length,fps],{timeout:12000});
        }catch(e){
            console.log(errors,await p.evaluate(()=>[...document.querySelectorAll('video')].map(v=>({
                src:v.src,state:v.readyState,time:v.currentTime,frame:v.dataset.frame,paused:v.paused,error:v.error?.message
            }))));
            throw e;
        }
        const metrics=await p.evaluate(()=>[...document.querySelectorAll('video:not([hidden])')].map(v=>[
            new URL(v.currentSrc).pathname.split('/').pop(),v.videoWidth,v.videoHeight,v.duration
        ]));
        assert.deepEqual(metrics,ids.map(key=>[key+'.mp4',...dims,positions.length/fps]));
        const label=(positions[n]<0?'−':positions[n]>0?'+':'')+Math.abs(positions[n]/100).toFixed(2)+' m';
        assert.equal(await p.locator('#metres').textContent(),label);
        assert.equal(await p.locator('#position').inputValue(),String(n));
        assert.equal(await p.locator('#verify').isVisible(),false);
        assert.deepEqual(await p.locator('#files a').evaluateAll(links=>links.map(a=>a.getAttribute('href'))),
            ids.flatMap(key=>['Sweeps/'+key+'.mp4','Sweeps/'+key+'.blend']));
        assert.deepEqual(errors,[]);
    }
    async function seek(n,ids){
        await p.locator('#position').evaluate((el,n)=>{el.value=n;el.dispatchEvent(new Event('input'))},n);
        await wait(n,ids);
    }
    async function play(ids){
        await seek(45,ids);
        await p.selectOption('#speed','0.5');
        await click('#play');
        await p.waitForFunction(()=>Number(document.querySelector('#position').value)>=53);
        const skew=await p.evaluate(async()=>{
            let largest=0;
            for(let i=0;i<26;i++){
                await new Promise(requestAnimationFrame);
                const a=document.querySelector('#left'),b=document.querySelector('#right');
                if(!b.hidden)largest=Math.max(largest,Math.abs(Number(a.dataset.frame)-Number(b.dataset.frame)));
            }
            return largest;
        });
        await click('#play');
        assert(skew<=2,'Decoder drift '+skew);
        const index=Number(await p.locator('#position').inputValue());
        assert(index>52&&index<140);
        await wait(index,ids);
        await click('#back');await wait(index-1,ids);
        await click('#nextFrame');await wait(index,ids);
        await p.keyboard.press('ArrowRight');await wait(index+1,ids);
        await p.selectOption('#speed','1');
        await seek(132,ids);
        await click('#play');
        await wait(140,ids);
        console.log('Playback and pause',ids,'max presented frame skew',skew);
    }
    async function layout(mode){
        const cases=[[1440,900],[1220,768],[918,724],[820,720],[390,844],[320,710]];
        for(const [width,height] of cases){
            await p.setViewportSize({width,height});
            await p.evaluate(async()=>{
                await Promise.all(Array.from(document.images,image=>image.decode()));
                await document.fonts.ready;
                await new Promise(requestAnimationFrame);
            });
            const valid=await p.evaluate(()=>{
                const box=s=>document.querySelector(s).getBoundingClientRect(),plan=box('#plan');
                const order=box('#play').right<=box('#frameNumber').left+.01&&box('#frameNumber').right<=box('#rateText').left+.01;
                const active=[...document.querySelectorAll('button,select,.meta a,#model,#pigment,#plan,#screen,#scene')];
                const bad=active.filter(el=>{
                    const r=el.getBoundingClientRect();
                    return r.width>0&&!el.closest('#items')&&(r.left<-1||r.right>innerWidth+1);
                }).map(el=>el.id||el.textContent);
                return {over:document.documentElement.scrollWidth>innerWidth,
                        scale:Math.abs(plan.width/plan.height-10/3)<.01,order,bad};
            });
            assert.deepEqual(valid,{over:false,scale:true,order:true,bad:[]},mode+' '+width+' '+JSON.stringify(valid));
            if([1440,390,320].includes(width))await capture(mode+'-'+width);
        }
        await p.setViewportSize({width:1440,height:900});
    }
    await wait(90,['W17']);
    await layout('Grid');
    await play(['W17']);
    if(await p.locator('#expand').isVisible()){
        await click('#expand');
        await p.waitForFunction(()=>Boolean(document.fullscreenElement));
        await p.locator('#progress').evaluate(el=>{el.value=19;el.dispatchEvent(new Event('input'))});
        await wait(19,['W17']);
        await click('#expand');
        await p.waitForFunction(()=>!document.fullscreenElement);
    }
    if(single&&!pair){assert.deepEqual(errors,[]);return}
    if(pair)await seek(140,['W17']);
    else{
        for(const car of teams){
            await p.selectOption('#team',car.name);
            for(const n of [0,70,140])await seek(n,[car.name]);
            assert.equal(await p.locator('#model').innerText(),car.code);
            assert.equal(await p.locator('#openCar').getAttribute('href'),
                'Paddock-Atelier.html?team='+car.id+'&view=11&lamp=3.50');
        }
        await click('#next');await wait(140,['W17']);
        await click('#previous');await wait(140,[teams.at(-1).name]);
    }
    await click('#coatMode');await wait(140,['satin','metal']);
    await seek(68,['satin','metal']);
    for(const [button,kind] of [['#chooseLeft','satin'],['#chooseRight','metal'],['#chooseLeft','satin']]){
        await click(button);
        assert.equal(await p.locator('#openCar').getAttribute('href'),
            'Paddock-Atelier.html?team=mercedes&view=12&coat='+kind+'&lamp=-0.10');
    }
    await layout('Pair');
    const seam=await p.locator('#divider').boundingBox();
    await p.mouse.move(seam.x+seam.width*.5,seam.y+80);
    await p.mouse.down();await p.mouse.move(seam.x+seam.width*.72,seam.y+80,{steps:4});await p.mouse.up();
    assert.equal(await p.locator('#divider').inputValue(),'72');
    await play(['satin','metal']);
    await click('#reverse');await wait(140,['metal','satin']);
    if(pair){assert.deepEqual(errors,[]);return}
    for(const coat of coats){
        await p.selectOption('#first',coat.name);
        const other=await p.locator('#second').inputValue();
        assert.notEqual(coat.name,other);
        await seek(50,[coat.name,other]);await seek(90,[coat.name,other]);
    }
    await click('#chooseRight');await p.locator('#items button').nth(2).click();
    await wait(90,['chrome','metal']);
    await p.goto(url+'?left=flip&right=pearl&frame=47');
    await wait(47,['flip','pearl']);
    await p.goto(url+'?team=audi&frame=70');
    await wait(70,['R26']);
    await capture('R26');
    assert.deepEqual(errors,[]);
    console.log('PASS: 11 cars, 6 finishes, exact frame seeks, moving split, downloads, 6 layout sizes');
}
(async()=>{
    const b=await chromium.launch(require('./render-options.cjs'));
    try{await run(b)}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
