"""A portable Blender station for the machined 2026 cockpit interfaces.

Compact, physically separate, independently editable trimmed bodies. The
exploded positions are for inspection, not an assembly instruction.
"""
from pathlib import Path
import sys,os,json,io,subprocess,hashlib,math
from mathutils import Vector
import bpy
import numpy as np

src=Path(__file__).resolve().parent
sys.path.insert(0,str(src))
models=Path(sys.argv[sys.argv.index('--')+1]).resolve()
work=Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
audit=work/'audit'
stage=work/'profile'
target=models/'Halo.blend'
testfile=models/'.Halo.pending.blend'
receipt=models/'Checks'/'Halo.json'
CODES=('W17','SF-26','MCL40','RB22','AMR26','A526','FW48','VCARB-03','VF-26','R26','MAC-26')
DESCRIPTION={1:'01   装配   ·   Assembled',42:'02   分解   ·   Exploded',
             66:'03   前支柱   ·   Post',83:'04   后安装位   ·   Socket',
             101:'05   销轴   ·   Pin detail'}
GEO_CODE='CAD id'
STYLE={'Survival cell and nose':'Chalk','Cockpit shoulder rail':'Chalk','AMR26 raised shoulder':'Chalk',
       'Nose camera':'Graphite','Camera window':'Optics','Halo post':'Clear carbon',
       'Halo':'Clear carbon','Halo fairing':'Graphite','Halo crown vane':'Satin carbon',
       'Halo foot':'Graphite','Halo retention collar':'Titanium','Halo retention pin':'Pin'}
PIGMENTS={'Chalk':((.668,.664,.638),.43,0.,.06),'Core':((.238,.257,.276),.52,.05,.014),
          'Satin carbon':((.012,.014,.017),.383,.09,.1),
          'Graphite':((.026,.029,.035),.313,.29,.18),
          'Clear carbon':((.007,.0086,.011),.301,.079,.21),
          'Optics':((.011,.032,.046),.088,.62,.8),
          'Titanium':((.39,.365,.33),.234,.985,.03),
          'Pin':((.508,.527,.559),.184,.98,.023),
          'Studio':((.013,.015,.019),.63,.0,0.)}


def sha(path):
    with open(path,'rb')as fp:return hashlib.file_digest(fp,'sha256').hexdigest()


def get(p):return json.loads(p.read_bytes())


def write(p,data):
    t=p.with_suffix('.partial')
    assert not p.is_symlink()and not t.is_symlink()and not t.exists()
    t.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=1)+'\n',encoding='utf8')
    t.replace(p)


def loadset(code):
    print('Reopen',code,flush=True)
    cmd=[os.environ['ATELIER_FIT_PY'],'-B',str(src/'forebody_joint_mesh.py'),str(models),code]
    out=subprocess.run(cmd,stdout=subprocess.PIPE,check=True,cwd=src.parents[1],timeout=520)
    # Some OCCT versions print a transfer warning on stdout before the ZIP.
    with np.load(io.BytesIO(out.stdout),allow_pickle=False)as data:
        info=json.loads(data['meta'].tobytes())
        assert info['method']==sha(src/'forebody_joint_mesh.py')and info['code']==code
        for row in info['parts']:
            payload=[data[str(row['id'])+s]for s in 'vfnc']
            yield info,row,payload


def carbon_tile():
    """2/2 twill at 45 degrees. R is tow relief, G is bundle direction,
    B is the satin reflection across the slightly crowned fibre bundles."""
    y,x=np.mgrid[:384,:384]
    u,v=(x+.5)/96.,(y+.5)/96.
    f=((np.floor(u)-np.floor(v))%4)<2.
    w=np.where(f,u,v)
    warp=np.sin(np.pi*(w%1.))**.45
    along=np.where(f,v,u)
    end=np.clip(np.abs((along-np.floor(w)+1.)%2-1),0.,1.)
    micro=np.cos(w*(2*np.pi*12))*.027
    height=.13+.73*warp-.057*end+micro
    strength=.44+.134*f+.191*warp+.32*micro
    channels=np.stack([height,f,strength,np.ones_like(height)],-1)
    im=bpy.data.images.new('Carbon / 2 over 2 • 1.45 mm',width=384,height=384,alpha=False)
    im.colorspace_settings.name='Non-Color'
    im.pixels.foreach_set(channels.astype('f').ravel())
    im.update()
    im.pack()
    return im


def relief(nt,mat,image,coord,bump,roughness):
    def add(kind,u,v,label,**kw):
        n=nt.nodes.new('ShaderNode'+kind)
        n.location=(u,v)
        n.label=label
        for k,val in kw.items():setattr(n,k,val)
        return n
    link=nt.links.new
    uv=add('VectorMath',-1400,-445,'Four bundles per repeat',operation='SCALE')
    uv.inputs[3].default_value=1./(.00145*4.)
    link(coord.outputs['Object'],uv.inputs[0])
    tex=add('TexImage',-1160,-445,'2 / 2 twill',projection='BOX',projection_blend=.18,
            interpolation='Linear',extension='REPEAT',image=image)
    link(uv.outputs[0],tex.inputs[0])
    split=add('SeparateColor',-820,-445,'Relief • direction • sheen')
    link(tex.outputs['Color'],split.inputs[0])
    normal=add('Bump',-305,-482,'Fibre crowns under resin')
    normal.inputs['Strength'].default_value=.235
    normal.inputs['Distance'].default_value=.000052
    link(split.outputs[0],normal.inputs['Height'])
    link(bump.outputs['Normal'],normal.inputs['Normal'])
    link(normal.outputs['Normal'],mat.inputs['Normal'])
    weight=add('MapRange',-596,-740,'Reflection across tows')
    weight.inputs[3].default_value=.36
    weight.inputs[4].default_value=1.47
    link(split.outputs[2],weight.inputs[0])
    colour=add('VectorMath',-328,-756,'Bundle value',operation='SCALE')
    colour.inputs[0].default_value=mat.inputs['Base Color'].default_value[:3]
    link(weight.outputs[0],colour.inputs[3])
    link(colour.outputs[0],mat.inputs['Base Color'])
    shift=add('Math',-549,-460,'Warp / weft',operation='MULTIPLY_ADD')
    shift.inputs[1].default_value=.070
    shift.inputs[2].default_value=-.035
    link(split.outputs[1],shift.inputs[0])
    add_r=add('Math',-89,-490,'Satin ground',operation='ADD')
    link(shift.outputs[0],add_r.inputs[0])
    link(roughness.outputs[0],add_r.inputs[1])
    link(add_r.outputs[0],mat.inputs['Roughness'])
    # The clear outer film has a much weaker normal than the weave.
    link(bump.outputs['Normal'],mat.inputs['Coat Normal'])


def materials():
    tile=carbon_tile()
    result={}
    for key,(base,rough,metal,coat) in PIGMENTS.items():
        m=bpy.data.materials.new('Atelier   /   '+key)
        m.diffuse_color=(*base,1.)
        m.roughness=rough;m.metallic=metal
        m.use_nodes=True
        nt=m.node_tree
        shader=nt.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(*base,1.)
        if key in ('Satin carbon','Clear carbon'):
            shader.inputs['Specular IOR Level'].default_value=.306
        shader.inputs['Metallic'].default_value=metal
        shader.inputs['Roughness'].default_value=rough
        shader.inputs['Coat Weight'].default_value=coat
        shader.inputs['Coat Roughness'].default_value=.12 if key=='Optics' else .166
        if key in ('Titanium','Pin'):
            aniso,=[k for k in shader.inputs if k.name.startswith('Anisotropic') and 'Rotation' not in k.name]
            aniso.default_value=.55
        if key in ('Chalk','Graphite','Clear carbon','Satin carbon','Titanium','Pin'):
            coord=nt.nodes.new('ShaderNodeTexCoord');coord.location=(-1160,190)
            noise=nt.nodes.new('ShaderNodeTexNoise');noise.location=(-760,190)
            metal=key in ('Titanium','Pin')
            noise.inputs['Scale'].default_value=1200 if not metal else 150
            noise.inputs['Detail'].default_value=2.2
            inp=coord.outputs['Object']
            if metal:
                brush=nt.nodes.new('ShaderNodeVectorMath')
                brush.operation='MULTIPLY';brush.inputs[1].default_value=(1,1,24)
                brush.location=(-970,115)
                nt.links.new(inp,brush.inputs[0]);inp=brush.outputs[0]
            nt.links.new(inp,noise.inputs['Vector'])
            rough_node=nt.nodes.new('ShaderNodeMapRange');rough_node.location=(-325,145)
            rough_node.inputs[3].default_value=rough-.053
            rough_node.inputs[4].default_value=rough+.053
            nt.links.new(noise.outputs['Fac'],rough_node.inputs[0])
            nt.links.new(rough_node.outputs['Result'],shader.inputs['Roughness'])
            stamp=nt.nodes.new('ShaderNodeBump');stamp.location=(-345,-140)
            stamp.inputs['Strength'].default_value=.13
            stamp.inputs['Distance'].default_value=.000008 if metal else .000018
            nt.links.new(noise.outputs['Fac'],stamp.inputs['Height'])
            nt.links.new(stamp.outputs['Normal'],shader.inputs['Normal'])
            if key in ('Satin carbon','Clear carbon'):
                relief(nt,shader,tile,coord,stamp,rough_node)
            if metal:
                chamfer=nt.nodes.new('ShaderNodeBevel');chamfer.location=(-108,-414)
                chamfer.label='Tool edge • 45 μm'
                chamfer.samples=6
                chamfer.inputs['Radius'].default_value=.000045
                nt.links.new(stamp.outputs['Normal'],chamfer.inputs['Normal'])
                nt.links.new(chamfer.outputs['Normal'],shader.inputs['Normal'])
        result[key]=m
    return result


def group(sc,key):
    g=bpy.data.collections.new(sc['Model']+'   /   '+key)
    sc.collection.children.link(g)
    return g


def seat(row):
    # Millimetres in the CAD frame, +Z upwards.
    name=row['name']
    return {'Survival cell and nose':(-28.,0.,-78.),'Cockpit shoulder rail':(0.,row['side']*47.,-78.),
           'AMR26 raised shoulder':(0.,row['side']*47.,-78.),
           'Nose camera':(-106.,0.,-4.),'Camera window':(-139.,0.,-4.),
           'Halo post':(-47.,0.,66.),'Halo fairing':(-13.,0.,230.),
           'Halo':(30.,0.,132.),'Halo crown vane':(44.,row['side']*49.,206.),
           'Halo foot':(0.,0.,8.),'Halo retention collar':(30.,0.,199.),
           'Halo retention pin':(30.,0.,249.)}[name]


def make_element(group,code,row,data,mats):
    vertices,faces,normals,cuts=data
    n=len(vertices);t=len(faces)
    assert n==row['vertices'] and t==row['triangles']
    label=code+' · '+str(row['id']).zfill(4)+'   '+row['title']
    mesh=bpy.data.meshes.new(label)
    mesh.vertices.add(n);mesh.loops.add(t*3);mesh.polygons.add(t)
    mesh.vertices.foreach_set('co',np.ascontiguousarray(vertices*.001).ravel())
    mesh.loops.foreach_set('vertex_index',np.ascontiguousarray(faces,dtype='i').ravel())
    mesh.polygons.foreach_set('loop_start',np.arange(t,dtype='i')*3)
    mesh.materials.append(mats[STYLE[row['name']]])
    if row['section']:
        mesh.materials.append(mats['Core'])
        mesh.polygons.foreach_set('material_index',cuts.astype('i'))
    mesh.polygons.foreach_set('use_smooth',np.ones(t,dtype=bool))
    mesh.update(calc_edges=True)
    if mesh.validate(clean_customdata=False):raise ValueError('Mesh changed '+label)
    mesh.normals_split_custom_set((normals.reshape(-1,3).astype('f')/32767).tolist())
    assert len(mesh.edges)==t*3//2 and mesh.has_custom_normals
    obj=bpy.data.objects.new(label,mesh)
    group.objects.link(obj)
    obj[GEO_CODE]=row['id'];obj['Part']=row['name'];obj['Side']=row['side']
    obj['STEP volume (cubic mm)']=row['exact']
    obj['Section window']=bool(row['section'])
    obj['STEP origin (mm)']=row['origin']
    p=Vector(row['origin'])*.001
    d=Vector(seat(row))*.001
    # Preserve one physical copy per part in all states.
    for f,amount in [(1,0.),(7,0.),(37,1.),(47,1.),(63,0.),(83,0.),(101,1.),(112,1.)]:
        obj.location=p+d*amount
        obj.keyframe_insert(data_path='location',frame=f)
    return obj


def point(obj,p):
    obj.rotation_euler=(Vector(p)-obj.location).to_track_quat('-Z','Y').to_euler()


def add_camera(sc,rig,key,focus,at,lens,shift=0.):
    data=bpy.data.cameras.new(sc['Model']+'  /  '+DESCRIPTION[key])
    data.lens=lens;data.sensor_width=36;data.clip_start=.001;data.clip_end=120.
    data.shift_y=shift
    data.shift_x={1:.026,42:.034}.get(key,0.)
    obj=bpy.data.objects.new(data.name,data);rig.objects.link(obj)
    obj.location=at;point(obj,focus);obj.hide_select=True
    marker=sc.timeline_markers.new(DESCRIPTION[key],frame=key);marker.camera=obj
    return obj


def studio(sc,mats):
    c=group(sc,'04   摄影机与柔光箱')
    sc.world=bpy.data.worlds.new(sc['Model']+'  /  Gallery')
    sc.world.use_nodes=True
    background=sc.world.node_tree.nodes.get('Background')
    # Match the distant deck on primary rays. Keep the original wrap
    # for illumination and glossy paths, including the weave.
    tree=sc.world.node_tree
    incoming=tree.nodes.new('ShaderNodeLightPath')
    colour=tree.nodes.new('ShaderNodeMixRGB')
    incoming.location=(-642,-75);colour.location=(-294,179)
    colour.inputs[1].default_value=(.174,.196,.231,1.)
    colour.inputs[2].default_value=(.0058,.0064,.0082,1.)
    tree.links.new(incoming.outputs['Is Camera Ray'],colour.inputs[0])
    tree.links.new(colour.outputs[0],background.inputs['Color'])
    background.inputs['Strength'].default_value=.195
    for i,(place,aim,width,height,power,colour) in enumerate([
        ((-1.8,-1.5,2.47),(-.62,0.,.66),1.42,.82,109,(1.,.927,.836)),
        ((-.32,1.54,1.92),(-.49,0.,.78),2.75,.24,157,(.823,.902,1.)),
        ((.45,-.92,1.63),(.10,0.,.68),.76,.054,34,(.967,.984,1.)),
        ((-.86,.06,2.61),(-.38,0.,.65),1.93,.73,84,(1.,.99,.964)),
        ((-.68,-1.48,.86),(-.75,0.,.81),.24,1.1,18,(.72,.81,1.))]):
        lamp=bpy.data.lights.new(sc['Model']+' / '+str(i+1).zfill(2),'AREA')
        lamp.shape='RECTANGLE';lamp.size=width;lamp.size_y=height
        lamp.energy=power;lamp.color=colour
        obj=bpy.data.objects.new(lamp.name,lamp);c.objects.link(obj)
        obj.location=place;point(obj,aim);obj.hide_select=True
    deck=bpy.data.meshes.new(sc['Model']+'  /  Slate')
    deck.from_pydata([(-64,-64,0.),(64,-64,0.),(64,64,0.),(-64,64,0.)],[],[(0,1,2,3)])
    deck.materials.append(mats['Studio'])
    deck.update()
    obj=bpy.data.objects.new(deck.name,deck);c.objects.link(obj)
    obj.hide_select=True
    for frame,height in ((1,.501),(7,.501),(37,.423),(47,.423),(63,.501),(83,.501),(101,.423),(112,.423)):
        obj.location.z=height;obj.keyframe_insert(data_path='location',frame=frame)
    # Elevate the split-view framing enough to include every service part.
    sc.camera=add_camera(sc,c,1,(-.451,0.,.672),(-2.14,-2.63,1.74),57.)
    add_camera(sc,c,42,(-.45,0.,.739),(-1.48,-3.145,1.54),56.)
    add_camera(sc,c,66,(-.782,0.,.736),(-1.458,-.942,.897),62.,.012)
    add_camera(sc,c,83,(.139,-.233,.701),(.454,-.551,1.057),84.,.036)
    add_camera(sc,c,101,(.162,-.241,.919),(.462,-.625,1.269),69.)
    for item in c.objects:
        if item.type in ('CAMERA','LIGHT'):item.hide_viewport=False
    sc.frame_start=1;sc.frame_end=112
    sc.unit_settings.system='METRIC';sc.unit_settings.length_unit='MILLIMETERS'
    sc.render.engine='CYCLES'
    sc.render.fps=24
    sc.render.resolution_percentage=100;sc.render.resolution_x=2160;sc.render.resolution_y=1215
    sc.render.filepath=str(stage/'Halo-')
    sc.cycles.samples=96;sc.cycles.max_bounces=5;sc.cycles.use_denoising=True
    sc.cycles.use_adaptive_sampling=True;sc.cycles.adaptive_threshold=.017
    sc.view_settings.view_transform='AgX'
    sc.view_settings.look='AgX - Medium High Contrast'
    sc.view_settings.exposure=-.36
    sc.frame_set(1)

def switch(sc,frame):
    bpy.context.window.scene=sc
    sc.frame_set(frame)
    cam=next(t.camera for t in sc.timeline_markers if t.frame==frame)
    sc.camera=cam
    bpy.context.view_layer.update()


def build(cars):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats=materials()
    info={}
    for i,code in enumerate(cars):
        title='%02d   %s   ·   Halo'%(CODES.index(code)+1,code)
        sc=bpy.data.scenes[0]if i==0 else bpy.data.scenes.new(title)
        sc.name=title;sc['Model']=code
        buckets=[group(sc,label)for label in ('01   座舱剖块','02   主环和支柱','03   定位与紧固')]
        for rec,row,pack in loadset(code):
            slot=0 if row['section']else 2 if row['name'].startswith('Halo retention')else 1
            make_element(buckets[slot],code,row,pack,mats)
        info[code]=rec
        sc['Parts']=len(rec['parts'])
        sc['Checks']='Checks/Halo.json'
        studio(sc,mats)
        print('Assembled',code,sc['Parts'],rec['triangles'],flush=True)
    manual=bpy.data.texts.new('00   READ ME   ·   拆检指南')
    manual.write('PADDOCK   /   2026     HALO\n\n'
      '在顶部切换车队。选中时间线，按左右方向键或直接输入帧号。小键盘 0 进入相机视图。\n'
      '1  装配全貌      42  分解      66  前支柱      83  后安装位      101  销轴拆解\n\n'
      '单体壳与两侧肩轨保留局部剖块，切面深灰。所有可选零件均来自本车已修整的 STEP 实体。\n'
      '在自定义属性中可以查看原件编号、侧别及体积。文件中的单位为米，面板显示为毫米。\n'
      '分解位移为检查视线而设，内部配合属展示模型推定，不能作维修或生产依据。\n')
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.clip_start=.001
            space.region_3d.view_perspective='CAMERA'
            space.region_3d.view_camera_zoom=15.
            space.shading.type='SOLID'
            space.shading.color_type='MATERIAL'
            space.shading.light='STUDIO'
            space.overlay.show_overlays=False
    return info


def camera_view(sc):
    scale=bpy.context.preferences.system.ui_scale
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                region=area.spaces.active
                region.camera=sc.camera
                region.region_3d.view_perspective='CAMERA'
                region.overlay.show_overlays=False


def verify(rows):
    assert len(bpy.data.scenes)==len(rows) and not len(bpy.data.libraries)
    assert not [im for im in bpy.data.images if im.source=='FILE' and im.filepath]
    total=0
    for sc in bpy.data.scenes:
        code=sc['Model']
        report=rows[code]
        assert report['method']==sha(src/'forebody_joint_mesh.py')
        assert all(sha(models/path)==value for path,value in report['source'].items())
        mapping={q['id']:q for q in report['parts']}
        assert len(mapping)==sc['Parts']
        bodies=[o for o in sc.objects if GEO_CODE in o]
        assert len(bodies)==len(mapping) and {o[GEO_CODE] for o in bodies}==set(mapping)
        for item in bodies:
            rec=mapping[item[GEO_CODE]]
            assert item['Part']==rec['name'] and item['Side']==rec['side']
            assert item.data.has_custom_normals and len(item.data.polygons)==rec['triangles']
        for f in DESCRIPTION:
            switch(sc,f)
            assert sc.camera and len(sc.timeline_markers)==5
            for item in bodies:
                rec=mapping[item[GEO_CODE]]
                point=Vector(rec['origin'])*.001
                if f in (42,101):point+=Vector(seat(rec))*.001
                if f==101 and rec['name'] in ('Halo retention pin','Halo retention collar') and rec['side']==-1:
                    from bpy_extras.object_utils import world_to_camera_view
                    for vertex in item.bound_box:
                        u,v,depth=world_to_camera_view(sc,sc.camera,item.matrix_world@Vector(vertex))
                        assert .06<u<.94 and .06<v<.94 and depth>0,(code,rec['name'],u,v,depth)
                assert (item.matrix_world.translation-point).length<.000004,(code,item.name,f)
        switch(sc,1)
        total+=len(bodies)
    switch(bpy.data.scenes[0],1)
    camera_view(bpy.context.scene)
    return total


def render(sc,f,w,samples,dst):
    switch(sc,f)
    sc.render.resolution_x=w;sc.render.resolution_y=round(w*9/16)
    sc.cycles.samples=samples
    from white_build import set_device
    set_device(sc,os.environ.get('ATELIER_JOINT_DEVICE','OPTIX'))
    sc.render.image_settings.file_format='PNG';sc.render.image_settings.color_mode='RGB'
    sc.render.filepath=str(dst)
    assert dst.parent in (stage,audit)and not dst.is_symlink()
    print('Exposure',sc.name,f,w,samples,flush=True)
    bpy.ops.render.render(write_still=True,scene=sc.name)
    assert dst.stat().st_size>10000


def main(args):
    assert __debug__ and stage.is_dir() and audit.is_dir() and not stage.is_symlink()
    mode=args[0]
    if mode=='pilot':
        cars=args[1:2]
        rec=build(cars)
        print('Checked',verify(rec),flush=True)
        for f in map(int,args[2:]):
            render(bpy.context.scene,f,1088,20,stage/('Joint-%d.png'%f))
    elif mode in ('verify','proof'):
        book=get(receipt)
        assert sha(target)==book['sha256']and sha(Path(__file__))==book['script']
        bpy.ops.wm.open_mainfile(filepath=str(target),load_ui=False,use_scripts=False)
        assert verify(book['cars'])==book['bodies']
        print('Reopened',book['bodies'],flush=True)
        if mode=='proof':
            for code in args[1:]:
                sc,=[q for q in bpy.data.scenes if q['Model']==code]
                for f in (1,42,66,83,101):
                    render(sc,f,1600,40,stage/('Joint-%d.png'%f))
                cmd=[os.environ['ATELIER_FIT_PY'],'-B',str(src/'forebody_joint_plate.py'),
                     str(models),str(work),code]
                subprocess.run(cmd,check=True,timeout=120,cwd=src.parents[1])
    elif mode=='publish':
        assert not any(p.exists() or p.is_symlink() for p in (target,receipt,testfile))
        try:
            rows=build(CODES)
            total=verify(rows)
            bpy.context.preferences.filepaths.save_version=0
            assert bpy.ops.wm.save_as_mainfile(filepath=str(testfile),compress=True,copy=True)=={'FINISHED'}
            bpy.ops.wm.open_mainfile(filepath=str(testfile),load_ui=False,use_scripts=False)
            assert verify(rows)==total
            book=dict(file=target.name,sha256=sha(testfile),bodies=total,cars=rows,script=sha(Path(__file__)))
            assert not target.exists() and not target.is_symlink()
            testfile.rename(target)
            write(receipt,book)
            print('Installed',target.name,total,flush=True)
        finally:
            if testfile.is_file()and not testfile.is_symlink():testfile.unlink()
    else:raise ValueError(mode)


main(sys.argv[sys.argv.index('--')+2:])
