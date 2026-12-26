"""Shoulder outlets, inlet splitters and removable louvre panels.

Slot mouths, tips and visible widths come from supplementary Bahrain frames.
Wall gauge, covered duct length, internal closures and hidden sides are
inferred. All pieces have their own continuous surfaces and rounded edges.
"""
import numpy as np


# Paired secondary cooling outlets, unique to each upper body. Triples of
# (longitudinal station, lower/upper boundary, inside and outside edge).
CHEEKS={
    'mercedes':(
        ((546,366,701,130,365),(678,389,694,123,342),(802,411,685,122,314),
         (979,443,676,129,278),(1154,486,676,151,265),(1344,523,681,162,269)),
        (1454,533,678,169,264),.46),
    'redbull':(
        ((503,355,692,117,353),(622,353,691,116,345),(804,382,685,108,328),
         (1043,413,691,116,312),(1187,481,690,152,308),(1278,511,682,170,303)),
        (1371,519,671,187,299),.24),
    'alpine':(
        ((589,374,704,118,327),(742,364,688,119,321),(879,404,675,121,317),
         (960,469,663,160,309),(1085,528,653,169,312),(1174,562,654,180,303)),
        (1274,572,636,191,291),.07)
}


def cheek(a,key,s,rows,section):
    # One skin goes from the recess out through the thin trailing radius,
    # back to the cockpit and underneath the side-impact fairing.
    station,opening,slope=CHEEKS[key]
    rows.extend(section(*v,s) for v in station)
    if key=='mercedes':
        # Compound shoulder turn under the single TeamViewer transfer.
        # Preserve the foot, inside wall and mounting bosses.
        for row in rows:
            x=row[0][0]
            blend=np.clip((x+105.)/197.,0.,1.)*np.clip((883.-x)/202.,0.,1.)
            hi=max(p[1] for p in row)
            lo=min(p[1] for p in row)
            z=max(abs(p[2]) for p in row)
            span=z-min(abs(p[2]) for p in row)
            for j,(u,v) in enumerate(((1.,.411),(.997,.628),(.962,.816),
                                      (.896,.942),(.811,.988),(.737,1.))):
                _,y0,z0=row[j]
                row[j]=(x,y0+blend*(lo+v*(hi-lo)-y0),z0+blend*(s*(z-span*(1.-u))-z0))
    x,low,high,inner,outer=opening
    def border(x0,w,h,fall=0):
        height=high-low
        width=outer-inner
        y=(low+high)*.5
        z=(inner+outer)*.5
        tmp=np.asarray(section(x0,y-h*height*.5,y+h*height*.5,z-width*w*.5,z+width*w*.5,s))
        q=(tmp[:,1]-y)/height
        tmp[:,2]-=s*slope*width*q
        if key=='mercedes':
            # Rounding of the two triangular apertures above the transaxle.
            m=z-slope*width*q
            tmp[:,2]=s*(m+(s*tmp[:,2]-m)*(1.-.151*(q+.5)-.41*(q-.18)**2))
        tmp[:,1]-=fall
        return tmp
    rows.extend([border(x-49,1.064,1.05),border(x-13,1.025,1.008),
        border(x-2,1.,1.),border(x,.978,.99),border(x,.932,.963),
        border(x-1.4,.898,.952),border(x-18,.877,.941),
        border(x-58,.843,.904),border(x-146,.79,.82,2.),
        border(x-162,.755,.786,2.)])
    a.skin('Cockpit shoulder rail',3,rows[::-1],steps=5,around=2,lining=((4,8),(5,0)))


def amr_surface(x,t):
    # Roll the shoulder around a high, nearly level shelf. The eight mouths
    # are visible in the high left view, but lie behind the return in side
    # elevation. This is the *undepressed* skin in millimetres.
    zi=151.+.013*(x-630.)
    zo=584.+.042*(x-660.)-.00011*(x-684.)**2
    zo-=.00132*max(0.,557.-x)**2+.0051*max(0.,x-927.)**2
    top=707.-.000122*(x-665.)**2
    low=701.-.000086*(x-698.)**2-.00165*max(0.,x-913.)**2
    return top*(1.-t)+low*t+7.*t*(1.-t),zi+(zo-zi)*t


def amr_ring(x,s,under=0.):
    def pt(t):
        y,z=amr_surface(x,t)
        return y-under*max(0.,min(1.,(1.-t)*19.,t*14.)),z
    a,z0=pt(0.)
    b,z1=pt(1.)
    h=374.+.00036*(x-560.)**2
    points=[(b-53,z1-6),(b-12,z1+1.),(b-1.,z1-2.),
        (b+8.,z1-11.),pt(.928),pt(.59),pt(.215),pt(.069),
        (a-8,z0-17),(a-69,z0-47),(h+75,z0-64),(h+19,z0-51),
        (h,z0-30),(h+6,z1-144),(h+39,z1-62),(b-119,z1-21)]
    return [(x,y,z*s) for y,z in points]


# The 8 staggered vents are individually closed pieces on top of a recessed
# pressing. They lean farther inboard towards the rear on the AMR26.
# Each run: first x, spacing, span in normalized surface coordinates, finish.
BLADES={
    'aston_martin':(383,68,(.579,.443,.295,.17,.097,.1,.083,.098),2),
}


def alpine(a,s):
    """Fit each blade to both edges of the existing channel, in millimetres."""
    from geometry import sample
    from bodywork import fastening
    def skin(name):
        return sample(next(p for p in reversed(a.pieces) if p.name==name))[0]
    wall=skin('Sidepod and radiator throat')
    rail=skin('Cockpit shoulder rail')[::-1]
    wall=wall[(wall[:,6,0]>-385)&(wall[:,6,0]<620)]
    rail=rail[rail[:,6,0]<630]
    for curve in (wall,rail):
        if np.any(np.diff(curve[:,6,0])<=0):raise ValueError('Non-monotone louvre attachment')
    # On this car the gutter is quite deep. Interpolate across the two
    # real boundary curves, not a plane referenced to the roll hoop.
    def at(v,x):
        xs=v[:,6,0]
        i=min(len(xs)-1,max(1,np.searchsorted(xs,x)))
        return v[i-1]+(v[i]-v[i-1])*((x-xs[i-1])/(xs[i]-xs[i-1]))
    def bounds(x):
        iz=np.max(s*at(rail,x)[:,2])-6.
        r=at(wall,x)
        oz=s*r[15,2]-11.
        return iz,oz
    def land(x,z):
        iz,oz=bounds(x)
        r=at(wall,x)[27:10:-1]
        h,k=np.interp([iz,oz],s*r[:,2],r[:,1])
        t=(z-iz)/(oz-iz)
        return (h+6.)*(1.-t)+(k-1.5)*t-33.*t*(1.-t)
    first=-169.
    step=64.
    count=9
    rows=[]
    for x in np.linspace(first-6,first+count*step+7,count*2+3):
        z0,z1=bounds(x)
        line=[]
        for u,d in ((0.,-4.),(.008,-.6),(.11,0.),(.36,0.),(.71,0.),(.957,0.),
                    (.995,-.7),(1.,-3.),(.989,-26.),(.81,-75.),(.43,-96.),
                    (.15,-78.),(.011,-32.)):
            z=z0+u*(z1-z0)
            line.append((x,land(x,z)+d,s*z))
        rows.append(line)
    a.skin('Louvre bed',8,rows,steps=3,around=2)
    # Radial rise at the exit, a buried forward foot and level folded tabs
    # on both sides. End faces stay planar so each profile is a STEP solid.
    for j in range(count):
        x0=first+step*j
        zi,zo=bounds(x0+step*.5)
        zi+=2.
        zo-=3.
        section=[]
        for u in (0.,.018,.055,.205,.46,.73,.935,.984,1.):
            z=zi+(zo-zi)*u
            amount=min(1.,u*14.,(1.-u)*14.)
            rise=5.+10.*amount
            row=[]
            for f,t in ((0,-.34),(.034,-.06),(.223,.21),(.57,.37),
                        (.883,.78),(.968,1.),(.982,.953),(.982,.779),
                        (.907,.578),(.644,.218),(.357,.061),(.189,-.12),
                        (.127,-.51),(.037,-.644),(.003,-.557)):
                x=x0+f*step+3.*(1.-u)
                row.append((x,land(x,z)+rise*t-1.3,s*z))
            section.append(row)
        a.skin('Extractor shutter',0,section,steps=3,around=2)
    for inner in (True,False):
        path=[]
        for x in np.linspace(first-2,first+count*step+3,19):
            z=bounds(x)[0 if inner else 1]
            path.append((x,land(x,z)+.6,s*z))
        a.pipe('Slot flange',0,path,4.15,n=10,steps=2)
        for k in ((1,5,10,15,17) if inner else (2,7,13,16)):
            fastening(a,np.asarray(path[k])+[0,3.1,0],np.array([0.,1.,0.]),2.6)


def shutter(a,key,s,station,period,inside,outside,mat):
    # Spanwise loft. Each flat end cap sits in its own plane. The forward
    # lip turns upwards, with a narrow shadow gap to the following vane.
    net=[]
    for u in (0.,.01,.066,.359,.716,.95,.99,1.):
        t=inside+u*(outside-inside)
        x=station+(1.-u)*6.
        y,z=amr_surface(x,t)
        bevel=max(0.,1.-min(u,1.-u)*21.)
        y1,z1=amr_surface(x+period,t)
        root=5.+u*1.4
        rise=11.9-.000018*(station-665.)**2
        rise*=1.-bevel*.28
        loop=[(.0,-.34),(.025,-.125),(.16,.151),(.54,.38),
              (.898,.813),(.978,1.),(1.,1.005),(1.002,.885),
              (.996,.743),(.94,.609),(.72,.28),(.38,.035),
              (.26,-.262),(.158,-.91),(.071,-1.04),(0.,-.84)]
        # Each section follows a chord on the shoulder. Each end closes
        # in a single vertical plane, including through the front sweep.
        net.append([(x+period*(1.-f),y+(1.-f)*(y1-y)+rise*dy-root,
                     s*(z+(1.-f)*(z1-z))) for f,dy in loop])
    a.skin('Extractor shutter',mat,net,steps=3,around=2)


def vents(a,car,s):
    key=car.id
    if key=='alpine':return alpine(a,s)
    if key not in BLADES:return
    first,pitch,stops,mat=BLADES[key]
    # A recessed closure under the stepped mouths. A narrow lateral bead
    # follows the wing-like cut in the removable panel.
    inner=[]
    outside=.949
    def bed(x,t0):
        span=outside-t0
        q=[]
        for u,depth in ((0.,-13.),(.004,-9.),(.052,-8.4),(.324,-8.2),(.677,-8.2),
            (.95,-8.2),(.998,-9.2),(1.,-14.),(.986,-29.),(.673,-36.),(.31,-37.),(.014,-29.)):
            y,z=amr_surface(x,t0+span*u)
            q.append((x,y+depth,z*s))
        inner.append(q)
    for j,t0 in enumerate(stops):
        x=first+pitch*j
        # Flat lands between successive unequal spans replace the large
        # triangular holes left by a diagonal interpolation of the bed.
        bed(x,t0)
        bed(x+pitch*.82,t0)
        shutter(a,key,s,x,pitch*.968,t0,outside,mat)
    bed(first+len(stops)*pitch,stops[-1])
    a.skin('Louvre bed',8,inner,steps=3,around=2)
    # Small exposed quarter-turn fasteners on the panel perimeter. The
    # centres follow the sill and cover, not the tips of the shutters.
    for x,y,z,nz in ((487,688,261,.04),(602,735,218,.67),
            (791,744,192,.69),(924,717,179,.72),
            (352,693,472,.19),(552,701,562,.16),(800,695,587,.72)):
        axis=np.array((0.,(1.-nz**2)**.5,s*nz))
        p=np.array((x,y,s*z))
        a.rod('Extractor panel collar',0,p-6.*axis,p+.37*axis,4.3,4.05,12)
        a.rod('Extractor panel fastener',6,p-1.*axis,p+1.16*axis,3.7,3.2,12)
