"""Separate A526 wing thickness and fore/aft registration from the nose cap.

Use two wheel/halo cameras and the neighbouring fits without changing them.
Measure the exposed main plane relative to its own foremost pixel. Report
absolute positions separately so a better shape cannot hide translation.
Bahrain high view is a visual control (shadow and leading edge coalesce).
"""
from pathlib import Path
import numpy as np
from PIL import Image
from forebody_photograph import measure
from forebody_wall_fit import read,digest
from forebody_bridge_sight import orthographic,oblique
from forebody_spoon import CODE,PLANE
from forebody_web_survey import SITES,assess as gates


def read_lead(ref,guide):
    """Pick the two exposed lips, using native pixel centres at fixed columns."""
    import alpine_probe as a
    with Image.open(ref/guide['file']) as im:
        red=np.asarray(im)[:,:,0]
    tip=max(a.peak(red[y],3095,3110,1.15)for y in range(1530,1540))
    leading=max(a.peak(red[y],3082,3096,.9)for y in range(1610,1627))
    xs=[3055,3060,3065,3070,3075,3080,3085,3087]
    edges=[[a.peak(red[:,x],1590,1617,1.15,-1),a.peak(red[:,x],1622,1640,1.)] for x in xs]
    return dict(xs=np.array(xs)+.5,tip=tip,leading=leading,edges=np.array(edges))


def side_lead(ref,wheel):
    import alpine_probe as a
    with Image.open(ref/wheel['file']) as im:
        blue=np.asarray(im)[wheel['offset']:,:,2]
    assert wheel['offset']==1250 and blue.shape[1]==1200
    xs=np.arange(1143,1150)
    tip=max(a.peak(blue[y],1148,1155,.83) for y in range(192,196))
    leading=a.peak(blue[213],1149,1155,.77,-1)
    edges=[[a.peak(blue[:,x],209,214,.58),a.peak(blue[:,x],217,222,.6)] for x in xs]
    return dict(xs=xs+.5,tip=tip,leading=leading,edges=np.array(edges))


def trace(view,plane,nose,target):
    from sculpt import part_mesh
    from forebody_mounted_outline import contour
    project=view[0]
    solid,idx=part_mesh(plane)
    uv=project(solid[:,:3].astype(float))
    head=project(part_mesh(nose)[0][:,:3].astype(float))
    front=head[:,0].max()
    lead=uv[:,0].max()
    xs=lead+target['xs']-target['leading']
    assert np.all(xs<lead)
    _,out=contour(uv[idx.reshape(-1,3)],int(lead)-85,int(lead),xs)
    measured=np.array([out[x]for x in xs])
    error=measured-target['edges']
    assert np.isfinite(error).all()
    return dict(tipX=front,frontX=lead,dx=lead-target['leading'],setback=front-lead,
                gapError=(front-lead)-(target['tip']-target['leading']),
                upper=measure(error[:,0]),lower=measure(error[:,1]),
                thickness=measure(error[:,1]-error[:,0]),midline=measure(error.mean(axis=1)))


def assess(car,datum,before,after,work):
    study=work/'checks'
    ref=work.parent/'shared/reference'
    wheel=read(study/'WheelTrace.json')['cars'][CODE]
    cam=read(study/'WheelCamera.json')['cars'][CODE]
    guide=read(study/'DatumSurvey.json')['oblique']
    # The retained web is still checked for newly exposed slivers.
    rows=gates(car,datum,after,work)
    probes=[]
    for target,views,file in [
        (side_lead(ref,wheel),[orthographic(car,wheel,cam)],wheel['file']),
        (read_lead(ref,guide),[oblique(dict(lens=p['pose'],size=guide['size'],width=512))
                               for p in guide['views']],guide['file'])]:
        assert file==SITES[len(probes)][0]
        pairs=[dict(before=trace(v,before[PLANE],before[0],target),
                    after=trace(v,after[PLANE],after[0],target))for v in views]
        record=dict(file=file,sha256=digest(ref/file),xs=target['xs'].tolist(),
                    edges=target['edges'].tolist(),tipX=target['tip'],frontX=target['leading'],
                    setback=target['tip']-target['leading'],cameras=pairs)
        print(file,'Setback, error and depth MAE',
              [[round(z[k],3) for k in ('setback','gapError')]+[z['thickness']['mae']]
               for z in pairs[0].values()],flush=True)
        probes.append(record)
    return dict(wing=probes,web=rows)
