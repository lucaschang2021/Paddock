// Validate actual GPU tracer hits against independent Embree probes.
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const {createHash}=require('node:crypto');
const {chromium}=require('playwright-core');
const dir=path.resolve(process.argv[2]),root=__dirname;
const catalogue=path.resolve(root,'../../Paddock/Resources',process.env.ATELIER_SERIES==='track'?'Track':'');
// A staged mesh can be checked before it replaces a working installation.
const staging=process.argv.indexOf('--buffers');
const assets=staging===-1?catalogue:path.resolve(process.argv[staging+1]);
const report=path.resolve(process.argv[3]||path.join(dir,'Rays.json'));
const hash=filename=>createHash('sha256').update(fs.readFileSync(filename)).digest('hex');
const binary=file=>fs.readFileSync(file).toString('base64');
const cars=JSON.parse(fs.readFileSync(path.join(catalogue,'Atelier.json')));
// Decode only what the tracer consumes. The reference rays use the separate
// Python reader. Browser UI tests exercise the full six-file path in fit.js.
const options = [
    ['--bahrain', 9, 'audi', 'Atelier.fit'],
    ['--vents', 4, 'aston_martin', 'AMR26.fit'],
    ['--redbull', 3, 'redbull', 'RB22.fit'],
    ['--haas', 8, 'haas', 'VF-26.fit']
].filter(([flag]) => process.argv.includes(flag));
assert(options.length <= 1);
const fitting = options.length === 1;
const [,slot,team,filename] = options[0] ?? [];
const fit=fitting?fs.readFileSync(path.join(assets,filename)):null;
if(fitting){
    assert.equal(process.env.ATELIER_SERIES,'track');
    assert.deepEqual([0,4,8,12].map(p=>fit.readUInt32LE(p)),[0x31544650,1,slot,6]);
    assert.equal(cars[slot].id,team);
    cars.splice(0,cars.length,cars[slot]);
}
const hashes={};
function rawStorage(key){
    const bytes=fs.readFileSync(path.join(assets,'Atelier.'+key));
    const digest=b=>createHash('sha256').update(b).digest();
    let file=bytes;
    if(fitting){
        const k={mesh:0,light:1,rays:5}[key];
        const p=16+80*k;
        const [offset,size,length,n]=[0,4,8,12].map(j=>fit.readUInt32LE(p+j));
        assert(offset+size<=fit.length&&length===bytes.length&&n>0&&n<=48*1024*1024);
        assert(digest(bytes).equals(fit.subarray(p+16,p+48)));
        file=Buffer.alloc(n);
        let cursor=offset,built=0;
        while(cursor<offset+size){
            const start=fit.readUInt32LE(cursor),span=fit.readUInt32LE(cursor+4);
            cursor+=8;
            const literal=start===0xffffffff;
            const a=literal?cursor:start;
            assert(span>0&&built+span<=n&&a+span<=(literal?offset+size:length));
            (literal?fit:bytes).copy(file,built,a,a+span);
            if(literal)cursor+=span;
            built+=span;
        }
        assert.equal(cursor,offset+size);
        assert.equal(built,n);
        assert(digest(file).equals(fit.subarray(p+48,p+80)));
    }
    hashes[key]=digest(file).toString('hex');
    if(key==='rays')hashes.bound=file.subarray(16,48).toString('hex');
    return file;
}

const code=fs.readFileSync(path.join(root,'ray.glsl'),'utf8').replaceAll(',RAY_ARG','').replaceAll(',RAY_PASS','');
const secondary=fs.readFileSync(path.join(root,'secondary.glsl'),'utf8').split('// Average radiance')[0].replace(',MAP_ARG','');
const vs=`#version 300 es
void main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);}`;
const fsSource=`#version 300 es
precision highp float;
precision highp int;
#define RayNode ivec4
#define RAY_READ(i) texelFetch(rayMap,ivec2((i)&2047,(i)>>11),0)
uniform highp isampler2D rayMap;
uniform vec4 tracing;
uniform highp sampler2D inputs;
layout(location=0) out vec4 colour;
layout(location=1) out vec4 recovery;
${code}
${secondary}
void main(){
    ivec2 pix=ivec2(gl_FragCoord.xy)*ivec2(4,1);
    vec3 origin=texelFetch(inputs,pix,0).xyz;
    vec3 ray=texelFetch(inputs,pix+ivec2(1,0),0).xyz;
    vec4 path=traceVehicle(origin,ray,1.65);
    colour=vec4(path.xy,0.,0.);
    recovery=vec4(.0);
    if(path.y<0.)return;
    int face=int(path.y);
    vec4 key=pathKeyForHit(path,tracing.x);
    // The real intersection attachment is RGBA16F. Round all four
    // components to this precision before material recovery.
    key=vec4(unpackHalf2x16(packHalf2x16(key.xy)),unpackHalf2x16(packHalf2x16(key.zw)));
    ReturnSurface hit=returnedSurface(key,tracing.z);
    colour.y=float(RAY_READ(face).w);
    vec4 n=texelFetch(inputs,pix+ivec2(2,0),0);
    vec4 light=texelFetch(inputs,pix+ivec2(3,0),0);
    vec4 delta=abs(hit.energy-light);
    colour.z=hit.material;
    recovery=vec4(distance(hit.position,origin+ray*path.x),length(hit.normal-n.xyz),
        abs(hit.occlusion-n.w),max(max(delta.x,delta.y),max(delta.z,delta.w)));
}`;
async function run(b){
    const page=await b.newPage({offline:true});
    await page.addScriptTag({path:path.join(root,'ray.js')});
    // Keep the high-density series below the browser protocol's single
    // message limit. Decode each chunk once into its final array.
    const chunkSize=3*1024*1024;
    for(const key of ['mesh','rays','light']){
        const raw=rawStorage(key);
        await page.evaluate(([key,n])=>{
            window.blocks??={};
            window.blocks[key]=new Uint8Array(n);
        },[key,raw.length]);
        for(let i=0;i<raw.length;i+=chunkSize){
            await page.evaluate(([key,i,b64])=>{
                const data=window.blocks[key];
                if(data.setFromBase64)data.subarray(i).setFromBase64(b64);
                else{
                    const s=atob(b64);
                    for(let k=0;k<s.length;k++)data[i+k]=s.charCodeAt(k);
                }
            },[key,i,raw.subarray(i,i+chunkSize).toString('base64')]);
        }
    }
    const start=await page.evaluate(([vs,fs,w,h])=>{
        const canvas=document.createElement('canvas');
        const gl=canvas.getContext('webgl2',{antialias:false});
        if(!gl||!gl.getExtension('EXT_color_buffer_float'))throw Error('Cannot test floating point hit data');
        const shader=(type,src)=>{
            const s=gl.createShader(type);
            gl.shaderSource(s,src);gl.compileShader(s);
            if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
            return s;
        };
        const prog=gl.createProgram();
        gl.attachShader(prog,shader(gl.VERTEX_SHADER,vs));
        gl.attachShader(prog,shader(gl.FRAGMENT_SHADER,fs));
        gl.linkProgram(prog);
        if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(prog));
        gl.useProgram(prog);
        const target=gl.createTexture();
        gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,target);
        gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA32F,w,h);
        const fb=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,fb);
        gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,target,0);
        const errors=gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D,errors);
        gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA32F,w,h);
        gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT1,gl.TEXTURE_2D,errors,0);
        gl.drawBuffers([gl.COLOR_ATTACHMENT0,gl.COLOR_ATTACHMENT1]);
        if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('Target setup');
        gl.viewport(0,0,w,h);
        gl.activeTexture(gl.TEXTURE0);
        const tex=gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D,tex);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
        const decode=s=>typeof Uint8Array.fromBase64==='function'?Uint8Array.fromBase64(s):Uint8Array.from(atob(s),x=>x.charCodeAt(0));
        const data=window.blocks.mesh.buffer,source=window.blocks.rays.buffer;
        const nBlocks=new Uint32Array(data,0,4)[2];
        if(nBlocks!==12&&nBlocks!==2)throw Error('Wrong geometry directory');
        const parts=Array.from({length:nBlocks},(_,i)=>new Uint32Array(data,(i+1)*16,4));
        const lights=window.blocks.light.buffer;
        delete window.blocks;
        let offset=48;
        const offsets=parts.slice(1).map(part=>{
            const start=offset;
            offset+=4*(part[1]+parts[0][1]);
            return start;
        });
        const load=rayStore(gl,source,data,parts,new Uint8Array(source,16,32),lights,offsets);
        const setup=gl.getUniformLocation(prog,'tracing');
        gl.uniform1i(gl.getUniformLocation(prog,'rayMap'),10);
        gl.uniform1i(gl.getUniformLocation(prog,'inputs'),0);
        const pixels=new Float32Array(w*h*4);
        window.sampleAssembly=(index,dx,encoded)=>{
            const values=new Float32Array(decode(encoded).buffer);
            if(values.length!==16*w*h)throw Error('Probe count');
            const start=performance.now();
            const [first,total]=load(index,dx);
            const upload=performance.now()-start;
            gl.uniform4f(setup,first,total,dx,1);
            gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA32F,4*w,h,0,gl.RGBA,gl.FLOAT,values);
            const frames=[];
            for(let repeat=0;repeat<4;repeat++){
                const t=performance.now();
                gl.drawArrays(gl.TRIANGLES,0,3);
                gl.readPixels(0,0,w,h,gl.RGBA,gl.FLOAT,pixels);
                if(gl.getError()||gl.isContextLost())throw Error('Invalid tracing draw');
                frames.push(Math.round(10*(performance.now()-t))/10);
            }
            const recovery=new Float32Array(pixels.length);
            gl.readBuffer(gl.COLOR_ATTACHMENT1);
            gl.readPixels(0,0,w,h,gl.RGBA,gl.FLOAT,recovery);
            gl.readBuffer(gl.COLOR_ATTACHMENT0);
            if(gl.getError())throw Error('Invalid attribute readback');
            const maximum=[0,0,0,0],sum=[0,0,0,0];
            let count=0,hit=0,overflow=0,error=0,wrong=0,missing=0,extra=0,tag=0,worst=0;
            for(let i=0;i<w*h;i++){
                const expected=values[16*i+7],other=pixels[4*i+1];
                if(expected===-2)continue;
                count++;if(expected>=0)hit++;
                if(other===-2){overflow++;continue}
                if(expected<0&&other>=0)extra++;
                if(expected>=0&&other<0)missing++;
                const diff=Math.abs(values[16*i+3]-pixels[4*i]);
                worst=Math.max(diff,worst);
                if(!Number.isFinite(diff)||diff>.001)wrong++;
                else if(expected!==other)tag++;
                if(expected>=0&&other>=0){
                    if(expected%32!==pixels[4*i+2])tag++;
                    for(let j=0;j<4;j++){
                        const delta=recovery[i*4+j];
                        if(!Number.isFinite(delta))throw Error('Invalid reflected attribute');
                        maximum[j]=Math.max(maximum[j],delta);sum[j]+=delta;
                    }
                }
                error+=diff;
            }
            const returnedSurface={};
            for(const [i,key] of ['positionMM','normalDifference','visibility','light'].entries()){
                const scale=i===0?1000:1;
                returnedSurface[key]={mean:sum[i]*scale/hit,max:maximum[i]*scale};
            }
            return {count,hit,wrong,extra,missing,tag,overflow,maxErrorMM:worst*1000,errorMM:1000*error/count,
                    returnedSurface,frames,upload};
        };
        const ext=gl.getExtension('WEBGL_debug_renderer_info');
        return ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER);
    },[vs,fsSource,128,400]);
    const results=[];
    console.log(start);
    for(const [i,car] of cars.entries()){
        const data=binary(path.join(dir,car.id+(fitting?'-fit':'')+'.bin'));
        const rec=await page.evaluate(args=>sampleAssembly(...args),[i,(3390-car.wheelbase)/1000,data]);
        console.log(car.code,rec.count,rec.hit,rec.wrong,rec.extra,rec.missing,rec.tag,rec.overflow,Math.round(rec.errorMM*100)/100,'mm',rec.frames.join(' '),'ms');
        results.push({code:car.code,...rec});
    }
    const geometry=hashes.mesh;
    for(const row of results){
        const {positionMM,normalDifference,visibility,light}=row.returnedSurface;
        assert(positionMM.mean<.05&&positionMM.max<1&&normalDifference.max<.01&&
               visibility.max<.003&&light.max<.01,JSON.stringify(row));
        assert(row.count>10000&&row.hit>4000&&row.extra===0&&row.missing===0&&row.wrong===0&&
               row.tag===0&&row.overflow===0&&row.maxErrorMM<1,JSON.stringify(row));
    }
    assert.equal(results.length,fitting?1:11);
    assert.equal(geometry,hashes.bound);
    const sum=k=>results.reduce((n,v)=>n+v[k],0);
    const record={device:start,geometry,trees:hashes.rays,
        shader:hash(path.join(root,'ray.glsl')),assembly:hash(path.join(root,'ray.js')),
        shading:hash(path.join(root,'secondary.glsl')),light:hashes.light,
        reference:'Embree',cameraViews:[0,4,5,11,12],occupied:sum('count'),secondaryHits:sum('hit'),results};
    fs.mkdirSync(path.dirname(report),{recursive:true});
    fs.writeFileSync(report,JSON.stringify(record,null,2)+'\n');
    console.log(report,record.occupied,record.secondaryHits);
}
(async()=>{
    const browser=await chromium.launch(require(path.join(root,'render-options.cjs')));
    try{await run(browser)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
