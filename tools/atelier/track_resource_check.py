"""Read back the circuit plates, Cycles measurements and packed ray trees.

This module runs in the geometry environment. It uses no Blender, browser,
network, or source photography. Keep checks independent of the bake tools.
"""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re
import struct
import zlib

import numpy as np
from PIL import Image, ImageChops

from assembly import GROUPS
from edition import ASSETS, RESOURCES, TRACK
from grid import GRID
from print_layout import record


def digest(file):
    result = sha256()
    with file.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            result.update(chunk)
    return result.hexdigest()


def report(folder, name):
    return json.loads((folder/'Checks'/(name+'.json')).read_text(encoding='utf-8'))


def check_png(data, name, size, mode='RGBA'):
    """Check the complete stream, including every IDAT CRC and the final IEND."""
    raw = memoryview(data)
    assert raw[:8] == b'\x89PNG\r\n\x1a\n', name
    cursor = 8
    image = False
    while cursor < len(raw):
        length, tag = struct.unpack_from('>I4s', raw, cursor)
        end = cursor + length + 8
        assert end + 4 <= len(raw), (name, tag, 'truncated PNG')
        assert zlib.crc32(raw[cursor+4:end]) == struct.unpack_from('>I', raw, end)[0], (name, tag, 'CRC')
        if cursor == 8:
            assert tag == b'IHDR' and length == 13, name
            header = struct.unpack_from('>2I5B', raw, cursor+8)
            assert header == (*size, 8, {'RGBA': 6, 'L': 0}[mode], 0, 0, 0), (name, header)
        elif tag == b'IDAT':
            image = image or length > 0
        elif tag == b'IEND':
            assert image and not length and end+4 == len(raw), (name, 'PNG end')
            return
        else:
            assert tag[0] & 32, (name, 'unexpected critical chunk', tag)
        cursor = end+4
    raise ValueError(f'{name}: missing IEND')


def check_plate(car, path, tyre):
    from press import PRINTED
    from track_marks import plate
    PRINTED.clear()
    PRINTED.update(('pirelli', 'pzero'))
    data = path.read_bytes()
    check_png(data, path.name, (4096, 3072))
    # Compare all four channels. RGB on opaque bodywork can change while
    # every alpha pixel stays identical, particularly for sponsor lettering.
    expected = plate(car, tyre)
    with Image.open(path) as actual:
        difference = ImageChops.difference(actual, expected).getbbox(alpha_only=False)
        assert difference is None, (path.name, 'changed print at', difference)
        opacity = actual.getchannel('A')
        assert opacity.getextrema() == (0, 255)
        opacity.paste(255, (0, 2296, 768, 3064))
        assert opacity.getextrema() == (255, 255), (path.name, 'translucent body')
    return dict(file=path.name, sha256=sha256(data).hexdigest(), marks=sorted(PRINTED))


def check_plates(manifest, folder):
    from press import check, CATALOGUE
    from track_marks import tyre
    assert len(GRID) == 11
    atlas = Path(__file__).with_name('CircuitPrint.png')
    with Image.open(atlas) as source:
        check_png(atlas.read_bytes(), atlas.name, source.size)
    count = check()
    assert all(re.fullmatch('[a-f0-9]{64}', src['sha256']) for src in CATALOGUE.values())
    printouts = {}
    rubber = tyre()
    for i, (car, entry) in enumerate(zip(GRID, manifest, strict=True)):
        filename = car.code.replace(' ', '-')+'.png'
        assert entry == dict(record(i, car), plate=filename), (car.code, 'manifest')
        assert len(entry['mixes']) == 3, car.code
        printouts[car.id] = check_plate(car, ASSETS/filename, rubber)
    assert len({p['sha256'] for p in printouts.values()}) == len(GRID), 'Duplicate plates'
    used = {key: row['marks'] for key, row in printouts.items()}
    keys = set().union(*used.values())
    if folder:
        assert report(folder, 'Impressions') == dict(vehicles=used, artwork={k: CATALOGUE[k] for k in keys}), \
            'Impressions.json does not match the printed cars'
    return dict(plates=printouts, marks=len(keys), referenceFiles=count, atlas=digest(atlas))


@lru_cache(maxsize=1)
def schedule():
    """Index by the same 8-bit channel levels handed to the GLB reader."""
    shader = Path(__file__).with_name('track.glsl').read_text(encoding='utf-8')
    entries = re.findall(r'if\(finishIndex==(\d+)\.\)return vec3\(([0-9.,]+)\); // ([^\n]+)', shader)
    assert [int(i) for i, _, _ in entries] == list(range(20)), 'Circuit material schedule'
    return [(name, tuple(round(float(v)*255) for v in values.split(','))) for _, values, name in entries]


def check_measurement(data, details=None):
    sheet = np.frombuffer(data, '<f2').reshape(5, 516, 64, 4).astype('f')
    assert np.isfinite(sheet).all() and sheet.min() >= 0
    dye = sheet[:, :480].reshape(5, 20, 24, 64, 4)
    lacquer = sheet[:, 480:500]
    assert not lacquer[..., 1:].any()
    assert np.ptp(lacquer[..., 0], axis=2).min() > 0
    assert np.ptp(dye, axis=2).max(axis=(2, 3)).min() > 0
    assert len({row.tobytes() for row in sheet[:, :500]}) == 5
    energy = dye[..., :3] + lacquer[:, :, None, :, :1] + dye[..., 3:]
    bare = sheet[:, 500:]
    assert not bare[..., 3].any() and not bare[1, :, :, 2].any()
    responses = [energy, bare[0, :, :, :3].sum(axis=-1), bare[1, :, :, :2].sum(axis=-1),
                 bare[2, :, :, :3] + bare[3, :, :, :3], bare[4, :8, :, :3] + bare[4, 8:, :, :3]]
    assert all(row.max() > 0 for row in responses)
    peak = float(max(row.max() for row in responses))
    assert peak <= 1.001, ('radiance', peak)
    summary = dict(size=[64, 516, 5], sha256=sha256(data).hexdigest(), maxUnitResponse=peak)
    if details is None:
        return summary
    layers = []
    for index, (name, (r, g, b)) in enumerate(schedule()):
        assert (name == 'satin ink') == (index == 9), ('Specular layer', name)
        width, ior = {'pearl': (276, 1.5+(1.38-1.5)*.43),
                      'flip': (380, 1.5+(1.34-1.5)*.89)}.get(name, (0, 1.5))
        layers.append(dict(name=name, coat=r/255, metallic=b/255, roughness=g/255,
                           widthNm=width, ior=ior, specular=.108 if name=='satin ink' else .235))
    expected = dict(**summary, integrator='cycles', format='rgba16Float', layers=layers, coatIOR=1.48,
                    chartSamples=8192, probeSamples=4096, incidenceSamples=64, linearAlbedos=24,
                    holdoutColours=32, holdoutAngles=48, glossLevels=5, passes=['Glossy', 'Diffuse'])
    for key, value in expected.items():
        assert details[key] == value, ('Coating.json', key)
    probes = details['holdoutResponse']
    assert [row['gloss'] for row in probes] == [.129, .46, .79, .913]
    for row in probes:
        for key in ('glossy', 'diffuse', 'total'):
            err = row[key]
            assert 0 <= err['mean'] < .004 and 0 <= err['p99'] < .02 and 0 <= err['max'] < .09, err
    control = details['unpainted']
    assert (control['profileLevels'], control['holdoutProfiles']) == (16, 13)
    assert [row['material'] for row in control['tests']] == [
        'carbon', 'resin control', 'tread', 'disc', 6, 7, 8, 20, 21, 23, 25, 26]
    for err in control['tests']:
        assert 0 <= err['mean'] < .002 and 0 <= err['p99'] < .01 and 0 <= err['max'] < .04, err
    return summary


def check_tree(raw, name, slots, selected, xyz, faces):
    """Decode both children and the independent skip used by the GPU.

    Each leaf lists original triangle IDs, in arbitrary order. The integer
    coordinates are in eighths of a millimetre, with a one-unit guard band.
    """
    bounds, ids = [], []
    cursor = walked = depth = 0

    def read(level):
        nonlocal cursor, walked, depth
        entry = struct.unpack_from('<8h', raw, cursor)
        cursor += 16
        start = walked
        walked += 2
        lo, low, hi, count = entry[:3], entry[3], entry[4:7], entry[7]
        assert low >= 0, (name, start)
        if count < 0:
            end = start + low + (-1-count)*32768
            assert walked < end <= slots, (name, 'invalid ray jump', start)
            a, b = read(level+1)
            c, d = read(level+1)
            assert walked == end, (name, 'wrong ray jump', start)
            assert lo == tuple(map(min, a, c)) and hi == tuple(map(max, b, d)), (name, 'parent bounds', start)
        else:
            assert low == 0 and 1 <= count <= 7, (name, 'leaf size', count)
            depth = max(depth, level)
            bounds.append(entry)
            ids.extend(struct.unpack_from(f'<{count}I', raw, cursor))
            cursor += 4*count
            walked += 3*count
        return lo, hi

    read(1)
    assert cursor == len(raw) and walked == slots, (name, cursor, walked)
    assert len(ids) == len(selected) and np.array_equal(np.sort(ids), selected), (name, 'ray triangle IDs')
    leaves = np.asarray(bounds, dtype='i')
    start = np.r_[0, np.cumsum(leaves[:-1, 7])]
    points = xyz[faces[ids]]
    assert np.array_equal(np.minimum.reduceat(points.min(axis=1), start)-1, leaves[:, :3]), (name, 'low')
    assert np.array_equal(np.maximum.reduceat(points.max(axis=1), start)+1, leaves[:, 4:7]), (name, 'high')
    return dict(block=name, texels=slots, triangles=len(ids), nodes=2*len(bounds)-1, depth=depth)


def check_rays(blocks, mesh, folder):
    raw = (ASSETS/'Atelier.rays').read_bytes()
    names = ['front axle', 'running gear']+[car.code for car in GRID]
    assert struct.unpack_from('<4I', raw) == (0x31525642, 1, len(names), 2048)
    assert raw[16:48].hex() == mesh, 'Ray archive built for different geometry'
    cursor = 48+16*len(names)
    records = []
    for i, name in enumerate(names):
        offset, size, slots, count = struct.unpack_from('<4I', raw, 48+16*i)
        assert offset == cursor and offset+size <= len(raw), name
        cursor += size
        vertices, faces = blocks[max(0, i-1)]
        xyz = vertices[:, :3].astype('i')
        tag = vertices[faces[:, 0], 6]
        active = tag % 32 != 16
        if i < 2:
            front = np.isin(tag//32, (8, 9))
            active &= front if i == 0 else ~front
        else:
            front = np.isin(vertices[:, 6]//32, (8, 9))
            xyz[front, 0] += (3390-GRID[i-2].wheelbase)*8
        selected = np.flatnonzero(active)
        assert count == len(selected), name
        records.append(check_tree(memoryview(raw)[offset:cursor], name, slots, selected, xyz, faces))
    assert cursor == len(raw)
    result = dict(sha256=sha256(raw).hexdigest(), geometry=mesh, trees=records)
    if folder:
        assert report(folder, 'RayTree') == result, 'RayTree.json does not match the decoded archive'
    # The app assembles a pair of fixed roots plus one car at a time.
    def largest(key):
        return records[0][key]+records[1][key]+max(row[key] for row in records[2:])

    def align(count):
        return (count+2047)//2048*2048

    vertex_start = align(align(largest('texels'))+largest('triangles'))
    capacity = vertex_start+2*(len(blocks[0][0])+max(len(v) for v, _ in blocks[1:]))
    # Two texels per 21-bit pair address. The maximal negative front-row
    # key, -1-2047, is representable exactly in the half-float hit buffer.
    assert align(capacity) <= 2048*2048, ('ray map overflow', capacity)
    starts = np.array([0, vertex_start//2, vertex_start//2+len(blocks[0][0]), capacity//2-1], dtype='i8')
    assert np.array_equal(starts, (starts.astype('<i2').astype('i8')&65535)+(((starts>>16)&31)<<16))
    return dict(texels=capacity, triangles=sum(row['triangles'] for row in records))


def check_resources(blocks, manifest, folder):
    assert TRACK
    files = [ASSETS/('Atelier.'+name) for name in ('json', 'mesh', 'light', 'field', 'shade', 'wet', 'rays', 'coat')]
    files.extend(RESOURCES/('Atelier.'+name) for name in ('ibl', 'look'))
    hashes = {path.name: digest(path) for path in files}
    response = check_measurement((ASSETS/'Atelier.coat').read_bytes(), report(folder, 'Coating') if folder else None)
    rays = check_rays(blocks, hashes['Atelier.mesh'], folder)
    prints = check_plates(manifest, folder)
    return dict(series='track', resources=hashes, coating=response, rayMap=rays, printing=prints, exports={})


def step_entry(car, parts, filename):
    return dict(team=car.team, model=car.code, file=filename, unit='mm', wheelbase=car.wheelbase,
                groups={name: sum(p.group == i for p in parts) for i, name in enumerate(GROUPS)},
                reimportedSolids=len(parts), parts=Counter(p.name for p in parts))
