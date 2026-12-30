"""Render the latest endplate revision against its immediate, signed parent.

Use the same track projection for the photograph and the two colour
renders. A dedicated orthographic camera then checks the outboard
assembly and the reflection on the endplate alone. Never write a blend.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from forebody_wall_pass import ed, prior, part, coat
from forebody_pair_views import inspection, VIEWS, stripe, set_device, lamp_state
from forebody_finish_exposure import rig

FOLDER = ed.work/'profile'
BOARD = HERE/'forebody_wall_chart.py'


def centres(blank, code):
    ed.show(blank)
    blank.frame_set(1)
    ed.show(blank)
    shift = ed.read(ed.register(code))['shift']
    panels = [o for o in blank.objects if o.get('Part') == 'Front endplate']
    assert len(panels) == 2

    def cloud(obj):
        xyz = ed.coordinates(obj.data)
        m = np.asarray(obj.matrix_world)
        return xyz @ m[:3, :3].T + m[:3, 3]-[shift, 0., 0.]

    outside = max(panels, key=lambda o: np.mean(cloud(o)[:, 1]))
    p = cloud(outside)
    lo, hi = p.min(0), p.max(0)
    assert .56 < hi[1] < .80 and lo[0] < -2.5, (code, lo, hi)
    return (.5*(lo+hi)).tolist(), float(max(.902, (hi[0]-lo[0])*1.33)), shift, outside.name


def coat_shot(sc, frame, rect, scale, spp):
    ed.show(sc)
    x, y, w, h = rect
    a, b = frame
    r = sc.render
    assert abs(r.resolution_x/r.resolution_y-a/b) < .002
    r.resolution_percentage = 100
    r.resolution_x, r.resolution_y = a*scale, b*scale
    r.use_border = r.use_crop_to_border = True
    # Add a fraction of a pixel to ensure the integer cut is stable.
    r.border_min_x = (x+.06/scale)/a
    r.border_max_x = (x+w+.06/scale)/a
    r.border_min_y = (b-y-h+.06/scale)/b
    r.border_max_y = (b-y+.06/scale)/b
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.color_depth = '8'
    sc.cycles.samples = spp
    return sc


def assembly(primary, blank, code, pose, kind, w, spp):
    c, span, shift, name = pose
    axis = (-.41, 1., .32)
    style = 'Bridge' if kind == 1 else 'Zebra'
    VIEWS[style] = (c, axis, span, .5)
    sc = inspection(primary, code, style, kind, width=w, spp=spp)
    for o in list(sc.objects):
        if o.type == 'MESH':
            assert not o.library
            bpy.data.objects.remove(o, do_unlink=True)
    if kind == 2:
        sc.view_layers[0].material_override = stripe()
    ed.show(blank)
    blank.frame_set(1)
    ed.show(blank)
    count = 0
    for ob in blank.objects:
        if ob.type != 'MESH' or ob.hide_render or ob.get('Group') != 1:
            continue
        if kind == 2 and ob.name != name:
            continue
        q = ob.copy()
        q.animation_data_clear()
        m = ob.matrix_world.copy()
        q.parent = None
        m.translation.x -= shift
        q.matrix_world = m
        sc.collection.objects.link(q)
        count += 1
    assert count > 10 if kind == 1 else count == 1, (code, count, name)
    ed.show(sc)
    return sc


def render(sc, stem, key, source, j, mode, reports, count):
    ed.show(sc)
    set_device(sc, 'OPTIX')
    settings = lamp_state(sc) if key else rig(sc)
    signature = dict(rig=settings, sources=source, view=key, stage=j, mode=mode)
    archive = reports.setdefault(str(key), dict(rig=settings, files=[]))
    assert settings == archive['rig'], (key, [k for k in settings if settings[k] != archive['rig'][k]])
    folder = FOLDER
    dest = folder/(stem+str(key)+'-'+str(j)+'.png')
    record = dest.with_suffix('.json')
    assert not dest.is_symlink() and not record.is_symlink()
    old = None
    if dest.exists():
        old = ed.read(record)
        assert old['hash'] == ed.digest(dest)
    if old is None or old['signature'] != signature:
        sc.render.filepath = str(dest)
        sc.render.use_persistent_data = False
        bpy.ops.render.render(write_still=True, scene=sc.name)
        assert dest.stat().st_size > 5000
        record.write_text(json.dumps(dict(signature=signature, hash=ed.digest(dest))), encoding='utf8')
    archive['files'].append([dest.name, ed.digest(dest)])
    print('Optical check', source['code'], key, j, count, ed.digest(dest)[:10], flush=True)


def publish(code, mode):
    carfile = ed.path(code)
    desk = ed.read(ed.receipt(code))
    assert ed.digest(carfile) == desk['sha256']
    issued = 'wall' in desk
    meta = desk.get('wall', {})
    test = mode == 'test'
    assert issued or test
    if issued:
        assert meta['authors'] == part.authors()
        assert ed.digest(prior(carfile)) == meta['parent']
    now = ed.CHECKS/(code+'-Wall.json')
    wall = ed.read(now)
    audit = wall['audit']
    rows = ed.read(HERE/'bahrain.json')['studies']
    row, = [r for r in rows if r['plate'] == audit['plate'] and r['row'] == audit['row']]
    frame = row['frame']
    photo = 'test-%d.jpg' % audit['plate']
    path = ed.work.parent/'shared'/'reference'/photo
    points = audit['primary']+audit['second']
    x = [p[0] for p in points]
    centre = int((min(x)+max(x))*.5)
    roi = [900+centre-102, int(row['front'][1])-65+30, 204, 102]
    assert roi[0]+roi[2] <= frame[0] and roi[1]+roi[3] <= frame[1]
    source = dict(code=code, current=desk['sha256'], parent=meta.get('parent', desk['sha256']),
                  wall=ed.digest(now), programs=part.authors(), optics=ed.digest(Path(__file__)),
                  chart=ed.digest(BOARD), rig=ed.digest(HERE/'forebody_finish_exposure.py'),
                  studio=ed.digest(ed.root/'Source/gauges.py'), assembly=ed.digest(HERE/'forebody_pair_views.py'),
                  plate=photo, hash=ed.digest(path), row=row['row'], frame=frame, roi=roi, mode=mode)
    label = 'WallTest' if test else code+'-Wing'
    ledger = ed.work/'checks'/(label+'.json')
    if ledger.is_file():
        old = ed.read(ledger)
        if old['sources'] == source and ed.digest(ed.work/'audit'/old['file']) == old['sha256']:
            print('Current', old['file'], flush=True)
            return
    prev = ed.root/('.'+code+'-Side.link.blend')
    assert not prev.exists() and not prev.is_symlink()
    shots = {}
    try:
        if issued:
            os.link(prior(carfile), prev)
        pose = None
        for j in (0, 1):
            path = prev if issued and j == 0 else carfile
            bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            sc = bpy.data.scenes[ed.title(code, 1)]
            blank = bpy.data.scenes[ed.title(code, 5)]
            if j and not issued:
                job, rules, clay, rows = part.packet(ed.root, ed.work, code, False)
                ed.show(sc)
                part.install(sc, rules, ed.replace)
                coat.apply(sc, code, True)
                ed.show(blank)
                part.clay(blank, rows, clay, ed, True)
            if j and issued:
                assert sc[part.TAG] == wall['step']['sha256']
                assert coat.apply(sc, code) == meta['groups']['1']['enamel']
            if j == 0:
                pose = centres(blank, code)
            scale, spp = (3, 16) if test else (7, 112)
            coat_shot(sc, frame, roi, scale, spp)
            render(sc, 'WallPanel-', 0, source, j, mode, shots, len(sc.objects))
            for key in (1, 2):
                plate = assembly(sc, blank, code, pose, key, 204*scale, 16 if test else 56)
                render(plate, 'WallPanel-', key, source, j, mode, shots, len(plate.objects))
    finally:
        if issued and prev.exists():
            assert prev.samefile(prior(carfile)) and not prev.is_symlink()
            prev.unlink()
    tmp = ed.work/'checks'/'WallPanel.pending.json'
    assert not tmp.is_symlink()
    tmp.write_text(json.dumps(dict(sources=source, views=shots, pose=pose)), encoding='utf8')
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(ed.root), str(ed.work), label], check=True)


if __name__ == '__main__':
    mode, *codes = ed.args[2:]
    assert __debug__ and mode in ('test', 'print')
    for code in codes:
        publish(code, mode)
