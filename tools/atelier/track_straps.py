"""W17 cockpit trim. Work in (X, Y up, Z) millimetres.

Call fit(scene, "W17") once the cockpit materials have been assigned.
Call remove(scene) to detach only this collection.
No source photographs, logos, type, textures, new lights or Blender operators.

The build() path is pure Python + NumPy. Geometry follows the current
track_restraints and track_trim control sections. The source wheel, LEDs,
material slots, scene collection and helmet are never modified.
"""
from collections import namedtuple
from math import pi
import numpy as np

Part = namedtuple("Part", "name ink xyz triangles")
_MARK = "W17 • Harness trim"

# Linear RGB. Non-emissive, neutral threads retain the shadows of the buckle.
_INKS = {
    "binding": ((.013, .0135, .014), .01, .67, .16),
    "yarn": ((.72, .702, .66), .01, .62, .13),
    "stitch": ((.049, .047, .046), .01, .65, .1),
    "collar": ((.285, .296, .304), .87, .29, 0.),
    "control": ((.074, .077, .081), .76, .35, 0.),
}


def _solid(name, ink, xyz, quads):
    """Split quads explicitly so the verified and Blender surfaces agree."""
    v = np.asarray(xyz, dtype=float).reshape(-1, 3)
    q = np.asarray(quads, dtype=np.int32)
    f = q[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3)
    a, b, c = (v[f] - v[0]).transpose(1, 0, 2)
    volume = (np.cross(a, b) * c).sum() / 6
    if abs(volume) < 1e-5 or not np.isfinite(v).all():
        raise ValueError("Degenerate detail " + name)
    return Part(name, ink, v, f if volume > 0. else f[:, ::-1].copy())


def _skin(name, ink, low, high):
    """A closed, thin laminate between two grids with the same footprint."""
    n, m = low.shape[:2]
    grid = np.arange(n*m).reshape(n, m)
    k = grid.size
    q = np.stack([grid[:-1, :-1], grid[1:, :-1], grid[1:, 1:], grid[:-1, 1:]], -1).reshape(-1, 4)
    rim = np.r_[grid[:-1, 0], grid[-1, :-1], grid[:0:-1, -1], grid[0, :0:-1]]
    nxt = np.roll(rim, -1)
    edge = np.column_stack([nxt, rim, rim+k, nxt+k])
    return _solid(name, ink, np.stack([low, high]),
                  np.vstack([q, q[:, ::-1]+k, edge]))


def _turn(name, ink, centre, profile, along_x=False, count=80):
    """A revolved closed bevel without a coplanar overlay on the donor."""
    theta = np.arange(count)*2*pi/count
    rows = []
    for r, h in profile:
        a, b, c = np.cos(theta)*r, theta*0+h, np.sin(theta)*r
        rows.append(np.column_stack([b, a, c] if along_x else [a, b, c])+centre)
    t = np.arange(len(rows)*count).reshape(-1, count)
    nxt = np.roll(t, -1, 1)
    q = np.stack([t, nxt, np.roll(nxt, -1, 0), np.roll(t, -1, 0)], axis=-1)
    return _solid(name, ink, rows, q.reshape(-1, 4))


def _shoulder(pieces, side):
    """Wrap a dark facing over the existing webbing return and old threads."""
    from geometry import sample

    def on_side(name):
        return [p for p in pieces if p.name == name and
                np.sign(sample(p)[0][:, :, 2].mean()) == side]

    def at_stations(piece):
        r = sample(piece)[0]
        return r[:, 0, 0], r[:, :, 1].max(1), r[:, :, 2].mean(1)

    lx, ly, lz = at_stations(on_side("Harness label")[0])
    rx, ry, _ = at_stations(on_side("Webbing return")[0])
    rods = []
    for p in on_side("Woven tag thread"):
        a, b, r, *_ = p.data
        slope = (b[1]-a[1])/(b[0]-a[0])
        rods.append((slope, a[1]-slope*a[0]+r*np.hypot(1., slope)))
    if len(rods) != 3 or abs(lx[0]+62) > .1 or abs(lx[-1]+16) > .1:
        raise ValueError("Re-register W17 shoulder facing for the revised harness")

    def centre(x):
        return np.interp(x, lx, lz)

    def height(x, z):
        # Each underlying thread is a cylindrical envelope. Ease the new
        # facing into the webbing outside their endpoints, then roll the
        # edges onto the dark woven patch. This also preserves the folds.
        base = np.maximum(np.interp(x, lx, ly), np.interp(x, rx, ry))
        crest = np.maximum.reduce([x*grad+b for grad, b in rods])
        rim = np.clip((12.4-abs(z-centre(x)))/5.4, 0., 1.)
        rise = np.clip(np.minimum((x+60.7)/3.7, (-24.-x)/4.), 0., 1.)
        return base+.16+rim*rise*np.maximum(0., crest-base+.09)

    def laminate(name, ink, x, z, floor, depth):
        y = height(x, z)+floor
        return _skin(name, ink, np.stack([x, y, z], axis=-1),
                     np.stack([x, y+depth, z], axis=-1))

    end = "far" if side < 0 else "near"
    left, right = lx[0]+1.25, lx[-1]-.55
    stations = np.r_[np.linspace(left, right, 62), -57., -28., -24., lx, rx]
    stations = np.unique(stations[(stations >= left) & (stations <= right)])
    x, t = np.meshgrid(stations, [-1., -.95, -.85, -.68, -.56, 0., .56, .68, .85, .95, 1.],
                       indexing="ij")
    z = centre(x)+t*(12.4-1.45*np.exp(-np.minimum(x-left, right-x)/1.14))
    yield laminate("Facing / "+end, "binding", x, z, 0., .39-.17*t**8)

    # Two neutral rows, never lettering. Their view-space position comes
    # from the two photographed marks, with room for a stitched border.
    for j, (dx, length, line, half) in enumerate(((-36.8, 30.75, -1.68, 1.23),
                                                 (-35.1, 25.9, 1.66, .98))):
        x, t = np.meshgrid(np.linspace(dx-length/2, dx+length/2, 78),
                           [-1., -.79, -.36, .36, .79, 1.], indexing="ij")
        centreline = (-68.7 if side < 0 else 64.1)-.075*(x+36.)
        z = centreline+line+t*half
        relief = .112+.123*(1.-t*t)+.044*np.cos((x+.27*z)*2*pi/1.39)
        yield laminate("Woven bar %d / %s" % (j+1, end), "yarn", x, z, .54, relief)

    for s in (-1, 1):
        # Lock stitches in near-black along each bound edge.
        x, t = np.meshgrid(np.linspace(-58., -19., 80), [-1., 0., 1.], indexing="ij")
        z = centre(x)+s*11.15+t*.31
        depth = .107+.07*(1-t*t)+.032*np.cos(x*2*pi/1.55)
        yield laminate("Edge stitch %d / %s" % (s, end), "stitch", x, z, .49, depth)


def _buckle(pieces):
    x, y, z = next(p for p in pieces if p.name == "Buckle").data[1]
    if abs(y-471.) > .01:
        raise ValueError("Check the release collar heights")
    # The six fixing centres have R26, with heads of radius 1.9 mm.
    # Leave the existing fixings and quarter-turn tab fully exposed.
    for r, width, name in ((23.16, .81, "inner"), (28.05, .69, "outer")):
        profile = [(r, .08), (r+width, .08), (r+width, .33),
                   (r+width*.62, .68), (r+.18, .72), (r, .49)]
        yield _turn("Release collar / "+name, "collar", (x, y, z), profile)


def _wheel():
    from geometry import Assembly
    from running_gear import cockpit
    from track_trim import fittings
    donor = Assembly()
    cockpit(donor, studio_harness=False)
    fittings(donor)  # Applies the circuit column and dash offset once.
    for i, p in enumerate(p for p in donor.pieces if p.name == "Thumb control"):
        _, face, radius, *_ = p.data
        if abs(face[0]+447.) > .1 or abs(radius-9.) > .1:
            raise ValueError("Check thumb switch position")
        # No live display, new LEDs or speculative text. The six dark
        # chamfers are visible only from the steering-wheel-facing side.
        shape = [(6.4,.07), (7.85,.07), (7.85,.29), (7.53,.5), (6.71,.5), (6.4,.36)]
        yield _turn("Thumb rim %02d" % i, "control", face, shape, True, 32)


def build(*, wheel=False, buckle=True):
    """Return independent, closed trial meshes in body millimetres."""
    from geometry import Assembly
    from track_restraints import restraints
    harness = Assembly()
    restraints(harness)
    for s in (-1, 1):
        yield from _shoulder(harness.pieces, s)
    if buckle:
        yield from _buckle(harness.pieces)
    if wheel:
        yield from _wheel()


def blender_xyz(mm):
    p = mm[:, [0, 2, 1]].copy()
    p[:, 1] *= -1
    return .001*p


def _material(bpy, key):
    rgb, metallic, roughness, sheen = _INKS[key]
    m = bpy.data.materials.new("W17 • "+key)
    m.use_nodes = True
    m[_MARK] = True
    m.diffuse_color = (*rgb, 1.)
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for socket, value in (("Base Color", m.diffuse_color[:]), ("Metallic", metallic),
                          ("Roughness", roughness), ("Sheen Weight", sheen)):
        b.inputs[socket].default_value = value
    return m


def _find(scene):
    return next((c for c in scene.collection.children if c.get(_MARK)), None)


def remove(scene):
    """Only detach the collection owned by this scene, never the GLB."""
    import bpy
    c = _find(scene)
    if c is None:
        return False
    scene.collection.children.unlink(c)
    if c.users:
        return True
    for ob in list(c.objects):
        if not ob.get(_MARK):
            continue
        mesh = ob.data
        c.objects.unlink(ob)
        if not ob.users:
            bpy.data.objects.remove(ob)
        if not mesh.users:
            mats = list(mesh.materials)
            bpy.data.meshes.remove(mesh)
            for m in mats:
                if m and m.get(_MARK) and not m.users:
                    bpy.data.materials.remove(m)
    bpy.data.collections.remove(c)
    return True


def fit(scene, code="W17", *, wheel=False, buckle=True):
    """Attach once after setup. Reconfigure by calling remove then fit."""
    import bpy
    if code != "W17" or scene.get("Atelier model", "").replace(" ", "-") != code:
        raise ValueError("Only the circuit W17 was surveyed")
    if scene.get("Atelier series") != "track":
        raise ValueError("Use a circuit GLB")
    old = _find(scene)
    if old:
        if bool(old["wheel"]) != wheel or bool(old["buckle"]) != buckle:
            raise ValueError("Remove the existing trim before changing options")
        return old
    parts = list(build(wheel=wheel, buckle=buckle))
    c = bpy.data.collections.new(_MARK)
    c[_MARK] = True
    c["wheel"], c["buckle"] = wheel, buckle
    c["Scope"] = "Neutral stitching. No inferred supplier or lettering."
    scene.collection.children.link(c)
    palette = {}
    try:
        for part in parts:
            if part.ink not in palette:
                palette[part.ink] = _material(bpy, part.ink)
            mesh = bpy.data.meshes.new("Harness • "+part.name)
            ob = bpy.data.objects.new(mesh.name, mesh)
            ob[_MARK] = True
            c.objects.link(ob)
            mesh.from_pydata(blender_xyz(part.xyz).tolist(), [], part.triangles.tolist())
            mesh.materials.append(palette[part.ink])
            mesh.update()
            for poly in mesh.polygons:
                poly.use_smooth = True
            if hasattr(mesh, "set_sharp_from_angle"):
                mesh.set_sharp_from_angle(angle=.72)
    except Exception:
        remove(scene)
        raise
    return c
