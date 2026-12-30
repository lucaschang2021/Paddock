"""Uncut sockets for the complete car. No duplication of the Halo asset.

This is an in-memory interchange. The meshes live once in Surface.blend
and are shared by the four coloured views, the unpainted car and the film.
"""
from pathlib import Path
import sys,json,io
from argparse import ArgumentParser
import numpy as np
from forebody_socket_fit import CARS,POCKET,reimport,digest,read
from forebody_joint_mesh import tessellate
from forebody_registration import SOCKET


def packet(root,code):
    report=read(root/'Checks'/(code+'-Sockets.json'))
    file=root/report['file']
    assert digest(file)==report['sha256']and report['code']==code
    solids=reimport(file,CARS[code],report['items'],**POCKET)
    import forebody_cad_print as film
    model=film.model(code)
    parts=[];pack={}
    for q in report['items']:
        if q['part'] not in SOCKET:continue
        shape=solids[q['local']]
        # Use the settings of the shoulder. No window planes are introduced.
        row,(v,f,n,_)=tessellate(shape,'Halo foot')
        assert row['section']==0 and abs(row['exact']/q['volume']-1)<.0000021
        idx=q['id']
        row.update(id=idx,name=q['part'],group=q['group'],title=q['title'])
        parts.append(row)
        pack[str(idx)+'v']=v
        pack[str(idx)+'f']=f
        pack[str(idx)+'n']=n
        if q['part']in ('Cockpit shoulder rail','AMR26 raised shoulder'):
            pack[str(idx)+'paint']=film.print_map(root,code,q,model,shape,row,f)
    assert len(parts)>=4
    info=dict(code=code,source=report['sha256'],script=digest(Path(__file__)),parts=parts)
    return info,pack


if __name__=='__main__':
    a=ArgumentParser()
    a.add_argument('root',type=Path)
    a.add_argument('code',choices=CARS)
    a.add_argument('--inspect',action='store_true')
    args=a.parse_args()
    assert __debug__
    rec,pack=packet(args.root,args.code)
    if args.inspect:
        print(args.code,[(r['id'],r['name'],r['triangles'],round(r['error'],6))for r in rec['parts']])
    else:
        buf=io.BytesIO()
        np.savez(buf,manifest=np.frombuffer(json.dumps(rec,allow_nan=False).encode(),dtype=np.uint8),**pack)
        sys.stdout.buffer.write(buf.getvalue())
