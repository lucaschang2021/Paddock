"""Independent glTF import check for sparse positions, shading and moved cap triangles."""
from pathlib import Path
import sys,os,json
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bpy,numpy as np
from mathutils.kdtree import KDTree
import forebody_front_field as field
from forebody_front_field import coordinates,indices,corner,read,digest
def sphere(arr):
    tree=KDTree(len(arr))
    for j,x in enumerate(arr):tree.insert(x,j)
    tree.balance()
    return tree

def compare(obj,guide):
    mesh=obj.data
    v=coordinates(mesh)
    lookup=sphere(v)
    face=indices(mesh)
    ns=corner(mesh)
    byid=np.argsort(face)
    ends=np.cumsum(np.bincount(face,minlength=len(v)))
    starts=np.r_[0,ends[:-1]]
    dots=[]
    distances=[]
    choices={}
    for i,(p,n) in enumerate(zip(guide['new'],guide['normal'],strict=True)):
        candidates=lookup.find_range(p,.00000045)
        assert candidates,(obj.name,i,guide['key'],p.tolist(),lookup.find(p)[2])
        best=-1.
        for _,j,r in candidates:
            mask=byid[starts[j]:ends[j]]
            if len(mask):
                quality=float(np.max(ns[mask]@n))
                if quality>best:best=quality;slot,distance=j,r
        assert best>.998,(obj.name,guide['key'],i,best)
        dots.append(best)
        distances.append(distance)
        choices[int(guide['ids'][i])]=slot
    return dict(positions=len(choices),maxMM=max(distances)*1000.,dot=min(dots))

def inspect(root,code):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    changes=read(root/'Checks'/(code+'-Front.json'))
    model=root/changes['display']['file']
    sign=changes['display']['sha256']
    assert digest(model)==sign
    before=read(root/'Checks'/'Displays.json')[code]
    assert 'FINISHED'in bpy.ops.import_scene.gltf(filepath=str(model),merge_vertices=False,import_pack_images=True)
    sc=bpy.context.scene
    objs=[o for o in sc.objects if o.type=='MESH']
    assert all(o.visible_get()and not o.hide_render and o.data.has_custom_normals for o in objs)
    assert all(i.packed_file for i in bpy.data.images if i.source=='FILE' and i.users)
    assert sorted(m.name for m in bpy.data.materials)==sorted(before['materials'])
    assert len(objs)==before['loaded']
    assert sum(len(o.data.loop_triangles)for o in objs)==before['triangles']
    doc=read(model)
    heads={}
    for key,guide in field.fields(root,code).items():
        name=doc['meshes'][int(guide['name'].split('-')[0])]['name']
        match=[o for o in objs if o.name==name]
        assert len(match)==1,(name,[o.name for o in objs[:14]])
        heads[key]=compare(match[0],guide)
        print(code,key,heads[key],flush=True)
    xyz=np.vstack([coordinates(o.data)@np.array(o.matrix_world)[:3,:3].T+np.array(o.matrix_world)[:3,3]for o in objs])
    assert np.isfinite(xyz).all()
    width=float(np.ptp(xyz[:,1])*1000)
    assert abs(width-before['width'])<.001 and width<=1900.
    onroad={}
    for o in objs:
        if o.name not in ('Front left','Front right','Rear left','Rear right'):continue
        pts=coordinates(o.data)@np.array(o.matrix_world)[:3,:3].T+np.array(o.matrix_world)[:3,3]
        onroad[o.name]=float(1000.*pts[:,2].min())
    assert len(onroad)==4 and max(map(abs,onroad.values()))<.001,onroad
    assert abs(1000.*xyz[:,2].min())<.001
    assert sum(v['positions'] for v in heads.values())==changes['display']['affected']
    report=dict(sha256=sign,checked=heads,triangles=before['triangles'],loaded=len(objs),
                ground=onroad,width=width,materials=len(before['materials']),version=bpy.app.version_string)
    destination=root/'Checks'/(code+'-Front-Import.json')
    tmp=destination.with_suffix('.pending')
    assert not destination.is_symlink() and not tmp.is_symlink()
    tmp.write_text(json.dumps(report,indent=1,allow_nan=False),encoding='utf8')
    tmp.replace(destination)
    print('Opened',code,width,before['triangles'],len(objs),flush=True)
if __name__=='__main__':
    root,*cars=sys.argv[sys.argv.index('--')+1:]
    assert __debug__ and Path(root).name=='Forebody'
    for code in cars:inspect(Path(root),code)
