"""Alpine exhibition profile, measured in chassis millimetres.

Lay the upper and lower fairings against a shared set of stations. Step
the two pylons up from their unchanged feet and move both latch stacks
with their original local frames. The actuator shaft stays in its bearing.
"""
from dataclasses import replace
import numpy as np

# Corrections to the first photo pass, nose to cockpit. At the axle only
# the shoulder changes. All original upper and lower heights persist there.
KEEL=(35.1,34.2,29.7,27.,5.4,0.,0.,0.,0.)
CROWN=(25.,11.,0.,-2.,-1.,0.,0.,0.,0.)
SHOULDER=(0.,-1.,-4.,-4.,-6.,-5.,-6.,-16.,-13.)
SUPPORT={'Central flap housing':18.,'Nose pylon':28.}
PILOTS=((50.6,219.2),(145.9,247.3),(338.4,286.1))


def contour(part):
    original=part.data[0]
    v=original.copy()
    for j,(dy,cap,change) in enumerate(zip(KEEL,CROWN,SHOULDER,strict=True)):
        y=v[j,:,1]
        t=(y-y.min())/np.ptp(y)
        y+=dy*(1.-t)+cap*t
        v[j,:,2]*=1.+change/v[j,:,2].max()
    assert np.array_equal(v[:,:,0],original[:,:,0])
    assert np.array_equal(v[5:,:,1],original[5:,:,1])
    assert np.array_equal(v[len(KEEL):],original[len(KEEL):])
    mirror=(16-np.arange(32))%32
    assert np.allclose(v[:9],v[:9,mirror]*[1.,1.,-1.],atol=1.e-7,rtol=0.)
    return replace(part,data=(v,*part.data[1:]))


def extend(part):
    # A common affine transform on each section preserves the planar caps.
    p=part.data[0].copy()
    y=p[...,1]
    low=y.min()
    y+=SUPPORT[part.name]*((y-low)/np.ptp(y))
    assert y.min()==low
    return replace(part,data=(p,*part.data[1:]))


def install(old,new):
    from forebody_datum import seat,placements
    new[0]=contour(new[0])
    loc=placements(old[0],new[0])
    assert abs(loc['mast'])<1.e-9
    ids=[0]
    for i,p in enumerate(old):
        if p.name in ('Flush adjuster bezel','Flush adjuster socket') and p.kind=='rod' and abs(p.data[0][0]+2588.9)<12.:
            new[i]=seat(p,loc['cap'])
        elif p.name in SUPPORT:
            new[i]=extend(p)
        elif p.name.startswith('Nose quarter turn'):
            anchor=p.data[0].reshape(-1,3).mean(axis=0)
            assert abs(anchor[0]+1831.)<12. and abs(anchor[2])>100.
            new[i]=seat(p,loc['left' if anchor[2]<0. else 'right'])
        else:continue
        ids.append(i)
    assert len(ids)==14
    return ids


def drill(raw):
    from forebody_stud import field
    ray=field(raw)
    return [ray([s-2910.5,170.*sign,y],[0.,-sign,0.],130.)
            for sign in (-1.,1.)for s,y in PILOTS]


def latches(raw,parts,jobs,modes,mates):
    from step import build
    from forebody_arch import trim,mass
    for i in (1006,1010):
        cup,ring,one,two=(build(parts[j],0.) for j in range(i,i+4))
        jobs[i]=trim(cup,[raw,ring])
        jobs[i+1]=trim(ring,[one,two])
        jobs[i+2]=one
        jobs[i+3]=two
        assert .09<mass(jobs[i])/mass(cup)<1.
        assert .45<mass(jobs[i+1])/mass(ring)<1.
        for j in range(i,i+4):modes[j]=(4,0)
        mates.extend([(i,0,True),(i,i+1,True),(i+1,i+2,True),(i+1,i+3,True)])
