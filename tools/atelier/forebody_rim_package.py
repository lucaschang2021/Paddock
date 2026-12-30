"""Reversible front return option. Reuse the stock upper wall and hinge rig.

Each STEP has only two solids. The indexed remesh, white and painted
handoffs all derive from the same inspected B-spline net.
"""
import os,sys,io,json
from pathlib import Path
from hashlib import sha256
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
from forebody_rim import exchange,part_ids,CROWN
from forebody_rear_package import export,reimport,write,read,digest
from forebody_machine import CARS
from forebody_splines import surface_grade
from forebody_mould import use
from forebody_checks import placed,validate_solid,mesh_verify
from forebody_panels import arrays,sparse
from white_packet import crc_surface
from step import build,shapes
from geometry import sample
from sculpt import part_mesh
from assembly import shared,specific
from glb import Panel,panels
from OCP.BRep import BRep_Tool
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.Geom import Geom_BSplineSurface

TITLES={-1:'Return A',1:'Return B'}
META=dict(modules=TITLES,study='Rolled footplates')
def read_surface(s):
    f=[BRep_Tool.Surface_s(TopoDS.Face(t))for t in shapes(s,TopAbs_FACE)]
    face,=[x for x in f if isinstance(x,Geom_BSplineSurface)]
    g=surface_grade(face)
    assert g['closure']<.00005 and g['degree']==[3,3] and g['continuity'] in ('C2','C3','CN'),g
    return face,g

def assembly(code):
    car=CARS[code]
    stock=specific(car)
    return car,stock,exchange(car,stock,CROWN[code])

def pack_white(car,alt,ids):
    data={}
    for i in ids:
        p=alt[i]
        v,f=part_mesh(p)
        args=crc_surface(p,v[:,:3].astype('d'),v[:,3:6],f.astype('i'),np.zeros(len(f),'i'))
        for k,a in zip(('points','loops','normals','size','materials'),args[:5]):
            data[str(i)+'.'+k]=a
    return data

def finish_panel(p):
    assert not p.lining and p.material==0 and p.group==1
    v,f=part_mesh(p)
    q=Panel(p.group,v,f)
    assert q.uv is None and q.mat==0
    return q

def pack_paint(car,stock,alt,ids):
    # Replace only complete packets, after unique position and winding match.
    pieces=[q for q in panels(car)if q.group==1 and q.mat==0 and q.uv is None]
    baseline=arrays(pieces)
    fin=[]
    reach=0
    for i in ids:
        old=finish_panel(stock[i])
        updated=finish_panel(alt[i])
        k,=[idx for idx,p in enumerate(pieces)if np.array_equal(p.v,old.v)and np.array_equal(p.f,old.f)]
        mark=sum(len(q.f)for q in pieces[:k])
        fin.extend(range(mark,mark+len(old.f)))
        pieces[k]=updated
        reach+=len(old.v)
    xs=sparse(baseline,arrays(pieces))
    key,=[k for k in xs if k.count('_')==1]
    assert key.endswith('_1-0') and len(xs[key])<=reach
    xs['triangles']=np.asarray(fin,'i')
    return xs

def manufacture(root,work,code):
    car,stock,alt=assembly(code)
    ids=part_ids(stock)
    label=root/'Checks'/(code+'-Rim.json')
    trial=read(work/'checks'/(code+'-rim-test.json'))
    assert tuple(trial['recipe']['params'])==CROWN[code]
    assert trial['add']==trial['loss']==[]and trial['aero']==read(root/'Inspection.json')[code]['sweep']
    origin=read(root/'Assembly.json')[code]
    model=read(root/'Surfaces.json')[code]
    assert not label.is_symlink()
    path=root/(code+'-Rim.step')
    assert not path.is_symlink()
    prior=None
    if label.is_file()and path.is_file():
        record=read(label)
        assert (record['sha256'],record['base'],record['body'])==(
                digest(path),origin['sha256'],model['sha256'])
        if record['trial']==trial and 'turn' in record['items'][0]:
            print('Current',code,flush=True)
            return
        # Before signoff a joint-safe trial may supersede an earlier print.
        # A released scene must never silently change the parts it uses.
        for key in ('Workshop','Finish'):
            assert not (root/'Checks'/(key+'.json')).exists() and not (root/(key+'.blend')).exists()
        prior=dict(hash=record['sha256'],recipe=record['trial']['recipe'])
    else:assert not path.exists()and not label.exists()
    stage=path.with_suffix('.pending')
    assert not stage.is_symlink()
    seats={i:build(alt[i],0)for i in ids}
    mapping={i:[int(np.sign(alt[i].data[0][0,0,2])),0] for i in ids}
    assert set(m[0]for m in mapping.values())==set(TITLES)
    assert len(shared())+len(stock)==origin['count']
    items=export(stage,car,dict(work=seats,parts=alt,modes=mapping,original=len(stock)),**META)
    bodies=reimport(stage,car,items,**META)
    for t in items:
        i=t['local']
        _,t['grade']=read_surface(bodies[i])
        t['geometry']=mesh_verify(alt[i],True)
        t['solid']=validate_solid(car,alt[i])
        assert t['solid']==trial['crown'][ids.index(i)]
        original,normal,_=sample(stock[i])
        fresh,updated,_=sample(alt[i])
        t['moved']=int((abs(fresh-original).max(2)>1e-5).sum())
        t['priorLow']=float(original[:,:,1].min())
        def inspect_turn(field):
            angle=np.degrees(np.arccos(np.clip((field[1:]*field[:-1]).sum(2),-1.,1.)))
            return dict(peak=round(float(angle.max()),5),p99=round(float(np.percentile(angle,99)),5),
                        over60=int((angle>60.).sum()),over90=int((angle>90.).sum()))
        t['turn']=[inspect_turn(n)for n in (normal,updated)]
        assert t['turn'][1]['over90']==0
        t['maxRotation']=float(np.degrees(np.arccos(np.clip((normal*updated).sum(2),-1.,1.))).max())
        assert (fresh[:,:,1].min()>=74.99 and fresh[:,:,1].max()<=170.01 and abs(fresh[:,:,2]).max()<900.01
                and np.array_equal(fresh[:,:,[0,2]],original[:,:,[0,2]]))
    both=pack_white(car,alt,ids)
    paint=pack_paint(car,stock,alt,ids)
    key,=[k for k in paint if k.count('_')==1]
    info=dict(file=path.name,sha256=digest(stage),items=items,handedness=mapping,base=origin['sha256'],
              body=model['sha256'],trial=trial,key=key,paintVertices=len(paint[key]),paintTriangles=len(paint['triangles']),
              whiteFaces=sum(len(both[str(i)+'.size'])for i in ids),wheelbase=car.wheelbase,
              marks=digest(Path(__file__).with_name('forebody_rollmarks.json')))
    if prior:
        assert digest(path)==prior['hash']
        info['superseded']=prior
    info['form']=digest(Path(__file__).with_name('forebody_rim.py'))
    stage.replace(path)
    write(label,info)
    print('Installed',code,[q['id']for q in items],key,info['paintVertices'],path.stat().st_size,flush=True)

def stream(root,code,mode):
    recipe=read(root/'Checks'/(code+'-Rim.json'))
    assert recipe['sha256']==digest(root/recipe['file'])
    car,stock,alt=assembly(code)
    ids=part_ids(stock)
    if mode=='white':arrays=pack_white(car,alt,ids)
    else:
        arrays=pack_paint(car,stock,alt,ids)
        assert len(arrays[recipe['key']])==recipe['paintVertices']
    data=io.BytesIO()
    np.savez(data,**arrays)
    sys.stdout.buffer.write(b'PADDOCK_RIM_V1\n'+data.getvalue())

if __name__=='__main__':
    folder,job,*codes=sys.argv[1:]
    root=Path(folder)
    assert __debug__ and root.name=='Forebody' and job in ('white','paint','install')
    with use('equipped'):
        if job=='install':
            location=Path(os.environ.get('ATELIER_WORK_ROOT','D:/codex_work/paddock_atelier'))/'latest'
            for k in codes or CROWN:manufacture(root,location,k)
        else:
            one,=codes
            stream(root,one,job)
