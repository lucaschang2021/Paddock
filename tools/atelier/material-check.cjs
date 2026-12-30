// Reuse the independent Swift test samples against the actual shared shader.
// Does not require a complete offline export or a native runtime.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright-core');
const read=file=>fs.readFileSync(path.resolve(__dirname,file),'utf8').replaceAll('\r','');
const cases=read('../../tests/PaddockReaderTests/AtelierMaterialTests.swift');
const source=read('track.glsl');
const native=read('../../Paddock/UI/Atelier.metal');
const compact=native.replace(/\s+/g,'');
const contract=cases.split('for token in [')[1].split('] {')[0];
const tokens=Array.from(contract.matchAll(/"([^"]+)"/g),m=>m[1]);
assert(tokens.length>=9);
for(const token of tokens)assert(compact.includes(token),'Stale Metal code: '+token);
const samples=Array.from(cases.matchAll(/Sample\("([^"]+)", SIMD4\(([^)]+)\), SIMD4\(([^)]+)\), SIMD2\(([^)]+)\), (\d+)\)/g),
    ([,label,a,b,c,d])=>({label,values:(a+','+b+','+c+',0,0').split(',').map(Number),expected:Number(d)}));
assert(samples.length>=24);
assert.equal(new Set(samples.map(t=>t.values[8])).size,11);
const code=source.slice(source.indexOf('float tipOffset('),source.indexOf('vec3 circuitLayers('));
const msl=native.slice(native.indexOf('float tipOffset('),native.indexOf('float3 circuitLayers('));
assert.equal(msl.trim(),code.replaceAll('vec','float').trim(),'Native classifier is out of date');
const slice=(source,a,b)=>source.slice(source.indexOf(a),source.indexOf(b)).trim();
const schedule=slice(source,'vec3 circuitStack(','// X coordinates');
const local=slice(source,'vec3 bridgeFilm(','// The independent race print');
const nativeLocal=slice(native,'float3 bridgeFilm(','// The independent race print');
assert(local.length>1600);
assert.equal(nativeLocal,local.replaceAll('vec','float'),'Native local lacquer is out of date');
const values=new Map(Array.from(cases.matchAll(/"([^"\n]+)": SIMD3\(([^)]+)\)/g),m=>[m[1],m[2].split(',').map(Number)]));
assert.ok(values.size>=42);
const collars=samples.filter(s=>s.label.endsWith(' front collar'));
assert.equal(new Set(collars.map(s=>s.values[8])).size,11);
assert.ok(collars.every(s=>values.has(s.label)&&s.values[3]===11));
assert.equal(new Set(samples.filter(s=>values.has(s.label)).map(s=>s.values[8])).size,11);
const film=fs.readFileSync(path.resolve(__dirname,'../../Paddock/Resources/Track/Atelier.coat'));
assert.equal(film.length,64*516*5*8);
const data=film.toString('base64');

async function probe(args){
    const {samples,code,data}=args;
    const canvas=document.createElement('canvas');
    const width=canvas.width=2*samples.length;
    canvas.height=1;
    const gl=canvas.getContext('webgl2',{alpha:false,antialias:false});
    if(!gl)throw Error('WebGL 2 unavailable');
    function shader(type,text){
        const s=gl.createShader(type);
        gl.shaderSource(s,'#version 300 es\nprecision highp float;precision highp int;\n'+text);
        gl.compileShader(s);
        if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
        return s;
    }
    const pg=gl.createProgram();
    gl.attachShader(pg,shader(gl.VERTEX_SHADER,
        'void main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);}'));
    gl.attachShader(pg,shader(gl.FRAGMENT_SHADER,code+
        'uniform vec4 entries['+3*samples.length+'];uniform highp sampler3D table3d;layout(location=0)out uvec4 hit;'+
        'void main(){int column=int(gl_FragCoord.x);int i=3*(column/2);vec4 p=entries[i],d=entries[i+1],team=entries[i+2];'+
        'float id=circuitFinish(p.xyz,d.xyz,vec3(.776,.78,.784),p.w,d.w,team.x,team.y);'+
        'if((column%2)==1){vec3 c=circuitStack(id);if(team.y>.5)c=localFilm(p.xyz,d.xyz,p.w,team.x,id,c);'+
        'hit=uvec4(floor(255.*clamp(c,vec3(0.),vec3(1.))+.5),255.);return;}'+
        'float row=(480.5+id)/float(textureSize(table3d,0).y);'+
        'uint word=packHalf2x16(textureLod(table3d,vec3(32.5/64.,row,.5),0.).xy);'+
        'hit=uvec4(uint(id),word&255u,(word>>8u)&255u,255u);}'));
    gl.linkProgram(pg);
    if(!gl.getProgramParameter(pg,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(pg));
    gl.useProgram(pg);
    gl.uniform4fv(gl.getUniformLocation(pg,'entries[0]'),new Float32Array(samples.flatMap(t=>t.values)));
    const dst=gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER,dst);
    const plate=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,plate);
    gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA8UI,width,1);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,plate,0);
    if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('Missing target');
    const lut=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_3D,lut);
    gl.texParameteri(gl.TEXTURE_3D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_3D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    const cells=Uint8Array.from(atob(data),ch=>ch.charCodeAt(0));
    gl.texImage3D(gl.TEXTURE_3D,0,gl.RGBA16F,64,516,5,0,gl.RGBA,gl.HALF_FLOAT,new Uint16Array(cells.buffer));
    gl.uniform1i(gl.getUniformLocation(pg,'table3d'),0);
    gl.drawArrays(gl.TRIANGLES,0,3);
    const result=new Uint8Array(width*4);
    gl.readPixels(0,0,width,1,gl.RGBA_INTEGER,gl.UNSIGNED_BYTE,result);
    const error=gl.getError();
    if(error)throw Error('WebGL error '+error);
    return Array.from(result);
}

(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        const ctx=await browser.newContext({offline:true});
        const page=await ctx.newPage();
        const result=await page.evaluate(probe,{samples,code:schedule+'\n'+code+'\n'+local+'\n',data});
        let max=0;
        for(const [i,s]of samples.entries()){
            const [id,lo,hi,alpha]=result.slice(8*i,8*i+4);
            if(values.has(s.label)){
                const filmCode=result.slice(8*i+4,8*i+8);
                assert.equal(filmCode[3],255);
                for(const [j,x]of values.get(s.label).entries())
                    assert.ok(Math.abs(filmCode[j]/255-x)<.00201,s.label+' channel '+j+' expected '+x+' got '+filmCode[j]/255);
            }
            assert.equal(alpha,255);
            assert.equal(id,s.expected,s.label);
            const offset=((2*516+480+s.expected)*64+32)*8;
            const error=Math.abs(lo+256*hi-film.readUInt16LE(offset));
            assert(error<=2,s.label+' response '+error);
            max=Math.max(max,error);
        }
        console.log('PASS 11 teams, '+samples.length+' shared probes, '+values.size+' local film samples, 516-row optical table, max half-float code delta '+max);
    }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
