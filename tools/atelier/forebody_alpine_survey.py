"""Three registered A526 shoulder views, in original photo pixels.

Use the same central projection for all comparisons. Report raw and local
residuals separately. Only unchanged camera landmarks set the translation.
These photos informed the fit. The residuals are not independent test data.
"""
import base64
from hashlib import sha256
from io import BytesIO
import json
from PIL import Image, ImageDraw

import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from scipy.ndimage import binary_erosion
from scipy.spatial import cKDTree
from forebody_match_photos import signs, load
# Photo guide windows plus origin. Registration uses the lens, collar or
# opposite ends of the unchanged camera housing, never the foils themselves.
MARKS=(
    ('Primary',(2050,0,2600,225),(
        ((149,978,0),(225,95)),((180,1068,109),(388,24)),
        ((180,1052,135),(425,53)),((165,986,0),(225,86))),
     (((46,74),(54,75),(80,80),(110,84),(130,88),(145,93),(157,98),
       (130,99),(102,96),(79,91),(64,87),(53,83),(48,79)),
      ((353,138),(369,136),(387,137),(410,140),(440,145),(469,150),
       (491,156),(502,160),(472,159),(457,160),(439,159),(417,155),
       (408,155),(402,162),(395,173),(392,177)))),
    ('Alternate',(1060,620,1335,770),(
        ((231,1114,-43),(183,30)),((231,1114,43),(209,46)),
        ((181,1068,-135),(173,43)),((300,1068,-135),(116,41)),
        ((149,978,0),(217,106))),
     (((50,76),(61,77),(72,77),(84,78),(93,81),(103,85),(111,90),
       (118,95),(121,97),(114,103),(99,105),(86,104),(74,102),
       (73,97),(69,91),(60,83),(55,79)),)),
    ('Wide',(930,305,1160,485),(
        ((181,1068,-135),(128,78)),((300,1068,-135),(76,84)),
        ((181,1068,135),(85,35)),((300,1068,135),(28,61))),
     (((43,136),(51,132),(59,127),(68,122),(74,119),(81,118),(87,123),
       (86,129),(79,134),(70,138),(58,141),(50,142),(46,140)),)),
)


def projection(entry):
    a,b,c,d=entry['setup']['rect']
    g=entry['rig']
    t=np.asarray(g['camera']).reshape(4,4)
    focal=(c-a)*g['lens']/g['sensor']
    centre=np.array([.5*(a+c),.5*(b+d)])-np.asarray(g['shift'])*[c-a,a-c]
    # Input: vehicle coordinates X forward-to-aft, Y vertical, Z transverse.
    turn=np.array([[1.,0.,0.],[0.,0.,1.],[0.,-1.,0.]])
    rotation=turn@t[:3,:3]
    eye=t[:3,3]@turn.T*1000.
    def project(xyz):
        q=(np.array(xyz)-eye)@rotation
        return centre+q[...,:2]/(-q[...,2:3])*[focal,-focal]
    def rays(uv):
        r=(uv-centre)/[focal,-focal]
        return np.c_[r,-np.ones(len(r))]@rotation.T
    return eye,project,rays


def pose(entry,box,anchors):
    eye,project,rays=projection(entry)
    control=np.array([p for p,q in anchors])
    photo=np.array([q for p,q in anchors])+box[:2]
    residual=photo-project(control)
    delta=np.median(residual,axis=0)
    return delta, residual, eye, rays


def geometry(items):
    verts=[]
    faces=[]
    ns=0
    edges=[]
    for v,f in items:
        verts.append(v[:,:3])
        faces.append(f.reshape(-1,3)+ns)
        ns+=len(v)
        edges.append(len(faces[-1]))
    scene=EmbreeScene()
    mesh=TriangleMesh(scene,np.ascontiguousarray(np.vstack(verts),'f'),
                     np.ascontiguousarray(np.vstack(faces),'i'))
    return scene,mesh,np.repeat(np.arange(len(edges)),edges)


def trace(entry,box,anchors,picks,geo,offset=True,s=3):
    scene,mesh,parts=geo
    shift,_,origin,rays=pose(entry,box,anchors)
    if not offset:
        shift*=0
    x0,y0,x1,y1=box
    y,x=np.mgrid[:(y1-y0)*s,:(x1-x0)*s]
    uv=(np.stack([x,y],2)+.5)/s
    d=rays(uv.reshape(-1,2)+[x0,y0]-shift)
    origin=np.broadcast_to(origin,d.shape)+d*(np.linalg.norm(origin)-1600.)
    p=scene.run(np.ascontiguousarray(origin,'f'),np.ascontiguousarray(d,'f'),output=1)['primID']
    seg=np.where(p<0,-1,parts[p]).reshape(y.shape)
    pieces=[]
    for i,pts in enumerate(picks):
        island=(seg==i)
        edge=island & ~binary_erosion(island)
        if not edge.any():
            raise ValueError((box,i))
        dist=cKDTree(uv[edge]).query(pts)[0]
        pieces.append((dist,np.r_[uv[edge].min(0),uv[edge].max(0)],island.sum()/(s*s)))
    return pieces,seg


# Display frames include some context for the visible mounting edge.
VIEWS={
    'Primary':('正面',(2010,0,2650,320),0),
    'Alternate':('仰视',(1040,595,1360,755),1),
    'Wide':('俯视',(897,309,1205,463),1),
}


def records(work):
    data=load(work/'checks/A526-RoofStudy.json')['shots']
    data['Wide']=load(work/'checks/A526-SolarStudy.json')['shots']['Wide']
    for key,box,anchors,picks in MARKS:
        shot=data[key]
        file=work.parent/'shared/reference'/shot['setup']['file']
        assert file.parent==work.parent/'shared/reference' and file.resolve()==file
        assert signs(file)==shot['setup']['sha256']
        yield key,shot,file,box,anchors,picks


def guides(work,pixels):
    result={}
    for key,shot,file,box,anchors,_ in records(work):
        title,rect,shade=VIEWS[key]
        dx,dy=pose(shot,box,anchors)[0].tolist()
        src=shot['setup']
        r=shot['rig']
        u,v,b,t=src['rect']
        assert (b-u)*r['height']==(t-v)*r['width']
        recipe={k:r[k] for k in ('camera','lens','sensor','type','span','shift','view',
                                'look','world','exposure','width','height','samples','seed')}
        # Translate the sensor only. Keep rotation, scale and object transforms.
        recipe['shift']=[r['shift'][0]-dx/(b-u),r['shift'][1]+dy/(b-u)]
        crop=Image.open(file).convert('RGB').crop(rect)
        temp=BytesIO()
        crop.save(temp,format='PNG',compress_level=3)
        raw=temp.getvalue()
        item=dict(title=title,rect=list(rect),size=list(crop.size),photo=file.name,
                  origin=src['rect'],rig=recipe,sha=src['sha256'],translation=[dx,dy],
                  shade=shade,png=sha256(raw).hexdigest())
        if pixels:
            item['bytes']=base64.b64encode(raw).decode('ascii')
        result[key]=item
    return result


def support(subject,base,box,anchors,picks):
    values,seg=trace(base,box,anchors,picks,subject)
    raw,_=trace(base,box,anchors,picks,subject,False)
    metrics=[]
    for i,((d,span,area),(e,_,_)) in enumerate(zip(values,raw,strict=True)):
        mask=Image.new('L',seg.shape[::-1])
        ImageDraw.Draw(mask).polygon([(3*x,3*y)for x,y in picks[i]],fill=1)
        q=np.asarray(mask)>0
        visible=seg==i
        metrics.append(dict(meanPx=float(d.mean()),maxPx=float(d.max()),
                            rawPx=float(e.mean()),marks=len(d),span=span.tolist(),
                            areaPx=float(area),iou=float((q&visible).sum()/(q|visible).sum())))
    return metrics


def inspect(work,old,cut,blockers):
    scenes=[geometry(parts+blockers) for parts in (old,cut)]
    output={}
    for key,shot,file,box,anchors,picks in records(work):
        shift,residual,*_=pose(shot,box,anchors)
        a,b=[support(s,shot,box,anchors,picks) for s in scenes]
        for before,after in zip(a,b,strict=True):
            assert before['marks']==after['marks']
            assert after['meanPx']<before['meanPx'] and after['iou']>before['iou'],(key,a,b)
        output[key]=dict(file=file.name,sha256=signs(file),crop=box,anchors=anchors,picks=picks,
                         translation=shift.tolist(),spread=(residual-shift).tolist(),
                         before=a,after=b)
    stats={}
    for title in ('before','after'):
        rows=[m for row in output.values() for m in row[title]]
        n=sum(m['marks'] for m in rows)
        stats[title]=dict(marks=n,**{k:sum(m[k]*m['marks'] for m in rows)/n for k in ('meanPx','rawPx')})
    assert stats['after']['rawPx']<stats['before']['rawPx']
    print('A526 shoulder residuals',stats,flush=True)
    return dict(views=output,stats=stats,subsamples=9)


if __name__=='__main__':
    import sys
    from pathlib import Path
    assert __debug__ and len(sys.argv)==3 and sys.argv[2] in ('guides','meta')
    print(json.dumps(guides(Path(sys.argv[1]).resolve(),sys.argv[2]=='guides'),allow_nan=False))
