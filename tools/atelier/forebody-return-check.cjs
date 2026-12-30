// Exercise the painted edges on the delivered mesh, using the same code
// emitted for the Metal and browser renderers. Do not derive coverage from UVs.
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const tokens=f=>fs.readFileSync(path.resolve(__dirname,f),'utf8').replaceAll('\r','');
const shader=code=>{
    const a=code.indexOf('float foldCurve('), b=code.indexOf('    // Rolled air intake.',a);
    const c=code.indexOf('    if(mat==4.)return race?',b);
    assert(a>0 && a<b && b<c);
    return code.slice(a,code.lastIndexOf('\n',code.indexOf(' circuitInk(',a)))+'\n'+
        'vec3 inspectReturn(vec3 p,float mat,float team,vec3 n){\n'+
        '    float x=p.x,y=p.y,z=abs(p.z); bool race=true;\n'+code.slice(b,c)+'    return vec3(0.);\n}\n';
};
const segment=shader(tokens('track.glsl'));
assert.equal(segment.replaceAll('vec','float'),shader(tokens('../../Paddock/UI/Atelier.metal')).replaceAll('vec','float'));
const input=fs.readFileSync(process.argv[2]||path.resolve(__dirname,'../../Paddock/Resources/Track/Atelier.mesh'));
const sets=[[1,'SF-26',25],[2,'MCL40',21],[3,'RB22',20],[5,'A526',21],[6,'FW48',21],[7,'VCARB-03',17],[8,'VF-26',22]];
const points=[],regions=[];
for(const [team,id,stop] of sets){
    const k=(team+2)*16, start=input.readUInt32LE(k), count=input.readUInt32LE(k+4);
    const nf=input.readUInt32LE(k+8),stride=input.readUInt32LE(k+12);
    const tag=i=>input.readInt16LE(start+i*16+12);
    const pos=(i,j)=>input.readInt16LE(start+i*16+j*2);
    const idx=i=>input.readUIntLE(start+count*16+i*stride,stride);
    let lining=-1;
    for(let i=0;i<count;){
        if(tag(i)!==164){i++;continue;}
        let a=i;
        while(i<count && tag(i)===164)i++;
        if(i-a===432){assert.equal(lining,-1);lining=a;}
    }
    assert(lining>0 && tag(lining-1)===168 && tag(lining+432)===163);
    assert(Array.from({length:72},(_,j)=>j).every(i=>[0,1,2].every(j=>pos(i+lining+360,j)===pos(i+lining+432,j))));
    const origin=lining-11*72;
    for(let i=0;i<nf;i+=3){
        const a=idx(i),mat=tag(a)%32;
        if(mat!==3 && mat!==4)continue;
        const b=idx(i+1),c=idx(i+2);
        const p=[0,1,2].map(j=>(pos(a,j)+pos(b,j)+pos(c,j))/24000);
        const strip=Math.floor((Math.min(a,b,c)-origin)/72);
        const row=strip>=11&&strip<=15?strip-1:strip>=17&&strip<47?strip-2:-1;
        if(row<0 && (p[0]<.020||p[0]>.20||p[1]<.78||p[1]>1.02||Math.abs(p[2])>.19))continue;
        const normal=[3,4,5].map(j=>pos(a,j)+pos(b,j)+pos(c,j));
        const len=Math.hypot(...normal);
        assert(len>0);
        points.push(...p,mat,team,normal[1]/len);
        regions.push({team,id,row,stop,tag:tag(a),index:i/3});
    }
}

async function draw({segment,points}){
    const n=points.length/6;
    const canvas=document.createElement('canvas');
    canvas.width=512;canvas.height=Math.ceil(n/512);
    const gl=canvas.getContext('webgl2',{alpha:false,antialias:false});
    const program=gl.createProgram();
    for(const [type,text] of [[gl.VERTEX_SHADER,`#version 300 es
        layout(location=0) in vec4 a;
        layout(location=1) in vec2 b;
        flat out vec4 site;
        flat out vec2 entrant;
        void main(){
            vec2 uv=(vec2(gl_VertexID % 512,gl_VertexID / 512)+.5)/vec2(512.,${canvas.height}.);
            gl_Position=vec4(uv*2.-1.,0.,1.);gl_PointSize=1.;
            site=a;entrant=b;
        }`],[gl.FRAGMENT_SHADER,`#version 300 es
        precision highp float;
        flat in vec4 site;
        flat in vec2 entrant;
        out vec4 ink;
        ${segment}
        void main(){ink=vec4(inspectReturn(site.xyz,site.w,entrant.x,vec3(0.,entrant.y,0.)),1.);}`]]){
        const q=gl.createShader(type);gl.shaderSource(q,text);gl.compileShader(q);
        if(!gl.getShaderParameter(q,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(q));
        gl.attachShader(program,q);
    }
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);gl.disable(gl.DITHER);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points),gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,4,gl.FLOAT,false,24,0);
    gl.enableVertexAttribArray(1);gl.vertexAttribPointer(1,2,gl.FLOAT,false,24,16);
    gl.drawArrays(gl.POINTS,0,n);
    const bytes=new Uint8Array(canvas.width*canvas.height*4);
    gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
    if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL read failed');
    return Array.from({length:n},(_,i)=>bytes[i*4]);
}

(async()=>{
    const browser=await chromium.launch(require('./render-options.cjs'));
    try{
        const page=await (await browser.newContext({offline:true})).newPage();
        const red=await page.evaluate(draw,{segment,points});
        for(const [team,id,stop] of sets){
            let painted=0,total=0,miss=0,spill=0;
            const other={},errors={};
            regions.forEach(({team:t,row,tag,index},i)=>{
                if(team!==t)return;
                const yes=red[i]>0;
                if(row===-1){
                    if(yes)other[tag]=(other[tag]||0)+1;
                    return;
                }
                total++;
                if(yes)painted++;
                if((row<stop)!==yes){
                    errors[row]=(errors[row]||0)+1;
                    if(yes)spill++;else miss++;
                }
            });
            console.log(id,total,painted,'of',(stop-10)*144,'missing',miss,'extra',spill,errors,'adjacent',other);
            assert.equal(total,35*144);
            assert.deepEqual(other,{},id+' adjacent surfaces');
            assert.equal(miss+spill,0,id+' overspray or missed faces');
            assert.equal(painted,(stop-10)*144);
        }
    }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
