"""Apply the floor-board end maps without moving any decal index or fastener."""
from dataclasses import replace
from functools import lru_cache
import numpy as np
from forebody_board import raw_tools
from forebody_wake import revised, LOCAL
from sculpt import part_mesh


def mapped(piece, tool):
    vertices, faces = part_mesh(piece)
    moved = tool.shift(vertices)
    assert np.array_equal(vertices[:, 6:], moved[:, 6:])
    assert np.array_equal(vertices[:, 1], moved[:, 1])
    if tool.label == ('MAC-26', 0):
        # The last phone quad used to span 142 mm across the aft catch.
        # Resample its forward ring on the actual spline, behind the catch,
        # retaining the same buffer size, seam order and analytical normals.
        from geometry import periodic, unit
        net, steps, count = piece.data
        b, db = periodic(len(net[0]), count, piece.section_samples)
        assert len(net) == 4 and steps == 5
        zone = slice(4*len(b), 5*len(b))
        assert np.allclose(vertices[zone, :3], b@tool.raw(.8))
        point, diff = tool.final(.84), tool.final(.84, 1)
        moved[zone, :3] = b@point
        # The reflected stock has opposite parameter-space handedness.
        # Match the winding chosen by part_mesh for the original skin.
        frame = unit(np.cross(db@tool.raw(.8), b@tool.raw(.8, 1)))
        dots = (frame*vertices[zone, 3:6]).sum(1)
        assert np.min(abs(dots)) > .9999 and np.all(np.sign(dots) == np.sign(dots[0]))
        moved[zone, 3:6] = np.sign(dots[0])*unit(np.cross(db@point, b@diff))
    assert np.any(vertices[:, :3] != moved[:, :3])
    return replace(piece, kind='installed', data=(moved, faces))


def rebase(car, original, before, after, corrections, arm=6):
    # The lower blade now sits fractionally farther outboard. Remill the
    # recess on each rear web against this end. The lock stays untouched.
    from forebody_wake_live import Setup, RELIEF, packed_part
    for i in LOCAL:
        j = i+5
        cutter = Setup(car, original, i)
        gap, tolerance = RELIEF[j]
        @lru_cache(None)
        def stock(k):
            return part_mesh(after[k] if k == i-2 else before[k])
        cutter.stockmesh = stock
        mould = cutter.upper
        def upper(rate, i=i):
            v, f = mould(rate)
            return corrections[i].shift(v), f
        cutter.upper = upper
        support = cutter.stem(1, gap, 11, 20, rate=arm)
        after[j] = packed_part(original[j], support, tolerance)


def apply(car, original, before):
    if car.id == 'mercedes':
        return before
    parts = revised(car, original)
    corrections = raw_tools(car, parts)
    changed = before.copy()
    for i, tool in corrections.items():
        changed[i] = mapped(before[i], tool)
    if car.id == 'redbull':
        rebase(car, original, before, changed, corrections)
    return changed


def seats(root,items,changes):
    from forebody_live_seats import alternate
    from itertools import combinations
    from hashlib import sha256
    import json
    manifest=(root/'Checks/RB22-Wake.json').read_bytes()
    proof=json.loads(manifest)
    assert sha256((root/proof['file']).read_bytes()).hexdigest()==proof['sha256']
    target={q['local']:q['volume']for q in proof['items']}
    assert len(target)==18 and proof['contacts']['maxOverlap']<.001
    revised = {q['local']:q['volume'] for q in changes['items']}
    assert set(revised) == {554,556,561,565,567,572}
    target.update(revised)
    table=[]
    for mode in (0,1):
        maximum={}
        count=0
        overlap=0.
        for i in LOCAL:
            ids=[426,464 if i==556 else 509,i-2,i-1,*range(i,i+9)]
            test={j:alternate(part_mesh(items[j]),mode)for j in ids}
            for j,obj in test.items():
                if j<i:continue
                assert items[j].kind=='installed'and len(obj.decompose())==1
                delta=abs(float(obj.volume()/target[j])-1.)
                assert delta<(.005 if j==i else .025),(mode,j,delta)
                maximum[j]=delta
            for a,b in combinations(test,2):
                if b<i:continue
                v=float((test[a]^test[b]).volume())
                assert v<.00001,('Wake interference',mode,a,b,v)
                overlap=max(v,overlap)
                count+=1
        table.append(dict(mode=mode,relative=maximum,tests=count,overlap=overlap))
    return sha256(manifest).hexdigest(),table

def fit_coordinates(front, vertices, faces):
    """Check both affine branches at every edge through their common ridge."""
    from forebody_board import clearance
    edge = vertices[faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)]
    offset = edge[:, :, 0]-front-750.
    mask = offset[:, 0]*offset[:, 1] < 0.
    samples = vertices
    if mask.any():
        a, b = edge[mask].transpose(1, 0, 2)
        c, d = offset[mask].T
        crossing = a+(b-a)*(c/(c-d))[:, None]
        samples = np.vstack([samples, crossing])
    return float(clearance(front, samples).min())


def verify(root, car, items):
    from forebody_board_fit import verify as registered, digest, read
    from forebody_live_seats import alternate
    from forebody_board import rows
    code = car.code.replace(' ', '-')
    path = root/'Checks'/(code+'-Board.json')
    proof = read(path)
    registered(root, proof)
    assert set(rows(items)) == set(map(int, proof['controls']))
    result = []
    for i in rows(items):
        raw, tri = part_mesh(items[i])
        v = raw[:, :3]
        after = np.rint(v.astype('f')*8.).astype(float)/8.
        spans = [fit_coordinates(car.front, k, tri) for k in (v, after)]
        assert min(spans) > 0., (code, i, spans)
        check = dict(local=i, free=spans)
        if code == 'MAC-26':
            assert items[i+7].name == 'Vane lock'
            gaps = []
            for mode in (0, 1):
                blade = alternate((raw, tri), mode)
                lock = alternate(part_mesh(items[i+7]), mode)
                gaps.append(float(blade.min_gap(lock, 2.)))
            assert min(gaps) > .12, (i, gaps)
            check['lock'] = gaps
        result.append(check)
    return digest(path), proof, result
