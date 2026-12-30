"""Read back a five-finish circuit GLB, including geometry and texture payloads."""
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import struct

import numpy as np
from PIL import Image, ImageChops

from assembly import GROUPS
from colourways import colours
from edition import TRACK
from glb import FINISHES, assign_charts, panels
from track_resource_check import check_png, schedule

VARIANTS = 'KHR_materials_variants'
COAT = 'KHR_materials_clearcoat'
FILM = 'KHR_materials_iridescence'
LAYERS = ('circuit', 'season', 'mix1', 'mix2', 'mix3')
EDGES = (6144, 8192)


def decode(blob):
    magic, version, length, size, tag = struct.unpack_from('<4I4s', blob)
    assert (magic, version, length, tag) == (0x46546c67, 2, len(blob), b'JSON') and size % 4 == 0
    doc = json.loads(blob[20:20+size])
    total, tag = struct.unpack_from('<I4s', blob, 20+size)
    assert tag == b'BIN\0' and total == length-28-size and total % 4 == 0
    assert doc['buffers'] == [{'byteLength': total}], 'GLB must be self-contained'
    payload = memoryview(blob)[28+size:]
    cursor = 0
    views = []
    for index, row in enumerate(doc['bufferViews']):
        assert row['buffer'] == 0 and row['byteOffset'] == cursor, ('view offset', index)
        assert set(row) <= {'buffer', 'byteOffset', 'byteLength', 'target'}
        end = cursor + row['byteLength']
        assert cursor < end <= total, ('view bounds', index)
        views.append(payload[cursor:end])
        cursor = (end + 3) & ~3
        assert not any(payload[end:cursor]), ('view padding', index)
    assert cursor == total
    return doc, views


def check_materials(doc, car):
    """The pigment and clearcoat share UVs. The film must have its own mask."""
    assert doc['asset']['version'] == '2.0'
    assert doc['asset']['extras'] == dict(atelierSeries='track', code=car.code)
    mixes = colours(car.id)['mixes']
    assert len(mixes) == 3
    variants = [dict(name=car.special), dict(name='Season')]
    variants += [dict(name=m['name'], extras=dict(m, livery='season')) for m in mixes]
    assert doc['extensions'] == {VARIANTS: dict(variants=variants)}, (car.code, 'wrong variants')
    choices = [dict(color=car.base, recipe=car.finish, gloss=car.gloss)]*2 + mixes
    films = [i for i, choice in enumerate(choices) if choice['recipe'] in (3, 4)]
    assert sorted(doc['extensionsUsed']) == sorted([VARIANTS, COAT] + ([FILM] if films else []))
    assert not doc.get('extensionsRequired')
    names = [variant for name in LAYERS for variant in (name, name+'-rm')]
    names += [LAYERS[i]+'-film' for i in films]
    assert doc['images'] == [dict(name=name, mimeType='image/png', bufferView=i)
                             for i, name in enumerate(names)], 'Incorrect image order or external texture'
    assert doc['textures'] == [dict(source=i) for i in range(len(names))]
    ids = {mat['name']: i for i, mat in enumerate(doc['materials'])}
    assert len(ids) == len(doc['materials']), 'Duplicate material'
    for mode, choice in enumerate(choices):
        name = 'Livery.' + LAYERS[mode]
        recipe, gloss = choice['recipe'], choice['gloss']
        material = doc['materials'][ids[name]]
        rm = dict(index=2*mode+1)
        pbr = dict(baseColorTexture=dict(index=2*mode), metallicRoughnessTexture=rm)
        coat = dict(clearcoatFactor=1, clearcoatTexture=rm, clearcoatRoughnessTexture=rm,
                    clearcoatRoughnessFactor=.318+.417*(1-gloss/100))
        extensions = {COAT: coat}
        if mode in films:
            film = names.index(LAYERS[mode]+'-film')
            extensions[FILM] = dict(iridescenceTexture=dict(index=film),
                                    iridescenceFactor=.43 if recipe == 3 else .89,
                                    iridescenceIor=1.38 if recipe == 3 else 1.34,
                                    iridescenceThicknessMaximum=276 if recipe == 3 else 380)
        assert material == dict(name=name, pbrMetallicRoughness=pbr, extensions=extensions), (car.code, name)
    tire = doc['materials'][ids['Slick.circuit']]
    assert tire == dict(name='Slick.circuit', pbrMetallicRoughness=dict(
        baseColorTexture=dict(index=0), metallicRoughnessTexture=dict(index=1)))
    return choices


def check_mapping(primitive, kind, ids, materials):
    if kind == 'paint':
        mappings = [dict(material=ids['Livery.'+name], variants=[i]) for i, name in enumerate(LAYERS)]
        assert primitive['extensions'] == {VARIANTS: dict(mappings=mappings)}, 'Missing or swapped variant'
        assert primitive['material'] == mappings[0]['material']
        return {row['material'] for row in mappings}
    assert 'extensions' not in primitive, ('Unexpected paint assignment', kind)
    if kind == 'tire':
        assert primitive['material'] == ids['Slick.circuit']
    else:
        name, colour, metal, rough = FINISHES[kind]
        assert primitive['material'] == ids[name]
        bare = dict(name=name, pbrMetallicRoughness=dict(baseColorFactor=[*colour, 1],
                                                        metallicFactor=metal, roughnessFactor=rough))
        if kind == 0:
            bare['extensions'] = {COAT: dict(clearcoatFactor=.53, clearcoatRoughnessFactor=.16)}
        assert materials[ids[name]] == bare, name
    return {primitive['material']}


def interior(panel, edge):
    """Choose one texel inside the largest projected triangle of a UV island."""
    uv = panel.uv[panel.f].astype(float)*edge
    side = uv[:, 1:]-uv[:, :1]
    det = side[:, 0, 0]*side[:, 1, 1] - side[:, 0, 1]*side[:, 1, 0]
    index = abs(det).argmax()
    if abs(det[index]) < 1:
        return None
    xy = np.floor(uv[index].mean(axis=0)).astype(int)
    a, b = np.linalg.solve(side[index].T, xy+.5-uv[index, 0])
    if min(a, b, 1-a-b) <= .01:
        return None
    position = np.array((1-a-b, a, b)) @ panel.v[panel.f[index], :3]
    return tuple(map(int, xy)), position


def alpine_cheeks(source, edge):
    """Reproject the texel centres on both sides of the A526 nose.

    Check each metal rim and dark centre separately. Avoid both the
    antialiased borders and padded UV edges. All distances in metres.
    """
    seats = ((-2.8445, .182), (-2.7475, .202), (-2.5555, .247))
    result = defaultdict(set)
    for panel in source:
        if panel.mat != 1 or panel.uv is None or panel.v[:, 0].min() > -2.54:
            continue
        xyz = panel.v[panel.f, :3]
        low, high = xyz.min(1), xyz.max(1)
        for station, (x, y) in enumerate(seats):
            overlaps = ((low[:, 0] < x+.01) & (high[:, 0] > x-.01)
                        & (low[:, 1] < y+.01) & (high[:, 1] > y-.01))
            for ids in panel.f[overlaps]:
                uv = panel.uv[ids].astype(float)*edge
                matrix = (uv[1:] - uv[0]).T
                if abs(np.linalg.det(matrix)) < .5:
                    continue
                lo = np.floor(uv.min(0)).astype(int)
                hi = np.ceil(uv.max(0)).astype(int)
                grid = np.indices(tuple(hi-lo)).reshape(2, -1).T + lo
                a, b = np.linalg.solve(matrix, (grid+.5-uv[0]).T)
                weights = np.stack([1.-a-b, a, b], axis=1)
                inside = weights.min(1) > .02
                hit = weights[inside] @ panel.v[ids]
                distance = np.linalg.norm(hit[:, :2]-[x, y], axis=1)
                for side in (-1, 1):
                    visible = (side*hit[:, 2] > .067) & (side*hit[:, 5] > .56)
                    for metal, band in ((True, (.00495 < distance) & (distance < .00745)),
                                        (False, distance < .002)):
                        texels = grid[inside][visible & band]
                        result[station, side, metal].update(map(tuple, texels.tolist()))
    assert len(result) == 12 and min(map(len, result.values())) >= 8, 'Missing A526 cheek samples'
    return result


def check_cheeks(image, points, metal, centre):
    for key, texels in points.items():
        expected = metal if key[-1] else centre
        for xy in texels:
            pixel = image.getpixel(xy)[:3]
            assert pixel == expected, ('A526 cheek', key, xy, pixel, expected)


# Reproject real texel centres to model space. Coordinates in metres.
# These are deliberately local checks. UV occupancy is not surface area.
WINDOWS = {
    'redbull': (
        ('shoulder', 2, (.563,.602), (.471,.504), (.426,.556)),
        ('sun', 1, (-2.795,-2.684), (.224,.268), (.091,.112)),
        ('chin', 1, (-2.795,-2.684), (.188,.209), (.080,.112))),
    'audi': (
        ('accent', 2, (.502,.801), (.286,.428), (.364,.687)),
        ('silver', 2, (-.046,.181), (.315,.377), (.435,.697)),
        ('lettering', 2, (-.162,.374), (.432,.51), (.469,.701))),
    'rb': (('stamp',1,(-2.784,-2.731),(.218,.319),(.0,.014)),),
}


def finish_windows(source, car, edge):
    targets = WINDOWS.get(car.id, ())
    result = defaultdict(set)
    for panel in source:
        if panel.uv is None or not any(panel.mat==t[1] for t in targets):
            continue
        xyz = panel.v[panel.f, :3]
        low, high = xyz.min(1), xyz.max(1)
        for label, mat, sx, sy, sz in targets:
            if panel.mat != mat:
                continue
            hit = ((low[:,0] < sx[1]) & (high[:,0] > sx[0]) &
                   (low[:,1] < sy[1]) & (high[:,1] > sy[0]))
            for ids in panel.f[hit]:
                uv = panel.uv[ids].astype(float)*edge
                M = (uv[1:]-uv[0]).T
                if abs(np.linalg.det(M)) < .5:
                    continue
                lo = np.floor(uv.min(0)).astype(int)
                hi = np.ceil(uv.max(0)).astype(int)
                grid = np.indices(tuple(hi-lo)).reshape(2, -1).T + lo
                a, b = np.linalg.solve(M, (grid+.5-uv[0]).T)
                wt = np.column_stack([1-a-b,a,b])
                x,y,z = (wt @ panel.v[ids,:3]).T
                inside = ((wt.min(1)>.035) & (x>sx[0]) & (x<sx[1]) & (y>sy[0]) &
                          (y<sy[1]) & (abs(z)>sz[0]) & (abs(z)<sz[1]))
                result[label].update(map(tuple, grid[inside].tolist()))
    return {key:sorted(pixels) for key,pixels in result.items()}


def tint_report(colour, windows):
    result = {}
    for label, points in windows.items():
        rgb = np.array([colour.getpixel(p)[:3] for p in points], dtype='i')
        lo,hi = rgb.min(0),rgb.max(0)
        result[label] = dict(samples=len(points),minRGB=lo.tolist(),maxRGB=hi.tolist(),
                             white=int((rgb.min(1)>210).sum()))
    return result


def finish_report(surface, windows, counts, levels, palette):
    # Count actual texels, independently of chart density or the viewport.
    # The 20 named coatings exclude all unused atlas space and fixed BSDFs.
    histogram = {value[:3]:n for n,value in levels}
    cells = [histogram.get(rgb,0) for rgb in palette]
    index = {rgb:i for i,rgb in enumerate(palette)}
    for key, points in windows.items():
        ids = np.array([index[surface.getpixel(p)[:3]] for p in points])
        counts[key]['coatings'] = np.bincount(ids,minlength=len(palette)).tolist()
    return dict(uvTexels=cells,windows=counts)


def check_geometry(doc, views, car, total, edge):
    """Rebuild only the unlit UV charts. Compare every exported stream."""
    mesh_ids = list(range(len(GROUPS)))
    assert doc['scene'] == 0 and doc['scenes'] == [dict(name=car.team+' '+car.code, nodes=mesh_ids)]
    assert doc['nodes'] == [dict(mesh=i, name=name) for i, name in enumerate(GROUPS)]
    assert [mesh['name'] for mesh in doc['meshes']] == list(GROUPS)
    ids = {mat['name']: i for i, mat in enumerate(doc['materials'])}
    used, accessed = set(), set()
    stream_start = len(doc['images'])
    assert len(views) == stream_start+len(doc['accessors'])

    def compare(index, values, attribute):
        assert 0 <= index < len(doc['accessors']) and index not in accessed, (attribute, index)
        accessed.add(index)
        component = {'<u2': 5123, '<u4': 5125, '<f4': 5126}[values.dtype.str]
        width = {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3'}[values.shape[1]]
        expected = dict(bufferView=stream_start+index, componentType=component, count=len(values), type=width)
        if attribute == 'POSITION':
            expected.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
        assert doc['accessors'][index] == expected, (car.code, attribute, index)
        view = expected['bufferView']
        assert doc['bufferViews'][view]['target'] == (34963 if attribute == 'indices' else 34962)
        assert views[view] == values.tobytes(), (car.code, 'stream mismatch', attribute, index)

    source = list(panels(car))
    assign_charts(car, source, edge)
    pools = [defaultdict(list) for _ in GROUPS]
    probes, positions = defaultdict(list), {}
    for panel in source:
        kind = panel.mat
        if panel.uv is not None:
            kind = 'tire' if panel.mat == 5 else 'paint'
            assert (panel.uv >= 0).all() and (panel.uv <= 1).all(), (car.code, panel.mat)
            sample = interior(panel, edge)
            if sample is not None:
                xy, pos = sample
                probes[panel.mat].append(xy)
                if panel.mat in (2, 3, 13):
                    positions[xy] = (panel.mat, pos)
        pools[panel.group][kind].append(panel)
    triangles = painted = 0
    for mesh, pool in zip(doc['meshes'], pools, strict=True):
        assert set(mesh) == {'name', 'primitives'}
        for primitive, (kind, parts) in zip(mesh['primitives'], pool.items(), strict=True):
            keys = {'indices', 'material', 'attributes'}
            if kind == 'paint':
                painted += 1
                keys.add('extensions')
            assert set(primitive) == keys
            used.update(check_mapping(primitive, kind, ids, doc['materials']))
            attrs = primitive['attributes']
            vertices = np.vstack([p.v for p in parts])
            offsets = np.cumsum([0]+[len(p.v) for p in parts[:-1]])
            faces = np.vstack([p.f+offset for p, offset in zip(parts, offsets)])
            assert faces.max() < len(vertices) and faces.min() >= 0
            triangles += len(faces)
            faces = faces.reshape(-1, 1).astype('<u2' if len(vertices) < 65536 else '<u4')
            compare(primitive['indices'], faces, 'indices')
            compare(attrs['POSITION'], vertices[:, :3], 'POSITION')
            compare(attrs['NORMAL'], vertices[:, 3:], 'NORMAL')
            if kind in ('paint', 'tire'):
                compare(attrs['TEXCOORD_0'], np.vstack([p.uv for p in parts]), 'TEXCOORD_0')
            assert set(attrs) == ({'POSITION', 'NORMAL', 'TEXCOORD_0'} if kind in ('paint', 'tire')
                                  else {'POSITION', 'NORMAL'})
    assert len(accessed) == len(doc['accessors']) and used == set(ids.values())
    assert triangles == total and painted > 0, (car.code, 'source triangles', triangles, total)
    assert len(probes[5]) == 4 and probes[3], (car.code, 'missing tyre or body probes')
    cheeks = alpine_cheeks(source, edge) if car.id == 'alpine' else {}
    return probes, painted, positions, cheeks, finish_windows(source, car, edge)


def film_from_metal(roughness):
    t = np.clip((np.arange(256)/255-.28)/.30, 0, 1)
    lut = np.rint(255*t*t*(3-2*t)).astype('uint8').tolist()
    return roughness.getchannel('B').point(lut).reduce(2)


def check_pixels(image, probes, expected, name):
    for kind, colour in expected.items():
        for xy in probes.get(kind, ()):
            sample = image.getpixel(xy)
            assert sample == (*colour, 255), (name, kind, xy, sample, colour)


def custom_probes(car, positions, choice, palette):
    """Reproject the second pigment and the narrow trim into physical space."""
    def ease(lo, hi, v):
        t = min(1., max(0., (v-lo)/(hi-lo)))
        return t*t*(3.-2.*t)

    def rgb(value):
        return np.array(list(bytes.fromhex(value)), dtype=float)

    base, second, trim = map(rgb, (choice['color'], car.second, car.trim))
    for xy, (kind, (x, y, _)) in positions.items():
        dye = base
        if kind in (2, 3):
            line = .512 - .119*ease(-.34, 1.42, x)
            pigment = ease(line-.103, line-.085, y)
            film = second+(base-second)*pigment
            band = 1.-ease(.008*.84, .008, abs(y-line))
            dye = film+(trim-film)*band
        stack = choice['recipe']
        if dye.max() < .149*255:
            stack = 17 if stack == 1 else 6
        elif dye.min() > .901*255 and np.linalg.norm(dye-base) > .043*255:
            stack = 7
        yield xy, dye, palette[stack]


def check_maps(doc, views, choices, probes, edge, car, positions, cheeks, windows):
    """Decode one full-size map at a time, including the chart gutters."""
    palette = [colour for _, colour in schedule()]
    fixed = {5: (0, 175, 0), 27: (84, 31, 13), 28: (212, 66, 240),
             29: palette[18], 30: palette[18]}
    valid = {(*rgb, 255) for rgb in [*palette, *fixed.values(), (0, 0, 0)]}
    images = {row['name']: row['bufferView'] for row in doc['images']}
    pigments = set()
    film_count = 0

    def open_map(name, scale=1):
        index = images[name]
        assert 'target' not in doc['bufferViews'][index]
        data = views[index]
        check_png(data, name, (edge//scale, edge//scale), 'RGBA' if scale == 1 else 'L')
        return Image.open(BytesIO(data))

    for mode, (layer, choice) in enumerate(zip(LAYERS, choices, strict=True)):
        recipe = choice['recipe']
        pigments.add(sha256(views[images[layer]]).digest())
        with closing(open_map(layer)) as colour:
            extrema = colour.getextrema()
            assert extrema[3] == (255, 255) and all(a < b for a, b in extrema[:3]), (layer, 'empty pigment')
            # circuitFinish uses the darkest and lightest colour channels
            # to separate resin, printed white and machined rim accents.
            wheels = {xy: colour.getpixel(xy)[:3] for xy in probes.get(4, ())}
            if not mode:
                counts = tint_report(colour, windows)
            if not mode and cheeks:
                check_cheeks(colour, cheeks, (194, 196, 200), (10, 11, 12))
            if mode:
                samples = list(custom_probes(car, positions, choice, palette))
                for xy, predicted, _ in samples:
                    observed = colour.getpixel(xy)[:3]
                    # Subpixel raster precision only affects the two ramps.
                    tolerance = 1 if np.any(predicted % 1) else 0
                    assert abs(np.rint(predicted)-observed).max() <= tolerance, (layer, xy, observed, predicted)
        name = layer+'-rm'
        with closing(open_map(name)) as surface:
            levels = surface.getcolors(maxcolors=len(valid))
            assert levels is not None, (name, 'unexpected material levels')
            found = {value for _, value in levels}
            assert found <= valid, (name, 'unknown coat, roughness or metal', found-valid)
            if not mode:
                active = finish_report(surface, windows, counts, levels, palette)
            check_pixels(surface, probes, fixed, name)
            if not mode and cheeks:
                check_cheeks(surface, cheeks, palette[10], palette[17])
            for xy, rgb in wheels.items():
                high, low = max(rgb), min(rgb)
                # Only a bin straddling the GLSL threshold admits both stacks.
                if high <= 33:  # high < .13, or 33.15/255
                    allowed = (17, 15) if high == 33 else (17,)
                elif low >= 203:  # low > .795, or 202.725/255
                    allowed = (7, 15) if low == 203 else (7,)
                else:
                    allowed = (15,)
                assert surface.getpixel(xy)[:3] in [palette[i] for i in allowed], (name, 'rim', xy, rgb)
            if mode:
                for xy, _, expected in samples:
                    assert surface.getpixel(xy)[:3] == expected, (name, xy, surface.getpixel(xy), expected)
            if recipe in (3, 4):
                mask = film_from_metal(surface)
                with closing(open_map(layer+'-film', 2)) as film:
                    assert film.getextrema() == (0, 255), (name, 'empty film')
                    assert ImageChops.difference(mask, film).getbbox() is None, (name, 'wrong film coverage')
                film_count += 1
    assert len(pigments) == len(choices), 'Duplicated pigment or livery'
    return film_count, active


def check_glb(file, car, total):
    assert TRACK
    data = file.read_bytes()
    doc, views = decode(data)
    choices = check_materials(doc, car)
    edge, height = struct.unpack_from('>II', views[0], 16)
    assert edge == height and edge in EDGES, (file, 'unexpected atlas size', edge, height)
    probes, painted, positions, cheeks, windows = check_geometry(doc, views, car, total, edge)
    masks, circuit = check_maps(doc, views, choices, probes, edge, car, positions, cheeks, windows)
    return dict(sha256=sha256(data).hexdigest(), variants=len(choices), edge=edge, filmMasks=masks, circuit=circuit,
                paintedPrimitives=painted, probes=sum(map(len, probes.values())), triangles=total)
