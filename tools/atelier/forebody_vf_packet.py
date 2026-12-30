"""Triangulate the two installed front lips from their reopened STEP solids."""
from pathlib import Path
import sys,io,json
import numpy as np
from forebody_vf_fit import verify, TOOL, NAME, read, digest, reimport
from forebody_arch import CARS
from forebody_liner_packet import surface


def transfer(root,code):
    manifest=root/'Checks'/(code+'-Apron.json')
    row=read(manifest)
    verify(row,root)
    solids=reimport(root/row['file'],CARS[code],row['items'],**TOOL)
    plan=dict(code=code,source=row['sha256'],checks=digest(manifest),
              shift=-CARS[code].front*.001,script=digest(Path(__file__)),jobs=[],resin=row['resin'])
    pack={}
    for q in row['items']:
        key=q['id']
        rec,(v,f,n,_),_=surface(solids[q['local']],NAME)
        assert not rec['section'] and abs(rec['exact']/q['volume']-1.)<.0000021
        rec.update(id=key,part=NAME,group=q['group'],title=q['title'],net=q['net'])
        plan['jobs'].append(rec)
        for column,a in zip('vfn',(v,f,n),strict=True):pack[str(key)+column]=a
    pack['manifest']=np.frombuffer(json.dumps(plan,allow_nan=False).encode(),dtype='u1')
    return plan,pack


if __name__=='__main__':
    assert __debug__
    root=Path(sys.argv[1])
    for code in sys.argv[2:]:
        if code not in CARS:continue
        doc,data=transfer(root,code)
        if '--inspect'in sys.argv:
            print('Panels',code,[(a['triangles'],a['fallbackCount'],round(a['error'],6))for a in doc['jobs']],flush=True)
        else:
            assert len(sys.argv)==3
            buf=io.BytesIO()
            np.savez(buf,**data)
            sys.stdout.buffer.write(buf.getvalue())
