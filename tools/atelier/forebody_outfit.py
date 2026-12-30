"""Scene-level installation of the standalone Display assembly in Cycles.

Match by source vertices AND face addresses before removing any geometry.
The originals, including the five different paint materials and procedural
weave, stay editable. Changes to a mobile camera never affect the base model.
"""
from pathlib import Path
from hashlib import sha256
import json,sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bpy
import numpy as np
from white_materials import build
from forebody_index import signals
from forebody_installation import installed,surface_deck,refine

read=lambda p:json.loads(p.read_bytes())
digest=lambda p:sha256(p.read_bytes()).hexdigest()
class Network:
    """Small, labelled native nodes for inspectable, reversible face selection."""
    def __init__(self,ob,name):
        self.name=name
        self.mod=ob.modifiers.new(name,'NODES')
        self.mod.show_expanded=False
        self.net=bpy.data.node_groups.new(ob.name+' / '+name,'GeometryNodeTree')
        self.net.is_modifier=True
        self.mod.node_group=self.net
        for tag in ('INPUT','OUTPUT'):
            self.net.interface.new_socket(name='Geometry',in_out=tag,socket_type='NodeSocketGeometry')
        self.input=self.add('NodeGroupInput',0,1)
        self.result=self.add('NodeGroupOutput',10,1)
    def add(self,kind,x,y,name='',**opts):
        n=self.net.nodes.new(kind)
        for k,v in opts.items():setattr(n,k,v)
        n.location=(x*232,y*193)
        n.width=174
        if name:n.label=name
        return n
    def tie(self,source,target):
        self.net.links.new(source,target)
    def ranges(self,records):
        index=self.add('GeometryNodeInputIndex',0,-2,'Source face')
        sign=None
        for j,r in enumerate(records):
            first,stop=r['start'],r['end']
            hit=self.add('ShaderNodeMath',1.2,-1.-j*1.4,str(r['id']+1)+'  •  '+str(first)+' – '+str(stop-1),operation='COMPARE')
            self.tie(index.outputs[0],hit.inputs[0])
            hit.inputs[1].default_value=(first+stop-1)*.5
            hit.inputs[2].default_value=(stop-first)*.5-.02
            mask=hit.outputs[0]
            if sign is not None:
                mix=self.add('FunctionNodeBooleanMath',2+j*.86,-j*1.25,operation='OR')
                self.tie(sign,mix.inputs[0])
                self.tie(mask,mix.inputs[1])
                sign=mix.outputs[0]
            else:sign=mask
        assert sign is not None
        return sign
    def trim(self,records):
        mask=self.ranges(records)
        end=self.add('GeometryNodeDeleteGeometry',1.9+len(records),1,'Keep original UVs',domain='FACE',mode='ALL')
        self.tie(self.input.outputs[0],end.inputs['Geometry'])
        self.tie(mask,end.inputs['Selection'])
        self.tie(end.outputs[0],self.result.inputs[0])
        self.result.location.x=end.location.x+268

def cured(original,code,resin):
    m=original.copy()
    m.name=code+' • Front return / clear resin'
    t=m.node_tree
    b=next(n for n in t.nodes if n.type=='BSDF_PRINCIPLED')
    metal,coat,weight,depth=resin
    def field(name,value):
        arg=b.inputs.get(name)
        assert arg is not None,(name,m.name)
        for link in list(arg.links):t.links.remove(link)
        arg.default_value=value
    for name,value in (('Coat Roughness',coat),('Coat Weight',weight),('Specular IOR Level',.296),
                       ('Metallic',metal),('Anisotropic',.322)):
        field(name,value)
    arg=b.inputs['Roughness']
    if arg.is_linked:
        source=arg.links[0].from_socket
        remap=t.nodes.new('ShaderNodeMath')
        remap.operation='MULTIPLY_ADD'
        remap.label='Cured return • scatter'
        remap.location=b.location.x-220,b.location.y+182
        remap.inputs[1].default_value=.47
        remap.inputs[2].default_value=.088+.64*coat
        t.links.new(source,remap.inputs[0])
        t.links.new(remap.outputs[0],arg)
    else:arg.default_value=.21+.54*coat
    node=b.inputs['Normal']
    if node.is_linked:
        wave=node.links[0].from_node
        if wave.type=='BUMP':
            wave.inputs['Distance'].default_value=depth*.001
            wave.inputs['Strength'].default_value=.34
    return m

def alloy(name):
    finishes={'Titanium':('ACADA8',.278,.91,.086,1940.,.000012),
              'Black ox':('494946',.255,.89,.052,1370.,.000010),
              'Bearing':('C4B396',.223,.94,.047,2130.,.000009)}
    kind=name.split(' • ')[1]
    return bpy.data.materials.get(name) or build(name,*finishes[kind],'brushed')

def hash_geometry(mesh):
    v=np.empty((len(mesh.vertices),3),'f')
    faces=np.empty(len(mesh.loops),'i')
    mesh.vertices.foreach_get('co',v.ravel())
    mesh.loops.foreach_get('vertex_index',faces)
    a=v[:,[0,2,1]].copy()
    a[:,2]*=-1.
    return sha256(faces).hexdigest(),sha256(a).hexdigest()

def replaceable_hood(ob,mesh,cut):
    """Carry over AMR26's alternate Bahrain surface, clear of the new seats.

    This is an exact lookup on shared ring coordinates. The Boolean holes
    begin after x=1.3 m, aft of every relocated station in the cooling bank.
    The index and UV streams of the alternate source must be unchanged.
    """
    from track_amr_kit import coords,NORMAL
    m=ob.data
    assert hash_geometry(mesh)[0]==cut['indices']
    before,after=coords(m),coords(mesh)
    assert len(before)==len(after)
    faces=np.empty(len(m.loops),'i')
    m.loops.foreach_get('vertex_index',faces)
    lo,hi,ids=cut['omit'][0]
    assert len(cut['omit'])==len(ids)==1
    used=np.unique(faces[3*lo:3*hi])
    uv=np.empty((len(m.loops),2),'f')
    other=np.empty_like(uv)
    m.uv_layers['Paint'].uv.foreach_get('vector',uv.ravel())
    mesh.uv_layers['Paint'].uv.foreach_get('vector',other.ravel())
    assert np.array_equal(uv,other)
    normals=np.empty_like(before)
    m.attributes[NORMAL].data.foreach_get('vector',normals.ravel())
    assert np.max(np.abs(np.linalg.norm(normals[used],axis=1)-1.))<.0001
    moved=used[(before[used]!=after[used]).any(axis=1)]
    assert len(moved)>100 and before[moved,0].max()<1.12 and after[moved,0].max()<1.12
    targets={}
    for v in moved:
        key=tuple(before[v])
        if key in targets:assert np.array_equal(after[v],after[targets[key]])
        targets[key]=v
    def rebase(points,axis):
        matched=set()
        for j,p in enumerate(points):
            key=tuple(p)
            if key in targets:
                i=targets[key]
                points[j]=after[i]
                axis[j]=normals[i]
                matched.add(key)
        assert matched==set(targets),(ob.name,len(matched),len(targets))
        print('Cooling bank',ob.name,len(matched),'unchanged UVs',flush=True)
    return rebase

def seat(scene,root,code):
    record=signals(root,code)
    doc=read(root/record['file'])
    raw=(root/record['buffer']).read_bytes()
    assert doc['asset']['extras']['installed']['source']==record['sources'][code+'.glb']
    assert scene['Source model SHA-256']==doc['asset']['extras']['installed']['source']
    original=[]
    bymaterial={}
    banks={}
    for s in record['cuts']:
        candidates=[o for o in scene.objects if o.type=='MESH'
                   and len(o.data.vertices)==s['verts'] and len(o.data.polygons)==s['faces']]
        match=[o for o in candidates if hash_geometry(o.data)==(s['indices'],s['xyz'])]
        assert len(match)==1,(code,scene['Atelier view'],s['group'],s['type'],[x.name for x in candidates])
        ob=match[0]
        assert ob.active_material and ob.visible_get() and not ob.hide_render
        assert np.abs(np.asarray(ob.matrix_world)-np.eye(4)).max()<.000002,(code,ob.name,ob.matrix_world[:])
        if ob.modifiers:
            # The W17 cockpit pass assigns materials by original face ID.
            # It must run before the cuts and preserve their address space.
            evaluated=ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            if code=='AMR26' and scene['Atelier view']=='survey' and s['group']in (3,4) and s['type']=='paint':
                banks[s['group']]=replaceable_hood(ob,evaluated,s)
            else:
                assert hash_geometry(evaluated)==(s['indices'],s['xyz']),(code,ob.name,ob.modifiers.keys())
        count=sum(hi-lo for lo,hi,_ in s['omit'])
        detailed=[dict(start=a,end=b,id=ids[0])for a,b,ids in s['omit']]
        # Match the editable scenes for airbox hardware used by the Bahrain survey.
        can_exchange = (s['group']==5 and s['verts']=={'RB22':9730,'VF-26':6258}.get(code))
        Network(ob,'Original sections' if can_exchange else 'Superseded fittings').trim(detailed)
        original.append((ob,s['faces']-count))
        bymaterial[s['group'],s['type']]=ob.active_material
    graph=bpy.context.evaluated_depsgraph_get()
    for ob,left in original:
        mesh=ob.evaluated_get(graph).data
        assert len(mesh.polygons)==left,(ob.name,left,len(mesh.polygons))
    plated=bpy.data.collections.new(code+' • Display')
    scene.collection.children.link(plated)
    def stream(idx):
        a=doc['accessors'][idx]
        v=doc['bufferViews'][a['bufferView']]
        assert v['buffer']==1 and 'byteOffset'not in a
        dtype={5123:'<H',5125:'<I',5126:'<f'}[a['componentType']]
        data=np.frombuffer(raw,dtype=dtype,offset=v['byteOffset'],count=v['byteLength']//np.dtype(dtype).itemsize)
        return data.reshape(a['count'],-1)
    def position(index):
        v=stream(index)[:,[0,2,1]].copy()
        v[:,1]*=-1.
        return v
    def material(primitive,group):
        data=doc['materials'][primitive['material']]
        name=data['name']
        if name=='Cured return':
            layer=data['extensions']['KHR_materials_clearcoat']
            details=[data['pbrMetallicRoughness']['metallicFactor'],layer['clearcoatRoughnessFactor'],
                     layer['clearcoatFactor'],data['extras']['towRelief']]
            return cured(bymaterial[1,0],code,details)
        if name.startswith('Rear • '):return alloy(name)
        tag={'Twill carbon':0,'Anodised alloy':6,'Machined alloy':7,'Inner lining':8,'Livery.circuit':'paint'}[name]
        # A cut may expose a previously hidden liner. Use the same dark
        # lining as the chassis in that case, never the sponsor livery.
        if tag==8 and (group,tag)not in bymaterial:return bymaterial[0,8]
        return bymaterial[group,tag]
    count=0
    for node in doc['nodes'][record['baseMeshes']:]:
        group=node['extras']['group']
        for prim in doc['meshes'][node['mesh']]['primitives']:
            entry=prim['attributes']
            mat=material(prim,group)
            pts=position(entry['POSITION'])
            norm=position(entry['NORMAL'])
            if group in banks and 'TEXCOORD_0'in entry:
                banks.pop(group)(pts,norm)
            indices=stream(prim['indices']).ravel().astype('i')
            name=node['name']+' • '+mat.name
            mesh=bpy.data.meshes.new(name)
            mesh.vertices.add(len(pts))
            mesh.vertices.foreach_set('co',pts.ravel())
            mesh.loops.add(len(indices))
            mesh.loops.foreach_set('vertex_index',indices)
            mesh.polygons.add(len(indices)//3)
            mesh.polygons.foreach_set('loop_start',np.arange(0,len(indices),3,dtype='i'))
            mesh.polygons.foreach_set('use_smooth',np.ones(len(indices)//3,bool))
            mesh.update(calc_edges=True)
            assert not mesh.validate(clean_customdata=False),(code,name)
            if 'TEXCOORD_0'in entry:
                uv=stream(entry['TEXCOORD_0'])[indices].copy()
                uv[:,1]=1.-uv[:,1]
                mesh.uv_layers.new(name='Paint',do_init=False).uv.foreach_set('vector',uv.ravel())
            mesh.normals_split_custom_set_from_vertices(norm.tolist())
            mesh.materials.append(mat)
            obj=bpy.data.objects.new(name,mesh)
            plated.objects.link(obj)
            obj['Fitted part']=node['name']
            count+=len(mesh.polygons)
    bpy.context.view_layer.update()
    assert not banks
    assert count==record['triangles']['installed'] and len(plated.objects)==len(record['blocks'])
    assert all(o.visible_get() and not o.hide_render for o in plated.objects)
    if 'front'in record:
        from forebody_front_field import apply_painted
        count_changed=apply_painted(scene,root,code,record['installed'])
        assert count_changed==record['front']['affected']
        print('Front details',code,count_changed,flush=True)
    elif code=='MCL40':
        from forebody_crown_patch import field,install,target
        guide=field(root)
        assert guide['digest']==record['installed']
        install(target(scene,False),guide)
    scene['Display model']=record['installed']
    scene['Display triangles']=count
    print('Mounted',code,scene['Atelier view'],count,flush=True)
    return record['installed']

def frame(o,code,view):
    import track_studio as studio
    deck=surface_deck(o.models,code)
    mark=installed(o.models,code,deck)
    if view!='angle':
        sc=studio.setup(o,code,view)
        seat(sc,o.models,code)
        refine(sc,o.models,code,view,mark,deck)
        assert sc['Display model']==mark['installed'] and sc['Atelier view']==view
        return sc
    # Do not change the calibrated full-track camera to a generic showroom pose.
    from white_build import set_device
    rec=read(o.models/'Checks'/(code+'-Finish.json'))
    assembly=o.models/deck['file']
    assert digest(o.models/'Checks'/(code+'-Finish.json'))==mark['sources'][code+'-Finish.json']
    bpy.ops.wm.open_mainfile(filepath=str(assembly),load_ui=False,use_scripts=False)
    sc=bpy.data.scenes[deck.get('scenes',rec['cars'])['2']['name']]
    bpy.context.window.scene=sc
    assert sc.camera and not sc.library and not any(lib.is_missing for lib in bpy.data.libraries)
    assert all(n.scene==sc for n in sc.compositing_node_group.nodes if n.type=='R_LAYERS')
    assert sum('Recessed kit'in ob for ob in sc.objects)==rec['cars']['2']['count']
    assert sum('Return STEP'in ob for ob in sc.objects)==1
    sc['Display model']=mark['installed']
    sc['Source model SHA-256']=mark['sources'][code+'.glb']
    r=sc.render
    r.use_border=False
    r.resolution_percentage=100
    r.resolution_y=round(o.width*r.resolution_y/r.resolution_x)
    r.resolution_x=o.width
    r.image_settings.file_format='PNG'
    r.image_settings.color_mode='RGB'
    r.image_settings.color_depth='8'
    r.use_persistent_data=False
    assert r.resolution_y*16==r.resolution_x*9
    sc.cycles.samples=o.samples
    set_device(sc,o.device)
    return sc

def exposure(o,code,view,png,log):
    sc=frame(o,code,view)
    r=sc.render
    report=dict(scene=view,code=code,glb=sc['Source model SHA-256'],display=sc['Display model'],
                method=digest(Path(__file__)),resolution=[r.resolution_x,r.resolution_y],
                engine=r.engine,samples=sc.cycles.samples,version=bpy.app.version_string,
                lens=sc.camera.data.lens,exposure=sc.view_settings.exposure)
    if view=='angle':report['assembly']=surface_deck(o.models,code)['sha256']
    else:report.update(triangles=sc['Display triangles'],gallery=sc.get('Forebody light'),
                       assembly=sc['Body library'],joints=sc['Replaced joints'],nose=sc['Nose selection'])
    assert r.resolution_percentage==100 and r.engine=='CYCLES'
    r.filepath=str(png)
    print('Photograph',code,view,report['resolution'],sc.cycles.samples,flush=True)
    bpy.ops.render.render(write_still=True,scene=sc.name)
    report['png']=digest(png)
    temp=log.with_suffix('.pending')
    assert not temp.is_symlink() and not temp.exists()
    temp.write_text(json.dumps(report,indent=1,allow_nan=False),encoding='utf8')
    temp.replace(log)

if __name__=='__main__':
    # Dry run all geometry binds before submitting an exposure to Cycles.
    import track_studio as studio
    o=studio.arguments()
    for c in o.cars:
        for view in o.views:
            sc=frame(o,c,view)
            assert sc['Display model']==installed(o.models,c)['installed']
            print('Staged',c,view,sc.camera.name,sc.render.resolution_x,sc.render.resolution_y,flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
