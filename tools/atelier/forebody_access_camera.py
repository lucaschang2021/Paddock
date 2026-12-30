"""Paired exposures of VCARB 03 service hardware from two locked views."""
from pathlib import Path
import json
import os
import subprocess
import sys
import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_service_pass as fit
from forebody_service_pass import ed, surface_deck
from forebody_fairing_camera import record, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_service_chart.py'
PROOF = work/'profile'


from forebody_fairing_camera import lens
from forebody_elevation_camera import registered
CODE = ed.args[4]
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
import forebody_service_bind as bind

TITLE = bind.TITLE
BASE = bind.BASE
assert CODE==bind.CODE
CROPS={'Side':(449,66,629,156),'Reverse':(1452,534,1984,800)}
STYLES=('Clay','Zebra','Wire')


def detail(code,style,width,high):
    base=bpy.data.scenes[ed.title(code,1)]
    blank=bpy.data.scenes[ed.title(code,5)]
    shift=read(ed.register(code))['shift']
    # Clay includes the hardware. Inspect the receiver alone for reflections and wire.
    if style=='Clay':
        VIEWS[style]=((.266,.325,.639),(-.46,1.,.84),.568,.5)
    else:
        VIEWS[style]=((.306,.329,.637),(-.09,1.,.38),.228,.5)
    sc=inspection(base,code,style,88,width=width,spp=64 if high else 8)
    for ob in list(sc.objects):
        if ob.type=='MESH':
            assert not ob.library and len(ob.users_scene)==1
            bpy.data.objects.remove(ob,do_unlink=True)
    if style=='Wire':
        mat=wire()
        for n in mat.node_tree.nodes:
            if n.type=='WIREFRAME':
                n.inputs[0].default_value=.46
    elif style=='Zebra':
        mat=stripe()
        dot,=[n for n in mat.node_tree.nodes if n.type=='VECT_MATH' and n.operation=='DOT_PRODUCT']
        dot.inputs[1].default_value=(75.,34.,31.)
    else:
        mat=material('Inspection ceramic',(.57,.593,.61),.295)
        sc.view_settings.exposure=-1.24
    show(blank)
    blank.frame_set(1)
    show(blank)
    panel,=[ob for ob in blank.objects if ob.get('Solid in clay')==776]
    query=bpy.context.evaluated_depsgraph_get()
    mesh=bpy.data.meshes.new_from_object(panel.evaluated_get(query),depsgraph=query)
    assert mesh.has_custom_normals and len(mesh.polygons)==panel['Source facets']
    mesh.materials.clear()
    mesh.materials.append(mat)
    obj=bpy.data.objects.new('Port shoulder',mesh)
    obj.matrix_world=panel.matrix_world.copy()
    obj.location.x-=shift
    sc.collection.objects.link(obj)
    if style=='Clay':
        group=[o for o in blank.objects if bind.PIN in o and o['Group']==3]
        assert len(group) in (0,4)
        for ob in group:
            q=ob.copy()
            q.location.x-=shift
            sc.collection.objects.link(q)
    show(sc)
    return sc,dict(parts=['Cockpit shoulder rail'],assembly=style=='Clay')


def point(key,width,high,secondary):
    if key in STYLES:
        return detail(CODE,key,width,high)
    sc=bpy.data.scenes[ed.title(CODE,1)]
    show(sc)
    box=CROPS[key]
    if key=='Side':
        photo,job=registered(CODE)
        _,camera,_,name,offset=job
        measure=('under',camera,box,name,offset)
        origin=photo['sha256']
        assert origin==read(root/'Checks'/(BASE+'.json'))['trace']['image']
    else:
        t=np.asarray(secondary['lens'],float)
        t[4:]*=2701/secondary['frame'][0]
        name,offset=secondary['file'],(0,0)
        assert name=='bahrain-08-rb.webp'
        measure=('reverse',t,box,name,offset)
        origin='17d9907599aa1124edb76228c6096d6e741b5d1e46ce1cc0512a32d8712eb9cc'
    assert digest(REF/name)==origin
    eye=lens.camera(sc,measure,width)
    if key=='Reverse':
        eye.data.clip_start=float(measure[1][3])-5.
    sc.cycles.samples=128 if high else 12
    sc.cycles.seed=662
    sc.cycles.use_denoising=True
    sc.cycles.use_adaptive_sampling=high
    sc.cycles.max_bounces=5
    return sc,dict(file=name,sha256=origin,rect=[a+b for a,b in zip(box,offset*2,strict=True)])


def expose(side, source, shots, device, secondary):
    code = CODE
    high = source['quality'] == 'print'
    width = 1440 if high else 832
    for key in (*CROPS, *STYLES):
        sc, extras = point(key, width, high, secondary)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'{TITLE}-{key}-{side}.png'
        note = frame.with_suffix('.json')
        assert all(p.resolve() == p and not p.is_symlink() for p in (frame, note))
        signature = dict(code=code, source=source, rig=settings, side=side, key=key, content=extras)
        if frame.is_file():
            assert note.is_file() and read(note)['sha256'] == digest(frame)
        if not frame.exists() or read(note)['signature'] != signature:
            print('Inspect', code, key, side, width, settings['samples'], flush=True)
            sc.render.filepath = str(frame)
            bpy.ops.render.render(write_still=True, scene=sc.name)
            assert frame.stat().st_size > 3000, (code, key, 'blank')
            with note.open('w', encoding='utf8') as fp:
                json.dump(dict(signature=signature, sha256=digest(frame)), fp, allow_nan=False)
        view['frames'].append(dict(file=frame.name, sha256=digest(frame), receipt=digest(note)))


def evaluate(quality, device):
    path = ed.path(CODE)
    doc = surface_deck(root, CODE)
    issued = 'service' in doc
    note = CHECK/(BASE+'Study.json' if quality=='print' else TITLE+'Test.json')
    if not issued:
        assert quality=='test'
        for f in (path, ed.receipt(CODE)):
            fit.retain(f)
    original = fit.prior(path)
    base = doc['service']['parent'] if issued else doc['sha256']
    assert digest(original) == base
    secondary = next(p for p in lens.SUPPORT if p['id']=='rb')
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'] if issued else None,
                  tool=digest(Path(__file__)), chart=digest(BOARD), authors=bind.authors(),
                  part=digest(root/(BASE+'.step')), packet=digest(root/'Checks'/(BASE+'.json')),
                  lens=digest(HERE/'forebody_tip_lens.py'), trace=digest(CHECK/'WheelTrace.json'),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'],
                  support=digest(HERE/'support_views.json'), mesh=digest(HERE/'forebody_service_packet.py'))
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/('.'+BASE+'.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['service']
                    assert fit.inspect(CODE,doc,layer['packet']) == layer['groups']
                else:
                    fit.prepare(CODE,doc)
            expose(side, source, shots, device, secondary)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(original) == base and digest(path) == doc['sha256']
    payload = dict(sources=source, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(note)['sources'] == source


if __name__ == '__main__':
    mode, engine = ed.args[2:4]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU','OPTIX')
    evaluate(mode, engine)
