"""Open the delivered Blend files afresh and check relative geometry links.

blender -b -t 4 --factory-startup --disable-autoexec --python-exit-code 1
  --python tools/atelier/track_library_check.py -- Track [--sweeps]
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
from grid import GRID
from track_library import hero_path,vehicle


def read(file):
    return json.loads(file.read_text(encoding='utf8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_file(path,master,model,view):
    sweep=view=='sweep'
    code=path.stem if view in ('profile','sweep') else path.stem.rsplit('-',1)[0]
    root=hero_path(path,code)
    row=master if sweep else read(path.with_suffix('.json'))
    if not sweep:
        assert row['scene']==view and row['blend']==digest(path),path
    assert row['glb']==model and row['code'].replace(' ','-')==code,path
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    assert scene['Atelier series']=='track' and scene['Atelier model'].replace(' ','-')==code,path
    assert scene['Source model SHA-256']==model and scene['Atelier view']==row['scene'],path
    if view=='angle':
        from track_reflector import RETURNS,fixture_readback
        assert json.loads(scene['Outdoor returns'])==row['outdoor']==RETURNS[scene['Atelier team']],path
        assert row['fixtures']==fixture_readback(scene),path
        assert len(row['fixtures']['source'])==row['lamps'],path
        assert scene.view_settings.view_transform==row['viewTransform']==row['outdoor']['view'],path
        assert scene.view_settings.look==row['look'],path
        assert abs(row['exposure']-scene.view_settings.exposure)<.00001,path
    assert scene.camera and scene.camera.type=='CAMERA' and scene.render.filepath.startswith('//'),path
    assert not [img.name for img in bpy.data.images if img.source=='FILE' and img.users and
                (not img.packed_file or not img.filepath.startswith('//'))],path
    objects=vehicle(scene)
    assert all(ob.data and len(ob.data.vertices) and ob.material_slots and
               all(slot.material for slot in ob.material_slots) for ob in objects),path
    linked=[ob for ob in objects if ob.data.library]
    meshes=[ob for ob in scene.objects if ob.type=='MESH']
    assert row['objects']==len(meshes) and row['triangles']==sum(len(ob.data.loop_triangles) for ob in meshes),path
    if view=='hero':
        assert not linked and not bpy.data.libraries and not scene.get('Linked vehicle'),path
    else:
        record=json.loads(scene['Linked vehicle'])
        if not sweep:assert record==row['library'],path
        assert record['sha256']==master['blend'] and record['master']==root.name,path
        assert len(bpy.data.libraries)==1,path
        lib=bpy.data.libraries[0]
        rel=lib.filepath.replace('\\','/')
        assert rel.startswith('//') and rel==record['relative'] and not lib.is_missing,(path,rel)
        assert Path(bpy.path.abspath(lib.filepath)).resolve()==root.resolve(),path
        assert len(linked)==record['meshes']>0 and len(objects)==record['objects'],path
        assert sum(len(ob.data.polygons) for ob in linked)==record['polygons'],path
        assert sum(len(ob.data.polygons) for ob in objects)==record['totalPolygons'],path
        assert all(not ob.data.is_missing and ob.material_slots[0].link=='OBJECT' for ob in linked),path
        assert record['polygons']>=record['totalPolygons']*.5,path
    if code=='W17' and view in ('front','cockpit'):
        import track_bench
        assert row['bench']==digest(Path(track_bench.__file__)),path
        assert track_bench.inspect(scene)==row['softboxes'],path
    if code=='W17' and view=='cockpit':
        import track_seat
        assert digest(Path(track_seat.__file__))==row['seat']
        assert scene['Fitted head pad']
        assert track_seat.verify(scene)==row['seatFaces']==scene['Cockpit finish faces']==4724
    if view=='survey' and code=='AMR26':
        from track_amr_interface import verify
        from track_amr_kit import spec
        from track_test_lacquer import spec as treatment
        assert row['vents']==spec(code,view) and verify(scene)==row['installedVents'],path
        assert row['laminate']==treatment(code,view),path
        assert scene['Applied finish']==row['laminate']['treatment'],path
    if view=='angle' and code=='R26':
        from track_r26_interface import verify
        from track_r26_kit import spec
        assert row['sidebox']==spec(code,view) and verify(scene)==row['fitted'],path
    if view in ('angle','profile'):
        from track_shutter import verified
        verified(scene,next(c for c in GRID if c.code.replace(' ','-')==code),row['motion'])
    if view in ('hero','profile'):
        from track_test_tyres import check_wheel_fields
        check_wheel_fields(scene,next(car for car in GRID if car.code.replace(' ','-')==code))
    if view=='profile':assert any(ob.data.shape_keys and not ob.data.library for ob in objects),path
    if sweep:assert (scene.frame_start,scene.frame_end)==(1,141),path
    print(path.name,len(linked),'shared meshes of',len(objects),path.stat().st_size,'bytes',flush=True)
    return dict(file=path.name,objects=len(objects),shared=len(linked),bytes=path.stat().st_size)


if __name__=='__main__':
    ap=ArgumentParser()
    ap.add_argument('root',type=Path)
    ap.add_argument('--cars',nargs='+',choices=[car.code.replace(' ','-') for car in GRID],
                    default=[car.code.replace(' ','-') for car in GRID])
    ap.add_argument('--views',nargs='+',help='Defaults to all editable views for the specified cars')
    ap.add_argument('--sweeps',action='store_true')
    opts=ap.parse_args(sys.argv[sys.argv.index('--')+1:])
    count=size=0
    for code in opts.cars:
        master=read(opts.root/'Studio'/(code+'-hero.json'))
        model=digest(opts.root/'GLB'/(code+'.glb'))
        views='hero front cockpit feature side angle mix1 mix2 mix3 profile'.split()
        if code=='AMR26':views.append('survey')
        for view in (opts.views or views)+(['sweep'] if opts.sweeps else []):
            folder={'profile':'Profiles','sweep':'Sweeps'}.get(view,'Studio')
            name=code+'-'+view if folder=='Studio' else code
            report=check_file(opts.root/folder/(name+'.blend'),master,model,view)
            count+=1
            size+=report['bytes']
    print(count,'Blender projects reopened and verified,',size,'bytes',flush=True)
