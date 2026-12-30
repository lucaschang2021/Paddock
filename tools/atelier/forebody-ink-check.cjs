// Project the actual mobile draw and its ink pockets through circuitInk.
// Use the original frame twice. Blank only the atlas on the second draw.
// The difference is measured on the curved, depth-tested Halo, in pixels.
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const sha=data=>require('node:crypto').createHash('sha256').update(data).digest('hex');
const {chromium}=require('playwright-core');
const entries=['W17','SF-26','MCL40','RB22','AMR26','A526','FW48','VCARB-03','VF-26','R26','MAC-26'];
const read=f=>fs.readFileSync(path.resolve(__dirname,f),'utf8').replaceAll('\r','');
const track=read('track.glsl');
const base=read('surface.glsl').split('float card(')[0];
const glsl=track.replaceAll(',TEX_ARG','').replaceAll(',TEX_PASS','');
const msl=read('../../Paddock/UI/Atelier.metal');
for(const part of ['FRONT IMPRESSIONS','FRONT FILMS','A526 FITTED ARCH']){
    const begin='// BEGIN '+part,end='// END '+part;
    const extract=t=>t.slice(t.indexOf(begin),t.indexOf(end));
    const metal=extract(msl).replace(/,texture2d<float> atlas.*?visibilityCone/,'');
    assert(metal.length>(part==='A526 FITTED ARCH'?410:1000));
    assert.equal(metal,extract(glsl).replaceAll('vec','float').replaceAll('atan(','atan2('));
}

function block(raw,n){
    const off=16*(n+1);
    const [start,count,len,stride]=[0,4,8,12].map(k=>raw.readUInt32LE(off+k));
    assert(stride===2||stride===4);
    const ids=start+16*count;
    const out=[],map=new Map(),idx=[];
    for(let i=0;i<len;i+=3){
        const abc=[i,i+1,i+2].map(j=>start+16*raw.readUIntLE(ids+stride*j,stride));
        if(raw.readInt16LE(abc[0]+12)!==203)continue;
        if(!abc.some(p=>raw.readInt16LE(p+2)>5200&&raw.readInt16LE(p)<-1000))continue;
        for(const p of abc){
            assert.equal(raw.readInt16LE(p+12),203);
            if(!map.has(p)){
                map.set(p,map.size);
                for(let c=0;c<6;c++)out.push(raw.readInt16LE(p+2*c));
            }
            idx.push(map.get(p));
        }
    }
    assert(map.size>2000&&map.size<65536&&idx.length>10500);
    return {v:Buffer.from(new Int16Array(out).buffer).toString('base64'),
            f:Buffer.from(new Uint16Array(idx).buffer).toString('base64')};
}

function setup(input){
    const board=window.board=document.createElement('canvas');
    board.width=2060;board.height=196*11+324;
    const ctx=board.getContext('2d');
    ctx.fillStyle='#111316';ctx.fillRect(0,0,board.width,board.height);
    const canvas=document.createElement('canvas');
    const width=canvas.width=1824,height=canvas.height=348;
    const gl=canvas.getContext('webgl2',{preserveDrawingBuffer:true,antialias:false,alpha:true});
    if(!gl)throw Error('WebGL 2 unavailable');
    const pg=gl.createProgram();
    function add(type,body){
        const q=gl.createShader(type);
        gl.shaderSource(q,'#version 300 es\nprecision highp float;\nprecision highp int;\n'+body);
        gl.compileShader(q);
        if(!gl.getShaderParameter(q,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(q));
        gl.attachShader(pg,q);
    }
    add(gl.VERTEX_SHADER,
        'layout(location=0)in vec3 xyz;layout(location=1)in vec3 normal;uniform float centre;uniform vec3 profile;uniform vec2 zoom;'+
        'uniform bool detailCheck;out vec3 p;out vec3 n;void main(){p=xyz/8000.;n=normal/32767.;'+
        'if(detailCheck){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);return;}'+
        'float h=p.y-centre+.027;'+
        'gl_Position=vec4(p.z/.356,h/.067,p.x+.37,1.);'+
        'if(profile.z!=0.)gl_Position=vec4(profile.z*(p.x+profile.x)*(3200./350.)*zoom.x,'+
        '(p.y-profile.y)*(3200./174.)*zoom.y,-profile.z*p.z,1.);'+
        'if(profile.z==2.)gl_Position=vec4(-p.z/.381,(-p.x-.600)/.153,-p.y,1.);}');
    add(gl.FRAGMENT_SHADER,
        'in vec3 p;in vec3 n;out vec4 c;uniform float team;uniform bool emptySheet;'+
        'uniform vec3 primary;uniform vec3 secondary;uniform vec3 accent;uniform highp sampler2D atlas;\n#define READ(uv) (emptySheet?vec4(0.):texture(atlas,(uv)/2048.))\n'+
        input+
        '\nuniform bool detailCheck;void main(){'+
        'if(detailCheck){vec3 ink=vec3(.753,.03,.052);float j=gl_FragCoord.x;'+
        // The optical sleeves stop at the printed caps. Test mirrored
        // halves, both side walls, both caps and the driver stripe.
        'if(team==1.||team==2.||team==4.||team==5.||team==6.){'+
        'float cap=team==1.?.134:team==4.?.136:team==5.?.135:.133;'+
        'float s=j<1.?cap-.000125:j<2.?-.130:j<3.?.11:j<4.?-.11:j<5.?cap:j<6.?-cap:j<7.?.08:-.08;'+
        'vec3 q=vec3(.24,1.069,s);vec3 cam=circuitInk(q,vec3(0.,1.,0.),29.,team,0.,true,primary,secondary,accent);'+
        'float finishId=circuitFinish(q,cam,primary,29.,2.,team,1.);'+
        'c=vec4(finishId==(j<4.?17.:18.)?cam:vec3(1.,0.,1.),1.);return;}'+
        // The shoulder is printed twice. These are disjoint white strokes
        // in the registered mark. Both fall in blue in the old projection.
        'if(team==3.&&j>3.){vec3 q=j<4.?vec3(.2675,.3425,-.52):vec3(.205,.3275,.52);'+
        'if(j>5.)q.z=-q.z;vec2 p0=vec2(1901.5,815.)-rbSideFilm(q)*730.;'+
        'if(q.z>0.)p0=vec2(4096.-p0.x,p0.y+832.);vec3 a=PRINT_AT(p0).rgb;'+
        'bool pass=j<5.?min(a.r,min(a.g,a.b))>.87:max(a.r,max(a.g,a.b))<.5;'+
        'c=vec4(pass?vec3(1.,0.,1.):a,1.);return;}'+
        'if(team==3.){vec3 q=vec3(j<1.?-.5356:-.3024,.606,(j<1.||j>2.?-.37687:.37687));'+
        'c=vec4(rbShoulder(q,vec3(0.,1.,0.),vec3(.03,.076,.29),0.),1.);return;}'+
        'if(j<1.)c=vec4(vfPedestal(vec3(-.537,.641125,-.533125)),vfPedestal(vec3(-.57,.68,.53)),vfPedestal(vec3(-.549625,.641125,.533625)),1.);'+
        'else if(j<2.)c=vec4(vfReturn(vec3(-.837,.65,-.222),1.,ink),1.);'+
        'else if(j<3.)c=vec4(vfReturn(vec3(-.837,.60,-.222),1.,ink),1.);'+
        'else if(j<4.)c=vec4(vfReturn(vec3(-.525,.63,.5),2.,ink),1.);'+
        'else if(j<5.)c=vec4(vfReturn(vec3(.5,.22,.62),2.,ink),1.);'+
        'else if(j<6.)c=vec4(coverFoil(vec3(1.386,.64625,.1)),coverFoil(vec3(1.386,.64625,-.1)),coverFoil(vec3(1.385,.6125,.1)),1.);'+
        'else if(j<7.)c=vec4(vfReturn(vec3(-.529,.704,.617),2.,vec3(.04,.06,.09)),1.);'+
        'else if(j<8.)c=vec4(vfReturn(vec3(.395,.625,.368),2.,ink),1.);'+
        'else if(j<9.)c=vec4(vfReturn(vec3(-.524,.642,.274),1.,ink),1.);'+
        'else c=vec4(localFilm(vec3(-.8635,.670375,.059375),vec3(.098,.11,.145),11.,8.,8.,vec3(.0)),1.);return;}'+
        'vec3 v=normalize(n);vec3 pigment=circuitInk(p,v,11.,team,0.,true,primary,secondary,accent);'+
        'c=vec4(pigment,1.);}');
    gl.linkProgram(pg);
    if(!gl.getProgramParameter(pg,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(pg));
    gl.useProgram(pg);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LESS);
    const tex=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL,gl.NONE);
    gl.uniform1i(gl.getUniformLocation(pg,'atlas'),0);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    for(let a=0;a<2;a++){
        gl.enableVertexAttribArray(a);
        gl.vertexAttribPointer(a,3,gl.SHORT,false,12,a*6);
    }
    const decode=data=>Uint8Array.from(atob(data),c=>c.charCodeAt(0));
    window.paint=async function({v,f,atlas,centre,team,code,palette}){
        for(const [name,colour] of Object.entries(palette)){
            const triplet=colour.match(/../g).map(x=>parseInt(x,16)/255);
            gl.uniform3fv(gl.getUniformLocation(pg,name),triplet);
        }
        const img=await createImageBitmap(new Blob([decode(atlas)],{type:'image/png'}),
                              {premultiplyAlpha:'none',colorSpaceConversion:'none'});
        if(img.width!==4096||img.height!==3072)throw Error(code+' atlas');
        gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img);
        gl.uniform1f(gl.getUniformLocation(pg,'team'),team);
        gl.uniform1f(gl.getUniformLocation(pg,'centre'),centre);
        gl.bufferData(gl.ARRAY_BUFFER,decode(v),gl.STATIC_DRAW);
        const tri=decode(f);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,tri,gl.STATIC_DRAW);
        const optical=['SF-26','MCL40','AMR26','A526','FW48'].includes(code);
        if(code==='VF-26'||code==='RB22'||optical){
            // Sample the actual fragment implementations, including the bare
            // crossbar, protected stripe and symmetric W17 shoulder foil.
            const check=gl.getUniformLocation(pg,'detailCheck');
            const red=[192,8,13],paper=[232,231,228];
            const white=[241,240,236];
            // Pick a non-symmetric part of the C on both sides of the
            // shoulder. Its reflected position on the first side is blue.
            const wanted=optical?[...Array(4).fill([14,15,17]),...Array(4).fill([233,251,7])]:
                code==='RB22'?[white,white,null,...Array(3).fill([255,0,255])]:[[255,0,255],paper,red,paper,red,[134,134,0],[10,15,23],red,paper,[13,120,13]];
            const probe=new Uint8Array(4*wanted.length);
            gl.uniform1i(check,1);
            gl.viewport(0,0,wanted.length,1);
            gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
            gl.drawArrays(gl.TRIANGLES,0,3);
            gl.readPixels(0,0,wanted.length,1,gl.RGBA,gl.UNSIGNED_BYTE,probe);
            if(code==='RB22'){
                if(probe[8]>30||probe[10]<60||probe[10]>120)throw Error('Mirrored shoulder: '+probe.slice(8));
                wanted[2]=Array.from(probe.slice(8,11));
            }
            for(const [i,rgb]of wanted.entries())for(const [j,val]of [...rgb,255].entries()){
                if(Math.abs(probe[4*i+j]-val)>1)throw Error('Finish sample '+i+': '+probe.slice(i*4,i*4+4));
            }
            gl.viewport(0,0,width,height);
            gl.uniform1i(check,0);
        }
        function draw(empty){
            gl.uniform1i(gl.getUniformLocation(pg,'emptySheet'),empty);
            gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
            gl.drawElements(gl.TRIANGLES,tri.byteLength/2,gl.UNSIGNED_SHORT,0);
            const row=new Uint8Array(width*height*4);
            gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,row);
            const err=gl.getError();
            if(err)throw Error(code+' GL error '+err);
            return row;
        }
        const ref=draw(1),real=draw(0);
        const counts=[0,0,0],range=[width,-1];
        for(let i=0;i<real.length;i+=4){
            if(!real[i+3])continue;
            const x=(i/4)%width;
            const u=(x+.5-width/2)*.712/width;
            const diff=Math.max(...[0,1,2].map(c=>Math.abs(ref[i+c]-real[i+c])));
            if(diff<13)continue;
            const j=u<-.072?0:u>.072?2:1;
            counts[j]++;
            if(j===1){
                range[0]=Math.min(range[0],x);
                range[1]=Math.max(range[1],x);
            }
        }
        ctx.fillStyle=team%2?'#282e34':'#23282f';
        ctx.fillRect(0,196*team,board.width,195);
        ctx.drawImage(canvas,154,196*team+1,1021,194);
        ctx.font='bold 20px Arial,sans-serif';ctx.fillStyle='#eeeeee';
        ctx.fillText(code,32,196*team+92);
        ctx.font='13px Arial,sans-serif';ctx.fillStyle='#b1b9c0';
        ctx.fillText('HALO   /   '+String(team+1).padStart(2,'0'),32,196*team+116);
        // Two perpendicular, depth-tested profiles of the installed foot.
        // At every opaque source texel compare the blank draw to the
        // shaded transfer, so cropping or reversed type fails the check.
        const aims=[[.804,.699],[.813,.712],[.794,.706],[.875,.708],[.902,.717],
                    [.831,.694],[.854,.704],[.852,.716],[.845,.708],[.877,.718],[.746,.728]];
        const [cx,cy]=aims[team],probe=gl.getUniformLocation(pg,'profile');
        const decals={
            W17:[['nu',.804,.695,.088,.047,1561,2971,100,66]],
            MCL40:[['puma',.794,.697,.083,.045,2072,2984,140,80]],
            AMR26:[['nexgen',.888,.740,.080,.039,2722,2984,180,80],
                   ['valvoline',.916,.684,.114,.025,2072,2984,354,80,-1],
                   ['aramco',.916,.684,.095,.026,2442,2984,250,80,1]],
            A526:[['oak',.839,.704,.076,.056,2072,2984,100,80]],
            FW48:[['claude',.854,.682,.109,.025,2072,2984,332,80]],
            'MAC-26':[['cadillac',.736,.746,.056,.022,817,2769,442,142]]
        };
        const heels=[];
        const zoom=gl.getUniformLocation(pg,'zoom');
        gl.uniform2f(zoom,1,1);
        gl.viewport(0,0,700,height);
        for(const sign of [-1,1]){
            gl.uniform3f(probe,cx,cy,sign);
            const clean=draw(1),side=draw(0);
            const dx=sign<0?1240:1650,dy=196*team;
            ctx.drawImage(canvas,0,0,700,height,dx,dy+3,382,190);
            ctx.fillText(sign<0?'R':'L',dx+3,dy+24);
            for(const [id,x,y,w,h,u,v,a,b,only]of decals[code]||[]){
                if(only&&only!==sign)continue;
                const sample=document.createElement('canvas');
                sample.width=a;sample.height=b;
                const lookup=sample.getContext('2d');
                lookup.drawImage(img,u,v,a,b,0,0,a,b);
                const pixels=lookup.getImageData(0,0,a,b).data;
                // Reproject the printed rectangle at exactly one fragment per
                // source texel. This distinguishes missing art from edge loss
                // when many source texels share a 0.3125 mm display pixel.
                if(a%2||b%2||a>700||b>height)throw Error(id+' atlas size');
                gl.uniform2f(zoom,a/(3200*w),b/(3200*h));
                gl.uniform3f(probe,x,y,sign);
                const substrate=draw(1),imprint=draw(0);
                gl.uniform3f(probe,cx,cy,sign);
                gl.uniform2f(zoom,1,1);
                let ink=0,seen=0,native=0;
                for(let line=0;line<b;line++)for(let col=0;col<a;col++){
                    if(pixels[4*(line*a+col)]<152)continue;
                    // The leaping cat faces the nose on both flanks.
                    // Type, by contrast, reads left to right on either side.
                    const direction=id==='puma'?sign:1;
                    const ix=Math.floor(350+3200*(sign*(cx-x)+direction*w*((col+.5)/a-.5)));
                    const iy=Math.floor(174+3200*((y-cy)+h*(.5-(line+.5)/b)));
                    if(ix<0||ix>=700||iy<0||iy>=height)throw Error(id+' viewport');
                    const p=4*(iy*width+ix);
                    const delta=Math.max(Math.abs(clean[p]-side[p]),Math.abs(clean[p+1]-side[p+1]),
                                         Math.abs(clean[p+2]-side[p+2]));
                    ink++;
                    if(delta>10)seen++;
                    const u0=(700-a)/2+(direction>0?col:a-1-col);
                    const v0=(height-b)/2+b-1-line;
                    const t=4*(v0*width+u0);
                    if(Math.max(Math.abs(substrate[t]-imprint[t]),Math.abs(substrate[t+1]-imprint[t+1]),
                                Math.abs(substrate[t+2]-imprint[t+2]))>10)native++;
                }
                if(ink<150)throw Error(id+' too few source texels');
                heels.push({id,sign,ink,seen,native});
            }
        }
        let inside;
        if(code==='AMR26'){
            gl.viewport(0,0,868,height);
            gl.uniform3f(probe,0,0,2);
            const clean=draw(1),top=draw(0);
            let lime=0,letters=[0,0,0,0,0];
            for(let x=0;x<868;x++)for(let y=0;y<height;y++){
                const j=4*(y*width+x);
                if(!top[j+3])continue;
                if(top[j]>150&&top[j+1]>212&&top[j+2]<87)lime++;
                if(top[j]-clean[j]>102&&top[j+2]-clean[j+2]>102){
                    const v=Math.abs(x-434);
                    letters[v<=91?2:v<229?(x<434?1:3):x<434?0:4]++;
                }
            }
            inside={lime,letters};
            ctx.fillStyle='#e9ecee';ctx.font='bold 24px Arial,sans-serif';
            ctx.fillText('AMR26   /   COCKPIT',32,2297);
            ctx.font='19px Arial,sans-serif';ctx.fillStyle='#bcc7ce';
            ctx.fillText('DRIVER SIDE',32,2337);
            ctx.drawImage(canvas,0,0,868,height,377,2165,748,300);
            ctx.drawImage(canvas,214,32,440,171,1200,2165,762,296);
        }
        gl.uniform3f(probe,0,0,0);
        gl.viewport(0,0,width,height);
        img.close();
        return {code,counts,range,faces:tri.byteLength/6,heels,inside};
    };
}

function validate(rows){
    const stamps=rows.flatMap(r=>r.heels);
    // Area of the nine legible or outlined frontal impressions at 1824.
    // The Haas centre used to lose 28% of its type at the substrate cut.
    const coverage={W17:3862,'SF-26':14571,MCL40:20361,AMR26:3357,A526:4964,
                    FW48:5091,'VCARB-03':8283,'VF-26':5217,R26:7693};
    for(const {code,counts:[left,front,right],range:[x0,x1]}of rows){
        if(code==='RB22'||code==='MAC-26')assert.equal(front,0,code+' blank crest');
        else{
            assert(x0<888&&x1>935&&Math.abs(x0+x1-1823)<=5,code+' cropped crest');
            assert(Math.abs(front/coverage[code]-1)<.095,code+' partial transfer');
        }
        if(!['MAC-26','A526'].includes(code)){
            assert(left>300&&right>300,code+' missing side');
            assert(Math.min(left,right)/Math.max(left,right)>.64,code+' ink asymmetry');
        }
    }
    const rim=rows.find(r=>r.code==='AMR26').inside;
    assert(rim.lime>1600&&rim.letters.every(n=>n>300),'inboard rail lost its colour break or lettering');
    assert.equal(stamps.length,14);
    for(const {id,sign,ink,seen,native}of stamps){
        assert.equal(native,ink,id+' ink at texel centres on side '+sign);
        assert(seen>=ink*.995,id+' obscured on side '+sign+' ('+seen+'/'+ink+')');
    }
}

(async()=>{
    const library=path.resolve(__dirname,'../../Paddock/Resources/Track');
    const staged=process.argv[2]==='--staged-mesh';
    if(staged)assert.equal(path.basename(process.argv[3]),'Atelier.mesh');
    const stock=path.resolve(staged?library:process.argv[2]||library);
    const mesh=fs.readFileSync(staged?process.argv[3]:path.join(stock,'Atelier.mesh'));
    const palette=JSON.parse(fs.readFileSync(path.join(library,'Atelier.json'),'utf8'));
    assert.deepEqual(palette.map(q=>q.code.replaceAll(' ','-')),entries);
    const sources={mesh:sha(mesh),metal:sha(msl),glsl:sha(track),palettes:sha(JSON.stringify(palette)),
                   script:sha(fs.readFileSync(__filename)),inks:{}};
    const centres=Array.from(track.split('vec3 bowDatum(float team){')[1].split('}')[0]
        .matchAll(/return vec3\([^,]+,[^,]+,([0-9.]+)\); \/\/ ([^\n]+)/g),m=>[m[2],Number(m[1])]);
    assert.deepEqual(centres.map(r=>r[0]),entries);
    // Centre the inspection camera on the fitted rail. The printed
    // ellipse area and the per-texel test are unchanged.
    centres[entries.indexOf('A526')][1]+=.044;
    const browser=await chromium.launch(require('./render-options.cjs'));
    const rows=[];
    try{
        const page=await (await browser.newContext({offline:true})).newPage();
        await page.evaluate(setup,base+'\n'+glsl);
        for(const [i,[code,centre]]of centres.entries()){
            const atlas=fs.readFileSync(path.join(stock,code+'.png')).toString('base64');
            const {base:primary,second:secondary,trim:accent}=palette[i];
            sources.inks[code]=sha(Buffer.from(atlas,'base64'));
            const row=await page.evaluate(args=>window.paint(args),
                {team:i,code,centre,atlas,palette:{primary,secondary,accent},...block(mesh,i+1)});
            console.log(JSON.stringify(row));
            rows.push(row);
        }
        validate(rows);
        if(process.argv[3]&&!staged){
            const folder=fs.realpathSync(path.resolve(process.argv[3]));
            assert.equal(path.basename(folder),'audit');
            const target=path.join(folder,'ArchInk.webp');
            const data=await page.evaluate(()=>window.board.toDataURL('image/webp',.968));
            assert(data.startsWith('data:image/webp;base64,'));
            if(fs.existsSync(target)){
                assert(fs.lstatSync(target).isFile()&&fs.statSync(target).nlink===1);
                assert.equal(fs.readFileSync(target).toString('ascii',8,12),'WEBP');
            }
            const temp=target+'.pending';
            fs.writeFileSync(temp,Buffer.from(data.split(',')[1],'base64'),{flag:'wx'});
            const record=path.join(fs.realpathSync(path.resolve(folder,'../checks')),'ArchInk.json');
            if(fs.existsSync(record)){
                assert(fs.lstatSync(record).isFile()&&fs.statSync(record).nlink===1);
                assert.equal(JSON.parse(fs.readFileSync(record,'utf8')).file,'ArchInk.webp');
            }
            const receipt={file:'ArchInk.webp',sha256:sha(fs.readFileSync(temp)),sources,rows};
            fs.writeFileSync(record+'.pending',JSON.stringify(receipt,null,1),{flag:'wx'});
            fs.renameSync(temp,target);
            fs.renameSync(record+'.pending',record);
        }
    }finally{await browser.close();}
    const stamps=rows.flatMap(r=>r.heels);
    console.log('Texel coverage',stamps.reduce((n,d)=>n+d.native,0),'of',stamps.reduce((n,d)=>n+d.ink,0));
    console.log('Post coverage',stamps.reduce((n,d)=>n+d.seen,0),'of',stamps.reduce((n,d)=>n+d.ink,0));
    console.log('PASS',rows.length,'mobile arches',rows.reduce((n,r)=>n+r.faces,0),'triangles');
})().catch(e=>{console.error(e);process.exitCode=1;});
