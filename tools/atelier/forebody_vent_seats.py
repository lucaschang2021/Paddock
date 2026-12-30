"""Build only the two AMR26 alternative cooling shells for the survey lens.

Keep both sets of vents, rods, grill shutters and the rear axle relief.
The revised Halo recess is machined again in the alternative shape. Send
one transient mesh packet to Blender, never a second assembly or STEP.
"""
from pathlib import Path
from contextlib import redirect_stdout
import numpy as np
import io,sys,json

def build_kit(root):
    from forebody_step_join import shared,read,digest
    from forebody_socket_fit import prepare,fit,inspect
    from forebody_joint_mesh import tessellate
    from forebody_cad_print import model,print_map,CARS
    from track_amr_kit import assembly
    from step import build
    code='AMR26'
    car=CARS[code]
    bodies=model(code)
    report=read(root/'Checks'/'AMR26-Sockets.json')
    mount=read(root/'Checks'/'AMR26-Mount.json')
    items,stock,files,possible,tools=prepare(root,code,mount)
    base=len(shared())
    parts=[];data={}
    for entry in report['items']:
        if entry['part']!='AMR26 raised shoulder':continue
        idx=entry['id']
        i=idx-base
        assert items[i].name==entry['part'] and i in possible
        sign=-1 if entry['group']==3 else 1
        old=assembly(car,sign,False)[0]
        new=assembly(car,sign,True)[0]
        assert old.name==new.name==entry['part'] and old.group==new.group==entry['group']
        assert np.array_equal(old.data[0],items[i].data[0])
        assert abs(old.data[0]-new.data[0]).max()>10.
        stock[i]=build(new,0)
        solid,note=fit(code,i,items,stock,tools(i))
        receipt=inspect(code,i,solid,items,stock,possible[i])
        row,(v,f,n,_)=tessellate(solid,'Halo foot')
        assert row['section']==0 and abs(row['exact']/note['stock']-1.)<.0000021
        row.update(id=idx,name=entry['part'],group=entry['group'],title=entry['title'],seat=receipt)
        parts.append(row)
        stem=str(idx)
        data[stem+'v']=v
        data[stem+'f']=f
        data[stem+'n']=n
        data[stem+'paint']=print_map(root,code,entry,bodies,solid,row,f,shape_piece=new)
    assert len(parts)==2
    return dict(code=code,source=report['sha256'],script=digest(Path(__file__)),parts=parts),data


if __name__=='__main__':
    assert __debug__ and sys.argv[2]=='AMR26'
    with redirect_stdout(sys.stderr):
        summary,packed=build_kit(Path(sys.argv[1]))
    if '--inspect'in sys.argv:
        for p in summary['parts']:print('Vents',p['id'],p['triangles'],p['map'],p['seat'])
    else:
        out=io.BytesIO()
        np.savez(out,manifest=np.frombuffer(json.dumps(summary,allow_nan=False).encode(),dtype=np.uint8),**packed)
        sys.stdout.buffer.write(out.getvalue())
