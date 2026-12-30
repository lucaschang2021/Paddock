"""Small linked, matched A/B Blender study. Base engineering assemblies are read-only."""
from pathlib import Path
import io
import json
import os
import sys
import subprocess

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode=True
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_surface import args, root, work, link, proxy, show, replace, read, digest, set_screen
from forebody_front_field import coordinates, indices, hasharr
import forebody_sakhir_bind as kit
import forebody_throat_bind as inlet
import forebody_surface as ed
import forebody_tip_lens as lens

BOOK = root/'Sakhir.blend'
NOTE = root/'Checks/Sakhir.json'
TMP = root/'.Sakhir.pending.blend'
SWAP = root/'Checks/.Sakhir.pending.json'


def recipe():
    result = {}
    for code in kit.CODES:
        record = root/'Checks'/(code+'-Surface.json')
        data = read(record)
        assert data['sha256']==digest(root/data['file'])
        result[code] = dict(mesh=data['sha256'], register=digest(record),
                            update=digest(root/'Checks'/(code+'-Sakhir.json')))
    return result


def name(code,clay,test):
    number=1+int(clay)*2+int(test)
    return code+' / 0'+str(number)+'  '+('油泥' if clay else '涂装')+' · '+('巴林测试' if test else '比赛')


def carbon():
    return inlet.carbon('Sakhir / satin twill',foil=True)


def load_packet(code,mat):
    src = HERE/'forebody_sakhir_packet.py'
    cmd = [os.environ['ATELIER_FIT_PY'],'-B',str(src),str(root),code]
    result = subprocess.run(cmd,stdout=subprocess.PIPE,cwd=HERE.parents[1],timeout=600,check=True)
    pieces = {}
    with np.load(io.BytesIO(result.stdout),allow_pickle=False) as data:
        p = json.loads(data['manifest'].tobytes())
        assert p['code']==code and p['author']==digest(src)
        for r in p['jobs']:
            ident = r['id']
            v,f,n = (data[str(ident)+k] for k in 'vfn')
            name = code+' / '+str(ident)+' / Sakhir foil'
            m = bpy.data.meshes.new(name)
            m.from_pydata((v*.001).tolist(),[],f.tolist(),shade_flat=False)
            m.materials.append(mat)
            m.update()
            assert len(m.polygons)==r['triangles'] and len(m.vertices)==r['vertices']
            assert not m.validate(clean_customdata=False)
            m.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767).tolist())
            m[kit.TAG]=p['source']
            m.update()
            ob=bpy.data.objects.new(name,m)
            assert ob.name==name
            ob[kit.PIN]=ident
            ob['Part']=r['part']
            ob['Group']=5
            ob['Centre (mm)']=r['origin']
            ob['Enclosed (mm3)']=r['exact']
            ob['Facets']=len(f)
            ob['Net digest']=r['net']
            ob.location=np.array(r['origin'])*.001
            pieces[ident]=ob
            r.update(position=hasharr(coordinates(m)),index=hasharr(indices(m)),object=name)
    return p,pieces


def pose(p,key):
    kind,t,crop,photo,offset=p['lenses'][key]
    measure = tuple(np.array(i) for i in t) if kind=='under' else np.asarray(t,float)
    return (kind,measure,crop,photo,offset)


def aim(scene,p,key,width=1360):
    job=pose(p,key)
    camera=lens.camera(scene,job,width)
    if key=='Angle' and job[1][3]>10.:
        camera.data.clip_start=float(job[1][3])-5.
    return camera


def clay_camera(scene,code,width):
    eye=bpy.data.cameras.new(code+' / tooling inspection')
    eye.type='ORTHO'
    eye.dof.use_dof=False
    eye.ortho_scale=.716
    eye.clip_start=.25
    eye.clip_end=16.
    ob=bpy.data.objects.new(eye.name,eye)
    scene.collection.objects.link(ob)
    target=Vector((.24 if code=='RB22' else .318,0.,.942 if code=='RB22' else .956))
    target.x+=read(work/'checks'/(code+'-Register.json'))['shift']
    offset=Vector((-1.6,1.055,.519))
    ob.location=target+offset
    ob.rotation_euler=(-offset).to_track_quat('-Z','Y').to_euler()
    scene.camera=ob
    r=scene.render
    r.resolution_x=width
    r.resolution_y=round(width*11/17)
    r.resolution_percentage=100
    r.pixel_aspect_x=r.pixel_aspect_y=1.
    r.use_border=False
    r.use_crop_to_border=False
    r.use_motion_blur=False
    r.use_compositing=False
    r.use_sequencer=False
    return ob


def choose(scene,code,p,clay,test):
    show(scene)
    scene.timeline_markers.clear()
    scene.frame_set(1)
    scene.name=name(code,clay,test)
    scene['Reference assembly']=p['code']+'-Surface.blend'
    scene['说明']=('巴林套件仅在本场景安装。' if test else '保留原来比赛配置。')+'切换相邻场景，可按相同视角核对短翼和进气口。'
    scene.render.filepath=bpy.path.relpath(str(work/'profile'/'Sakhir.png'),start=str(root))
    cam=clay_camera(scene,code,1360) if clay else aim(scene,p,'Track')
    scene.cycles.use_denoising=True
    scene.cycles.samples=80
    scene.cycles.max_bounces=6
    scene.cycles.seed=914
    bpy.context.view_layer.update()
    assert scene.camera==cam


def assemble():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    dummy=bpy.context.scene
    packets={}
    mat=carbon()
    for code in kit.CODES:
        deck=read(root/'Checks'/(code+'-Surface.json'))
        p,pool=load_packet(code,mat)
        p['shift']=read(work/'checks'/(code+'-Register.json'))['shift']
        assert 1.52<p['shift']<1.67
        packets[code]=p
        if code=='VF-26':
            bank=inlet.load(root,'Scoop')
            assert deck['duct']['packet']==inlet.chart(root,'Duct')
            chosen={}
            p.update(profile=bank['plan'],profiles={})
        for clay in (False,True):
            target=deck['scenes']['5' if clay else '1']['name']
            parent=link(root/deck['file'],target)
            for test in (False,True):
                scene=proxy(parent,code)
                choose(scene,code,p,clay,test)
                if test:
                    if code=='VF-26':
                        shift=p['shift'] if clay else None
                        inlet.apply(scene,bank,replace,chosen,shift,ed)
                        p['profiles']['clay' if clay else 'paint']=inlet.inspect(scene,bank,shift,ed)
                    members=pool
                    if clay:
                        # White-car coordinates are measured from the front axle.
                        members={}
                        trim=next(o.active_material for o in scene.objects if o.type=='MESH'
                                  and o.active_material and 'MAT_Carbon_AeroStructural' in o.active_material.name)
                        for row in p['jobs']:
                            i=row['id']
                            ob=pool[i].copy()
                            ob.name=pool[i].name+' / clay'
                            ob.location.x+=p['shift']
                            ob.material_slots[0].link='OBJECT'
                            ob.material_slots[0].material=trim
                            row['clayObject']=ob.name
                            members[i]=ob
                    print(scene.name,kit.mount(scene,p,members,replace,{},clay),flush=True)
            bpy.data.scenes.remove(parent)
    show(bpy.data.scenes[name(kit.CODES[0],False,True)])
    bpy.data.scenes.remove(dummy)
    set_screen(bpy.context.scene)
    return packets


def review(packets):
    import math
    assert not any(l.is_missing for l in bpy.data.libraries)
    result={}
    for code,p in packets.items():
        assert p['source']==digest(root/(code+'-Sakhir.step'))
        for clay in (False,True):
            a,b=[bpy.data.scenes[name(code,clay,test)] for test in (False,True)]
            show(a)
            assert not a.library and not b.library and a.world==b.world
            assert not any(kit.PIN in o for o in a.objects)
            if clay:
                assert sum(o.get('Part')=='Airbox horn' for o in a.objects)==(2 if code=='RB22' else 0)
            else:
                kit.identify(a,p['rule'])
            result[a.name]=dict(objects=len(a.objects),clay=clay)
            show(b)
            result[b.name]=kit.inspect(b,p,clay)
            assert len(set(o.data for o in b.objects if kit.PIN in o and o.visible_get()))==2
            if clay:
                scoop,=[o for o in b.objects if o.get('Part')=='Roll hoop intake']
                rim=np.array([(scoop.matrix_world@v.co)[:] for v in scoop.data.vertices])
                for part in (o for o in b.objects if kit.PIN in o):
                    center=np.asarray(part.location)
                    assert rim[:,0].min()-.02<center[0]<rim[:,0].max()+.20
                    assert rim[:,2].min()<center[2]<rim[:,2].max()
            for c in (a,b):
                assert c.camera and c.camera.type=='CAMERA'
                assert c.render.resolution_x==1360 and c.render.resolution_y==880
                assert c.camera.data.type=='ORTHO'
            assert np.allclose(a.camera.matrix_world,b.camera.matrix_world)
            assert math.isclose(a.camera.data.ortho_scale,b.camera.data.ortho_scale)
            lost=[q for q in set(a.objects)-set(b.objects) if q.type=='MESH']
            if code=='RB22':
                assert len(lost)==1+int(clay)
                if not clay:
                    assert set(lost)=={kit.identify(a,p['rule'])}
            else:
                assert a[inlet.STAMP]=='Duct' and b[inlet.STAMP]=='Scoop'
                assert len(lost)==(3 if clay else 4)
                assert sum(inlet.PIN in ob for ob in lost)==2
                bank=inlet.load(root,'Scoop')
                assert bank['plan']==p['profile']
                show(b)
                actual=inlet.inspect(b,bank,p['shift'] if clay else None,ed)
                assert actual==p['profiles']['clay' if clay else 'paint']
    assert len(result)==8
    show(bpy.data.scenes[name(kit.CODES[0],False,True)])
    return result


def run(action):
    assert __debug__ and action in ('verify','test','publish')
    assert all(not path.is_symlink() and path.resolve()==path for path in (BOOK,NOTE,TMP,SWAP))
    assert not TMP.exists() and not SWAP.exists()
    baseline=recipe()
    assert BOOK.exists()==NOTE.exists()
    prior={}
    if BOOK.exists() and action!='verify' and read(NOTE)['sources']!=baseline:
        for path in (BOOK,NOTE):
            saved=work.parent/'shared'/'v1_baseline'/('BeforeDuctSakhir'+path.suffix)
            assert saved.resolve()==saved and saved.is_file() and path.samefile(saved)
            prior[path]=saved
        assert digest(BOOK)==read(NOTE)['sha256']
    if action=='verify' or action=='publish' and BOOK.exists() and not prior:
        r=read(NOTE)
        assert r['file']==BOOK.name and r['sha256']==digest(BOOK) and r['sources']==baseline
        assert kit.authors()==r['authors']
        bpy.ops.wm.open_mainfile(filepath=str(BOOK),load_ui=False,use_scripts=False)
        assert r['entries']==review(r['packets'])
        print('Sakhir verified',len(r['entries']),BOOK.stat().st_size,flush=True)
        return
    try:
        packets=assemble()
        entries=review(packets)
        bpy.context.preferences.filepaths.save_version=0
        for _ in range(3):
            for lib in bpy.data.libraries:
                if lib.parent:
                    continue
                target=Path(bpy.path.abspath(lib.filepath)).resolve()
                assert target.is_file() and root.parent in target.parents
                lib.filepath=bpy.path.relpath(str(target),start=str(root))
            result=bpy.ops.wm.save_as_mainfile(filepath=str(TMP),compress=True,
                                               relative_remap=False,copy=True)
            assert 'FINISHED' in result and 1024<TMP.stat().st_size<18*1024**2
            bpy.ops.wm.open_mainfile(filepath=str(TMP),load_ui=False,use_scripts=False)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        else:
            raise AssertionError('Absolute library paths')
        assert review(packets)==entries and baseline==recipe()
        print('Sakhir re-opened',len(entries),'scenes',TMP.stat().st_size,'bytes',flush=True)
        if action=='publish':
            doc=dict(file=BOOK.name,sha256=digest(TMP),entries=entries,packets=packets,
                     authors=kit.authors(),sources=baseline)
            SWAP.write_text(json.dumps(doc,ensure_ascii=False,indent=1,allow_nan=False)+'\n','utf8')
            assert read(SWAP)==doc
            if prior:
                assert all(path.samefile(saved) for path,saved in prior.items())
            else:
                assert not BOOK.exists() and not NOTE.exists()
            TMP.replace(BOOK)
            try:
                SWAP.replace(NOTE)
            except BaseException:
                if prior:
                    os.link(prior[BOOK],TMP)
                    TMP.replace(BOOK)
                else:
                    BOOK.rename(TMP)
                raise
    finally:
        for f in (TMP,SWAP):
            if f.is_file() and not f.is_symlink():
                f.unlink()


if __name__=='__main__':
    run(args[2])
