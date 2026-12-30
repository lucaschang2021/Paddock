"""Press formes for the small marks on the safety hoop.

Prepare once from the official monochrome masters. The resulting atlas is
shared by the Blender library and the on-device plate builder. Neither
consumer downloads anything or needs the station photographs.
"""
from pathlib import Path
from hashlib import sha256
import os

BASE=Path(__file__).resolve().parent
SIZE=(1120,464)
BOXES={'okta':(10,12,301,121),'iron':(322,24,1110,102),
       'hyatt':(10,138,1106,234),'yugocom':(10,250,586,373),
       'keeperGold':(612,250,1102,365),'orion180':(10,386,548,450),
       'sainz':(576,385,1010,454)}
FILES={'hyatt':('https://www.audif1.com/cms/api/media/file/audif1_2026_june_partner_worldofhyatt_logo_teaser_01.png',
                'a07710a12fb171dc0a78ddc7913e4fd468b0b741dfa841857f0f61684fa7d8cc'),
       'oktafoil':('https://images.ctfassets.net/gy95mqeyjg28/1Ddoo1vBJmhk2h814vpKyN/dc350eac56e3429d53914632f25a212f/Okta-Blk-320x180.png',
                '7ac6523d175fc40900832c7e7b6d2f6101e717632138e3995641108fd29e3a94'),
       'iron':('https://images.ctfassets.net/gy95mqeyjg28/2dzA8Xd5aRv3Ael1xm1adU/c4351374eb1af413f19315e26da40c3f/IronMountain-320x180_v2.png',
                '3b74a745aacfae9302bb08f3cce8d4e4ef8390db7bada7d756f2877374a55307')}
RECORDS={'okta':'oktafoil','iron':'iron','hyatt':'hyatt','yugocom':'yugo',
         'keeperGold':'keeper','orion180':'orion','sainz':'sainz'}


def burn():
    import json
    from PIL import Image,ImageDraw,ImageChops,ImageOps
    folder=Path(os.environ['ATELIER_MARKS'])
    images={}
    for key,(_,sig)in FILES.items():
        here=folder/('rail-'+key+'.art')
        assert sha256(here.read_bytes()).hexdigest()==sig
        images[key]=Image.open(here).convert('RGBA')
    circuit=BASE/'CircuitPrint.png'
    assert sha256(circuit.read_bytes()).hexdigest()=='20b9ba3cdcded10f1311f1c52ae3c56548766ae45838cac828b5ea1fdff5c468'
    book=json.loads((BASE/'impressions.json').read_bytes())
    with Image.open(circuit)as im:
        for alias in ('yugo','keeper','orion'):
            images[alias]=im.crop(book[alias]['box']).convert('RGBA')
    plate=Image.new('RGBA',SIZE)
    def print_at(code,img):
        u,v,x,y=BOXES[code]
        plate.alpha_composite(img.resize((x-u,y-v),Image.Resampling.LANCZOS),(u,v))
    def alpha(art,rect,shade='#ffffff'):
        mask=images[art].crop(rect).getchannel('A')
        mask=mask.crop(mask.getbbox())
        piece=Image.new('RGBA',mask.size,shade)
        piece.putalpha(mask)
        return piece
    print_at('okta',alpha('oktafoil',(131,34,312,143)))
    # Trackside wordmarks are horizontal, unlike the two lines of the
    # stationery lockup. Retain the supplier's actual letter outlines.
    iron=Image.new('RGBA',(469,46))
    peak=alpha('iron',(6,44,110,139))
    # The mountain mark is a single light ink on the exposed twill.
    iron.alpha_composite(peak.resize((54,44),Image.Resampling.LANCZOS),(0,1))
    for rect,x,w in [((111,52,222,94),70,120),((111,95,297,138),203,266)]:
        p=alpha('iron',rect).resize((w,36),Image.Resampling.LANCZOS)
        iron.alpha_composite(p,(x,7))
    print_at('iron',iron)
    hyatt=Image.new('RGBA',(730,64))
    for rect,x,y,w,h in [((86,40,313,81),0,6,359,52),((86,85,313,142),396,0,334,64)]:
        t=alpha('hyatt',rect).resize((w,h),Image.Resampling.LANCZOS)
        hyatt.alpha_composite(t,(x,y))
    print_at('hyatt',hyatt)
    # Extract the original counter shapes from the circular reverse.
    # Only the round-ended domain suffix is drawn from the side survey.
    y=images['yugo'].crop((13,51,121,101))
    neg=ImageChops.multiply(y.getchannel('A'),ImageOps.invert(y.getchannel('R')))
    neg=neg.point(lambda a:0 if a<12 else min(255,round((a-12)*1.08)))
    neg=neg.crop(neg.getbbox())
    letter=Image.new('RGBA',neg.size,'#ffffff')
    letter.putalpha(neg)
    url=Image.new('RGBA',(782,166))
    url.alpha_composite(letter.resize((397,164),Image.Resampling.LANCZOS))
    pen=ImageDraw.Draw(url)
    def circle(x,y,r):pen.ellipse((x-r,y-r,x+r,y+r),fill='white')
    circle(421,75,15)
    pen.arc((450,3,535,88),39,321,fill='white',width=18)
    circle(520,25,8);circle(520,66,8)
    pen.ellipse((542,3,627,88),outline='white',width=18)
    for x in (648,709):
        pen.arc((x-9,3,x+70,78),180,360,fill='white',width=18)
        for i in (x,x+61):
            pen.line([(i,39),(i,80)],fill='white',width=18)
            circle(i,80,8)
    print_at('yugocom',url)
    k=images['keeper']
    mark=Image.new('RGBA',(76,75),'#e6a83d')
    mark.putalpha(k.getchannel('A').crop((0,0,76,75)))
    k.paste(mark,(0,0))
    print_at('keeperGold',k)
    print_at('orion180',images['orion'].crop((0,45,320,83)))
    # Bahrain number 55. The patch sits on the flat black rear tab.
    from print_frame import Board
    tab=Board(434,69,aa=3)
    tab.box('cc2433',-147,0,134,67,5)
    tab.box('ffc34a',-147,0,134,34)
    tab.oval('b83037',-165,0,11,16)
    tab.text('Sainz',82,-1,255,65,col='e8e6e3',style='small')
    print_at('sainz',tab.finish())
    for code,region in BOXES.items():
        assert plate.crop(region).getchannel('A').getbbox()
    dest=BASE/'BridgePrint.png'
    assert not dest.is_symlink()
    plate.save(dest,compress_level=9)
    print(dest.name,dest.stat().st_size,sha256(dest.read_bytes()).hexdigest())


if __name__=='__main__':burn()
