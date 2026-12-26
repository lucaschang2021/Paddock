"""Small independent transfer stock for the optional GP top-side comparison.

The three transparent impressions are already hash-registered in impressions.json.
Keep page margins and the two blank strips to avoid bleeding at minification.
Run with Python, not inside Blender.
"""
from hashlib import sha256
from pathlib import Path
from PIL import Image
from press import impression


def build(dest):
    from flanks import ox
    paper=Image.new('RGBA',(1536,1472))
    for name,ink,box in (('redbull',None,(16,16,1520,400)),
                         ('oracle','fcfcfa',(16,432,1520,624))):
        image=impression(name,ink)
        stamp=image.resize((box[2]-box[0],box[3]-box[1]),Image.Resampling.LANCZOS)
        paper.alpha_composite(stamp,box[:2])
    paper.alpha_composite(ox(False).resize((1504,800),Image.Resampling.LANCZOS),(16,656))
    paper.save(dest,compress_level=8)
    print(dest.name,sha256(dest.read_bytes()).hexdigest())


if __name__=='__main__':
    build(Path(__file__).with_name('EventCover.png'))
