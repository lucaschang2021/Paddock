"""One pair of removable STEP skins reused by the four hero scenes and clay."""
from pathlib import Path
import io,json,os,subprocess
import bpy
import numpy as np
from forebody_front_field import digest,coordinates
from forebody_enamel import Coat,wire,srgb
import forebody_cockpit_bind as joint
import forebody_clay_bind as clay

SCRIPT=Path(__file__).with_name('forebody_cowl_packet.py')
MARK='Forward return'
STAMP='Cowl issue'


def name(code,index):return '%s / front collar / %04d'%(code,index)


def create(root,code):
    return receive(root,code,SCRIPT,STAMP,'Cowl',name,2)


def receive(root,code,script,stamp,kind,label_for,count):
    packet=subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(script),str(root),code],
                          stdout=subprocess.PIPE,check=True,cwd=script.parents[2],timeout=600)
    with np.load(io.BytesIO(packet.stdout),allow_pickle=False)as data:
        plan=json.loads(data['manifest'].tobytes())
        assert plan['code']==code and plan['script']==digest(script)
        assert plan['source']==digest(root/(code+'-'+kind+'.step'))
        assert plan['checks']==digest(root/'Checks'/(code+'-'+kind+'.json'))
        frame={}
        for job in plan['jobs']:
            i=job['id']
            v,f,n=(data[str(i)+a]for a in 'vfn')
            label=label_for(code,i)
            m=bpy.data.meshes.new(label)
            assert m.name==label and job['error']<.0034 and job['fallbackCount']==0
            m.vertices.add(len(v));m.loops.add(f.size);m.polygons.add(len(f))
            pos=v+np.array(job['origin'])
            m.vertices.foreach_set('co',np.ascontiguousarray(pos*.001,dtype='f').ravel())
            m.loops.foreach_set('vertex_index',f.ravel())
            m.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            m.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            m.update(calc_edges=True)
            assert not m.validate(clean_customdata=False)and 2*len(m.edges)==f.size
            m.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767.).tolist())
            m[stamp]=plan['source']
            m['STEP volume mm3']=job['exact']
            m.materials.append(None)
            m.update()
            assert m.has_custom_normals and job['triangles']==len(f)
            frame[i]=m
    assert len(frame)==count
    return plan,frame


def library(root,deck):
    return shared_meshes(root,deck,'cowl',STAMP,name,2)


def shared_meshes(root,deck,kind,stamp,label_for,count):
    plan=deck['tip'][kind]
    names={label_for(deck['code'],r['id']):r['id'] for r in plan['jobs']}
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False)as (a,b):
        assert set(names)<=set(a.meshes)
        b.meshes=list(names)
    frame={names[m.name]:m for m in b.meshes}
    assert len(frame)==count and all(m.library and m[stamp]==plan['source']for m in frame.values())
    return frame


def lacquer(plan):
    code=plan['code']
    key=code+' / Cockpit return'
    if key in bpy.data.materials:
        material=bpy.data.materials[key]
        assert material.get(STAMP)==plan['source']
        return material
    material=bpy.data.materials.new(key)
    material[STAMP]=plan['source']
    material.use_nodes=True
    shade,width,metal,coat=plan['resin']
    if code=='VF-26':
        width,coat,metal=.471,.051,.052
    material.diffuse_color=srgb(shade)
    material.roughness=width
    material.metallic=metal
    b=material.node_tree
    p,=[q for q in b.nodes if q.type=='BSDF_PRINCIPLED']
    for k,v in [('Base Color',shade),('Metallic',metal),('Coat Weight',coat),
                ('Roughness',width),('Coat Roughness',.136 if metal>.2 else .205),
                ('Specular IOR Level',.111 if code=='VF-26' else .242)]:
        wire(b,v,p.inputs[k])
    # The dark edge is a resin bonded skin. A low-amplitude 2/2 fabric
    # remains visible through the binder, never through the solid vinyl.
    if code in ('W17','SF-26','RB22','MCL40','MAC-26','VF-26'):
        g=bpy.data.node_groups.new('Tooling / '+code+' / warp and fill','ShaderNodeTree')
        g.interface.new_socket(name='Value',in_out='OUTPUT',socket_type='NodeSocketFloat')
        stop=g.nodes.new('NodeGroupOutput')
        lib=Coat.__new__(Coat)
        lib.g=g
        x,y,z=lib.xyz(lib.node('TexCoord','Surface coordinates').outputs['Object'])
        wire(g,lib.fabric(x,y,z),stop.inputs['Value'])
        if code=='VF-26':
            # Match the red stripe wrapping the exposed edge of the return.
            # The dark inboard panel is part of the arming panel graphic.
            g.interface.new_socket(name='Arm cover',in_out='OUTPUT',socket_type='NodeSocketColor')
            edge=lib.ramp(.174,.177,lib.calc('ABSOLUTE',y))
            pigment=lib.mix(edge,'191c25',shade,label='Lip of the red keyline')
            wire(g,pigment,stop.inputs['Arm cover'])
        lib.layout(stop)
        weave=b.nodes.new('ShaderNodeGroup')
        weave.node_tree=g
        if code=='VF-26':wire(b,weave.outputs['Arm cover'],p.inputs['Base Color'])
        weave.location=(-820.,190.)
        cut=b.nodes.new('ShaderNodeMapRange')
        cut.location=(-573.,250.)
        cut.inputs[3].default_value=width-.029
        cut.inputs[4].default_value=width+.026
        wire(b,weave.outputs[0],cut.inputs[0])
        wire(b,cut.outputs[0],p.inputs['Roughness'])
        relief=b.nodes.new('ShaderNodeBump')
        relief.location=(-348.,64.)
        relief.inputs['Strength'].default_value=.22
        relief.inputs['Distance'].default_value=.000039
        wire(b,weave.outputs[0],relief.inputs['Height'])
        wire(b,relief.outputs['Normal'],p.inputs['Normal'])
    return material


def mount(sc,plan,frame,blank=False,paint=True):
    assert STAMP not in sc
    if blank:
        anchor=next(o for o in sc.objects if o.get('Part')=='Halo foot')
        surface=anchor.active_material
    else:
        choices=[o for o in sc.objects if o.get(joint.KEY)=='6-paint']
        if len(choices)!=1:
            choices=[o for o in sc.objects if o.name.startswith('Halo')and o.active_material and
                     ('Livery'in o.name or o.active_material.get('Finish')=='Arch')]
        anchor,=choices
        surface=lacquer(plan)if paint else anchor.active_material
    assert surface
    for rec in plan['jobs']:
        i=rec['id']
        obj=bpy.data.objects.new(rec['title'],frame[i])
        sc.collection.objects.link(obj)
        obj.material_slots[0].link='OBJECT'
        obj.material_slots[0].material=surface
        obj[MARK]=i
        obj['Part']=rec['part']
        obj['Group']=rec['group']
        if blank:obj.location.x=plan['shift']
        else:
            obj.parent=anchor.parent
            obj.matrix_parent_inverse=anchor.matrix_parent_inverse
            obj.matrix_basis=anchor.matrix_basis
    sc[STAMP]=plan['source']
    bpy.context.view_layer.update()
    return inspect(sc,plan,blank,paint)


def inspect(sc,plan,blank=False,paint=True):
    assert sc[STAMP]==plan['source']
    jobs={q['id']:q for q in plan['jobs']}
    result={}
    for ob in sc.objects:
        if MARK not in ob:continue
        i=ob[MARK]
        m=ob.data
        assert str(i)not in result and not ob.hide_render and ob.visible_get()
        assert m.has_custom_normals and m[STAMP]==plan['source']
        assert ob.active_material and len(m.polygons)==jobs[i]['triangles']
        assert np.max(abs(clay.bounds(coordinates(m))*1000.-jobs[i]['bounds']))<.002
        if blank:assert abs(ob.matrix_world[0][3]-plan['shift'])<1.e-6
        elif paint:assert ob.active_material[STAMP]==plan['source']
        result[str(i)]=len(m.polygons)
    assert len(result)==2
    return result
