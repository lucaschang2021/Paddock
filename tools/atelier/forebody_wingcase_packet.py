"""Send a removable pair of STEP parts without duplicating the parent car."""
from pathlib import Path
import io
import json
import sys

import numpy as np

if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))

from forebody_wall_fit import read,setup,digest


def packet(root,code='FW48'):
    if code=='FW48':
        from forebody_wingcase_fit import CODE,TAG,KIT,verify
    else:
        from forebody_vc_case_fit import CODE,TAG,KIT,verify
    assert code==CODE
    from forebody_machine import CARS
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_checks import number
    path=root/'Checks'/(CODE+'-'+TAG+'.json')
    doc=verify(root,read(path))
    car=CARS[CODE]
    bodies=reimport(root/doc['file'],car,doc['items'],**KIT)
    jobs=[]
    slots={}
    for r in doc['items']:
        i=r['local']
        report,(p,f,n,_)=finish(bodies[i],False)
        assert report['triangles']==r['mesh']['triangles'] and report['fallbackCount']==0
        for key,items in zip('vfn',(p,f,n),strict=True):
            slots[str(r['id'])+key]=items
        jobs.append(dict(report,net=r['net'],part=r['part'],id=r['id']))
    return json.loads(json.dumps(dict(code=CODE,author=digest(Path(__file__)),jobs=jobs,
                     source=doc['sha256'],checks=digest(path)),default=number,allow_nan=False)),slots


if __name__=='__main__':
    assert __debug__
    base=Path(sys.argv[1]).resolve()
    setup(base)
    result,arrays=packet(base,sys.argv[2])
    stream=io.BytesIO()
    np.savez(stream,manifest=np.frombuffer(json.dumps(result,allow_nan=False).encode(),dtype='u1'),**arrays)
    sys.stdout.buffer.write(stream.getvalue())
