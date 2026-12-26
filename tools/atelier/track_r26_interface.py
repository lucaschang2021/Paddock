"""Read back the evaluated R26 variant in Blender, including after reopening."""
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
from track_r26_kit import (NORMAL,POINT,SWITCH,assembly,data,samples,
                            spec,coords,normals,changes)

CAR=next(c for c in GRID if c.id=='audi')


def toggle(scene,enabled):
    scene[SWITCH]=enabled
    scene.update_tag()
    bpy.context.view_layer.update()


def kerb_readback(scene):
    from track_projection import project
    from track_road import TILES,LIPS,edge_at
    # The registered wheel camera is held fixed. Inspect the actual
    # packed surface, not a second mesh constructed from the stations.
    group=next(c for c in scene.collection.children if c.name=='Road • audi')
    ob=next(o for o in group.objects if o.name.startswith('Course • riding surface'))
    m=ob.data
    assert min(p.normal.z for p in m.polygons)>.98
    assert len(m.materials)==4 and set(p.material_index for p in m.polygons)=={0,1,2,3}
    xyz=coords(m)
    fitted=[]
    for lip,portion in ((LIPS[0],TILES),(LIPS[1],TILES[3:6])):
        for x in portion:
            r,h=lip
            target=np.array([x,edge_at(x)+r,h])
            k=np.where(np.linalg.norm(xyz-target,axis=1)<1.e-6)[0]
            assert len(k)==1
            # Adjacent tiles on either side of the joint alternate red and white.
            assert {1,2}.issubset({p.material_index for p in m.polygons if int(k[0]) in p.vertices[:]})
            a,b,c=xyz[k[0]]
            fitted.append([a,c,-b])
    pose=next(r for r in json.loads((HERE/'oblique.json').read_bytes()) if r['id']=='audi')['lens']
    features=np.array([[140,1222],[472,1280],[839,1334],[1209,1398],[1603,1470],
                       [2027,1555],[2456,1629],[2980,1735],[65,1563],[403,1655],[798,1733]])
    seen=project(pose,np.array(fitted,dtype=float)*1000)*3200/768
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    measured=[]
    for x,h,z in fitted:
        pt=ob.matrix_world@Vector((float(x),-float(z),float(h)))
        u,v,d=world_to_camera_view(scene,scene.camera,pt)
        assert d>0
        measured.append([3200*u,1800*(1.-v)])
    assert np.max(abs(seen-measured))<.012
    delta=abs(seen-features)
    assert max(delta[:8,0])<6 and max(delta[:8,1])<6 and delta.max()<29
    return dict(width=3200,marks=features.tolist(),projected=seen.round(3).tolist(),
                road=sha256((HERE/'track_road.py').read_bytes()).hexdigest(),
                pose=sha256((HERE/'oblique.json').read_bytes()).hexdigest(),
                display=scene.view_settings.view_transform)


def verify(scene):
    assert scene[SWITCH]
    group=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    expected={}
    parts=changed=transfer=0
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
            assert ob.modifiers.get('R26 • Bahrain')
            changed+=p[2]
            if ob.data.uv_layers and ob.material_slots[0].material.name.startswith('Livery.'):
                transfer+=int(ob['R26 transfer vertices'])
                mat=ob.material_slots[0].material
                assert mat.name.startswith('Livery.R26') and ob.material_slots[0].link=='OBJECT'
                nodes=mat.node_tree.nodes
                ring=[n for n in nodes if n.label.startswith('Keyline • ')]
                assert len(ring)==8 and all(n.image==nodes['Image Texture'].image for n in ring)
            expected[ob]=p[:2]
        assert len(used)==sum(map(len,table.values()))
    info=dict(meshes=len(expected),vertices=changed,pieces=parts,transfer=transfer)
    assert info==json.loads(scene['Sidebox fit']) and parts==66 and changed>15000 and transfer>200
    for on in (True,False,True):
        toggle(scene,on)
        deps=bpy.context.evaluated_depsgraph_get()
        for ob,p in expected.items():
            evaluated=ob.evaluated_get(deps)
            mod=evaluated.modifiers['R26 • Bahrain']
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
    def tree(v,f):
        return BVHTree.FromPolygons(v.tolist(),f.tolist(),all_triangles=True)
    def stamp(v):
        return sha256(np.require(v,dtype='f',requirements=['C'])).digest()
    tables={}
    owned=Counter()
    for sign in (-1,1):
        stock,revised=[assembly(CAR,sign,on) for on in (False,True)]
        owned.update(stamp(part_mesh(p)[0]) for p in stock)
        shells=[]
        for batch in (stock,revised):
            v,f=part_mesh(batch[0])
            unique,ix=np.unique(np.round(v[:,:3],6),axis=0,return_inverse=True)
            face=ix.reshape(-1)[f]
            cl=tree(unique,face)
            # The periodic UV seam and planar cap boundaries are welded
            # for this test only. Ignore triangles sharing a vertex.
            assert not any(not (set(face[i])&set(face[j])) for i,j in cl.overlap(cl))
            shells.append(cl)
        tables[sign]=shells
    neighbours={-1:[],1:[]}
    for i,p in enumerate(shared()+specific(CAR)):
        # The underside machined planform lies well below the sideboxes.
        if p.kind=='machined':continue
        v,f=part_mesh(p)
        key=stamp(v)
        if owned[key]:
            owned[key]-=1
            continue
        v=v[:,:3].copy()
        v[:,0]+=offset(CAR,p.group)
        if (v[:,1].max()<120 or v[:,1].min()>760 or
                v[:,0].max()<-850 or v[:,0].min()>1530):continue
        obstacle=tree(v,f)
        for sign,boxes in tables.items():
            before,after=[len(obstacle.overlap(t)) for t in boxes]
            if before or after:
                assert before and after,(i,p.name,sign,before,after)
                neighbours[sign].append([i,p.name,before,after])
    assert not sum(owned.values())
    # Compare the connection graph of the two finite mounting stacks. A
    # shoulder seated in the skin is an intended overlap, not a loose part.
    posts={}
    for sign in (-1,1):
        pairs=list(changes(CAR,sign))
        counts=[]
        for state in (0,1):
            trees=[]
            for pair in pairs:
                v,f=part_mesh(pair[state])
                trees.append(tree(v[:,:3],f))
            edges=set()
            for i,t in enumerate(trees):
                for j in range(i):
                    if t.overlap(trees[j]):edges.add((j,i))
            # A threaded rod may sit wholly inside a ferrule, in which
            # case no exposed triangles cross. Record rather than invent
            # coincident contacts.
            counts.append(edges)
        lost=sorted(counts[0]-counts[1])
        gained=sorted(counts[1]-counts[0])
        assert not lost and not gained,(sign,lost,gained)
        posts[sign]=dict(original=len(counts[0]),revised=len(counts[1]),
                         lost=lost,gained=gained,names=[p[0].name for p in pairs])
    return dict(neighbours=neighbours,fixings=posts)


if __name__=='__main__':
    folder=Path(sys.argv[sys.argv.index('--')+1])
    check=collision()
    print('External contacts',*[len(t) for t in check['neighbours'].values()],flush=True)
    for sign,stat in check['fixings'].items():
        print('Mounts',sign,stat['original'],stat['revised'],stat['lost'],stat['gained'],flush=True)
    if '--contacts' not in sys.argv:
        path=folder/'Studio/R26-angle.blend'
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
        scene=bpy.context.scene
        check['switch']=verify(scene)
        check['kerb']=kerb_readback(scene)
        check['blend']=sha256(path.read_bytes()).hexdigest()
        check['configuration']=spec('R26','angle')
        check['source']=sha256(Path(__file__).read_bytes()).hexdigest()
        print('Reloaded',check['switch'],flush=True)
        receipt=folder/'Checks/R26-Interface.json'
        if '--record' in sys.argv:
            temp=receipt.with_suffix('.pending')
            temp.write_text(json.dumps(check,separators=(',',':'))+'\n',encoding='utf8')
            temp.replace(receipt)
        else:assert json.loads(receipt.read_bytes())==json.loads(json.dumps(check))
