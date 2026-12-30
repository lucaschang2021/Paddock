"""Linked outward-only endplate pigments. Original UVs and inner carbon stay intact."""
from pathlib import Path
import bpy
import numpy as np
import forebody_front_field as field
from forebody_wall_print import BARE, BORDER, GROUND, OVERPRINT, PANELS, SECOND, SHELF, STRIP, digest, stock
from forebody_enamel import Coat, TARGET, wire, srgb

DOMAIN = 'Front wall faces'
BLADE = 'Outwash moulding'
TITLE = 'Outboard film'


def membership(mesh, rule):
    xyz = field.coordinates(mesh)
    tri = field.indices(mesh).reshape(-1, 3)
    # Follow all face islands touched by the two changed panels,
    # including any caps that have their own normals.
    used = np.zeros(len(xyz), bool)
    used[rule.get('upright', rule['ids'])] = True
    for _ in range(64):
        current = int(used.sum())
        used[tri[np.any(used[tri], axis=1)]] = True
        if int(used.sum()) == current:
            break
    assert np.all(np.all(used[tri], axis=1) == np.any(used[tri], axis=1))
    faces = np.all(used[tri], axis=1)
    return xyz, tri, used, faces


def mark(mesh, rule, create):
    xyz, tri, used, faces = membership(mesh, rule)
    assert len(tri) == len(mesh.polygons) and faces.sum() in (3192, 3992)
    ids = tri[faces]
    y = xyz[ids, 1]
    assert np.min(abs(y)) > .55 and np.max(abs(y)) < .80
    assert int(np.sum(y[:, 0] > 0.))*2 == len(y)
    assert np.all(np.sign(y) == np.sign(y[:, :1]))
    if create:
        assert DOMAIN not in mesh.attributes
        zone = mesh.attributes.new(DOMAIN, type='FLOAT', domain='FACE')
        zone.data.foreach_set('value', faces.astype('f'))
        mesh.update()
    zone = mesh.attributes[DOMAIN]
    values = np.empty(len(faces), 'f')
    zone.data.foreach_get('value', values)
    assert np.array_equal(faces, values) and zone.domain == 'FACE'
    result = dict(triangles=int(faces.sum()), faces=field.hasharr(values))
    if rule.get('cadillac'):
        # Retain both unmodified islands on the original MAC-26 mesh.
        rule['blade'] = np.flatnonzero((abs(xyz[:, 1]) > .775) &
                                       (xyz[:, 0] < -2.) & (xyz[:, 2] > .275))
        assert len(rule['blade']) == 268
    if 'blade' in rule:
        _, _, foil, selected = membership(mesh, {'ids': rule['blade']})
        assert not np.any(faces & selected) and not np.any(foil & used)
        assert np.min(abs(xyz[foil, 1])) > .645 and np.max(abs(xyz[foil, 1])) <= .9001
        assert np.all(xyz[foil, 2] > .218) and np.all(xyz[foil, 2] < .380)
        assert np.all(xyz[foil, 0] < -1.998)
        if create:
            assert BLADE not in mesh.attributes
            mask = mesh.attributes.new(BLADE, type='FLOAT', domain='FACE')
            mask.data.foreach_set('value', selected.astype('f'))
            mesh.update()
        mesh.attributes[BLADE].data.foreach_get('value', values)
        assert np.array_equal(values, selected)
        result.update(foil=int(selected.sum()), laminate=field.hasharr(values))
    return result


def master(code, path):
    title = code+' / Two outboard prints'
    if title in bpy.data.images:
        return bpy.data.images[title]
    image = bpy.data.images.load(str(path), check_existing=False)
    assert tuple(image.size) == (1312, 360)
    image.name = title
    image['Print SHA'] = digest(path)
    return image


class Endplate(Coat):
    def __init__(self, code, path):
        g = self.g = bpy.data.node_groups.new(code+' / Outboard print', 'ShaderNodeTree')
        for direction in ('INPUT', 'OUTPUT'):
            for i, key in enumerate(TARGET):
                port = g.interface.new_socket(name=key, in_out=direction,
                                              socket_type='NodeSocketFloat' if i else 'NodeSocketColor')
                if i:
                    port.min_value = 0.
                    port.max_value = 1.
        start = g.nodes.new('NodeGroupInput')
        end = g.nodes.new('NodeGroupOutput')
        add, sub, mul, step = self.add, self.sub, self.mul, self.ramp
        datum, binder = PANELS[code]
        cx, center, width, height = [v*.001 for v in datum]
        x, y, h = self.xyz(self.node('TexCoord', 'Local metres').outputs['Object'])
        raw = self.node('NewGeometry', 'Exterior / face direction').outputs['Normal']
        obj_space = self.node('VectorTransform', 'Body frame', vector_type='NORMAL',
                              convert_from='WORLD', convert_to='OBJECT')
        wire(g, raw, obj_space.inputs[0])
        normal = self.xyz(obj_space.outputs[0])[1]
        side = self.calc('SIGN', y)
        outward = step(.06, .155, mul(normal, side))
        zone = self.node('Attribute', 'Two islands', attribute_name=DOMAIN).outputs['Fac']
        area = mul(zone, outward)
        u = add(.5, mul(side, sub(cx, x), 1./width))
        v = self.plus(sub(h, center), 1./height, .5)
        if code in SECOND:
            edge, strip = SECOND[code]
            sx, sy, sw, sh = [p*.001 for p in strip]
            below = step(edge*.001+.003, edge*.001-.003, h)
            low_u = add(.5, mul(side, sub(sx, x), 1./sw))
            low_v = self.plus(sub(h, sy), 1./sh, .5)
            u = self.plus(below, sub(low_u, u), u)
            v = self.plus(below, sub(low_v, v), v)
        if code == 'VF-26':
            v = self.calc('MINIMUM', .760, v)
        if code == 'VCARB-03':
            v = self.plus(step(.586, .67, v), .039, v)
        roll = self.node('CombineXYZ', 'Paired print / 1 mm datum')
        clip = lambda v, size: self.calc('MINIMUM', 1.-.5/size, self.calc('MAXIMUM', .5/size, v))
        wire(g, mul(.5, add(clip(u, 656), self.calc('LESS_THAN', y, 0.))), roll.inputs[0])
        wire(g, clip(v, 360), roll.inputs[1])
        die = self.node('TexImage', TITLE, image=master(code, path), extension='EXTEND', interpolation='Linear')
        wire(g, roll.outputs[0], die.inputs[0])
        ink = die.outputs['Color']
        tone, ground = GROUND[code]
        dist = self.node('VectorMath', 'Separate the stencil', operation='DISTANCE')
        wire(g, ink, dist.inputs[0])
        wire(g, srgb(ground)[:3], dist.inputs[1])
        flood = step(.038, .002, dist.outputs['Value'])
        colour = self.mix(flood, ink, tone, label='Basecoat / '+code)
        # Keep the isolated moulding in its own normal and IOR domain.
        r, green, b = self.xyz(ink)
        high = self.calc('MAXIMUM', self.calc('MAXIMUM', r, green), b)
        if code == 'MAC-26':
            inlay = step(.013, .043, high)
            colour = self.mix(inlay, colour, STRIP[0], label='Edge foil')
        if code in ('VCARB-03', 'MCL40', 'VF-26'):
            legend = step(.82, .21, high)
        else:
            legend = step(.078, .334, high)
        if code in ('A526', 'AMR26', 'MAC-26'):
            legend = mul(legend, 0.)
        carbon = mul(1., 0.)
        if code in BORDER:
            # Piecewise datum runs inside the true top edge. This is
            # the cut of the pigment, never a change to the silhouette.
            mm = mul(x, 1000.)
            samples = BORDER[code]
            edge = samples[0][1]
            for (left, low), (right, up) in zip(samples, samples[1:]):
                t = self.node('MapRange', interpolation_type='LINEAR', clamp=True)
                for j, q in enumerate((mm, left, right, 0., 1.)):
                    wire(g, q, t.inputs[j])
                edge = self.plus(t.outputs[0], up-low, edge)
            carbon = step(-.0012, .0012, sub(h, mul(edge, .001)))
            if code == 'AMR26':
                rail = self.plus(h, .17, -2.177)
                aft = step(-.002, .002, sub(x, rail))
                carbon = self.calc('MAXIMUM', carbon, aft)
                carbon = self.calc('MAXIMUM', carbon, step(-2.631, -2.641, x))
            if code == 'MCL40':
                # Small dark cutout behind the shelf. Its upper crest
                # follows the roll-over but does not crop the workday arc.
                d = add(x, 2.208)
                u = mul(d, 1./.116)
                yh = self.plus(d, .076, sub(h, .295))
                v = mul(self.plus(mul(u, u), .011, yh), 1./.028)
                pocket = step(1.07, .93, add(mul(u, u), mul(v, v)))
                carbon = self.calc('MAXIMUM', carbon, pocket)
            colour = self.mix(carbon, colour, '0c0e14', label='Dry edge / '+code)
            if code == 'AMR26':
                dx = self.calc('MINIMUM', add(x, 2.155), 0.)
                dy = sub(h, .241)
                radius = self.calc('SQRT', add(mul(dx, dx), mul(dy, dy)))
                base = mul(step(-2.111, -2.121, x), step(.028, .024, radius))
                rim = mul(base, step(.014, .022, radius))
                colour = self.mix(base, colour, '221e22', label='Access pocket')
                colour = self.mix(rim, colour, '796160', label='Bare edge')
                carbon = self.calc('MAXIMUM', carbon, base)
        # A small amount of carbon read-through under the dark paint.
        yarn = self.fabric(x, h, y)
        twill = mul(step(.078, .014, high), sub(1., legend))
        if code == 'RB22':
            twill = mul(step(.112, .027, high), sub(1., legend))
        tow = mul(sub(yarn, .45), twill)
        colour = self.scale(colour, self.plus(tow, .89 if code == 'RB22' else .39, 1.),
                            label='Tow under resin')
        panel = self.mix(area, start.outputs[0], colour, label='Front wing ends only')
        if code in SHELF:
            blade = self.node('Attribute', 'Independent vane', attribute_name=BLADE).outputs['Fac']
            hue, resin = SHELF[code]
            fibre = self.fabric(x, y, h)
            plain = self.mix(1., panel, hue, label='Vane stock')
            satin = self.scale(plain, self.plus(sub(fibre, .46), .656, 1.), label='Cross-ply')
            panel = self.mix(blade, panel, satin, label='Exposed diveplane')
        wire(g, panel, end.inputs[0])
        for j, (base, inked, exposed) in enumerate(zip(binder, OVERPRINT, BARE), 1):
            film = self.plus(legend, inked-base, base)
            if code == 'MAC-26':
                film = self.plus(inlay, sub(STRIP[1][j-1], film), film)
            film = self.plus(carbon, sub(exposed, film), film)
            if j == 1:
                film = self.plus(tow, -.058, film)
            original = start.outputs[j]
            final = self.plus(area, sub(film, original), original)
            if code in SHELF:
                raw = resin[j-1]
                if j == 1:
                    raw = self.plus(sub(fibre, .46), -.068, raw)
                final = self.plus(blade, sub(raw, final), final)
            wire(g, final, end.inputs[j])
        self.layout(end)


def apply(scene, code, root, active):
    ob, = [o for o in scene.objects if o.get('Outboard shoulder') == '1-paint']
    assert ob.active_material.get('Finish') == 'Foreplane' and DOMAIN in ob.data.attributes
    graph = ob.active_material.node_tree
    bsdf, = [q for q in graph.nodes if q.type == 'BSDF_PRINCIPLED']
    path = stock(root, code)
    assert not path.is_symlink() and path.is_file()
    if active and not any(n.label == TITLE for n in graph.nodes):
        layer = graph.nodes.new('ShaderNodeGroup')
        layer.label = TITLE
        layer.node_tree = Endplate(code, path).g
        layer.width = 267.
        layer.location = bsdf.location
        bsdf.location.x += 334.
        for n in graph.nodes:
            if n.type == 'OUTPUT_MATERIAL':
                n.location.x += 334.
        for key in TARGET:
            port = bsdf.inputs[key]
            wire(graph, port.links[0].from_socket if port.is_linked else port.default_value, layer.inputs[key])
            wire(graph, layer.outputs[key], port)
    stamp, = [n for n in graph.nodes if n.label == TITLE]
    assert not stamp.node_tree.library
    if code in ('R26', 'MAC-26') and active and not any(n.label == 'Outboard twill' for n in graph.nodes):
        # At grazing angles the outer ply diffuses most of the reflection.
        # Keep a visible strip reflection on the resin between the fibres.
        out, = [n for n in graph.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output]
        mask = graph.nodes.new('ShaderNodeAttribute')
        mask.attribute_name = BLADE
        mask.location = tuple(x + y for x, y in zip(bsdf.location, (0., 410.)))
        cover = graph.nodes.new('ShaderNodeMath')
        cover.operation = 'MULTIPLY'
        cover.location = tuple(x + y for x, y in zip(bsdf.location, (288., 410.)))
        wire(graph, mask.outputs['Fac'], cover.inputs[0])
        cover.inputs[1].default_value = .854 if code == 'R26' else .81
        cloth = graph.nodes.new('ShaderNodeBsdfDiffuse')
        cloth.location = tuple(x + y for x, y in zip(bsdf.location, (288., 142.)))
        wire(graph, stamp.outputs['Base Color'], cloth.inputs['Color'])
        cloth.inputs['Roughness'].default_value = .42
        if bsdf.inputs['Normal'].is_linked:
            wire(graph, bsdf.inputs['Normal'].links[0].from_socket, cloth.inputs['Normal'])
        mix = graph.nodes.new('ShaderNodeMixShader')
        mix.label = 'Outboard twill'
        mix.location = tuple(x + y for x, y in zip(bsdf.location, (556., 124.)))
        out.location.x += 573.
        wire(graph, cover.outputs[0], mix.inputs[0])
        wire(graph, bsdf.outputs[0], mix.inputs[1])
        wire(graph, cloth.outputs[0], mix.inputs[2])
        wire(graph, mix.outputs[0], out.inputs['Surface'])
    if code in ('R26', 'MAC-26'):
        mix, = [n for n in graph.nodes if n.label == 'Outboard twill']
        assert mix.inputs[1].links[0].from_node == bsdf
        assert mix.inputs[2].links[0].from_node.type == 'BSDF_DIFFUSE'
        assert mix.outputs[0].links[0].to_node.type == 'OUTPUT_MATERIAL'
    for key in TARGET:
        assert bsdf.inputs[key].links[0].from_node == stamp
        assert stamp.inputs[key].is_linked
    sheet, = [n.image for n in stamp.node_tree.nodes if n.label == TITLE]
    assert not sheet.is_missing and sheet['Print SHA'] == digest(path)
    assert Path(bpy.path.abspath(sheet.filepath)).resolve() == path.resolve()
    return dict(file=path.name, image=sheet['Print SHA'], nodes=len(stamp.node_tree.nodes))
