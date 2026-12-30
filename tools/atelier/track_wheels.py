"""Dished track wheels, Y up. All distances are in millimetres.

The bead seats and lip stations use FIA Section C, C10.7.2 (27 February
2026). The webs, well, camber and compliant shoulder curves are estimates.
An independent composite outboard disc sits ahead of a closed magnesium
forging. The test fixture keeps an unloaded axle and presses the tread into
a static contact patch. No steering forces or thermal behaviour are solved.
"""
import math
import numpy as np

from geometry import section, turn_hub
from running_gear import AXLES


def seats(rear):
    # Inboard flange, inner seat, outer seat, outboard flange. The external
    # wheel station stays fixed while width grows towards the upright.
    outer=AXLES[rear][2]*.5+6.5
    width=401.3 if rear else 315.
    return outer-width-19.,outer-width-8.5,outer-8.5,outer


def wheel_rim(a,x,y,z,d,s):
    """Magnesium spinning with a recessed well and an integral radial web."""
    rear=int(x>0)
    i,si,so,o=seats(rear)
    profile=[
        (217,i+4),(229,i),(240,i),(247,i),(248,i+1.55),(248,i+5.3),
        (248,si-1.6),(246,si),(232,si),(231.4,si+3.5),(231.4,si+12),
        (231.4,si+19),(231.4,si+26),(230,si+45),(229,-59),(223,-37),
        (222,-14),(222,34),(225,70),(231.4,so-36),(231.4,so-22),
        (231.4,so-13),(231.4,so-3.5),(232,so),(246,so),(248,so+1.45),
        (248,so+4.5),(248,o-1.13),(247,o),(238,o),(222,o),
        (218,o-2),(217,o-9),(214,o-13),(201,o-17),(169,o-19),
        (129,o-32),(94,o-39),(77,o-39),(68,o-25),(68,o-15),(61,o-9),
        (48,o-9),(44,o-14),(44,o-33),(45,o-39),(61,o-39),
        (80,o-50),(105,o-46),(149,o-28),(176,o-27),(198,o-27),
        (209,o-28),(214,o-41),(216,53),(214,11),(214,-47),(219,si+33),(220,si+7)
    ]
    a.lathe('Rim barrel',6,x,y,z*s,s,profile,80,True)
    # Only the outer hairline catches light. The inner register is
    # buried below the composite disc.
    r=236
    a.lathe('Rim bright lip',4,x,y,z*s,s,[(r-1,o-1.6),(r-.84,o+.1),
            (r,o+.59),(r+.86,o+.23),(r+.95,o-1.6)],80,True)
    # Recessed valve and an annular seat around its base. The inflation
    # tool reaches the cap through a separate black rubber grommet.
    for name,m,r,h0,h1 in [('Valve grommet',8,10,-19,1),('Valve ring',6,7,-2,2)]:
        a.rod(name,m,(x-158,y+112,(z+d+h0)*s),(x-158,y+112,(z+d+h1)*s),r,n=14)
    a.loft('Pressure sensor',6,[(x-172,y+95,y+112,10,(z+d-45)*s),
            (x-158,y+100,y+116,19,(z+d-41)*s),(x-141,y+110,y+127,13,(z+d-33)*s)],
            .39,12,steps=3)
    a.rod('Sensor port',6,(x-158,y+112,(z+d-42)*s),(x-158,y+112,(z+d-11)*s),4,n=10)


def crown_radius(rear,n):
    # The centre section of the periodic cubic at its middle knot loses
    # 0.1 mm to the two shoulder controls and a small angular chord term.
    # Compensate both for the nominal free diameters of 705 and 710 mm.
    return (355. if rear else 352.5)*3./(2.+math.cos(math.tau/n))+.1


def contact_patch(piece,angle):
    x,y,z,sign,_,n,_=piece.data
    i,si,so,o=seats(int(x>0))
    centre=(si+so)*.5
    half=(so-si)*.5
    # The wider bead and rolled shoulder remain tangent to the unloaded
    # tread. A periodic bicubic skin returns through the inside of the bead.
    crown=crown_radius(x>0,n)
    wall=np.array([(231.3,si+12),(231.3,si+1),(244,si-2),(253,si-7),
        (272,i-1),(crown-58,i-1),(crown-36,i+4),(crown-18,i+11),
        (crown-7,i+20),(crown-2.5,i+33),(crown-1.0,i+48),(crown-.3,i+78),
        (crown,centre),(crown-.3,o-78),(crown-1.,o-48),(crown-2.5,o-33),
        (crown-7,o-20),(crown-18,o-11),(crown-36,o-4),(crown-58,o),
        (272,o+.54),(253,so+6),(244,so+2),(231.3,so-1),(231.3,so-12),
        (228,so-38),(219,centre),(228,si+38)])
    t=np.arange(n)*math.tau/n
    r,w=wall.T[:,:,None]
    p=np.stack(np.broadcast_arrays(x+r*np.cos(t),y+r*np.sin(t),z+sign*w),axis=-1)
    p=turn_hub(p,y,z,angle)
    height=p[...,1]
    footprint=np.exp(-((height-48.)/42.)**2)
    bulge=3.6*footprint*np.clip((r-244.)/36.,0,1)
    p[...,2]+=sign*((w-centre)/half)**3*bulge
    p[...,1]=np.maximum(height-5.3*np.exp(-(height/13.)**2),0.)
    piece.kind='tyre'
    piece.data=(p,2,1)


def mount(parts):
    """Mount all moving assemblies about the same hub, including valve caps."""
    for p in parts:
        if not 8<=p.group<=11:
            continue
        rear=(p.group-8)//2
        sign=1 if p.group%2 else -1
        _,z,_,y=AXLES[rear]
        angle=math.radians(-1.35 if rear else -2.85)*sign
        z*=sign
        if p.name=='Slick':
            contact_patch(p,angle)
        elif p.kind=='lathe':
            assert (p.data[1],p.data[2])==(y,z)
            p.camber=angle
            p.meridian_samples=1
        else:
            rings=(p.data[0],) if p.kind=='skin' else p.data[:2]
            for ring in rings:
                ring[:]=turn_hub(ring,y,z,angle)
    return parts


# Outboard disc draw, bolt count and pitch, inner edge, forged rib
# count and width. The inner register and curvature are estimates from
# the exposed portion in a three-quarter view. Left and right use the
# same section and non-directional ribs.
WHEEL_DETAIL={
    'mercedes':(19,4,186,149,6,15),'ferrari':(15,4,194,146,8,11),
    'mclaren':(12,4,198,151,5,17),'redbull':(14,5,194,143,8,12),
    'aston_martin':(18,4,197,152,7,14),'alpine':(21,4,202,150,8,11),
    'williams':(17,4,193,147,6,12),'rb':(11,6,189,137,6,14),
    'haas':(17,4,196,141,8,10),'audi':(16,5,191,146,7,12),
    'cadillac':(18,4,198,148,7,15)
}



# The inboard step is visible behind the tyre at very low viewing angles.
# Stations are expressed from the front spindle, not from the bib. Side
# photos constrain the two breaks and the heel height. The width, throat
# and flange hidden inside the wheel are estimates. Keep them on the
# brake carrier so they steer with it and cannot float past the rim.
# Outermost reach aft, height of heel, second break, lower lip, inner span,
# upper return, clearance between the two bent carbon leaves.
HEEL={
    'mercedes':     (344, 98,302, 79,570,321,16),
    'ferrari':      (355,145,313,114,571,326,19),
    'mclaren':      (434,141,359,110,566,318,21),
    'redbull':      (384,119,322, 86,574,306,15),
    'aston_martin': (349,146,306, 95,557,335,23),
    'alpine':       (351,148,322,113,566,313,14),
    'williams':     (427,171,355,115,552,334,22),
    'rb':           (344,115,281,108,571,326,17),
    'haas':         (348,121,299, 81,572,328,13),
    'audi':         (342,125,286, 99,561,330,15),
    'cadillac':     (427,117,339, 83,565,317,20),
}


def drum_return(a,car,x,s):
    from forebody_lower import heel
    tail,y,step,lip,z,crown,gap=heel(car,HEEL[car.id])
    # Short flange on the inboard brake shroud. It deliberately stops
    # well before the rolling tyre and the underside of the lower arm.
    a.loft('Drum vane flange',0,[
        (659*s,262,296,36,x+108),(648*s,250,303,39,x+111),
        (610*s,244,305,42,x+122),((z+3)*s,236,308,45,x+132),
        ((z-4)*s,229,303,43,x+133)],.625,16,axis=2,steps=4)
    # The inboard vane rolls up to the flange on a broad arc. A short
    # radius into the lower step replaces a smooth triangular trailing tip.
    def plank(name,rows):
        a.loft(name,0,[(x+at,b,t,d,s*u) for at,b,t,d,u in rows],
               .284,16,steps=4,around=1)
    plank('Front drum vane',[
        (91,253,295,3,z),(116,193,309,5,z),
        (145,164,322,6,z),(184,lip+14,crown-4,6,z-3),
        (step-52,lip,crown-3,5,z-9),(step-11,lip,crown-12,5,z-12),
        (step-3,lip+2,crown-19,5,z-12),(step,lip+8,crown-42,3,z-12)])
    plank('Front drum step',[
        (168,180,275,3,z-2),(203,y+21,crown-17,5,z-9),
        (step-13,y-1,crown-17,5,z-12-gap),
        (tail-38,y,crown-28,5,z-14-gap),(tail-6,y,crown-45,4,z-13-gap),
        (tail,y+7,crown-52,2.8,z-12-gap)])
    a.loft('Drum vane bridge',0,[
        ((z-gap-20)*s,y+14,y+24,24,x+step-25),
        ((z-gap-12)*s,y+12,y+22,39,x+step-29),
        ((z-16)*s,y+10,y+19,47,x+step-37),
        ((z-5)*s,y+10,y+16,29,x+step-34)],.49,12,axis=2)
    for dx in (112,143):
        a.rod('Drum vane sleeve',6,(x+dx,270,(z+4)*s),(x+dx,270,(z-6)*s),
              4.9,4.2,12)
        a.rod('Drum vane socket',8,(x+dx,270,(z-5)*s),(x+dx,270,(z-6.7)*s),
              2.5,2.2,6)


def wheel_inserts(a,car):
    """Annular composite, recessed forging, splined nut and safety retainer.

    The rib pockets end at the sealed web of the magnesium wheel.
    The centre cap and shoulder of each rib face the spectator. The
    actuating tip stands just proud of the drive lugs.
    """
    depth,fasteners,pitch,throat,ribs,width=WHEEL_DETAIL[car.id]
    for axle,(x,z,w,y) in enumerate(AXLES):
        d=w*.5
        for s in (-1,1):
            a.group=8+2*axle+int(s>0)
            if not axle:
                drum_return(a,car,x,s)
            def shell(name,mat,skin,n=80):
                a.lathe(name,mat,x,y,s*z,s,[(r,d+dep) for r,dep in skin],n,True)
            skin=[(throat,-depth*.56),(throat-1,-4.7),(throat+1,-1.6),
                  (throat+6,.35),(164,1.32),(175,1.93),(201,2.5),(212,2.1),
                  (216,1.5),(218,-5),(216,-10),(210,-8),(207,-2.5),
                  (175,-2.5),(165,-4),(throat+8,-6),(throat+5,-9),
                  (throat+4,-depth*.62-2)]
            shell('Outboard disc',4,skin)
            # The short inner return and centre register frame the
            # visible rib roots. Each rib enters the continuous web.
            shell('Centre return',4,[(43,-8),(45,5),(49,7),(55,7),(61,5),
                  (65,3),(68,1),(70,-4),(68,-8),(61,-6),(56,-7),(51,-12)],64)
            shell('Centre colour ring',4,[(35,3),(36,8),(41,10),(48,10),
                  (53,8.5),(54,6),(47,3),(40,-3)],52)
            for i in range(ribs):
                theta=math.tau*i/ribs+math.pi*.5
                t=math.cos(theta)
                u=math.sin(theta)
                matrix=np.array(((t,u),(-u,t)))
                rows=[]
                for r,h,back,face in ((49,1.06,-16,4),(60,.86,-21,5),(83,.66,-29,2),
                                      (120,.76,-25,-3),(throat-5,1.34,-23,-5),
                                      (throat+18,1.88,-20,-8)):
                    half=h*width
                    panel=section(r,-half,half,(face-back)*.5,(z+d+(face+back)*.5)*s,
                                  n=10,power=.536)
                    panel[:,:2]=panel[:,:2]@matrix+[x,y]
                    rows.append(panel)
                a.skin('Forged web rib',6,rows,steps=2,around=1)
            # Twelve flutes engage the nut socket. They are real lobes,
            # independent of the coloured balance line on the centre ring.
            for i in range(12):
                theta=math.tau*i/12
                px=x+34.6*math.cos(theta)
                py=y+34.6*math.sin(theta)
                a.rod('Drive lobe',4,(px,py,(z+d+6.7)*s),(px,py,(z+d+15.8)*s),4.7,4.1,n=8)
            # The indicator plugs into the spindle ferrule. Its visible rim
            # sits inside the lobed socket, not on a projecting cylinder.
            shell('Axle end dome',7,[(6.1,13.1),(6.2,16.5),(6.6,17.22),
                   (9.85,17.22),(11.6,16.55),(12.6,15.2),(12.,13.3)],40)
            a.rod('Lock witness',4,(x,y,(z+d+11)*s),(x,y,(z+d+16.82)*s),7.4,6.45,n=16)
            for k in range(fasteners):
                t=math.tau*(k+.019)/fasteners
                px,py=x+pitch*math.cos(t),y+pitch*math.sin(t)
                for name,m,r,lo,hi in [('Disc mounting washer',6,7.2,-1.8,2.74),
                    ('Disc fastener',7,4.6,2.3,3.47),('Fastener hex',8,2.5,3.,3.63)]:
                    a.rod(name,m,(px,py,(z+d+lo)*s),(px,py,(z+d+hi)*s),r,n=6 if m==8 else 10)
