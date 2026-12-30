"""Side profile of the joint between the nose, upright and wing, in reference pixels."""
import os,json
from pathlib import Path
from argparse import ArgumentParser
os.environ.setdefault('ATELIER_SERIES','track')
import numpy as np
from PIL import Image
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from forebody_checks import placed,skin,GRID
from forebody_sight import VIEWS,side_lens,_source


def aperture(c,parts,path,show=False):
    pose=VIEWS[c.id]
    uv,o,back,k=side_lens(c,pose)
    info=json.loads((Path(__file__).parents[2]/'assets_ref/index.json').read_bytes())['teams'][c.id]['profile']
    im=Image.open(path/info['file']).convert('RGB')
    w,h=info['frame']
    raw=np.array(im)[h*(info['row']-1):h*info['row']]
    pts,faces,groups,names=[],[],[],[]
    cnt=0
    for p,f,g,material,name in _source(c,parts,(-3200,-1900)):
        faces.append(f+cnt)
        groups.append(np.full(len(f),len(names),np.int32))
        names.append(name)
        pts.append(p)
        cnt+=len(p)
    tag=np.concatenate(groups)
    scene=EmbreeScene()
    model=TriangleMesh(scene,np.vstack(pts).astype('f'),np.vstack(faces).astype('i'))
    x0=int(np.max(np.vstack(pts)@uv[0]+o[0]))
    x1=min(w-1,x0+5)
    x0=x1-122
    y0=max(0,int(h-120))
    yy,xx=np.mgrid[y0:h,x0:x1]
    xy=np.column_stack([xx.ravel(),yy.ravel()])+.5
    base=(xy-o)@uv/k**2
    eye=base+back*3200
    trace=scene.run(eye.astype('f'),np.tile(-back,(len(xy),1)).astype('f'),output=1)
    ok=trace['primID']>=0
    tags=np.full(len(xy),'',object)
    tags[ok]=np.array(names)[tag[trace['primID'][ok]]]
    tags=tags.reshape(xx.shape)
    light=raw.max(-1)
    spans=[]
    for j,x in enumerate(xx[0]):
        shell=yy[tags[:,j]=='Survival cell and nose',j]
        if len(shell)<3:continue
        after=int(shell[-1]+1)
        if after>=h or tags[after-y0,j]:continue
        near=np.flatnonzero(tags[after-y0:,j]!='')
        if len(near)==0:continue
        end=after+int(near[0])
        if end-after<2 or end-after>32:continue
        vals=light[after:end,x]
        spans.append([int(x),after,end,int(np.sum(vals<71)),int(np.median(vals)),str(tags[end-y0,j])])
    if show:
        print('parts',sorted(set(tags.ravel())))
    print(c.code,'pixels',sum(s[2]-s[1] for s in spans),'dark',sum(s[3] for s in spans),*(s[:5] for s in spans[::max(1,len(spans)//3)]),flush=True)
    return spans


def main():
    p=ArgumentParser()
    p.add_argument('reference',type=Path)
    p.add_argument('report',type=Path)
    p.add_argument('--edition',default='volume')
    p.add_argument('--cars',nargs='+')
    p.add_argument('--list',action='store_true')
    a=p.parse_args()
    rec={}
    for c in GRID:
        if a.cars and c.id not in a.cars:continue
        rec[c.id]=aperture(c,placed(c,a.edition),a.reference,a.list)
    a.report.write_text(json.dumps(rec,indent=1),encoding='utf8')


if __name__=='__main__':main()
