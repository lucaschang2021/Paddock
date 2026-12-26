"""Small CPU-only regression fixtures. Run with ATELIER_SERIES=track."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import copy
import struct
import unittest

import numpy as np
from PIL import Image, ImageDraw

from assembly import GROUPS
from colourways import colours
from edition import ASSETS, TRACK
from glb import Binary, Panel, pack
from grid import GRID
import track_glb_check as glb
import track_resource_check as resources


class DataChecks(unittest.TestCase):
    def test_png_integrity(self):
        stream = BytesIO()
        Image.new('RGBA', (3, 2), (7, 9, 14, 255)).save(stream, 'PNG')
        raw = stream.getvalue()
        resources.check_png(raw, 'sample', (3, 2))
        for i in (raw.index(b'IDAT')+4, len(raw)-1):
            damaged = bytearray(raw)
            damaged[i] ^= 1
            with self.assertRaisesRegex(AssertionError, 'CRC'):
                resources.check_png(damaged, 'sample', (3, 2))
        for data in (raw[:-12], raw+b'\0'):
            with self.assertRaises((AssertionError, ValueError)):
                resources.check_png(data, 'sample', (3, 2))

    def test_energy(self):
        source = (ASSETS/'Atelier.coat').read_bytes()
        self.assertLessEqual(resources.check_measurement(source)['maxUnitResponse'], 1.001)
        for pos, value in ((0, float('nan')), (4, -1), (6, 2), (64*480*8+2, 1), (64*500*8, 2)):
            damaged = bytearray(source)
            struct.pack_into('<e', damaged, pos, value)
            with self.assertRaises(AssertionError):
                resources.check_measurement(damaged)

    def test_tree(self):
        xyz = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]])
        faces = np.array([[0, 1, 2], [1, 2, 3]])
        root = struct.pack('<8h', -1, -1, -1, 12, 11, 11, 11, -1)
        left = struct.pack('<8hI', -1, -1, -1, 0, 11, 11, 1, 1, 0)
        right = struct.pack('<8hI', -1, -1, -1, 0, 11, 11, 11, 1, 1)

        def read(raw):
            return resources.check_tree(raw, 'pair', 12, [0, 1], xyz, faces)

        original = root+left+right
        self.assertEqual(read(original)['nodes'], 3)
        for pos in (6, 16+12, 52):  # Wrong skip, wrong leaf box, duplicate triangle.
            changed = bytearray(original)
            changed[pos] ^= 1
            with self.assertRaises(AssertionError):
                read(changed)


# Exercise the production GLB serializer with tiny UV charts. No rendering
# process, detached assets or files in the delivery directories are required.
EDGE = 128
CAR = next(car for car in GRID if car.id == 'rb')


def patches(_):
    xy = np.array([(0, 0), (9, 0), (9, 9), (0, 9)], dtype=float)
    faces = np.array([(0, 1, 2), (0, 2, 3)])
    for i, mat in enumerate((3, 13, 29, 30, 4, 27, 28, 1, 9, 10, 18, 17)):
        for m in ([mat, 5] if i >= 8 else [mat, 0]):
            v = np.array([[x, y + (720 if m == 3 else 0), i, 0, 0, 1, m] for x, y in xy])
            yield Panel(i, v, faces, xy if m else None)


def sample(folder, error=None):
    items = list(patches(CAR))
    pack(items, EDGE)
    class Fixture(Binary):
        def image(self, path):
            if error == 'film' and path.name == 'circuit-film.png':
                # A valid PNG, correct dimensions, deliberately wrong coverage.
                mask = Image.new('L', (EDGE//2, EDGE//2), 0)
                mask.putpixel((3, 4), 255)
                mask.save(path)
            return super().image(path)

    binary = Fixture(CAR, colours(CAR.id)['mixes'])
    for mode, (layer, paint) in enumerate(zip(binary.layers, binary.variants)):
        colour = Image.new('RGBA', (EDGE, EDGE), 'black')
        surface = Image.new('RGBA', (EDGE, EDGE), 'black')
        for panel in items:
            if panel.uv is None:
                continue
            rect = tuple(np.round(np.r_[panel.uv.min(axis=0), panel.uv.max(axis=0)]*EDGE).astype(int))
            ink = 'b44970' if not mode or (error == 'pigment' and mode == 1) else paint.base
            if panel.mat == 4:
                ink = ('0e0f11', 'f5f8f7', '426181', '353332', 'ddb364')[mode]
            ImageDraw.Draw(colour).rectangle(rect, '#'+ink)
            palette = [rgb for _, rgb in resources.schedule()]
            packed = {4: palette[15], 5: (0, 175, 0), 27: (84, 31, 13), 28: (212, 66, 240),
                      29: palette[18], 30: palette[18]}.get(panel.mat, palette[paint.finish])
            if panel.mat == 4 and not mode and error != 'rim':
                packed = palette[17]
            if panel.mat == 4 and mode == 1 and error != 'white rim':
                packed = palette[7]
            if error == 'binder' and panel.mat == 30:
                packed = palette[0]
            ImageDraw.Draw(surface).rectangle(rect, packed)
        for name, image in ((layer, colour), (layer+'-rm', surface)):
            path = folder/(name+'.png')
            image.save(path)
            binary.image(path)
    binary.film_textures(folder)
    for i in range(len(GROUPS)):
        binary.group(CAR, i, [p for p in items if p.group == i])
    if error == 'mapping':
        primitive = binary.doc['meshes'][0]['primitives'][0]
        primitive['extensions'][glb.VARIANTS]['mappings'][1]['variants'] = [3]
    file = folder/'fixture.glb'
    binary.save(file)
    return file, sum(len(panel.f) for panel in items)


class ModelChecks(unittest.TestCase):
    def test_mappings(self):
        with TemporaryDirectory() as tmp:
            file, _ = sample(Path(tmp))
            doc, _ = glb.decode(file.read_bytes())
        glb.check_materials(doc, CAR)
        for change in ('mask', 'roughness', 'edition', 'catalogue'):
            bad = copy.deepcopy(doc)
            mat = next(m for m in bad['materials'] if m['name'] == 'Livery.circuit')
            if change == 'mask':
                mat['extensions'][glb.FILM]['iridescenceTexture']['index'] = 1
            elif change == 'roughness':
                mat['extensions'][glb.COAT]['clearcoatRoughnessTexture']['index'] = 3
            elif change == 'edition':
                bad['asset']['extras']['atelierSeries'] = 'studio'
            else:
                bad['extensions'][glb.VARIANTS]['variants'].pop()
            with self.assertRaises(AssertionError):
                glb.check_materials(bad, CAR)

    @patch.object(glb, 'panels', patches)
    def test_payloads(self):
        with TemporaryDirectory() as tmp:
            file, total = sample(Path(tmp))
            with self.assertRaisesRegex(AssertionError, 'unexpected atlas size'):
                glb.check_glb(file, CAR, total)
            with patch.object(glb, 'EDGES', (EDGE,)):
                result = glb.check_glb(file, CAR, total)
                self.assertEqual(result['variants'], 5)
                self.assertEqual(result['filmMasks'], 4)
                self.assertEqual(result['paintedPrimitives'], 12)
                raw = bytearray(file.read_bytes())
                doc, _ = glb.decode(raw)
                first = doc['meshes'][0]['primitives'][0]
                uv = doc['accessors'][first['attributes']['TEXCOORD_0']]['bufferView']
                raw[28+struct.unpack_from('<I', raw, 12)[0]+doc['bufferViews'][uv]['byteOffset']] ^= 1
                file.write_bytes(raw)
                with self.assertRaisesRegex(AssertionError, 'stream mismatch'):
                    glb.check_glb(file, CAR, total)
                for error, message in [('binder', 'circuit-rm'), ('rim', 'rim'), ('white rim', 'rim'),
                                       ('pigment', 'season'),
                                       ('mapping', 'swapped variant'), ('film', 'wrong film coverage')]:
                    file, count = sample(Path(tmp), error)
                    with self.assertRaisesRegex(AssertionError, message):
                        glb.check_glb(file, CAR, count)


if __name__ == '__main__':
    if not TRACK or not __debug__:
        raise SystemExit('Set ATELIER_SERIES=track and leave Python assertions enabled')
    unittest.main()
