"""Moulded nose shoulders using the front-body references of Section C.

Coordinates in millimetres with Y up and Z transverse. This is an exterior
model. XC, XA and the height above the ground are installation estimates.
C3.7.1 / Appendix C2 §12 and reference surface 7, issue 21. Track only.
"""
from functools import lru_cache
import numpy as np

XC = 178.
GROUND = 36.

def nose_frame(car):
    # Exterior seam of a removable cover does not locate the impact face.
    # Same reference for every car, 145 mm ahead of XF. See C2.3.4-5.
    xa = car.front - 145.
    assert 1830. <= XC-xa <= 2030.
    return xa

def plan_limits(car):
    f = car.front
    return np.array([[f-1200.,0.], [f-1175.,100.], [XC-2030.,134.], [XC-1330.,190.]])


@lru_cache(None)
def halfplanes(n):
    theta = (np.arange(n)+.5)*(2.*np.pi/n)
    normals = np.column_stack((np.cos(theta),np.sin(theta)))
    inv = np.linalg.inv(np.stack([np.roll(normals,1,axis=0),normals],axis=1))
    return normals,inv


def round_section(row, width, low, high, radius, sharpness):
    # Intersect the supports of a convex core inflated with a circular return.
    # Identical tangent order on all stations preserves the two vertical flanks.
    n = len(row)
    normal, inv = halfplanes(n)
    centre = .5*(low+high)
    limit = .5*(high-low)
    radius = min(radius, .97*limit)
    s,t = row[:,2],row[:,1]
    scale = np.array([width,limit])
    guide = np.column_stack((s/s.max(), 2.*(t-t.min())/np.ptp(t)-1.))
    reduced = (scale-radius)
    envelope = (guide*reduced @ normal.T).max(axis=0)
    box = abs(normal)@reduced
    if sharpness < 0.:
        inner = np.linalg.norm(normal*reduced,ord=2.65,axis=1)
        h = radius + envelope*(1.+sharpness)-inner*sharpness
    else:
        h = radius + envelope*(1.-sharpness)+box*sharpness
    outer = np.einsum('kij,kj->ki',inv,np.column_stack((np.roll(h,1),h)))
    # Make left and right bitwise symmetric and restore the original meridians.
    opposite = (n//2-np.arange(n))%n
    a,b = outer.T
    f = row.copy()
    f[:,2] = .5*(a-a[opposite])
    f[:,1] = .5*(b+b[opposite])+centre
    return f


# Each row refers to an existing axial control station, from the nose
# cap to XF. Half-width, keel and crown offsets, return radius in mm,
# and blend towards a squarer (+) or more elliptical (-) shoulder.
# None retains the angular net and deck of the original short tip.
# Values fitted to photographed upper and lower returns. For the
# visible edge readings and mounting checks see track_nose_check.
# The R26 and VCARB 03 rim guides allow for the rolled intake lip,
# including enough axial travel between rings on the 1/8 mm grid.
STATIONS = {
    'mercedes': (
        (  37.50,   0.00,   0.00,   None,   None),
        (  60.50,   0.00,   0.00,   None,   None),
        (  83.00,   0.00,   0.00,   None,   None),
        (  97.00,   0.00,   0.00,   None,   None),
        ( 107.60,   0.00,   0.00,   None,   None),
        ( 117.32,   0.00,   0.00,  47.04,  0.097),
        ( 121.37,  -2.61,   3.47,  53.00,  0.838),
        ( 136.48,   0.32,   8.50,  70.00,  0.125),
        ( 154.76,   0.00,   0.00,  72.00,  0.030),
    ),
    'ferrari': (
        (  47.81,   0.59,  -8.35,   8.45,  0.111),
        (  81.71,   4.39,  -5.67,   8.46,  0.111),
        ( 103.10,  -4.53,  -7.60,   9.33,  0.111),
        ( 109.91,  -9.42,  -1.10,  16.61,  0.683),
        ( 117.31,  17.59,   4.65,  47.04,  0.517),
        ( 125.59,  24.42,   8.00,  53.00,  0.003),
        ( 136.50,  22.01,   8.48,  70.00, -0.045),
        ( 154.97,  16.91,   8.48,  72.00,  0.030),
    ),
    'mclaren': (
        (  47.30,   0.00,   0.00,   None,   None),
        (  71.50,   0.00,   0.00,   None,   None),
        (  89.00,   0.00,   0.00,   None,   None),
        ( 106.92,   0.00,   0.00,   None,   None),
        ( 115.12,   0.00,   0.00,   None,   None),
        ( 125.62,  -1.26,  -8.75,  53.00,  0.368),
        ( 139.82,   1.57,   6.17,  70.00,  0.355),
        ( 162.92,   7.70,   8.21,  72.00,  0.030),
    ),
    'redbull': (
        (  74.20,  22.53,   6.76,   9.97,  0.173),
        (  93.94,  27.35,   1.99,   9.98,  0.173),
        ( 102.86,  19.72,  -6.58,  10.35,  0.173),
        ( 102.19, -11.33,  -3.98,  24.08,  0.756),
        ( 115.10, -28.21,   7.09,  49.86,  0.700),
        ( 123.46, -24.64,  -0.08,  53.00,  0.563),
        ( 133.56,  -5.19,  -7.25,  70.00,  0.485),
        ( 154.60,  12.00,   0.03,  72.00,  0.030),
    ),
    'alpine': (
        (  46.00,   8.00,   6.00,  10.70, -0.340),
        (  76.50,  17.60,   9.00,  15.00, -0.350),
        (  94.00,  22.00,  10.30,  16.00, -0.410),
        ( 103.50,   2.45,  13.50,  16.00, -0.270),
        ( 112.80,   1.38,  -3.50,  44.08, -0.210),
        ( 124.17,  -8.53,   1.06,  70.00,  0.063),
        ( 135.73, -17.34,  -1.74,  70.00,  0.005),
        ( 156.08,  -0.79,   0.71,  72.00,  0.030),
    ),
    'williams': (
        (  54.48,  18.02,   0.79,  10.94,  0.370),
        (  88.89,  23.62, -11.08,  10.95,  0.370),
        ( 105.36,  23.08, -12.60,  12.40,  0.370),
        ( 107.54,   0.86,   0.96,  18.40,  0.131),
        ( 106.87, -25.93,  -3.78,  27.36,  0.070),
        ( 115.54, -17.82,   3.25,  47.05, -0.026),
        ( 122.28,  -8.06,  -6.01,  53.00, -0.093),
        ( 133.87,   3.53, -12.91,  70.00,  0.125),
        ( 155.46,   0.00,   0.00,  72.00,  0.030),
    ),
    'rb': (
        (  73.74,   4.41,   4.21,   6.72,  0.291),
        (  99.91,   7.04,  -3.34,   6.78,  0.291),
        ( 101.15,   6.91,   1.41,   8.93,  0.291),
        ( 107.78,  -2.20,  -7.68,  18.24,  0.359),
        ( 109.05,  -5.27,  -3.90,  26.95,  0.311),
        ( 114.41, -15.05,  -0.59,  47.18,  0.658),
        ( 122.37, -11.87,  -0.92,  53.00,  0.595),
        ( 135.14,  -3.54,  -2.29,  70.00,  0.125),
        ( 156.11,   0.00,   0.00,  72.00,  0.030),
    ),
    'haas': (
        (  55.53,  12.06,  -3.27,   9.20,  0.707),
        (  83.46,  28.94, -15.27,   9.21,  0.707),
        (  95.69,  35.64,  -5.74,   9.47,  0.707),
        ( 100.02,   8.83,   2.27,  11.26, -0.564),
        ( 103.61,  -5.04,   0.21,  20.25, -0.878),
        ( 113.41, -15.55,   3.81,  46.95, -0.531),
        ( 122.89, -13.69,  -3.90,  53.00, -0.602),
        ( 136.02,  -6.22,   6.80,  70.00,  0.125),
        ( 155.61,   0.00,   0.00,  72.00,  0.030),
    ),
    'audi': (
        (  53.78,   5.37,   5.36,   6.47, -0.500),
        (  68.64,  20.11,  -0.19,   6.52, -0.500),
        (  90.03,  25.07,  -2.91,   6.74, -0.500),
        ( 104.61,   1.65,   4.69,   9.60, -0.999),
        ( 105.31, -22.75,  -2.35,  25.66, -1.012),
        ( 113.68, -25.67,   0.29,  47.03,  0.332),
        ( 122.85, -16.64,  -4.08,  53.00,  0.324),
        ( 135.52,   9.46,   4.24,  70.00,  0.125),
        ( 155.76,   0.00,   0.00,  72.00,  0.030),
    ),
    'cadillac': (
        (  55.07,  15.78,   0.03,   6.53,  0.367),
        (  85.99,  25.79,  -5.89,   6.55,  0.367),
        (  98.33,  14.49,   3.38,   6.81,  0.367),
        ( 101.73,  -3.14,   2.79,  10.84, -0.403),
        ( 104.60, -17.37,  -0.84,  23.27, -0.294),
        ( 113.98, -21.84,  -2.82,  47.03, -0.555),
        ( 122.49,  -9.21,  -4.97,  53.00, -0.656),
        ( 134.91,  11.53,  -8.47,  70.00,  0.125),
        ( 155.96,   0.00,   0.00,  72.00,  0.030),
    ),
}


def fair(car, grid):
    if car.id not in STATIONS:
        return grid
    out = grid.copy()
    table = STATIONS[car.id]
    assert len(grid[0])==32 and abs(grid[len(table)-1,0,0]-car.front)<.01
    shift = {'rb':43.5, 'redbull':8.}.get(car.id,0.)
    for i,(width,lift,rise,radius,mix) in enumerate(table):
        row = grid[i]
        x = row[0,0]
        t = np.clip((x-grid[0,0,0]-34.)/250.,0.,1.)
        if radius is None:
            # Preserve the W17 duct and the low arch over the McLaren
            # shoe. Carry the extra width further up the McLaren cheek.
            fraction = 1.
            if car.id=='mclaren':
                fraction = np.interp(x-car.front,[-1275,-1130,-1070,-950,-840],
                                     [.32,.43,.64,.91,1.])
                y = row[:,1]
                u = np.clip((y-y.min())/(np.ptp(y)*.72),0.,1.)
                fraction += (1.-fraction)*u*u*(3.-2.*u)
            out[i,:,2] *= 1.+fraction*(width/row[:,2].max()-1.)
        else:
            y = row[:,1]
            section = round_section(row,width,y.min()+lift,y.max()+rise,radius,mix)
            # The B-spline at an integer knot is a weighted average of
            # three poles. Set the actual rail height and width.
            def rail(p):
                return (np.roll(p,1,axis=0)+4.*p+np.roll(p,-1,axis=0))/6.
            old, new = rail(row)[:,1], rail(section)
            base, top = old.min()+lift, old.max()+rise
            section[:,1] = base+(section[:,1]-new[:,1].min())*(top-base)/np.ptp(new[:,1])
            section[:,2] *= width/new[:,2].max()
            out[i] = section
        out[i,:,0] = x-shift*(1.-t*t*(3.-2.*t))
    return out
