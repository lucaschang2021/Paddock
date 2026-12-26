"""Blender 5.2 headless import of the audited quad lofts and physical finishes.

Use --trial to inspect a new lighting setup without writing any project.
The published file has no plug-in requirement, drivers or absolute asset paths.
"""
import sys
import json
import math
from pathlib import Path
from argparse import ArgumentParser

import bpy
from mathutils import Matrix,Vector
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from track_library import save_staged
from white_materials import build,palette,stripe


BASIS=np.array([[1.,0.,0.],[0.,0.,-1.],[0.,1.,0.]])
SHOTS={'Salon':((-1.,.475,-1.36),(-221,427,0),5650,2.09),
       'Linkage':((.23,.55,-1.),(2143,886,0),510,1.74),
       'RIS':((1.,.196,-.574),None,406,1.72),
       'Rocker':((-.871,.27,-1.),(-1657,383,-224),693,1.64),
       'T-Cam':((-.859,.27,-1.),(202,1030,-49),508,1.81),
       'Latch':((-.624,.78,-1.),(-1847,520,-121),620,1.8)}


def mapped(x,origin):
    return (np.asarray(x)-origin)@BASIS.T*.001


def collection(label,parent):
    c=bpy.data.collections.new(label)
    parent.children.link(c)
    return c


def object_in(c,name,data=None):
    o=bpy.data.objects.new(name,data)
    c.objects.link(o)
    return o


def configure(scene):
    scene.render.engine='CYCLES'
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGB'
    scene.render.image_settings.color_depth='8'
    scene.render.image_settings.compression=25
    scene.render.fps=24
    scene.render.film_transparent=False
    scene.unit_settings.system='METRIC'
    scene.unit_settings.length_unit='METERS'
    scene.unit_settings.scale_length=1.
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=-1.48
    scene.cycles.samples=112
    scene.cycles.preview_samples=18
    scene.cycles.use_denoising=True
    scene.cycles.use_adaptive_sampling=True
    scene.cycles.adaptive_threshold=.014
    scene.cycles.adaptive_min_samples=8
    scene.cycles.max_bounces=6
    scene.cycles.diffuse_bounces=3
    scene.cycles.glossy_bounces=4
    scene.cycles.transparent_max_bounces=5
    scene.cycles.sample_clamp_indirect=5.
    scene.cycles.seed=141
    scene.render.use_persistent_data=False
    scene.frame_start=1
    scene.frame_end=25


def set_device(scene,device):
    if device=='CPU':
        scene.cycles.device='CPU'
        return
    cp=bpy.context.preferences.addons['cycles'].preferences
    cp.compute_device_type=device
    cp.get_devices()
    for d in cp.devices:d.use=d.type==device
    if not any(d.use for d in cp.devices):raise ValueError(device+' unavailable')
    scene.cycles.device='GPU'
    print('Cycles',device,[d.name for d in cp.devices if d.use],flush=True)


def environment(scene,origin):
    group=collection('Studio • Lights and neutral plinth',scene.collection)
    scene.world=bpy.data.worlds.new('Cool daylight • surround')
    scene.world.use_nodes=True
    backdrop=next(n for n in scene.world.node_tree.nodes if n.type=='BACKGROUND')
    backdrop.inputs[0].default_value=(.645,.705,.8,1.)
    backdrop.inputs[1].default_value=.47
    offset=mapped((-230,0,0),origin)
    def box(label,pos,target,sx,sy,watts,rgb):
        data=bpy.data.lights.new(label,'AREA')
        data.shape='RECTANGLE'
        data.size=sx
        data.size_y=sy
        data.energy=watts
        data.color=rgb
        data.spread=math.radians(150.)
        ob=object_in(group,label,data)
        ob.location=np.array(pos)+offset
        ob.rotation_euler=(Vector(target)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
        ob.hide_select=True
        return ob
    box('01 • Main sail',(-1.93,1.24,4.85),(-.84,0,.55),5.5,1.58,356,(1.,.955,.907))
    box('02 • Back edge',(.61,-2.38,2.67),(.05,0,.54),5.44,.384,604,(.851,.925,1.))
    box('03 • Nose strip',(-3.67,-.66,1.73),(-1.92,0,.32),.49,2.04,131,(1.,.939,.835))
    box('04 • Long side return',(.62,3.81,.744),(.27,.1,.333),4.81,.87,126,(.863,.935,1.))
    box('05 • Rear kicker',(3.61,.53,2.13),(1.87,0,.46),1.51,.53,133,(1.,.963,.917))
    box('06 • Titanium skim',(-2.63,3.27,.83),(-.91,0,.36),.245,1.51,65,(.84,.919,1.))
    box('07 • Foot rail',(3.01,1.70,.59),(.94,.75,.18),.24,.83,37,(1.,.968,.94))
    # Large enough for the lowest three-quarter camera, with a mathematical
    # zero contact plane. Never bury the four slicks to create dark contact.
    mesh=bpy.data.meshes.new('Seamless plinth')
    mesh.from_pydata([(-85,-85,0),(85,-85,0),(85,85,0),(-85,85,0)],[],[(0,1,2,3)])
    mesh.materials.append(build('Studio • Basalt','34373B',.62,.03,.024))
    ground=object_in(group,'Ground • Z = 0 m',mesh)
    ground.hide_select=True
    return group


def cameras(scene,origin,header):
    group=collection('Optics • Salon and inspection',scene.collection)
    for label,(axis,centre,width,aspect) in dict(**SHOTS,**header['plates']).items():
        if label=='RIS':
            # The differentials and nose datums vary across the grid.
            # Register on the actual reflector ring, not a common X.
            bpy.context.view_layer.update()
            lenses=[o for o in scene.objects if o.get('Part') in ('Rain light','Rain light optic')]
            assert len(lenses)==26
            middle=np.vstack([np.mean(np.asarray(o.bound_box),axis=0) for o in lenses]).mean(axis=0)
            centre=(origin+BASIS.T@middle*1000.-[51.,0.,0.]).tolist()
        b=np.asarray(axis,dtype=float)
        b/=np.linalg.norm(b)
        up=np.array([0.,1.,0.])
        u=np.cross(up,b) if label!='top' else np.array([-1.,0.,0.])
        u/=np.linalg.norm(u)
        v=np.cross(b,u)
        rot=BASIS@np.column_stack([u,v,b])
        focus=mapped(centre,origin)
        data=bpy.data.cameras.new(label)
        data.type='ORTHO'
        data.ortho_scale=width*.001
        data.sensor_fit='HORIZONTAL'
        data.clip_start=.015
        data.clip_end=85.
        data.display_size=.12
        key='View • '+label
        cam=object_in(group,key,data)
        cam['Aspect']=aspect
        cam['Focus (mm)']=list(centre)
        cam.rotation_euler=Matrix(rot.tolist()).to_euler()
        cam.location=focus+np.array(BASIS@b)*10.
        cam.hide_select=True


def select_camera(scene,label,width):
    view=scene.objects['View • '+label]
    scene.camera=view
    scene.render.resolution_x=width
    scene.render.resolution_y=2*round(width/(2*view['Aspect']))


def pose_controls(scene,header,motion,origin):
    rig=collection('Controls • Wing motion',scene.collection)
    controls={}
    for i,g in enumerate(header['groups']):
        title={'F':'Foreplane right','L':'Foreplane left','R':'Rear wing pair',
               'K':'Control rocker','D':'Pushrod'}[g]
        root=object_in(rig,'Motion • '+title)
        root.rotation_mode='QUATERNION'
        root.empty_display_type='PLAIN_AXES'
        root.empty_display_size=.05
        root.hide_select=True
        root['Control']=g
        for j,mat in enumerate(motion[:,i]):
            r=mat[:,:3]
            root.location=mapped(r@origin+mat[:,3],origin)
            root.rotation_quaternion=Matrix((BASIS@r@BASIS.T).tolist()).to_quaternion()
            root.keyframe_insert(data_path='location',frame=j+1)
            root.keyframe_insert(data_path='rotation_quaternion',frame=j+1)
        controls[g]=root
    for key,f in zip(header['mode'],(1,25)):scene.timeline_markers.new(key,frame=f)
    scene.frame_set(1)
    return controls


def part_object(label,collection,control,entry,v,idx,normals,size,mat,finishes):
    name,group,category,bone,bevel,vc,nl,nf,volume=entry
    mesh=bpy.data.meshes.new(label)
    obj=object_in(collection,label,mesh)
    obj['Part']=name
    obj['Group']=group
    obj['Enclosed volume (mm3)']=float(volume)
    if bone:
        obj.parent=control[bone]
        obj['Control']=bone
    mesh.vertices.add(vc)
    mesh.vertices.foreach_set('co',np.asarray(v,'f',order='C').ravel())
    mesh.loops.add(nl)
    mesh.loops.foreach_set('vertex_index',np.asarray(idx,'i',order='C'))
    mesh.polygons.add(nf)
    mesh.polygons.foreach_set('loop_start',np.cumsum(size,dtype='i')-size)
    mesh.polygons.foreach_set('use_smooth',np.ones(nf,dtype=bool))
    levels,compact=np.unique(mat,return_inverse=True)
    for k in levels:mesh.materials.append(finishes[int(k)])
    if len(levels)>1:
        mesh.polygons.foreach_set('material_index',compact.astype('i').reshape(-1))
    mesh.update(calc_edges=True)
    if mesh.validate(clean_customdata=False):raise ValueError('Invalid topology: '+label)
    mesh.normals_split_custom_set(normals.tolist())
    if bevel>0.:
        mod=obj.modifiers.new('Rolled edge • %.2f mm'%bevel,'BEVEL')
        mod.affect='EDGES'
        mod.limit_method='ANGLE'
        mod.angle_limit=math.radians(42.)
        mod.width=bevel*.001
        mod.segments=3
        mod.use_clamp_overlap=True
        mod.harden_normals=True
        mod.loop_slide=True
        mod.show_expanded=False
    return obj


def import_packet(path):
    with np.load(str(path),allow_pickle=False) as data:
        head=json.loads(data['header'].tobytes())
        q=data['points']
        normal=data['normals']@BASIS.T
        idx,size,mats=data['loops'],data['size'],data['materials']
        motion=data['motion']
    origin=np.array([head['frontAxle'],0.,0.])
    p=mapped(q,origin)
    scene=bpy.context.scene
    scene.name=head['code']+' • Surface study'
    configure(scene)
    scene['Source geometry SHA-256']=head['hash']
    scene['Chassis']=head['code']
    scene['Units']='m | XF 0 | X aft | Y left | Z up'
    scene['Front movable profiles']=head['frontCount']
    scene['Front display stroke (degrees)']=head['front']
    scene['Rear display stroke (degrees)']=head['back']
    scene['Wheelbase (m)']=head['wheelbase']*.001
    scene['Track audit width (m)']=head['width']*.001
    scene['Closed components']=len(head['parts'])
    scene['Source triangles']=head['triangles']
    scene['Quad faces']=int(np.count_nonzero(size==4))
    scene['Corner and straight']='Frames 1 and 25 | Illustrative stroke, not measured travel'
    main=collection(head['code']+' • Vehicle',scene.collection)
    controls=pose_controls(scene,head,motion,origin)
    sections={}
    colors=palette()
    i=j=k=0
    for seq,row in enumerate(head['parts']):
        name,group,category,bone,bevel,vc,nl,nf,_=row
        if category not in sections:sections[category]=collection(category,main)
        part_object('%04d  %s'%(seq+1,name),sections[category],controls,row,p[i:i+vc],
                    idx[j:j+nl],normal[j:j+nl],size[k:k+nf],mats[k:k+nf],colors)
        i+=vc
        j+=nl
        k+=nf
    assert (i,j,k)==(len(p),len(idx),len(size))
    environment(scene,origin)
    cameras(scene,origin,head)
    select_camera(scene,'Salon',3200)
    scene.render.filepath='//'+head['code']+'.png'
    scene.render.use_file_extension=True
    scene.view_layers[0].name='01 • White'
    layer=scene.view_layers.new('02 • Reflection lines')
    layer.material_override=stripe()
    layer.use=False
    for child in layer.layer_collection.children:
        if child.name.startswith('Studio •'):child.exclude=True
    scene.frame_set(1)
    bpy.context.view_layer.update()
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type!='VIEW_3D':continue
            space=area.spaces.active
            space.camera=scene.camera
            space.overlay.show_overlays=False
            space.shading.color_type='MATERIAL'
            space.shading.light='STUDIO'
            space.shading.show_cavity=True
            space.shading.cavity_type='WORLD'
            space.clip_start=.003
            space.region_3d.view_distance=5.8
            space.region_3d.view_location=mapped((-221,446,0),origin)
            space.region_3d.view_rotation=scene.camera.matrix_world.to_quaternion()
            space.region_3d.view_perspective='CAMERA'
            space.region_3d.view_camera_zoom=16.
    return head,scene


def edge_health(mesh,bm):
    bm.clear()
    bm.from_mesh(mesh)
    return (all(e.is_manifold and e.is_contiguous for e in bm.edges)
            and bm.calc_volume(signed=True)>0. and
            all(face.calc_area()>=1.e-16 for face in bm.faces))


def local_fillet(parts,scene):
    """Only tune mouldings whose evaluated bevel folded a narrow cap.

    Prefer a narrower set of end edges over losing the rolled tip. Keep
    the source shell immutable. Run the same topology guard on read-back
    with repairs disabled, so an incomplete save can never pass here.
    """
    import bmesh
    bm=bmesh.new()
    pending=[o for o in parts if o.modifiers]
    for angle,width,steps in ((0.,0.,0),(59.,.29,3),(71.,.24,3),(75.,.18,2),
                              (78.,.13,2),(79.,.11,1),(84.,.09,1)):
        if not pending:break
        if steps:
            for o in pending:
                mod=o.modifiers[0]
                mod.angle_limit=math.radians(angle)
                mod.width=min(width*.001,mod.width)
                mod.segments=steps
                mod.name='Rolled edge • %.2f mm'%(mod.width*1000)
                o['Edge selection (degrees)']=int(angle)
        bpy.context.view_layer.update()
        dg=bpy.context.evaluated_depsgraph_get()
        pending=[o for o in pending if not edge_health(o.evaluated_get(dg).data,bm)]
        if steps or pending:
            print('Remaining edge checks',angle,len(pending),[o.name for o in pending[:5]],flush=True)
    bm.free()
    if pending:raise ValueError('Review cap topology: '+repr([o.name for o in pending]))


def validate(scene,deep=False):
    code=scene['Chassis']
    group=next(c for c in scene.collection.children if c.name.endswith('• Vehicle'))
    parts=list(group.all_objects)
    assert len(parts)==scene['Closed components']
    assert all(o.type=='MESH' and o.data.has_custom_normals for o in parts)
    assert not bpy.data.libraries
    assert all(v.name in bpy.data.materials for v in [scene.view_layers[1].material_override])
    result=dict(code=code,count=len(parts),source=scene['Source geometry SHA-256'],
               quads=scene['Quad faces'],baseTriangles=scene['Source triangles'],
               bevels=sum(bool(o.modifiers) for o in parts),
               edgeAdjustments={o.name:o['Edge selection (degrees)'] for o in parts if 'Edge selection (degrees)' in o},
               poses=[])
    scene.frame_set(1)
    optic=scene.objects['View • RIS']
    m=optic.matrix_world.inverted()
    bounds=np.asarray([tuple(m@obj.matrix_world@Vector(v))[:2] for obj in parts
                       if obj['Part'] in ('Rain light','Rain light optic','Rain light housing')
                       for v in obj.bound_box])
    margin=.5-np.abs(bounds/optic.data.ortho_scale*[1.,optic['Aspect']]).max(axis=0)
    assert len(bounds)==27*8 and min(margin)>.09,(code,margin)
    result['rearOpticFrameMargin']=margin.round(5).tolist()
    for frame in (1,13,25):
        scene.frame_set(frame)
        dg=bpy.context.evaluated_depsgraph_get()
        positions=[]
        seats=[]
        centers=[]
        for part in parts:
            view=part.evaluated_get(dg)
            world=np.array(view.matrix_world)
            if part['Part']=='Slick':
                xyz=np.empty(len(view.data.vertices)*3,'f')
                view.data.vertices.foreach_get('co',xyz)
                v=xyz.reshape(-1,3)
                seats.append(float(np.min(v[:,2])))
                centers.append(float(np.median(v[:,0])))
            bounds=np.array(view.bound_box)
            positions.append(bounds@world[:3,:3].T+world[:3,3])
        a=np.vstack(positions)
        assert np.isfinite(a).all()
        assert np.ptp(a[:,1])<=1.90001 and abs(a[:,2].min())<2.e-6,(code,a.min(0),a.max(0))
        assert max(abs(p) for p in seats)<2.e-6 and len(seats)==4
        axle=np.ptp(centers)
        assert axle<3.40001 and abs(axle-scene['Wheelbase (m)'])<2.e-5,(code,axle)
        result['poses'].append(dict(frame=frame,contacts=seats,widthMM=round(float(np.ptp(a[:,1]))*1000,4),
                                    axleMM=round(float(axle)*1000,4)))
    scene.frame_set(1)
    if deep:
        import bmesh
        bad=[]
        total=0
        dg=bpy.context.evaluated_depsgraph_get()
        bm=bmesh.new()
        for obj in parts:
            mesh=obj.evaluated_get(dg).data
            total+=len(mesh.polygons)
            if not edge_health(mesh,bm):
                bad.append((obj.name, sum(not e.is_manifold for e in bm.edges),
                            sum(not e.is_contiguous for e in bm.edges),
                            round(bm.calc_volume(signed=True),13),
                            min(face.calc_area() for face in bm.faces)))
        bm.free()
        if bad:raise ValueError((len(bad),bad[:12]))
        result.update(evaluatedFaces=total,nonManifold=0,nonPositiveVolume=0)
    print('Verified',code,result['count'],result['quads'],result['bevels'],
          result['poses'][0],flush=True)
    return result


def render(scene,output,args):
    set_device(scene,args.device)
    select_camera(scene,args.shot,args.width)
    scene.frame_set(args.frame)
    scene.cycles.samples=args.samples
    scene.render.filepath=str(output)
    bpy.ops.render.render(write_still=True)
    if not output.is_file():raise IOError(output)


def main():
    ap=ArgumentParser()
    ap.add_argument('destination',type=Path)
    ap.add_argument('--input',type=Path)
    ap.add_argument('--preserved',type=Path,
                    help='Single immutable prior .blend hardlink with .sha256 receipt')
    ap.add_argument('--trial',type=Path)
    ap.add_argument('--render',action='store_true')
    ap.add_argument('--validate',action='store_true')
    ap.add_argument('--deep',action='store_true')
    ap.add_argument('--device',default='CPU')
    ap.add_argument('--shot',default='Salon')
    ap.add_argument('--width',type=int,default=2720)
    ap.add_argument('--samples',type=int,default=96)
    ap.add_argument('--frame',type=int,default=1)
    args=ap.parse_args(sys.argv[sys.argv.index('--')+1:])
    bpy.context.preferences.filepaths.save_version=0
    if args.input:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        head,scene=import_packet(args.input)
    else:scene=bpy.context.scene
    code=scene['Chassis']
    dest=args.destination
    if args.input or args.validate:
        if args.input:local_fillet(next(c for c in scene.collection.children if c.name.endswith('• Vehicle')).all_objects,scene)
        report=validate(scene,args.deep)
    if args.trial:
        render(scene,args.trial,args)
        return
    if args.input:
        dest.mkdir(parents=True,exist_ok=True)
        final=dest/(code+'.blend')
        if final.exists():
            from hashlib import sha256
            old=args.preserved
            if (old is None or not old.is_file() or old.is_symlink()
                    or old.resolve()==final.resolve() or not old.samefile(final)):
                raise FileExistsError('Existing scene requires a distinct matched baseline hardlink: '+str(final))
            expected=old.with_suffix('.sha256').read_text('ascii').strip().lower()
            if sha256(final.read_bytes()).hexdigest()!=expected:
                raise ValueError('Baseline changed; preserving current scene')
        save_staged(final)
    if args.validate:
        if not args.input:
            assert Path(bpy.data.filepath).resolve()==(dest/(code+'.blend')).resolve()
        (dest/(code+'.json')).write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    if args.render:render(scene,dest/(code+'.png'),args)


if __name__=='__main__':
    main()
