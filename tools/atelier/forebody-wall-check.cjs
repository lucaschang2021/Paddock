// Outboard paint proof on the actual quantized mobile mesh. Both hands
// are rendered from outside. The unlit pass deliberately excludes light,
// fog and tone mapping so a missing or mirrored decal cannot hide in glare.
'use strict';
const fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const sha=b=>require('node:crypto').createHash('sha256').update(b).digest('hex');
const txt=p=>fs.readFileSync(path.resolve(__dirname,p),'utf8').replaceAll('\r','');
const track=txt('track.glsl'),msl=txt('../../Paddock/UI/Atelier.metal');
const source=txt('surface.glsl').split('float card(')[0]+'\n'+track.replaceAll(',TEX_ARG','').replaceAll(',TEX_PASS','');
for(const part of ['ENDPLATE STOCKS','OUTBOARD IMPRESSIONS']){
    function segment(txt){
        const a=txt.indexOf('// BEGIN '+part), b=txt.indexOf('// END '+part);
        assert.ok(a>0&&b-a>2000);
        return txt.slice(a,b);
    }
    assert.equal(segment(msl),segment(track).replaceAll('vec','float'));
}

function walls(raw,slot){
    const table=16*(slot+1);
    const [start,count,len,stride]=[0,4,8,12].map(k=>raw.readUInt32LE(table+k));
    assert(stride===2||stride===4);
    const index=start+16*count;
    const v=[],f=[],seen=new Map();
    for(let i=0;i<len;i+=3){
        const ids=[i,i+1,i+2].map(j=>start+16*raw.readUIntLE(index+stride*j,stride));
        if(raw.readInt16LE(ids[0]+12)!==49)continue;
        for(const p of ids){
            assert.equal(raw.readInt16LE(p+12),49);
            if(!seen.has(p)){
                seen.set(p,seen.size);
                for(let j=0;j<6;j++)v.push(raw.readInt16LE(p+2*j));
            }
            f.push(seen.get(p));
        }
    }
    assert.ok(seen.size>1500&&seen.size<3600&&f.length>9000);
    return {v:Buffer.from(new Int16Array(v).buffer).toString('base64'),
            f:Buffer.from(new Uint16Array(f).buffer).toString('base64')};
}

function fixture(code){
    const board=window.board=document.createElement('canvas');
    board.width=1704;board.height=6*410+140;
    const page=board.getContext('2d');
    page.fillStyle='#131517';page.fillRect(0,0,board.width,board.height);
    const canvas=document.createElement('canvas');
    const w=canvas.width=840,h=canvas.height=432;
    const gl=canvas.getContext('webgl2',{preserveDrawingBuffer:true,alpha:true,antialias:false});
    if(!gl)throw Error('WebGL 2 unavailable');
    const pg=gl.createProgram();
    function attach(type,body){
        const sh=gl.createShader(type);
        gl.shaderSource(sh,'#version 300 es\nprecision highp float;\nprecision highp int;\n'+body);
        gl.compileShader(sh);
        if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));
        gl.attachShader(pg,sh);
    }
    attach(gl.VERTEX_SHADER,
        'layout(location=0)in vec3 pos;layout(location=1)in vec3 normal;uniform float hand;uniform float shift;'+
        'out vec3 p;out vec3 n;void main(){p=pos/8000.;n=normal/32767.;'+
        'gl_Position=vec4(hand*(p.x+shift)/.350,(p.y-.232)/.180,-hand*p.z,1.);}');
    attach(gl.FRAGMENT_SHADER,
        'in vec3 p;in vec3 n;out vec4 frag;uniform highp sampler2D atlas;uniform float team;uniform float hand;'+
        'uniform int mode;uniform vec3 primary,secondary,accent;\n#define READ(uv) texture(atlas,(uv)/2048.)\n'+
        code+'\nvoid main(){if(hand*p.z<=0.)discard;vec3 normal=normalize(n);'+
        'vec3 dye=circuitInk(p,normal,17.,team,team==2.?.1:0.,true,primary,secondary,accent);'+
        'if(mode==0)frag=vec4(dye,1.);'+
        'else if(mode==1){vec2 q=wingUV(p,team);frag=vec4(q,abs(p.z)<.685&&hand*normal.z>.06?1.:0.,1.);}'+
        'else frag=vec4(wingFilm(p,dye,team),1.);}');
    gl.linkProgram(pg);
    if(!gl.getProgramParameter(pg,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(pg));
    gl.useProgram(pg);gl.enable(gl.DEPTH_TEST);
    gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
    for(const p of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,p,gl.CLAMP_TO_EDGE);
    for(const p of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,p,gl.LINEAR);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL,gl.NONE);
    const loc=n=>gl.getUniformLocation(pg,n);
    gl.uniform1i(loc('atlas'),0);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    for(let j=0;j<2;j++){
        gl.enableVertexAttribArray(j);
        gl.vertexAttribPointer(j,3,gl.SHORT,false,12,6*j);
    }
    const decode=d=>Uint8Array.from(atob(d),t=>t.charCodeAt(0));
    function text(x,y,s,size,tone='#f6f7f8'){
        page.fillStyle=tone;
        page.font='500 '+size+'px "Segoe UI", "Microsoft YaHei", sans-serif';
        page.fillText(s,x,y);
    }
    text(38,67,'前翼端板  /  双侧印刷校样',39);
    text(38,111,'量化模型与移动端图集  ·  正交投影  ·  未加灯光  ·  每侧独立排字',21,'#9da6b2');
    text(1247,104,'ATELIER    /    WING ENDS    2026',22,'#c6cdce');
    text(886,2314,'检视方法',25);
    text(886,2374,'两侧从车外观察。字标应正常阅读，鼻尖方向相反。',21,'#bbc4c7');
    text(886,2415,'下方像素数为可读取贴图坐标的部分，扣除了折返和遮挡。',21,'#bbc4c7');
    text(886,2456,'材质反光及实际明暗请看同机位赛道对照。',21,'#bbc4c7');
    window.expose=async ({team,car,v,f,image,palette})=>{
        const atlas=await createImageBitmap(new Blob([decode(image)],{type:'image/png'}),
            {premultiplyAlpha:'none',colorSpaceConversion:'none'});
        if(atlas.width!==4096||atlas.height!==3072)throw Error(car);
        gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,atlas);
        atlas.close();
        const ids=decode(f);
        gl.bufferData(gl.ARRAY_BUFFER,decode(v),gl.STATIC_DRAW);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,ids,gl.STATIC_DRAW);
        for(const [k,c] of Object.entries(palette))gl.uniform3fv(loc(k),c.match(/../g).map(v=>parseInt(v,16)/255));
        gl.uniform1f(loc('team'),team);
        gl.uniform1f(loc('shift'),team===2?2.303:2.377);
        const left=22+(team%2)*840,y=140+Math.floor(team/2)*410;
        text(left+14,y+32,car,25);
        function pass(mode){
            const pixels=new Uint8Array(w*h*4);
            gl.uniform1i(loc('mode'),mode);
            gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
            gl.drawElements(gl.TRIANGLES,ids.byteLength/2,gl.UNSIGNED_SHORT,0);
            gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
            if(gl.getError())throw Error('draw '+car);
            return pixels;
        }
        const rows=[];
        let prev;
        for(const hand of [-1,1]){
            gl.uniform1f(loc('hand'),hand);
            const colour=pass(0),x=left+(hand===1?416:0);
            page.fillStyle='#515659';
            page.fillRect(x+6,y+55,405,216);
            page.drawImage(canvas,x+6,y+59,405,208);
            const coords=pass(1),film=pass(2);
            let active=0,paired=0,mismatch=0,dx=0,mirror=0,dy=0,descending=0,capped=0,minY=256,maxY=-1,paper=0;
            let lo=255,hi=0,matte=0,line=0,mx=0,my=0;
            for(let k=0;k<w*h;k++){
                const i=k*4;
                if(prev&&!!colour[i+3]!==!!prev[4*(k-k%w+w-1-k%w)+3])mismatch++;
                if(!colour[i+3])continue;
                active++;
                if(film[i+1]>41&&film[i+1]<135)matte++;
                const l=Math.max(colour[i],colour[i+1],colour[i+2]);
                lo=Math.min(lo,l);hi=Math.max(hi,l);
                if(team===10&&l>106){
                    // Accumulate in car space on both outer faces. gl.readPixels
                    // starts at the bottom of the 700 × 360 mm inspection window.
                    line++;
                    mx+=hand*((k%w+.5)*.7/w-.35)-2.377;
                    my+=(Math.floor(k/w)+.5)*.36/h+.052;
                }
                if(coords[i+2]<240||coords[i]<4||coords[i]>251)continue;
                paired++;
                if(l>181)paper++;
                minY=Math.min(minY,coords[i+1]);maxY=Math.max(maxY,coords[i+1]);
                if(k%w>=16&&coords[i-62]>240&&coords[i-64]>2){
                    dx++;
                    if(coords[i]<coords[i-64]+1)mirror++;
                }
                if(k>=w*16&&coords[i-w*64+2]>240&&coords[i+1]>2&&coords[i-w*64+1]<253){
                    dy++;
                    // The Haas white field extends the last unprinted
                    // row (UV .240) above the bracket. Treat any reverse
                    // or any other flat region as a registration failure.
                    if(team===8&&coords[i+1]===61&&coords[i-w*64+1]===61)capped++;
                    else if(coords[i+1]>=coords[i-w*64+1])descending++;
                }
            }
            prev=colour;
            rows.push({hand,active,paired,dx,dy,mirror,descending,capped,mismatch,minY,maxY,lo,hi,paper,matte,line,centre:line?[mx/line,my/line]:null});
            const prefix=hand===1?'Z+':'Z−';
            text(x+13,y+311,prefix+'    /    '+paired.toLocaleString('en-US')+' px',21,'#c3cbd0');
            text(x+13,y+346,'UV 方向已核对    ·    侧向可见区',17,'#9da6b2');
        }
        return {car,faces:ids.byteLength/6,sides:rows};
    };
}

(async()=>{
    const stock=path.resolve(process.argv[2]||path.join(__dirname,'../../Paddock/Resources/Track'));
    const library=path.resolve(__dirname,'../../Paddock/Resources/Track');
    const palette=JSON.parse(fs.readFileSync(path.join(library,'Atelier.json'),'utf8'));
    assert.equal(palette.length,11);
    const mesh=fs.readFileSync(path.join(stock,'Atelier.mesh'));
    const sources={mesh:sha(mesh),metal:sha(msl),glsl:sha(track),script:sha(fs.readFileSync(__filename)),inks:{}};
    const browser=await chromium.launch(require('./render-options.cjs'));
    const rows=[];
    try{
        const page=await (await browser.newContext({offline:true})).newPage();
        await page.evaluate(fixture,source);
        for(const [team,r]of palette.entries()){
            const car=r.code.replaceAll(' ','-');
            const ink=fs.readFileSync(path.join(library,car+'.png'));
            sources.inks[car]=sha(ink);
            const row=await page.evaluate(opts=>window.expose(opts),{
                team,car,image:ink.toString('base64'),palette:{primary:r.base,secondary:r.second,accent:r.trim},
                ...walls(mesh,team+1)});
            rows.push(row);
            console.log(car,row.faces,row.sides.map(t=>[t.active,t.paired,t.mirror,t.descending,t.mismatch,t.hi]));
            for(const side of row.sides){
                assert.ok(side.active>60000&&side.paired>48000&&side.paired<=side.active,car);
                assert.ok(side.maxY-side.minY>94,car+' exposure');
                if(team===10){
                    assert.ok(side.hi>=163&&side.hi<173&&side.lo<18&&side.paper===0,car+' black panel');
                    assert.ok(side.line>80&&Math.abs(side.centre[0]+2.48)<.02&&Math.abs(side.centre[1]-.166)<.006,
                        car+' lower foil '+JSON.stringify(side));
                }
                else assert.ok(side.hi-side.lo>20,car+' tonal range');
                if(team===8)assert.ok(side.capped>200&&side.capped<side.dy*.09,car+' white return');
                assert.ok(side.matte>.99*side.active,car+' roughness');
                assert.ok(side.dx>35000&&side.dy>35000,car);
                assert.ok(side.mirror===0&&side.descending===0&&side.mismatch<16,JSON.stringify(side));
                if(![4,10].includes(team))assert.ok(side.paper>500,car+' type');
            }
        }
        if(process.argv[3]){
            const folder=fs.realpathSync(path.resolve(process.argv[3]));
            assert.equal(path.basename(folder),'audit');
            const dest=path.join(folder,'WingInk.webp');
            const control=path.join(fs.realpathSync(path.resolve(folder,'../checks')),'WingInk.json');
            const encoded=await page.evaluate(()=>window.board.toDataURL('image/webp',.983));
            const picture=Buffer.from(encoded.split(',')[1],'base64');
            assert.equal(picture.toString('ascii',8,12),'WEBP');
            if(fs.existsSync(dest)){
                assert(fs.lstatSync(dest).isFile()&&fs.lstatSync(control).isFile());
                assert.equal(sha(fs.readFileSync(dest)),JSON.parse(fs.readFileSync(control,'utf8')).sha256);
            }else assert(!fs.existsSync(control));
            const report={file:'WingInk.webp',sha256:sha(picture),sources,rows};
            fs.writeFileSync(dest+'.pending',picture,{flag:'wx'});
            fs.writeFileSync(control+'.pending',JSON.stringify(report,null,1),{flag:'wx'});
            fs.renameSync(dest+'.pending',dest);
            fs.renameSync(control+'.pending',control);
        }
    }finally{await browser.close();}
    console.log('PASS',rows.length,'pairs of visible wing ends');
})().catch(e=>{console.error(e);process.exitCode=1;});
