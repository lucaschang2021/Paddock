"""Read back the evaluated AMR26 cooling assembly in Blender, including after reopening."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from grid import GRID
from track_amr_kit import (NORMAL,POINT,SWITCH,assembly,data,samples,
                            spec,coords,normals,changes)

CAR=next(c for c in GRID if c.id=='aston_martin')


def toggle(scene,enabled):
    scene[SWITCH]=enabled
    scene.update_tag()
    bpy.context.view_layer.update()


def verify(scene):
    assert scene[SWITCH]
    group=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    expected={}
    parts=changed=0
    for sign,index in [(-1,3),(1,4)]:
        table,stock=data(CAR,sign)
        used=set()
        parts+=sum(stock.values())
        for ob in group.children[index].objects:
            if ob.type!='MESH':continue
            p=samples(ob.data,table,used)
            if p is None:
                assert not ob.data.attributes.get(POINT)
                continue
            assert not ob.data.library and ob.vertex_groups.get('Bahrain • relocated')
            assert ob.data.attributes[POINT] and ob.data.attributes[NORMAL]
            assert ob.modifiers.get('AMR26 • Bahrain')
            changed+=p[2]
            expected[ob]=p[:2]
        assert len(used)==sum(map(len,table.values()))
    info=dict(meshes=len(expected),vertices=changed,pieces=parts)
    assert info==json.loads(scene['Vents fit']) and parts==66 and changed>15000
    for on in (True,False,True):
        toggle(scene,on)
        deps=bpy.context.evaluated_depsgraph_get()
        for ob,p in expected.items():
            evaluated=ob.evaluated_get(deps)
            mod=evaluated.modifiers['AMR26 • Bahrain']
            assert mod.show_viewport==mod.show_render==on
            m=evaluated.data
            positions,directions=p if on else (coords(ob.data),normals(ob.data))
            assert np.max(abs(coords(m)-positions))<2.e-7,ob.name
            assert np.max(abs(normals(m)-directions))<.00048,ob.name
            assert len(m.polygons)==len(ob.data.polygons)
            assert [mat.name for mat in m.materials]==[mat.name for mat in ob.data.materials]
            assert len(m.uv_layers)==len(ob.data.uv_layers)
            if ob.data.uv_layers:
                def atlas(mesh):
                    uv=np.empty(2*len(mesh.loops),'f')
                    mesh.uv_layers[0].data.foreach_get('uv',uv)
                    return uv
                assert np.array_equal(atlas(m),atlas(ob.data))
    return info


def collision():
    from assembly import shared,specific,offset
    from sculpt import part_mesh

    def stamp(v):
        return sha256(np.require(v,dtype='f',requirements=['C'])).digest()

    def tree(v,f,check=False):
        points,ix=np.unique(np.round(v[:,:3],6),axis=0,return_inverse=True)
        face=ix.reshape(-1)[f]
        cl=BVHTree.FromPolygons(points.tolist(),face.tolist(),all_triangles=True)
        if check:
            # Weld normal splits and the periodic UV seam for this query.
            # Adjacent faces necessarily touch along their common vertices.
            assert not any(not set(face[i]).intersection(face[j]) for i,j in cl.overlap(cl))
        return cl

    owned=Counter()
    tables={}
    report={}
    for s in (-1,1):
        tables[s]=banks=[[],[]]
        names=[]
        for p,q,v,a in changes(CAR,s):
            names.append(p.name)
            owned[stamp(v)]+=1
            f=part_mesh(p)[1]
            g=part_mesh(q)[1]
            banks[0].append(tree(v,f))
            # Blender retains the original cap triangulation. The CAD
            # tessellator can choose different ears in the same end plane.
            banks[1].append(tree(a,f,True))
            if not np.array_equal(f,g):tree(a,g,True)
        assert len(names)==33 and names[0]=='AMR26 raised shoulder'
        assert names[18]=='Sidepod and radiator throat' and names[22]=='Sidebox latch cup'
        prior,active=({(j,i)for i,x in enumerate(bank)for j in range(i)if x.overlap(bank[j])}
                      for bank in banks)
        # The cup stays on its radiator panel after the wide upper shroud
        # recedes. Its ring and lower mounting must still be in place.
        assert not active-prior and prior-active=={(0,22)},(s,active-prior,prior-active)
        assert {(18,22),(22,23)}<=active
        assert all((0,j)in active for j in range(1,19))
        report[str(s)]=dict(parts=names,prior=sorted(prior),active=sorted(active),neighbours=[])
    for i,p in enumerate(shared()+specific(CAR)):
        if p.kind=='machined':continue  # plank below the floor
        v,f=part_mesh(p)
        key=stamp(v)
        if owned[key]:
            owned[key]-=1
            continue
        v=v[:,:3].copy()
        v[:,0]+=offset(CAR,p.group)
        if (v[:,1].max()<110 or v[:,1].min()>845 or
                v[:,0].max()<-860 or v[:,0].min()>1560):continue
        obstacle=tree(v,f)
        for s,banks in tables.items():
            old,new=([j for j,x in enumerate(bank) if obstacle.overlap(x)]for bank in banks)
            assert old==new,(i,p.name,s,old,new)
            if old:report[str(s)]['neighbours'].append([i,p.name,old])
    assert not sum(owned.values())
    return report


if __name__=='__main__':
    folder=Path(sys.argv[sys.argv.index('--')+1])
    check=dict(contacts=collision())
    for sign,d in check['contacts'].items():
        print('Shoulders',sign,len(d['neighbours']),'external,',len(d['active']),'seat pairs',flush=True)
    if '--contacts' not in sys.argv:
        path=folder/'Studio/AMR26-survey.blend'
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
        scene=bpy.context.scene
        check['switch']=verify(scene)
        check['blend']=sha256(path.read_bytes()).hexdigest()
        check['configuration']=spec('AMR26','survey')
        check['source']=sha256(Path(__file__).read_bytes()).hexdigest()
        print('Reloaded',check['switch'],flush=True)
        receipt=folder/'Checks/AMR26-Interface.json'
        if '--record' in sys.argv:
            scratch=receipt.with_suffix('.pending')
            scratch.write_text(json.dumps(check,separators=(',',':'))+'\n',encoding='utf8')
            scratch.replace(receipt)
        else:
            assert json.loads(receipt.read_bytes())==json.loads(json.dumps(check))
