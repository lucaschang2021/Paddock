// Capture the real WebGL colour buffer before the browser can discard it.
// The process has a fresh, offline context and never edits a user's palette.
const {chromium}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const root=path.resolve(process.argv[2]),target=path.resolve(process.argv[3]);
const cars=JSON.parse(fs.readFileSync(path.join(__dirname,'../../Paddock/Resources/Atelier.json'),'utf8'));

async function capture(browser){
    const page=await browser.newPage({viewport:{width:848,height:530},offline:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('External resource requested')});
    await page.goto(pathToFileURL(path.join(root,'Paddock-Atelier.html')).href+'?view=11',{timeout:120000});
    await page.waitForFunction(()=>document.querySelector('canvas[data-ready=true],.warn[data-failed=true]'),
        null,{timeout:180000});
    if(!await page.locator('canvas[data-ready=true]').count())
        throw Error('Viewer startup failed. '+await page.locator('.warn').textContent());
    const backend=await page.evaluate(()=>{
        const canvas=document.querySelector('canvas'),gl=canvas.getContext('webgl2');
        const ext=gl.getExtension('WEBGL_debug_renderer_info');
        if(!document.body.classList.contains('clean'))document.querySelector('#expand').click();
        if(!document.body.classList.contains('dark'))document.querySelector('#theme').click();
        return {renderer:ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),
                floatBuffers:Boolean(gl.getExtension('EXT_color_buffer_float'))};
    });
    console.log(backend);
    fs.mkdirSync(target,{recursive:true});
    fs.writeFileSync(path.join(target,'Device.json'),JSON.stringify(backend));
    for(const car of cars){
        const stem=car.code.replaceAll(' ','-');
        const photos=await page.evaluate(car=>{
            const q=s=>document.querySelector(s);
            const select=(id,value)=>{
                q(id).value=value;
                q(id).dispatchEvent(new Event('change'));
            };
            const canvas=q('canvas'),gl=canvas.getContext('webgl2');
            function read(){
                if(canvas.width!==848||canvas.height!==530||gl.getError()||gl.isContextLost())
                    throw Error('Unexpected capture surface for '+car.code);
                return canvas.toDataURL('image/png').split(',')[1];
            }
            select('#teams',car.id);
            q('#views').children[11].click();
            if(q('#title').textContent!==car.special||q('#hex').textContent!=='#'+car.base.toUpperCase())
                throw Error('Expected a factory feature for '+car.code);
            const frames=[read()];
            q('#views').children[0].click();
            q('#modes button:first-child').click();
            for(const [k,mix] of car.mixes.entries()){
                select('#recipe','mix-'+k);
                if(q('#pigmentName').textContent!==mix.name||q('#title').textContent!=='赛季涂装')
                    throw Error('Unexpected finish for '+car.code);
                frames.push(read());
            }
            return frames;
        },car);
        assert.equal(new Set(photos).size,4);
        assert.deepEqual(errors,[]);
        for(const [i,data] of photos.entries()){
            const name=stem+'-'+(i?'mix'+i:'feature')+'.png';
            fs.writeFileSync(path.join(target,name),Buffer.from(data,'base64'));
        }
        console.log(stem,'feature + 3 finishes');
    }
    // Same factory paint, gloss and framing as the W17 custom camera
    // example. Changing the topcoat here must not affect the other 44 views.
    const front=await page.evaluate(()=>{
        const q=s=>document.querySelector(s);
        q('#teams').value='mercedes';
        q('#teams').dispatchEvent(new Event('change'));
        q('#modes').children[1].click();
        q('.swatches button').click();
        q('#views').children[5].click();
        q('#finish').value=83;
        q('#finish').dispatchEvent(new Event('input'));
        const canvas=q('canvas');
        if(q('#hex').textContent!=='#C4CBD0'||q('#recipe').value!=='2'||canvas.getContext('webgl2').getError())
            throw Error('Invalid wet floor study');
        return canvas.toDataURL('image/png').split(',')[1];
    });
    fs.writeFileSync(path.join(target,'W17-wet.png'),Buffer.from(front,'base64'));
    assert.deepEqual(errors,[]);
}

(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{await capture(browser)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
