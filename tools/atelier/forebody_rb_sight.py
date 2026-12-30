"""RB22 downwash witness. Use the existing ORACLE die as a surface gauge.

Compare its isolated silhouette from three independently registered views.
The same planar registration (x, height) and die are used on both models.
Shade, fineness of the type, camera uncertainty and date-specific markings
remain visible in the Cycles contact sheet. The mask does not assess them.
"""
import json
from pathlib import Path

import numpy as np
from sculpt import part_mesh
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from forebody_bridge_sight import cameras,orthographic,oblique
from PIL import Image,ImageDraw
from press import source
DIE=np.array(source('oracle','ffffff').getchannel('A'))
STUDY={
    'Side': ((401,116,240,102),[(7,68),(145,40),(218,23),(226,50),(122,78),(12,101)],90),
    'China': ((1080,1028,620,175),[(45,35),(135,38),(305,58),(414,56),(594,30),(614,89),(474,137),(355,143),(230,127),(171,124),(61,97)],107),
    'Bahrain': ((822,822,461,133),[(44,48),(184,52),(290,44),(439,20),(444,84),(327,115),(135,126),(50,110)],96)}


def rigs(study,ref,car):
    scale=1.
    wh,fitted,opp=cameras(study,ref,car.code)
    views=json.loads(Path(__file__).with_name('support_views.json').read_bytes())
    view,=[x for x in views if x['id']==car.id]
    assert view['file']=='gp-redbull-7.webp' and wh['offset']==0
    rig=[orthographic(car,wh,fitted),oblique(dict(view,size=[3200,1800],width=830)),oblique(opp)]
    refs=[wh,view,opp];items=[]
    for (tag,(rect,poly,cut)),row,(_,emit) in zip(STUDY.items(),refs,rig):
        x,y,w,h=rect
        with Image.open(ref/row['file']) as im:
            picture=im.crop((x,y,x+w,y+h)).convert('RGB')
        zone=Image.new('L',(w,h),0)
        ImageDraw.Draw(zone).polygon(poly,255)
        p=np.array(picture)
        label=(np.min(p,axis=2)>cut)&(np.array(zone)>0)
        nx,ny=round(w*scale),round(h*scale)
        if (nx,ny)!=(w,h):
            label=np.array(Image.fromarray(label).resize((nx,ny),Image.Resampling.NEAREST))
        u,v=np.meshgrid(x+(np.arange(nx)+.5)*w/nx,y+(np.arange(ny)+.5)*h/ny)
        origins,directions=emit(np.c_[u.ravel(),v.ravel()])
        o=np.ascontiguousarray(origins*.001,'f');d=np.ascontiguousarray(directions,'f')
        depth=1.e5
        items.append((tag,label,o,d,depth))
    return items


def oracle(shell,views):
    v,f=part_mesh(shell)
    sc=EmbreeScene()
    tri=TriangleMesh(sc,(v[:,:3]*.001).astype('f'),f.astype('i'))
    angle=np.deg2rad(13.);c,s=np.cos(angle),np.sin(angle)
    for tag,mask,o,d,depth in views:
        hit=sc.run(o,d,output=1)
        ids,=np.where((hit['primID']>=0)&(hit['tfar']<depth))
        xyz=(o[ids]+d[ids]*hit['tfar'][ids,None])*1000
        x=xyz[:,0]-167.;h=xyz[:,1]-385.
        u=.5+(-x*c+h*s)/1008
        v=.5-(x*s+h*c)/137.
        k=(u>=0)&(u<1)&(v>=0)&(v<1)&(xyz[:,2]<-317.)
        ink=np.zeros(mask.size,bool)
        ink[ids[k]]=DIE[(v[k]*DIE.shape[0]).astype(int),(u[k]*DIE.shape[1]).astype(int)]>=128
        ink=ink.reshape(mask.shape)
        yield tag,ink,mask


def wordstat(ink,mask):
    xy=np.array(np.where(ink)).T;xy0=np.array(np.where(mask)).T
    return np.round([np.sum(ink&mask)/np.sum(ink|mask),len(xy)/len(xy0),*(xy.mean(0)-xy0.mean(0))],3).tolist()


def survey(car, old, new, study, ref):
    views=rigs(study,ref,car)
    report={}
    for stage,piece in [('before',old),('after',new)]:
        report[stage]={tag:wordstat(image,mask) for tag,image,mask in oracle(piece,views)}
    return report
