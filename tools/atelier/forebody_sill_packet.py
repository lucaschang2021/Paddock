"""Triangulate the seated cover, using the original MCL40 print islands."""
from pathlib import Path
import sys,json,io
import numpy as np
from forebody_sill_fit import verify,CARS,read,digest,reimport,TOOL,NAME,SHELL,shoulder
from forebody_liner_packet import surface
from forebody_cad_print import model,print_map


def transfer(root,code):
    stamp=root/'Checks'/(code+'-Sill.json')
    row=read(stamp)
    verify(row,code,root)
    solids=reimport(root/row['file'],CARS[code],row['items'],**TOOL)
    reference=model(code)if code=='MCL40'else None
    pack={}
    jobs=[]
    for part in row['items']:
        key=part['id']
        shape=solids[part['local']]
        entry,(v,f,n,_),_=surface(shape,part['part'])
        assert not entry['section'] and abs(entry['exact']/part['volume']-1.)<.0000021
        entry.update(id=key,part=part['part'],group=part['group'],title=part['title'],source='Sill')
        if entry['part']==SHELL:
            revised=shoulder(reference[key])
            pack[str(key)+'uv']=print_map(root,code,part,reference,shape,entry,f,revised)
        else:assert entry['part']==NAME and part['group']==6
        for col,a in zip('vfn',(v,f,n),strict=True):pack[str(key)+col]=a
        jobs.append(entry)
    plan=dict(code=code,source=row['sha256'],checks=digest(stamp),jobs=jobs,
              script=digest(Path(__file__)),shift=-CARS[code].front*.001)
    pack['manifest']=np.frombuffer(json.dumps(plan,allow_nan=False).encode(),dtype='u1')
    return plan,pack


if __name__=='__main__':
    assert __debug__
    args=sys.argv[2:]
    for code in args:
        if code not in CARS:continue
        note,data=transfer(Path(sys.argv[1]),code)
        if '--inspect'in args:
            print(code,[(q['id'],q['triangles'],q['fallbackCount'],round(q['error'],7))for q in note['jobs']],flush=True)
        else:
            assert len(args)==1
            out=io.BytesIO()
            np.savez(out,**data)
            sys.stdout.buffer.write(out.getvalue())
