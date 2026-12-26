'use strict';
// Double precision triangle/triangle distances, with witnesses on both skins.
// Degenerate triangles retain their edges. Interior/interior edge minima and
// segment/face intersections matter even with a fine surface triangulation.
const assert=require('node:assert/strict');
const fs=require('node:fs');

function sub(a,b){return [a[0]-b[0],a[1]-b[1],a[2]-b[2]]}
function dot(a,b){return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]}
function cross(a,b){return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]}
function add(a,d,t){return [a[0]+d[0]*t,a[1]+d[1]*t,a[2]+d[2]*t]}
function dist2(a,b){
    const x=a[0]-b[0],y=a[1]-b[1],z=a[2]-b[2];
    return x*x+y*y+z*z;
}
function segment(a,b,p){
    const u=sub(b,a),q=dot(u,u);
    const t=q<1e-24?0:dot(sub(p,a),u)/q;
    return t<=0?a:t>=1?b:add(a,u,t);
}
function inside(tri,p){
    const {n,v}=tri;
    for(let j=0;j<3;j++){
        const offset=sub(p,v[j]);
        if(dot(cross(tri.edge[j],offset),n)<0)return false;
    }
    return true;
}
function pointTriangle(p,tri){
    const {n,v,nn}=tri;
    if(nn>1e-22){
        const q=add(p,n,dot(n,sub(v[0],p))/nn);
        if(inside(tri,q))return q;
    }
    let choice=null,d2=Infinity;
    for(let k=0;k<3;k++){
        const q=segment(v[k],v[(k+1)%3],p),d=dist2(q,p);
        if(d<d2){choice=q;d2=d}
    }
    return choice;
}
function pierce(tri,line){
    const {n,nn,v}=tri;
    if(nn<1e-22)return null;
    let a=dot(n,sub(line.v[2],v[0]));
    for(let j=0;j<3;j++){
        const b=dot(n,sub(line.v[j],v[0]));
        if((a<0)!==(b<0)){
            const q=add(line.v[(j+2)%3],line.edge[(j+2)%3],a/(a-b));
            if(inside(tri,q))return q;
        }
        a=b;
    }
    return null;
}
function pair(a,b,best){
    const contact=pierce(a,b)||pierce(b,a);
    if(contact){best.d=0;best.a=best.b=contact;return}
    for(let i=0;i<3;i++){
        const x=a.v[i],u=pointTriangle(x,b),y=b.v[i],v=pointTriangle(y,a);
        const d=dist2(x,u),e=dist2(y,v);
        if(d<best.d){best.d=d;best.a=x;best.b=u}
        if(e<best.d){best.d=e;best.a=v;best.b=y}
        const l=a.edge[i];
        for(let j=0;j<3;j++){
            // Outside either segment the candidate was covered above.
            const m=b.edge[j],k=cross(l,m),kk=dot(k,k);
            if(kk<1e-26)continue;
            const q=sub(b.v[j],x),z=dot(q,k);
            if(z*z>=best.d*kk)continue;
            const s=dot(cross(q,m),k)/kk;
            if(s<=0||s>=1)continue;
            const t=dot(cross(q,l),k)/kk;
            if(t<=0||t>=1)continue;
            const p1=add(x,l,s),p2=add(b.v[j],m,t),d2=dist2(p1,p2);
            if(d2<best.d){best.d=d2;best.a=p1;best.b=p2}
        }
    }
}
function face(a,b,c){
    const e=[sub(b,a),sub(c,b),sub(a,c)],n=cross(e[0],e[1]);
    const lo=[],hi=[];
    for(let k=0;k<3;k++){
        lo[k]=Math.min(a[k],b[k],c[k]);hi[k]=Math.max(a[k],b[k],c[k]);
    }
    return {lo,hi,v:[a,b,c],edge:e,n,nn:dot(n,n)};
}
function box(faces){
    if(faces.length===1)return faces[0];
    assert(faces.length>0);
    let lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
    for(const f of faces)for(let i=0;i<3;i++){
        lo[i]=Math.min(lo[i],f.lo[i]);hi[i]=Math.max(hi[i],f.hi[i]);
    }
    const size=sub(hi,lo),axis=size.indexOf(Math.max(...size));
    faces.sort((a,b)=>(a.lo[axis]+a.hi[axis])-(b.lo[axis]+b.hi[axis]));
    const m=faces.length>>1;
    return {lo,hi,radius:dot(size,size),left:box(faces.slice(0,m)),right:box(faces.slice(m))};
}
function lower(a,b){
    let d=0;
    for(let i=0;i<3;i++){
        const h=Math.max(0,a.lo[i]-b.hi[i],b.lo[i]-a.hi[i]);
        d+=h*h;
    }
    return d;
}
function descend(a,b,best){
    if(!a.left&&!b.left){pair(a,b,best);return}
    const cut=a.left&&(!b.left||a.radius>b.radius);
    const parent=cut?a:b,other=cut?b:a;
    const l=lower(parent.left,other),r=lower(parent.right,other);
    const f=l<=r?parent.left:parent.right,s=l<=r?parent.right:parent.left;
    if(Math.min(l,r)<best.d)descend(cut?f:a,cut?b:f,best);
    if(Math.max(l,r)<best.d)descend(cut?s:a,cut?b:s,best);
}
function closest(a,b){
    const best={d:Infinity};descend(a,b,best);
    assert(Number.isFinite(best.d));
    return [Math.sqrt(best.d),...best.a,...best.b].map(v=>Number(v.toFixed(5)));
}
function test(){
    const tri=face([0,0,0],[5,0,0],[0,4,0]);
    const tests=[
        [face([1,1,2],[1,2,3],[2,1,3]),2], // vertex to face
        [face([1,-1,-2],[1,-1,2],[2,-2,1]),1], // interior to interior
        [face([5,3,0],[5,5,0],[6,4,2]),15/Math.sqrt(41)], // endpoint to edge
        [face([1,1,-1],[1,1,1],[1.5,1,2]),0],
        [face([1,1,0],[2,1,0],[2,2,0]),0],
        [face([3,-2,0],[3,2,0],[7,1,0]),0],
        [face([6,0,0],[6,0,0],[6,0,0]),1]
    ];
    for(const [t,d]of tests)for(const order of [[t,tri],[tri,t]])assert(Math.abs(closest(...order)[0]-d)<1.e-5);
    let seed=48497;
    function point(){return Array.from({length:3},()=>((seed=seed*16807%2147483647)%9999)*.0001)}
    // Compare pruned and exhaustive searches, including nearly touching groups.
    for(let r=0;r<24;r++){
        const make=h=>Array.from({length:16},()=>{
            const p=point();p[2]+=h;
            return face(p,add(p,point(),.12),add(p,point(),.12));
        });
        const a=make(0),b=make(.025*r);
        const slow=Math.min(...a.flatMap(p=>b.map(q=>closest(p,q)[0])));
        assert.equal(closest(box(a),box(b))[0],slow);
    }
}

// Slab intersections are only for the plot. Never use those lines to
// estimate a global gap. Coordinates stay relative to the front axle.
function profile(faces,at){
    const key=([x,z])=>Math.round(x*1.e6)+','+Math.round(z*1.e6);
    const links=new Map(),coords=new Map();
    function link(a,b){
        const id=key(a);
        if(!links.has(id))links.set(id,new Set());
        links.get(id).add(key(b));coords.set(id,a);
    }
    for(const f of faces){
        if(f.lo[1]>at||f.hi[1]<=at)continue;
        const hits=[];
        for(let j=0;j<3;j++){
            const a=f.v[j],b=f.v[(j+1)%3];
            if((a[1]<=at)!==(b[1]<=at)){
                const u=(at-a[1])/(b[1]-a[1]);
                hits.push([a[0]+(b[0]-a[0])*u,a[2]+(b[2]-a[2])*u]);
            }
        }
        if(hits.length!==2||key(hits[0])===key(hits[1]))continue;
        link(...hits);link(hits[1],hits[0]);
    }
    const loops=[];
    while(links.size){
        const start=links.keys().next().value;
        let a=start,prev=null;
        const trace=[];
        do{
            const next=links.get(a);
            if(!next||next.size!==2)throw Error('Non-manifold slice '+at+' at '+a);
            trace.push(coords.get(a));
            const b=Array.from(next).find(v=>v!==prev);
            links.delete(a);prev=a;a=b;
        }while(a!==start);
        // Reduce sub-pixel collinear samples for screen display only.
        trace.push(trace[0]);
        const keep=new Set([0]),parts=[[0,trace.length-1]];
        while(parts.length){
            const [i,j]=parts.pop(),a=trace[i],b=trace[j];
            const x=b[0]-a[0],z=b[1]-a[1],sq=x*x+z*z;
            let max=.015**2,k=-1;
            for(let q=i+1;q<j;q++){
                const dx=trace[q][0]-a[0],dz=trace[q][1]-a[1];
                const u=sq?Math.max(0,Math.min(1,(x*dx+z*dz)/sq)):0;
                const d=(dx-x*u)**2+(dz-z*u)**2;
                if(d>max){max=d;k=q}
            }
            if(k>=0){keep.add(k);parts.push([i,k],[k,j])}
        }
        if(keep.size>=3)loops.push(Array.from(keep).sort((a,b)=>a-b).map(i=>trace[i].map(v=>Number(v.toFixed(3)))));
    }
    return loops;
}
function unpack(text,type){
    const b=Buffer.from(text,'base64');
    return new type(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));
}
function scene(group,frame){
    const faces=[];
    for(const p of group){
        const t=p.transforms[frame];
        const v=p.xyz,ind=p.index,world=[];
        for(let i=0;i<v.length;i+=3){
            const x=v[i],y=v[i+1],z=v[i+2];
            world.push([t[0]*x+t[1]*y+t[2]*z+t[3],t[4]*x+t[5]*y+t[6]*z+t[7],t[8]*x+t[9]*y+t[10]*z+t[11]]);
        }
        for(let i=0;i<ind.length;i+=3)faces.push(face(world[ind[i]],world[ind[i+1]],world[ind[i+2]]));
    }
    return faces;
}
function audit(data){
    const {groups,pairs,sections,count}=data;
    const cache={},last={},gaps={},planes={},triangles={};
    for(const key in groups){
        triangles[key]=0;
        for(const p of groups[key]){
            p.xyz=unpack(p.xyz,Float64Array);
            p.index=unpack(p.index,Uint32Array);
            assert(p.index.length>0&&p.index.length%3===0&&p.xyz.length%3===0);
            assert(p.transforms.length===count);
            triangles[key]+=p.index.length/3;
        }
    }
    for(const pair of pairs)gaps[pair.join('-')]=[];
    for(const plane of sections)planes[plane.id]={};
    for(let frame=0;frame<count;frame++){
        const reset=new Set();
        for(const [key,objects]of Object.entries(groups)){
            const stamp=JSON.stringify(objects.map(ob=>ob.transforms[frame]));
            if(last[key]===stamp)continue;
            const faces=scene(objects,frame);
            for(const s of sections){
                if(!s.roles.includes(key))continue;
                const packet=planes[s.id];packet[key]??=[];
                packet[key].push(profile(faces,s.y));
            }
            cache[key]=box(faces);
            last[key]=stamp;
            reset.add(key);
        }
        for(const [a,b] of pairs){
            const history=gaps[a+'-'+b];
            const basis=reset.has(a)||reset.has(b)?closest(cache[a],cache[b]):history.at(-1);
            history.push(basis);
        }
    }
    for(const plane of Object.values(planes)){
        for(const path of Object.values(plane))assert([1,count].includes(path.length));
    }
    return {gaps,planes,triangles};
}
if(require.main===module){
    test();
    if(process.argv.includes('--test')){
        console.log('PASS analytic contacts and 24 exhaustive distance comparisons');
    }else{
        process.stdout.write(JSON.stringify(audit(JSON.parse(fs.readFileSync(0,'utf8')))));
    }
}
module.exports={face,box,closest};
