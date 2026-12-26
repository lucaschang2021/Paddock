"""Static helmet and restraint study for the 2026 front camera.

All coordinates are estimated millimetres in the circuit car frame. Curved
paint and the brow are lit by Cycles and use the same packed print. No
people, photographic layers, rigging or changes to vehicle data are needed.
"""
from bisect import bisect_right
from dataclasses import dataclass
from math import cos, pi, sin, tau
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

from grid import GRID
from photography import arithmetic, arrange, material, node, noise, remap, tinted, twill, wire
from track_setup import LIVERIES, PROFILES


@dataclass(frozen=True)
class _Style:
    visor: str
    film: float
    bearing: str
    bottom: int
    top: int
    centre_latch: bool = False
    brow_height: float = .244
    lower_tape: bool = False


# Lower and upper edges measured at the mid-plane. The angle of the
# anti-glare band and the cheek hardware follow this aperture.
_STYLES = {
    'W17':      _Style('13254b', 408, '173677', 697, 779),
    'SF-26':    _Style('3d1b14', 349, 'a5121f', 694, 777),
    'MCL40':    _Style('741343', 482, '6a1025', 699, 778),
    'RB22':     _Style('131975', 413, '151621', 685, 788, True, .238, True),
    'AMR26':    _Style('0a3081', 435, '10347d', 697, 776),
    'A526':     _Style('152446', 393, '102978', 696, 777),
    'FW48':     _Style('1c4a79', 407, '8d2417', 693, 784, True, 0.),
    'VCARB-03': _Style('046598', 441, '142448', 688, 785, True, .263),
    'VF-26':    _Style('5e240d', 351, 'a81820', 697, 779, False, .205),
    'R26':      _Style('8b3819', 336, '111315', 689, 789, True, .215),
    'MAC-26':   _Style('09358c', 422, '15161d', 685, 784, True, .202),
}


def _colour(hex_value):
    def linear(channel):
        c = channel/255
        return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4
    return tuple(map(linear, bytes.fromhex(hex_value))) + (1.,)


def _transfer(tree, code):
    path = Path(__file__).resolve().with_name('track_helmet_art') / (code+'.png')
    image = bpy.data.images.load(str(path), check_existing=False)
    image.name = code+' • Helmet transfer'
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pack()
    image.filepath = '//'+code+'-helmet.png'
    # Blender keeps an independent unpack destination in each packed entry.
    for packed in image.packed_files:
        packed.filepath = image.filepath
    tex = node(tree, 'TexImage', image=image, interpolation='Linear', extension='EXTEND')
    return tex.outputs['Color'], tex.outputs['Alpha']


def _finishes(code, style, silver):
    finishes = {}

    def paint(key, name, hex_value, metal, rough, coat=.0, coat_rough=.11):
        m, tree, bsdf = material(code+' • '+name)
        finishes[key] = m
        m.diffuse_color = _colour(hex_value)
        wire(tree, bsdf, 'Base Color', _colour(hex_value))
        wire(tree, bsdf, 'Metallic', metal)
        wire(tree, bsdf, 'Roughness', rough)
        wire(tree, bsdf, 'Coat Weight', coat)
        wire(tree, bsdf, 'Coat Roughness', coat_rough)
        return tree, bsdf

    tree, bsdf = paint('shell', 'Helmet enamel and printing', '626476', .3, .22, .55, .102)
    pigment, metal = _transfer(tree, code)
    if code == 'W17':
        # A single static value switches both shell and visor tape to the
        # user's silver presentation finish, including the metallic mask.
        alternate, mask = _transfer(tree, 'W17-Silver')
        choose = node(tree, 'Value')
        choose.name = 'Presentation silver'
        choose.label = '0  •  #63       1  •  Silver'
        choose.outputs[0].default_value = float(silver)
        mix = node(tree, 'MixRGB')
        wire(tree, mix, 0, choose.outputs[0])
        wire(tree, mix, 1, pigment)
        wire(tree, mix, 2, alternate)
        pigment = mix.outputs[0]
        change = arithmetic(tree, 'SUBTRACT', mask, metal)
        metal = arithmetic(tree, 'ADD', metal, arithmetic(tree, 'MULTIPLY', choose.outputs[0], change))
    flakes = noise(tree, node(tree, 'TexCoord').outputs['Object'], 2480, 1.8)
    wire(tree, bsdf, 'Base Color', tinted(tree, remap(tree, flakes, .743, .982), pigment))
    wire(tree, bsdf, 'Metallic', metal)
    wire(tree, bsdf, 'Roughness', remap(tree, flakes, .155, .285))
    wire(tree, bsdf, 'Specular IOR Level', .34)
    wire(tree, bsdf, 'Coat IOR', 1.485)

    tree, bsdf = paint('glass', 'Mirrored shield', style.visor, .69, .065, .80, .045)
    wire(tree, bsdf, 'IOR', 1.586)
    wire(tree, bsdf, 'Transmission Weight', .079)
    wire(tree, bsdf, 'Coat IOR', 1.52)
    wire(tree, bsdf, 'Thin Film Thickness', style.film)
    wire(tree, bsdf, 'Thin Film IOR', 1.315)
    tree, bsdf = paint('clear', 'Clear aero tabs', 'edf1f2', .0, .079, .12, .052)
    wire(tree, bsdf, 'IOR', 1.486)
    wire(tree, bsdf, 'Transmission Weight', .993)
    # Thin, clear fairings transmit most of a shadow ray even when the
    # viewing rig omits refractive caustics. Two air/polymer interfaces
    # transmit about .96 each and .92 together at normal incidence.
    path = node(tree, 'LightPath')
    transparent = node(tree, 'BsdfTransparent')
    wire(tree, transparent, 'Color', (.960, .961, .962, 1.))
    split = node(tree, 'MixShader')
    wire(tree, split, 0, path.outputs['Is Shadow Ray'])
    wire(tree, split, 1, bsdf.outputs[0])
    wire(tree, split, 2, transparent.outputs[0])
    wire(tree, tree.nodes.get('Material Output'), 'Surface', split.outputs[0])
    tree, bsdf = paint('carbon', 'Twill composite', '252526', .31, .22)
    twill(tree, bsdf, node(tree, 'TexCoord').outputs['Object'])
    paint('seal', 'Shield gasket', '121214', .0, .37)
    paint('black', 'Vents and fittings', '0b0d10', .17, .34)
    paint('pad', 'Shoulder pads', '1e2024', .0, .54)
    paint('alloy', 'Turned aluminium', 'c6c8c6', .96, .23, .12)
    paint('steel', 'Smoked titanium', '676972', .94, .21)
    paint('pivot', 'Anodised pivot plates', style.bearing, .72, .20, .32)
    if not style.centre_latch:
        paint('release', 'Release button', 'af0c1a', .59, .166, .43)
    for m in finishes.values():
        arrange(m.node_tree)
    return finishes


class _Build:
    """Lofts and backed laminates. Angles increase from -X toward +Y."""
    def __init__(self, collection, finishes, drop, style):
        self.collection = collection
        self.finishes = finishes
        self.drop = drop
        self.style = style
        self.width = 1.

    def mesh(self, name, points, faces, keys, smooth_count, uv=None):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(x*.001, y*(self.width*.001), (z-self.drop)*.001) for x, y, z in points], [], faces)
        slots = {}
        for key in dict.fromkeys(keys):
            slots[key] = len(mesh.materials)
            mesh.materials.append(self.finishes[key])
        for i, face in enumerate(mesh.polygons):
            face.material_index = slots[keys[i]]
            face.use_smooth = i < smooth_count
        if uv:
            layer = mesh.uv_layers.new(name='Brow map')
            for i, loop in enumerate(mesh.loops):
                layer.data[i].uv = uv[loop.vertex_index % len(uv)]
        mesh.update()
        self.collection.objects.link(bpy.data.objects.new(name, mesh))
        return mesh

    def loft(self, name, rows, keys):
        n = len(rows[0])
        faces, mats = [], []
        for i in range(len(rows) - 1):
            for j in range(n):
                a, b = i*n + j, i*n + (j+1) % n
                faces.append((a, a+n, b+n, b))
                mats.append(keys[i])
        count = len(faces)
        end = n * (len(rows)-1)
        faces.extend([tuple(range(n)), tuple(reversed(range(end, end+n)))])
        mats.extend([keys[0], keys[-1]])
        return self.mesh(name, [v for row in rows for v in row], faces, mats, count)

    def panel(self, name, point, nx, ny, key, uv=None):
        """Two skins with a closed return. point(u, v, outer) gives world mm."""
        grid = [(x/nx, y/ny) for y in range(ny+1) for x in range(nx+1)]
        points = [point(u, v, outside) for outside in (True, False) for u, v in grid]
        n, k = nx + 1, len(grid)
        faces = []
        for y in range(ny):
            for x in range(nx):
                a = y*n+x
                quad = (a, a+n, a+n+1, a+1)
                faces.extend([quad, tuple(i+k for i in reversed(quad))])
        count = len(faces)
        edge = [j*n for j in range(ny)] + list(range(k-n, k-1))
        edge += [j*n+nx for j in range(ny, 0, -1)] + list(range(nx, 0, -1))
        for a, b in zip(edge, edge[1:]+edge[:1]):
            faces.append((b, a, a+k, b+k))
        coords = [uv(u, v) for u, v in grid] if uv else None
        self.mesh(name, points, faces, [key]*len(faces), count, coords)

    def turn(self, name, start, axis, profile, sides=32):
        """Bevelled turned parts with individual metal bands and end faces."""
        axis = Vector(axis).normalized()
        e = axis.orthogonal().normalized()
        f = e.cross(axis)
        rings = []
        for distance, radius, _ in profile:
            centre = Vector(start) + axis*distance
            rings.append([centre + radius*(cos(tau*i/sides)*e + sin(tau*i/sides)*f)
                          for i in range(sides)])
        self.loft(name, rings, [key for _, _, key in profile[:-1]])


# Height, leading x, trailing x, half breadth. The chin projects past the
# visor. A rounded rear shell clears the roll hoop inlet and restraint pads.
_SECTIONS = (
    (581, -320, -57, 93), (586, -325, -47, 97),
    (598, -329, -35, 105), (627, -333, -14, 116),
    (656, -331, -3, 123), (686, -321, 3, 128),
    (710, -310, 5, 130), (744, -306, 5, 130),
    (779, -296, -4, 125), (804, -282, -17, 115),
    (827, -262, -36, 99), (846, -232, -65, 75),
    (858, -201, -97, 47), (863, -175, -123, 24),
    (864.5, -160, -137, 10.7), (864.86, -152, -144, 3.9),
    (864.9, -148, -148, 0)
)
_LEVELS = tuple(row[0] for row in _SECTIONS)


def _shape(z):
    """Nonuniform cubic interpolation through the shell stations."""
    i = max(0, min(bisect_right(_LEVELS, z)-1, len(_SECTIONS)-2))
    b, c = _SECTIONS[i:i+2]
    a, d = _SECTIONS[max(i-1, 0)], _SECTIONS[min(i+2, len(_SECTIONS)-1)]
    step = c[0]-b[0]
    q = (z-b[0])/step
    r = 1.-q
    return tuple(b[j]*r*r*(1+2*q) + c[j]*q*q*(1+2*r)
                 + step*q*r*((c[j]-a[j])*r/(c[0]-a[0]) - (d[j]-b[j])*q/(d[0]-b[0]))
                 for j in (1, 2, 3))


def _shell(t, z, proud=0):
    nose, tail, width = _shape(z)
    c, s = cos(t), sin(t)
    # Round the eye aperture and narrow the chin bar toward its vents.
    pinch = .043 + .16*max(0., (705-z)/124)
    x = .5*(nose+tail)-(.5*(tail-nose)+proud)*c
    rise = max(0., (652-z)/71)**2 * (1-c)*10
    return Vector((x, (width+proud)*s*(1-pinch*c), z+rise))


def _monocoque(build):
    n = 112
    angles = [-pi+tau*i/n for i in range(n)]
    levels = [581, 583, 587, 589] + list(range(591, 850, 4))
    levels += [851, 854, 857, 859, 861, 863, 864.5, 864.86]
    rows = [[_shell(t, z) for t in angles] for z in levels]
    keys = ['seal', 'carbon', 'seal'] + ['shell']*(len(rows)-4)
    mesh = build.loft('Shell • moulded crown and chin bar', rows, keys)
    # Face-corner UVs close the rear seam without splitting the normal.
    coords = np.zeros((len(mesh.loops), 2), dtype='f')
    for i, loop in enumerate(mesh.loops):
        row, col = divmod(loop.vertex_index, n)
        u = 0. if col == 0 and (i//4) % n == n-1 else 1.-col/n
        coords[i] = (u, 1.-(873-levels[row])/400.)
    coords[-n:, 0] = .5
    mesh.uv_layers.new(name='Circumference').data.foreach_set('uv', coords.ravel())
    mesh.update()


def _eye(style, t, v, offset=0.):
    # Keep the projected vertical curvature shallow for a continuous
    # reflection of the overhead strip while turning back at the pivot.
    a = sin(t)**2
    bottom = style.bottom + (15 if style.centre_latch else 10)*a
    top = style.top - (25 if style.centre_latch else 16)*a
    z = bottom+(top-bottom)*v
    bulge = (8.7*sin(pi*v)+4.3*(1-v))*(1-a)
    return _shell(t, z, 6.4+bulge+offset)


def _shield(build):
    style = build.style

    def perimeter(u, v):
        return (2*u-1)*(1.576-.101*(2*v-1)**6)

    def gasket(u, v, outer):
        t = perimeter(u, v)*1.012
        z = _eye(style, t, v).z + (2*v-1)*3.6
        depth = 4.05+4.3*(1-v)*cos(t)**2
        return _shell(t, z, depth if outer else -.28)
    build.panel('Shield • aperture seal', gasket, 76, 16, 'seal')

    def glass(u, v, outer):
        return _eye(style, perimeter(u, v), v, 0. if outer else -2.6)
    build.panel('Shield • smoked polycarbonate', glass, 100, 20, 'glass')

    def print_band(label, centre, height, uv_centre, span):
        def band(u, v, outer):
            t = (2*u-1)*1.399
            return _eye(style, t, centre+height*(v-.5), .52 if outer else -.1)

        def uv(u, v):
            return .5-(2*u-1)*1.399/tau, 1.-(uv_centre+8+span*(.5-v))/400
        build.panel(label, band, 96, 6, 'shell', uv)

    if style.brow_height:
        print_band('Shield • anti-glare printing', .991-.5*style.brow_height,
                   style.brow_height, 323, 24)
    if style.lower_tape:
        print_band('Shield • lower tear-off printing', .070, .078, 366, 16)

    def lower(u, v, outer):
        return _eye(style, (2*u-1)*1.413, .007+.022*v, .4 if outer else -.1)
    build.panel('Shield • rolled lower lip', lower, 90, 2, 'black')

    for s in (-1, 1):
        pivot = _eye(style, s*1.537, .53, -5.8)
        axis = Vector((-.026, s, .014)).normalized()
        build.turn('Shield • bearing', pivot, axis, (
            (-2., 15.9, 'seal'), (6.5, 15.9, 'pivot'), (7.8, 14.6, 'pivot'),
            (8.5, 13.8, 'pivot'), (8.5, 11.8, 'black'), (9.2, 11.0, 'black')))
        build.turn('Shield • pivot', pivot, axis, (
            (9.1, 8.8, 'steel'), (10.4, 8.8, 'alloy'), (11.2, 7.9, 'steel'),
            (11.2, 6.2, 'pivot'), (10.7, 5.3, 'pivot')))
        build.turn('Shield • hex recess', pivot, axis, (
            (10.6, 3.3, 'black'), (10.83, 3.1, 'black')), sides=6)
        t = s*1.118
        point = _eye(style, t, .136)
        normal = Vector((-cos(t), sin(t), .08)).normalized()
        build.turn('Shield • tear-off post', point, normal, (
            (-1., 5.2, 'clear'), (.8, 5.2, 'clear'), (1.3, 2.5, 'black'),
            (4., 2.5, 'black'), (4.4, 4., 'alloy'), (5.8, 4., 'clear'),
            (6.4, 3.5, 'clear')), sides=20)
        build.turn('Shield • post cap', point, normal, (
            (6.2, 1.7, 'black'), (6.47, 1.7, 'black')), sides=6)

    # The clear central clasp on the longer shields has a pair of
    # release pins. The shorter touring shape locks at the left edge.
    mid = 0. if style.centre_latch else -.856
    width = .221 if style.centre_latch else .131

    def latch(u, v, outer):
        t = mid+(u-.5)*width*(.68+.32*v)
        z = _eye(style, t, 0).z-18+22*v
        return _shell(t, z, 5+(8.2 if style.centre_latch else 6.4)*v if outer else .1)
    build.panel('Shield • locking tab', latch, 10, 6, 'clear' if style.centre_latch else 'seal')
    if style.centre_latch:
        for t in (-.056, .056):
            pin = _shell(t, _eye(style, t, 0).z-3, 10.5)
            build.turn('Shield • release pin', pin, (-cos(t), sin(t), 0), (
                (-1., 3.5, 'alloy'), (1.5, 3.5, 'alloy'), (2.1, 2.8, 'black'),
                (2.2, 2.5, 'black')), sides=16)
    else:
        z = _eye(style, mid, 0).z-6
        axis = _normal(mid, z)
        pin = _shell(mid, z, 8.7)
        build.turn('Shield • side release', pin, axis, (
            (-2., 7.7, 'steel'), (1.45, 7.7, 'alloy'), (2.2, 7.1, 'alloy'),
            (2.2, 6.1, 'steel'), (2.8, 6.1, 'release'), (3.2, 5.5, 'release')))
        for side in (-1, 1):
            t, level = side*1.32, style.bottom-7
            build.turn('Shield • skirt stud', _shell(t, level), _normal(t, level), (
                (-1., 4., 'steel'), (.85, 4., 'alloy'), (2., 3.48, 'alloy'),
                (2.61, 2.56, 'alloy'), (2.94, 1.35, 'alloy')), sides=18)


def _normal(t, z):
    tangent = _shell(t+.001, z)-_shell(t-.001, z)
    upward = _shell(t, z+.01)-_shell(t, z-.01)
    return upward.cross(tangent).normalized()


def _vents(build):
    style = build.style
    # Moulded clear lip. The outer skin rolls into a low raised edge.
    def chin(u, v, outside):
        q = 2*u-1
        z = (623 if style.centre_latch else 643) + (20-17*q*q)*v + 19*q*q
        depth = .16+(.82+(7.3 if style.centre_latch else 5.1)*v**1.62)*(1-q*q)**2
        return _shell(q*1.17, z, depth if outside else depth-.09-(1-q*q)**2*.52)
    build.panel('Chin • lower aero lip', chin, 50, 6, 'clear')

    def spoiler(u, v, outside):
        q = 2*u-1
        z = 766 + 44*v-21*q*q*(1-v)
        depth = 1+23*(1-q*q)*v*v
        return _shell(pi+1.11*q, z, depth if outside else depth-1.17)
    build.panel('Shell • rear deflector', spoiler, 44, 11, 'clear')

    for s in (-1, 1):
        # Draw the intake around its own local surface normal. Cool air
        # enters the long slots on one mould and two wedges on the other.
        def mouth(u, v, outer, inset=0.):
            a, b = 2*u-1, 2*v-1
            if style.centre_latch:
                t = s*(.384+.029*v)+a*(.102-.087*v)*(1-inset*.125)
                z = style.bottom-26 + b*(5.8-inset) + 1.89*a*s
            else:
                t = s*.378+a*(.157-inset*.012)*(1-.056*b**4)
                z = style.bottom-12.6 + b*(4.15-inset)*(1-.28*a*s) + 2.22*a*s
            offset = .51+inset*.76 if outer else -.14
            return _shell(t, z)+_normal(t, z)*offset
        build.panel('Chin • rolled vent surround', mouth, 16, 5, 'steel')
        build.panel('Chin • vent throat', lambda u, v, out: mouth(u, v, out, .75), 16, 5, 'black')
        for i in range(1, 10):
            def slot(u, v, outer):
                return mouth((i+.106*(u-.5))/10, .1+.8*v, outer, 1.1)
            build.panel('Chin • intake mesh', slot, 1, 3, 'steel')

        for j, (angle, level) in enumerate(((.415, 839), (1.146, 836))):
            # A thin cap surrounding each vent, with a recessed front inlet.
            def cap(u, v, outside):
                q = 2*u-1
                t = s*(angle+.15*v)+q*(.095-.024*v)
                z = level+14*v+1.14*q*s
                arch = (1-q**4)*(1-v*v)
                depth = .92+3.15*arch if outside else -.09+2.6*arch
                return _shell(t, z)+_normal(t, z)*depth
            build.panel('Crown • duct fairing', cap, 14, 8, 'clear')

            def intake(u, v, outside):
                t = s*angle+.069*(2*u-1)
                z = level-2.11+2.85*v
                return _shell(t, z)+_normal(t, z)*(2.7*v if outside else -.23)
            build.panel('Crown • duct aperture', intake, 9, 3, 'black')
            t, z = (s*.21, 824) if j == 0 else (s*.67, 857)
            build.turn('Crown • breather', _shell(t, z), _normal(t, z),
                       ((-.7, 1.89, 'black'), (.2, 1.89, 'black'), (.46, 1.58, 'black')), sides=16)

        post = _shell(s*2.133, 651, .2)
        normal = _normal(s*2.133, 651)
        build.turn('Restraint • tether anchor', post, normal, (
            (-1.4, 13.6, 'black'), (2., 13.6, 'pivot'), (3.1, 12.6, 'pivot'),
            (3.1, 5.4, 'steel'), (7.2, 5.4, 'alloy'), (7.9, 8.8, 'alloy'),
            (10.2, 8.8, 'alloy'), (10.8, 8.1, 'alloy')), sides=28)
        build.turn('Restraint • pin', post, normal,
                   ((10.7, 2.6, 'black'), (11., 2.6, 'black')), sides=6)

        def tether(u, v, outer):
            start = Vector((-79, s*93, 573))
            mid = Vector((-57, s*115, 614))
            end = post+normal*(6.52 if outer else 4.6)
            centre = start*(1-v)**2 + mid*(2*v*(1-v)) + end*v*v
            if outer:
                centre.y += s*(1-v*v)*1.92
            width = (2*u-1)*(10-2*v)
            return centre + Vector((width*s, width*.26, 0))
        build.panel('Restraint • tether', tether, 4, 18, 'pad')


def _cradle(build):
    """Contoured shoulder yoke and foam neck roll in the vacant seat."""
    def carrier(t, width, z):
        # A horseshoe-shaped cross-section embracing the head support.
        c = cos(t)
        return Vector((-152 + (109+width)*c, (110+width)*sin(t),
                       553 + 21*c + z))

    def section(u, v, outer):
        t = (2*u-1)*2.48
        edge = (2*v-1)
        return carrier(t, edge*(19 if outer else 18),
                       13 + 5*(1-edge**4) if outer else -13)
    build.panel('Restraint • carbon shoulder yoke', section, 76, 10, 'carbon')

    def pad(u, v, outer):
        t = (2*u-1)*2.465
        edge = (2*v-1)
        return carrier(t, edge*17, -12 if outer else -22-4*(1-edge**4))
    build.panel('Restraint • shoulder padding', pad, 68, 8, 'pad')

    for s in (-1, 1):
        for idx in (-1, 1):
            def seam(u, v, outer):
                t = 1.79*u + (0. if s > 0 else -1.79)
                w = idx*12.5 + 1.45*(v-.5)
                return carrier(t, w, (18.51 if outer else 15.)-5*(w/19)**4)
            build.panel('Restraint • edge binding', seam, 36, 2, 'seal')

    rows = []
    for z, length, width in ((523, 68, 58), (530, 82, 69), (546, 97, 81),
                             (563, 102, 91), (577, 106, 92), (592, 103, 79)):
        rows.append([(-167 - length*cos(tau*j/64), width*sin(tau*j/64), z)
                     for j in range(64)])
    build.loft('Restraint • neck roll', rows, ['pad', 'pad', 'carbon', 'pad', 'seal'])


def fit(scene, code, *, silver=None):
    """Attach the static kit once. An explicit silver flag switches only W17."""
    code = code.replace(' ', '-')
    style = _STYLES[code]
    name = code + ' • Helmet and shoulder cradle'
    existing = next((c for c in scene.collection.children
                     if c.get('Atelier helmet') == code), None)
    if existing:
        if code == 'W17' and silver is not None:
            tape = next(o for o in existing.objects if o.name.startswith('Shield • anti-glare'))
            tree = tape.data.materials[0].node_tree
            tree.nodes['Presentation silver'].outputs[0].default_value = float(bool(silver))
        return existing
    collection = bpy.data.collections.new(name)
    collection['Atelier helmet'] = code
    # The visor midpoint follows the front bow, keeping the sightline
    # above the cockpit surround at the camera's low approach angle.
    team = next(car.id for car in GRID if car.code.replace(' ', '-') == code)
    drop = 5-.64*(PROFILES[team].cockpit[2]-827)
    collection['Race number'] = LIVERIES[team][0]
    collection['Brow tape'] = bool(style.brow_height)
    collection['Lower tape'] = style.lower_tape
    collection['Seat offset mm'] = -drop
    collection['Shield height at centre mm'] = style.top-style.bottom
    build = _Build(collection, _finishes(code, style, bool(silver)), drop, style)
    _cradle(build)
    # The front release photos have two distinct width-to-height ratios.
    # Use the pivot-to-pivot silhouette as a visual guide. Keep the shoulder
    # support at the original cockpit span and bring the helmet posts in.
    build.width = .965 if style.centre_latch else .945
    collection['Helmet lateral scale'] = build.width
    _monocoque(build)
    _shield(build)
    _vents(build)
    scene.collection.children.link(collection)
    return collection
