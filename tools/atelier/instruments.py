"""Assemble a small editable pressure-rake study for the three rear grids.

blender -b -t 6 --python instruments.py -- <Track> <work> --export --render
The three chassis collections are relative library links, never appended.
Run with --audit to reopen and inspect the assembly and its dependencies.
An existing project is never overwritten.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys

import bpy
import bmesh
from mathutils import Vector

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from photography import configure,fixture,floor
from test_frames import survey_rake
from track_road import Set

LABELS={'W17':'mercedes','R26':'audi','VF-26':'haas'}
POSE={
    'W17':((-.16,-1.246,1.098),(1.027,-.589,.538),1.465),
    'R26':((.172,-1.153,1.232),(1.131,-.532,.628),1.756),
    'VF-26':((.041,-1.163,.639),(.856,-.695,.353),.926),
}


# The second camera resolves the front annulus and the compression joint.
# Positions are independent of the race car camera, in Blender metres.
INSPECT={
    'W17':((.725,-.978,.781),(.998,-.775,.672),.177),
    'R26':((.811,-.902,.907),(1.085,-.733,.819),.212),
    'VF-26':((.516,-1.026,.516),(.815,-.793,.424),.192),
}


def sig(file):
    with file.open('rb')as src:
        import hashlib
        return hashlib.file_digest(src,'sha256').hexdigest()


def master(track,code):
    file=track/'Studio'/(code+'-hero.blend')
    meta=json.loads(file.with_suffix('.json').read_bytes())
    assert file.stat().st_size>1000 and meta['blend']==sig(file)
    assert meta['glb']==sig(track/'GLB'/(code+'.glb'))
    assert meta['scene']=='hero' and meta['code'].replace(' ','-')==code
    return file,meta['blend']


def camera(scene,code,point,target,span,macro=False):
    label=code+(' • Probe lip' if macro else ' • Pressure rake')
    lens=bpy.data.cameras.new(label)
    obj=bpy.data.objects.new(lens.name,lens)
    scene.collection.objects.link(obj)
    if not macro:scene.camera=obj
    obj.location=point
    delta=Vector(target)-Vector(point)
    obj.rotation_euler=delta.to_track_quat('-Z','Y').to_euler()
    lens.sensor_fit='HORIZONTAL'
    lens.sensor_width=36.
    lens.lens=36.*delta.length/span
    lens.dof.use_dof=macro
    if macro:
        lens.dof.focus_distance=delta.length
        lens.dof.aperture_fstop=32.
        lens.dof.aperture_blades=9
    lens.clip_start=.004


def frame_margin(scene,group):
    # Check the actual outside edges of the near rack. Perspective makes
    # the last row closest to the camera on W17. Keep it in frame too.
    import numpy as np
    cam=scene.camera
    back=cam.matrix_world.inverted()
    extent=0.
    ratio=scene.render.resolution_x/scene.render.resolution_y
    for obj in group.objects:
        if not obj.name.startswith('Right • '):continue
        matrix=np.asarray(back@obj.matrix_world)
        coords=np.zeros((len(obj.data.vertices),3),dtype='f')
        obj.data.vertices.foreach_get('co',coords.ravel())
        view=coords@matrix[:3,:3].T+matrix[:3,3]
        assert np.max(view[:,2])<-.004
        image=view[:,:2]/(-view[:,2:])*(cam.data.lens/cam.data.sensor_width)
        extent=max(extent,float(abs(image*[1.,ratio]).max()))
    assert extent>.18
    return extent


def create(o,code):
    root=bpy.context.scene
    if root.get('Instrument study'):
        root=bpy.data.scenes.new(code)
        bpy.context.window.scene=root
    root.name=code
    configure(o)
    if o.device not in ('CPU','AUTO') and root.cycles.device!='GPU':
        raise RuntimeError('Requested render backend is unavailable')
    root.unit_settings.system='METRIC'
    root.unit_settings.length_unit='MILLIMETERS'
    root['Instrument study']=LABELS[code]
    file,digest=master(o.track,code)
    root['Vehicle SHA256']=digest
    root['Rake design']=sig(HERE/'test_frames.py')
    with bpy.data.libraries.load(str(file),link=True)as (source,targets):
        names=[k for k in source.collections if k.endswith(' • Vehicle')]
        if len(names)!=1:raise ValueError((file,names))
        targets.collections=names
    body,=targets.collections
    root.collection.children.link(body)
    bpy.context.view_layer.update()
    rig=Set(root,code+' • Pressure rakes')
    description=survey_rake(rig,body,LABELS[code])
    root['Inspection']=json.dumps(description,ensure_ascii=False,separators=(',',':'))
    camera(root,code,*POSE[code])
    camera(root,code,*INSPECT[code],macro=True)
    world=bpy.data.worlds.new(code+' • neutral horizon')
    world.color=(.165,.182,.206)
    root.world=world
    floor(False)
    focus=POSE[code][1]
    fixture('West • narrow return',(-.94,-1.37,3.612),focus,
            (3.08,.554),321.,(.968,.979,1.),along=(1.,0.,0.))
    fixture('East • long edge',(2.7,2.8,1.91),focus,
            (4.4,.482),482.,(.885,.929,1.))
    fixture('Front • soft white',(-1.39,.99,1.81),focus,
            (1.41,2.44),198.,(1.,.891,.797))
    fixture('Rear • reveal',(2.4,-2.81,1.71),focus,
            (.358,3.47),219.,(.743,.874,1.),along=(0.,0.,1.))
    fixture('Near • warm pin',(-.276,-2.,1.392),INSPECT[code][1],
            (.136,1.67),82.,(1.,.921,.786),along=(0.,0.,1.))
    root.render.filepath='//'+code+'-rack.png'
    bpy.context.view_layer.update()
    extent=frame_margin(root,rig.group)
    if extent>.455:root.camera.data.lens*=.455/extent
    return root


def inspect(scene,track,check_paths):
    code=scene.name
    master_file,digest=master(track,code)
    assert scene['Vehicle SHA256']==digest and scene['Rake design']==sig(HERE/'test_frames.py')
    assert LABELS[code]==scene['Instrument study'] and scene.camera is not None
    body,=[c for c in scene.collection.children if c.library]
    saved_path=body.library.filepath
    assert scene.camera.name==code+' • Pressure rake'
    assert scene.objects[code+' • Probe lip'].data.dof.use_dof
    if check_paths:assert saved_path.startswith('//') and scene.render.filepath=='//'+code+'-rack.png'
    assert Path(bpy.path.abspath(saved_path)).resolve()==master_file.resolve()
    assert all(obj.data.library==body.library for obj in body.all_objects if obj.type=='MESH')
    count=sum(len(obj.data.polygons)for obj in body.all_objects if obj.type=='MESH')
    assert count>280000
    rack=scene.collection.children[code+' • Pressure rakes']
    assert len(rack.objects)==12 and not rack.library
    frac=frame_margin(scene,rack)
    assert frac<=.456,(code,frac)
    parts=json.loads(scene['Inspection'])
    assert len(parts['mounts'])==len(json.loads(rack['Mounts mm']))
    tris=0
    volume=0.
    width=0.
    ports=0
    smallest=None
    for obj in rack.objects:
        assert obj.type=='MESH' and not obj.library and not obj.data.library
        if 'Bored probes' in obj.name:
            count_ports=obj['Machined lengths']
            ports+=count_ports
            # Measure inner and outer diameters on the saved mesh. The
            # full lip consists of 8 rings, without a cap across the hole.
            vv=obj.data.vertices
            assert len(vv)==count_ports*24*8
            assert len(obj.data.polygons)==len(vv)
            for i in range(count_ports):
                addr=i*24*8
                def dia(r):
                    j=addr+r*24
                    return (vv[j].co-vv[j+12].co).length*1000.
                d1,d2=dia(1),dia(6)
                assert abs(d1-d2-1.26)<.001 and 4.25<d2<4.53
                assert dia(0)>dia(7)>d2 and abs(dia(0)-dia(7)-.784)<.001
                smallest=d2 if smallest is None else min(smallest,d2)
        mesh=obj.data
        bm=bmesh.new()
        try:
            bm.from_mesh(mesh)
            bm.normal_update()
            v=bm.calc_volume(signed=True)
            assert v>0. and min(f.calc_area()for f in bm.faces)>1.e-11
            assert all(e.is_manifold and e.is_contiguous for e in bm.edges)
            assert min(t.co.z for t in bm.verts)>0.
            width=max(width,max(abs(t.co.y)for t in bm.verts)*2.e3)
            tris+=len(mesh.loop_triangles)
            volume+=v
        finally:bm.free()
    assert ports==parts['left']+parts['right'] and width<=1900.
    return dict(code=code,ref=digest,polygons=count,bores=ports,
                border=round(.5-frac,5),inletIDmm=round(smallest,3),widthMM=round(width,4),rackTriangles=tris,solidCM3=round(volume*1.e6,3),
                station=parts['x'],mounts=len(parts['mounts']),rows=parts['rows'])


def stage(o):
    file=(o.library or o.work)/'Instruments.blend'
    if not o.work.is_dir():raise OSError(o.work)
    if o.export and file.exists():raise FileExistsError('Keep the existing project: '+file.name)
    if o.audit:
        bpy.ops.wm.open_mainfile(filepath=str(file),load_ui=False,use_scripts=False)
        if len(bpy.data.libraries)!=3 or set(bpy.data.scenes.keys())!=set(LABELS):
            raise ValueError('Broken scene set')
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    out={}
    for code in LABELS:
        if code not in o.cars:continue
        scene=bpy.data.scenes[code] if o.audit else create(o,code)
        bpy.context.window.scene=scene
        report=inspect(scene,o.track,o.audit)
        print('Checked',report,flush=True)
        if o.render:
            if o.audit:configure(o)
            shot=o.work/(code+'-rack.png')
            scene.render.filepath=str(shot)
            bpy.ops.render.render(write_still=True)
            scene.render.filepath='//'+code+'-rack.png'
            report['image']=sig(shot)
            scene.camera=scene.objects[code+' • Probe lip']
            inset=o.work/(code+'-probe.png')
            scene.render.filepath=str(inset)
            bpy.ops.render.render(write_still=True)
            scene.camera=scene.objects[code+' • Pressure rake']
            scene.render.filepath='//'+code+'-rack.png'
            report['macro']=sig(inset)
        out[code]=report
    if o.export:
        for lib in bpy.data.libraries:
            if lib.filepath.startswith('//'):raise ValueError('Use an absolute staging path')
            lib.filepath='//'+os.path.relpath(lib.filepath,file.parent).replace(os.sep,'/')
        bpy.context.window.scene=bpy.data.scenes['W17']
        for area in bpy.context.screen.areas:
            if area.type=='VIEW_3D':
                view=area.spaces.active
                view.overlay.show_overlays=False
                view.region_3d.view_perspective='CAMERA'
                view.shading.color_type='MATERIAL'
        bpy.context.preferences.filepaths.save_version=0
        bpy.context.preferences.filepaths.file_preview_type='NONE'
        result=bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True,relative_remap=False)
        if 'FINISHED' not in result:raise RuntimeError(result)
    if o.audit:
        assert all(p.library for p in bpy.data.images if p.source=='FILE' and p.users)
        if o.render:
            rec=dict(source=sig(HERE/'test_frames.py'),rig=sig(HERE/'instruments.py'),blend=sig(file),
                     cars=out,width=o.width,samples=o.samples)
            (o.work/'Instruments.json').write_text(json.dumps(rec,indent=1)+'\n',encoding='utf8')


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('track',type=Path)
    cli.add_argument('work',type=Path,help='Rolling directory for renders and inspection logs')
    cli.add_argument('--library',type=Path,help='Shared folder containing Instruments.blend')
    cli.add_argument('--width',type=int,default=1920)
    cli.add_argument('--samples',type=int,default=108)
    cli.add_argument('--threads',type=int,default=5)
    cli.add_argument('--device',choices=('CPU','CUDA','METAL','OPTIX','AUTO'),default='CPU')
    cli.add_argument('--cars',nargs='+',choices=list(LABELS),default=list(LABELS))
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument('--export',action='store_true')
    mode.add_argument('--audit',action='store_true')
    cli.add_argument('--render',action='store_true')
    args=cli.parse_args(sys.argv[sys.argv.index('--')+1:])
    if (args.export or args.audit) and args.cars!=list(LABELS):cli.error('Keep all three studies together')
    args.track=args.track.resolve()
    args.work=args.work.resolve()
    args.format='PNG'
    args.exposure=-1.52
    stage(args)
