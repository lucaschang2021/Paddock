"""Arch transfers developed in chassis coordinates, distances in mm.

The frontal die and lateral film have independent curvature and ink.
The last number in each spine row is the maximum fit error (mm) at
the sampled centreline stations. Colours and registration are inferred
from photographs, not factory paint codes.
"""
from pathlib import Path
from forebody_rail_grid import CODES,plates

DIE=Path(__file__).with_name('BrowPrint.png')
CELL=336
WIDTH=636
POCKET=(1290,2756,212,78)
GAP=88

# Windward X datum and a fourth degree height fit along the outer arc.
SPINE={
    'W17':      (535.667,(0.824390,0.019252,-0.133073,-2.142053,4.198916),1.03),
    'SF-26':    (552.737,(0.841560,0.033437,-0.489074,-0.407754,1.688452),0.56),
    'MCL40':    (567.667,(0.847271,-0.029796,0.531382,-3.441145,4.284440),0.24),
    'RB22':     (629.597,(0.841219,-0.023361,0.389440,-2.914449,3.600694),0.19),
    'AMR26':    (675.437,(0.861313,-0.010591,0.175390,-2.356441,3.309310),0.25),
    'A526':     (582.977,(0.801942,-0.052768,0.785395,-4.556565,5.469402),0.58),
    'FW48':     (621.877,(0.841414,-0.017380,0.320778,-2.781987,3.693247),0.14),
    'VCARB-03': (587.797,(0.853203,-0.032326,0.562940,-3.701547,4.638586),0.26),
    'VF-26':    (589.997,(0.832508,-0.011725,0.185597,-2.092206,2.681985),0.07),
    'R26':      (637.857,(0.854569,-0.026520,0.426726,-2.998832,3.638104),0.23),
    'MAC-26':   (514.577,(0.856153,0.023070,-0.378227,-0.888884,2.309909),0.53),
}

# Artwork, developed extent, height above rail, slope and tint.
FRONT={
    'W17':     ('benz',         82.,32.,  6.,.123,'d1d4dc'),
    'SF-26':   ('hp',           106.,40., 15.,.221,None),
    'MCL40':   ('mastercard',  116.,43., 13.,.173,None),
    'AMR26':   ('wings',       105.,14.5,11.,.143,'f2f4ee'),
    'A526':    ('stripes',      77.,34., 10.,.196,'57172d'),
    'FW48':    ('atlassian',    60.,44.,  9.,.146,'f0f0f0'),
    'VCARB-03':('redpair',      93.,35., 11.,.12,'f6f5f2'),
    'VF-26':   ('singha',       66.,38.,  9.,.12,'353639'),
    'R26':     ('revolutr',     51.,56.,  4.,.16,'0b0b0e'),
}

# Name, centre along the bow, height bias, width and height, ink.
SIDE={
    'W17':     ('crowdstrike',193.,1.9,184.,28.8,'f2f2ef'),
    'RB22':    ('damac',      185.,1.2,112.,19.5,'f5f3f1'),
    'AMR26':   ('breitling',  186.,2.0,158.,24.0,'e9edea'),
    'FW48':    ('airia',      158.,2.5, 85.,24.0,'eeeeee'),
    'VCARB-03':('xmtrading',  192.,2.5,132.,18.0,'ecebe8'),
    'VF-26':   ('orion180',   224.,1.6,106.,14.5,None),
    'R26':     ('gillette',   189.,1.0,104.,22.0,'0e0e12'),
}
# Distal pair occupies the otherwise clear centre cell on the RB22.
DISTAL={'RB22':('visa',342.,1.5,96.,30.,'f6f5f3')}

# Local blend out of the new film, measured rearward from each rail tip.
EDGE=dict(zip(CODES,(209.,50.,70.,417.,210.,85.,177.,170.,210.,175.,227.),strict=True))


# Post transfers. Vehicle X (forward distance), Z and size in millimetres,
# track sheet crop and its location in unused lateral cells of the bench
# sheet. The masks are sampled from the same impression for both renderers.
POST={
    'W17': ('nu',        804.,695.,88.,47., (1561,2971,100,66),('A526',118),'e2e4e8'),
    'A526':('oak',       779.5,703.,62.,52., (2072,2984,100,80),('A526',  6),'100d14'),
    'AMR26': ('nexgen',  888.,740.,80.,39., (2722,2984,180,80),('A526',230),'e7e9e6'),
    'AMR26-R':('valvoline',916.,684.,114.,25.,(2072,2984,354,80),('SF-26',  6),'eeefed'),
    'AMR26-L':('aramco', 916.,684., 95.,26.,(2442,2984,250,80),('SF-26',368),'eeefed'),
}


def post_ids(code):
    return [k for k in POST if k==code or k in (code+'-L',code+'-R')]


def post_mask(die):
    # The race sheet is printed over #0c0c10. Treat this black as
    # transparent, using exactly the ramp that the mobile shader uses.
    def ramp(r):
        t=max(0.,min(1.,(r/255.-.088)/(.785-.088)))
        return round(255.*t*t*(3.-2.*t))
    return die.getchannel('R').point([ramp(i)for i in range(256)])


def post_master(code):
    from PIL import Image
    from track_marks import cheek,post_strip,GRID
    car,=[c for c in GRID if code in post_ids(c.code.replace(' ','-'))]
    _,_,_,_,_,(x,y,w,h),_,shade=POST[code]
    if code=='W17':
        plate=cheek(car)
        x-=1548
        y-=2944
    else:
        plate=post_strip(car)
        x-=2072
        y-=2984
    assert 0<=x<=plate.width-w and 0<=y<=plate.height-h
    die=plate.crop((x,y,x+w,y+h))
    image=Image.new('RGBA',die.size,'#'+shade)
    image.putalpha(post_mask(die))
    return image


def post_box(code):
    (_,_,w,h),(host,x)=POST[code][5:7]
    assert host not in SIDE and 0<x<WIDTH-w and h<=80
    return x,CELL*CODES.index(host)+245,w,h


# Driver-facing upper rail on the 11 February AMR26. The circuit sheet
# has an independent green channel behind its monochrome post transfers.
# The opposite face keeps the outer livery and its separate UVs.
DRIVER=(0,CELL*CODES.index('MAC-26')+245,636,80)
DRIVER_TILE=(2072,2984,636,80)


def driver_strip():
    from print_frame import Board,W
    b=Board(636,80,aa=4)
    b.art('aston',0,20,72,13,W)
    # The small, angular word below the marque is drawn from the view
    # looking down at the driver's side of the hoop (Bahrain 16).
    outlines={'V':[((-6,6),(0,-6),(6,6))],
              'A':[((-6,-6),(0,6),(6,-6)),((-3,-1),(3,-1))],
              'L':[((-4.5,6),(-4.5,-6),(5.5,-6))],
              'H':[((-5.5,6),(-5.5,-6)),((5.5,6),(5.5,-6)),((-5.5,0),(5.5,0))]}
    for i,ch in enumerate('VALHALLA'):
        x=(i-3.5)*15.3
        for path in outlines[ch]:
            b.line(W,2.4,*[(x+p+.115*q,-7+2.13*q)for p,q in path])
    b.art('valvolineicon',-191,0,32,34,W)
    b.art('valvoline',-125,0,93,26,W)
    b.art('aramco',143,0,119,29,W)
    b.art('boss',-270,0,66,28,W)
    b.art('cognizant',263,0,99,28,W)
    return b.finish()


def arch_mark():
    # A526. Resolve the outline and the slanted strokes common to
    # Bahrain 10 and GP 4. Leave illegible characters off the plate.
    from print_frame import Board
    b=Board(636,234,sx=3.,aa=2)
    dye=FRONT['A526'][-1]
    b.box(dye,0,0,198,65,4,stroke=2.51)
    for sign in (-1,1):
        for i in range(12):
            z=sign*(21.+i*6.25)
            b.line(dye,3.28,(z-6.,23.),(z+4.,max(-23.,11.-3.45*i)))
        b.line(dye,1.6,(sign*19.,-11.),(sign*28.,-18.),(sign*43.,-16.))
        b.line(dye,4.0,(sign*12.,12.),(sign*3.,-1.),(sign*7.,-17.))
        for u in (27.,54.,79.):b.oval(dye,sign*u,29.,3.5,2.)
    return b.finish()


def badge(code):
    from print_frame import Board
    if code=='A526':return arch_mark()
    b=Board(636,234,sx=3.,aa=2)
    if code in FRONT:
        name,*_,ink=FRONT[code]
        if code=='FW48':
            b.art(name,0,9.,181.,47.,ink)
            b.art('atlword',0,-24.,201.,12.,ink)
        else:b.art(name,0,0,204.,72.,ink)
    elif code in DISTAL:
        name,*_,ink=DISTAL[code]
        b.art(name,0,0,204.,72.,ink)
    return b.finish()


def panel(code):
    from print_frame import Board
    b=Board(WIDTH,90,aa=2)
    if code in SIDE:
        name,*_,tint=SIDE[code]
        # A little transparent bleed protects the edges at oblique angles.
        if code=='W17':
            b.art('falcon',-275.,0.,77.,83.,tint)
            b.art('crowdword',40.,0.,541.,50.,tint)
        elif code=='AMR26':
            # The single-line transfer omits the stacked wordmark's B.
            # Use its actual silhouette in front of the BREITLING word.
            import os
            from PIL import Image
            from hashlib import sha256
            p=Path(os.environ['ATELIER_MARKS'])/'supp-breitling.art.png'
            assert sha256(p.read_bytes()).hexdigest()=='d3bb270ac7594bb32d1bcb27208b2c3362a00c02499e193f9a3f1d6e09b004fa'
            with Image.open(p)as art:
                assert art.size==(718,308)
                mark=art.crop((318,56,391,132)).getchannel('A')
            emblem=Image.new('RGBA',mark.size,'#'+tint)
            emblem.putalpha(mark)
            b.place(emblem,-280.,0.,64.,83.)
            b.art(name,40.,0.,539.,58.,tint)
        else:b.art(name,0,0,624.,84.,tint)
    return b.finish()


def artwork():
    from PIL import Image
    canvas=Image.new('RGBA',(WIDTH,CELL*len(CODES)))
    for n,code in enumerate(CODES):
        canvas.paste(badge(code),(0,CELL*n))
        canvas.paste(panel(code),(0,CELL*n+240))
    for code in POST:
        x,y,_,_=post_box(code)
        canvas.paste(post_master(code),(x,y))
    canvas.paste(driver_strip(),DRIVER[:2])
    return canvas


def tables(code):
    if code=='W17':
        return (1514.,2810.,248.,96.),0
    row,=[r for r in plates(code)if r[0]==SIDE[code][0]]
    return row[-2:]


def print_front(sheet,code):
    """Reuse the central Halo pocket. Keep the tyre coverage intact."""
    from PIL import Image
    u,v,w,h=POCKET
    # Transfer the exact same raster as in the Cycles node group.
    n=CODES.index(code)*CELL
    with Image.open(DIE)as master:
        image=master.crop((0,n,WIDTH,n+234)).resize((w,h),Image.Resampling.LANCZOS)
    colour=Image.new('RGB',(w,h))
    colour.paste(image,mask=image.getchannel('A'))
    sheet.paste(colour,(u,v))
    sheet.paste(image.getchannel('A').convert('RGB'),(u,v+GAP))
    if code=='AMR26':
        x,y,a,b=DRIVER
        with Image.open(DIE)as master:
            glyphs=master.crop((x,y,x+a,y+b)).getchannel('A')
        x,y,w,h=DRIVER_TILE
        assert (w,h)==glyphs.size
        red,_,blue,alpha=sheet.crop((x,y,x+w,y+h)).split()
        sheet.paste(Image.merge('RGBA',(red,glyphs,blue,alpha)),(x,y))
    if code not in SIDE:return
    (x,y,a,b),dy=tables(code)
    x,y,a,b=map(int,(x,y,a,b))
    with Image.open(DIE)as master:
        side=master.crop((0,n+240,WIDTH,n+330)).resize((a,b),Image.Resampling.LANCZOS)
    mask=side.getchannel('A')
    if dy:
        back=Image.new('RGB',(a,b))
        back.paste(side,mask=mask)
        sheet.paste(back,(x,y))
    sheet.paste(mask.convert('RGB'),(x,y+dy))


if __name__=='__main__':
    import io,sys
    from PIL import Image
    from hashlib import sha256
    data=artwork()
    assert data.size==(636,3696) and __debug__
    for i,code in enumerate(CODES):
        a=data.crop((0,i*CELL,WIDTH,i*CELL+234))
        b=data.crop((0,i*CELL+240,WIDTH,i*CELL+330))
        assert bool(a.getbbox())==(code in FRONT or code in DISTAL)
        assert bool(b.getbbox())==(code in SIDE or code=='MAC-26' or any(code==row[6][0] for row in POST.values()))
    packet=io.BytesIO()
    data.save(packet,'PNG',compress_level=8)
    raw=packet.getvalue()
    if '--write'in sys.argv:
        assert not DIE.is_symlink()
        if DIE.exists():
            assert len(sys.argv)==3 and sha256(DIE.read_bytes()).hexdigest()==sys.argv[2]
        p=DIE.with_suffix('.pending')
        with p.open('xb')as handle:handle.write(raw)
        with Image.open(p)as check:assert check.tobytes()==data.tobytes()
        p.replace(DIE)
    assert DIE.read_bytes()==raw
    print(DIE.name,len(raw),sha256(raw).hexdigest())
