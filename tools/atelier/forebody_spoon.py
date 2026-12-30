"""Alpine oval centre section, chassis coordinates in mm.

The upper lip has a short centre crown between the support feet. Shoulders
stop at pole 9 except for the two central rows. Preserve the actual wing
seat, incidence axis and skin behind this local patch.
"""
from dataclasses import replace
import numpy as np

CODE='A526'
PLANE=964
IDS=(PLANE,)


def ease(t):
    t=np.clip(t,0.,1.)
    return t*t*t*(10.-15.*t+6.*t*t)


# Constrained curvature fit at the seven innermost pairs of wing sections.
# Values are pole corrections in mm. Freeze the solved values so different
# BLAS implementations produce identical STEP and mobile manufacturing nets.
FAIR=np.array([
    [-0.05460588,-0.01802729,-0.0695369,-0.02875163,0.10757926,0.14932164,0.06303049,0.16972234,-0.2339342,-2.04863373],
    [1.59250508,0.29507104,1.16325515,1.39212767,0.57829891,-0.4734436,-2.76403201,-5.05621724,0,0],
    [1.96295476,1.46219317,1.61128864,1.90449356,1.57461595,0.83220754,-0.45806098,-1.74122884,0,0],
    [0.88608855,1.93773273,1.64336974,1.96851168,2.01449702,1.42739638,0.93475269,0.92941724,0,0],
    [0.387534,1.09341103,1.09520026,1.18080919,1.17184096,0.77920469,0.4212868,0.40619307,0,0],
    [0.17368912,0.48880945,0.2098578,0.79164717,0.74739955,0.41474613,0.09904778,0.00813361,0,0],
    [0.00304999,0.98632941,-0.05708122,0.29772649,0.55559562,0.42829122,0.18238165,-0.08449776,0,0],
],float)


def form(part,lead=16.29,rise=3.45,reach=209.,lip=.975,depth=1.):
    net,steps,around=part.data
    assert part.name=='Main plane' and net.shape==(52,28,3) and (steps,around)==(3,1)
    v=net.copy()
    z=abs(net[:,0:1,2])
    f=1.-ease(z/reach)
    tongue=1.-ease((z-10.)/90.)
    narrow=1.-ease((z-10.)/27.)
    # Upper shoulder fitted inside original mounting footprint.
    x=np.array([0.,.2,.8,1.9,3.6,6.2,9.7,14.5,20.95])
    y=np.array([0.,2.1,3.59,4.66,5.31,5.74,5.94,6.13,6.29])
    crown=np.array([0.,1.18,2.59,4.06,5.56,7.27,9.02,10.76,12.44])
    sx=net[:,:1,0]-lead
    sy=net[:,:1,1]+rise
    v[:,:9,0]+=f*(sx+x-net[:,:9,0])
    v[:,:9,1]+=f*(sy+y+lip*tongue*crown-net[:,:9,1])
    v[:,9:12,0]+=f*narrow*[1.,-2.,-5.]
    v[:,9:12,1]+=f*narrow*lip*[14.15,14.56,8.35]
    v[:,9:10,1]+=f*(tongue-narrow)*lip*14.15
    v[:,6:10,0]+=f*(1.-narrow)*[-1.5,-2.5,-2.,.75]
    v[:,-6:,0]-=f*lead*np.array([0.,.11,.25,.93,.973,.998])
    v[:,-6:,1]+=f*depth*np.array([0.,-6.7,-14.75,-2.04,-1.65,rise-3.07])
    assert np.allclose(v,v[::-1]*[1.,1.,-1.])
    assert np.array_equal(v[:,12:23],net[:,12:23])
    assert abs(v[:,:,0].min())<=2910.
    return replace(part,data=(v,steps,around))


def spoon(part):
    rough=form(part)
    v,n,r=rough.data
    v[26:33,2:12,1]+=FAIR
    v[19:26,2:12,1]+=FAIR[::-1]
    assert np.allclose(v,v[::-1]*[1.,1.,-1.])
    assert np.array_equal(v[:,12:23],part.data[0][:,12:23])
    return replace(part,data=(v,n,r))


def apply(car,parts):
    assert car.code==CODE and parts[PLANE].group==1
    now=parts.copy()
    now[PLANE]=spoon(parts[PLANE])
    return now
