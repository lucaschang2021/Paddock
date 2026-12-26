"""Roll structure and cross-car air passage under the circuit intake.

Millimetres in the car's coordinate system. The waist is a separate
closed, doubly periodic B-spline solid. There is no capping surface across
the passage, on either the display mesh or the analytic STEP shell.
"""
import numpy as np
from geometry import signed_power
from track_setup import PROFILES

# Sixteen XY controls around each waist, starting at the rear. Their
# positions are estimates from the calibrated side studies. The opening
# depth, return radii and hidden structure are inferred. No distinct
# through passage could be resolved on VCARB 03.
WAIST = {
    'mercedes': (
        (287.1,740.4),(281.8,753.6),(275.1,760.6),(268.2,763),
        (258.5,765.6),(243.9,769.4),(234.3,766.9),(231,755.1),
        (232.5,737.8),(233.8,723.8),(239.5,717.6),(247.2,713.6),
        (258.3,711.7),(272.1,709.4),(280.5,713.1),(283.4,725.1)),
    'ferrari': (
        (273.6,790.5),(264.4,809.5),(252.7,817.8),(242.3,823),
        (224.5,831.9),(202.1,837.6),(192.8,824.5),(191.6,807.9),
        (190.3,789.4),(189.1,768.7),(191,752.7),(206.9,750.2),
        (227.5,751),(246.1,751.8),(257.8,756.2),(264.7,770.2)),
    'mclaren': (
        (295.3,810.9),(291.3,817.7),(288.1,822.6),(283.5,826.2),
        (273.1,826.7),(262.5,826.2),(256.4,822.6),(252.4,817.5),
        (253.6,810.4),(257,803.7),(259.3,799.1),(262.7,794.1),
        (273.2,792.3),(283.3,795.8),(289.7,798),(292.4,803.2)),
    'redbull': (
        (197.8,738.5),(197.2,746.8),(193,751.9),(187.3,754),
        (178.8,754.1),(169.8,754.2),(159.1,754.3),(152.9,749.2),
        (157.1,737.5),(163.8,730.8),(167.3,727.8),(170.8,724.8),
        (178.3,721),(190.1,718.1),(197.6,721.9),(198.4,729.6)),
    'aston_martin': (
        (127.1,783.6),(125.6,797.3),(121.5,804.2),(118,807.4),
        (112.3,809.1),(105.9,810.4),(101.3,807.1),(100.6,796.2),
        (100.7,781.4),(100.9,768.2),(103.9,760.7),(106.9,753.3),
        (113.1,751.1),(119.6,755.4),(121.5,762),(123.8,771)),
    'alpine': (
        (248.7,743.8),(248.5,760.2),(243.7,768),(239.3,775.2),
        (231,778.8),(222.7,775.3),(218.4,768.8),(214.2,760.5),
        (213.5,743),(214.1,725),(218.5,717.1),(224.4,714.2),
        (232.1,710.3),(240.8,709.6),(247.2,714.2),(248.8,726)),
    'williams': (
        (215.4,778.6),(214,788.3),(209.1,792.1),(200.6,794.4),
        (188.1,797.9),(172.1,799.7),(160.3,796.3),(158,788),
        (159.6,777.3),(165,769.6),(169.6,765),(174.7,759.8),
        (187.8,757.7),(204.4,756.7),(215.4,760.9),(216.9,767.5)),
    'haas': (
        (262.1,766),(260.2,773.9),(257.3,780.3),(247.9,783.8),
        (229,783.6),(211.4,782.7),(204.2,777.6),(200.5,772.6),
        (197.7,764.9),(194.2,755.2),(198.1,749),(212.9,748.8),
        (230.3,748.8),(246.8,749),(257.9,751.8),(262.2,758)),
    'audi': (
        (207.2,789.3),(206.6,798.1),(201.5,801),(195,803),
        (186.8,805.6),(176.7,807.1),(167.8,805.4),(165.1,798.2),
        (166.6,788.2),(171.1,780.8),(173.6,776.8),(178.7,774.6),
        (187.3,771),(198.2,769.9),(206.1,772.7),(207.8,779.5)),
    'cadillac': (
        (284.5,770.1),(282.6,780.6),(280,786.2),(276.9,792.7),
        (270.5,794.9),(263.9,790.3),(260.4,785.8),(257.9,779.8),
        (253.5,769.2),(254.5,756.9),(260.1,752.7),(264.7,750.4),
        (270.7,747.3),(277.1,746.4),(281.7,750.1),(284.7,757.9)),
}

# Leading X, half-width at the rolled edge, depth of the rear buttress,
# length of the cowling cutback measured aft of the passage.
SUPPORT = {
    'mercedes': (145,47,75,86), 'ferrari': (124,44,74,66),
    'mclaren': (175,50,69,64), 'redbull': (52,46,73,86),
    'aston_martin': (44,41,79,60), 'alpine': (136,46,75,74),
    'williams': (73,51,68,78), 'haas': (99,46,71,72),
    'audi': (71,45,75,82), 'cadillac': (165,45,64,66),
}


def _split(p):
    """Insert a knot at the centre of every clamped cubic span exactly."""
    n = len(p)
    knots = np.r_[[0.]*3,np.arange(n-2,dtype=float),[float(n-3)]*3]
    for u in np.arange(.5,n-3):
        j = np.searchsorted(knots,u)
        lo = knots[j-3:j]
        weights = ((u-lo)/(knots[j:j+3]-lo))[:,None,None]
        blend = (1.-weights)*p[j-4:j-1] + weights*p[j-3:j]
        p = np.concatenate((p[:j-3],blend,p[j-1:]))
        knots = np.insert(knots,j,u)
    return p


def _root(piece, rear, low, length):
    """Recess the upper fairing locally, without shifting the lower shell."""
    p, steps, around = piece.data
    p = _split(p)
    piece.data = p,(steps+1)//2,around
    x,y,z = np.moveaxis(p,-1,0)
    # A cambered saddle under the support. Join the unchanged cheek
    # tangentially using a short quadratic transition at the shoulder.
    top = low - 16. - 21.*(z/250.)**2
    band = 42.
    u = np.clip((y-top+band)/(2.*band),0.,1.)
    drop = band*u*u + np.maximum(0.,y-top-band)
    # Ease the fairing back into the spine directly behind the aperture.
    t = np.clip((rear+length+.14*np.hypot(z,5.)-x)/42.,0.,1.)
    y -= drop * t*t*(3.-2.*t)


def _throat(parts, left, rear, high, roof, height):
    """Lift the skirt aft of the inlet. Keep the original crown and lip."""
    p = next(piece.data[0] for piece in parts if piece.name=='Roll hoop intake')
    # The original rim, its return and the dividers share one affine
    # compression per station. The tangencies of the rolled lip survive.
    at = p[[5,7,8,9],:,0].mean(axis=1)
    base = [roof-height, p[7,:,1].min(), p[8,:,1].min(), p[9,:,1].min()]
    def smooth(u):
        f = np.clip(u,0.,1.)
        return f*f*(3.-2.*f)
    for piece in parts:
        if piece.name not in ('Roll hoop intake','Airbox splitter','Airbox horn'):
            continue
        for ring in piece.data[0]:
            x = ring[:,0].mean()
            y = np.interp(x,at,base)
            u = smooth((x-left+118.)/83.) * smooth((rear+180.-x)/128.)
            ratio = u * max(0., high + 17. - y) / (roof - y)
            ring[:,1] += ratio * (roof-ring[:,1])


def _bridge(a,c,q,roof,height):
    nose,depth,back,_ = SUPPORT[c.id]
    rear, high = q.max(axis=0)
    t = np.arange(len(q)) * (2.*np.pi/len(q))
    radial = np.column_stack((np.cos(t),np.sin(t)))
    dx = signed_power(radial[:,0],.52)
    dy = signed_power(radial[:,1],.46)
    crown = max(high+34.,roof-height+20.)
    base = 587.
    outer = np.column_stack((nose + .5*(dx+1.)*(rear+back-nose),
                             base + .5*(dy+1.)*(crown-base)))
    outer[:,0] -= 16.*np.maximum(-dy,0.)**2*(1.-dx)
    # A short cylindrical waist flares into rounded bellmouths on
    # each side. Carry the contact up under the duct and down into
    # the fairing, with the shoulders wider at the lower mounting.
    lip = depth*(1.-.13*dy)
    shoulder = depth*(1.06-.32*dy)
    def row(xy,z):
        return np.column_stack((xy,z))
    rows = [row(q+radial*r, lip*f) for r,f in
            ((10.,.86),(4.,.62),(1.,.29),(.25,0.),
             (1.,-.29),(4.,-.62),(10.,-.86))]
    rim = q + radial*15.
    for sign in (-1.,1.):
        half = [
            row(rim,sign*lip),
            row(.73*rim+.27*outer,sign*(lip+.05*shoulder)),
            row(.20*rim+.80*outer,sign*shoulder),
            row(outer,sign*.80*shoulder),
            row(outer,sign*.35*shoulder)]
        rows.extend(half if sign<0 else half[::-1])
    a.skin('Roll hoop bridge',3,rows,steps=3,around=2,lining=((6,0),))
    # Close the skin around both the bore and the depth of the passage.
    a.pieces[-1].kind = 'periodic'


def form(a,c):
    """Call once, after the circuit cowling, roll hoop and dorsal fin."""
    if c.id not in WAIST:
        return
    q = np.asarray(WAIST[c.id],dtype=float)
    left, low = q.min(axis=0)
    rear, high = q.max(axis=0)
    roof = PROFILES[c.id].intake[1]
    height = c.cooling[1]
    parts = [p for p in a.pieces if p.group==5]
    cowl = next(p for p in parts if p.name=='Engine cowling')
    fin = next(p for p in parts if p.name=='Dorsal fin')
    _root(cowl,rear,low,SUPPORT[c.id][3])
    _throat(parts,left,rear,high,roof,height)
    # The buried leading bulkhead used to fill some of the windows.
    # Preserve every later ring, including the pressure-release steps.
    head = fin.data[0][0]
    head[:,0] = np.maximum(head[:,0],rear+16.)
    _bridge(a,c,q,roof,height)
