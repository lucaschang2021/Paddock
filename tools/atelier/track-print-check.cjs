// Proof registered pigments directly on the packed mesh, with the same
// sensor as w17_pose.py. No HDRI, illumination, AO, post or beauty filter.
'use strict';
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const art=path.resolve(__dirname,'../../Paddock/Resources/Track');
const text=f=>fs.readFileSync(path.join(__dirname,f),'utf8');
const shader=text('surface.glsl').replace(/#include "([^"]+)"/g,(_,file)=>text(file))
  .replaceAll(',TEX_ARG','').replaceAll(',TEX_PASS','').replaceAll(',IBL_ARG','').replaceAll(',IBL_PASS','');
const pose=text('w17_pose.py').match(/^TOP=\(([^)]+)\)/m)[1].split(',').map(Number);
// Use the very same camera as the full Cycles plates. No rescaled crops.
function sideViews(study=false){
 const setup=`import json,sys
from pathlib import Path
from track_projection import side_lens,lens,steered,project
import numpy as np
from closeups import closeup,orbit_distance
from grid import GRID
views={r['id']:r for r in json.loads(Path('oblique.json').read_bytes())}
cases={r['id']:r for r in json.loads(Path('bahrain.json').read_bytes())['studies']}
# Second, independent camera angles. The Ferrari crop is relative
# to the aperture centre. The Red Bull is located by its four tyres.
extra={
 'redbull':([96.6768671,64.4958340,5.4752194,22.,.189797263,528.0835548,306.940623], [861.,294.],237.),
 'ferrari':([-.81976522,1.18184956,-.79617498,190.,.436667979,464.949447,403.501399],None,144.)}
out={}
for car in GRID:
    t=cases[car.id]
    a,o,b,k=side_lens(car,t)
    record=views[car.id]
    centre,frame,back,d,scale,pixel=lens(record['lens'])
    tyres=[]
    for side in (-1,1):
        pivot,_,angle=steered(car,side)
        tyres.append([pivot[0]*.001,pivot[2]*.001,angle])
    focal=dict(shift=(pixel-[384.,216.]).tolist(),tyres=tyres,right=frame[0].tolist(),down=frame[1].tolist(),back=back.tolist(),centre=(centre*.001).tolist(),
               distance=d*.001,scale=scale*1000,offset=(pixel-record['nose']+[0.,39.]).tolist())
    if sys.argv[1]=='extra'and car.id in extra:
        pose,aim,span=extra[car.id]
        centre,frame,back,d,scale,pixel=lens(pose)
        if aim is None:aim=project(pose,np.array([[-2858.35,196.0625,0.]]))[0]
        ratio=144./span
        focal=dict(offset=((pixel-aim)*ratio).tolist(),tyres=[[0.,0.,0.],[0.,0.,0.]],
                   right=frame[0].tolist(),down=frame[1].tolist(),back=back.tolist(),
                   centre=(centre*.001).tolist(),distance=d*.001,scale=scale*1000.*ratio)
    out[car.id]=dict(focal=focal,detail=closeup(car.id),distance=orbit_distance(11),frame=t['frame'],right=[*(a[0]*1000),o[0]],down=[*(a[1]*1000),o[1]],back=b.tolist())
print(json.dumps(out))`;
 return JSON.parse(require('node:child_process').execFileSync(process.env.ATELIER_PYTHON||'python',
   ['-B','-c',setup,study?'extra':'standard'],{cwd:__dirname,encoding:'utf8'}));
}
async function proof({car,marks,inserts,shader,pose,blocks,top,side,parts,normals,hoop,far,detail,bridge,oblique,film}){
 const canvas=document.createElement('canvas');
 canvas.width=oblique?2304:bridge?1440:2400;canvas.height=oblique?1296:bridge?1080:top||detail?1500:2*side.frame[1];
 const gl=canvas.getContext('webgl2',{preserveDrawingBuffer:true,alpha:false,antialias:!parts,depth:true});
 if(!gl)throw Error('WebGL2 not available');
 const program=gl.createProgram();
 function compile(type,source){
   const part=gl.createShader(type);
   gl.shaderSource(part,'#version 300 es\nprecision highp float;\n'+source);
   gl.compileShader(part);
   if(!gl.getShaderParameter(part,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(part));
   gl.attachShader(program,part);
 }
 compile(gl.VERTEX_SHADER,`layout(location=0) in vec3 xyz;
 layout(location=1) in vec3 norm;
 layout(location=2) in float tag;
 uniform vec4 pose,geometry;
 uniform bool topView,detailView,bridgeView;
 uniform vec3 leftAxis,rightAxis;
 uniform vec4 centre,orbit;
 uniform vec4 rightRay,downRay;
 uniform vec2 size;
 uniform vec3 back;
 out vec3 P,N;
 flat out float M;
 void main(){
   float group=floor(tag/32.);
   M=mod(tag,32.);
   P=xyz/8000.;
   if(group==8.||group==9.)P.x+=geometry.x;
   N=norm/32767.;
   if(bridgeView){
     // Camera vectors use the physical car frame. Move each front wheel
     // about its upright in the image, keeping the original ink coordinates.
     vec3 q=P;
     if(group==8.||group==9.){
       vec3 axis=group==8.?leftAxis:rightAxis;
       float c=cos(axis.z),s=sin(axis.z);
       q.xz=axis.xy+mat2(c,-s,s,c)*(P.xz-axis.xy);
     }
     vec3 v=q-centre.xyz;
     float e=dot(v,back),w=1.-e/centre.w;
     vec2 xy=orbit.x*vec2(dot(v,rightRay.xyz),dot(v,downRay.xyz))+orbit.yz*w;
     // w varies considerably on the short Melbourne lens. A constant
     // -e/4 clipped MCL40 at the Gemini badge, exposing the Arrow lettering
     // through the nose. A 3.5 m sphere encloses both steered wheel sets
     // and all the bodywork. Only widen the depth interval when required.
     float radius=3.5;
     float depthRange=max(4.,radius/(1.-radius/centre.w));
     gl_Position=vec4(xy/size,-e/depthRange,w);
   }else if(detailView){
     vec3 axis=vec3(sin(orbit.x)*cos(orbit.y),sin(orbit.y),cos(orbit.x)*cos(orbit.y));
     vec3 right=vec3(cos(orbit.x),0.,-sin(orbit.x));
     vec3 up=cross(axis,right),v=P-centre.xyz;
     float depth=orbit.w-dot(axis,v);
     vec2 q=vec2(dot(right,v),dot(up,v)*1.6)*2.*orbit.w/orbit.z;
     gl_Position=vec4(q,(depth-orbit.w)*1.4,depth);
   }else if(topView){
     vec2 yz=vec2(P.y-.655,P.z-pose.y);
     float up=sin(pose.z)*yz.x-cos(pose.z)*yz.y;
     float d=cos(pose.z)*yz.x+sin(pose.z)*yz.y;
     gl_Position=vec4((P.x-pose.x)*2./pose.w,up*3.2/pose.w,-d/4.,1.);
   }else{
     vec2 uv=vec2(dot(rightRay,vec4(P,1.)),dot(downRay,vec4(P,1.)))/size;
     gl_Position=vec4(uv.x*2.-1.,1.-uv.y*2.,-dot(P,back)/4.,1.);
   }
 }`);
 compile(gl.FRAGMENT_SHADER,`in vec3 P,N;flat in float M;
 uniform vec4 settings,geometry;uniform vec3 base,second,trim;uniform vec2 rear;
 uniform highp sampler2D atlas;out vec4 color;
 #define BAKE_PIGMENT
 #define IS_TRACK (textureSize(atlas,0).x>2048)
 #define FIELD_HALF 3.0
 #define PROBE(uv,layer) vec3(0.0)
 #define READ(uv) texture(atlas,(uv)/2048.0)
 ${shader}
 void main(){
   if(M==16.)discard;
   vec3 n=normalize(N);
   // The part map preserves material ID, offset from the centreline and height.
   ${normals?'color=vec4(M/255.,.5+.5*sign(P.z)*n.z,.5+.5*n.y,1.);':parts?'color=vec4(M/255.,abs(P.z),P.y/1.2,1.);':
       'color=paint(P,n,P+n,M,1.,settings,geometry,base,second,trim,rear,0.,vec4(0.),vec4(0.),vec4(0.));'}
   ${film?`float id=circuitFinish(P,color.rgb,base,M,settings.w,settings.x,1.);
   vec3 coat=localFilm(P,color.rgb,M,settings.x,id,circuitStack(id));
   color=vec4(coat,1.);`:''}
 }`);
 gl.linkProgram(program);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
 gl.useProgram(program);
 const image=new Image();
 image.src='data:image/png;base64,'+marks;await image.decode();
 gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
 for(const [pixels,x,y] of inserts){
    const page=new Image();
    page.src='data:image/png;base64,'+pixels;
    await page.decode();
    gl.texSubImage2D(gl.TEXTURE_2D,0,x,y,gl.RGBA,gl.UNSIGNED_BYTE,page);
 }
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
 const loc=k=>gl.getUniformLocation(program,k);
 gl.uniform4f(loc('settings'),car.row,1,car.gloss/100,car.finish);
 gl.uniform4f(loc('geometry'),(3390-car.wheelbase)/1000,car.sweep/1000,0,0);
 gl.uniform2f(loc('rear'),car.wingHeight/1000,car.wingBow/1000);
 gl.uniform4f(loc('pose'),...pose);
 gl.uniform1i(loc('topView'),top);
 gl.uniform1i(loc('detailView'),detail);
 gl.uniform1i(loc('bridgeView'),bridge);
 if(bridge){
    const v=side.focal;
    if(v.distance<=3.5)throw Error('Camera inside the depth envelope');
    gl.uniform4f(loc('rightRay'),...v.right,0);
    gl.uniform4f(loc('downRay'),...v.down,0);
    gl.uniform3f(loc('back'),...v.back);
    gl.uniform4f(loc('centre'),...v.centre,v.distance);
    gl.uniform4f(loc('orbit'),v.scale,...(oblique?v.shift:v.offset),0);
    gl.uniform2f(loc('size'),...(oblique?[384,-216]:[144,-108]));
    gl.uniform3f(loc('leftAxis'),...v.tyres[0]);
    gl.uniform3f(loc('rightAxis'),...v.tyres[1]);
 }else if(detail){
    gl.uniform4f(loc('centre'),...side.detail.centre,1);
    gl.uniform4f(loc('orbit'),side.detail.yaw,side.detail.pitch,side.detail.span,side.distance);
 }else if(!top){
    gl.uniform4f(loc('rightRay'),...side.right);
    gl.uniform4f(loc('downRay'),...side.down);
    gl.uniform2f(loc('size'),...side.frame);
    gl.uniform3f(loc('back'),...side.back);
 }
 for(const k of ['base','second','trim'])gl.uniform3f(loc(k),...car[k].match(/../g).map(s=>parseInt(s,16)/255));
 gl.enable(gl.DEPTH_TEST);
 gl.clearColor(.36,.36,.36,1);
 gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
 function decode(s){
    const raw=atob(s),u=new Uint8Array(raw.length);
    for(let i=0;i<u.length;i++)u[i]=raw.charCodeAt(i);
    return u;
 }
 for(const [vb,eb,count,bytes] of blocks){
   const vao=gl.createVertexArray();gl.bindVertexArray(vao);
   gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
   gl.bufferData(gl.ARRAY_BUFFER,decode(vb),gl.STATIC_DRAW);
   gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
   gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,decode(eb),gl.STATIC_DRAW);
   for(let i=0;i<3;i++){
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i,i===2?1:3,gl.SHORT,false,16,i*6);
   }
   gl.drawElements(gl.TRIANGLES,count,bytes===2?gl.UNSIGNED_SHORT:gl.UNSIGNED_INT,0);
 }
 if(gl.getError()!==gl.NO_ERROR||gl.isContextLost())throw Error('Invalid pigment proof '+car.code);
 if(oblique&&!film&&!parts&&car.id==='mclaren'&&!inserts.length){
    // The far Arrow transfer was once visible through the clipped tip.
    // Check the black area under Gemini and the papaya speedmark in
    // front of it on the near surface. No screen-space masking in paint().
    function count(x,y,w,h,fn){
       const a=new Uint8Array(w*h*4);
       gl.readPixels(x,canvas.height-y-h,w,h,gl.RGBA,gl.UNSIGNED_BYTE,a);
       let n=0;
       for(let i=0;i<a.length;i+=4)if(fn(a[i],a[i+1],a[i+2]))n++;
       return n;
    }
    const farInk=count(516,876,74,36,(r,g,b)=>Math.min(r,g,b)>191);
    const papaya=count(350,920,121,90,(r,g,b)=>r>175&&g>65&&g<182&&b<65);
    if(farInk>6||papaya<1800)throw Error('MCL40 nose cut through ('+farInk+', '+papaya+')');
 }
 const problems=[];
 if(hoop&&!parts&&!film&&!inserts.length&&car.id==='mercedes'){
    // Both sides need the complete white inscription, including its tail.
    // The camera is a crop of the registered side sensor with a fixed scale.
    function coverage(x,y,right,bottom,min,max,span,name){
       const w=right-x,h=bottom-y,a=new Uint8Array(w*h*4);
       gl.readPixels(x,canvas.height-bottom,w,h,gl.RGBA,gl.UNSIGNED_BYTE,a);
       let ink=0,columns=0;
       for(let u=0;u<w;u++){
          let pixels=0;
          for(let v=0;v<h;v++){
             const k=(v*w+u)*4;
             if(Math.min(a[k],a[k+1],a[k+2])>160)pixels++;
          }
          if(pixels>2)columns++;
          ink+=pixels;
       }
       if(ink<min||ink>max||columns<span)problems.push(name+' ink '+ink+' in '+columns+' columns');
    }
    coverage(...(far?[1452,249,1821,435]:[635,250,983,435]),9800,11300,275,'AMD');
    coverage(...(far?[766,84,1144,296]:[1262,91,1643,302]),6270,7400,321,'CrowdStrike');
 }
 if(top&&!parts&&!film&&!inserts.length&&car.id==='mercedes'){
    // Fixed camera regression, in the submitted 2x proof. Tests run only
    // after rendering. They never feed a screen coordinate to the shader.
    const w=canvas.width,h=canvas.height;
    const pixels=new Uint8Array(w*h*4);
    gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    const at=(x,y)=>((h-1-y)*w+x)*4;
    let extra=0,letters=0,letterRows=0;
    for(let y=607;y<861;y++){
        let stripe=0,ink=0;
        for(let x=128;x<269;x++){
            const i=at(x,y),r=pixels[i],g=pixels[i+1],b=pixels[i+2];
            if(x<253&&r<46&&g>150&&b>117){
                if(x<188)extra++;
                else stripe++;
            }
            if(x>=213&&y>=648&&y<827&&Math.min(r,g,b)>164)ink++;
        }
        if(stripe<21||stripe>29)problems.push('crown '+y+' width '+stripe);
        letters+=ink;
        if(ink>=4)letterRows++;
    }
    if(extra>8||letters<1020||letterRows<105)problems.push('W17 post or inner inscription '+[extra,letters,letterRows]);
    // On the two cross strokes of the upper Signify transfer the dark
    // stem must be on the right. The earlier reflected glyph reverses it.
    for(const y of [474,522]){
        let contrast=0;
        for(let r=y-3;r<=y+3;r++)for(let x=428;x<432;x++)
            contrast+=pixels[at(x,r)+1]-pixels[at(x+16,r)+1];
        if(contrast/28<48)problems.push('Incorrect Signify orientation at row '+y);
    }
 }
 return {png:canvas.toDataURL('image/png').split(',')[1],problems};
}
async function main(){
 const target=path.resolve(process.argv[2]);
 const oblique=process.argv.includes('--oblique');
 const extra=process.argv.includes('--reference');
 assert.ok(!extra||!oblique&&!process.argv.includes('--bridge'));
 const bridge=extra||oblique||process.argv.includes('--bridge');
 const normals=process.argv.includes('--normals');
 const top=process.argv.includes('--top'),parts=normals||process.argv.includes('--parts');
 const codes=process.argv.slice(3).filter(x=>!x.startsWith('--'));
 if(extra)assert.ok(codes.length&&codes.every(code=>['RB22','SF-26'].includes(code)));
 const side=top?{}:sideViews(extra);
 const hoop=process.argv.includes('--hoop');
 const far=process.argv.includes('--other'),detail=process.argv.includes('--feature');
 assert.ok([top,far||hoop,detail,bridge].filter(Boolean).length<=1,'choose one lens');
 if(far){
    // Reflect the calibrated sensor and reverse horizontal tracking.
    // This turns the car toward screen left without mirroring the print.
    for(const camera of Object.values(side)){
       camera.back[2]*=-1;
       camera.down[2]*=-1;
       const [x,y,z,w]=camera.right;
       camera.right=[-x,-y,z,camera.frame[0]-w];
    }
 }
 if(hoop){
    // Crop in the calibrated side camera, before rasterisation, around
    // the rail and the engraved shoulder. Retain the actual ray slopes.
    for(const v of Object.values(side)){
       const z=far?.281:-.281;
       const length=Math.hypot(...v.right.slice(0,3));
       v.frame=[1200,372];
       for(const [key,half] of [['right',600],['down',186]]){
          const [a,b,c]=v[key].slice(0,3).map(t=>t*1000./length);
          v[key]=[a,b,c,half+.322*a-.737*b-z*c];
       }
    }
 }
 const cars=JSON.parse(fs.readFileSync(path.join(art,'Atelier.json'),'utf8'));
 assert.ok(codes.every(code=>cars.some(c=>c.code.replaceAll(' ','-')===code)));
 // Compare a specific staged deck to its installed parent. Missing
 // plates are legitimate only when their SHA equals the original.
 const trial=process.argv.includes('--trial');
 const film=process.argv.includes('--film');
 const stage=trial?path.resolve(target,'../pack'):art;
 const ledger=trial?JSON.parse(fs.readFileSync(path.resolve(target,'../checks/DrivePigments.json'),'utf8')):null;
 assert.ok(!(film&&parts),'choose either material values or part IDs');
 const raw=fs.readFileSync(path.join(stage,'Atelier.mesh'));
 function entry(i){
   const q=16*(i+1),get=j=>raw.readUInt32LE(q+4*j);
   const start=get(0),at=start+get(1)*16,count=get(2),bytes=get(3);
   assert.ok(at+count*bytes<=raw.length);
   return [raw.toString('base64',start,at),raw.toString('base64',at,at+bytes*count),count,bytes];
 }
 const browser=await chromium.launch({...(process.env.EDGE_PATH?{executablePath:process.env.EDGE_PATH}:{channel:'msedge'}),
   headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']});
 try{
   const ctx=await browser.newContext({offline:true});
   for(const car of cars){
      const name=car.code.replaceAll(' ','-');
      if(top&&name!=='W17')continue;
      if(codes.length&&!codes.includes(name))continue;
      const page=await ctx.newPage();
      const packed=path.join(stage,car.plate);
      const plate=fs.readFileSync(fs.existsSync(packed)?packed:path.join(art,car.plate));
      if(trial)assert.equal(require('node:crypto').createHash('sha256').update(plate).digest('hex'),ledger.cars[name].file,name);
      const marks=plate.toString('base64');
      // A draft replaces only the narrow printing plates in GPU memory.
      const inserts=[];
      if(process.argv.includes('--draft')){
         for(const [kind,x,y] of [['deck',0,1664],['wing',2560,1664]]){
            const file=path.join(target,name+'-'+kind+'-sample.png');
            if(fs.existsSync(file))inserts.push([fs.readFileSync(file).toString('base64'),x,y]);
         }
         assert.ok(inserts.length,'Missing draft printing strip for '+name);
      }
      const data=await page.evaluate(proof,{car,marks,inserts,shader,pose,top,parts,normals,hoop,far,detail,bridge,oblique,side:side[car.id],film,blocks:[entry(0),entry(car.row+1)]});
      const image=Buffer.from(data.png,'base64');
      assert.ok(image.length>(bridge||hoop?16000:parts?26000:50000));
      const registered=process.argv.includes('--registered');
      assert(!registered||oblique&&!parts&&!film);
      const output=path.join(target,name+(hoop?(far?'-hoop-far':'-hoop'):oblique?'-oblique':extra?'-reference':bridge?'-bridge':detail?'-feature':top?'-top':far?'-other':'-side')+(normals?'-normals.png':parts?'-parts.png':film?'-film.png':registered?'-register.png':'-print.png'));
      // Refuse to replace a proof belonging to a different review pass.
      if(data.problems.length){
         // A failed registration may be studied, never published.
         if(trial)fs.writeFileSync(output.replace(/\.png$/,'-review.png'),image,{flag:'wx'});
         throw Error(name+' '+data.problems.length+' discrepancies '+data.problems.slice(0,4).join(', ')+' … '+data.problems.slice(-3).join(', '));
      }
      if(trial)fs.writeFileSync(output,image,{flag:'wx'});
      else fs.writeFileSync(output,image);
      console.log(name,image.length);
      await page.close();
   }
 }finally{await browser.close()}
}
main().catch(err=>{console.error(err);process.exitCode=1});
