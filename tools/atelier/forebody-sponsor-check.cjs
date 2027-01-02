// Audit the real mobile sidepod and cowling triangles, with the production
// race-paint function. Render the two banks independently with depth testing.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { chromium } = require('playwright-core');
const assets = path.resolve(__dirname, '../../Paddock/Resources/Track');
const read = name => fs.readFileSync(path.resolve(__dirname, name), 'utf8').replaceAll('\r', '');
const track = read('track.glsl').replaceAll(',TEX_ARG', '').replaceAll(',TEX_PASS', '');
const base = read('surface.glsl').split('float card(')[0];
const mesh = fs.readFileSync(path.join(assets, 'Atelier.mesh'));
const cars = JSON.parse(fs.readFileSync(path.join(assets, 'Atelier.json'), 'utf8'));

const spread=process.argv.includes('--profile');
const saddle=process.argv.includes('--saddle');
assert(!(spread && saddle));
const selected=process.argv.find(arg=>arg.startsWith('--car='))?.slice(6);
const profileKinds=new Set([1,2,3,9,10,11,13,15,17,19]);
function panels(team) {
    const entry = (team+2)*16;
    const [start, count, length, step] = [0,4,8,12].map(x => mesh.readUInt32LE(entry+x));
    assert(step === 2 || step === 4);
    const face = start + count*16;
    const index = [], vertices = [], ids = new Map();
    for (let i=0; i<length; i+=3) {
        const abc = [i,i+1,i+2].map(k => start+16*mesh.readUIntLE(face+k*step, step));
        const kind = mesh.readInt16LE(abc[0]+12)%32;
        if (saddle ? kind!==3 && kind!==11 :
            spread ? !profileKinds.has(kind) : kind!==2 && kind!==3 && kind!==13) continue;
        for (const at of abc) {
            assert.equal(mesh.readInt16LE(at+12)%32, kind);
            if (!ids.has(at)) {
                ids.set(at, ids.size);
                for (let k=0; k<6; k++) vertices.push(mesh.readInt16LE(at+k*2));
                vertices.push(kind, 0); // Use the 16-byte mobile vertex stride.
            }
            index.push(ids.get(at));
        }
    }
    assert(ids.size>7500 && index.length%3===0);
    const encode = a => Buffer.from(a.buffer).toString('base64');
    return {v:encode(new Int16Array(vertices)), i:encode(new Uint32Array(index))};
}

function setup({source,spread,saddle}) {
    const canvas = document.createElement('canvas');
    const W=canvas.width=saddle?1920:spread?2480:1280, H=canvas.height=saddle?640:spread?600:560;
    const gl = canvas.getContext('webgl2',{preserveDrawingBuffer:true,antialias:true,alpha:false});
    if (!gl) throw Error('WebGL2 required');
    function check(label) {
        const error=gl.getError();
        if (error!==gl.NO_ERROR || gl.isContextLost())
            throw Error(label+' WebGL error 0x'+error.toString(16));
    }
    const pg = gl.createProgram();
    function add(type, body) {
        const shader=gl.createShader(type);
        gl.shaderSource(shader,'#version 300 es\nprecision highp float;\nprecision highp int;\n'+body);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
        gl.attachShader(pg, shader);
    }
    add(gl.VERTEX_SHADER, `
        layout(location=0) in vec3 xyz;
        layout(location=1) in vec3 normal;
        layout(location=2) in float material;
        uniform vec3 view;
        out vec3 p; out vec3 n; flat out float kind;
        void main(){
            p=xyz/8000.; n=normal/32767.; kind=material;
            float depth=p.z*view.x;
            float y=view.y*(p.y-.598)-view.z*(depth-.354);
            gl_Position=vec4(view.x*(p.x-.527)/1.122,y/.491,-.60*(depth*view.y+p.y*view.z),1.);
            if(${spread})gl_Position=vec4(view.x*(p.x+.215)/2.79,y/.675,-.6*depth,1.);
            if(${saddle}) {
                // Exact vehicle metres. Keep the outboard skin in front
                // of the return, even at the vertical inspection angle.
                y=view.y*(p.y-.838)-view.z*(depth-.178);
                gl_Position=vec4(view.x*(p.x-.060)/.750,y/.250,-.60*(depth*view.y+p.y*view.z),1.);
            }
        }`);
    add(gl.FRAGMENT_SHADER, `
        in vec3 p; in vec3 n; flat in float kind; out vec4 color;
        uniform float team;
        uniform bool identify;
        uniform vec3 primary, secondary, accent;
        uniform highp sampler2D atlas;
        #define READ(uv) texture(atlas,(uv)/2048.)
        `+source+`
        void main(){
            if(identify){
                bool liner=kind==2.&&abs(p.z)<.168&&p.x>-.6&&p.x<.11&&p.y>.245&&p.y<.674;
                color=vec4(kind==13.?1.:0.,kind==3.?1.:0.,liner?1.:0.,1.);
                return;
            }
            vec3 norm=normalize(n);
            vec3 ink=circuitInk(p,norm,kind,team,0.,true,primary,secondary,accent);
            if(team==3. && kind==2. && p.x>-.645 && p.x<.896 && abs(p.z)>.323 && p.y>.362)
                ink=rbShoulder(p,norm,ink,length(fwidth(p)));
            color=vec4(ink,1.);
        }`);
    gl.linkProgram(pg);
    if (!gl.getProgramParameter(pg,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(pg));
    gl.useProgram(pg);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(.121,.127,.151,1);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    [0,1,2].forEach(k => {
        gl.enableVertexAttribArray(k);
        gl.vertexAttribPointer(k,k===2?1:3,gl.SHORT,false,16,k*6);
    });
    gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
    for (const axis of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])
        gl.texParameteri(gl.TEXTURE_2D,axis,gl.CLAMP_TO_EDGE);
    for (const filter of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER])
        gl.texParameteri(gl.TEXTURE_2D,filter,gl.LINEAR);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL,gl.NONE);
    const at=k=>gl.getUniformLocation(pg,k);
    gl.uniform1i(at('atlas'),0);
    const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
    const board=document.createElement('canvas');
    board.width=spread?W:W*2; board.height=saddle?H*3:H*2;
    const ctx=board.getContext('2d');
    check('init');
    window.proof=async function({team,car,v,i,atlas}) {
        const img=await createImageBitmap(new Blob([decode(atlas)],{type:'image/png'}),
            {premultiplyAlpha:'none',colorSpaceConversion:'none'});
        if(img.width!==4096||img.height!==3072) throw Error(car.code+' plate');
        gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img);
        img.close();
        check(car.code+' plate');
        for (const [k,c] of [['primary',car.base],['secondary',car.second],['accent',car.trim]])
            gl.uniform3fv(at(k),c.match(/../g).map(x=>parseInt(x,16)/255));
        gl.uniform1f(at('team'),team);
        const tri=decode(i);
        gl.bufferData(gl.ARRAY_BUFFER,decode(v),gl.STATIC_DRAW);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,tri,gl.STATIC_DRAW);
        check(car.code+' mesh');
        const sizes=[], checks=[];
        for(const side of [-1,1]) for(const angle of saddle?[0,53,90]:spread?[0]:[0,58]) {
            const rad=angle*Math.PI/180;
            gl.uniform3f(at('view'),side,Math.cos(rad),Math.sin(rad));
            gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
            gl.drawElements(gl.TRIANGLES,tri.length/4,gl.UNSIGNED_INT,0);
            check(car.code+' draw '+side+'/'+angle);
            const x=side<0||spread?0:W, y=spread?(side<0?0:H):(angle===0?0:angle===90?2*H:H);
            ctx.drawImage(canvas,x,y);
            const pix=ctx.getImageData(x,y,W,H).data;
            // Audi has charcoal ink on aluminium. Measure its unclipped
            // silver plus red fields, instead of assuming white lettering.
            let light=0, red=0, shadow=0;
            for(let p=0;p<pix.length;p+=4){
                const lo=Math.min(pix[p],pix[p+1],pix[p+2]);
                const hi=Math.max(pix[p],pix[p+1],pix[p+2]);
                if(lo>(car.code==='R26'?116:197)) light++;
                if(pix[p]>125&&pix[p]>pix[p+1]+62&&pix[p]>pix[p+2]+62) red++;
                if(hi<30) shadow++;
            }
            if(car.code==='R26'&&(red<1000||shadow<1000)) throw Error('R26 missing red or black');
            // Measure the projected shoulder and the recessed wall separately.
            // An elevation hides the far bank, so also test 58 degrees,
            // with the tub removed. A second, backwards OR used to appear here.
            if(!spread&&!saddle&&car.code==='RB22'){
                const ink=Array(8).fill(0);
                let inner=0,rail=0;
                for(let col=0;col<W;col++){
                    const X=side*((col+.5)/W-.5)*2.244+.527;
                    const section=Math.floor((X+.302)/.12);
                    if(section<0||section>7)continue;
                    for(let row=0;row<H;row++){
                        const n=(W*row+col)*4;
                        if(Math.min(pix[n],pix[n+1],pix[n+2])<175)continue;
                        if(angle===0){
                            const height=.598+(.5-(row+.5)/H)*.982;
                            if(Math.abs(height+.225*X-.427)<.075)ink[section]++;
                        }else{
                            if(row>=382&&row<502)ink[section]++;
                            if(X<.078&&row<211)inner++;
                            if(X>-.14&&X<.077&&row>214&&row<270)rail++;
                        }
                    }
                }
                if(Math.min(...ink)<470||(angle===58&&(inner>15||rail<420)))
                    throw Error('RB22 '+side+'/'+angle+' ORACLE '+ink+' inner '+inner+' ROKT '+rail);
            }
            // Check the join on the actual fin, not the unrolled source.
            // A white slit between G and R used to pass the colour totals.
            if(spread && car.code==='VF-26'){
                let links=0, foot=0, bowl=0;
                for(let row=0;row<H;row++){
                    const h=.598+(.5-(row+.5)/H)*1.35;
                    if(h<.60 || h>1.02)continue;
                    for(let col=0;col<W-3;col++){
                        const X=side*((col+.5)/W-.5)*5.58-.215;
                        const run=1.089-side*(X-1.089);
                        const v=h+.205*X;
                        if(run<.65||run>1.49||v<.91||v>1.089)continue;
                        const n=(W*row+col)*4;
                        const red=i=>pix[i]>135&&pix[i+1]<90&&pix[i+2]<96;
                        if(run<.91&&red(n))bowl++;
                        if(Math.max(pix[n],pix[n+1],pix[n+2])>=53)continue;
                        if(run>1.21)foot++;
                        if(run>.976&&run<1.145&&(red(n+4)||red(n+8)||red(n+12)))links++;
                    }
                }
                if(links<60 || foot<1200 || bowl<2900)
                    throw Error('VF-26 GR '+side+' join/foot/bowl '+[links,foot,bowl]);
            }
            if(spread && car.code==='SF-26'){
                for(const [name,mid,radius,span] of [['IBM',.326,.108,.168],['ZYN',.020,.091,.139]]){
                    let lo=1,hi=-1,bottom=1,top=-1,area=0;
                    for(let col=0;col<W;col++){
                        const X=side*((col+.5)/W-.5)*5.58-.215;
                        if(Math.abs(X-mid)>radius)continue;
                        for(let row=0;row<H;row++){
                            const h=.598+(.5-(row+.5)/H)*1.35;
                            const n=(W*row+col)*4;
                            if(h>.615&&h<.621&&Math.min(pix[n],pix[n+1],pix[n+2])<184)
                                throw Error(name+' reaches tricolore '+side);
                            if(h<.621||h>.703||pix[n]>125||pix[n+1]>146)continue;
                            lo=Math.min(lo,X); hi=Math.max(hi,X); area++;
                            bottom=Math.min(bottom,h); top=Math.max(top,h);
                        }
                    }
                    if(area<650||hi-lo<span||Math.abs((lo+hi)*.5-mid)>.005||
                       Math.abs((top+bottom)*.5-.661)>.005)
                        throw Error(name+' rail '+side+' '+[lo,hi,bottom,top,area]);
                }
            }
            // A summed white-pixel count won't notice the end of a
            // transfer disappearing behind a wing, seam or foil star.
            // Walk eight sections through each mark on the actual mobile
            // mesh, with the wing endplates present on both sides.
            if((spread||saddle)&&car.code==='W17'){
                const span=saddle?1.5:5.58;
                const length=saddle?.50:1.35;
                const center=saddle?.060:-.215;
                const up=saddle?(angle===90?.178:.838):.598;
                const stripe=(label,X,Y,width,height,slope,min,negative=false)=>{
                    const hits=Array(8).fill(0);
                    const x0=(.5+side*(X-center)/span)*W;
                    const half=width*W/(span*2)+2;
                    for(let col=Math.floor(x0-half);col<=Math.ceil(x0+half);col++){
                        const dx=side*((col+.5)/W-.5)*span+center-X;
                        const segment=Math.floor(8*(dx/width+.5));
                        if(segment<0||segment>7)continue;
                        const y0=H*(.5+(angle===90?-1:1)*(up-Y-slope*dx)/length);
                        const rise=height*H/(length*2);
                        for(let row=Math.ceil(y0-rise-.5); row<y0+rise-.5; row++){
                            const start=(W*row+col)*4;
                            const r=pix[start],g=pix[start+1],b=pix[start+2];
                            if(negative?Math.max(r,g,b)<88:Math.min(r,g,b)>175)hits[segment]++;
                        }
                    }
                    if(min===0?Math.max(...hits)>0:Math.min(...hits)<min)
                        throw Error(label+' flank '+side+' at '+angle+' degrees '+hits);
                };
                if(saddle){
                    // Require separate, non-empty transfers and a clear strip
                    // of carbon between the upper and outside writing.
                    const mid=.429+side*.064;
                    if(angle===90){
                        stripe('INEOS',-.396,.266,.061,.032,.456,19);
                        stripe('Marriott Bonvoy',-.128,.283,.123,.022,-.085,35);
                        stripe('crown gap',-.128,.300,.117,.003,-.08,0);
                        stripe('AMD edge',-.128,.312,.150,.012,-.08,18);
                        stripe('Microsoft return',mid,.137,.315,.090,0,125);
                    } else if(angle===0){
                        stripe('AMD',-.126,.759,.145,.036,-.166,200);
                        stripe('Microsoft lettering',mid,.905,.315,.069,0,440);
                    }
                    sizes.push(light);
                    continue;
                }
                stripe('Einhell',-2.593,.298,.243,.027,.365,22);
                stripe('TeamViewer',.464,.652,.482,.078,-.018,65);
                stripe('SOLERA',.689+side*.028,.765,.358,.040,-.011,45);
                stripe('nu',-.802,.685,.089,.042,0,8);
                stripe('AMG',-1.008,.529,.376,.062,0,45,true);
                stripe('PETRONAS',.419,.355,.738,.092,-.024,375);
            }
            // Separate ID pass on the very same triangles. A white ridge
            // above GR is the top of the fin, not a break in the ink.
            if(!spread&&!saddle&&angle===58&&(car.code==='VF-26'||car.code==='MCL40')){
                gl.uniform1i(at('identify'),1);
                gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
                gl.drawElements(gl.TRIANGLES,tri.length/4,gl.UNSIGNED_INT,0);
                gl.uniform1i(at('identify'),0);
                check(car.code+' material pass');
                const map=document.createElement('canvas');
                map.width=W; map.height=H;
                const read=map.getContext('2d');
                read.drawImage(canvas,0,0);
                const ids=read.getImageData(0,0,W,H).data;
                if(car.code==='VF-26'){
                    const ink=i=>pix[i+1]>100?0:pix[i]>125?2:Math.max(pix[i],pix[i+1],pix[i+2])<72?1:0;
                    const join=[0,0,0];
                    let missing=0;
                    for(let row=3;row<260;row++)for(let col=0;col<W;col++){
                        const X=side*((col+.5)/W-.5)*2.244+.527;
                        if(X<.60||X>1.56)continue;
                        const n=4*(row*W+col), step=W*4;
                        if(ids[n]<118||ids[n+step+1]<118)continue;
                        const before=ink(n-2*step);
                        if(!before||before!==ink(n+3*step))continue;
                        join[before]++;
                        if(!ink(n)&&!ink(n+step))missing++;
                    }
                    if(join[1]<103||join[2]<69||missing>2)
                        throw Error('GR seam '+side+' '+[...join.slice(1),missing]);
                    checks.push('GR seam '+side+' '+[...join.slice(1),missing]);
                }else{
                    // The return below the cockpit rim used to show VELO
                    // again, reversed. Only papaya should be visible here.
                    let inside=0,wrong=0;
                    for(let n=0;n<ids.length;n+=4)if(ids[n+2]>247){
                        inside++;
                        if(pix[n]<235||pix[n+1]<83||pix[n+1]>120||pix[n+2]>23)wrong++;
                    }
                    if(inside<300||wrong>4)throw Error('MCL40 liner '+side+' '+[inside,wrong]);
                    checks.push('MCL40 liner '+side+' '+[inside,wrong]);
                }
            }
            sizes.push(light);
        }
        return {sizes,checks,image:board.toDataURL('image/webp',.97).split(',')[1]};
    };
}

async function main() {
    const dir=process.argv[2] && fs.realpathSync(process.argv[2]);
    if(dir) assert.equal(path.basename(dir),'audit');
    if(saddle)assert.equal(selected,'W17');
    if(selected)assert(cars.some(c=>c.code.replaceAll(' ','-')===selected),'Unknown inspection car');
    const options=require('./render-options.cjs');
    if(process.env.ATELIER_NATIVE_GPU==='1' && process.env.ATELIER_VULKAN==='1' && process.platform==='win32')
        options.args=[...options.args.filter(arg=>!arg.startsWith('--use-angle=')),'--use-angle=vulkan'];
    const browser=await chromium.launch(options);
    try {
        const page=await browser.newPage({offline:true, serviceWorkers:'block'});
        page.on('console', m=>{if(m.type()==='error'||m.text().includes('GL_INVALID')) console.error(m.text());});
        await page.evaluate(setup,{source:base+'\n'+track,spread,saddle});
        for(const [team,car] of cars.entries()){
            const code=car.code.replaceAll(' ','-');
            if(selected&&code!==selected)continue;
            const plate=path.join(assets,code+'.png');
            const item={team,car,atlas:fs.readFileSync(plate).toString('base64'),...panels(team)};
            const row=await page.evaluate(x=>window.proof(x),item);
            assert(row.sizes.every(q=>q>1000),code+' missing light pigment');
            if(dir){
                const out=path.join(dir,(saddle?'Saddle-':spread?'Profile-':'Banks-')+code+'.webp');
                assert(!fs.existsSync(out)||fs.lstatSync(out).isFile());
                fs.writeFileSync(out,Buffer.from(row.image,'base64'));
            }
            console.log(code,...row.sizes,...row.checks);
        }
        assert.equal(cars.length,11);
    } finally {
        await browser.close();
    }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
