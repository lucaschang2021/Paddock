"""Parametric primitives shared by OpenCascade and the display tessellator.

Millimetres, +Y up, -X forward. Axial sections are control polygons, not
tessellated polylines. Periodic cubic sections have no split along the spine.
"""
from dataclasses import dataclass
from functools import lru_cache
import math

import numpy as np


def unit(a):
    return a / np.maximum(1e-12, np.linalg.norm(a, axis=-1, keepdims=True))


def signed_power(a, n):
    return np.sign(a) * np.abs(a)**n


def section(x, floor, roof, half, offset=0, power=.62, n=20):
    """Rounded rectangular frame in YZ. Starts outboard, traverses the crown."""
    t = np.arange(n) * (math.tau / n)
    return np.column_stack((np.full(n, x),
        (floor + roof)/2 + (roof - floor)/2 * signed_power(np.sin(t), power),
        offset + half * signed_power(np.cos(t), power)))


def basis(direction):
    axis = unit(np.array(direction, dtype=float))
    a = unit(np.cross(axis, [0, 1, 0] if abs(axis[1]) < .92 else [1, 0, 0]))
    return a, np.cross(axis, a)


@dataclass
class Piece:
    name: str
    group: int
    material: int
    kind: str
    data: tuple
    # First fractions of the longitudinal parameter may use a second
    # material for the recessed dark throat and the rolled lip.
    lining: tuple = ()
    camber: float = 0.
    # Samples per knot interval on smooth surfaces of revolution. Normals
    # always use the analytic tangent, even on hidden wheel components.
    meridian_samples: int = 2
    seams: tuple = ()  # (mean station, full reveal width, return depth), mm
    seam_axis: int = 0
    packed_fan: bool = False  # solve both end caps on both precision grids
    section_samples: tuple = ()  # extra circumferential B-spline parameters


class Assembly:
    def __init__(self):
        self.pieces = []
        self.group = 0

    def skin(self, name, m, rows, steps=3, around=2, lining=(), packed_fan=False):
        a = np.array(rows, dtype=float)
        assert a.ndim == 3 and a.shape[-1] == 3 and len(a) > 1 and len(a[0]) > 3
        self.pieces.append(Piece(name, self.group, m, 'skin', (a, steps, around), lining, packed_fan=packed_fan))

    def loft(self, name, m, rows, power=.62, n=20, axis=0, steps=3, around=2):
        frames = np.array([section(*row, power=power, n=n) for row in rows])
        if axis != 0:
            frames[:, :, [0, axis]] = frames[:, :, [axis, 0]]
        self.skin(name, m, frames, steps, around)

    def box(self, name, m, x, y, z, length, height, width):
        r = min(8, height*.21, length*.17, width*.23)
        self.loft(name, m, [(x-length/2,y-height/2+r,y+height/2-r,width/2-r,z),
            (x-length/2,y-height/2,y+height/2,width/2,z),
            (x+length/2,y-height/2,y+height/2,width/2,z),
            (x+length/2,y-height/2+r,y+height/2-r,width/2-r,z)],
            power=.24, n=12, steps=4, around=1)

    def rod(self, name, m, start, end, r, r2=None, n=12, squash=1):
        a, b = np.array(start, dtype=float), np.array(end, dtype=float)
        r2 = r if r2 is None else r2
        assert np.linalg.norm(a-b) > .01 and min(r,r2) > 0
        if squash == 1:
            self.pieces.append(Piece(name, self.group, m, 'rod', (a, b, r, r2, n)))
        else:
            u, v = basis(b-a)
            t = np.arange(n)[:,None] * math.tau/n
            ring = u*np.cos(t) + squash*v*np.sin(t)
            self.skin(name, m, (a+r*ring, b+r2*ring), 1, 1)

    def pipe(self, name, m, path, r, squash=1, n=12, steps=4, around=1):
        p = np.array(path, dtype=float)
        d = unit(np.gradient(p, axis=0))
        u, _ = basis(d[0])
        t = np.arange(n)[:,None] * (math.tau/n)
        rows = []
        for pos, tangent in zip(p,d):
            v = unit(np.cross(tangent, u))
            u = np.cross(v,tangent)
            rows.append(pos + r*(u*np.cos(t)+squash*v*np.sin(t)))
        self.skin(name, m, rows, steps, around)

    def lathe(self, name, m, x, y, z, sign, profile, n=72, smooth=False):
        # Closed profile of (radius, axial distance from the wheel centre).
        profile = np.asarray(profile, dtype=float)
        self.pieces.append(Piece(name, self.group, m, 'lathe', (x, y, z, sign, profile, n, smooth)))


@lru_cache(None)
def section_parameters(n, steps, extra=()):
    t=np.arange(n*steps)/steps
    if not extra:return t
    t=np.sort(np.r_[t,np.asarray(extra,float)])
    if t[0]<0 or t[-1]>=n or not np.all(np.diff(t)>1.e-7):
        raise ValueError('Invalid additional section sample')
    return t


@lru_cache(None)
def periodic(n, steps, extra=()):
    # Exact uniform cubic basis and analytic tangent around the section.
    u = section_parameters(n,steps,extra)
    j = u.astype(int)
    t = u-j
    ids = (j[:,None] + np.arange(-1,3)) % n
    w = np.zeros((len(j),n))
    d = w.copy()
    w[np.arange(len(j))[:,None],ids] = np.stack([
        (1-t)**3, 3*t**3-6*t**2+4, -3*t**3+3*t**2+3*t+1, t**3], axis=1)/6
    d[np.arange(len(j))[:,None],ids] = np.stack([
        -(1-t)**2, 3*t**2-4*t, -3*t**2+2*t+1, t**2], axis=1)/2
    return w,d


@lru_cache(None)
def axial(n, steps):
    degree = min(n-1,3)
    spans = n-degree
    knots = np.r_[[0]*degree, np.arange(spans+1), [spans]*degree]
    t = np.linspace(0,spans,spans*steps+1)[:,None]
    # Cox-de Boor for the clamped knot vector, including its last endpoint.
    w = ((t>=knots[:-1]) & (t<knots[1:])).astype(float)
    w[-1,n-1] = 1
    for k in range(1,degree+1):
        size = len(knots)-k-1
        left = w[:,:-1]/np.maximum(1,knots[k:k+size]-knots[:size])
        right = w[:,1:]/np.maximum(1,knots[k+1:]-knots[1:size+1])
        w = (t-knots[:size])*left + (knots[k+1:]-t)*right
    return w, degree*(left-right)


def turn_hub(position,cy,cz,angle):
    c,s=math.cos(angle),math.sin(angle)
    x,y,z=np.moveaxis(position,-1,0)
    return np.stack((x,cy+c*(y-cy)-s*(z-cz),cz+s*(y-cy)+c*(z-cz)),axis=-1)


def sample(piece):
    """Returns an ordered strip, outward normals and whether to close the ends."""
    if piece.kind in ('tyre','periodic'):
        poles,steps,around=piece.data
        a,da=periodic(len(poles),steps)
        b,db=periodic(len(poles[0]),around)
        rings=(a@poles.reshape(len(poles),-1)).reshape(len(a),-1,3)
        p=b@rings
        du=db@rings
        dv=b@(da@poles.reshape(len(poles),-1)).reshape(len(a),-1,3)
        normals=unit(np.cross(du,dv))
        return np.concatenate([p,p[:1]]),np.concatenate([normals,normals[:1]]),False
    if piece.kind == 'skin':
        poles, steps, around = piece.data
        if piece.seams:
            from track_mould import refine, stations
            poles,knots=refine(poles,piece.seams,piece.seam_axis)
            a,da=stations(tuple(knots),steps,tuple(poles[:,:,piece.seam_axis].mean(axis=1)))
        else:
            a, da = axial(len(poles), steps)
        b, db = periodic(len(poles[0]), around, piece.section_samples)
        rings = a @ poles.reshape(len(poles),-1)
        rings = rings.reshape(len(a),-1,3)
        p = b @ rings
        du = db @ rings
        dv = b @ (da @ poles.reshape(len(poles),-1)).reshape(len(a),-1,3)
    elif piece.kind == 'rod':
        a,b,r0,r1,n = piece.data
        u,v = basis(b-a)
        t = np.arange(n)[:,None]*math.tau/n
        ring = u*np.cos(t)+v*np.sin(t)
        p = np.stack([a+r0*ring,b+r1*ring])
        du = -u*np.sin(t)+v*np.cos(t)
        dv = p[1]-p[0]
    else:
        x,y,z,sign,profile,n,smooth = piece.data
        t = np.arange(n)*math.tau/n
        if smooth:
            b,db = periodic(len(profile),piece.meridian_samples)
            path, tangent = b @ profile, db @ profile
        else:
            # Preserve sharp creases of the machined metal on the rims.
            path = np.stack((profile,np.roll(profile,-1,axis=0)),axis=1).reshape(-1,2)
            tangent = np.repeat(np.roll(profile,-1,axis=0)-profile,2,axis=0)
        r,depth = path.T[:,:,None]
        dr,dh = tangent.T[:,:,None]
        p = np.stack(np.broadcast_arrays(x+r*np.cos(t), y+r*np.sin(t), z+sign*depth),axis=-1)
        du = np.column_stack((-np.sin(t),np.cos(t),np.zeros_like(t)))
        dv = np.stack(np.broadcast_arrays(dr*np.cos(t),dr*np.sin(t),sign*dh),axis=-1)
        if smooth:
            p = np.concatenate((p,p[:1]))
            dv = np.concatenate((dv,dv[:1]))
    normal = unit(np.cross(du,dv))
    if piece.camber:
        p=turn_hub(p,y,z,piece.camber)
        normal=turn_hub(normal,0,0,piece.camber)
    return p, np.broadcast_to(normal,p.shape), piece.kind != 'lathe'


def cap(ring):
    """Triangulate a planar boundary, including cambered and concave profiles."""
    # Project onto the best coordinate plane, preserving boundary order.
    area = np.cross(ring, np.roll(ring,-1,axis=0)).sum(axis=0)
    outward = unit(area)
    axes = (np.argmax(abs(area)) + np.array([1,2])) % 3
    points = ring[:,axes]
    # Clip ears in order of largest signed area for stable, non-sliver triangles.
    indices = list(range(len(ring)))
    triangles = []
    sign = np.sign(area[np.argmax(abs(area))])
    def cross(a,b):
        return (a[...,0]*b[...,1] - a[...,1]*b[...,0]) * sign
    while len(indices)>3:
        xy = points[indices]
        a,c = np.roll(xy,1,axis=0),np.roll(xy,-1,axis=0)
        weights = cross(xy-a,c-xy)
        for j in np.argsort(-weights):
            if weights[j] <= 1e-10:
                raise ValueError('Degenerate or self-intersecting cap')
            left,right,mid = a[j],c[j],xy[j]
            if np.any((cross(mid-left,xy-left)>1e-8) & (cross(right-mid,xy-mid)>1e-8)
                      & (cross(left-right,xy-right)>1e-8)):
                continue
            triangles.append((indices[j-1],indices[j],indices[(j+1)%len(indices)]))
            indices.pop(j)
            break
    triangles.append(tuple(indices))
    return np.array(triangles), outward
