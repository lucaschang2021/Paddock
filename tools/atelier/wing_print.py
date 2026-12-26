"""Decals in the local UV frames of the foils, endplates, boards and mirrors."""
from PIL import Image
from print_frame import Board, W, K
from wolf_print import wolf_print

CARBON='101116'
NAVY='101831'


def front(c):
    # One curved frame viewed head on. The trim flap occupies the first
    # 177 rows. The first flap occupies rows 160..356, main plane 340..607.
    b=Board(1536,608,CARBON)
    if c.id=='mercedes':
        half=wolf_print()
        for s in (-1,1):
            b.place(half,s*384,99,768,517,mirror=s<0)
            # Satin black field behind the two-line wing print. The eye at
            # the root is kept clear of the leading edge of the white type.
            b.poly('0b0d11',(s*292,291),(s*579,305),(s*620,149),(s*319,119),
                   (s*351,158),(s*302,197),(s*339,209))
            b.art('petronastext',s*456,244,233,49,W)
            b.art('syntium',s*453,178,228,57,W)
            b.line(c.trim,28,(s*684,57),(s*684,326))
            b.line('3b5253',6,(s*737,76),(s*737,278))
        b.box('101014',0,234,285,171,13)
    elif c.id=='ferrari':
        for s in (-1,1):
            # Keep the reading order on both halves of the middle element.
            b.art('hp',s*409,207,151,190)
            b.art('shell',s*416-157,36,79,88)
            b.art('vpower',s*416+46,33,279,82,W)
            b.art('raybanplain',s*426,-216,341,149,W)
    elif c.id=='mclaren':
        for s in (-1,1):
            b.poly(c.base,(s*185,-208),(s*299,-85),(s*624,-89),(s*761,-201),(s*545,-253),(s*244,-273))
            b.art('mastercard',s*438,212,198,147)
            b.art('arrow',s*461,48,281,66,W)
            b.art('oneflight',s*440,-177,245,65,K)
            b.art('greenetweed',s*236,190,116,56,W)
        b.art('mclaren',0,-267,174,52,W)
    elif c.id=='redbull':
        b.box(NAVY,0,0,1612,630)
        # The two halves of the keylined Red Bull wordmark sit either
        # side of the centre fixing. Preserve the original letterforms.
        from press import source
        ink=source('redbull')
        b.place(ink.crop((0,0,260,137)),-366,-94,623,306)
        b.place(ink.crop((260,0,520,137)),366,-94,623,306)
        for s in (-1,1):
            b.art('visa',s*426,218,365,124,W)
            b.line('173fa2',8,(s*276,89),(s*615,91))
    elif c.id=='aston_martin':
        for s in (-1,1):
            b.art('aramco',s*434,211,442,104,W)
            b.line(c.trim,6,(s*233,291),(s*694,291))
    elif c.id=='alpine':
        b.box(c.second,0,120,1615,474)
        for s in (-1,1):
            b.art('bwt',s*419,119,417,305,NAVY,0,W,8)
    elif c.id=='williams':
        for s in (-1,1):
            b.art('atlassian',s*401,210,118,123,W)
            b.art('atlword',s*444,28,431,64,W)
    elif c.id=='rb':
        b.box(W,0,117,1590,491)
        for s in (-1,1):
            b.art('hugo',s*431,212,359,111,'d11b2a')
            b.art('redplain',s*448,43,327,97,'d30b27')
    elif c.id=='haas':
        b.box(W,0,145,1590,358)
        for s in (-1,1):
            b.art('haas',s*423,207,379,116,c.trim)
            b.poly(c.trim,(s*650,104),(s*754,8),(s*721,-75),(s*537,-9))
    elif c.id=='audi':
        # Machined titanium on the upper element only. Both lower
        # profiles retain their dark chipped carbon leading edges.
        b.box(c.base,0,230,1592,189)
        for s in (-1,1):
            b.art('revolut',s*421,211,416,113,K)
    elif c.id=='cadillac':
        # The pale half and the carbon half change at the nose, as on
        # the two sides of the fin. Keep the lower plane unpainted.
        b.box(c.base,424,108,833,406)
        b.box(c.second,-399,108,808,406)
        b.box(c.second,0,-31,311,710)
    return b.finish()


def rear(c,back):
    key,bg,ink,width,height={
        'mercedes':('petronastext','08090b',W,1074,158),
        'ferrari':('hp','0c0e13',None,170,175),
        'mclaren':('okx',c.base,K,995,156),
        'redbull':('gate',NAVY,W,886,168),
        'aston_martin':('aramco','28bbd2',W,1092,155),
        'alpine':('bwt',c.second,NAVY,526,161),
        'williams':('atlword',K,W,1004,141),
        'rb':('tudor',W,K,256,165),
        'haas':('haas',W,c.trim,811,179),
        'audi':('rings','050508','ff1015',564,182),
        'cadillac':('cadword',c.base,K,1054,103)
    }[c.id]
    if back:
        if c.id=='mercedes':key,width,height='crowdword',1053,149
        if c.id=='ferrari':key,bg,ink,width,height='ibm','0c0e13',W,278,143
        if c.id=='williams':key,bg,ink,width,height='barclays','0755a2',W,933,154
        if c.id=='redbull':key,bg,width,height='oracle',K,1121,147
        if c.id=='mclaren':key,bg,ink,width,height='mclaren',K,W,592,153
        if c.id=='alpine':key,bg,ink,width,height='alpineword',K,W,779,172
        if c.id=='rb':key,bg,ink,width,height='cashapp',K,None,914,148
        if c.id=='audi':key,width,height,ink='revolut',793,124,W
    b=Board(1280,224,bg)
    if c.id=='rb' and back:
        from press import source
        ink=source('cashapp')
        b.place(ink.crop((0,0,78,75)),-424,0,159,153)
        b.place(source('cashapp',W).crop((78,0,320,75)),119,1,833,191)
    elif c.id=='mclaren' and back:
        from press import source
        # Select just the logotype, with no detached speedmark.
        from scipy.ndimage import label
        import numpy as np
        letters=source(key,ink).copy()
        ids,_=label(np.asarray(letters.getchannel('A'))>8,np.ones((3,3)))
        tails=set(ids[40,:])
        mask=np.isin(ids,list(tails-{0}))
        letters.putalpha(Image.fromarray(np.asarray(letters.getchannel('A'))*mask))
        b.place(letters.crop(letters.getbbox()),0,0,width,height)
    elif c.id=='ferrari' and back:
        b.box('194b9f',0,0,411,252)
        b.art(key,0,14,width,height,ink)
    elif c.id=='ferrari' and not back:
        for s in (-1,1):
            b.art(key,s*369,0,width,height,ink)
    elif c.id=='rb':
        from press import source
        # The printed shield and word are extracted from the same mark.
        src=source('tudor')
        for s in (-1,1):
            b.place(src.crop((124,0,196,97)),s*444,0,129,170)
        b.place(src.crop((0,111,320,172)),0,-1,656,124)
    elif c.id=='mclaren' and not back:
        for x in (-414,0,414):
            b.art('okx',x,0,366,126,K)
    elif c.id=='mercedes' and not back:
        b.art(key,0,0,width,height,ink)
        for s in (-1,1):
            b.box(c.trim,s*584,0,32,278)
    else:
        b.art(key,0,0,width,height,ink)
    return b.finish()


def halo(c):
    key,bg,ink={
        'mercedes':('crowdstrike',K,W),'ferrari':('dxc',K,W),
        'mclaren':('okx',K,W),'redbull':('oracle',NAVY,W),
        'aston_martin':('aston',c.base,W),'alpine':('bwt',c.second,NAVY),
        'williams':('airia',K,W),'rb':('xmtrading',K,W),
        'haas':('orion',W,K),'audi':('gillette',c.base,K),
        'cadillac':('ifs',c.base,K)
    }[c.id]
    b=Board(1280,192,bg)
    for s in (-1,1):
        if c.id=='mercedes':
            b.art(key,s*214,-18,248,96,ink)
            b.art('bonvoy',s*553,42,133,97,ink,angle=180)
        elif c.id=='audi':
            b.art('gillette',s*214,-9,216,90,K)
        elif c.id=='redbull':
            b.art('damac',s*301,1,252,88,W)
        elif c.id=='aston_martin':
            b.art('breitling',s*306,0,336,86,W)
        elif c.id=='cadillac':
            if s<0:
                b.box(K,-320,0,640,212)
            continue
        elif c.id=='williams':
            b.art('airia',s*208,0,189,94,W)
            b.art('keeper',s*426,0,172,59,W)
        else:
            width=340 if c.id not in ('alpine','rb') else 269
            b.art(key,s*351,0,width,113,ink)
    if c.id=='mercedes':
        b.art('benz',0,33,48,90,W)
        b.line(c.trim,22,(-129,-65),(129,-65))
    elif c.id=='ferrari':
        b.art('hp',0,0,127,146)
    elif c.id=='mclaren':
        b.art('mastercard',0,0,97,96)
    elif c.id=='rb':
        b.art('redplain',0,0,142,87,W)
    elif c.id=='aston_martin':
        b.art('wings',0,0,177,76,W)
    elif c.id=='audi':
        b.art('revolutr',0,-18,43,97,K)
    elif c.id=='haas':
        b.art('singha',0,0,114,134,K)
    return b.finish()


def mirror(c):
    # One signed UV frame per side. Top-only marks are turned through 90
    # degrees around the transverse axis by circuitInk, never printed twice.
    key,bg,ink,width,height={
        'mercedes':('petronastext',K,W,399,30),
        'ferrari':('zyn',c.base,W,306,52),
        'mclaren':('allwyn',K,W,432,54),
        'redbull':('visa',CARBON,W,368,71),
        'aston_martin':('boss','005950',W,389,51),
        'alpine':('cato',CARBON,W,363,61),
        'williams':('barclays','0755a2',W,421,40),
        'rb':('hahnair',K,W,426,45),
        'haas':('vellamo',K,W,393,27),
        'audi':('revolut',c.base,K,347,46),
        'cadillac':('ifs',K,W,271,48)
    }[c.id]
    b=Board(752,112,bg)
    b.art(key,0,0,width,height,ink)
    return b.finish()


def front_panel(c,back,*,prior_mark=False):
    bg={'alpine':c.second,'rb':W,'haas':W,'mclaren':K}.get(c.id,CARBON)
    b=Board(656,360,bg,back=back)
    side=-1 if back else 1
    if c.id=='mercedes':
        b.art('iwc',-96,19,223,76,W)
        # Keep each trademark's reading order on both endplates.
        b.art('ms',-33+39*side,-76,205,39,W)
        b.badge('windows',-33-97*side,-76,48)
        b.line(c.trim,7,(-308,-147),(314,-131))
    elif c.id=='ferrari':
        b.art('uc',-78-125*side,-24,62,61,edge=W,stroke=3)
        b.art('unicredit',-78+43*side,-24,237,54,W)
    elif c.id=='mclaren':
        b.poly(c.base,(-288,115),(-202,133),(-69,143),(295,-1),
               (243,-116),(-31,-103),(-203,63))
        b.art('workday',98,-43,196,81,K)
    elif c.id=='redbull':
        b.box(NAVY,0,-57,733,316)
        b.art('mobil',-111,28,264,77,W)
        # Red annulus in the O of Mobil on the blue piece.
        b.oval('e91930',-111-15*side,18,58,54,14)
        # The small red device directly below Mobil is the winged horse,
        # distinct from the two bulls across the rolled nose.
        if prior_mark:
            b.art('bull',-144,-63,152,61,'de121b',mirror=back)
        else:
            b.art('pegasus',-148,-61,141,88,'e01921',mirror=back)
    elif c.id=='aston_martin':
        # The wordmark is on the nose. The outer carbon edge borders
        # a continuous green plate, interrupted by the outwash vane.
        b.poly(c.base,(-322,-129),(-319,174),(328,162),(328,-112),(83,-126))
    elif c.id=='alpine':
        b.line(NAVY,7,(-301,-148),(228,-128))
    elif c.id=='williams':
        from press import source
        b.art('betway',-61,-16,248,67,W)
        # Only the wordmark sits between the separator and the foot.
        b.place(source('jackpot',W).crop((0,15,320,53)),-91,-81,330,41,3)
    elif c.id=='rb':
        # The endplate uses the wordmark alone. The green Cash App
        # tile remains in the full combination on the sidepod.
        from press import source
        b.poly('1c2b62',(-378,194),(348,194),(354,26),(191,55),
               (64,74),(-114,83),(-242,76),(-378,66))
        b.poly(CARBON,(-367,-172),(-368,-73),(-193,-73),(-158,-164))
        b.place(source('cashapp').crop((94,14,320,68)),-61,-8,383,78)
    elif c.id=='haas':
        b.poly(c.trim,(-320,159),(316,179),(313,118),(61,121),(-114,102))
        b.poly(K,(-326,-183),(-188,-175),(-316,53),(-342,42))
        b.poly(c.trim,(-327,-174),(-202,-153),(-320,2),(-342,18))
        b.art('haastooling',15,-59,365,89,c.trim)
    elif c.id=='audi':
        b.art('visit',-132,-33,291,134,W)
        b.line(c.trim,7,(-263,-157),(293,-152))
    elif c.id=='cadillac':
        # Black carbon in the test configuration. A short bright
        # flange belongs to the external winglet, not to a badge.
        b.line('34363c',3,(155,-102),(281,-107))
    return b.finish()


def wake(c):
    """Side plate prints in the local frame of each vane's broad face."""
    from press import source
    b=Board(840,320,'0d0d11')
    # 920 x 420 mm. Opposite-hand faces change sign in the shader about
    # their own print centres, rather than about one common board centre.
    def logo(key,y,w,h,ink=W,*,x=0,cut=None,angle=0):
        plate=source(key,ink)
        if cut is not None:
            plate=plate.crop((cut[0],0,cut[1],plate.height))
        b.place(plate,x*840/920,(y-282)*320/420,w*840/920,h*320/420,angle)
    if c.id=='mercedes':
        logo('signify',273,316,78,angle=-1)
    elif c.id=='ferrari':
        logo('ambipar',161,266,54)
    elif c.id=='mclaren':
        logo('speedmark',289,176,95,c.base)
    elif c.id=='redbull':
        logo('hardrock',385,132,83)
    elif c.id=='aston_martin':
        logo('cognizant',254,358,61,cut=(76,320))
        logo('circle8',328,165,41)
    elif c.id=='alpine':
        logo('avature',261,255,41)
    elif c.id=='williams':
        logo('keeper',265,419,86)
        logo('keeper',265,99,86,'e88711',x=-160,cut=(0,76))
    elif c.id=='rb':
        logo('octave',281,177,33,x=-6,cut=(49,320))
        logo('octave',310,61,54,x=-96,cut=(0,53))
        logo('yugo',336,101,101,None,x=224)
    elif c.id=='haas':
        logo('zoomex',294,310,61)
    elif c.id=='audi':
        logo('ninjaone',297,333,76)
    elif c.id=='cadillac':
        b.text('BEST ENJOYED',0,7,206,22,W,'n')
        b.text('RESPONSIBLY',0,-25,211,27,W,'n')
        logo('twg',220,82,38,x=-361)
    return b.finish()
