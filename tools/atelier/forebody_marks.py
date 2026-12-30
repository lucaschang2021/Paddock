"""Cut the same small transfers as the five linked Cycles views.

All plate coordinates refer to the full-resolution pigment masters. A white
keyline and a reversed wordmark are inks, not mirrored image transforms.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from PIL import Image,ImageColor
from press import source,CATALOGUE

SHEETS={
    'NosePrint.png':'5a2eaee27620d4bf7a98e8a2161ed107359e18777a1cedd5328c4044ff8eb783',
    'ForebodyPrint.png':'e35c6934b04e08e16ceff672ece7a8e1d82112815934894b2389bce48d22d025'}
REGIONS={'gainbridge':('NosePrint.png',(8,8,1208,168)),
         'omr':('ForebodyPrint.png',(1110,20,1720,300)),
         'dp_colour':('ForebodyPrint.png',(4,34,381,286)),
         'dp_type':('ForebodyPrint.png',(446,118,1100,202))}


@lru_cache(None)
def master(name):
    path=Path(__file__).with_name(name)
    assert sha256(path.read_bytes()).hexdigest()==SHEETS[name]
    with Image.open(path)as im:return im.convert('RGBA')


def transfer(label,tint=None):
    sheet,rectangle=REGIONS[label]
    ink=master(sheet).crop(rectangle)
    assert ink.getchannel('A').getbbox()
    if not tint:return ink
    shape=Image.new('RGBA',ink.size,ImageColor.getrgb('#'+tint))
    shape.putalpha(ink.getchannel('A'))
    return shape


def reading_order(board,centre,height):
    # Place the globe first on both sides without flipping the logotype.
    out=1 if board.back else -1
    board.place(transfer('dp_colour'),centre-171*out,height+3,106,77)
    board.place(transfer('dp_type','e7e6ee'),centre+57*out,height,319,41)


def vast(board,station):
    assert CATALOGUE['vast']['box']==[2342,410,2662,628]
    reference=source('vast','faf9f8')
    board.place(reference.crop((87,0,233,124)),-55,station,35,31)
    board.place(reference.crop((0,152,320,218)),21,station,93,22)
