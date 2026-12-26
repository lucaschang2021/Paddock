"""Impressions for the independent 2026 circuit study.

Each entry is a crop of the offline printing plate with the public source URL
and SHA-256 of the downloaded asset. The plate contains derived impressions
at print scale, sometimes only the symbol or only the wordmark. Use white,
black or body colour for single-ink applications. There is no network access
in a build or in either viewer.
"""
import json
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageColor

TOOLS=Path(__file__).resolve().parent
CATALOGUE=json.loads((TOOLS/'impressions.json').read_text(encoding='utf8'))
PRINTED=set()


@lru_cache(maxsize=1)
def sheet():
    return Image.open(TOOLS/'CircuitPrint.png').convert('RGBA')


@lru_cache(maxsize=256)
def impression(key,ink):
    pixel=sheet().crop(CATALOGUE[key]['box'])
    if ink:
        under=Image.new("RGBA",pixel.size,ImageColor.getrgb('#'+ink))
        under.putalpha(pixel.getchannel("A"))
        return under
    return pixel


def source(key,ink=None):
    PRINTED.add(key)
    return impression(key,ink)


def check():
    atlas=sheet()
    used=Image.new('L',atlas.size)
    for name,item in CATALOGUE.items():
        rect=item['box']
        assert item['url'].startswith('https://') and len(item['sha256'])==64
        assert (0<=rect[0]<rect[2]<=atlas.width and 0<=rect[1]<rect[3]<=atlas.height)
        assert used.crop(rect).getbbox() is None, name
        used.paste(255,rect)
        assert impression(name,None).getchannel('A').getbbox(), name
    return len({item['sha256'] for item in CATALOGUE.values()})
