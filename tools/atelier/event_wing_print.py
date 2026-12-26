"""Day-specific VF-26 transfers from three original marks.

Mphasis partner and artwork:
https://www.haasf1team.com/partners/mphasis
https://cdn.haasf1team.com/s3fs-public/2024-11/mphasis_logo_black_1080px.jpg?VersionId=PZSRDgriaLv_H8PAfCUwvRek.AJ3oZcG
The GR and HAAS impressions are referenced by impressions.json.
"""
import argparse
from hashlib import sha256
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageOps
from press import impression


SOURCE='050035b50f03863e4537df1cf9a9d1c8223896ea5d597b9c6dc3802ce04589e7'


def build(src,dest):
    if sha256(src.read_bytes()).hexdigest()!=SOURCE:
        raise ValueError('Use the original 1080 px Mphasis partner mark')
    plate=Image.new('RGBA',(1536,1152))
    def apply(mask,colour,frame):
        piece=Image.new('RGBA',mask.size,'#'+colour)
        piece.putalpha(mask)
        x,y,w,h=frame
        plate.alpha_composite(piece.resize((w,h),Image.Resampling.LANCZOS),(x,y))
    with Image.open(src) as src_image:
        mask=ImageOps.invert(src_image.convert('L'))
        bounds=mask.point(lambda q:255 if q>=61 else 0).getbbox()
        apply(mask.crop(bounds).point(lambda q:min(255,max(0,(q-16)*1.39))),
              'fafbff',(16,16,1008,320))
    badge=impression('gr',None)
    for box,colour,frame,edges in (
        ((18,62,153,144),'07090b',(16,383,750,333),[(0,0),(13,0),(0,48)]),
        ((152,62,287,144),'c80322',(759,366,754,333),[(134,27),(134,82),(119,82)])):
        letter=badge.crop(box)
        alpha=ImageChops.multiply(letter.getchannel('G'),letter.getchannel('A'))
        alpha=alpha.point(lambda q:min(255,max(0,round((q-27)*255/228))))
        ImageDraw.Draw(alpha).polygon(edges,fill=0)
        apply(alpha,colour,frame)
    apply(impression('haas',None).getchannel('A'),'f7f7f9',(16,755,1504,380))
    plate.save(dest,compress_level=8)
    print(dest.name,sha256(dest.read_bytes()).hexdigest())


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('mark',type=Path)
    args=cli.parse_args()
    build(args.mark,Path(__file__).with_name('EventWing.png'))
