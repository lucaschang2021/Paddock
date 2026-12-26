"""Physical look development using the same Paddock glTF, in Blender Cycles.

Designed for the bpy wheel. Each scene has a working camera, actual area
lights, a textured floor, optional haze and packed materials. No compositing
of vehicle images. Coordinates are in metres, Blender Z up.
"""
import argparse
import json
import math
from pathlib import Path
import struct
import tempfile
import time
import sys

if __name__=='__main__' and '--' in sys.argv:
    # Native Blender invocation. Also accepts the standalone bpy wheel.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    sys.argv=[str(__file__),*sys.argv[sys.argv.index('--')+1:]]

import bpy
from mathutils import Matrix, Vector
import numpy as np

from lights import panels, blender


def node(tree, kind, **options):
    result = tree.nodes.new('ShaderNode'+kind)
    for key,value in options.items():
        setattr(result,key,value)
    return result


def wire(tree, to, key, value):
    if isinstance(value,bpy.types.NodeSocket):
        tree.links.new(value,to.inputs[key])
    else:
        to.inputs[key].default_value = value
    return to


def arithmetic(tree, op, a, b=0):
    m = node(tree,'Math',operation=op)
    wire(tree,m,0,a)
    wire(tree,m,1,b)
    return m.outputs[0]


def remap(tree, val, lower, upper):
    return arithmetic(tree,'ADD',lower,arithmetic(tree,'MULTIPLY',val,upper-lower))


def noise(tree, coord, scale, detail=2.5, rough=.6):
    tex = node(tree,'TexNoise')
    wire(tree,tex,'Vector',coord)
    wire(tree,tex,'Scale',scale)
    wire(tree,tex,'Detail',detail)
    wire(tree,tex,'Roughness',rough)
    return tex.outputs[0]


def bump(tree, bsdf, height, distance, strength):
    b = node(tree,'Bump')
    wire(tree,b,'Height',height)
    wire(tree,b,'Distance',distance)
    wire(tree,b,'Strength',strength)
    wire(tree,bsdf,'Normal',b.outputs[0])


def split(tree, coord):
    return wire(tree,node(tree,'SeparateXYZ'),0,coord).outputs


def tinted(tree, value, color):
    mix = node(tree,'MixRGB',blend_type='MULTIPLY')
    wire(tree,mix,0,1.0)
    wire(tree,mix,1,value)
    wire(tree,mix,2,color)
    return mix.outputs[0]


def material(name):
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    t = m.node_tree
    return m,t,t.nodes.get('Principled BSDF')


def twill(t,bsdf,coord):
    x,y,z = split(t,coord)[:]
    y = arithmetic(t,'ADD',y,z)
    x = arithmetic(t,'ADD',x,arithmetic(t,'MULTIPLY',z,-.44))
    u = arithmetic(t,'MULTIPLY',arithmetic(t,'ADD',x,y),151)
    v = arithmetic(t,'MULTIPLY',arithmetic(t,'SUBTRACT',x,y),151)
    delta = arithmetic(t,'SUBTRACT',arithmetic(t,'FLOOR',u),arithmetic(t,'FLOOR',v))
    gate = arithmetic(t,'LESS_THAN',arithmetic(t,'FRACT',arithmetic(t,'MULTIPLY',delta,.25)),.5)
    yarn = arithmetic(t,'ADD',u,arithmetic(t,'MULTIPLY',gate,arithmetic(t,'SUBTRACT',v,u)))
    bulge = arithmetic(t,'SINE',arithmetic(t,'MULTIPLY',arithmetic(t,'FRACT',yarn),math.pi))
    fibre = arithmetic(t,'SINE',arithmetic(t,'MULTIPLY',yarn,math.tau*4))
    energy = arithmetic(t,'ADD',arithmetic(t,'MULTIPLY',bulge,.52),arithmetic(t,'MULTIPLY',gate,.47))
    energy = arithmetic(t,'ADD',energy,arithmetic(t,'MULTIPLY',fibre,.09))
    wire(t,bsdf,'Base Color',remap(t,energy,.0006,.035))
    wire(t,bsdf,'Roughness',remap(t,energy,.27,.142))
    wire(t,bsdf,'Metallic',.58)
    wire(t,bsdf,'Coat Weight',.36)
    wire(t,bsdf,'Specular IOR Level',.33)
    wire(t,bsdf,'Coat Roughness',.121)
    bump(t,bsdf,energy,.00029,.54)


def friction_surface(t,bsdf,coord):
    # The object origin is centred on the axle. Read the radial distance to
    # the axis so the friction tracks follow the disc when moved or rotated.
    x,_,z = split(t,coord)[:]
    distance = arithmetic(t,'SQRT',arithmetic(t,'ADD',arithmetic(t,'MULTIPLY',x,x),
                                              arithmetic(t,'MULTIPLY',z,z)))
    dust = noise(t,coord,723,1.65)
    path = arithmetic(t,'ADD',arithmetic(t,'MULTIPLY',distance,6180),dust)
    roughness = arithmetic(t,'SINE',path)
    cycle = arithmetic(t,'SINE',arithmetic(t,'MULTIPLY',distance,937))
    marks = arithmetic(t,'ADD',remap(t,roughness,.352,.648),arithmetic(t,'MULTIPLY',cycle,.121))
    wire(t,bsdf,'Base Color',tinted(t,(.152,.147,.139,1),remap(t,marks,.33,1.67)))
    wire(t,bsdf,'Roughness',remap(t,marks,.421,.203))
    bump(t,bsdf,marks,.000033,.31)


def material_from_gltf(entry,images):
    name = entry['name']
    m,t,bsdf = material(name)
    source = entry['pbrMetallicRoughness']
    coord = node(t,'TexCoord').outputs['Object']
    def map_image(index):
        return node(t,'TexImage',image=images[index],interpolation='Linear').outputs[0]
    coat = entry.get('extensions',{}).get('KHR_materials_clearcoat',{})
    wire(t,bsdf,'Coat Weight',coat.get('clearcoatFactor',0.))
    wire(t,bsdf,'Coat Roughness',coat.get('clearcoatRoughnessFactor',.13))
    if 'baseColorTexture' in source:
        dye = map_image(source['baseColorTexture']['index'])
        rms = map_image(source['metallicRoughnessTexture']['index'])
        mask,rough,metal = split(t,rms)[:]
        if name.startswith('Slick'):
            grain = noise(t,coord,810,3,.7)
            scale = node(t,'VectorMath',operation='MULTIPLY')
            wire(t,scale,0,coord)
            wire(t,scale,1,(.13,3.5,.13))
            wear = noise(t,scale.outputs[0],161,3,.59)
            pebbles = noise(t,coord,212,3,.74)
            tooth = arithmetic(t,'ADD',arithmetic(t,'MULTIPLY',grain,.76),
                               arithmetic(t,'MULTIPLY',wear,.24))
            dye = tinted(t,dye,remap(t,pebbles,.35,1.46))
            rough = remap(t,tooth,.73,.415)
            bump(t,bsdf,tooth,.00114,.59)
            wire(t,bsdf,'Specular IOR Level',.267)
        else:
            flakes = noise(t,coord,1540,1.6,.57)
            orange_peel = noise(t,coord,372,1,.59)
            rough = arithmetic(t,'ADD',rough,remap(t,flakes,-.028,.028))
            dye = tinted(t,dye,remap(t,flakes,.922,1.078))
            wire(t,bsdf,'Coat IOR',1.48)
            wire(t,bsdf,'Coat Roughness',coat.get('clearcoatRoughnessFactor',.10)+.021)
            if 'clearcoatRoughnessTexture' in coat:
                assert coat['clearcoatRoughnessTexture']['index']==source['metallicRoughnessTexture']['index']
                top=arithmetic(t,'MULTIPLY',split(t,rms)[1],coat['clearcoatRoughnessFactor'])
                wire(t,bsdf,'Coat Roughness',top)
                if 'clearcoatTexture' in coat:
                    wire(t,bsdf,'Coat Weight',arithmetic(t,'MULTIPLY',mask,coat['clearcoatFactor']))
                wire(t,bsdf,'Specular IOR Level',.235)
            thin = entry.get('extensions',{}).get('KHR_materials_iridescence')
            if thin:
                # Vary the substrate's film thickness slightly among the
                # flakes. Partial coverage blends the IOR toward the base.
                film=thin['iridescenceTexture']['index']
                if film!=source['metallicRoughnessTexture']['index']:
                    mask=split(t,map_image(film))[0]
                strength = thin['iridescenceFactor']
                thickness = thin['iridescenceThicknessMaximum']
                optical = remap(t,flakes,thickness-8,thickness+8)
                wire(t,bsdf,'Thin Film Thickness',arithmetic(t,'MULTIPLY',mask,optical))
                wire(t,bsdf,'Thin Film IOR',1.5+(thin['iridescenceIor']-1.5)*strength)
            bump(t,bsdf,orange_peel,.000028,.29)
        wire(t,bsdf,'Base Color',dye)
        wire(t,bsdf,'Roughness',rough)
        wire(t,bsdf,'Metallic',metal)
    else:
        wire(t,bsdf,'Base Color',source['baseColorFactor'])
        wire(t,bsdf,'Roughness',source['roughnessFactor'])
        wire(t,bsdf,'Metallic',source['metallicFactor'])
        if name=='Twill carbon':
            twill(t,bsdf,coord)
        elif name in ('Harness','Vulcanised rubber','Inner lining'):
            thread = noise(t,coord,754,3,.58)
            if name=='Harness':
                wire(t,bsdf,'Base Color',remap(t,thread,.009,.037))
                wire(t,bsdf,'Sheen Weight',.115)
            bump(t,bsdf,thread,.00031,.43)
        elif name=='Brake disc':
            friction_surface(t,bsdf,coord)
        elif name in ('Machined alloy','Anodised alloy','Caliper','Wheel lock'):
            bump(t,bsdf,noise(t,coord,1670,1.2),.000016,.24)
            bevel = node(t,'Bevel',samples=3)
            wire(t,bevel,'Radius',.00059)
            existing = bsdf.inputs['Normal'].links[0].from_socket
            wire(t,bevel,'Normal',existing)
            wire(t,bsdf,'Normal',bevel.outputs[0])
        elif name=='Signal red':
            wire(t,bsdf,'Emission Color',(1,.002,.001,1))
            wire(t,bsdf,'Emission Strength',1.41)
    return m


def vehicle(path,season=False,mix=None):
    # Read the atelier GLBs in bulk. Keep the authored analytic normals,
    # including sharp cap edges, and do not weld the UV seam vertices.
    data = path.read_bytes()
    assert struct.unpack_from('<III',data,0)==(0x46546c67,2,len(data))
    length = struct.unpack_from('<I',data,12)[0]
    doc = json.loads(data[20:20+length])
    meta=doc['asset'].get('extras',{})
    if meta.get('atelierSeries')=='track':
        bpy.context.scene['Atelier series']='track'
        bpy.context.scene['Atelier model']=meta['code']
        bpy.context.scene['Atelier circuit']=not (mix or season)
    mode=mix+1 if mix is not None else int(season)
    if not 0<=mode<len(doc['extensions']['KHR_materials_variants']['variants']):
        raise ValueError('Paint variant unavailable. Rebuild the team GLB with --paints.')
    payload = memoryview(data)[28+length:]
    def view(index):
        v = doc['bufferViews'][index]
        start = v['byteOffset']
        return payload[start:start+v['byteLength']]
    def attributes(index):
        at = doc['accessors'][index]
        dtype = {5126:'<f4',5123:'<u2',5125:'<u4'}[at['componentType']]
        return np.frombuffer(view(at['bufferView']),dtype).reshape(at['count'],-1)
    images = {}
    count=len(doc['extensions']['KHR_materials_variants']['variants'])
    with tempfile.TemporaryDirectory() as td:
        for i,entry in enumerate(doc['images']):
            # The tyre sidewall always references the fixed circuit map.
            if i>=count*2:
                layer=doc['images'][mode*2]['name']
                if entry['name']!=layer+'-film':continue
            elif i//2 not in (0,mode):
                continue
            src = Path(td)/(entry['name']+'.png')
            src.write_bytes(view(entry['bufferView']))
            img = bpy.data.images.load(str(src))
            img.colorspace_settings.name = 'Non-Color' if i%2 or i>=count*2 else 'sRGB'
            img.pack()
            img.filepath = '//'+src.name
            images[i] = img
    materials = {}
    body = bpy.data.collections.new(path.stem+' • Vehicle')
    bpy.context.scene.collection.children.link(body)
    for mesh in doc['meshes']:
        group = bpy.data.collections.new(mesh['name'])
        body.children.link(group)
        for part in mesh['primitives']:
            mat = part['material']
            if mode and 'extensions' in part:
                mappings=part['extensions']['KHR_materials_variants']['mappings']
                mat=next(m['material'] for m in mappings if mode in m['variants'])
            entry = doc['materials'][mat]
            if mat not in materials:
                materials[mat] = material_from_gltf(entry,images)
            attrs = part['attributes']
            def transform(index):
                a = attributes(index)[:,[0,2,1]].copy()
                a[:,1] *= -1
                return a
            pos = transform(attrs['POSITION'])
            nor = transform(attrs['NORMAL'])
            centre = np.zeros(3)
            if entry['name']=='Brake disc':
                centre = (pos.max(axis=0)+pos.min(axis=0))*.5
                pos -= centre
            faces = attributes(part['indices']).ravel().astype('i')
            m = bpy.data.meshes.new(mesh['name']+' • '+entry['name'])
            m.vertices.add(len(pos))
            m.vertices.foreach_set('co',pos.ravel())
            m.loops.add(len(faces))
            m.loops.foreach_set('vertex_index',faces)
            m.polygons.add(len(faces)//3)
            m.polygons.foreach_set('loop_start',np.arange(0,len(faces),3,dtype='i'))
            m.polygons.foreach_set('use_smooth',np.ones(len(faces)//3,dtype=bool))
            m.update()
            if 'TEXCOORD_0' in attrs:
                uv = attributes(attrs['TEXCOORD_0'])[faces].copy()
                uv[:,1]=1-uv[:,1]
                m.uv_layers.new(name='Paint').data.foreach_set('uv',uv.ravel())
            m.normals_split_custom_set_from_vertices(nor.tolist())
            m.materials.append(materials[mat])
            ob = bpy.data.objects.new(m.name,m)
            ob.location = centre.tolist()
            group.objects.link(ob)
    return body


def align(ob,target,along):
    z = (Vector(ob.location)-Vector(target)).normalized()
    y = z.cross(Vector(along)).normalized()
    x = y.cross(z)
    ob.rotation_euler = Matrix([x,y,z]).transposed().to_euler()


def fixture(name,loc,target,size,power,color=(1.,.946,.881),along=(1,0,0)):
    light = bpy.data.lights.new(name,'AREA')
    light.energy, light.color = power,color
    light.shape = 'RECTANGLE'
    light.size,light.size_y = size
    ob = bpy.data.objects.new(name,light)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    align(ob,target,along)
    return ob


def floor(damp):
    bpy.ops.mesh.primitive_plane_add(size=72,location=(0,0,.0025))
    ob = bpy.context.object
    ob.name = 'Stage • textured concrete'
    mat,t,b = material('Concrete • wet' if damp else 'Concrete • satin')
    ob.data.materials.append(mat)
    p = node(t,'TexCoord').outputs['Object']
    dust = noise(t,p,614,3,.66)
    aggregate = noise(t,p,68,5,.62)
    mottling = noise(t,p,3.1,5,.61)
    ripple = arithmetic(t,'ADD',arithmetic(t,'MULTIPLY',dust,.61),
                        arithmetic(t,'MULTIPLY',aggregate,.39))
    wire(t,b,'Base Color',tinted(t,(1,.911,.814,1),remap(t,mottling,.012,.063 if damp else .094)))
    if damp:
        wire(t,b,'Roughness',remap(t,mottling,.114,.315))
        wire(t,b,'Coat Weight',.55)
        wire(t,b,'Coat Roughness',remap(t,aggregate,.046,.216))
        wire(t,b,'Coat IOR',1.34)
        bump(t,b,ripple,.00066,.62)
        wire(t,b,'Coat Normal',b.inputs['Normal'].links[0].from_socket)
    else:
        wire(t,b,'Roughness',remap(t,mottling,.36,.61))
        bump(t,b,ripple,.0012,.53)


def haze():
    # Three-dimensional haze behind the diffuser, with two red lamps seen
    # through the density field. Its position is fixed in world coordinates.
    bpy.ops.mesh.primitive_cube_add(size=2,location=(4.46,0,1.08))
    ob = bpy.context.object
    ob.scale = (.531,3.2,1.63)
    ob.name = 'Haze • backlit'
    m,t,b = material('Haze • scattering medium')
    ob.data.materials.append(m)
    t.nodes.remove(b)
    output = t.nodes.get('Material Output')
    p = node(t,'NewGeometry').outputs['Position']
    clouds = noise(t,p,1.94,7,.606)
    wisps = noise(t,p,7.47,6,.667)
    factor = arithmetic(t,'MAXIMUM',remap(t,clouds,-.674,1.105),.003)
    density = arithmetic(t,'MULTIPLY',arithmetic(t,'POWER',factor,2.05),remap(t,wisps,.4,23.5))
    m.cycles.volume_step_rate=.19
    vol = node(t,'VolumeScatter')
    wire(t,vol,'Color',(.91,.852,.78,1))
    wire(t,vol,'Density',density)
    wire(t,vol,'Anisotropy',.23)
    wire(t,output,'Volume',vol.outputs[0])
    for s in (-1,1):
        fixture('Haze backlight',(6.28,1.35*s,1.78),(3.,.45*s,.79),(.55,1.1),342,
                color=(1,.864,.633),along=(0,1,0))
        fixture('Red warning light',(5.5,.122*s,1.468),(3.3,0,1.27),(.117,.048),195,
                color=(1,.015,.004),along=(0,1,0))
        emitter = bpy.data.lights.new('Warning light spill','POINT')
        emitter.color = (1,.005,.001)
        emitter.energy = 55
        emitter.shadow_soft_size = .083
        flash = bpy.data.objects.new('Warning light spill',emitter)
        bpy.context.scene.collection.objects.link(flash)
        flash.location = (4.45,.127*s,1.483)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20,ring_count=10,radius=.025,
                                            location=(5.416,.114*s,1.46))
        lamp = bpy.context.object
        lamp.name = 'Lamp capsule'
        bulb,t,b = material('Lamp filament')
        wire(t,b,'Emission Color',(1,.26,.023,1))
        wire(t,b,'Emission Strength',74.)
        lamp.data.materials.append(bulb)


def studio(view,hdri,mist):
    front = view=='front'
    overhead = view=='cockpit'
    world = bpy.data.worlds.new('Stage • ambient')
    bpy.context.scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    t = world.node_tree
    bg = t.nodes.get('Background')
    if hdri:
        source = bpy.data.images.load(str(hdri))
        source.pack()
        source.filepath = '//'+hdri.name
        environment = node(t,'TexEnvironment',image=source)
        wire(t,bg,'Color',environment.outputs[0])
        wire(t,bg,'Strength',.021 if front else .05)
    else:
        wire(t,bg,'Color',(.06,.063,.074,1))
        wire(t,bg,'Strength',1.)
    floor(front)
    rig = 1 if front else 2 if overhead else 0
    for panel in panels():
        if panel.power[rig]:
            fixture(panel.name,blender(panel.source),blender(panel.aim),panel.size,
                    panel.power[rig],panel.colour,blender(panel.axis))
    if front:
        if mist:
            haze()
        else:
            fixture('Rear diffuser',(3.68,0,2.59),(-1,0,.42),(4.1,1.9),390,
                    (1,.87,.711),along=(0,1,0))


def camera(view):
    from closeups import PAINT_LENS
    # The 3/4 view uses a longer lens so the rear wing retains visual weight.
    locations = {
        'front':((-11.12,0,.441),(-1.62,0,.468),2.102),
        'cockpit':((.44,0,5.71),(.44,0,.51),2.37),
        'paint':PAINT_LENS,
        'hero':((-6.97,-7.44,3.04),(-.388,0,.389),5.56),
        'wing':((-3.96,-1.28,1.44),(-2.24,0,.185),1.887),
        'wheel':((-2.23,-2.49,.63),(-1.65,-.86,.342),1.226),
        'side':((-.1,-8,.59),(-.1,0,.50),5.685)
    }
    pos,look,span = locations[view]
    lens = bpy.data.cameras.new('Atelier • '+view)
    cam = bpy.data.objects.new('Atelier • '+view,lens)
    cam.location=pos
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera=cam
    focus=(Vector(pos)-Vector(look)).length
    if view=='cockpit':
        cam.rotation_euler=(0.,0.,0.)
        lens.type='ORTHO'
        lens.ortho_scale=span
    else:
        cam.rotation_euler=(Vector(look)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
        lens.lens=lens.sensor_width*focus/span
        lens.dof.use_dof=view in ('front','wing')
        lens.dof.aperture_fstop=26 if view=='front' else 12
        lens.dof.aperture_blades=9
        lens.dof.focus_distance=focus-(.71 if view=='front' else .0)
    return cam


def arrange(tree):
    # Place procedural shading networks in readable columns for the .blend.
    def visit(n,depth):
        if depth<=dist.get(n,-1):
            return
        dist[n]=depth
        for socket in n.inputs:
            for edge in socket.links:
                visit(edge.from_node,depth+1)
    dist={}
    for n in tree.nodes:
        if n.type in ('OUTPUT_WORLD','OUTPUT_MATERIAL'):
            visit(n,0)
    heights={}
    for n,d in dist.items():
        n.location=(620-296*d,heights.get(d,0))
        heights[d]=n.location.y-239-18*len(n.inputs)
        if n.type=='BSDF_PRINCIPLED':
            heights[d]-=400


def configure(opts):
    scene = bpy.context.scene
    scene.render.engine='CYCLES'
    scene.render.threads_mode='FIXED'
    scene.render.threads=opts.threads
    scene.cycles.samples=opts.samples
    scene.cycles.use_denoising=True
    scene.cycles.denoiser='OPENIMAGEDENOISE'
    scene.cycles.denoising_use_gpu=False
    scene.cycles.max_bounces=8
    scene.cycles.diffuse_bounces=3
    scene.cycles.glossy_bounces=5
    scene.cycles.volume_bounces=1
    scene.cycles.volume_step_rate=.6
    scene.cycles.sample_clamp_indirect=6.
    scene.cycles.adaptive_threshold=.014 if opts.samples>=48 else .052
    scene.cycles.seed=635
    scene.render.resolution_x=opts.width
    scene.render.resolution_y=round(opts.width*.625)
    scene.render.resolution_percentage=100
    scene.render.image_settings.color_mode='RGB'
    scene.render.image_settings.color_depth='8'
    scene.render.use_file_extension=True
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=opts.exposure
    scene.render.image_settings.file_format=opts.format
    if opts.format=='JPEG':
        scene.render.image_settings.quality=94
    if opts.device!='CPU':
        prefs = bpy.context.preferences.addons['cycles'].preferences
        for backend in (['CUDA','OPTIX','METAL','HIP'] if opts.device=='AUTO' else [opts.device]):
            try:
                prefs.compute_device_type=backend
                prefs.refresh_devices()
                for dev in prefs.devices:
                    dev.use=dev.type==backend
                if any(dev.use for dev in prefs.devices):
                    scene.cycles.device='GPU'
                    print('Using',backend,[d.name for d in prefs.devices if d.use],flush=True)
                    return
            except TypeError:
                pass
    print('Using CPU',flush=True)
    scene.cycles.device='CPU'


def prepare_scene(opts,view,job=None):
    """Shared camera, film, lights and materials for the window and final prints."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    configure(opts)
    body=vehicle(opts.car,opts.season,opts.mix)
    scene=bpy.context.scene
    circuit=scene.get('Atelier series')=='track'
    setup=view
    arch=[]
    if job is not None:
        from framing import lighting, transfer
        if job.get('series','track' if circuit else 'studio')!=('track' if circuit else 'studio'):
            raise ValueError('Scene does not belong to the requested series')
        if circuit:job=dict(job,series='track')
        setup=lighting(job)
        cam=camera(setup)
        studio(setup,opts.hdri,not opts.no_haze)
        arch=transfer(job,cam,body)
    else:
        camera(view)
        studio(view,opts.hdri,not opts.no_haze)
    if opts.microfinish or circuit:
        from microfinish import apply, lens_response
        apply(scene)
        if job is not None or circuit:
            from optics import overhead, wet_lights
            if setup=='front' and not opts.no_haze:
                wet_lights(scene)
            elif setup=='cockpit':
                overhead(scene)
        if circuit:
            from track_finish import finish
            from track_lens import tune
            finish(scene)
            if scene.get('Atelier model')=='W17':
                from track_straps import fit as harness_trim
                harness_trim(scene,'W17')
            tune(scene,setup,frame=job is None)
            if setup=='front' and scene.get('Atelier circuit'):
                from track_helmet import fit
                code=scene['Atelier model'].replace(' ','-')
                fit(scene,code,silver=code=='W17')
        lens_response(scene,circuit and setup=='front')
    return scene,arch


def shoot(opts,view):
    start = time.monotonic()
    job=json.loads(opts.frame.read_text(encoding='utf-8')) if opts.frame else None
    scene,_=prepare_scene(opts,view,job)
    key=opts.car.stem+'-'+('custom' if job is not None else view)
    print('Scene ready:',key,flush=True)
    for m in bpy.data.materials:
        if m.node_tree:
            arrange(m.node_tree)
    arrange(scene.world.node_tree)
    if opts.save or (opts.save_hero and view=='hero'):
        for screen in bpy.data.screens:
            for area in screen.areas:
                if area.type=='VIEW_3D':
                    viewport=area.spaces.active
                    viewport.region_3d.view_perspective='CAMERA'
                    viewport.overlay.show_overlays=False
                    viewport.shading.color_type='MATERIAL'
        scene.render.filepath='//'+key+'.png'
        bpy.context.preferences.filepaths.save_version=0
        bpy.ops.wm.save_as_mainfile(filepath=str(opts.out/(key+'.blend')),compress=True)
    scene.render.filepath=str(opts.out/(key+('.jpg' if opts.format=='JPEG' else '.png')))
    if not opts.no_render:
        print('Rendering',key,flush=True)
        bpy.ops.render.render(write_still=True)
        if opts.stills:
            opts.stills.mkdir(exist_ok=True,parents=True)
            scene.render.image_settings.file_format='JPEG'
            scene.render.image_settings.quality=94
            bpy.data.images['Render Result'].save_render(str(opts.stills/(key+'.jpg')),scene=scene)
    print(f'{key} completed in {time.monotonic()-start:.1f}s',flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('car',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--view',nargs='+',choices=['hero','front','cockpit','side','wing','wheel','paint'],default=['hero'])
    parser.add_argument('--width',type=int,default=1920)
    parser.add_argument('--samples',type=int,default=64)
    parser.add_argument('--format',choices=['PNG','JPEG'],default='PNG')
    parser.add_argument('--threads',type=int,default=8)
    parser.add_argument('--exposure',type=float,default=-1.7)
    parser.add_argument('--hdri',type=Path)
    parser.add_argument('--device',choices=['AUTO','CPU','CUDA','OPTIX','HIP','METAL'],default='AUTO')
    parser.add_argument('--no-haze',action='store_true')
    paint=parser.add_mutually_exclusive_group()
    paint.add_argument('--season',action='store_true')
    paint.add_argument('--mix',type=int,choices=(1,2,3),help='Season paint number from this team’s GLB')
    parser.add_argument('--microfinish',action='store_true',
                        help='Additional coat, flake, tread, harness and weave detail')
    parser.add_argument('--frame',type=Path,help='Exact Atelier orbit, crop and assembly from the desktop viewer')
    parser.add_argument('--save',action='store_true')
    parser.add_argument('--save-hero',action='store_true')
    parser.add_argument('--stills',type=Path,help='Second output directory for the bundled JPEG gallery')
    parser.add_argument('--no-render',action='store_true')
    options=parser.parse_args()
    if options.frame and options.view!=['hero']:
        parser.error('--frame selects its own lighting and camera. Omit --view.')
    if options.stills:
        options.stills=options.stills.resolve()
    options.out=options.out.resolve()
    options.out.mkdir(parents=True,exist_ok=True)
    for selected in options.view:
        shoot(options,selected)
