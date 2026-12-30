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
from bahrain_print import catalogue as bahrain

TOOLS=Path(__file__).resolve().parent
CATALOGUE=json.loads((TOOLS/'impressions.json').read_text(encoding='utf8'))
PRINTED=set()


def rail_catalogue():
    from forebody_bridge_art import BOXES,RECORDS,FILES
    for mark,rect in BOXES.items():
        # The 55 tab uses drawn type and a flag, not a supplier artwork.
        if mark=='sainz':continue
        assert mark not in CATALOGUE
        key=RECORDS[mark]
        if key in FILES:url,stamp=FILES[key]
        else:url,stamp=(CATALOGUE[key][name]for name in ('url','sha256'))
        yield mark,dict(sheet='BridgePrint.png',box=list(rect),url=url,sha256=stamp)


CATALOGUE.update(rail_catalogue())
for key,item in bahrain():
    assert key not in CATALOGUE
    CATALOGUE[key]=item
# A separate rectangular nose mark, kept distinct from the Scuderia shield.
# Museo del Marchio Italiano, 2002 plate, source rectangle 149,91 / 301,335.
CATALOGUE['cavallino']=dict(sheet='CrestPrint.png',box=[0,0,152,244],
    url='https://www.museodelmarchioitaliano.it/wp-content/uploads/2022/09/marchio-ferrari-19.jpg',
    sha256='0b1baf5762fb835d22e75f2a8f027ddfc677ba6c05d95f50cdec3079fdaa05ae')


# W17 has a separate bird on the crown, independent of the lateral lock-up.
CATALOGUE['falcon']=dict(sheet='FalconPrint.png',box=[0,0,310,240],
    url='https://assets.crowdstrike.com/is/content/crowdstrikeinc/CS_Logo_Falcon',
    sha256='67be3ec55ca58d0c712e8bfd57e9e068fc35b80bfabaed36d0aa98500b2a37f6')


@lru_cache(maxsize=5)
def sheet(name='CircuitPrint.png'):
    assert name in ('CircuitPrint.png','BridgePrint.png','CrestPrint.png','BahrainPrint.png','FalconPrint.png')
    with Image.open(TOOLS/name)as image:return image.convert('RGBA')


@lru_cache(maxsize=256)
def impression(key,ink):
    record=CATALOGUE[key]
    pixel=sheet(record.get('sheet','CircuitPrint.png')).crop(record['box'])
    if ink:
        under=Image.new("RGBA",pixel.size,ImageColor.getrgb('#'+ink))
        under.putalpha(pixel.getchannel("A"))
        return under
    return pixel


def source(key,ink=None):
    PRINTED.add(key)
    return impression(key,ink)


def check():
    occupied={}
    for name,item in CATALOGUE.items():
        key=item.get('sheet','CircuitPrint.png')
        atlas=sheet(key)
        if key not in occupied:occupied[key]=Image.new('L',atlas.size)
        used=occupied[key]
        rect=item['box']
        assert item['url'].startswith('https://') and len(item['sha256'])==64
        assert (0<=rect[0]<rect[2]<=atlas.width and 0<=rect[1]<rect[3]<=atlas.height)
        assert used.crop(rect).getbbox() is None, name
        used.paste(255,rect)
        assert impression(name,None).getchannel('A').getbbox(), name
    return len({item['sha256'] for item in CATALOGUE.values()})
