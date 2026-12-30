"""Transport the reimported centre cover to the five Blender scenes."""
from pathlib import Path
import sys,io,json
import numpy as np
from forebody_under_fit import verify,CASE,NAME,CARS,read,digest,reimport
from forebody_joint_mesh import tessellate


def transfer(root,code):
    manifest=root/'Checks'/(code+'-Under.json')
    row=read(manifest)
    verify(row,code,root)
    q,=row['items']
    solid=reimport(root/row['file'],CARS[code],row['items'],**CASE)[q['local']]
    rec,(v,f,n,_)=tessellate(solid,NAME)
    assert rec['section']==0 and not rec['fallbackCount']and rec['error']<.002
    assert abs(rec['exact']/q['volume']-1.)<.0000021
    xyz=v+np.array(rec['origin'])
    rec.update(id=q['id'],part=NAME,group=q['group'],net=q['net'],title=q['title'],
               extent=[xyz.min(0).tolist(),xyz.max(0).tolist()])
    plan=dict(code=code,source=row['sha256'],checks=digest(manifest),
              shift=-CARS[code].front*.001,script=digest(Path(__file__)),jobs=[rec])
    pack={str(q['id'])+k:a for k,a in zip('vfn',(v,f,n),strict=True)}
    pack['manifest']=np.frombuffer(json.dumps(plan,allow_nan=False).encode(),dtype='u1')
    return plan,pack


if __name__=='__main__':
    assert __debug__
    root=Path(sys.argv[1])
    for code in sys.argv[2:]:
        if code not in CARS:continue
        doc,data=transfer(root,code)
        if '--inspect'in sys.argv:
            job,=doc['jobs']
            print('Cover',code,job['triangles'],job['fallbackCount'],round(job['error'],7),flush=True)
        else:
            assert len(sys.argv)==3
            buf=io.BytesIO()
            np.savez(buf,**data)
            sys.stdout.buffer.write(buf.getvalue())
