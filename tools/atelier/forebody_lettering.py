"""Re-register four individual letters on the existing signed flank artwork.

X runs aft in metres. Heights on the VF fin are measured on a rising line.
Flip the group around its mounting station on the far bank. The painted
baseline rises towards the cockpit on both banks and the letters read GR.
The original keylines, paint joints and end of the scoop stay independent.
"""
import math
from pathlib import Path
from typing import NamedTuple

from forebody_index import digest, read
import forebody_banks as banks
from forebody_crown import cover, packed, MASTER, INK

TAG = 'Side print / letter spacing'


class Letter(NamedTuple):
    name: str
    ink: str
    axis: float                     # mirror axis for the entire impression
    x: float                        # centre of each letter on the near bank
    level: float                    # height, or height + baseline correction
    width: float
    height: float
    source: tuple                   # original x, height, width, height on the flank plate


DIES = {
    'VF-26': (
        Letter('R', 'cf0128', 1.089, .875, 1.002, .577, .214, (.818, .854, .492, .212)),
        Letter('G', '0c0c10', 1.089, 1.270, .986, .655, .209, (1.285, .757, .512, .212)),
    ),
    'SF-26': (
        Letter('ibm', '183f83', .326, .326, .662, .206, .084, (.333, .678, .176, .064)),
        Letter('zyn', '17171b', .020, .020, .663, .169, .060, (.002, .659, .148, .051)),
    ),
}


def chart(code):
    assert digest(MASTER) == INK
    return [list(row[:-1])+[list(row.source)] for row in DIES[code]]


def window(c, code, x, y, h):
    """Keep the black/red stripe on Haas and the tricolore on Ferrari."""
    z = c.calc('ABSOLUTE', y)
    if code == 'VF-26':
        level = c.plus(.205, x, h)
        hem = c.plus(-.042, c.calc('MAXIMUM', 0., c.sub(x, 1.28)), .624)
        clean = c.mul(c.window(x, .562, 1.568, .003), c.window(level, .864, 1.144, .002),
                      c.ramp(-.001, .001, c.sub(h, hem)), c.ramp(.31, .29, z))
        # Roll the baseline near the aft tip instead of cropping the G.
        tip = c.mul(c.calc('MAXIMUM', 0., c.sub(x, 1.251)), c.ramp(1.111, .974, level))
        return clean, c.plus(-.205, tip, level)
    zone = c.add(c.mul(c.window(x, .201, .446, .003), c.window(h, .619, .708, .002)),
                 c.mul(c.window(x, -.096, .142, .003), c.window(h, .625, .696, .002)))
    return c.mul(zone, c.window(z, .222, .403, .005)), h


def position(c, facing, x, level, letter):
    run = c.plus(facing, c.sub(x, letter.axis), letter.axis-letter.x)
    u = c.mul(run, 1./letter.width)
    v = c.mul(c.sub(level, letter.level), 1./letter.height)
    if letter.name == 'G':
        # The lower stroke sweeps over the shoulder. Preserve the thin return
        # and the diagonal where the spur crosses the foot of the R.
        toe = c.mul(c.ramp(.102, -.249, u), c.ramp(.044, -.542, v))
        u = c.plus(-.241, toe, u)
        lift = c.mul(c.ramp(-.493, -.365, v), c.ramp(-.061, -.367, v))
        v = c.plus(.145, lift, v)
    if letter.name == 'R':
        # Clear the stepped service hatch under the R. Shorten only its
        # descending leg, keeping the bowl and the GR junction in register.
        v = c.plus(-.097, c.mul(c.ramp(.025, -.197, u), c.ramp(.035, -.438, v)), v)
    return u, v


def mask(c, die, u, v):
    """Address the transparent artwork, including the two individual GR crops."""
    if die.name in ('ibm', 'zyn'):
        return c.label(die.name, u, 1., v, 0., 0., 1., 1.)[0]
    # flanks.haas rotates the two source boxes by 11.6 degrees. Invert
    # that rotation to sample the same letters at full plate resolution.
    _, _, w, h = die.source
    a = math.radians(11.6)
    q = c.plus(-1./math.cos(a), u, c.plus(math.sin(a)*h/w, v, .5))
    r = c.plus(-math.cos(a), v, .5)
    left = 18 if die.name == 'G' else 152
    sx = c.plus(-135./320., q, .5-left/320.)
    sy = c.plus(-82./155., r, .5-62./155.)
    matte, colour = c.label('gr', sx, 1., sy, 0., 0., 1., 1.)
    # The white diagonal keylines on the outside of each coloured panel
    # are not lettering. Clip them before compositing G on top of R.
    diagonal = c.plus(.16, r, q)
    trim = (c.ramp(.072, .088, diagonal) if left == 18
            else c.ramp(1.093, 1.076, diagonal))
    return c.mul(matte, c.ramp(.018, .81, c.xyz(colour)[1]), trim,
                 c.window(q, 0., 1., .002), c.window(r, 0., 1., .002))


def graph(code):
    import bpy
    from forebody_enamel import Coat, wire
    c = Coat.__new__(Coat)
    t = c.g = bpy.data.node_groups.new(TAG+' / '+code, 'ShaderNodeTree')
    t['Application'] = digest(Path(__file__))
    vf = code == 'VF-26'
    names = ['Pigment', 'Response']+(['Top coat'] if vf else [])
    for direction in ('INPUT', 'OUTPUT'):
        for name in names:
            t.interface.new_socket(name=name, in_out=direction, socket_type='NodeSocketColor')
    src, dst = t.nodes.new('NodeGroupInput'), t.nodes.new('NodeGroupOutput')
    x, y, h = c.xyz(c.node('TexCoord', 'Body metres').outputs['Object'])
    facing = c.calc('SIGN', y)
    field, level = window(c, code, x, y, h)
    edge = c.ramp(.283, .291, c.calc('ABSOLUTE', y))
    colour = 'f2f2f1' if vf else 'f5f5f2'
    stock = packed('bd429c' if vf else '2c5d05')
    for letter in DIES[code]:
        u, v = position(c, facing, x, level, letter)
        paint = mask(c, letter, u, v)
        if not vf:
            paint = c.mul(paint, edge)
        colour = c.mix(paint, colour, letter.ink, label=letter.name)
        stock = c.mix(paint, stock, packed('2c5d05'), label='Response / '+letter.name)
    for i, target in enumerate((colour, stock, packed('ffffff'))[:len(names)]):
        wire(t, c.mix(field, src.outputs[i], target, label=names[i]), dst.inputs[i])
    c.layout(dst)
    return t


def insert(sc):
    # Two geometries share the same UV footprint along the joint. The
    # removable liner is an independent slot in the recessed body kit.
    target = '0892 Engine cowling'
    obj, = [ob for ob in sc.objects if ob.type == 'MESH' and not ob.hide_render
            and (str(ob.get('Recessed kit', '')) == '892' or
                 (ob.get('Fitted part') == target and len(ob.data.uv_layers)))]
    ix = 0 if obj.get('Fitted part') else 2
    assert not obj.parent and len(obj.data.uv_layers)
    assert max(abs(obj.matrix_world[i][j]-int(i == j)) for i in range(4) for j in range(4)) < .00001
    return obj, ix


def fit_insert(sc, cache, exchange):
    obj, index = insert(sc)
    source = obj.material_slots[index].material
    if not obj.library and not source.library:
        return
    if source not in cache:
        dye = source.copy()
        dye.name = 'VF-26 / GR • cowling'
        cache[source] = dye
    target = obj.copy() if obj.library else obj
    slot = target.material_slots[index]
    slot.link = 'OBJECT'
    slot.material = cache[source]
    assert target.data == obj.data and target.matrix_basis == obj.matrix_basis
    if obj.library:
        assert exchange is not None
        exchange(sc.collection, {obj: target}, 'GR')
        assert insert(sc)[0] == target


def substrates(sc, code):
    if code == 'VF-26':
        mat = cover(sc, code)
        yield mat, banks.paths(mat.node_tree, code)
        obj, index = insert(sc)
        other = obj.material_slots[index].material
        assert not obj.library and not other.library and mat != other
        yield other, banks.paths(other.node_tree, code)
    else:
        assert code == 'SF-26'
        for mat, shell in banks.panels(sc, code):
            assert not shell
            node, = [n for n in mat.node_tree.nodes if n.label == banks.TAG]
            yield mat, list(node.outputs[:2])


def interpose(mat, sockets, group, tag):
    """Insert a single transfer before all consumers of each channel."""
    from forebody_enamel import wire
    assert not mat.library and tag not in mat
    tree = mat.node_tree
    node = tree.nodes.new('ShaderNodeGroup')
    node.node_tree, node.label, node.width = group, tag, 238.
    node.location = (max(s.node.location.x for s in sockets)+300.,
                     max(s.node.location.y for s in sockets)-68.)
    for n in tree.nodes:
        if n != node and n.location.x >= node.location.x-25.:
            n.location.x += 304.
    assert len(sockets) == len(node.inputs) == len(node.outputs)
    for i, socket in enumerate(sockets):
        targets = [link.to_socket for link in socket.links]
        assert targets
        wire(tree, socket, node.inputs[i])
        for target in targets:
            wire(tree, node.outputs[i], target)
    mat[tag] = group['Application']


def check_links(mat, sockets, stamp, tag):
    node, = [n for n in mat.node_tree.nodes if n.label == tag]
    assert node.node_tree['Application'] == mat[tag] == stamp
    for i, socket in enumerate(sockets):
        link, = socket.links
        assert link.to_socket == node.inputs[i] and node.outputs[i].is_linked
    return node.node_tree


def fit(sc, code, cache, exchange=None):
    import bpy
    assert TAG not in sc and code in DIES
    if code == 'VF-26':
        fit_insert(sc, cache, exchange)
    if code not in cache:
        cache[code] = graph(code)
    for mat, sockets in substrates(sc, code):
        if TAG not in mat:
            interpose(mat, sockets, cache[code], TAG)
    sc[TAG] = digest(Path(__file__))
    bpy.context.view_layer.update()
    return check(sc, code)


def check(sc, code):
    import bpy
    assert sc[TAG] == digest(Path(__file__))
    group, = {check_links(mat, sockets, sc[TAG], TAG) for mat, sockets in substrates(sc, code)}
    info = read(MASTER.with_name('impressions.json'))
    stamps = [n for n in group.nodes if n.type == 'TEX_IMAGE']
    assert sorted(n.label for n in stamps) == (['gr', 'gr'] if code == 'VF-26' else ['ibm', 'zyn'])
    assert all(n['Reference'] == info[n.label]['sha256'] and not n.image.is_missing
               and Path(bpy.path.abspath(n.image.filepath)).resolve() == MASTER for n in stamps)
    return chart(code)
