// Offscreen pigment and linear material bake. Input files are written by glb.py.
const {chromium} = require('playwright-core');
const fs = require('node:fs');
const path = require('node:path');
const [folder,index,size,colour,finish,gloss,collection] = process.argv.slice(2);
const assets = path.resolve(__dirname,'../../Paddock/Resources',process.env.ATELIER_SERIES==='track'?'Track':'');
const source = name=>fs.readFileSync(path.join(__dirname,name),'utf8');
const base64 = file=>fs.readFileSync(file).toString('base64');
const car = JSON.parse(fs.readFileSync(path.join(assets,'Atelier.json'),'utf8'))[+index];
if (colour) Object.assign(car,{base:colour,finish:Number(finish),gloss:Number(gloss)});
const shader = source('surface.glsl')
    .replace(/#include "([^"]+)"/g,(_,file)=>source(file))
    .replaceAll(',TEX_ARG','').replaceAll(',TEX_PASS','').replaceAll(',IBL_ARG','').replaceAll(',IBL_PASS','');

async function prepare({shader,car,size,vbo,ebo,marks,rows,pad}) {
    const canvas = document.createElement('canvas');
    // Bounded texture height avoids three resident 8192-square RGBA buffers.
    const height=rows+2*pad;
    canvas.width=size;
    canvas.height=rows;
    const gl=canvas.getContext('webgl2',{antialias:false,alpha:false,preserveDrawingBuffer:true});
    if(gl){
        const caps=gl.getExtension('WEBGL_debug_renderer_info');
        globalThis.uvDevice=caps?gl.getParameter(caps.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER);
    }
    if(!gl || size>gl.getParameter(gl.MAX_TEXTURE_SIZE))throw Error('Cannot allocate UV render target');
    // Material channels are data. Quantize before the RGBA8 store so
    // D3D11 and software WebGL agree even just above a half-byte step.
    gl.disable(gl.DITHER);
    function program(vertex,fragment){
        const obj=gl.createProgram();
        for(const [kind,src] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]){
            const s=gl.createShader(kind);
            gl.shaderSource(s,'#version 300 es\nprecision highp float;\n'+src);
            gl.compileShader(s);
            if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
            gl.attachShader(obj,s);
        }
        gl.linkProgram(obj);
        if(!gl.getProgramParameter(obj,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(obj));
        return obj;
    }
    const surface=program(
        'layout(location=0) in vec3 p; layout(location=1) in vec3 n; layout(location=2) in float m;'+
        'layout(location=3) in vec2 uv; out vec3 P,N; flat out float M;'+
        'void main(){P=p;N=n;M=m;gl_Position=vec4(uv*vec2(2.,-2.)+vec2(-1.,1.),0.,1.);}',
        'in vec3 P,N; flat in float M; uniform vec4 settings,geometry; uniform vec3 base,second,trim; uniform vec2 rear;'+
        'uniform highp sampler2D atlas; uniform int linearMap; out vec4 color;\n'+
        '#define BAKE_PIGMENT\n#define IS_TRACK (textureSize(atlas,0).x>2048)\n#define FIELD_HALF 3.0\n#define PROBE(uv,layer) vec3(0.0)\n#define READ(uv) texture(atlas,(uv)/2048.0)\n'+shader+'\n'+
        'void main(){vec3 n=normalize(N); vec3 dye=paint(P,n,P+n,M,1.,settings,geometry,base,second,trim,rear,0.,vec4(0.),vec4(0.),vec4(0.)).rgb;'+
        'vec2 rm=vec2(.265,.39);if(settings.w==1.)rm=vec2(.39,.36);'+
        'if(settings.w==2.)rm=vec2(.278,.86); if(settings.w==3.)rm=vec2(.232,.65);'+
        'if(settings.w==4.)rm=vec2(.218,.77); if(settings.w==5.)rm=vec2(.126,.967);'+
        'if(max(dye.r,max(dye.g,dye.b))<.16) rm=vec2(.173,.2);'+
        'bool effect=settings.w==3.||settings.w==4.;'+
        'if(min(dye.r,min(dye.g,dye.b))>.89 && (!effect||distance(dye,base)>.018))rm=vec2(.281,.09);'+
        'if(M==5.)rm=vec2(.64,0.);if(M==27.)rm=vec2(.123,.05);if(M==28.)rm=vec2(.257,.94);'+
        'float film=effect?smoothstep(.32,.6,rm.g):1.;'+
        'if(IS_TRACK){vec3 coat=circuitLayers(P,dye,base,M,settings.w,settings.x,settings.y);'+
        'rm=coat.yz;film=coat.x;}'+
        'color=linearMap==0?vec4(dye,1.):vec4(roundEven(vec3(film,rm)*255.)/255.,1.);}');
    // Pad open chart borders in image space, preserving crisp label edges.
    const dilate=program(
        'void main(){vec2 a=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(a*2.-1.,0.,1.);}',
        'uniform highp sampler2D tex;uniform ivec2 axis;uniform int pad;out vec4 color;'+
        'void main(){ivec2 t=ivec2(gl_FragCoord.xy)+ivec2(0,pad);color=texelFetch(tex,t,0);'+
        'for(int i=1;i<=5 && color.a<.5;i++){vec4 a=texelFetch(tex,t+axis*i,0);'+
        'vec4 b=texelFetch(tex,t-axis*i,0);color=a.a>.5?a:b;}}');
    function texture(){
        const tex=gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D,tex);
        for(const p of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,p,gl.CLAMP_TO_EDGE);
        return tex;
    }
    const buffers=[0,1].map(()=>{
        const tex=texture(),fbo=gl.createFramebuffer();
        gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA8,size,height);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
        gl.bindFramebuffer(gl.FRAMEBUFFER,fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,tex,0);
        if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('Bake framebuffer incomplete');
        return {tex,fbo};
    });
    const img=new Image();
    img.src='data:image/png;base64,'+marks;
    await img.decode();
    const atlas=texture();
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
    gl.generateMipmap(gl.TEXTURE_2D);
    const decode=b64=>Uint8Array.fromBase64?Uint8Array.fromBase64(b64):Uint8Array.from(atob(b64),c=>c.charCodeAt(0));
    const faces=decode(ebo);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,faces,gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,decode(vbo),gl.STATIC_DRAW);
    for(const [i,count,start] of [[0,3,0],[1,3,12],[2,1,24],[3,2,28]]){
        gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,count,gl.FLOAT,false,36,start);
    }
    gl.useProgram(surface);
    for(const c of ['base','second','trim']){
        gl.uniform3f(gl.getUniformLocation(surface,c),...car[c].match(/../g).map(s=>parseInt(s,16)/255));
    }
    gl.uniform4f(gl.getUniformLocation(surface,'geometry'),(3390-car.wheelbase)/1000,car.sweep/1000,0,0);
    gl.uniform2f(gl.getUniformLocation(surface,'rear'),car.wingHeight/1000,car.wingBow/1000);
    globalThis.bake=(mode,linear,mix,first)=>{
        // Shift an unchanged full-size UV viewport by an integral even
        // number of rows. Mip derivatives and pixel centres are retained.
        gl.viewport(0,first+rows+pad-size,size,size);
        gl.useProgram(surface);
        const {color,recipe,gloss}=mix||{color:car.base,recipe:car.finish,gloss:car.gloss};
        gl.uniform3f(gl.getUniformLocation(surface,'base'),...color.match(/../g).map(s=>parseInt(s,16)/255));
        gl.uniform4f(gl.getUniformLocation(surface,'settings'),car.row,mode,gloss/100,recipe);
        gl.uniform1i(gl.getUniformLocation(surface,'linearMap'),linear);
        gl.bindTexture(gl.TEXTURE_2D,atlas);
        gl.bindFramebuffer(gl.FRAMEBUFFER,buffers[0].fbo);
        gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
        gl.drawElements(gl.TRIANGLES,faces.length/4,gl.UNSIGNED_INT,0);
        gl.useProgram(dilate);
        for(const axis of [0,1]){
            gl.bindTexture(gl.TEXTURE_2D,buffers[axis].tex);
            gl.bindFramebuffer(gl.FRAMEBUFFER,axis===0?buffers[1].fbo:null);
            gl.viewport(0,0,size,axis?rows:height);
            gl.uniform1i(gl.getUniformLocation(dilate,'pad'),axis?pad:0);
            gl.uniform2i(gl.getUniformLocation(dilate,'axis'),1-axis,axis);
            gl.drawArrays(gl.TRIANGLES,0,3);
        }
        const out=canvas.toDataURL('image/png').split(',')[1];
        if(gl.getError()!==gl.NO_ERROR || !out)throw Error('UV bake failed');
        return out;
    };
}

// Honour the native bake preference for the Track workshop on Windows.
// Explicit per-device choices still take precedence. Switch adapters only
// before the first band so that a material never mixes rasterizers.
async function bakeLayers(native,onReady){
    const browser=await chromium.launch({channel:process.env.ATELIER_BROWSER||'msedge',headless:true,
        args:['--disable-background-networking',...(native?
            ['--use-angle=d3d11']:['--use-angle=swiftshader','--enable-unsafe-swiftshader'])]});
    try{
        const page=await browser.newPage({offline:true});
        const rows=+process.env.ATELIER_UV_ROWS || (size>3072 ? 1024 : +size);
        if(!Number.isSafeInteger(rows)||rows<16||rows>+size||(rows%2 && rows<+size))throw Error('Invalid band height');
        // Dilate five samples beyond each band in the intermediate targets.
        const pad=rows<+size?6:0;
        await page.evaluate(prepare,{shader,car,size:+size,rows,pad,vbo:base64(path.join(folder,'vertices.bin')),
            ebo:base64(path.join(folder,'faces.bin')),marks:base64(path.join(assets,car.plate||'Insignia.png'))});
        if(native){
            const label=await page.evaluate(()=>globalThis.uvDevice);
            if(!label || !/d3d11|direct3d11/i.test(label))throw Error('Requested D3D11 device is unavailable');
            console.log('    '+label);
        }
        onReady();
        const layers=[['circuit',1],['season',0]];
        if(collection){
            const mixes=JSON.parse(collection);
            if(JSON.stringify(mixes)!==JSON.stringify(car.mixes))throw Error('Stale paint manifest');
            mixes.forEach((mix,i)=>layers.push(['mix'+(i+1),0,mix]));
        }
        for(const [name,mode,mix] of layers){
            for(const linear of [0,1]){
                const base=path.join(folder,name+(linear?'-rm':''));
                for(let first=0;first<size;first+=rows){
                    const data=await page.evaluate(args=>globalThis.bake(...args),[mode,linear,mix,first]);
                    fs.writeFileSync(base+(pad?'.band'+first:'')+'.png',Buffer.from(data,'base64'));
                }
            }
        }
    }finally{
        await browser.close();
    }
}

async function render(){
    const device=process.env.ATELIER_UV_DEVICE;
    const auto=!device && process.platform==='win32' &&
        process.env.ATELIER_SERIES==='track' && process.env.ATELIER_NATIVE_GPU==='1';
    let ready=false;
    const confirm=()=>{ ready=true; };
    try{
        await bakeLayers(auto || device==='d3d11',confirm);
    }catch(error){
        if(!auto || ready)throw error;
        console.warn('    Native setup failed, using software rendering for this car.',error.message);
        await bakeLayers(false,confirm);
    }
}
render().catch(e=>{console.error(e);process.exitCode=1;});
