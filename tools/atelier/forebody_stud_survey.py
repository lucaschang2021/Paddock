"""A526 local cheek registration. The nose tip is the only alignment feature."""
from pathlib import Path

import numpy as np
from forebody_photograph import cap,measure
from forebody_wall_fit import read,digest
from forebody_bridge_sight import orthographic,oblique
from forebody_stud import CODE,PILOT

HERE=Path(__file__).resolve().parent
# Native pixel centres. First point is the independent tip, not a fastener.
SIDE=[[1150.66,193.35],[1138.76,190.98],[1118.91,184.13],[1078.9,172.48]]
HIGH=[[2294.55,273.],[2283.75,277.],[2247.75,278.42],[2173.75,284.52]]
PREVIOUS=np.array([[76.,182.],[173.,202.],[365.,247.]])


def compare(work,car,part,base,layout):
    from forebody_stud import field
    study=work/'checks'
    ref=work.parent/'shared/reference'
    wheel=read(study/'WheelTrace.json')['cars'][CODE]
    cal=read(study/'WheelCamera.json')['cars'][CODE]
    hi=next(t for t in read(HERE/'support_views.json') if t['id']==car.id)
    assert wheel['offset']==1250 and hi['frame']==[830,553]
    span=cap(part).reshape(-1,3)
    old=field(base)
    before=np.array([old([s-2910.5,170.,h],[0.,-1.,0.],130.)[0]for s,h in PREVIOUS])
    after=np.array([p for p,v in layout[3:]])
    assert np.allclose(after[:,[0,2]],PILOT-[2910.5,0.])
    result=[]
    for target,eye,file in (
        (np.array(SIDE),orthographic(car,wheel,cal),wheel['file']),
        (np.array(HIGH),oblique(dict(lens=hi['lens'],size=[2700,1800],width=830)),hi['file'])):
        trace=eye[0](span)
        anchor=trace[trace[:,0].argmax()]
        def grade(points):
            uv=eye[0](points[:,[0,2,1]]*[1.,1.,-1.])
            offset=uv-target[1:]
            err=offset+(target[0]-anchor)
            return dict(x=measure(err[:,0]),y=measure(err[:,1]),raw=measure(np.linalg.norm(offset,axis=1)),
                        radius=measure(np.linalg.norm(err,axis=1)),xy=uv.tolist())
        r=dict(file=file,sha256=digest(ref/file),target=target.tolist(),offset=(anchor-target[0]).tolist(),
               before=grade(before),after=grade(after))
        print('Sight',file,r['before']['radius']['mae'],r['after']['radius']['mae'],flush=True)
        result.append(r)
    return result
