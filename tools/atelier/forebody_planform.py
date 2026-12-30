"""Team-specific periodic cubic sections, Y up in chassis mm."""
import numpy as np
from dataclasses import replace
# First editable row, its successive control half-widths, keel and crown deltas.
DIES={
    'R26':(7, (45.06,57.19,76.76,107.79,119.,140.19,148.), (-17.,-31.,-21.,0.), (4.,9.,7.,0.)),
    'MAC-26':(0, (22.,51.,83.,108.,118.,139.52,136.), (-46.,-40.,-21.,-1.), (6.,9.,7.,0.)),
    'A526':(0, (15.,50.,92.,113.5,126.), (-3.4,-4.7,-1.), (30.,48.,52.,43.,33.)),
}
def form(net,c,recipe=DIES):
    m,widths,floor,roof=recipe[c]
    v=net.copy()
    for p,w in zip(v[m:m+len(widths)],widths,strict=True):
        p[:,2]*=w/p[:,2].max()
    # Leave the rear control ring and the lock-bearing part of the
    # shoulder unaltered. The extra breadth rolls out at the corner.
    if c in ('R26','MAC-26'):
        ix=m+len(widths)-1
        delta=v[ix,:,2]-net[ix,:,2]
        weight=np.ones(32)
        weight[3:14]=0.
        weight[[1,15]]=.79
        weight[[2,14]]=.36
        v[ix,:,2]=net[ix,:,2]+weight*delta
        assert np.array_equal(v[ix,3:14],net[ix,3:14])
    for sign,profile in [(-1.,floor),(1.,roof)]:
        for p,delta in zip(v[m:],profile):
            y=p[:,1];dist=np.maximum((y-y[0])*sign,0.)
            y+=delta*(dist/dist.max())**1.4
    blend={'R26':(.3,.85,1.,.93,.35),'MAC-26':(.38,.75,.9,.95,.86,.15),
           'A526':(.25,.27,.13)}[c]
    for p,b in zip(v[m:],blend):
        y=p[:,1];z=p[:,2];r=np.minimum(1.,np.abs(z)/z.max())
        low=y.min();high=y[0]
        wall=low+(high-low)*(1.-np.maximum(1.-r*r,0.)**{"R26":.78,"MAC-26":.52,"A526":.5}[c])
        y[17:]=(1.-b)*y[17:]+b*wall[17:]
    assert np.array_equal(v[:m],net[:m])
    assert np.array_equal(v[m+len(widths):],net[m+len(widths):])
    assert np.array_equal(v[:,:,0],net[:,:,0])
    mirror=(16-np.arange(32))%32
    # Verify the actual change. The inherited tail is preserved bit for bit.
    delta=v-net
    assert np.allclose(delta,delta[:,mirror]*[1.,1.,-1.],atol=1.e-7,rtol=0.)
    assert np.allclose(v[m:m+len(widths)],v[m:m+len(widths),mirror]*[1.,1.,-1.],atol=1.e-7,rtol=0.)
    return v
def reform(part,code):
    return replace(part,data=(form(part.data[0],code),*part.data[1:]))
