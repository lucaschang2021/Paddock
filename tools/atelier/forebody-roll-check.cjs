// Project both sides of the actual roll hoop, using the shipped draw and atlas.
// The centre of each texel is its own reference on the flat part of the plates.
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const src=name=>fs.readFileSync(path.resolve(__dirname,name),'utf8').replaceAll('\r','');
const track=src('track.glsl'),surface=src('surface.glsl'),metal=src('../../Paddock/UI/Atelier.metal');
const stock=path.resolve(__dirname,'../../Paddock/Resources/Track');
const get=(text,start,end)=>{
    const a=text.indexOf(start),b=text.indexOf(end,a);
    assert(a>0&&b>a,start);
    return text.slice(a,b).trim();
};
const zones=get(track,'float rollEdge(','// VCARB-03 ring 17.');
const cap=get(surface,'if(race&&mat==3.&&(team==4.||team==6.)','if(race&&team==5.&&mat==1.');
const blades=get(surface,'if(IS_TRACK&&race&&team==10.&&mat==0.&&x<-.12','// Separate the single-side R26');
for(const text of [zones,cap,blades]){
    assert(metal.includes(text.replaceAll('vec','float')),'Metal and browser differ');
}

function parts(mesh,team){
    const off=16*(team+2);
    const [head,count,n,stride]=[0,4,8,12].map(i=>mesh.readUInt32LE(off+i));
    assert((stride===2||stride===4)&&n%3===0);
    const faces=head+16*count,idx=[],vertices=[],map=new Map();
    for(let j=0;j<n;j+=3){
        const tri=[0,1,2].map(i=>head+16*mesh.readUIntLE(faces+stride*(j+i),stride));
        const m=mesh.readInt16LE(tri[0]+12);
        if(![160,163,192,203].includes(m))continue;
        if(!tri.some(o=>mesh.readInt16LE(o)>-4900&&mesh.readInt16LE(o)<3400&&
                       mesh.readInt16LE(o+2)>5100&&Math.abs(mesh.readInt16LE(o+4))<2880))continue;
        for(const o of tri){
            assert.equal(mesh.readInt16LE(o+12),m);
            if(!map.has(o)){
                map.set(o,map.size);
                for(let h=0;h<7;h++)vertices.push(mesh.readInt16LE(o+2*h));
            }
            idx.push(map.get(o));
        }
    }
    assert(map.size>3000&&map.size<65536);
    const encode=arr=>Buffer.from(arr.buffer).toString('base64');
    return {v:encode(new Int16Array(vertices)),f:encode(new Uint16Array(idx))};
}

async function proof({parts,atlas,plate,team,code}){
    const bin=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
    const image=await createImageBitmap(new Blob([bin(atlas)],{type:'image/png'}),{
        colorSpaceConversion:'none',premultiplyAlpha:'none'});
    const canvas=document.createElement('canvas');
    const w=canvas.width=1060,h=canvas.height=436;
    const gl=canvas.getContext('webgl2',{antialias:false,depth:true,preserveDrawingBuffer:true});
    if(!gl||image.width!==4096||image.height!==3072)throw Error('No renderer or atlas');
    const program=gl.createProgram();
    for(const [kind,source] of [[gl.VERTEX_SHADER,`#version 300 es
        uniform float side;
        layout(location=0) in vec3 position;
        layout(location=1) in vec3 direction;
        layout(location=2) in float tag;
        out vec3 p;out vec3 normal;flat out float surface;
        void main(){
            p=position/8000.;normal=direction/32767.;surface=mod(tag,32.);
            gl_Position=vec4(side*(p.x+.09)/.53,(p.y-.867)/.218,-side*p.z,1.);
        }`],
        [gl.FRAGMENT_SHADER,`#version 300 es
        precision highp float;
        in vec3 p;in vec3 normal;flat in float surface;
        uniform float team;uniform sampler2D atlas;
        out vec4 color;
        #define PRINT_AT(q) texture(atlas,(q)/vec2(4096.,3072.))
        #define IS_TRACK true
        ${code.zones}
        void main(){
            vec3 n=normalize(normal);
            float x=p.x,y=p.y,z=abs(p.z),mat=surface;
            bool race=true;
            vec2 uv0=vec2(1901.5,815.)-p.xy*730.;
            if(p.z>0.)uv0=vec2(4096.-uv0.x,832.+uv0.y);
            vec3 albedo=mat==0.?vec3(.17,.18,.19):PRINT_AT(uv0).rgb;
            vec3 was=albedo;
            ${code.cap}
            ${code.blades}
            color=vec4(albedo,length(was-albedo)>.05?1.:0.);
        }`]]){
        const s=gl.createShader(kind);
        gl.shaderSource(s,source);
        gl.compileShader(s);
        if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
        gl.attachShader(program,s);
    }
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.disable(gl.DITHER);
    gl.enable(gl.DEPTH_TEST);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,bin(parts.v),gl.STATIC_DRAW);
    for(let j=0;j<3;j++){
        gl.enableVertexAttribArray(j);
        gl.vertexAttribPointer(j,j===2?1:3,gl.SHORT,false,14,j*6);
    }
    const indices=bin(parts.f);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,indices,gl.STATIC_DRAW);
    gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.uniform1f(gl.getUniformLocation(program,'team'),team);
    const side=gl.getUniformLocation(program,'side');
    const read=new Uint8Array(w*h*4);
    const c=document.createElement('canvas');
    c.width=138;c.height=74;
    const ctx=c.getContext('2d');
    // Independent reference in canvas coordinates. Use the central 138 x 74 mm.
    // In this camera longitudinal pixel centres land at half millimetres,
    // including 227.5. The projected horizontal offset is therefore integral.
    const dx=.135*730/155,dy=.062*730/82;
    ctx.drawImage(image,1816.82-69.5*dx,119.31-37*dy,138*dx,74*dy,0,0,138,74);
    const ref=ctx.getImageData(0,0,138,74).data;
    const print=await createImageBitmap(new Blob([bin(plate)],{type:'image/png'}),{
        colorSpaceConversion:'none',premultiplyAlpha:'none'});
    ctx.clearRect(0,0,138,74);
    ctx.drawImage(print,3206,1212,167,130,0,0,68,42);
    const mask=ctx.getImageData(0,0,68,42).data;
    const checks=[];
    for(const sign of [-1,1]){
        gl.uniform1f(side,sign);
        gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
        gl.drawElements(gl.TRIANGLES,indices.length/2,gl.UNSIGNED_SHORT,0);
        gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,read);
        if(gl.getError()!==gl.NO_ERROR)throw Error('GPU read');
        let area=0,white=0,green=0,different=0,reference=0,intersection=0,both=0;
        let printed=0,match=0,any=0,ghost=0;
        for(let j=0;j<h;j++)for(let i=0;i<w;i++){
            const b=4*(j*w+i),out=read[b]>147;
            const x=sign*(i+.5-w*.5)-90,y=649.5+j;
            if(read[b+3]>128){
                area++;
                white+=out;
                green+=read[b+1]>212&&read[b+2]<80;
            }
            if(team!==4)continue;
            if(x>233&&x<301&&y>778&&y<820){
                // Chassis X increases towards the tail on both sides.
                const pixel=4*(Math.floor(820-y)*68+Math.floor(x-233));
                const expected=mask[pixel+3]>128;
                printed+=out;
                any+=out||expected;
                match+=out&&expected;
            }
            if(x>82&&x<92&&y>944&&y<974&&out&&read[b+2]>120)ghost++;
            const u=Math.floor(sign*(x-227.5)+69),v=Math.floor(979-y+37);
            if(u<0||u>137||v<0||v>73)continue;
            const bright=ref[(v*138+u)*4]>127;
            reference+=bright;
            different+=bright!==out;
            both+=bright||out;
            intersection+=bright&&out;
        }
        checks.push({sign,area,green,white,printed,feline:match/Math.max(1,any),ghost,reference,different,overlap:intersection/Math.max(1,both)});
    }
    return checks;
}

(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    const mesh=fs.readFileSync(process.argv[2]||path.join(stock,'Atelier.mesh'));
    try{
        const tab=await (await browser.newContext({offline:true})).newPage();
        const plate=fs.readFileSync(path.join(__dirname,'CircuitPrint.png')).toString('base64');
        for(const [team,name]of [[4,'AMR26'],[6,'FW48'],[10,'MAC-26']]){
            const atlas=fs.readFileSync(path.join(stock,name+'.png')).toString('base64');
            const rows=await tab.evaluate(proof,{team,parts:parts(mesh,team),atlas,plate,code:{zones,cap,blades}});
            console.log(name,JSON.stringify(rows));
            for(const item of rows){
                const range={AMR26:[52000,77000],FW48:[11000,15500],'MAC-26':[1900,3000]}[name];
                assert(item.area>range[0]&&item.area<range[1],name);
                if(team===4){
                    assert(item.green>2000&&item.reference>5500,name);
                    assert.equal(item.ghost,0,'Old graphic visible ahead of the intake plate');
                    assert(item.feline>.89&&item.printed>530&&item.printed<675,'Flank mark missing or reversed');
                    assert(item.overlap>.99,'Tip plate did not retain the graphic');
                }
            }
        }
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
