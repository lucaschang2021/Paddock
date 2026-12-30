"""One registered surface for the paint, white and lighting scenes.

The three original UV islands per blade are parameterised independently.
The circumferential seam has two UVs but only one geometric vertex. The
shortened RB22 top carbon panel and milled webs inherit their CAD binding.
"""
from pathlib import Path
from hashlib import sha256
import io
import json
import sys
import numpy as np

from forebody_board_fit import setup, inputs, tools, verify, read, digest, options
from forebody_front_package import fingerprint


def address(car, wanted):
    import glb
    from assembly import shared, specific
    from geometry import sample
    from forebody_panels import category
    stream = iter(glb.panels(car))
    spans = []
    book = {}
    vertices = faces = 0
    for i, p in enumerate(shared()+specific(car)):
        n = 1
        if p.material in glb.PAINTED or p.name == 'Slick' or any(m in glb.PAINTED for _, m in p.lining):
            n += len(p.lining) + 2*int(bool(sample(p)[2]))
        packets = [next(stream) for _ in range(n)]
        start = faces
        for panel in packets:
            if panel.group == 7 and category(panel) == 'paint':
                vertices += len(panel.v)
                faces += len(panel.f)
        if i not in wanted:
            continue
        assert n == 3 and p.material == 19 and p.group == 7 and not p.lining
        points = [q.v[q.f][:, :, [0, 2, 1]] for q in packets]
        xyz = np.ascontiguousarray(np.vstack(points))
        xyz[:, :, 1] *= -1.
        assert faces-start == len(xyz)
        spans.append(dict(id=i, start=start, end=faces, installed=[start, faces],
                          bounds=np.round([xyz.min((0, 1))*1000, xyz.max((0, 1))*1000], 4).tolist(),
                          surface=sha256(xyz).hexdigest()))
        book[i] = packets
    assert set(book) == set(wanted) and next(stream, None) is None
    return [dict(group=7, type='paint', verts=vertices, faces=faces, spans=spans)], book


def chart(piece, cut, panels, row, samples=60, turns=8):
    from geometry import periodic, cap, unit
    from sculpt import strip
    from scipy.interpolate import RegularGridInterpolator
    net, steps, around = piece.data
    assert cut.hi == len(net)-3 and cut.lo == 0 and cut.hi <= 4
    u = np.linspace(0., cut.hi, int(cut.hi*samples)+1)
    d, dd = periodic(net.shape[1], turns)
    ring, tangent = cut.final(u), cut.final(u, 1)
    pt = d @ ring
    normal = unit(np.cross(dd @ ring, d @ tangent))
    l, m = pt.shape[:2]
    body, nose, tail = panels
    height, width = int(cut.hi*steps)+1, around*net.shape[1]+1
    assert len(body.v) == height*width and not np.any(np.ptp(pt[:, :, 0], axis=1) > 1.e-7)
    # UV parameters are in *the old GLB's* charts. Packing and flipping
    # are recovered from each registered island in the Blender library.
    grid = RegularGridInterpolator((np.linspace(0., cut.hi, height), np.linspace(0., 1., width)),
                                   body.uv.reshape(height, width, 2))
    v, n, f = strip(pt, normal)
    old_uv = np.vstack([p.uv[p.f] for p in panels])
    new_uv = []
    wraps = np.divmod(f, m)
    a, b = wraps
    b[(np.ptp(b, axis=1) > 1)[:, None] & (b == 0)] = m
    new_uv.append(grid(np.stack([u[a], b/m], axis=2)))
    faces, normals = [f], [n[f]]
    for j, factor, panel in ((0, -1, nose), (-1, 1, tail)):
        rim = pt[j]
        part, outside = cap(rim)
        if j == 0:
            part = part[:, ::-1]
        faces.append(part+(0 if j == 0 else (l-1)*m))
        normals.append(np.broadcast_to(outside*factor, (*part.shape, 3)))
        source = d @ cut.raw(float(u[j]))
        w = np.c_[panel.v[:, 1:3].astype(float)*1000., np.ones(len(panel.v))]
        uv = np.linalg.lstsq(w, panel.uv, rcond=None)[0]
        assert abs(w@uv-panel.uv).max() < 1.e-5
        new_uv.append((np.c_[source[:, 1:3], np.ones(m)] @ uv)[part])
    new_parts = faces
    faces = np.vstack(faces).astype('i')
    normals, new_uv = np.vstack(normals), np.vstack(new_uv)
    def turn(x):
        return x[..., [0, 2, 1]] * [1., -1., 1.]
    vertices = turn(v)
    normals = turn(normals)
    a, b, c = (vertices[faces]-vertices[0]).transpose(1, 0, 2)
    volume = float(np.einsum('ij,ij->', a, np.cross(b, c))/6.)
    if volume < 0.:
        faces = faces[:, ::-1].copy()
        normals = -normals[:, ::-1, :]
        new_uv = new_uv[:, ::-1, :]
        volume = -volume
    a, b, c = vertices[faces].transpose(1, 0, 2)
    dot = np.sum(np.cross(b-a, c-a)*normals.mean(1), axis=1)
    assert dot.min() > 1.e-9, (row['title'], dot.min())
    error = abs(volume/row['volume']-1.)
    if error > .0018 and turns < 16:
        return chart(piece, cut, panels, row, samples*2, turns*2)
    assert error < .002, (row['title'], error)
    origin = vertices.mean(0)
    assert np.all(np.isfinite(new_uv)) and np.allclose(np.linalg.norm(normals, axis=-1), 1.)
    display = dict(exact=row['volume'], mesh=volume, error=error, triangles=len(faces),
                   vertices=len(vertices), fallbackCount=0, origin=origin.tolist(),
                   bounds=[vertices.min(0).tolist(), vertices.max(0).tolist()],
                   oldIslands=[len(q.f) for q in panels], newIslands=[len(q) for q in new_parts],
                   grid=[l, m])
    return display, ((vertices-origin).astype('f'), faces,
                     np.rint(normals*32767.).astype('int16'), old_uv, new_uv)


def packet(root, code):
    from forebody_rear_package import reimport
    from forebody_joint_mesh import tessellate
    data = read(root/'Checks'/(code+'-Board.json'))
    verify(root, data)
    car, _, original, _ = inputs(root, code)
    parts, jobs = tools(car, original)
    assert data['items']
    stock = reimport(root/data['file'], car, data['items'], **options(code))
    special = {556, 561, 567, 572} if code == 'RB22' else set()
    wanted = {r['id'] for r in data['items'] if r['local'] not in special}
    panels, register = address(car, wanted)
    display, product = [], {}
    for row in data['items']:
        i, j = row['id'], row['local']
        if j in special:
            note, out = tessellate(stock[j], row['part'])
            assert abs(note['exact']/row['volume']-1.) < .00001
            arrays = out[:3]
        else:
            cut = jobs[j]
            assert row['net'] == fingerprint(cut.final.c)
            note, arrays = chart(parts[j], cut, register[i], row)
        assert note['fallbackCount'] == 0
        note.update(id=i, local=j, part=row['part'], rail=j in special)
        display.append(note)
        for k, a in zip('vfnab'[:len(arrays)], arrays, strict=True):
            product[str(i)+k] = np.ascontiguousarray(a)
    reg = dict(code=code, source=data['sha256'], script=digest(Path(__file__)),
               jobs=display, panels=panels, shift=-car.front*.001)
    product['manifest'] = np.frombuffer(json.dumps(reg, allow_nan=False).encode(), dtype='u1')
    return reg, product


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    sys.path.insert(0, sys.argv[3])
    setup(folder)
    doc, arrays = packet(folder, sys.argv[2])
    binary = io.BytesIO()
    np.savez(binary, **arrays)
    sys.stdout.buffer.write(binary.getvalue())
