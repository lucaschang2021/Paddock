"""Mill, reimport, and qualify a replacement for one removable Halo cover.

Only the new cover is exported. The original post, beam, side vanes,
lower housing and the previously accepted STEP subassembly remain intact.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

import numpy as np

from step import build, check
from forebody_arch import CARS, trim
from forebody_brow import BOW, LIP, POST, VANE, apply_to
from forebody_brow_fit import (TOOL as PARENT, inputs, verify as verify_parent,
                               spacing, mounted, fingerprint)
from forebody_under_fit import CASE, verify as verify_housing
from forebody_rear_package import export, reimport
from forebody_fairing import GUIDE, rolled, survey
from forebody_joint_mesh import tessellate

TOOL = dict(study='Forward Halo fairing', modules={0: 'Blended entry'})
WRITERS = ('forebody_fairing.py', 'forebody_fairing_fit.py', 'forebody_fairing_side.json',
           'forebody_joint_mesh.py')


def digest(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def writers():
    return {k: digest(Path(__file__).with_name(k)) for k in WRITERS}


def parents(root, code, solids=None):
    index = {}
    for name, spec, validate in (('Brow', PARENT, verify_parent), ('Under', CASE, verify_housing)):
        receipt = root/'Checks'/(code+'-'+name+'.json')
        data = read(receipt)
        validate(data, code, root)
        index['Checks/'+receipt.name] = digest(receipt)
        index[data['file']] = data['sha256']
        if solids is not None:
            actual = reimport(root/data['file'], CARS[code], data['items'], **spec)
            for row in data['items']:
                label = row['part'] if name == 'Brow' else 'Housing'
                # The former cover is being replaced, not installed twice.
                if label != LIP:
                    solids[label] = actual[row['local']]
    return index


def surface(root, code):
    car, original = mounted(code)
    fitted = apply_to(code, original)
    post, hood = [next(p for p in fitted if p.name == tag) for tag in (POST, LIP)]
    former = read(root/'Checks'/(code+'-Brow.json'))['items']
    for item, p in zip(former, (post, hood), strict=True):
        assert item['part'] == p.name and item['net'] == fingerprint(p.data[0])
        assert fitted[item['local']] is p
    candidate = rolled(code, post, hood)
    profile = survey(post.data[0], hood.data[0], candidate.data[0], GUIDE[code])
    return car, fitted, post, candidate, former[1], profile


def component(root, code):
    # Keep the monocoque and hardware completely outside the operation.
    car, parts, post, hood, previous, profile = surface(root, code)
    stock = {}
    inputs(root, code, stock)
    beam, = [s for i,s in stock.items() if i < len(parts) and parts[i].name == BOW]
    vanes = [s for i,s in stock.items() if i < len(parts) and parts[i].name == VANE]
    coupon = build(hood, 0.)
    check(coupon)
    stem = build(post, 0.)
    check(stem)
    # Trim using the uncut post as a cutter, then check against the
    # *installed* post from the old assembly, including both directions.
    cap = trim(coupon, [beam, stem])
    check(cap)
    assembly = {}
    sources = parents(root, code, assembly)
    assembly[BOW] = beam
    return car, parts, hood, previous, profile, cap, assembly, vanes, sources


def verify(row, code, root, *, staged=None):
    assert row['code'] == code and row['sources'] == parents(root, code)
    assert row['file'] == code+'-Fairing.step'
    assert row['sha256'] == digest(root/row['file'] if staged is None else staged)
    assert row['authors'] == writers() and row['params'] == list(GUIDE[code])
    item, = row['items']
    original = read(root/'Checks'/(code+'-Brow.json'))['items'][1]
    for k in ('id', 'local', 'part', 'title', 'group', 'material', 'replace'):
        assert item[k] == original[k]
    assert item['part'] == LIP and item['replace'] and item['group'] == 6
    assert item['net'] != item['parent'] == original['net']
    # The windward face now includes a transverse return. Check its
    # displacement and Jacobian as well as the enclosed volume.
    assert abs(item['volume']/original['volume']-1.) < .022
    skin = row['profile']['skin']
    assert skin['count'] == 129*192 and skin['maxMM'] < 3.5 and skin['minCos'] > .68
    assert .40 < skin['areaRange'][0] < skin['areaRange'][1] < 1.9
    side = row['profile']['side']
    values = [np.asarray(side[key]) for key in ('before', 'after')]
    assert all(v.shape == (50, 4) and np.isfinite(v).all() for v in values)
    assert np.allclose(values[0][:, 0], values[1][:, 0], rtol=0., atol=1.e-8)
    assert np.allclose(np.diff(values[0][:, 0]), 1., rtol=0., atol=1.e-8)
    assert np.allclose([v[:, 3].mean() for v in values], side['meanDegrees'])
    assert side['meanDegrees'][1] < .68*side['meanDegrees'][0]
    assert item['reopenVolumeDelta'] < .0000021*item['volume']
    assert set(row['seats']) == {BOW, POST, 'Housing'}
    for name, q in row['seats'].items():
        assert len(q['overlap']) == 2 and max(map(abs, q['overlap'])) < .001
        assert q['gap'] > .4 if name == 'Housing' else q['gap'] < .005
    assert len(row['vanes']) in (0, 2) and all(d > 2. for d in row['vanes'])
    a = np.asarray(row['profile']['before'])
    b = np.asarray(row['profile']['after'])
    assert a.shape == b.shape == (49, 4) and (b[:, 3] < a[:, 3]).all()
    assert np.allclose(a[:, 0], b[:, 0]) and np.allclose(a[:, 0], np.arange(-6, 6.1, .25))
    assert b[24, 3] < 4.8 and abs(b[24, 1]-a[24, 1]) < 18.
    pic = row['mesh']
    assert pic['error'] < .0015 and not pic['fallbackCount'] and not pic['section']
    assert abs(pic['exact']/item['volume']-1.) < .0000021
    assert pic['triangles'] == pic['vertices']*2-4


def seats(shape, assembly):
    """Test both orders with a fresh, independent copy of each argument.

    Trimming and meshing can leave edge tolerances on an OCC shape. A
    common must never alter the geometry used to check a later pair.
    """
    from forebody_arch import mass, shapes
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.collections import List_TopoDS_Shape
    from OCP.TopAbs import TopAbs_SOLID

    def arg(obj):
        group = List_TopoDS_Shape()
        group.Append(BRepBuilderAPI_Copy(obj).Shape())
        return group

    def common(first, second):
        tool = BRepAlgoAPI_Common()
        tool.SetNonDestructive(True)
        tool.SetArguments(arg(first))
        tool.SetTools(arg(second))
        tool.Build()
        assert tool.IsDone()
        return sum(mass(s) for s in shapes(tool.Shape(), TopAbs_SOLID))

    assert set(assembly) == {BOW, POST, 'Housing'}
    contacts = {}
    for name, other in assembly.items():
        distance = BRepExtrema_DistShapeShape(shape, other)
        assert distance.IsDone()
        overlap = [common(shape, other), common(other, shape)]
        assert max(map(abs, overlap)) < .001, (name, overlap, distance.Value())
        contacts[name] = dict(overlap=overlap, gap=distance.Value())
    return contacts


def candidate(root, staged, code):
    car, parts, hood, original, profile, skin, assembly, vanes, sources = component(root, code)
    i = original['local']
    packet = dict(work={i: skin}, parts={i: hood}, modes={i: (0, 0)}, original=len(parts))
    rows = export(staged, car, packet, **TOOL)
    rows[0].update(parent=original['net'], net=fingerprint(hood.data[0]))
    shape = reimport(staged, car, rows, **TOOL)[i]
    check(shape)
    # Triangulate the reopened solid, as in the Blender loader. The in-
    # memory cutter's tessellation is not the delivery mesh.
    report, _ = tessellate(shape, LIP)
    assert report['error'] < .0015 and report['fallbackCount'] == 0, (code, report)
    contacts = seats(shape, assembly)
    spans = [spacing(shape, tool) for tool in vanes]
    return dict(code=code, sources=sources, params=list(GUIDE[code]), profile=profile,
                file=code+'-Fairing.step', sha256=digest(staged), authors=writers(),
                items=rows, mesh=report, seats=contacts, vanes=spans)


def issue(root, exchange, code, trial):
    print('Trying', code, flush=True)
    filename = code+'-Fairing'
    asset = root/(filename+'.step')
    record = root/'Checks'/(filename+'.json')
    if asset.exists() or record.exists():
        result = read(record)
        verify(result, code, root)
        print('Current', code, flush=True)
        return
    staged = exchange/'Cover.pending.step'
    mark = record.with_suffix('.pending')
    assert all(p.resolve() == p and not p.exists() and not p.is_symlink()
               for p in (asset, record, staged, mark))
    with staged.open('xb'):
        pass
    try:
        result = candidate(root, staged, code)
        # Verify against the exact file that would go into the assembly.
        # Never overwrite a user's existing part. Roll back an unaccepted
        # candidate, keeping only the compact metrology in the run log.
        assert not asset.exists() and not record.exists()
        staged.rename(asset)
        try:
            verify(result, code, root)
            if not trial:
                with mark.open('x', encoding='utf8') as fp:
                    json.dump(result, fp, indent=1, allow_nan=False)
                assert read(mark) == result
                mark.rename(record)
        finally:
            if not record.exists():
                assert digest(asset) == result['sha256'] and not staged.exists()
                asset.rename(staged)
        q = result['profile']
        print('Test' if trial else 'Step', code, 'angle', np.round(q['centreDegrees'], 2),
              'mean', np.round(q['meanDegrees'], 2), 'cover', round(result['seats']['Housing']['gap'], 4),
              'mesh', result['mesh']['triangles'], round(result['mesh']['error'], 6), flush=True)
    finally:
        for p in (staged, mark):
            if p.is_file() and not p.is_symlink() and p == p.resolve():
                p.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('codes', nargs='*')
    parser.add_argument('--trial', action='store_true')
    args = parser.parse_args()
    root = args.folder.resolve()
    exchange = Path(os.environ['ATELIER_WORK_ROOT'])/'shared'/'exchange'
    assert __debug__ and root.name == 'Forebody' and exchange == exchange.resolve() and exchange.is_dir()
    from forebody_photograph import setup
    setup(root)
    failed = []
    for code in args.codes or GUIDE:
        assert code in GUIDE
        try:
            issue(root, exchange, code, args.trial)
        except Exception:
            import traceback
            traceback.print_exc()
            failed.append(code)
    if failed:
        raise RuntimeError(f'Check contact or tessellation for {failed}')


if __name__ == '__main__':
    main()
