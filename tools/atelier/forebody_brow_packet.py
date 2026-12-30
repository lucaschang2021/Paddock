"""Transport the post and its welded shroud in memory. Only released STEP can be saved."""
from pathlib import Path
import sys,io,json
import numpy as np
from assembly import shared
from forebody_brow_fit import inputs,POST
from forebody_brow_fit import verify,TOOL,LIP,CARS,read,digest,reimport,cut
from forebody_joint_mesh import tessellate


def transfer(root,code,trial=False):
    doc=root/'Checks'/(code+'-Brow.json')
    result={}
    jobs=[]
    if trial and not doc.exists():
        stock={}
        inputs(root,code,stock)
        _,parts,_,solids=cut(code,stock)
        base=len(shared())
        items=[dict(id=base+i,local=i,part=parts[i].name)for i in solids]
        origin=seal=None
    else:
        row=read(doc)
        verify(row,code,root)
        items=row['items']
        solids=reimport(root/row['file'],CARS[code],items,**TOOL)
        origin=row['sha256']
        seal=digest(doc)
    for q in items:
        tag=q['part']
        rec,(v,f,n,_)=tessellate(solids[q['local']],tag)
        assert rec['section']==0 and rec['error']<.0015 and rec['fallbackCount']==0
        if origin:assert abs(rec['exact']/q['volume']-1.)<.0000021
        rec.update(id=q['id'],part=tag,group=6)
        jobs.append(rec)
        for key,a in zip('vfn',(v,f,n),strict=True):result[str(q['id'])+key]=a
    assert [j['part']for j in jobs]==[POST,LIP]
    plan=dict(code=code,source=origin,checks=seal,script=digest(Path(__file__)),jobs=jobs)
    result['manifest']=np.frombuffer(json.dumps(plan,allow_nan=False).encode(),dtype='u1')
    return plan,result


if __name__=='__main__':
    assert __debug__
    root=Path(sys.argv[1])
    for code in sys.argv[2:]:
        if code not in CARS:continue
        doc,data=transfer(root,code,'--trial'in sys.argv)
        if '--inspect'in sys.argv:
            for q in doc['jobs']:
                print('Blend',code,q['id'],q['triangles'],round(q['error'],7),flush=True)
        else:
            assert len(sys.argv)in (3,4)
            buf=io.BytesIO()
            np.savez(buf,**data)
            sys.stdout.buffer.write(buf.getvalue())
