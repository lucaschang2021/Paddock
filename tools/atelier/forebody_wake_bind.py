"""Reversible RB22 CAD links and transfers, shared with the independent studio."""
from pathlib import Path
import io,json,os,subprocess
import numpy as np
import bpy
from forebody_front_field import digest,coordinates
from forebody_wake import ART,OLD
from forebody_enamel import Coat,wire,TARGET,srgb
from forebody_cockpit_bind import Interface,locate
import forebody_clay_bind as clay

SRC=Path(__file__).resolve().parent
INDEX='Vane datum'
NEW='Machined rail'
FILM='Cockpit side print'


def authors():
    return {k:digest(SRC/k)for k in ('forebody_wake.py','forebody_wake_cut.py','forebody_wake_packet.py',
                                     'forebody_wake_bind.py','forebody_wake_pass.py')}


def label(i):
    return 'RB22 / vane / %04d'%i


def create(root):
    program=SRC/'forebody_wake_packet.py'
    q=subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(program),str(root)],check=True,
                     stdout=subprocess.PIPE,cwd=SRC.parents[1],timeout=720)
    pool={}
    with np.load(io.BytesIO(q.stdout),allow_pickle=False)as archive:
        reg=json.loads(archive['manifest'].tobytes())
        assert reg['source']==digest(root/'RB22-Wake.step')and reg['script']==digest(program)
        grey=bpy.data.materials.new('Vane / neutral reference')
        for row in reg['jobs']:
            i=row['id']
            v,f,n=(archive[str(i)+key]for key in 'vfn')
            assert row['fallbackCount']==0 and row['triangles']==len(f)
            m=bpy.data.meshes.new(label(i)+' / '+row['part'])
            m.vertices.add(len(v));m.loops.add(f.size);m.polygons.add(len(f))
            m.vertices.foreach_set('co',np.ascontiguousarray(v*.001).ravel())
            m.loops.foreach_set('vertex_index',np.ascontiguousarray(f).ravel())
            m.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            m.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            m.materials.append(grey)
            m.update(calc_edges=True)
            assert not m.validate(clean_customdata=False)
            m.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767).tolist())
            m.update()
            assert m.has_custom_normals and 2*len(m.edges)==f.size
            anchor=bpy.data.objects.new(label(i),m)
            assert anchor.name==label(i)
            anchor[INDEX]=i
            anchor['Centre (mm)']=row['origin']
            anchor['Facets']=row['triangles']
            anchor['Part']=row['part']
            anchor['Volume (mm3)']=row['exact']
            anchor.hide_render=anchor.hide_select=True
            pool[i]=anchor
    assert len(pool)==18
    return reg,pool


def reference(root,deck):
    reg=deck['rail']['plan']
    names=[label(row['id'])for row in reg['jobs']]
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False)as (a,b):
        assert all(k in a.objects for k in names)
        b.objects=names
    return {o[INDEX]:o for o in b.objects}


def make_clay(sc,reg,pool):
    mapping={}
    for r in reg['jobs']:
        i=r['id']
        old=clay.component(sc,r)
        assert len(old.material_slots)==1 and old.active_material
        obj=old.copy()
        frame=np.asarray(old.matrix_world,dtype=float)
        assert np.allclose(frame[:3,:3],np.eye(3),rtol=0.,atol=1.e-7)
        off=np.array([reg['shift'],0.,0.])-frame[:3,3]
        anchor=pool[i]
        unit=Interface(obj,NEW)
        piece=unit.solid(anchor,1,0,off)
        unit.tie(unit.material(piece,anchor.data.materials[0],old.active_material,3,0),unit.result.inputs[0])
        # These edges are already rolled into the CAD surfaces. Do not
        # bevel through the narrow blind socket in the reference model.
        for mod in list(obj.modifiers)[:-1]:
            assert mod.type=='BEVEL',(i,mod.type)
            obj.modifiers.remove(mod)
        obj[NEW]=str(i)
        obj['Rail facets']=anchor['Facets']
        obj['Rail index']=i
        mapping[old]=obj
    return mapping


def make_running(sc,reg,pool):
    placed=locate(sc,reg)
    frames={q[4]:q[0]for q in placed}
    assert set(frames)=={0,6,7,8,11}
    graph=bpy.context.evaluated_depsgraph_get()
    mapping={}
    for old,key,cuts,detached,kind in placed:
        assert not detached
        count=len(old.evaluated_get(graph).data.polygons)
        obj=old.copy()
        unit=Interface(obj,NEW)
        # The old board print is now on the inner tub. Leave the two lower
        # leaves in their authored pigment domain. The new top blade uses
        # the same woven body as its mounting web, independent of UVs.
        finish=frames[0].active_material if kind==11 else old.data.materials[0]
        added=unit.install(cuts,pool,0 if kind==11 else kind,finish)
        obj[NEW]=key
        obj['Rail facets']=count-sum(row['end']-row['start']for row in cuts)+added
        mapping[old]=obj
    return mapping


def mount(sc,reg,pool,replace,blank=False):
    assert NEW not in sc and len(pool)==18
    swaps=make_clay(sc,reg,pool)if blank else make_running(sc,reg,pool)
    n=len(sc.objects)
    replace(sc.collection,swaps,'Rail')
    bpy.context.view_layer.update()
    assert len(sc.objects)==n and not set(swaps)&set(sc.objects)
    assert set(swaps.values())<=set(sc.objects)
    sc[NEW]=reg['source']
    return examine(sc,reg,blank)


def examine(sc,reg,blank=False):
    assert sc[NEW]==reg['source']
    report={}
    graph=bpy.context.evaluated_depsgraph_get()
    jobs={r['id']:r for r in reg['jobs']}
    for ob in sc.objects:
        if NEW not in ob:continue
        ev=ob.evaluated_get(graph)
        mesh=ev.data
        k=ob[NEW]
        n=len(mesh.polygons)
        assert k not in report and n==ob['Rail facets'],(k,n,ob['Rail facets'])
        assert ob.visible_get() and ev.active_material and mesh.has_custom_normals,(k,ob.name,n)
        v=coordinates(mesh)
        assert np.isfinite(v).all()
        if blank:
            frame=np.asarray(ob.matrix_world,dtype=float)
            span=(clay.bounds(v)+frame[:3,3]-[reg['shift'],0.,0.])*1000.
            error=np.abs(span-np.array(jobs[int(k)]['bounds'])).max()
            assert error<.2,(ob.name,error,span)
        report[k]=n
    assert len(report)==(18 if blank else 5)
    return report


class Inboard(Coat):
    def __init__(self):
        g=self.g=bpy.data.node_groups.new('RB22 / cockpit lettering','ShaderNodeTree')
        g['Recipe']=digest(Path(__file__))
        for direction in ('INPUT','OUTPUT'):
            for idx,key in enumerate(TARGET):
                s=g.interface.new_socket(name=key,in_out=direction,socket_type='NodeSocketFloat'if idx else 'NodeSocketColor')
                if idx:s.min_value=0.;s.max_value=1.
        dial=g.interface.new_socket(name='Transfers',in_out='INPUT',socket_type='NodeSocketFloat')
        dial.min_value=0.;dial.max_value=1.;dial.default_value=1.
        start=g.nodes.new('NodeGroupInput')
        end=g.nodes.new('NodeGroupOutput')
        tex=self.node('TexCoord','Assembly datum')
        x,y,h=self.xyz(tex.outputs['Object'])
        outer=self.ramp(.103,.171,self.calc('ABSOLUTE',y))
        col,*film=list(start.outputs)[:6]
        master=start.outputs['Transfers']
        red,_,_=self.xyz(col)
        # Recover the ground just under the old lettering. A mask on red
        # discriminates pale ink from the dark blue-to-carbon return.
        for name,(cx,cy,w,t)in OLD.items():
            if name=='hardrock':continue
            inside=self.mul(self.window(x,(cx-.5*w-12)*.001,(cx+.5*w+12)*.001),
                            self.window(h,(cy-.5*t-10)*.001,(cy+.5*t+10)*.001))
            test=self.mul(inside,outer,self.ramp(.005,.022,red),master)
            col=self.mix(test,col,self.scale(srgb('0e2867')[:3],.88),label='Return underprint / '+name)
        for name,(cx,cy,w,t) in ART.items():
            alpha,_=self.label(name,x,y,h,-cx*.001,cy*.001,w*.001,t*.001)
            alpha=self.mul(alpha,outer,master)
            col=self.mix(alpha,col,'dddde0'if name!='carlyle'else 'e0dbd8',label='Rail / '+name)
            for i,value in enumerate((.361,.194,.089,.211,.038)):
                film[i]=self.plus(self.sub(value,film[i]),alpha,film[i])
        for plug,v in zip(end.inputs,[col]+film):wire(g,v,plug)
        self.layout(end)


def printing(sc,cache):
    mats={o.active_material for o in sc.objects if 'Original finish' in o and o.active_material['Finish']=='Nose'}
    assert len(mats)==1
    mat,=mats
    assert not mat.library
    if FILM not in mat:
        if not cache:cache.append(Inboard().g)
        g=mat.node_tree
        shader,=[n for n in g.nodes if n.type=='BSDF_PRINCIPLED']
        ink=g.nodes.new('ShaderNodeGroup')
        ink.node_tree=cache[0]
        ink.label=FILM
        ink.width=272.
        ink.location=shader.location
        shader.location.x+=386.
        for n in g.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=386.
        for k in TARGET:
            port=shader.inputs[k]
            assert port.links[0].from_node.label=='Paddock • Nose / RB22'
            wire(g,port.links[0].from_socket,ink.inputs[k])
            wire(g,ink.outputs[k],port)
        mat[FILM]=digest(Path(__file__))
    sc[FILM]=mat[FILM]
    proof(sc)


def proof(sc):
    mat,={o.active_material for o in sc.objects if 'Original finish' in o and o.active_material['Finish']=='Nose'}
    assert sc[FILM]==mat[FILM]==digest(Path(__file__))
    g=mat.node_tree
    ink,=[n for n in g.nodes if n.label==FILM]
    target,=[n for n in g.nodes if n.type=='BSDF_PRINCIPLED']
    assert ink.node_tree['Recipe']==mat[FILM]and ink.inputs['Transfers'].default_value==1.
    assert all(target.inputs[k].links[0].from_node==ink for k in TARGET)
    assert {n.label for n in ink.node_tree.nodes if n.type=='TEX_IMAGE'}==set(ART)
