"""Rebuild the private W17 front-wing comparison from the supplied head-on photo.

python tools/atelier/w17_flare.py TRACK SOURCE AUDIT
Run after front_registration and rendering the final W17 front. Photograph
crops belong to the local audit only and never enter the public package.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def build(track, source, audit):
    image = track / 'Studio/W17-front.png'
    rig = json.loads((track / 'Checks/W17-Registration.json').read_bytes())['front']
    receipt = json.loads(image.with_suffix('.json').read_bytes())
    if sha256(source.read_bytes()).hexdigest() != rig['referenceSHA256']:
        raise ValueError('Expected the original uncropped head-on reference')
    if (sha256(image.read_bytes()).hexdigest() != receipt['png'] or
            sha256((track / 'GLB/W17.glb').read_bytes()).hexdigest() != receipt['glb']):
        raise ValueError('Stale render receipt')
    reference = Image.open(source).convert('RGB')
    current = Image.open(image).convert('RGB')
    if (reference.size != (1200, 750) or current.size != tuple(receipt['resolution']) or
            current.width * 5 != current.height * 8):
        raise ValueError('Keep the registration and aspect ratio')
    ruler = rig['selected']['measurements']
    points = {m['edge']: m for m in ruler if m['part'] == 'plate'}
    width = 888
    height = 592
    paper = Image.new('RGB', (2*width+116, 2*height+330), '#131619')
    pen = ImageDraw.Draw(paper)
    def label(x, y, title, size, rgb='#f5f6f8'):
        try:
            font = ImageFont.truetype('arial.ttf', size)
        except OSError:
            font = ImageFont.load_default(size=size)
        pen.text((x, y), title, fill=rgb, font=font)
    label(48, 31, 'W17    /    FRONT WING     +     OUTBOARD RETURN', 36)
    label(48, 99, '01    SUPPLIED PHOTOGRAPH', 23, '#83e2d0')
    label(68+width, 99, '02    CYCLES     /     {:,} px'.format(current.width), 23, '#83e2d0')
    for col, frame in enumerate((reference, current)):
        x = 48 + col*(width+20)
        for side in (-1, 1):
            y = 146 if side < 0 else 166+height
            lo = 0 if side < 0 else 756
            box = tuple(v*frame.width/1200 for v in (lo, 335, lo+444, 631))
            tile = frame.resize((width, height), Image.Resampling.LANCZOS, box=box)
            paper.paste(tile, (x, y))
            # The two short ticks are *not* a new fit. They show the same
            # hand-measured top and outboard limits on every crop.
            u = x + 2*(600+side*points['right']['observed']-lo)
            v = y + 2*(points['top']['observed']-335)
            pen.line((u, y-9, u, y+17), fill='#72ebda', width=3)
            a = x if side < 0 else x+width
            pen.line((a+side*9, v, a-side*17, v), fill='#72ebda', width=3)
    label(48, 2*height+199, 'PHOTO DATUM    /    two 444 x 296 px windows at 2x.   Same crop, no local shift or warp.', 26)
    label(48, 2*height+253, 'Full projected part minus photo marks on the 1,200 px frame     /     top {:+.2f} px     /     lateral extent {:+.2f} px     /     includes hidden edges'.format(
        points['top']['delta'], points['right']['delta']), 24, '#abb4bb')
    dest = audit / 'W17-Flare.jpg'
    paper.save(dest, quality=95, subsampling=0)
    return dest


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    for key in ['track', 'source', 'audit']:
        cli.add_argument(key, type=Path)
    print(build(**vars(cli.parse_args())))
