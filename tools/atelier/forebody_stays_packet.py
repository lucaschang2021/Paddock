"""Prepare the same machined SF-26 tip and stays for all Blender cameras."""
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
import numpy as np


def packet(root):
    from forebody_stays_fit import NAME,verify,geometry,BODY,read,digest,fingerprint,part_mesh
    from forebody_stays import terminal,port
    note=root/'Checks'/(NAME+'-Pylons.json')
    kit=read(note)
    verify(root,kit)
    c,old,new=geometry()
    bag={}
    for entry in kit['items']:
        i=entry['local']
        assert i in BODY
        a,b=part_mesh(old[i])
        x,y=part_mesh(new[i])
        assert entry['net']==fingerprint(new[i].data[0])
        assert entry['facets']==fingerprint(y.astype('<i4'))
        k=str(entry['id'])
        if i:
            assert np.array_equal(b,y)
            bag[k+'old']=a[:,:6]
            bag[k+'new']=x[:,:6]
            bag[k+'faces']=y.astype('<i4')
        else:
            ids,_=terminal(a,b)
            p,n,tri,tip=port(a[ids,:3])
            bag.update(rim=ids,point=p,normal=n,triangle=tri,tip=np.int32(tip))
    info=dict(code=NAME,script=digest(Path(__file__)),checks=digest(note),
              asset=kit['sha256'],shift=-.001*c.front,
              jobs=[dict(id=item['id'],part=item['part'],volume=item['volume'])for item in kit['items']])
    bag['record']=np.frombuffer(json.dumps(info).encode(),dtype='u1')
    return bag


if __name__=='__main__':
    with redirect_stdout(sys.stderr):
        data=packet(Path(sys.argv[1]))
    f=io.BytesIO()
    np.savez(f,**data)
    sys.stdout.buffer.write(f.getvalue())
