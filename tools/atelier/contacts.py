"""Test for disconnected components in a posed assembly using its display edges.

Pairs are separated by at least one bit of their integer labels. For each bit,
trace all directed edges of one subset into the other. Edges that cross a
second solid or stop just short of it make witnesses for the graph. This is a
visual contact test. It does not establish a mechanical joining method, and
small enclosed objects need separate inspection.
"""
from collections import Counter, defaultdict
from pathlib import Path
import json
from hashlib import sha256
from argparse import ArgumentParser

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from assembly import shared,specific,offset
from grid import GRID
from edition import TRACK, ASSETS
from sculpt import part_mesh


def points(car,parts):
    vertices,faces,index=[],[],[]
    cursor=0
    for i,p in enumerate(parts):
        v,f=part_mesh(p)
        v[:,0]+=offset(car,p.group)
        vertices.append(v)
        faces.append(f+cursor)
        index.append(np.full(len(f),i,'i'))
        cursor+=len(v)
    return np.concatenate(vertices).astype('f'),np.concatenate(faces).astype('i'),np.concatenate(index)


def contacts(v,f,tag,margin=.12):
    n=tag.max()+1
    # Catch the crease of one face on its mate as well as a narrow visible
    # gap, without bias from the tessellation density of the larger object.
    p=v[:,:3].copy()
    edges=f[:,[0,1,1,2,2,0]].reshape(-1,2)
    sel=edges[:,0]<edges[:,1]
    edges=edges[sel]
    labels=np.repeat(tag,3)[sel]
    result=np.zeros((n,n),bool)
    # An earlier hit can hide a second intersecting part farther down
    # the same edge (for example a pitot tube, its tip and support mast).
    # Repartition by connected components until no more edges bridge them.
    cluster=np.arange(n)
    groups=n
    while groups>1:
        for bit in range(int(groups-1).bit_length()):
            for flag in (0,1):
                target=((cluster[tag]>>bit)&1)==flag
                probes=((cluster[labels]>>bit)&1)!=flag
                scene=EmbreeScene()
                mesh=TriangleMesh(scene,p,f[target])
                e=edges[probes]
                diff=p[e[:,1]]-p[e[:,0]]
                length=np.maximum(np.linalg.norm(diff,axis=1),1e-8)
                d=diff/length[:,None]
                origins=p[e[:,0]]-d*margin
                hit=scene.run(origins,d,output=1)
                ok=(hit['primID']>=0)&(hit['tfar']<=length+2*margin)
                ids=tag[target][hit['primID'][ok]]
                result[labels[probes][ok],ids]=True
                del scene,mesh
        remaining,cluster=connected_components(coo_matrix(result),directed=False)
        if remaining==groups:
            break
        groups=remaining
    return result|result.T


def inspect(car,margin):
    parts=shared()+specific(car)
    v,f,idx=points(car,parts)
    adjacency=contacts(v,f,idx,margin)
    n,labels=connected_components(coo_matrix(adjacency),directed=False)
    body=int(labels[next(i for i,p in enumerate(parts) if p.name=='Survival cell and nose')])
    counts=Counter()
    keys=defaultdict(list)
    for i,p in enumerate(parts):
        counts[p.name]+=1
        if labels[i]!=body:
            keys[int(labels[i])].append(f'{p.name} {counts[p.name]:02d}')
    result=dict(code=car.code,parts=len(parts),componentCount=n,
                connected=int(sum(labels==body)),witnesses=int(adjacency.sum()//2),
                unlinked=list(keys.values()))
    print(car.code,result['connected'],'/',len(parts),flush=True)
    if keys:
        print(result['unlinked'],flush=True)
    return result


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    args=parser.parse_args()
    if not TRACK:
        parser.error('Set ATELIER_SERIES=track to check the loaded circuit models.')
    margin=.12
    items=[inspect(car,margin) for car in GRID]
    report=dict(mesh=sha256((ASSETS/'Atelier.mesh').read_bytes()).hexdigest(),
                extensionMM=margin,parts=sum(item['parts'] for item in items),cars=items)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    assert all(item['componentCount']==1 for item in items)
