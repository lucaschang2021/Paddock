"""Stackless triangle hierarchies for the parked paint inspection.

Each entry has two signed RGBA16 texels (bounds plus either a forward
skip or leaf length). The file stores the original triangle IDs in each
leaf. At load time expand just the active car with its quantised mesh.
The two shared trees hold the front axle and stationary running gear
respectively. Only the first needs the wheelbase offset.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import struct
import time

import numpy as np

from grid import GRID

from edition import ASSETS
MAGIC=0x31525642
WIDTH=2048
LEAF=7


def read_block(raw,index):
    offset,count,length,stride=struct.unpack_from('<4I',raw,16*(index+1))
    vertices=np.frombuffer(raw,dtype='<i2',offset=offset,count=count*8).reshape(-1,8)
    faces=np.frombuffer(raw,dtype=f'<u{stride}',offset=offset+16*count,count=length).reshape(-1,3)
    return vertices,faces


def chunks(raw,grid=GRID):
    for index,key in enumerate(['running gear']+[c.code for c in grid]):
        v,f=read_block(raw,index)
        ids=np.where(v[f[:,0],6]%32!=16)[0].astype('<u4')
        if index==0:
            front=np.isin(v[f[ids,0],6]//32,[8,9])
            yield 'front axle',v,f,ids[front]
            ids=ids[~front]
        else:
            # Team-specific hub geometry travels with the front wheels
            # even though it is stored after the variable body modules.
            v=v.copy()
            v[np.isin(v[:,6]//32,[8,9]),0]+=(3390-grid[index-1].wheelbase)*8
        yield key,v,f,ids


def area(extent):
    x,y,z=extent.astype('int64').T
    return x*(y+z)+y*z


class Tree:
    def __init__(self,vertices,faces,selected):
        triangles=vertices[faces,:3].astype('i')
        self.lo=triangles.min(axis=1)
        self.hi=triangles.max(axis=1)
        self.mid=(self.lo+self.hi).astype('f')*.5
        self.data=bytearray()
        self.texels=0
        self.leaves=0
        self.depth=0
        self.node(selected,1)
        assert self.texels==(self.leaves*2-1)*2+3*len(selected)
        assert len(self.data)==(self.leaves*2-1)*16+4*len(selected)

    def split(self,ids):
        # Binned surface area heuristic at the large levels, exact sweeps
        # over sorted centroids nearer the leaves. Identical midpoints
        # and skinny triangles may share a box, so keep a median fallback.
        n=len(ids)
        best=np.inf
        mid=self.mid[ids]
        part=None
        lo,hi=self.lo[ids],self.hi[ids]
        if n>96:
            bins=16
            low=mid.min(axis=0)
            width=np.maximum(mid.max(axis=0)-low,1.)
            choices=np.minimum(((mid-low)*(bins/width)).astype('i'),bins-1)
            for index in choices.T:
                counts=np.bincount(index,minlength=bins)
                a=np.full((bins,3),32767,dtype='i')
                b=-a
                np.minimum.at(a,index,lo)
                np.maximum.at(b,index,hi)
                left=area(np.maximum.accumulate(b,axis=0)[:-1]-np.minimum.accumulate(a,axis=0)[:-1])
                right=area(np.maximum.accumulate(b[::-1],axis=0)[-2::-1]-
                           np.minimum.accumulate(a[::-1],axis=0)[-2::-1])
                size=counts.cumsum()[:-1]
                costs=np.where((size>0)&(size<n),left*size+right*(n-size),np.inf)
                i=int(costs.argmin())
                if costs[i]<best:
                    part=index<=i
                    best=costs[i]
            if part is not None:
                return ids[part],ids[~part]
        else:
            size=np.arange(1,n)
            # An almost equally good split into two complete leaves avoids
            # another branch and two bound reads. Keep a strongly preferred
            # spatial split even if one of its children must split again.
            pair=n<=2*LEAF
            if pair:extra=(size>LEAF)|(n-size>LEAF)
            for index in mid.T:
                order=index.argsort(kind='stable')
                a,b=lo[order],hi[order]
                left=area(np.maximum.accumulate(b,axis=0)[:-1]-np.minimum.accumulate(a,axis=0)[:-1])
                right=area(np.maximum.accumulate(b[::-1],axis=0)[-2::-1]-
                           np.minimum.accumulate(a[::-1],axis=0)[-2::-1])
                costs=left*size+right*(n-size)
                if pair:costs=costs*(8+extra)
                i=int(costs.argmin())
                if costs[i]<best:
                    part=(order,i+1)
                    best=costs[i]
            if part is not None:
                order,k=part
                return ids[order[:k]],ids[order[k:]]
        return ids[:n//2],ids[n//2:]

    def node(self,ids,depth):
        lo=self.lo[ids].min(axis=0)-1
        hi=self.hi[ids].max(axis=0)+1
        slot,here=self.texels,len(self.data)
        self.texels+=2
        self.data.extend(b'\0'*16)
        if len(ids)<=LEAF:
            self.leaves+=1
            self.depth=max(depth,self.depth)
            self.texels+=3*len(ids)
            self.data.extend(ids.tobytes())
            low,count=0,len(ids)
        else:
            a,b=self.split(ids)
            self.node(a,depth+1)
            self.node(b,depth+1)
            skip=self.texels-slot
            low,count=skip&32767,-1-(skip>>15)
        struct.pack_into('<8h',self.data,here,*lo,low,*hi,count)


def capacity(raw,records):
    # Same worst case as the Metal and WebGL consumers, including the
    # row padding between the tree, the triangle IDs and attribute pairs.
    def combined(field):
        return sum(r[field] for r in records[:2])+max(r[field] for r in records[2:])
    def align(n):
        return ((n+WIDTH-1)//WIDTH)*WIDTH
    counts=[len(read_block(raw,i)[0]) for i in range(len(records)-1)]
    start=align(align(combined('texels'))+combined('triangles'))
    return align(start+2*(counts[0]+max(counts[1:])))


def build(asset,report):
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    count=len(GRID)+2
    data=bytearray(struct.pack('<4I',MAGIC,1,count,WIDTH)+sha256(raw).digest()+bytes(count*16))
    records=[]
    for index,(key,vertices,faces,ids) in enumerate(chunks(raw)):
        start=time.monotonic()
        tree=Tree(vertices,faces,ids)
        struct.pack_into('<4I',data,48+16*index,len(data),len(tree.data),tree.texels,len(ids))
        data+=tree.data
        record=dict(block=key,texels=tree.texels,triangles=len(ids),nodes=tree.leaves*2-1,depth=tree.depth)
        records.append(record)
        print(record,round(time.monotonic()-start,2),'s',flush=True)
    required=capacity(raw,records)
    if required>WIDTH**2:
        raise ValueError(f'Ray material index requires {required//WIDTH} rows, limit {WIDTH}')
    print('Material index',required//WIDTH,'of',WIDTH,'rows',flush=True)
    asset.write_bytes(data)
    print(asset,len(data),'bytes',flush=True)
    if report:
        report.parent.mkdir(parents=True,exist_ok=True)
        info=dict(sha256=sha256(data).hexdigest(),geometry=sha256(raw).hexdigest(),trees=records)
        report.write_text(json.dumps(info,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('asset',type=Path)
    parser.add_argument('--report',type=Path)
    options=parser.parse_args()
    build(options.asset,options.report)
