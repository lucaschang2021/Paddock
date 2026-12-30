"""Check three dark returns and two measured outer rims in the registered photographs.

Compute *visible liner* silhouette IoU at the reference image scale. Rays
are occluded by the unchanged installed car including exchanger blades.
A black vane behind a hole is not counted as a piece of the inlet return.
The partial Bahrain wheel mask is excluded from both measurements.
"""
from forebody_bridge_sight import cameras, orthographic, oblique, EmbreeScene, TriangleMesh
import track_radiators_check as rc
from geometry import sample
from sculpt import part_mesh
import numpy as np

# side datum, opposite shoulder, high/front quarter and replay from Brazil
DARK={
'Side': [(666.,144.),(666.9,136.2),(669,131.6),(672.8,130.1),(692,129.4),(712,128.9),
                                    (716.2,129.),(718.7,133.),(718.4,141.),(716.2,156.),(714.2,162.),(710.,165.2),
                                    (707.,165.6),(689.,163.4),(672.,162.),(669.,160.5),(666.6,155.0)],
'Reverse': [(1791.1,1321.),(1795.6,1300.),(1800.4,1296.7),(1835.8,1290.7),(1877.4,1286.7),
                                                (1884,1289.),(1889.4,1296.),(1889.7,1300.),(1883.4,1348.),(1881.3,1355.1),
                                                (1874.4,1362.2),(1869,1364.),(1837.,1362.),(1801.1,1361.),(1794.2,1355.),(1791.,1344.)],
'Bahrain': [(1431,835),(1435,826),(1444,821),(1452,819),(1518,812),(1604,805),(1624,806),
                                                (1638,816),(1646,833),(1648,846),(1643,865),(1634,878),(1621,886),
                                                (1588,891),(1529,899),(1476,903),(1455,907),(1450,905),(1434,860)]
}
SAMPLE = dict(Side=(651,110,80,60,6.),Reverse=(1740,1260,180,135,2.),
                                                        Bahrain=(1380,765,320,240,1.))


def projection(car,study,ref):
    wh,cam,opp=cameras(study,ref,car.code)
    entry=rc.ALTERNATE[car.id];view=oblique(dict(entry,size=[2700,1800],width=entry['frame'][0]))
    return dict(Side=orthographic(car,wh,cam), Reverse=oblique(opp),Bahrain=view)


def static(raw,car,original):
    from registration import parts
    from forebody_inlet import revised
    v,f,_=parts(raw,car)
    # Recover both continuous component ranges without depending on other vehicle members.
    mask=np.ones(len(f),bool)
    for p in original:
        z,_=part_mesh(p)
        q=np.rint(z[:,:3]*8)/8.
        ids,=np.where((abs(v-q[0])<.09).all(1))
        new=np.rint(part_mesh(revised(p))[0][:,:3]*8)/8.
        assert new.shape==q.shape
        start,=[i for i in ids if i+len(q)<=len(v) and any(np.max(abs(v[i:i+len(q)]-w))<.15 for w in (q,new))]
        use=((f>=start)&(f<start+len(q))).sum(1)
        assert (0==use).sum() and (use==3).sum() and not np.isin(use,[1,2]).any()
        mask[use==3]=False
    engine=EmbreeScene()
    obj=TriangleMesh(engine,(v*.001).astype('f'),f[mask].astype('i'))
    return engine,obj


def cameras_with_car(raw,car,base,study,ref,density=1.,keys=tuple(DARK)):
    from PIL import Image,ImageDraw
    systems=projection(car,study,ref)
    engine,obj=static(raw,car,base)
    info={}
    for name in keys:
        x,y,w,h,scale=SAMPLE[name];scale*=density
        ww,hh=round(w*scale),round(h*scale)
        u,v=np.meshgrid(x+(np.arange(ww)+.5)/scale,y+(np.arange(hh)+.5)/scale)
        origin,direction=systems[name][1](np.c_[u.flatten(),v.flatten()])
        origin=np.ascontiguousarray(origin*.001,'f')
        direction=np.ascontiguousarray(direction,'f')
        reference=Image.new('L',(ww,hh),0)
        ImageDraw.Draw(reference).polygon([((a-x)*scale,(b-y)*scale)for a,b in DARK[name]],fill=255)
        subject=np.asarray(reference)>0
        active=(v<=888)|(u>1505) if name=='Bahrain' else (v>0)
        hit=engine.run(origin,direction,output=1)
        info[name]=(origin,direction,hit['tfar'],subject,active)
    return info


def illumination(pieces,cams):
    coords=[];indices=[];mats=[];j=0
    for p in pieces:
        v,f=part_mesh(p);coords.append(v[:,:3]);indices.append(f+j);mats.append(v[f[:,0],6]%32);j+=len(v)
    v=np.vstack(coords);f=np.vstack(indices);m=np.concatenate(mats)
    mesh=EmbreeScene()
    obj=TriangleMesh(mesh,(v*.001).astype('f'),f.astype('i'))
    views={}
    for name,(o,d,depth,subject,active) in cams.items():
        h=mesh.run(o,d,output=1)
        k=h['primID']
        direct=(k>=0)&(h['tfar']<depth)
        full=direct.reshape(active.shape)
        ink=(direct&(m[k]!=2)).reshape(active.shape)
        views[name]=[ink,subject,active,full]
    return views


def metrics(arr):
    image,subject,active,full=arr
    on=image&active;ref=subject&active
    # Give weight to the silhouette as well as each edge of the return.
    overlap=(on&ref).sum()/(on|ref).sum()
    gap=(ref&~full).sum()/ref.sum()
    yy,xx=np.where(on)
    return np.round([overlap,gap,on.sum()/ref.sum(),xx.mean()/image.shape[1],yy.mean()/image.shape[0]],4).tolist()


def records(pieces,cams):
    return {k:metrics(v)for k,v in illumination(pieces,cams).items()}


def rims(pieces):
    p={-1 if q.group==3 else 1:sample(q)[0][10]for q in pieces}
    main=rc.SURVEY['haas']
    alt=rc.ALTERNATE['haas']
    first=rc.fits({s:rc.project(main['lens'],lim)/.24 for s,lim in p.items()},rc.OBS['haas'],rc.TURN['haas'])
    second=rc.fits({s:rc.project(alt['lens'],lim)*(2700./alt['frame'][0])for s,lim in p.items()},rc.SECOND['haas'][1])
    return [first['meanPx'],first['peakPx'],second['meanPx'],second['peakPx']]


def survey(raw, car, base, new, study, ref):
    from forebody_inlet import IDS, CODE
    assert car.code==CODE
    pieces=[[a[i] for i in IDS] for a in (base,new)]
    cams=cameras_with_car(raw,car,pieces[0],study,ref)
    return {name:dict(liner=records(p,cams),rim=rims(p)) for name,p in zip(('before','after'),pieces)}
