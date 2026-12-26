"""Outboard cockpit rails, camera sills and service hardware.

X follows the spine, Y vertical. The opposite-hand part is reflected in
Z. Top stations keep the viewing channel below the roll inlet unobstructed.
The small panel fixings belong to the same assembly as the skin they clamp.
"""
import numpy as np
from geometry import sample
from bodywork import fastening
from track_shoulders import LIPS, shoulder, joint

# Leading face, maximum shoulder width, rear end, top edge over the seven
# central stations, and fall across the aft two stations. The cooling exit
# on the AMR26 serves as the entire rail on that car.
RAILS={
    'mercedes':  (-289,385,894,(699,719,724,721,704,687,686),664,591),
    'ferrari':   (-331,324,871,(695,735,728,718,715,721,728),682,600),
    'mclaren':   (-302,381,730,(685,756,747,740,748,754,731),664,573),
    'redbull':   (-334,356,842,(703,761,746,713,689,693,693),646,527),
    'alpine':    (-332,327,826,(664,711,724,708,686,685,683),619,565),
    'williams':  (-344,336,942,(699,739,738,721,711,713,718),697,621),
    'rb':        (-303,367,869,(691,738,742,736,731,753,766),725,606),
    'haas':      (-307,369,1004,(709,729,739,724,709,721,733),728,636),
    'audi':      (-279,346,505,(706,737,733,735,716,719,721),683,673),
    'cadillac':  (-303,369,1326,(661,722,723,716,708,719,729),692,687)
}


def edge(x,lower,top,inside,outside,sign,crease=0):
    span=outside-inside
    height=top-lower
    # Loop from the outboard wall up over the return. A rolled edge
    # under the headrest hides the joint with the survival cell.
    wall=[(1.,.487),(1.,.739),(.998,.894),(.973,.966),
          (.936,.996),(.814,1.),(.516,.98),(.312,.953),(.082,.92),
          (.018,.844),(0,.742),(0,.394),(.07,.074),(.269,.021),
          (.55,0),(.793,.004),(.918,.057),(.978,.146),(.994,.246),(.998,.36)]
    return [(x,lower+v*height,sign*(inside+u*span-crease*max(0.,u-.83)/.17))
            for u,v in wall]


def rail(a,car,s):
    key=car.id
    front,outer,rear,tops,mid,tail=RAILS[key]
    z0=.807*outer
    rows=[edge(front,528,621,207,z0,s),edge(front+18,502,648,201,z0+24,s)]
    for x,low,high,width in zip((front+47,-137,-28,103,214,321,415),
            (484,471,453,419,394,382,367),tops,(.91,.948,.932,.927,.964,1.,1.)):
        inner=199 if x<0 else max(126,189-.191*x)
        if key=='mercedes':
            width={-242:.844,-137:.922,-28:.976,103:1.006,214:1.021,321:1.012,415:.984}[x]
        rows.append(edge(x,low,high,inner,width*outer,s))
    from track_vents import CHEEKS,cheek
    if key in LIPS:
        rows=shoulder(key,rows,s,edge)
    elif key in CHEEKS:
        cheek(a,key,s,rows,edge)
    elif key=='cadillac':
        # Horizontal pressure slots behind the four vertical extractors.
        # Four recesses live in the same continuous spline skin. Their
        # leading cheeks carry a silver coating over the rolled edge.
        for x in (516,599,651):rows.append(edge(x,422,730,118,367,s))
        for i in range(4):
            x=703+i*56
            for u,depth in ((-25,0),(-21,0),(-15,26),(-7,28),(6,19),(17,6),(24,0)):
                g=.142*(x+u-649.)
                rows.append(edge(x+u,432+g*.81,731-g*.27,117,368-g,s,depth))
        for x,z in [(931,328),(992,307),(1126,290),(1278,244),(1346,199)]:
            rows.append(edge(x,452-(x-940)*.174,727-(x-940)*.139,91,z,s))
    else:
        rows.extend((edge(415+(rear-415)*.49,349,mid,121,outer*.928,s),
                     edge(rear-27,356,tail+21,108,outer*.831,s),
                     edge(rear,378,tail,98,outer*.708,s)))
    if key not in CHEEKS:a.skin('Cockpit shoulder rail',3,rows,steps=4,around=2)
    body=a.pieces[-1]
    # Fixings and retained panel joints follow the parametric skin. Use
    # a consistent sample on each spline to register a real screw seat.
    points,normals,_=sample(body)
    if key in LIPS:joint(a,key,s,points,normals)
    column=5 if key in LIPS else 2
    bolts={'haas':(-138,-25,68,340,484,614,775,911),'ferrari':(-81,51,452)}
    for xn in bolts.get(key,(-81,51,329)):
        i=np.argmin(abs(points[:,column,0]-xn))
        n=normals[i,column]
        n=n*np.sign(s*n[2])
        fastening(a,points[i,column],n,4.2 if key=='haas' else 3.34)
    if key=='cadillac':
        for x in (703,759,815,871):
            g=.142*(x-649.)
            z=368-g
            a.loft('Extractor return',8,[(482+g,x-8,x+6,9,s*(z-19)),
                (506+g*.79,x-10,x+9,13,s*(z-22)),
                (691-g*.27,x-13,x+8,13,s*(z-23)),
                (713-g*.27,x-8,x+4,11,s*(z-26))],.32,12,axis=1,steps=3)
        for i in range(3):
            h=505+i*83
            a.loft('Horizontal exit vane',3,[(896,h-27,h+14,21,s*310),
                (933,h-31,h+18,24,s*318),(1021,h-27,h+18,24,s*296),
                (1139,h-31,h+13,15,s*280),(1292,h-48,h-11,14,s*222),
                (1384,h-62,h-37,12,s*171)],.308,12,steps=4)


def join(a,car,s,pod):
    """Retention points and rebate along a removable cooling cover."""
    # Referencing the spline rings keeps the sizes in millimetres and
    # prevents a floating decal or a new gasket on the opposite skin.
    x0,phase={
        'mercedes':(291,0),'ferrari':(327,1),'mclaren':(541,2),
        'redbull':(337,1),'aston_martin':(711,2),'alpine':(659,0),
        'williams':(254,1),'rb':(281,2),'haas':(-23,0),
        'audi':(-81,1),'cadillac':(336,2)
    }[car.id]
    # The cover returns into the mould just behind the screw row.
    from track_hardware import latch
    width=(3.6,3.35,3.05)[phase]
    pod.seams=((x0+16.,width,1.92+.13*phase),)
    v,n,_=sample(pod)
    # A row of small flush screws at the front/rear sidebox overlap.
    # Use the convex wall, avoiding the open rim and deep undercut.
    i=int(np.argmin(abs(v[:,0,0]-x0)))
    for j in (4+phase,1,68-phase,65-phase):
        normal=n[i,j]*np.sign(n[i,j,2]*s)
        if j in (1,65-phase):
            latch(a,'Sidebox latch',v[i,j],normal,6.1,.37*s)
        else:
            fastening(a,v[i,j],normal,3.68)
    if car.id=='audi':
        # Oval service cap just in front of the wordmark. Use a local
        # tangent frame on the reshaped flank for both the seal and plate.
        d=np.hypot(v[:,:,0]+231.,v[:,:,1]-546.)+np.maximum(0.,530.-s*v[:,:,2])
        ii,jj=np.unravel_index(np.argmin(d),d.shape)
        axis=n[ii,jj]*np.sign(n[ii,jj,2]*s)
        chord=np.cross(np.array([0.,float(s),0.]),axis)
        chord/=np.linalg.norm(chord)
        up=np.cross(axis,chord)*s
        point=v[ii,jj]+(-231.-v[ii,jj,0])*chord+(546.-v[ii,jj,1])*up
        t=np.linspace(0.,np.pi*2,20,endpoint=False)
        def ellipse(z,x,y):
            return (point+z*axis+(x*np.cos(t))[:,None]*chord+
                    (y*np.sin(t))[:,None]*up)
        a.skin('Sidepod access seal',8,[ellipse(-15,44,19),
               ellipse(-3,49,21),ellipse(1,47,21),ellipse(2,46,19)],steps=4)
        a.skin('Sidepod access cover',6,[ellipse(-1,43,18),ellipse(2,45,17),
               ellipse(5.8,42,16),ellipse(8,36,12),ellipse(8.6,19,7)],steps=4)
        a.rod('Cover keyway',7,point+axis*6.-chord*16.-up*3.,
              point+axis*6.+chord*16.-up*3.,3.05,3.01,n=10)
        # Quarter-turn latch. Seat the concentric shoulder in the
        # returned skin rather than at the nominal outer extent.
        d=np.hypot(v[:,:,0]-185.,v[:,:,1]-206.)+np.maximum(0.,600.-s*v[:,:,2])
        ii,jj=np.unravel_index(np.argmin(d),d.shape)
        p=v[ii,jj]
        axis=n[ii,jj]*np.sign(n[ii,jj,2]*s)
        a.rod('Inspection latch bezel',6,p-axis*11,p+axis*.9,21,18.3,28)
        a.rod('Inspection latch rim',18,p+axis*.5,p+axis*1.4,16.9,n=28)
        a.rod('Inspection latch socket',8,p+axis*.6,p+axis*1.6,13.4,n=24)
