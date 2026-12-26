"""Constructor-specific sidepod sections, upper fairings and cooling banks.

Millimetres in the assembled car datum. Heights describe actual bosses, flanks
and tangencies separately, including the region hidden in a side elevation.
The same periodic sections feed the STEP solids and the mobile mesh.
"""
import numpy as np
from geometry import sample
from bodywork import fastening


# x, outer extent, skirt, crest, cut-back on the return, crown relief.
# The crest is the turning line on the side, not the tallest point in
# the transverse section. The returns pick up the radiator duct first.
SECTIONS={
    'audi':[
        (-434,475,238,599,59,26),(-344,535,212,613,57,25),
        (-253,605,174,620,52,28),(-126,657,161,618,46,31),
        (-23,684,153,606,39,28),(55,694,148,595,36,26),
        (163,699,148,578,32,27),(264,693,151,556,25,29),
        (377,678,153,530,25,28),(460,646,154,501,24,27),
        (664,571,155,414,23,23),(871,496,156,323,20,17),
        (1043,429,159,253,17,11),(1144,367,155,198,16,6),
        (1284,317,147,181,17,4),(1491,180,161,203,12,2)],
    'aston_martin':[
        (-439,694,394,618,211,32),(-277,712,320,644,217,36),
        (-67,708,182,631,172,47),(142,693,140,598,133,42),(274,650,149,537,141,36),
        (435,593,158,491,151,27),(694,496,202,431,134,21),
        (905,417,213,399,101,13),(1110,313,234,373,69,11),(1270,275,236,352,47,7),
        (1541,173,242,341,26,3)]
}



# Cross-sections through the return beneath the R26 lettering. The first
# rail follows the diagonal shadow in the side plate, the second describes
# the depth suggested by the three-quarter photograph of the same six vents.
# X, height of undercut, lateral draw-in, lower skirt recession, edge radius.
R26_FOLD=(
    (-434.,417.,75.,53.,25.),(-344.,411.,101.,63.,23.),
    (-253.,405.,102.,61.,21.),(-126.,369.,91.,54.,24.),
    ( -23.,343.,75.,38.,28.),(  55.,317.,63.,28.,30.),
    ( 163.,301.,49.,23.,31.),( 264.,286.,42.,17.,29.),
    ( 377.,277.,36.,14.,26.),( 460.,266., 34.,16.,19.),
    ( 664.,255., 26.,14.,15.),( 871.,221., 13.,10.,10.),
    (1043.,188.,  8., 7., 6.))


# Heights at the upper roll and the negative return are constrained
# separately in the Bahrain side image. These are geometry, not paint.
# Crest lift, trough lift and extra inboard draw at each station.
R26_SHOULDER={
    -434:(0.,0.,0.), -344:(7.8,37.,4.), -253:(8.3,56.,6.),
    -126:(8.8,58.,8.), -23:(11.4,58.,9.4), 55:(14.4,46.8,10.6),
    163:(15.8,26.1,12.2), 264:(14.8,9.9,13.8), 377:(13.3,10.9,13.),
    460:(13.1,23.5,11.9), 664:(11.2,29.8,9.), 871:(3.,27.5,4.),
    1043:(0.,0.,0.)
}


def r26_return(x,b,bottom,crest,inner,dip,gauge):
    # One closed mould line, in the same periodic order as the inlet.
    # Tight at the rolled edge, broad and convex through the logotype,
    # concave below it, then a second convex ledge going down to the floor.
    depth,draw,skirt,radius=next(row[1:] for row in R26_FOLD if row[0]==x)
    lift,return_lift,extra=R26_SHOULDER[x]
    crest+=lift
    depth+=return_lift
    draw+=extra
    radius*=1.-min(.145,.024*extra)
    h=crest-bottom
    low=depth-bottom
    fall=crest-depth
    span=b-inner
    return [
        (b,crest-radius*.69),(b-.06*radius,crest-radius*.16),
        (b-.38*radius,crest+.24*radius),(b-1.27*radius,crest+.54*radius),
        (b-.205*span,crest+16*gauge),(b-.361*span,crest+9*gauge),
        (b-.474*span,crest-dip),(b-.608*span,crest-dip*.71),
        (b-.741*span,crest+12*gauge),(b-.882*span,crest+16*gauge),
        (inner,crest+12*gauge),(inner,bottom+.59*h),
        (inner,bottom+.032*h),(inner+.139*span,bottom),
        (inner+.49*span,bottom),(b-skirt-43*gauge,bottom+.01*low),
        (b-skirt-7*gauge,bottom+.107*low),
        (b-skirt-2*gauge,bottom+.243*low),
        (b-skirt-.156*draw,bottom+.501*low),
        (b-draw*.938,depth-.291*low),
        (b-draw,depth+.031*fall),
        (b-.673*draw,depth+.201*fall),
        (b-.108*draw,crest-.475*fall),
        (b+2.2*gauge,crest-.195*fall)]


def knife(x,outer,bottom,crest,cut,dip,s,audi):
    # The main roll-away has a tight blend, a sheet-like planar run
    # beneath it and a separate convex return. The throat is much
    # narrower than the rearward section on the R26.
    inner=164. if outer>360 else outer*.425
    span=outer-inner
    h=crest-bottom
    cut=min(cut,.53*span)
    gauge=min(1.,h/253.,span/273.)
    b=outer
    if audi and x<1144:
        section=r26_return(x,b,bottom,crest,inner,dip,gauge)
    elif audi:
        # At the thin rear seam the full-length undercut has already
        # run out. Preserve the old cap and its nearly planar overlap.
        section=[
            (b,crest-11*gauge),(b-1*gauge,crest-2*gauge),
            (b-6*gauge,crest+3*gauge),(b-.082*span,crest+11*gauge),
            (b-.239*span,crest+17*gauge),(b-.388*span,crest+12*gauge),
            (b-.479*span,crest-dip),(b-.627*span,crest-dip*.77),
            (b-.766*span,crest+12*gauge),(b-.893*span,crest+16*gauge),
            (inner+9*gauge,crest+13*gauge),(inner,crest-.14*h),
            (inner,bottom+h*.61),(inner,bottom+.33*h),
            (inner,bottom+.123*h),(inner+.023*span,bottom+.012*h),
            (inner+.11*span,bottom),(inner+.27*span,bottom),
            (inner+.47*span,bottom+.022*h),(b-cut-.118*span,bottom+.068*h),
            (b-.28*cut,bottom+.071*h),(b+2.9*gauge,bottom+.152*h),
            (b+1.3*gauge,bottom+.564*h),(b-.8*gauge,crest-28*gauge)]
    else:
        section=[
            (b,crest-23*gauge),(b,crest-9*gauge),
            (b-6*gauge,crest-1*gauge),(b-.085*span,crest+11*gauge),
            (b-.228*span,crest+12*gauge),(b-.36*span,crest+7*gauge),
            (b-.48*span,crest-dip),(b-.612*span,crest-dip*.61),
            (b-.753*span,crest+44*gauge),(b-.891*span,crest+56*gauge),
            (inner+6*gauge,crest+43*gauge),(inner,crest-.164*h),
            (inner,bottom+.526*h),(inner,bottom+.235*h),
            (inner,bottom+.093*h),(inner+.04*span,bottom+.016*h),
            (inner+.107*span,bottom),(inner+.216*span,bottom),
            (b-cut-.12*span,bottom+.042*h),(b-cut,bottom+.157*h),
            (b-.424*cut,bottom+.323*h),(b-.192*cut,bottom+.52*h),
            (b-.055*cut,bottom+.722*h),(b-1.4*gauge,crest-55*gauge)]
    return [(x,y,s*z) for z,y in section]


def stations(car,s):
    if car.id in SECTIONS:
        return [knife(*row,s,car.id=='audi') for row in SECTIONS[car.id]]
    from track_pods import stations as profiled
    return profiled(car,s)


def lip(c,z,yf):
    """Sweep relative to the duct datum. The bulkhead is fixed.

    z is zero at the inner wall and one at the outer, yf is measured
    from the low rail. The Haas is deeply raked in plan. Other mouths
    have a separated upper apron, an underbite or a short diving lip.
    """
    team=c.id
    lead=(yf-.5)*c.inlet[-1]+24*(z-.5)
    crown=np.clip((yf-.53)*2.4,0.,1.)
    width=.64+.36*np.sin(np.pi*z)
    if team=='haas':return lead-239.*(1.-z)**1.12+5.*yf-9.*crown
    if team=='rb':return lead-165.*crown*width-26.*(1.-z)
    if team=='alpine':return lead-148.*crown*width-18.*(1.-z)
    if team=='cadillac':return lead-161.*crown*width-33.*(1.-yf)**2
    if team=='williams':return lead-107.*crown*width-24.*(1.-z)
    if team=='aston_martin':return lead-43.*crown*width-41.*(1.-yf)
    if team=='mercedes':return lead-61.*crown*width-24.*(1.-z)
    if team=='audi':return lead-25.*(1.-z)-16.*yf
    if team=='ferrari':return lead-45.*crown*width-58.*(1.-z)
    if team=='redbull':return lead+24.*z-26.*(1.-z)
    if team=='mclaren':return lead+31.*z-18.*(1.-z)
    raise ValueError(team)


def cover_y(x):
    t=x-420.
    return min(743.+.19*max(x-227.,0.),758.-.186*t-.00013*t*t)


def rail_z(x):
    return 358.-.118*(x-345.)-.000054*(x-534.)**2


def cassette(a,s):
    # Recess six individual outlets into a tapered, closed upper fairing.
    # Tangent continuity is maintained at both ends of each well. Adjacent
    # rows lean by different amounts along the height of the opening.
    def ring(x,q,roll=0):
        z=rail_z(x)
        h=cover_y(x)
        low=143.+max(0.,453.-x)*.52
        top=h-66
        toe=h-186
        w=z-109
        rows=[(z-3,top-26,1),(z,top-8,0),(z,top+3,0),
              (z-4,top+14,0),(z-16,top+27,0),(z-.31*w,h,0),
              (z-.68*w,h-6,0),(109,h-74,0),(109,low+23,0),
              (128,low,0),(z-51,low,0),(z-38,low+32,0),
              (z-19,toe-27,0),(z-9,toe-9,0),(z-4,toe-2,0),
              (z-2,toe+4,1),(z-1,toe+26,1),(z,top-54,1)]
        return [(x+roll*(y-top)*.069,y,s*(j-16.7*q*path)) for j,y,path in rows]
    rows=[ring(x,0) for x in (187,228,307,387,460)]
    for idx in range(6):
        x=536.+idx*67.
        for u,q in ((-24,0),(-16,0),(-10,.78),(-4,1.),(6,.68),(11,.03),(17,0)):
            rows.append(ring(x+u,q,1))
    rows.extend(ring(x,0) for x in (947,1049,1110,1162,1275))
    a.skin('R26 cooling gallery',2,rows,steps=3,around=2)
    # Dark cavity liners follow the inclined floor of each outlet.
    # A narrow leading edge, proud of the liner, carries the body colour.
    for idx in range(6):
        x=536.+67.*idx
        z=rail_z(x)
        h=cover_y(x)
        sections=[]
        for dz,k,offset in ((-171,2.1,13),(-153,3.2,13),(-134,3.1,15),(-102,3.6,14),(-82,4.1,13),(-71,2.8,12)):
            sx=x+.069*(dz+66)
            sections.append((h+dz,sx-1.62*k,sx+1.67*k,6.9,s*(z-offset)))
        a.loft('Louvre reveal',8,sections,.31,10,axis=1,steps=2)
        edge=[(y,x0-19,x0-.8,12.8,s*(z-5.9)) for y,x0,x1,w,c in sections]
        a.loft('Outlet blade',2,edge,.59,10,axis=1,steps=3)



def saddle(a,s):
    # Raised AMR26 shoulder next to the headrest, tapering down into a
    # nearly vertical outlet behind the driver's shoulder. The front
    # throat is a separate piece with an upright leading face.
    def cross(x,low,upper,inside,outside):
        h=upper-low
        w=outside-inside
        contour=[(1,.52),(1,.87),(.986,.975),(.932,1.),
                 (.716,.996),(.403,.978),(.11,.914),(.024,.843),
                 (0,.674),(0,.419),(0,.152),(.039,.061),
                 (.192,.006),(.471,0),(.784,.026),(.983,.141)]
        return [(x,low+h*y,s*(inside+w*z)) for z,y in contour]
    rows=[cross(*sct) for sct in (
        (-247,638,818,174,282),(-240,625,829,167,288),
        (-214,594,831,162,292),(-120,571,810,155,305),
        (-16,529,772,146,313),(136,475,722,123,337),
        (239,417,706,128,363))]
    from track_vents import amr_ring

    # The eight outlet tips end on a nearly square trailing wall. Behind
    # that wall the upper cover pulls into the spine; the lower skirt
    # carries on towards the rear wheels. The two silhouettes differ by
    # more than 100 mm in the oblique view beside the engine lettering.
    def back(x,skirt,heel,waist,roof,inside):
        # Clock from the outside of the shoulder, over the roof and
        # around the inner rib, matching the order of the shutter bed.
        points=[
            (548,waist+34),(601,waist+4),(635,waist-8),
            (roof-18,waist-21),(roof-5,waist-34),
            (roof,waist-52),(roof-1,inside+26),(roof-9,inside+11),
            (roof-21,inside+1),(roof-60,inside),
            (heel+76,inside-6),(heel+15,inside+2),
            (heel+2,inside+43),(heel,skirt-64),
            (heel+19,skirt),(heel+60,skirt-9)]
        return [(x,y,z*s) for y,z in points]
    rows.extend(amr_ring(x,s,d) for x,d in (
        (321,0),(351,0),(371,7),(404,13),(454,15),(526,15),
        (593,15),(687,15),(771,15),(839,14),(901,12),(931,8),
        (938,2),(944,0)))
    # Intermediate returns keep the closure tangent to the last blade.
    wide=np.array(amr_ring(949,s,0.))
    neck=np.array(back(949,422,421,263,695,103))
    # The last mouth has a square inner jamb but the outside bodywork
    # sweeps into the lower fairing. Do not crush 320 mm of shoulder
    # into a 7 mm return: feather the lower poles independently. These
    # values are inferred from the Bahrain high view, not duct drawings.
    for x,t in ((948,.006),(954,.029),(962,.112),(970,.239),
                (981,.458),(993,.716),(1003,.887),(1013,.968)):
        z=np.array((.55,.31,.18,.10,.10,.13,.22,.44,.59,.69,.73,
                    .72,.66,.59,.63,.67))
        # A fast outer crease and a softer rolled skirt below it.
        f=t-(1.-t)*t*z*.73
        row=wide+(neck-wide)*f[:,None]
        row[:,0]=x
        rows.append(row)
    # Unwind the rear skirt progressively. A sharp switch from the
    # waist profile to the terminal rectangular ring formerly left an
    # outward bulge just ahead of the rear tyre. Preserve the closing
    # face and the high inlet, easing only the last 350 mm.
    rows.extend(back(*row) for row in (
        (1017,413,422,258,696,101),(1081,405,427,246,692,99)))
    a0=np.array(rows[-1])
    a1=np.array(back(1196,373,433,231,686,98))
    a2=np.array(cross(1334,452,636,97,237))
    a3=np.array(cross(1436,454,546,99,204))
    # The lower flank runs on beyond the top crease.
    a2[11:16]=.57*a2[11:16]+.43*np.array(back(1334,289,453,199,628,98))[11:16]
    for t in (.215,.43,.63,.79,.904,1.):
        row=(1.-t)**3*a0+3.*(1.-t)**2*t*a1+3.*(1.-t)*t**2*a2+t**3*a3
        rows.append(row)
    a.skin('AMR26 raised shoulder',2,rows,steps=4,around=2)
    a.loft('Inlet cheek return',0,[(-258,638,812,51,s*228),
           (-252,635,823,58,s*228),(-243,635,824,59,s*228),
           (-228,631,809,52,s*228)],.38,12)
    a.loft('Inlet cheek face',2,[(-259,645,811,49,s*228),
           (-257,638,817,54,s*228),(-248,638,817,54,s*228)],.31,14)
    a.loft('Shoulder cover joint',8,[(-117,636,799,2,s*299),
           (-111,628,797,6,s*299),(-107,630,798,2,s*299)],.61,10)
    # Curved outer leg of the mirror stand projects over the open mouth.
    a.loft('Mirror arch',0,[(-672,624,647,7,s*637),
        (-631,631,676,8,s*633),(-582,626,699,11,s*625),
        (-556,613,705,10,s*611),(-531,604,717,9,s*603),
        (-505,601,693,7,s*586),(-476,591,621,6,s*583)],.53,12)


def fairing(a,c,s):
    a.group=3 if s<0 else 4
    from track_sills import rail,join
    pod=next(p for p in reversed(a.pieces) if p.name=='Sidepod and radiator throat')
    join(a,c,s,pod)
    if c.id=='audi':cassette(a,s)
    if c.id=='aston_martin':saddle(a,s)
    else:rail(a,c,s)
    from track_vents import vents
    vents(a,c,s)
