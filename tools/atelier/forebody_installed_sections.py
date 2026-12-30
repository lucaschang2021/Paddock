"""Survey the fitted nose and Halo independently of the legacy desk drawings.

Use the same STEP receipts and precedence as the complete installation. Reopen
the *trimmed* components rather than slicing design meshes. Only the side
preview of the Halo is tessellated. Section height is the top of the outside
skin minus its underside and does not represent laminate gauge.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from OCP.BRep import BRep_Tool
from OCP.Geom import Geom_BSplineSurface
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from step import check, shapes

from forebody_axle import raw
from forebody_fitted_sections import MARKERS, rings, xlines
from forebody_checks import number
from forebody_front_package import fingerprint
from forebody_joint_mesh import tessellate
from forebody_step_join import FRONT, CARS, read, digest, read_changes
from forebody_splines import ISLANDS, surface_grade, detail
from forebody_wall_fit import inputs, setup

NAME = 'InstalledSections.json'


def parts(root, code):
    from forebody_hardware import KIT
    from forebody_brow_fit import TOOL as column
    from forebody_fairing_fit import TOOL as fairing
    tag = 'Checks/'+code+'-Complete.json'
    complete = read(root/tag)
    assert complete['code'] == code
    assert complete['script'] == digest(Path(__file__).with_name('forebody_step_join.py'))
    sources = {tag: digest(root/tag)}
    nose = dict(study='Front details', modules={0: FRONT[0]})
    if code == 'A526':
        from forebody_datum_fit import TOOL as datum
        if 'studs' in complete['nose']:
            from forebody_stud_fit import KIT as drilled
            layers = [('Studs', drilled, ISLANDS[:1]), ('Datum', datum, ISLANDS[1:])]
        elif 'chinFit' in complete['nose']:
            from forebody_chin_fit import KIT as terminal
            layers = [('Chin', terminal, ISLANDS[:1]), ('Datum', datum, ISLANDS[1:])]
        else:
            layers = [('Datum', datum, ISLANDS)]
    else:
        layers = [('Cap', nose, ISLANDS[:1]), ('Mount', KIT, ISLANDS[1:2]),
                  ('Brow', column, ISLANDS[2:3]), ('Fairing', fairing, ISLANDS[3:])]
    solids = {}
    for name, tool, wanted in layers:
        sign = 'Checks/'+code+'-'+name+'.json'
        note = read(root/sign)
        assert note['code'] == code and digest(root/sign) == complete['source'][sign]
        model = note['step'] if name == 'Cap' else note
        path = root/model['file']
        assert path.name == code+'-'+name+'.step' and path.parent == root
        assert digest(path) == model['sha256'] == complete['source'][path.name]
        sources.update({path.name: model['sha256'], sign: complete['source'][sign]})
        modules = {item['sg']: tool['modules'][item['sg']] for item in model['items']}
        group = read_changes(path, CARS[code], model['items'], study=tool['study'], modules=modules)
        for item in model['items']:
            key = item['part']
            if key not in wanted:
                continue
            if key == ISLANDS[0]:
                poles = model['net'] if name == 'Studs' else item['net']
                assert poles == complete['nose']['net'] and item['id'] == complete['nose']['id']
            assert key not in solids
            solid = group[item['local']]
            check(solid)
            solids[key] = solid
    assert set(solids) == set(ISLANDS)
    return solids, sources, complete['nose']['net']


def arc_sections(solid, key, after):
    note, pack = tessellate(solid, key)
    xyz = pack[0].astype('d') + note['origin']
    # STEP (aft, left, up) to the graphics convention (aft, up, right).
    mesh = raw(xyz[:, [0, 2, 1]]*[1., 1., -1.], pack[1])
    polygons = mesh.project().simplify(.04).to_polygons()
    assert polygons
    after['arc'].extend([a.round(2) for a in polygons])
    hit = 0
    for plane in after['sections'].values():
        x = plane['x']
        if xyz[:, 0].min()-1. < x < xyz[:, 0].max()+1.:
            lines = xlines(solid, x)
            if lines:
                plane.setdefault('arch', []).extend(lines)
                hit += 1
    assert hit, key
    return hit


def measure(root, code, history):
    car, _, stock, _ = inputs(root, code)
    body = stock[0]
    if code == 'A526':
        from forebody_datum import nose
        body = nose(body)
    solids, files, net = parts(root, code)
    if 'A526-Chin.step' in files or 'A526-Studs.step' in files:
        from forebody_chin import profile as terminal_profile
        assert code == 'A526'
        body = terminal_profile(body)
    assert net == fingerprint(body.data[0])
    surfaces, grades = {}, {}
    for key, solid in solids.items():
        faces = [BRep_Tool.Surface_s(TopoDS.Face(face)) for face in shapes(solid, TopAbs_FACE)]
        skins = [s for s in faces if isinstance(s, Geom_BSplineSurface) and s.IsUPeriodic()]
        # Intersected pillars retain spline faces from the post, rail and
        # local shroud cutters. All contribute to the actual section.
        assert skins and (key != ISLANDS[0] or len(skins) == 1), (code, key, len(skins))
        grades[key] = [surface_grade(skin) for skin in skins]
        if key == ISLANDS[0]:
            surfaces[key] = skins[0]
    assert all(g['periodic'] and g['closure'] < 1.e-5 for group in grades.values() for g in group)
    origin = history[code]['profile']
    assert origin['axle'] == car.front
    after = rings(car, body, origin['new'])
    after['arc'] = []
    hits = {k: arc_sections(solids[k], k, after) for k in ISLANDS[1:]}
    profile = dict(old=origin['old'], new=after, axle=car.front)
    cuts = detail(surfaces, profile)
    assert list(cuts) == list(origin['old']['sections']) == MARKERS
    worst = max(s['worstMM'] for s in cuts.values())
    extreme = max(s['extremumMM'] for s in cuts.values())
    assert worst < .02 and extreme < .002, (code, worst, extreme)
    diff = {k: round(s['h']-origin['new']['sections'][k]['h'], 3) for k, s in after['sections'].items()}
    delta = max(diff, key=lambda k: abs(diff[k]))
    print(code, 'CAD', len(cuts), worst, extreme, 'Halo', list(hits.values()),
          'updated', sum(abs(h) > .01 for h in diff.values()), delta, diff[delta], flush=True)
    return dict(profile=profile, survey=dict(files=files, cuts=cuts, skins=grades, net=net, hits=hits))


def run(root, output, cars, verify=False):
    setup(root)
    history = read(root/'Checks'/'FittedSections.json')
    assert len(CARS) == 11 and set(history) == set(CARS)
    path = output/NAME
    if verify:
        survey = read(path)
        for code in cars or CARS:
            row = survey[code]
            assert row['profile']['old'] == history[code]['profile']['old']
            assert all(digest(root/k) == h for k, h in row['survey']['files'].items())
            assert row['survey']['net'] == read(root/'Checks'/(code+'-Complete.json'))['nose']['net']
            assert list(row['profile']['new']['sections']) == list(row['survey']['cuts']) == MARKERS
        print('Checked', len(cars or CARS), 'installed sketches')
        return
    rows = {code: measure(root, code, history) for code in cars or CARS}
    if cars:
        return
    staging = path.with_suffix('.pending')
    assert not path.is_symlink() and not staging.is_symlink() and output.resolve() == output
    s = json.dumps(rows, default=number, allow_nan=False, separators=(',', ':'))+'\n'
    staging.write_bytes(s.encode('utf8'))
    assert set(read(staging)) == set(CARS)
    staging.replace(path)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('subset', nargs='*')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    assert __debug__ and set(args.subset) <= set(CARS)
    run(args.root, args.output.resolve(strict=True), args.subset, args.check)
