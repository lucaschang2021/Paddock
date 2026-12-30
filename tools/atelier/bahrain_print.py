"""Rebuild the four VF-26 impressions from the team's original partner art.

Use the wordmark-only CommScope file. The fine second line cannot be
read reliably in all views. IC uses the stacked version seen on car 31.
"""
from hashlib import sha256
from pathlib import Path
from PIL import Image,ImageOps

SOURCE={
    'commscope':('https://cdn.haasf1team.com/s3fs-public/2026-12/commscope-logo_black_02_new.jpg',
             'bae2ff755804ba87c8893ec88651d0bcb4d8200a1c31596214a47976ebdf4dec'),
    'icstack':('https://cdn.haasf1team.com/s3fs-public/2025-12/ic.jpg',
             '64793431b8f1d1bfb161a865d87207391a681da79544724f269a1f3129887c03'),
    'chicago':('https://cdn.haasf1team.com/s3fs-public/2024-11/ucm_logo.jpg',
             '01d66bae2ae6ebaa607d6927ef3ebe4910cd921362d1ac5b2a1b719531a3b9d5'),
    'mphasis':('https://cdn.haasf1team.com/s3fs-public/2024-11/mphasis_logo_black_1080px.jpg?VersionId=PZSRDgriaLv_H8PAfCUwvRek.AJ3oZcG',
             '050035b50f03863e4537df1cf9a9d1c8223896ea5d597b9c6dc3802ce04589e7'),
}
FRAMES={'commscope':(8,8,474,72),'icstack':(8,88,328,262),
        'chicago':(8,278,486,416),'mphasis':(8,432,466,580)}


def catalogue():
    for name,(url,stamp)in SOURCE.items():
        yield name,dict(sheet='BahrainPrint.png',box=list(FRAMES[name]),url=url,sha256=stamp)


def stack_ic(q):
    assert q.size==(480,93)
    # Retain the tonal breaks within the initial and the two type sizes.
    small=Image.new('L',(320,174))
    small.paste(q.crop((0,0,231,93)).resize((312,126),Image.Resampling.LANCZOS),(4,1))
    small.paste(q.crop((258,9,335,38)),(4,135))
    small.paste(q.crop((258,55,480,89)),(94,134))
    return small


def build(folder):
    atlas=Image.new('RGBA',(496,588))
    for key,(url,stamp)in SOURCE.items():
        path=folder/url.split('?')[0].rsplit('/',1)[-1]
        assert sha256(path.read_bytes()).hexdigest()==stamp
        with Image.open(path)as im:
            a=ImageOps.invert(im.convert('L')).point(lambda v:max(0,min(255,int((v-18)*1.135))))
        a=a.crop(a.getbbox())
        if key=='icstack':a=stack_ic(a)
        ink=Image.new('RGBA',a.size,'#141821')
        ink.putalpha(a)
        x,y,x1,y1=FRAMES[key]
        assert ink.size==(x1-x,y1-y)
        atlas.paste(ink,(x,y))
    return atlas


if __name__=='__main__':
    import sys
    p=Path(__file__).with_name('BahrainPrint.png')
    plate=build(Path(sys.argv[1]))
    if p.exists():
        with Image.open(p)as old:assert old.size==plate.size and old.tobytes()==plate.tobytes()
    else:
        with p.open('xb')as dest:plate.save(dest,format='PNG')
    print(sha256(p.read_bytes()).hexdigest(),p.stat().st_size)
