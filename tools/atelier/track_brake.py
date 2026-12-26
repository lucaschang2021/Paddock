"""Six opposed pistons, two pad tracks, a vented disc and a hollow drum.

The disc and rim datums come from running_gear. The shape of the casting,
mounting bridge, fluid pipe and bleeders is a visual reconstruction.
Dimensions are local to the outer nominal wheel datum, in millimetres.
"""
import math
import numpy as np

from track_hardware import turned


def carrier(turn,d):
    # Leave the outboard bowl clear for the disc and opposing pistons.
    # The upright still engages the bore and the vane on the back face.
    turn('Brake shroud',0,[(47,-d+12),(47,d-157),(52,d-150),
         (172,d-150),(186,d-149),(191,d-142),(192,d-77),
         (194,d-66),(197,d-65),(199,d-69),(200,-d+1),(44,-d+1)],72)
    turn('Spindle bearing drum',6,[(28,d-165),(43,d-165),(49,d-158),
         (54,d-143),(58,d-118),(58,d-76),(54,d-65),(48,d-64),
         (33,d-66),(28,d-89)],48,True)


def caliper(a,x,y,z,d,s):
    offset=z+d
    def polar(angle,r,depth):
        t=math.radians(angle)
        return np.array([x+r*math.cos(t),y+r*math.sin(t),s*(offset+depth)])
    def arm(name,mat,angle,lower,upper,inside,outside,fillet,wedges=14,shape=True):
        # Radial cross sections. Both edges of each end cap are planar.
        rows=[]
        for u in np.linspace(-1,1,wedges+1):
            t=angle*u
            taper=max(0.,(abs(u)-.71)*3.448)
            b=inside+((4.6+1.23*math.cos(6.*u))*taper**2 if shape else 0)
            h=outside-((10.4*taper**2+2.6*(.5-.5*math.cos(5.6*math.pi*u))) if shape else 0)
            f=fillet
            a0=lower+(.29*taper if shape else 0.)
            a1=upper-(.55*taper if shape else 0.)
            coords=[(b,a0+f),(b+.24*f,a0+.22*f),(b+f,a0),
                    (b+(h-b)*.49,a0),(h-f,a0),(h-.22*f,a0+.24*f),
                    (h,a0+f),(h,a1-f),(h-.24*f,a1-.22*f),(h-f,a1),
                    (b+(h-b)*.51,a1),(b+f,a1),(b+.22*f,a1-.24*f),(b,a1-f)]
            rows.append([polar(t,*pair) for pair in coords])
        a.skin(name,mat,rows,steps=2,around=1)
    def bolt(label,m,angle,r,lo,hi,rr,r2=None,n=12):
        a.rod(label,m,polar(angle,r,lo),polar(angle,r,hi),rr,r2,n=n)
    arm('Brake caliper',25,38.5,-138.7,-106.5,108.,184.7,4.6)
    arm('Brake caliper',25,38.5,-59.6,-44.,108.,184.7,3.8)
    # 0.7 mm cold running gap to the two friction faces at -104 and -62.
    arm('Caliper inner pad',8,34.5,-110.,-104.7,113.,160.,1.35,12,False)
    arm('Caliper outer pad',8,34.5,-61.3,-56.,113.,160.,1.35,12,False)
    for angle,r in [(-20.2,18.8),(0.,20.),(20.2,18.)]:
        for lo,hi,face in [(-52.,-39.4,-1.),(-128.,-141.,1.)]:
            bolt('Caliper piston housing',25,angle,136.,lo,hi,r+1.,r-1.4,18)
            bolt('Piston retaining ring',7,angle,136.,hi+3.1*face,hi-1.6*face,r-5.,r-6.,18)
            bolt('Caliper piston cap',6,angle,136.,hi+face,hi-2.6*face,r-8.,r-8.,16)
            bolt('Caliper cap drive',8,angle,136.,hi-1.6*face,hi-3.06*face,3.6,n=6)
    # Two radial mounting ears connect to the carrier behind the inboard jaw.
    # The pad-retaining cross bolts pass beyond the 164 mm rotor radius.
    for k in (-1,1):
        bolt('Caliper carrier ear',6,26*k,153.,-154.,-131.,12.8,15.2,16)
        angle=k*27.
        n=np.array([0.,0.,s])
        pos=polar(angle,174.,-43.)
        turned(a,'Caliper bridge bolt',7,pos,n,[(-8.,6.4),(-1.4,6.55),
               (.68,6.7),(1.29,5.67),(1.37,3.9),(.7,3.26),(-.15,3.2)],12)
        bolt('Caliper bridge socket',8,angle,174.,-45.,-42.9,3.2,n=6)
        bolt('Caliper pad retaining pin',7,k*11.,171.5,-118.,-53.,3.9,n=12)
    # Three compact bridges clear the outer disc, leaving two open windows.
    for angle in (-27.,0.,27.):
        rad=math.radians(angle)
        u=np.array([math.cos(rad),math.sin(rad),0.])
        v=np.array([-u[1],u[0],0.])
        theta=np.arange(14)*math.tau/14
        xx=np.sign(np.cos(theta))*np.abs(np.cos(theta))**.46
        yy=np.sign(np.sin(theta))*np.abs(np.sin(theta))**.52
        rows=[]
        for w,thick,gauge in [(-121.,9.8,13.9),(-107.,9.4,13.3),(-96.,8.8,9.7),
                               (-78.,8.71,9.4),(-61.,9.45,11.4),(-51.,9.6,13.43)]:
            rows.append(polar(angle,176.5,w)+u*xx[:,None]*thick+v*yy[:,None]*gauge)
        a.skin('Caliper bridge',25,rows,steps=3,around=1)
    # A thin bent equaliser follows the exposed face. Swaged sleeves and
    # an offset bleed nipple sit on the flat beyond the piston bores.
    a.pipe('Caliper crossover',7,[polar(t,r,w) for t,r,w in
           [(-32.,145.,-53.),(-32.,152.,-40.8),(-27.,159.,-38.5),(-19.,161.,-38.1),
            (-10.,163.,-38.3),(0.,164.,-38.1),(10.,163.,-38.3),(19.,161.,-38.1),
            (27.,159.,-38.5),(32.,152.,-40.8),(32.,145.,-53.)]],2.23,n=9,steps=2)
    for k in (-1,1):
        bolt('Caliper union',6,32*k,147.,-50.,-40.,5.8,n=6)
    bolt('Bleed screw boss',25,32.,125.,-51.,-42.,8.3,7.2)
    bolt('Bleed screw nut',7,32.,125.,-43.,-37.8,5.84,n=6)
    bolt('Bleed dust cap',8,32.,125.,-38.1,-34.1,3.85,3.33)
