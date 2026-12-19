// Generate a split-sum IBL lookup for WebGL 2 and Metal. Input: the CC0
// Studio Small 03 1k Radiance file. Asset provenance is in ATELIER.md.
const fs = require('node:fs');
const path = require('node:path');
const hash = require('node:crypto').createHash('sha256');
const file = fs.readFileSync(process.argv[2]);
if(hash.update(file).digest('hex')!=='30933d55e45f0795daf49f3cbefbe0e5ebcb821ee04fb0a2818c02ffc3938817')
    throw Error('Expected studio_small_03_1k.hdr');
const marker='-Y 512 +X 1024\n';
let cursor=file.indexOf(marker)+marker.length;
const W=1024,H=512,pi=Math.PI;
const rgb=new Float32Array(W*H*3);
const line=Buffer.alloc(4*W);
for(let y=0;y<H;y++){
    if(file.readUInt32BE(cursor)!==0x02020400)throw Error('Invalid RGBE scanline');
    cursor+=4;
    for(let c=0;c<4;c++){
        let i=c*W;
        while(i<(c+1)*W){
            const run=file[cursor++];
            if(run>128){
                line.fill(file[cursor++],i,i+run-128);i+=run-128;
            }else{
                file.copy(line,i,cursor,cursor+run);i+=run;cursor+=run;
            }
        }
    }
    for(let x=0;x<W;x++){
        const scale=2**(line[3*W+x]-136);
        for(let c=0;c<3;c++)rgb[(x+y*W)*3+c]=(line[x+c*W]+.5)*scale;
    }
}
const sources=[rgb];
for(let level=1;level<=9;level++){
    const w=W>>level,h=H>>level,output=new Float32Array(w*h*3);
    const a=sources[level-1];
    for(let y=0;y<h;y++)for(let x=0;x<w;x++)for(let c=0;c<3;c++){
        const i=(4*y*w+2*x)*3+c;
        output[3*(x+w*y)+c]=(a[i]+a[i+3]+a[i+6*w]+a[i+6*w+3])*.25;
    }
    sources.push(output);
}
const mean=sources.at(-1).reduce((a,b)=>a+b)/6;
for(let j=0;j<8;j++){
    const row=[];
    for(let i=0;i<16;i++)row.push(sources[6][3*(16*j+i)+1].toFixed(2));
    console.log(row.join(' '));
}
console.log('Mean radiance',mean,'peak',rgb.reduce((a,b)=>Math.max(a,b)));
const table=[];
function sample(x,y,z,solidAngle,weight,acc){
    const phi=Math.atan2(z,x),theta=Math.acos(Math.max(-1,Math.min(1,y)));
    const footprint=solidAngle*W*H/(2*pi*pi*Math.max(.03,Math.sin(theta)));
    const level=Math.min(9,Math.max(0,Math.round(.5*Math.log2(footprint))));
    const data=sources[level],w=W>>level,h=H>>level;
    const a=(.5+phi/(pi*2))*w-.5, b=Math.min(h-1,Math.max(0,theta/pi*h-.5));
    const u=Math.floor(a),v=Math.floor(b);
    const i0=(u+w)%w,i1=(i0+1)%w,j0=w*v,j1=w*Math.min(h-1,v+1);
    const du=a-u,dv=b-v;
    for(let c=0;c<3;c++){
        const top=data[3*(j0+i0)+c]*(1-du)+data[3*(j0+i1)+c]*du;
        const bottom=data[3*(j1+i0)+c]*(1-du)+data[3*(j1+i1)+c]*du;
        acc[c]+=weight*(top*(1-dv)+bottom*dv);
    }
}
const levels=[0,.085,.15,.226,.32,.46,.65,1];
// Use the measured radiance distribution, preserving small softboxes with
// solid-angle-dependent source filtering. For V=N the GGX half vector yields
// pdf(L) = D(H)/4 and the only residual weight is N.L.
for(let level=0;level<levels.length;level++){
    const w=W>>level,h=H>>level,a2=levels[level]**4;
    const out=Buffer.alloc(w*h*4);
    const rayCount=[0,96,224,512,1024,2048,4096,8192][level];
    const rays=[];
    let total=0;
    for(let i=0;i<rayCount;i++){
        const u=(i+.5)/rayCount, phi=i*2.399963229728653;
        const h2=(1-u)/(1+(a2-1)*u);
        const nl=2*h2-1;
        if(nl<=0)continue;
        const r=Math.sqrt(1-nl*nl);
        const pdf=a2/(4*pi*(h2*(a2-1)+1)**2);
        rays.push([Math.cos(phi)*r,nl,Math.sin(phi)*r,.58/(rayCount*pdf),nl]);
        total+=nl;
    }
    const acc=[0,0,0];
    for(let j=0;j<h;j++)for(let i=0;i<w;i++){
        const k=j*w+i;
        if(!level){
            for(let c=0;c<3;c++)acc[c]=rgb[3*k+c];
        }else{
            const phi=((i+.5)/w-.5)*pi*2,theta=(j+.5)/h*pi;
            const s=Math.sin(phi),t=Math.cos(phi),a=Math.sin(theta),b=Math.cos(theta);
            acc.fill(0);
            for(const [x,y,z,area,weight] of rays)
                sample(x*t*b+y*t*a-z*s,y*b-x*a,x*s*b+y*s*a+z*t,area,weight/total,acc);
        }
        // Log radiance. Retain the dark parts without clipping lamps to white.
        for(let c=0;c<3;c++)out[4*k+c]=Math.min(255,Math.round(255/12*Math.log2(1+16*acc[c]/mean)));
        out[4*k+3]=255;
    }
    table.push(out);
}
fs.writeFileSync(path.resolve(__dirname,'../../Paddock/Resources/Atelier.ibl'),Buffer.concat(table));
