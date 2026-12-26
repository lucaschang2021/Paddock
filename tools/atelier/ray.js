// Walk only one car's three trees. Expand face references from the existing
// fixed-point vertex buffer, so the CPU and the renderer share one geometry.
function rayStore(gl,source,mesh,parts,signature,lights,lightOffsets){
    const header=new Uint32Array(source,0,4),count=parts.length+1,width=2048;
    if(header[0]!==0x31525642||header[1]!==1||header[2]!==count||header[3]!==width||
       !new Uint8Array(source,16,32).every((n,i)=>n===signature[i]))throw Error('反射光线数据与车模不匹配');
    let end=48+count*16;
    const trees=Array.from({length:count},(_,i)=>{
        const item=new Uint32Array(source,48+i*16,4);
        const [offset,size,texels,n]=item;
        if(offset!==end||!n||n>parts[Math.max(0,i-1)][2]/3||texels<=n*3||
           texels>7*n||size!==(texels-3*n)*8+4*n||offset+size>source.byteLength)
            throw Error('光线索引无效');
        end+=size;
        return item;
    });
    if(end!==source.byteLength)throw Error('光线数据长度无效');
    const shared=trees[0][2]+trees[1][2];
    // A leaf references one face record in the suffix of this texture.
    // Each face records the three vertex addresses. Each indexed vertex
    // has a signed normal + visibility and four baked light integrals.
    // Keep data for shared trees resident when choosing a different car.
    const tail=(items,k)=>Math.max(...items.slice(2).map(t=>t[k]));
    const align=n=>Math.ceil(n/width)*width;
    const faceBase=align(shared+tail(trees,2)),fixedFaces=trees[0][3]+trees[1][3];
    const verticesAt=align(faceBase+fixedFaces+tail(trees,3));
    const countMax=parts[0][1]+Math.max(...parts.slice(1).map(p=>p[1]));
    const rows=Math.ceil((verticesAt+countMax*2)/width);
    // 21-bit index into vertex pairs. Row and negative axle-row codes must
    // also remain exact in the half-float buffer used for reflected hits.
    if(rows>2048)throw Error('反射材质索引超出范围');
    const packet=new Int16Array(width*rows*4);
    const short=new Int16Array(source),word=new Uint32Array(source);
    function expand(tree,next,offsetX=0){
        const [start,bytes,slots]=trees[tree];
        const [offset,count,len,stride]=parts[Math.max(0,tree-1)];
        const vertices=new Int16Array(mesh,offset,count*8);
        const faces=new (stride===2?Uint16Array:Uint32Array)(mesh,offset+count*16,len);
        const stop=(start+bytes)/2,limit=(next+slots)*4;
        let i=start/2,o=next*4;
        let faceSlot=faceBase+(tree===0?0:tree===1?trees[0][3]:fixedFaces);
        const base=verticesAt/2+(tree>1?parts[0][1]:0);
        while(i<stop){
            const n=short[i+7];
            if(n<0){
                const jump=short[i+3]+(-1-n)*32768;
                if(jump<6||o+4*jump>limit)throw Error('光线分支超出范围');
            }
            if(!n||n>7||i+8+Math.max(0,n)*2>stop)throw Error('光线分组无效');
            for(let c=0;c<8;c++)packet[o++]=short[i++];
            for(let leaf=0;leaf<n;leaf++){
                let face=word[i>>1]*3;i+=2;
                if(face+2>=len)throw Error('三角面索引无效');
                const row=faceSlot*4;
                let high=0;
                for(let j=0;j<3;j++){
                    const id=faces[face++],v=id*8;
                    const attr=id+base;
                    packet[row+j]=attr&65535;
                    high|=(attr>>16)<<(5*j);
                    if(v>=vertices.length)throw Error('顶点索引无效');
                    const group=vertices[v+6]>>5;
                    packet[o++]=vertices[v]+(group===8||group===9?offsetX:0);
                    packet[o++]=vertices[v+1];
                    packet[o++]=vertices[v+2];
                    packet[o++]=j===0?vertices[v+6]:j===1?faceSlot%width:Math.floor(faceSlot/width);
                }
                packet[row+3]=high;
                faceSlot++;
            }
        }
        if(o!==limit)throw Error('光线结构无效');
        return o/4;
    }
    expand(1,expand(0,0));
    function illuminate(index){
        const light=new Uint8Array(lights,lightOffsets[index]);
        let o=verticesAt*4,l=0;
        for(const part of [0,index+1]){
            const [offset,n]=parts[part],verts=new Int16Array(mesh,offset,n*8);
            for(let v=0;v<verts.length;v+=8){
                packet[o++]=verts[v+3];packet[o++]=verts[v+4];
                packet[o++]=verts[v+5];packet[o++]=verts[v+7];
                for(let j=0;j<4;j++)packet[o++]=light[l++];
            }
        }
        return o/4;
    }
    function transfer(first,stop){
        const row=Math.floor(first/width),end=Math.ceil(stop/width);
        if(end>row)gl.texSubImage2D(gl.TEXTURE_2D,0,0,row,width,end-row,gl.RGBA_INTEGER,gl.SHORT,
                                     packet.subarray(row*width*4,end*width*4));
    }
    // Validate the first car before replacing the currently bound ray map.
    let tex=null;
    const upload=(index,dx)=>{
        const length=expand(index+2,shared,Math.round(dx*8000));
        const lastVertex=illuminate(index);
        gl.activeTexture(gl.TEXTURE10);
        if(!tex){
            tex=gl.createTexture();
            gl.bindTexture(gl.TEXTURE_2D,tex);
            gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA16I,width,rows);
            for(const f of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,f,gl.NEAREST);
            for(const f of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,f,gl.CLAMP_TO_EDGE);
            transfer(0,shared);transfer(faceBase,faceBase+fixedFaces);
        }else gl.bindTexture(gl.TEXTURE_2D,tex);
        transfer(shared,length);
        transfer(faceBase+fixedFaces,faceBase+fixedFaces+trees[index+2][3]);
        transfer(verticesAt,lastVertex);
        gl.activeTexture(gl.TEXTURE0);
        return [trees[0][2],length];
    };
    upload.dispose=()=>{if(tex)gl.deleteTexture(tex);tex=null};
    return upload;
}
