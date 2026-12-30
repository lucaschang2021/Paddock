"""Seat sparse wall and nose changes in the linked assembly and white model."""
from pathlib import Path
import numpy as np
import bpy
import forebody_front_field as field
import forebody_wall_labels as labels
import forebody_flick_bind as fin

TAG = 'Outboard shoulder'
SOURCE = Path(__file__).resolve().parent


def authors():
    return {name: field.digest(SOURCE/name) for name in (
        'forebody_wall.py', 'forebody_wall_profiles.json', 'forebody_wall_fit.py',
        'forebody_wall_bind.py', 'forebody_wall_packet.py', 'forebody_wall_pass.py',
        'forebody_wall_coat.py', 'forebody_wall_print.py', 'forebody_wall_labels.py',
        'forebody_flick.py', 'forebody_flick_fit.py', 'forebody_flick_witness.py',
        'forebody_flick_packet.py', 'forebody_flick_bind.py')}


def installed(root, code, data, base):
    rules = fields(root/(code+'-WallPatch.npz'), data['patch'])
    if code == 'MAC-26':
        rules['1-paint']['cadillac'] = True
    jobs = list(base)
    if code in fin.STATIONS:
        wing = data['winglets']
        jobs.extend(fin.prepared(root, code, wing))
        extra = fields(root/(code+'-FlickPatch.npz'), wing['patch'])
        fin.merge(rules, extra)
    return rules, jobs


def packet(root, work, code, study):
    data = field.read(work/'checks'/(code+'-WallPacket.json'))
    assert data['code'] == code and data['test'] == study
    assert data['reader'] == field.digest(SOURCE/'forebody_wall_packet.py')
    log = work/'checks'/(code+'-WallStudy.json') if study else root/'Checks'/(code+'-Wall.json')
    assert data['checks'] == field.digest(log)
    note = field.read(log)
    assert note['step']['sha256'] == data['source']
    assert note['plan'] == field.read(SOURCE/'forebody_wall_profiles.json')['cars'][code]
    if not study:
        assert data['source'] == field.digest(root/(code+'-Wall.step'))
    path = (work/'profile' if study else root)/(code+'-WallPatch.npz')
    blank = work/'profile'/(code+'-WallClay.npz')
    assert field.digest(blank) == data['white']
    if study:
        return data, fields(path, data['patch']), [blank], note['step']['items']
    packets = [blank]
    if code in fin.STATIONS:
        wing = field.read(work/'checks'/(code+'-FlickPacket.json'))
        data['winglets'] = wing
        other = work/'profile'/(code+'-FlickClay.npz')
        assert field.digest(other) == wing['white']
        packets.append(other)
    rules, jobs = installed(root, code, data, note['step']['items'])
    return data, rules, packets, jobs


def fields(path, signature):
    assert not path.is_symlink() and field.digest(path) == signature
    by_name = {}
    with np.load(path, allow_pickle=False) as z:
        for k in z.files:
            name, col = k.split('_')
            rec = by_name.setdefault(name, dict(digest=signature, key=name, name=name))
            rec[col] = z[k].tolist() if col == 'dims' else z[k]
    assert by_name and all(name.startswith(('0-', '1-')) for name in by_name)
    return by_name


def endpoint(scene, rule, after):
    # Prior work on the shoulders and on the inner driver-side surface
    # can shorten the end of a mesh. The original, signed vertex indices
    # are still valid over the target island. Never match by proximity.
    name = 'Front wing' if rule['name'].startswith('1-') else 'Chassis'
    target = rule['new' if after else 'old']
    idx = rule['ids']
    matches = []
    for obj in scene.objects:
        if obj.type != 'MESH' or obj.hide_render or not obj.name.startswith(name):
            continue
        base = obj.data
        if len(base.vertices) <= max(idx):
            continue
        if np.amax(abs(field.coordinates(base)[idx]-target)) < .00000042:
            matches.append(obj)
    if len(matches) != 1:
        summary = [(o.name, len(o.data.vertices)) for o in scene.objects
                   if o.type == 'MESH' and o.name.startswith(name)][:12]
        raise ValueError((scene.name, name, rule['dims'], rule['name'], summary))
    return matches[0]


def install(scene, rules, replace, reuse=None):
    cache = {} if reuse is None else reuse
    swaps = {}
    for name, rule in rules.items():
        old = endpoint(scene, rule, False)
        obj = old.copy()
        key = (old.data, name)
        if key not in cache:
            cache[key] = field.shape(old.data, rule)
            if name == '1-paint':
                labels.mark(cache[key], rule, True)
        field.attach(obj, cache[key])
        obj[TAG] = name
        assert old.active_material == obj.active_material
        assert obj.parent == old.parent and old not in swaps
        swaps[old] = obj
    replace(scene.collection, swaps, 'Outboard shoulders')
    bpy.context.view_layer.update()
    assert not set(scene.objects).intersection(swaps)
    return check(scene, rules)


def check(scene, rules):
    summary = {}
    for name, rule in rules.items():
        obj = endpoint(scene, rule, True)
        assert not obj.library and obj[TAG] == name
        r = field.check(obj, rule)
        summary[name] = dict(n=r['vertices'], faces=r['triangles'], uv=r['uv'],
                             wiring=r['wiring'], fingerprint=field.hasharr(field.coordinates(obj.data)))
        if name == '1-paint':
            summary[name]['coated'] = labels.mark(obj.data, rule, False)
    return summary


def patch_caps(z, job):
    """Retriangulate an end-cap ear only if conversion to Blender precision
    would invert it. Preserve the boundary, every vertex and normal, the
    material, the signed volume and the count of closed faces.
    """
    if job['part'] != 'Front endplate':
        return z
    stem = str(job['local'])+'_now_'
    points, ids, normals, sizes, paint = (z[stem+k] for k in 'PFNSM')
    x = points.astype('f').astype('d')
    starts = np.cumsum(sizes)-sizes
    mask = sizes == 3
    triangles = starts[mask, None]+np.arange(3)
    dye = paint[mask]

    def signed(ix):
        a, b, c = x[ids[ix]].transpose(1, 0, 2)
        return np.sum(np.cross(b-a, c-a)*normals[ix].mean(axis=1), axis=1)

    repair = np.flatnonzero(signed(triangles) <= 1.e-14)
    if not len(repair):
        return z
    assert len(repair) < 8
    for face in repair:
        source = triangles[face]
        adjacent = np.isin(ids[triangles], ids[source]).sum(axis=1) == 2
        choices = []
        for other in np.flatnonzero(adjacent & (dye == dye[face])):
            edge = triangles[other]
            q = np.r_[source, edge]
            if np.max(abs(normals[q]-normals[q[0]])) > 1.e-6:
                continue
            xyz = x[ids[q]]
            if np.max(abs((xyz-xyz[0]) @ normals[q[0]])) > 1.e-10:
                continue
            # The two original triangles are (a,b,c), (b,a,d).
            first, = np.flatnonzero(~np.isin(ids[source], ids[edge]))
            second, = np.flatnonzero(~np.isin(ids[edge], ids[source]))
            c, a, b = np.roll(source, -int(first))
            d, b1, a1 = np.roll(edge, -int(second))
            assert ids[a1] == ids[a] and ids[b1] == ids[b]
            fresh = np.array([[c, a, d], [d, b, c]])
            margin = min(signed(fresh))
            if margin > 1.e-14:
                choices.append((margin, other, fresh))
        assert choices, (job['id'], face)
        _, other, fresh = max(choices, key=lambda item: item[0])
        target = triangles[[face, other]]
        ids[target], normals[target] = ids[fresh], normals[fresh]
    assert min(signed(triangles)) > 1.e-14
    print('Re-seated planar diagonals', job['id'], len(repair), flush=True)
    data = {key: z[key] for key in z.files if key.startswith(str(job['local'])+'_')}
    data[stem+'F'] = ids
    data[stem+'N'] = normals
    return data


def clay(scene, jobs, blank, env, install_now=False):
    swaps = {}
    if install_now:
        for asset in blank:
            with np.load(asset, allow_pickle=False) as z:
                for job in jobs:
                    if str(job['local'])+'_now_P' not in z:
                        continue
                    old = env.clay.component(scene, job)
                    assert old not in swaps
                    new = env.edition.rebuild(old, job, patch_caps(z, job))
                    new[TAG] = job['net']
                    swaps[old] = new
        assert len(swaps) == len(jobs)
        env.replace(scene.collection, swaps, 'Outboard shoulders')
        bpy.context.view_layer.update()
        assert not set(swaps).intersection(scene.objects)
    rows = {}
    for job in jobs:
        obj = env.clay.component(scene, job)
        mesh = obj.data
        assert not obj.library and not mesh.library
        assert job['net'] == obj[TAG] == obj['Net digest']
        assert field.hasharr(field.coordinates(mesh)) == obj['Measurement']
        assert field.hasharr(field.indices(mesh)) == obj['Loops']
        env.edition.normals(mesh)
        rows[str(job['id'])] = dict(points=obj['Measurement'], wiring=obj['Loops'],
                                    faces=len(mesh.polygons), net=job['net'])
    return rows
