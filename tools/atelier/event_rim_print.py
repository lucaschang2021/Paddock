"""Prepress for detachable rim finishes visible on the high camera.

The test hardware is interchangeable. This utility only creates the transfer
stock, independently of the base circuit, material maps and phone atlas.
Supply the published transparent wordmark via --celsius, from
https://upload.wikimedia.org/wikipedia/commons/3/3c/Celsius_Energy_Drink_logo.png
Partner reference:
https://www.astonmartinf1.com/en-GB/news/announcement/aston-martin-aramco-and-celsius-enter-multi-year-global-partnership
Williams uses the two impressions already registered in impressions.json.
"""
import argparse
from hashlib import sha256
from pathlib import Path

from PIL import Image
from print_frame import Board
from press import impression


CELSIUS='309c3c1f3bea277718ea9527e1b47f88e84d1d744ac75a1c89288c9a0308b4fe'
W=2048
H=128
PAPER=(241,242,243,255)


def build(celsius,dest):
    if sha256(celsius.read_bytes()).hexdigest()!=CELSIUS:
        raise ValueError('Use the listed 895 x 306 transparent source')
    with Image.open(celsius) as plate:
        img=plate.getchannel('A')
    def mono(mask):
        art=Image.new('RGBA',mask.size,PAPER)
        art.putalpha(mask)
        return art
    badge=mono(img.crop((0,0,325,306)))
    word=mono(img.crop((325,96,878,207)))
    live=mono(img.crop((672,226,877,264)))
    tag=Board(334,96)
    tag.text('. GO.',0.,0.,296,84.,'fafafa','b')
    main=Image.new('RGBA',(591,108))
    main.alpha_composite(badge.resize((116,108),Image.Resampling.LANCZOS),(0,0))
    main.alpha_composite(word.resize((459,86),Image.Resampling.LANCZOS),(132,12))
    call=Image.new('RGBA',(542,81))
    call.alpha_composite(live.resize((350,68),Image.Resampling.LANCZOS),(0,6))
    call.alpha_composite(tag.finish().resize((195,78),Image.Resampling.LANCZOS),(347,2))
    paper=Image.new('RGBA',(W,4*H))
    def transfer(row,centre,span,height,image):
        n=round(W*span/360)
        strip=image.resize((n,height),Image.Resampling.LANCZOS)
        for j in (-1,0,1):
            x=round(W*(.5+centre/360+j))-n//2
            if x+n>0 and x<W:
                paper.alpha_composite(strip,(x,row*H+(H-height)//2))
    # Unwrapped sectors. The front ring has two sizes of the logotype
    # on either side of the campaign strap. The rear ring repeats it.
    transfer(0,24.,117.,89,main)
    transfer(0,149.,87.,66,main)
    transfer(0,-106.,102.,68,call)
    for k in range(3):
        transfer(1,110.+120*k,100.,79,main)
    title=impression('betway','e4f0fb')
    scores=impression('scores',None)
    for j,offset in enumerate((-54.,-87.)):
        for turn in range(3):
            a=offset+turn*120.
            transfer(2+j,a,46.,62,title)
            transfer(2+j,a+49.,48.,46,scores)
    assert all(paper.crop((0,i*H,W,(i+1)*H)).getchannel('A').getbbox()for i in range(4))
    paper.save(dest,compress_level=8)
    print(sha256(dest.read_bytes()).hexdigest(),dest.name)


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--celsius',type=Path,required=True)
    args=cli.parse_args()
    build(args.celsius,Path(__file__).with_name('EventRims.png'))
