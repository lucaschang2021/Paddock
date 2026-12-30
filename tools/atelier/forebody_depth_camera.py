"""Side elevations of one signed clay model with and without its front wheels."""
from pathlib import Path
import json
import os
import subprocess
import sys

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_lineup as book
from forebody_lineup import args, root, work, digest, read, show
from forebody_pair_views import lamp_state, set_device
from forebody_depth import envelope

PROOF = work/'profile'
CHART = HERE/'forebody_depth_chart.py'


def cut(sc, code):
    data = read(root/'Checks'/(code+('-Wall' if code == 'A526' else '-Cap')+'.json'))
    shell = data['step']['items'][0]
    receipt = read(root/'Checks'/(code+'-Complete.json'))['nose']
    if 'wallNet' in receipt:
        assert code == 'A526' and shell['net'] == receipt['wallNet']
        shell = read(root/'Checks'/'A526-Datum.json')['items'][0]
        if 'chinFit' in receipt:
            assert shell['net'] == receipt['datumNet']
            shell = read(root/'Checks'/'A526-Chin.json')['items'][0]
            assert shell['parent'] == receipt['datumNet']
    assert shell['net'] == receipt['net']
    assert shell['part'] == 'Survival cell and nose'
    nose, = [o for o in sc.objects if o.get('Part') == shell['part']]
    assert not nose.modifiers and not nose.parent
    v = np.empty((len(nose.data.vertices), 3), dtype=np.float32)
    nose.data.vertices.foreach_get('co', v.ravel())
    m = np.asarray(nose.matrix_basis)
    p = v @ m[:3, :3].T + m[:3, 3]
    p[:, 0] += sc['Clay to track X (m)']
    p = p[:, [0, 2, 1]]*1.e3
    nose.data.calc_loop_triangles()
    f = np.empty((len(nose.data.loop_triangles), 3), dtype=np.int32)
    nose.data.loop_triangles.foreach_get('vertices', f.ravel())
    distances = np.array([s['setback'] for s in shell['sections']]+[1450., 1700., 1900., 2100.])
    datum = float(p[:, 0].min())
    rows = envelope(p, f, datum+distances)
    err = np.ptp(rows[:-4, :2], axis=1)-[s['new'] for s in shell['sections']]
    print('Vertical distance', code, 'max', round(float(abs(err).max()), 3),
          'mm at', distances[np.argmax(abs(err))], flush=True)
    return dict(datum=datum, stations=distances.tolist(), clay=rows.tolist(),
                faces=len(f), vertices=len(v), net=shell['net'])


def mount(code, rec):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parent = book.link(root/rec['file'], rec['scenes']['5']['name'])
    assert parent[book.WING] == rec['wall']['packet']['source']
    sc = book.proxy(parent, code)
    book.profile(sc, code)
    bpy.data.scenes.remove(parent)
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    return sc


def exposures(sc, source, mode, device):
    test = mode == 'test'
    show(sc)
    sc.frame_set(1)
    width, height = (1232, 484) if test else book.CROP
    sc.render.resolution_x, sc.render.resolution_y = width, height
    sc.render.use_persistent_data = False
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    sc.render.image_settings.color_depth = '8'
    sc.cycles.samples = 6 if test else 72
    sc.cycles.use_denoising = True
    sc.cycles.use_animated_seed = False
    sc.cycles.seed = 11
    set_device(sc, device)
    layer = sc.view_layers[0]
    excluded = [q for q in book.layers(layer.layer_collection) if book.relief(q)]
    assert len(excluded) >= 4 and all(q.exclude for q in excluded)
    wing = [q for q in book.layers(layer.layer_collection) if book.wing(q)]
    assert len(wing) == 2 and not any(q.exclude for q in wing)
    shots = {}
    for j in range(3):
        for q in excluded:
            q.exclude = bool(j)
        for q in wing:
            q.exclude = j == 2
        layer.update()
        assert sum(map(book.upright, layer.objects)) == (0 if j else 2)
        assert sum(x.get('Part') == 'Slick' for x in layer.objects) == (2 if j else 4)
        for name in ('Front endplate', 'Outboard tunnel'):
            assert sum(x.get('Part') == name for x in layer.objects) == (0 if j == 2 else 2)
        assert any(x.get('Part') == 'Halo' for x in layer.objects)
        assert sum(x.get('Part') == 'Survival cell and nose' for x in layer.objects) == 1
        rig = lamp_state(sc)
        assert rig['lights'] and (j == 0 or rig == shots['0']['rig'])
        stamp = dict(sources=source, rig=rig, i=j, hidden=sorted(q.name for q in excluded+wing if q.exclude))
        dest = PROOF/('Depth-'+str(j)+'.png')
        receipt = dest.with_suffix('.json')
        assert not dest.is_symlink() and not receipt.is_symlink()
        old = None
        if dest.is_file():
            old = read(receipt)
            assert old['sha256'] == digest(dest)
        if not old or old['signature'] != stamp:
            sc.render.filepath = str(dest)
            result = bpy.ops.render.render(scene=sc.name, write_still=True)
            assert 'FINISHED' in result and dest.stat().st_size > 5000
            receipt.write_text(json.dumps(dict(sha256=digest(dest), signature=stamp)), encoding='utf8')
        shots[str(j)] = dict(file=dest.name, sha256=digest(dest), rig=rig, hidden=stamp['hidden'])
        print('Side view', source['code'], mode, j, dest.stat().st_size, flush=True)
    return shots


def publish(code, mode, device):
    rec = book.member(code)
    assert digest(root/rec['file']) == rec['sha256']
    if mode == 'measure':
        return cut(mount(code, rec), code)
    authors = {p.name: digest(p) for p in (
        Path(__file__), HERE/'forebody_lineup.py', HERE/'forebody_depth.py', CHART)}
    native = read(root/'Native.json')['bindings']['Atelier.mesh']
    source = dict(code=code, surface=rec['sha256'], authors=authors, mobile=native,
                  step=read(root/'Checks'/(code+'-Complete.json'))['sha256'], mode=mode, device=device)
    label = 'DepthTest' if mode == 'test' else code+'-Depth'
    ledger = work/'checks'/(label+'.json')
    if ledger.is_file():
        prev = read(ledger)
        if source == prev['sources'] and prev['sha256'] == digest(work/'audit'/prev['file']):
            print('Current', label, flush=True)
            return
    sc = mount(code, rec)
    skin = cut(sc, code)
    shots = exposures(sc, source, mode, device)
    content = dict(sources=source, shots=shots, mesh=skin)
    env = os.environ.copy()
    # The older clay entry temporarily uses the volume-only base recipe.
    # The independent baseline knots must come from the installed parts.
    env.update(ATELIER_FOREBODY='equipped', ATELIER_SECTION_PASS='fitted',
               ATELIER_SERIES='track', ATELIER_RETURN='fitted', OPENBLAS_NUM_THREADS='1',
               PYTHONPATH=str(work.parent/'shared'/'validation'))
    # The linked studio sets its own cwd to Grid/Source, which contains a
    # historical geometry module. Resolve all CAD imports against this checkout.
    project = HERE.parents[1]
    assert (project/'tools'/'atelier').resolve() == HERE
    env['ATELIER_WORK_TREE'] = str(project)
    subprocess.run([env['ATELIER_FIT_PY'], '-B', str(CHART), str(root), str(work)],
                   input=json.dumps(content).encode('utf8'), check=True, env=env, cwd=project)
    assert read(ledger)['sources'] == source


if __name__ == '__main__':
    action, engine = args[2:4]
    assert __debug__ and action in ('measure', 'test', 'print') and engine in ('CPU', 'OPTIX')
    selection = args[4:] or book.CARS
    assert action != 'test' or len(selection) == 1
    for car in selection:
        assert car in book.CARS
        publish(car, action, engine)
