"""Second daylight plate. Switch only the ID paint visible in the reference.

Operate on an unsaved scene in a fresh Blender process. The primary render
retains its original session finish. Both frames of the second comparison
use the same driver ID. Never save a source library or retouch the render.
"""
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
from forebody_front_field import coordinates, indices, hasharr, normal_stamp, digest
from forebody_photo_marks import MARKS, SWAPS

# Exactly one contiguous painted component (begin, end), outside span,
# and the first full cross-section of the ferrule. Where the prepreg has
# its own material, defer to that slot rather than a width threshold.
RINGS = {
    'W17': (9857, 12438, 256, 87.8),
    'AMR26': (9922, 13487, 272, 82.9),
    'A526': (9857, 13422, 270, 92.8),
    'FW48': (9922, 13487, 266, 83.4),
    'VCARB-03': (8882, 12775, 268, 95.0),
    'VF-26': (9987, 13880, 260, 89.0),
    'R26': (9662, 13555, 258, 82.2),
    'MAC-26': (9922, 13815, 264, 82.4),
}


def select(scene, code):
    # SF-26 only changes on the third view of the intake. Its two
    # standard exposures remain yellow, with no changes in SWAPS.
    lo, hi, width, outer = (9922,13487,268,82.83) if code=='SF-26' else RINGS[code]
    winners = []
    for obj in scene.objects:
        if obj.type != 'MESH' or obj.hide_render or len(obj.data.vertices) < hi:
            continue
        if not obj.name.startswith('Engine cover'):
            continue
        p = coordinates(obj.data)
        ids = np.flatnonzero(p[:, 2] > 1.015)
        if np.array_equal(ids, np.arange(lo, hi)):
            winners.append((obj, p))
    assert len(winners) == 1, (scene.name, code, len(winners))
    ob, p = winners[0]
    m = ob.data
    tri = indices(m).reshape(-1, 3)
    valid = (tri >= lo) & (tri < hi)
    upper = valid.all(1)
    assert np.array_equal(upper, valid.any(1))
    assert m.has_custom_normals and upper.sum() in (4876, 6796, 7436)
    y = p[tri, 1] * 1000
    assert abs(np.ptp(y[upper]) - width) < .01
    caps = upper & (abs(y).min(axis=1) > width * .5 - .01)
    assert caps.sum() == 76 and (caps & (y.mean(1) > 0)).sum() == 38
    slots = np.empty(len(tri), 'i')
    m.polygons.foreach_get('material_index', slots)
    assert not slots[caps].any()
    if slots[upper].any():
        change = upper & (slots == 0)
    else:
        # Use a single complete ring on each side of the band.
        # The W17 has a notch on one side only. Its two sets of rings
        # have different counts and different lateral stations.
        left, right = [min((sign*y[upper]).ravel(), key=lambda v: abs(float(v)-outer))
                       for sign in (-1, 1)]
        assert max(abs(left-outer), abs(right-outer)) < 6
        change = upper & (((y.max(1) > -left+.001) & (y.min(1) < right-.001)) | caps)
    tube = upper & ~change
    left, right = [int((tube & (sign*y.mean(1) > 0)).sum()) for sign in (-1, 1)]
    assert min(left, right) >= 480 and not change[(abs(y).min(1) > 103) & ~caps].any()
    assert change[upper & (abs(y).max(1) < 76)].all()
    assert not (change & ~upper).any() and not (caps & tube).any()
    meta = dict(bar=int(change.sum()-caps.sum()), endDiscs=int(caps.sum()),
                untouched=[left, right], selected=hasharr(tri[change]), points=hasharr(p),
                texcoords=normal_stamp(m), shade=0 if code=='SF-26' else int(MARKS[code][1][2]))
    return ob, slots, change, meta


def finish(scene, code, studio):
    source, slots, change, meta = select(scene, code)
    stamp = (len(scene.objects), source.matrix_world.copy())
    fitted = source.copy()
    fitted.data = source.data.copy()
    target = fitted.data
    mat = bpy.data.materials.new(code+' / Second reference / ID')
    mat.use_nodes = True
    shader, = (n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    colour = (.647, .981, .0034, 1.) if meta['shade'] else (.0052, .0057, .0064, 1.)
    for key, value in [('Base Color', colour), ('Roughness', .399), ('Metallic', 0.),
                       ('Coat Weight', .123), ('Coat Roughness', .297), ('Specular IOR Level', .237)]:
        shader.inputs[key].default_value = value
    updated = slots.copy()
    updated[change] = len(target.materials)
    target.materials.append(mat)
    target.polygons.foreach_set('material_index', updated)
    target.update()
    from assemble import replace
    replace(scene.collection, {source: fitted}, 'Daylight ID')
    studio.show(scene)
    bpy.context.view_layer.update()
    assert (len(scene.objects), fitted.matrix_world) == stamp
    check = np.empty_like(slots)
    target.polygons.foreach_get('material_index', check)
    assert np.array_equal(check, updated) and np.array_equal(check[~change], slots[~change])
    assert np.array_equal(indices(target), indices(source.data))
    assert hasharr(coordinates(target)) == meta['points'] and normal_stamp(target) == meta['texcoords']
    assert target.has_custom_normals and source.data is not target
    assert source not in list(scene.objects) and fitted in list(scene.objects)
    assert fitted.material_slots[-1].material == mat
    return meta


def load_previous(studio, path, code):
    link = studio.root/('.'+code+'-ID.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(path, link)
        studio.fit.open_scene(link)
        assert not any(lib.is_missing for lib in bpy.data.libraries)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(path):
            link.unlink()


def compare(studio, code, device, probe):
    assert code in SWAPS
    receipt = studio.CHECK/(code+'-RoofStudy.json')
    old = studio.read(receipt)
    path = studio.ed.path(code)
    original = studio.previous(path)
    source = dict(old['sources'])
    images = studio.work/'audit'/old['file']
    assert digest(images) == old['sha256']
    assert source['code'] == code and source['quality'] == 'print'
    assert digest(original) == source['parent'] and digest(path) == source['current']
    assert source['tool'] == digest(Path(studio.__file__)) and source['chart'] == digest(studio.BOARD)
    assert source['lens'] == digest(HERE/'forebody_tip_lens.py')
    assert all(digest(studio.REF/name) == h for name, h in source['photos'].items())
    meta = dict(author=digest(Path(__file__)), marks=digest(HERE/'forebody_photo_marks.py'),
                yellow=[p[2] for p in MARKS[code]])
    if not probe and source.get('daylightID') == meta:
        print('Current', code, flush=True)
        return
    source['daylightID'] = meta
    second = studio.read(studio.CHECK/'Secondary.json')['cars'][code]
    k, t, box, file, offset = next(v for v in studio.lens.layout(code) if v[0] == 'halo')
    jobs = dict(Primary=(k,t,studio.opening(code,box),file,offset), Alternate=studio.alternate(code,second))
    assert source['reverse'] == second['lens'] and second['sha256'] == digest(studio.REF/second['file'])
    old_sources = [original, path]
    shots = {}
    for i, parent in enumerate(old_sources):
        if i:
            studio.fit.open_scene(parent)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
        else:
            load_previous(studio, parent, code)
        if not probe:
            studio.expose(i, source, shots, device, jobs, ('Primary',))
        scene = bpy.data.scenes[studio.ed.title(code, 2)]
        studio.show(scene)
        report = finish(scene, code, studio)
        print('Sleeves', code, i, report['shade'], report['bar'], report['untouched'], flush=True)
        if not probe:
            studio.expose(i, source, shots, device, jobs, ('Alternate',))
            shots['Alternate']['frames'][i]['assignment'] = report
    if probe:
        return
    # The original tooling sheets isolate earlier geometric changes. Reopen
    # exactly the same component baselines for the three unpainted views.
    if code in ('R26', 'VF-26'):
        prior = (studio.radio if code == 'R26' else studio.duct).prior(path)
        assert digest(prior) == source['priorRadio' if code == 'R26' else 'priorDuct']
        load_previous(studio, prior, code)
        studio.expose(0, source, shots, device, jobs, studio.SCOPE)
        studio.fit.open_scene(path)
        studio.expose(1, source, shots, device, jobs, studio.SCOPE)
    for key, entry in old['shots'].items():
        assert shots[key]['rig'] == entry['rig'] and shots[key]['setup'] == entry['setup'], (code, key)
    assert digest(original) == source['parent'] and digest(path) == source['current']
    assert studio.read(receipt) == old and digest(images) == old['sha256']
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(studio.BOARD),
                    str(studio.root), str(studio.work)],
                   input=json.dumps(dict(sources=source, shots=shots), allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert studio.read(receipt)['sources'] == source


if __name__ == '__main__':
    import forebody_lip_camera as lens
    option, engine, *codes = lens.ed.args[2:]
    assert __debug__ and option in ('probe', 'print') and engine in ('CPU', 'OPTIX')
    assert tuple(RINGS) == SWAPS
    for key in codes or SWAPS:
        compare(lens, key, engine, option == 'probe')
