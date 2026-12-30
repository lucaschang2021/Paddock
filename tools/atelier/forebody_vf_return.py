"""VF-26. Short paired covers in the shadow of the Halo front foot.

The initial returns extended ahead of the camera by 28 to 37 mm. Both
race photographs show the white crown again by the end of the post.
Leave the nose, fillet, camera housing and the black post untouched.
"""
from dataclasses import replace
import numpy as np

from geometry import axial, periodic
from forebody_cowl import reference, GUIDE, RING, NAME, pair as original

CODE = 'VF-26'
# Half-width, lead behind camera, chord, outer setback, camber heights.
SPEC = (94., 9., 91., 16., 5.9, 4.8, 3.7)
RESIN = ('17191d', .337, .068, .162)


def pair(parts, spec=SPEC):
    height, cam = reference(parts)
    span, setback, chord, rake, h0, hm, h1 = spec
    t = GUIDE[:, None]
    inside = cam[:,2].max()+.89
    z = inside+(span-inside)*t
    foot = np.maximum(0,1.-t/.054)**2
    cap = np.maximum(0,1.-(1.-t)/.077)**2
    shoulder = 4.*t*(1.-t)
    start = cam[:,0].min()+setback+rake*t*t+3.*shoulder+3.6*foot+4.8*cap
    length = chord*(1.-.28*t**1.5)-6.8*foot-8.6*cap
    x = start+length*RING[:,0]
    z = np.broadcast_to(z,x.shape)
    crown = h0+(h1-h0)*t+(hm-.5*(h0+h1))*shoulder
    rise = crown*(1.-.20*foot-.25*cap)*RING[:,1]
    # Seat the rolled underside on the fitted envelope of both nose
    # and cockpit rail. Preserve the camber on each radial section.
    net = np.stack((x,height(x,z)+.58+rise,z),axis=2)
    a,b = axial(len(GUIDE),5)[0],periodic(len(RING),4)[0]
    def section(i):
        return a@net[:,:,i]@b.T
    skin = height(section(0),section(2))
    for _ in range(6):
        correction = .55-(section(1)-skin).min(axis=1)
        if np.abs(correction).max()<.02:
            break
        net[:,:,1] += .86*np.linalg.lstsq(a,correction,rcond=None)[0][:,None]
    assert (section(1)-skin).min()>.42
    reflected = net[::-1].copy()
    reflected[:,:,2] *= -1.
    out = []
    for old, clipped in zip(original(CODE,parts),(reflected,net),strict=True):
        assert old.name==NAME and old.data[0].shape==clipped.shape
        assert abs(clipped[:,:,2]).max()<=span+.001
        assert clipped[:,:,0].min()>cam[:,0].min()+6.
        assert clipped[:,:,0].max()<cam[:,0].max()
        out.append(replace(old,data=(clipped,*old.data[1:])))
    return out
