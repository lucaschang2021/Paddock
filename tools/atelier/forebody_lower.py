"""Front floor structure under the re-lofted tub. Units mm.

The side references constrain outline and separation, not hidden depth.
The bib stays at the original reference plane. All parts retain their
original topology and local axes (shared by the studio and on-car mesh).
"""
import numpy as np
from geometry import Assembly
from forebody_mould import edition

# Fairing runout along the original shaft, measured as absolute transverse
# displacement. Keep the connection inside the sleeve, off the outer wall.
EXTENSION={
    'mercedes':47.,'ferrari':52.,'mclaren':61.,'redbull':43.,
    'aston_martin':40.,'alpine':48.,'williams':52.,'rb':47.,
    'haas':42.,'audi':46.,'cadillac':54.,
}


FORELEG={
    'mercedes':37.,'ferrari':19.,'mclaren':31.,'redbull':19.,
    'aston_martin':0.,'alpine':51.,'williams':39.,'rb':28.,
    'haas':18.,'audi':18.,'cadillac':29.,
}

# Trailing extent, first break and foot of the two leaves carried by
# the brake shroud. Wheel, angle of steering and pivot remain untouched.
HEEL={
    'mclaren':(366,142,336,110),
    'redbull':(369,119,322,86),
    'aston_martin':(299,147,255,99),
    'cadillac':(424,154,317,87),
}


def heel(car,stock):
    if edition()!='volume' or car.id not in HEEL:return stock
    return HEEL[car.id]+stock[4:]


def socket(c,piece,p,q):
    if edition()!='volume':return p
    net,steps,around=piece.data
    assert piece.name in ('Rocker fairing','Wishbone root fairing')
    distance=(EXTENSION if piece.name=='Rocker fairing' else FORELEG)[c.id]
    if not distance:return p
    v=np.asarray(q,float)-p
    offset=v*(distance/abs(v[2]))
    # Fan out from the buried anchor and turn the recess onto the
    # unchanged axis. The last three rings move with the end face.
    spill=(0.,.13,.31,.52,.73,.90,.99,1.,1.,1.) if len(net)==10 else (0.,.35,.81,1.,1.,1.)
    piece.data=(net+np.asarray(spill)[:,None,None]*offset,steps,around)
    return p+offset


def boards(c,plates):
    """The far side is visible through the gap above the bib."""
    if edition()!='volume':return plates
    if c.id=='mercedes':
        guides=(((651,109,155),(667,107,155)),
                ((651,158,204),(667,158,205)),
                ((657,217,298),(678,214,335)))
    elif c.id=='redbull':
        guides=(((651,115,207),(684,110,208)),
                ((653,221,274),(691,219,282)),
                ((665,297,398),(714,292,475)))
    elif c.id=='rb':
        # On the near-vertical return the step rolls back before entering
        # the outer rail. Leave the rear mounting studs fixed.
        return (plates[0],((c.front+695,113,382),(c.front+714,114,394),*plates[1][2:]))
    else:return plates
    return tuple(tuple((c.front+x,y,t) for x,y,t in new)+old[2:]
                 for old,new in zip(plates,guides,strict=True))


# Aft stations of the broad web stay fixed. The forward shoulder,
# throat and small flange are independent on each constructor.
# Front station, broadest station height, rise, crown, half breadth.
WEB={
    'ferrari': (489,274,305,302,49),
    'alpine':  (432,266,296,287,44),
    'williams':(429,244,293,294,42),
    'haas':    (444,270,298,299,48),
    'audi':    (442,265,294,298,43),
    'cadillac':(450,251,286,290,38),
}
# Foot and upper pickup X from XF, radius, upper shoulder height.
TIE={
    'mercedes':(492,489,6.9,215),
    'mclaren':(482,470,5.8,224),
    'redbull':(475,474,5.7,217),
    'aston_martin':(441,438,6.6,222),
}


def fit(c,parts):
    from track_floor import BIB
    def one(name):
        [item]=[p for p in parts if p.name==name]
        return item

    def transfer(a):
        # Topology, coatings, group and the shape axes survive the
        # transplant. Multiple fixing studs occur in assembly order.
        seen={}
        for fresh in a.pieces:
            name=fresh.name
            n=seen.get(name,0)
            old=[p for p in parts if p.name==name][n]
            assert old.kind==fresh.kind and old.material==fresh.material
            assert old.data[0].shape==fresh.data[0].shape
            if old.kind=='skin':assert old.data[1:]==fresh.data[1:]
            else:assert old.data[-1]==fresh.data[-1]
            old.data=fresh.data
            seen[name]=n+1

    if c.id=='mercedes':
        # Retain both second-element feet. Tuck each cap into the
        # narrower shoulder without disturbing the wing or seat heights.
        for p in parts:
            if p.name=='Nose pylon':
                s=np.sign(p.data[0][-1,0,2])
                p.data[0][-3:,:,2]-=s*np.array([.36,1.8,3.])[:,None]
    if c.id=='ferrari':
        # The trim ring follows the shortened stand. Seat it above the
        # wing surface with a clear lip even on the 1/8 mm grid.
        for p in parts:
            if p.name=='Pylon shoe return':p.data[0][:,:,1]+=1.32
    if c.id in ('mercedes','ferrari','redbull','rb','alpine'):
        # Retain the rolled lower corner and keep the forward tip round.
        net=one('Split bib').data[0]
        heights={
            'mercedes':(47,47,45,44.7,46,75,81),
            'ferrari': (48,53,57,57,61,79,81),
            'alpine':  (48,54,61,63,76,80,81),
            'redbull': (48,54,63,65,78,82,81),
            'rb':      (48,55,63,68,80,82,81),
        }[c.id]
        for ring,h in zip(net,heights,strict=True):
            inset=ring[:,1]>=44
            ring[inset,1]+=h+.9-ring[:,1].max()

    if c.id=='rb':
        # Two distinct vanes with clear air between. Shift the shoe,
        # retention pins and the trailing return with the vanes.
        for name in ('Front floor tie','Front floor tie foot'):
            grid=one(name).data[0]
            x=grid[:,:,0]
            axis=x.mean(axis=1,keepdims=True)
            x+=35.5+.30*(x-axis)
        vane=one('Bib root').data[0]
        vane[:,:,0]+=np.array([44.,42.,39.,33.,29.,26.,19.])[:,None]
        vane[-1,:,1]=286.
        one('Bib trailing fillet').data[0][:,:,0]+=np.array([33.,16.,4.,0.])[:,None]
        for stud,dx in zip((p for p in parts if p.name=='Bib fastening'),(35.5,42.),strict=True):
            for tip in stud.data[:2]:tip[0]+=dx
        return

    a=Assembly()
    xf=c.front
    if c.id in TIE:
        foot,top,r,shoulder=TIE[c.id]
        def pt(y):
            return (xf+foot+(top-foot)*(y-52.)/(shoulder+38.-52.),y,0.)
        a.rod('Front floor tie',0,pt(48),pt(shoulder+45),r,r*1.07,n=14)
        a.rod('Front floor tie foot',0,pt(40 if c.id=='mercedes' else 46),pt(77),r*2.34,r*1.68,n=16)
        a.rod('Tie fork',0,pt(shoulder),pt(shoulder+51),r*1.09,r*3.14,n=16)
        for at in (75,shoulder+3):
            a.rod('Tie swage',7,pt(at),pt(at+8),r+1.6,r+1.4,n=14)
        # The W17 has a thin dark bridge between the lower fastener
        # and the forward return, with daylight below it. Keep a single
        # closed web, turning the bridge back into the skin at the heel.
        if c.id=='mercedes':
            rows=[(484,82,102,6),(502,81,108,11),(635,80,108,13),
                  (764,80,100,15),(782,45,305,29),(821,45,297,42),
                  (885,45,155,59),(906,45,113,70)]
        elif c.id=='redbull':
            rows=[(654,56,83,10),(662,54,128,16),(679,55,235,31),
                  (713,57,253,42),(761,61,284,53),(833,62,249,70),
                  (881,64,159,80),(906,68,113,88)]
        else:
            # The short aft rib must reach the tub instead of hanging
            # from the foot alone after the new upper shoe is seated.
            root=one('Bib root').data[0]
            for i,h in zip((2,3,4,5),(188.,250.,294.,255.)):
                r0=root[i,:,1]
                r0[:]=r0.min()+(r0-r0.min())*(h-r0.min())/np.ptp(r0)
            rows=None
        if rows is not None:
            a.loft('Bib root',0,[(x+xf,*rest) for x,*rest in rows],.41,20,steps=5)
    else:
        origin,span,*_=BIB[c.id]
        start,lo,mid,peak,w=WEB[c.id]
        reach=origin+span-start
        lead=xf+start
        rows=[(lead,54,lo-24,10),(lead+4,52,lo,16),
              (lead+.096*reach,54,mid-8,25),(lead+.243*reach,56,mid+3,32),
              (lead+.52*reach,58,peak,w),(lead+.747*reach,60,peak-39,w+17),
              (lead+.914*reach,62,159,w+27),(lead+reach,63,113,w+35)]
        if c.id in ('ferrari','alpine'):
            toe_heights=(54,54,57,89,96,73,55,56) if c.id=='ferrari' else (54,52,56,86,95,68,59,58)
            for i,low in enumerate(toe_heights):
                x,_,y,w0=rows[i]
                rows[i]=x,low,y,w0
        a.loft('Bib root',0,rows,.41,20,steps=5)
        toe=111 if c.id=='ferrari' else 131 if c.id=='alpine' else 226
        base=48 if c.id in ('haas','audi','cadillac') else 44
        a.loft('Bib mounting flange',0,[
            (lead-3,base,58,22),(lead+8,base,72,32),
            (lead+31,base+2,83,w+16),(lead+.59*toe,50,81,w+23),
            (lead+toe,52,69,w+25)],.43,16,steps=4)
        for side in (-1,1):
            a.rod('Bib mounting pin',7,(lead+34,62,(w+1)*side),
                  (lead+34,79,(w+1)*side),5.2,4.9,10)
    transfer(a)
