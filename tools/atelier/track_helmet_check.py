"""Check removable cockpit kits against a directory of atelier GLBs.

Run with the bpy Python or background Blender. The optional JSON report
records minimum triangle-surface gaps in model millimetres. This measures mesh
clearance only. It does not assess safety or engineering tolerances.
"""
from argparse import ArgumentParser
from hashlib import sha256
from math import hypot
from pathlib import Path
import json
import sys

import bpy
import bmesh
from mathutils.bvhtree import BVHTree
import numpy as np

# Blender --python does not always add the script folder to sys.path.
if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from grid import GRID
from photography import vehicle
from track_helmet import fit


def _mesh(ob, check):
    mesh = ob.data
    if check:
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            if any(not e.is_manifold or not e.is_contiguous for e in bm.edges):
                raise ValueError('Open or inconsistently wound mesh ' + ob.name)
            if bm.calc_volume(signed=True) <= 0 or any(f.calc_area() < 1e-15 for f in bm.faces):
                raise ValueError('Inverted or degenerate mesh ' + ob.name)
        finally:
            bm.free()
    points = np.empty(len(mesh.vertices)*3, 'f')
    mesh.vertices.foreach_get('co', points)
    matrix = np.asarray(ob.matrix_world)
    points = (points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3])*1000
    mesh.calc_loop_triangles()
    faces = np.empty(len(mesh.loop_triangles)*3, 'i')
    mesh.loop_triangles.foreach_get('vertices', faces)
    return points, faces.reshape(-1, 3)


class _Surface:
    def __init__(self, objects, bounds=None):
        points, faces, labels = [], [], []
        for ob in objects:
            if ob.type != 'MESH':
                raise ValueError('Unexpected object ' + ob.name)
            p, f = _mesh(ob, bounds is None)
            if bounds is not None:
                # Discard only triangles entirely outside the padded box.
                lo, hi = bounds
                if (p.min(0) > hi).any() or (p.max(0) < lo).any():
                    continue
                t = p[f]
                f = f[((t.min(1) <= hi) & (t.max(1) >= lo)).all(1)]
                if not len(f):
                    continue
                ids, index = np.unique(f.ravel(), return_inverse=True)
                p, f = p[ids], index.reshape(-1, 3)
            points.append(p)
            faces.append(f+len(labels))
            labels.extend([ob.name]*len(p))
        self.p = np.concatenate(points)
        self.f = np.concatenate(faces)
        self.labels = labels
        self.bvh = BVHTree.FromPolygons(self.p.tolist(), self.f.tolist(), all_triangles=True)

    def face_name(self, index):
        return self.labels[self.f[index, 0]]


def _vertex_face(source, target):
    best = float('inf')
    for i, point in enumerate(source.p.tolist()):
        hit, _, j, gap = target.bvh.find_nearest(point, min(1e6, best+.001))
        if j is not None and gap < best:
            best = gap
            closest = [(source.labels[i], point), (target.face_name(j), hit[:])]
    return best, closest


def _edge_pairs(kit, car, bound):
    # End-to-face minima have already been tested. At an interior edge
    # minimum the joining segment is normal to both edges. The closest
    # vehicle face must therefore be within hypot(bound, half edge length)
    # of the kit edge midpoint, even on very long and narrow triangles.
    edges = np.concatenate([kit.f[:, [i, (i+1) % 3]] for i in range(3)])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    lines = kit.p[edges]
    mids = lines.mean(1)
    halves = np.linalg.norm(lines[:, 1]-lines[:, 0], axis=1)*.5
    candidates = []
    for i, centre in enumerate(mids.tolist()):
        nearby = car.bvh.find_nearest_range(centre, hypot(bound, halves[i])+.001)
        candidates.extend((i, item[2]) for item in nearby)
        if len(candidates) >= 4096:
            yield edges, candidates
            candidates = []
    if candidates:
        yield edges, candidates


def _minimum(kit, car):
    best, closest = _vertex_face(kit, car)
    reverse, pair = _vertex_face(car, kit)
    if reverse < best:
        best, closest = reverse, pair[::-1]
    method = 'vertex-face'

    def dot(u, v):
        return np.einsum('ij,ij->i', u, v)

    for edges, candidates in _edge_pairs(kit, car, best):
        i, j = np.asarray(candidates).T
        kit_lines = np.repeat(edges[i], 3, axis=0)
        vehicle_faces = car.f[j]
        car_lines = np.column_stack((vehicle_faces.ravel(), np.roll(vehicle_faces, -1, axis=1).ravel()))
        p, q = kit.p[kit_lines[:, 0]], car.p[car_lines[:, 0]]
        u, v = kit.p[kit_lines[:, 1]]-p, car.p[car_lines[:, 1]]-q
        w = p-q
        a, b, c, d, e = dot(u, u), dot(u, v), dot(v, v), dot(u, w), dot(v, w)
        det = a*c-b*b
        valid = det > 1e-14*a*c
        # For parallel edges the minimum also occurs at an endpoint.
        den = np.where(valid, det, 1.)
        s, t = (b*e-c*d)/den, (a*e-b*d)/den
        valid &= (s > 0) & (s < 1) & (t > 0) & (t < 1)
        if not valid.any():
            continue
        x, y = p+u*s[:, None], q+v*t[:, None]
        distances = np.where(valid, np.linalg.norm(x-y, axis=1), np.inf)
        k = distances.argmin()
        if distances[k] < best:
            best, method = float(distances[k]), 'edge-edge'
            closest = [(kit.labels[kit_lines[k, 0]], x[k]), (car.labels[car_lines[k, 0]], y[k])]
    return best, method, closest


def check(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 2
    scene.cycles.device = 'CPU'
    body = vehicle(path)
    bpy.context.view_layer.update()
    before = set(scene.objects)
    transforms = {ob: ob.matrix_world.copy() for ob in before}
    collection = fit(scene, path.stem)
    duplicate = fit(scene, path.stem.replace('VCARB-', 'VCARB '))
    if collection != duplicate or set(scene.objects) != before | set(collection.objects):
        raise ValueError('The removable collection was duplicated or changed other objects.')
    shell = next(o for o in collection.objects if o.name.startswith('Shell • moulded'))
    layer = next(m for m in shell.data.materials if 'Helmet enamel' in m.name)
    if not shell.data.uv_layers:
        raise ValueError('Missing shell mapping for ' + path.stem)
    for label, field in (('Shield • anti-glare', 'Brow tape'), ('Shield • lower tear-off', 'Lower tape')):
        strips = [o for o in collection.objects if o.name.startswith(label)]
        if len(strips) != int(collection[field]) or any(
                o.data.materials[0] != layer or not o.data.uv_layers for o in strips):
            raise ValueError('Missing or misplaced visor printing for ' + path.stem)
    if path.stem == 'W17':
        switch = layer.node_tree.nodes['Presentation silver'].outputs[0]
        fit(scene, path.stem, silver=True)
        if switch.default_value != 1 or fit(scene, path.stem) != collection:
            raise ValueError('Silver transfer switch failed')
        fit(scene, path.stem, silver=False)
        if switch.default_value != 0:
            raise ValueError('Race transfer switch failed')
    images = [tex.image for tex in layer.node_tree.nodes if tex.type == 'TEX_IMAGE']
    if len(images) != (2 if path.stem == 'W17' else 1) or any(
            not img.packed_file or img.alpha_mode != 'CHANNEL_PACKED' or tuple(img.size) != (2048, 1024)
            for img in images):
        raise ValueError('Missing or unpacked helmet transfer for ' + path.stem)
    for image in images:
        if not image.filepath.startswith('//') or any(
                part.filepath != image.filepath for part in image.packed_files):
            raise ValueError('Non-portable image path for ' + image.name)
        code = image.name.split(' • ', 1)[0]
        transfer = Path(__file__).with_name('track_helmet_art') / (code+'.png')
        if sha256(image.packed_file.data).digest() != sha256(transfer.read_bytes()).digest():
            raise ValueError('Packed transfer changed during import for ' + code)
    if any(ob.animation_data for ob in collection.objects):
        raise ValueError('The helmet must remain static.')
    bpy.context.view_layer.update()
    if any(ob.matrix_world != transforms[ob] for ob in before):
        raise ValueError('Moved existing vehicle geometry for ' + path.stem)
    if collection.get('Atelier helmet') != path.stem:
        raise ValueError('Missing or wrong helmet model in the collection.')
    kit = _Surface(collection.objects)
    padding = 100.
    car = _Surface(body.all_objects, (kit.p.min(0)-padding, kit.p.max(0)+padding))
    hits = kit.bvh.overlap(car.bvh)
    if hits:
        i, j = hits[0]
        raise ValueError(f'{path.stem} {len(hits)} intersections, {kit.face_name(i)} / {car.face_name(j)}')
    gap, method, pair = _minimum(kit, car)
    if not 0 < gap < padding:
        raise ValueError(f'{path.stem} cannot establish a positive clearance inside the search box.')
    outer = [not name.startswith('Restraint') for name in kit.labels]
    footprint = np.ptp(kit.p[outer], axis=0)
    return dict(sha256=sha256(path.read_bytes()).hexdigest(), parts=len(collection.objects),
                helmetSizeXYZMM=[round(float(x), 3) for x in footprint],
                browTape=collection['Brow tape'], lowerTape=collection['Lower tape'],
                raceNumber=collection['Race number'], packedTransfers=len(images),
                transfers={img.name: sha256(img.packed_file.data).hexdigest() for img in images},
                kitTriangles=len(kit.f), testedVehicleTriangles=len(car.f), intersections=len(hits),
                minimumGapMM=round(gap, 4), method=method, kit=pair[0][0], vehicle=pair[1][0],
                closestPointsMM=[np.round(np.asarray(p, dtype='d'), 4).tolist() for _, p in pair])


def main(argv):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('models', type=Path)
    parser.add_argument('--output', type=Path)
    opts = parser.parse_args(argv)
    if not bpy.app.background:
        raise RuntimeError('Use a separate background Blender process.')
    source = Path(__file__).resolve().with_name('track_helmet_sources.json')
    manifest = json.loads(source.read_text(encoding='utf8'))
    sources = manifest['vehicles']
    for mark in manifest['supplemental']:
        path = source.parent / mark['asset']
        if sha256(path.read_bytes()).hexdigest() != mark['assetSHA256']:
            raise ValueError('Supplementary artwork changed for ' + path.name)
    report = dict(blender=bpy.app.version_string, vehicles={})
    transfers = set()
    for car in GRID:
        code = car.code.replace(' ', '-')
        row = check(opts.models/(code+'.glb'))
        if row['raceNumber'] != sources[code]['number']:
            raise ValueError('The selected entry and helmet sources no longer agree for '+code)
        for label, digest in row['transfers'].items():
            transfer = label.split(' • ', 1)[0]
            if manifest['transfers'][transfer] != digest:
                raise ValueError('Transfer differs from the registered print for ' + transfer)
            if digest in transfers:
                raise ValueError('Duplicate helmet transfer for '+code)
            transfers.add(digest)
        report['vehicles'][code] = row
        print(code, row['minimumGapMM'], 'mm', row['kit'], '/', row['vehicle'], flush=True)
    if opts.output:
        opts.output.parent.mkdir(parents=True, exist_ok=True)
        opts.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
