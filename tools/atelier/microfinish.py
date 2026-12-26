"""Resolve separate clearcoat and pigment normals for close-range Cycles work.

The flake field is an effective patch of pigment, not an individual chemical
particle. All lengths are in metres in the part's own frame, so the patterns
follow the parts in a disassembly and remain fixed when moving the camera.
"""
import math

import bpy
from mathutils import Vector, geometry

from photography import arithmetic, node, noise, remap, tinted, wire


def linked(bsdf, name):
    return bsdf.inputs[name].links[0].from_socket


def ramp(t, value, lo, hi, a=0., b=1.):
    curve = node(t, 'MapRange', interpolation_type='SMOOTHERSTEP', clamp=True)
    for key, v in [('Value', value), ('From Min', lo), ('From Max', hi), ('To Min', a), ('To Max', b)]:
        wire(t, curve, key, v)
    return curve.outputs[0]


def vec(t, op, a, b=None):
    v = node(t, 'VectorMath', operation=op)
    wire(t, v, 0, a)
    if b is not None:
        wire(t, v, 'Scale' if op=='SCALE' else 1, b)
    return v.outputs[0]


def cells(t, coord, scale, label):
    texture = node(t, 'TexVoronoi', voronoi_dimensions='3D', feature='F1', label=label)
    wire(t, texture, 'Vector', coord)
    wire(t, texture, 'Scale', scale)
    return texture.outputs


def clear_paint_uv(chassis):
    # An unprinted spot inside the ring provides the exact underlying
    # paint data, including custom colours and thin-film masks. Use the
    # actual triangle UVs rather than a baked coordinate in one atlas.
    ok, point, normal, face = chassis.ray_cast((-2.441, -.032, 1.), (0., 0., -1.))
    if not ok or normal.z<.3:
        raise ValueError('Cannot locate the paint on the W17 nose')
    mesh = chassis.data
    tri = mesh.polygons[face]
    coordinates = [mesh.vertices[i].co for i in tri.vertices]
    uv = [Vector((*mesh.uv_layers.active.data[i].uv, 0.)) for i in tri.loop_indices]
    return geometry.barycentric_transform(point, *coordinates, *uv)


def vector_print(scene):
    # Use the same physical projection as surface.glsl. At 4K the
    # 156-texel mask on the badge would otherwise show visible steps.
    if not any(c.name=='W17 • Vehicle' for c in scene.collection.children):
        return
    chassis = next(o for o in scene.objects if o.name.startswith('Chassis • Livery.'))
    blank = clear_paint_uv(chassis)
    chassis.active_material = chassis.active_material.copy()
    t = chassis.active_material.node_tree
    mapping = node(t, 'TexCoord')
    xyz = wire(t, node(t, 'SeparateXYZ'), 0, mapping.outputs['Object']).outputs
    def op(code, a, b=0):
        return arithmetic(t, code, a, b)
    def mix(f, a, b):
        blend = node(t, 'MixRGB')
        for i,value in enumerate((f,a,b)):
            wire(t, blend, i, value)
        return blend.outputs[0]
    u = op('DIVIDE', xyz['Y'], -.129)
    v = op('DIVIDE', op('ADD', xyz['X'], 2.441), -.162)
    radius = op('SQRT', op('ADD', op('MULTIPLY', u, u), op('MULTIPLY', v, v)))
    nz = wire(t, node(t, 'SeparateXYZ'), 0, node(t, 'NewGeometry').outputs['Normal']).outputs['Z']
    covered = op('MULTIPLY', op('LESS_THAN', radius, .518), op('GREATER_THAN', nz, .29))
    # Fold to one of three 120-degree sectors, then measure the
    # distance to the two straight edges of the tapering spoke.
    angle = op('ARCTAN2', u, op('MULTIPLY', v, -1.))
    sector = op('FRACT', op('ADD', op('MULTIPLY', angle, 3./math.tau), .5))
    delta = remap(t, sector, -math.pi/3, math.pi/3)
    along = op('MULTIPLY', radius, op('COSINE', delta))
    across = op('MULTIPLY', radius, op('SINE', delta))
    width = op('SUBTRACT', 9./156., op('MULTIPLY', along, 9./74.))
    spoke = op('LESS_THAN', op('ABSOLUTE', across), width)
    ring = op('LESS_THAN', op('ABSOLUTE', op('SUBTRACT', radius, 72./156.)), 4./156.)
    foil = op('LESS_THAN', op('ABSOLUTE', op('SUBTRACT', radius, 70.5/156.)), 1.22/156.)
    white = op('MAXIMUM', foil, op('MULTIPLY', spoke, op('LESS_THAN', across, 0.)))
    ink = op('MULTIPLY', covered, op('MAXIMUM', ring, spoke))
    uv = mix(covered, mapping.outputs['UV'], (*blank,1.))
    for texture in [n for n in t.nodes if n.type=='TEX_IMAGE']:
        wire(t, texture, 'Vector', uv)
        links = [link.to_socket for link in texture.outputs[0].links]
        rm = texture.image.name.endswith('-rm.png')
        value = (mix(white,(0.,.166,.21,1.),(0.,.236,.14,1.)) if rm else
                 mix(white,(.005,.007,.009,1.),(.77,.79,.81,1.)))
        decal = mix(ink, texture.outputs[0], value)
        decal.node.label = 'W17 • nose print' + (' • response' if rm else ' • ink')
        for target in links:
            t.links.new(decal, target)


def lacquer(t, bsdf, coord):
    metal = linked(bsdf, 'Metallic')
    peel = linked(bsdf, 'Normal')
    # The cured resin has its own much smoother orange-peel reflection.
    # Leave lettering, black vinyl, plain enamel and mirror chrome intact.
    wire(t, bsdf, 'Coat Normal', peel)
    fraction = arithmetic(t, 'MULTIPLY', ramp(t, metal, .404, .714),
                          ramp(t, metal, .88, .956, 1., 0.))
    facet = cells(t, coord, 2440., 'Buried metallic pigment • cluster orientation')
    tilt = vec(t, 'SUBTRACT', facet['Color'], (.5, .5, .5))
    amount = arithmetic(t, 'MULTIPLY', fraction, .178)
    layer = vec(t, 'ADD', peel, vec(t, 'SCALE', tilt, amount))
    wire(t, bsdf, 'Normal', vec(t, 'NORMALIZE', layer))
    # Broader primary lobe at the boundaries between neighbouring clusters.
    rough = arithmetic(t, 'MULTIPLY', ramp(t, facet['Distance'], .14, .82, -.051, .022), fraction)
    wire(t, bsdf, 'Roughness', arithmetic(t, 'ADD', linked(bsdf, 'Roughness'), rough))


def slick(t, bsdf, coord):
    normal = node(t, 'NewGeometry').outputs['Normal']
    lateral = wire(t, node(t, 'SeparateXYZ'), 0, normal).outputs['Y']
    tread = ramp(t, arithmetic(t, 'ABSOLUTE', lateral), .2, .85, 1., 0.)
    # Wear follows the rotation of the tyre about its Y axle. Mask the
    # shoulders so the raised lettering does not get the tread treatment.
    tracks = vec(t, 'MULTIPLY', coord, (.21, 5.9, .21))
    rub = ramp(t, noise(t, tracks, 83., 3., .68), .26, .74)
    skin = ramp(t, noise(t, coord, 413., 2.7, .71), .23, .71)
    granule = cells(t, coord, 318., 'Vulcanised rubber • torn grain')
    bits = ramp(t, granule['Distance'], .072, .243, 1., 0.)
    island = arithmetic(t, 'MULTIPLY', bits, ramp(t, skin, .14, .72))
    topography = arithmetic(t, 'ADD', remap(t, rub, .0, .26), remap(t, skin, 0., .23))
    height = arithmetic(t, 'ADD', topography, island)
    b = node(t, 'Bump', label='Contact surface')
    wire(t, b, 'Height', height)
    wire(t, b, 'Normal', linked(bsdf, 'Normal'))
    wire(t, b, 'Distance', .00047)
    wire(t, b, 'Strength', arithmetic(t, 'MULTIPLY', tread, .74))
    wire(t, bsdf, 'Normal', b.outputs[0])
    # A patch has both a different response to light and a different
    # albedo. Neither variation is an image-space overlay.
    variance = arithmetic(t, 'ADD', remap(t, rub, -.31, .31), remap(t, skin, -.56, .73))
    variance = arithmetic(t, 'ADD', variance, remap(t, island, 0., 2.48))
    gain = arithmetic(t, 'ADD', 1., arithmetic(t, 'MULTIPLY', variance, tread))
    wire(t, bsdf, 'Base Color', tinted(t, linked(bsdf, 'Base Color'), gain))
    slope = arithmetic(t, 'MULTIPLY', tread, remap(t, skin, -.124, .128))
    wire(t, bsdf, 'Roughness', arithmetic(t, 'ADD', linked(bsdf, 'Roughness'), slope))


def cloth(t, bsdf, coord):
    # Interlaced nylon yarns in the part frame. A small amount of the
    # rise over the backrest contributes to longitudinal arc length.
    along = vec(t, 'MULTIPLY', coord, (.42, 2.4, .9))
    fibres = ramp(t, noise(t, along, 610., 1.4), .2, .74, .38, 1.9)
    x,y,z = wire(t, node(t, 'SeparateXYZ'), 0, coord).outputs
    def op(code, a, b=0):
        return arithmetic(t, code, a, b)
    length = op('ADD', x, op('MULTIPLY', z, .29))
    warp = op('MULTIPLY', y, math.tau/.00118)
    weft = op('MULTIPLY', length, math.tau/.00156)
    rib = op('SINE', op('ADD', weft, op('MULTIPLY', op('COSINE', warp), .43)))
    bias = op('SINE', op('MULTIPLY', op('SUBTRACT', warp, weft), .5))
    height = op('ADD', op('MULTIPLY', rib, .31), op('MULTIPLY', bias, .19))
    shade = op('MULTIPLY', fibres, op('ADD', 1., height))
    wire(t, bsdf, 'Base Color', tinted(t, linked(bsdf, 'Base Color'), shade))
    b = node(t, 'Bump', label='Woven webbing')
    wire(t, b, 'Normal', linked(bsdf, 'Normal'))
    wire(t, b, 'Height', height)
    wire(t, b, 'Distance', .00018)
    wire(t, b, 'Strength', .54)
    wire(t, bsdf, 'Normal', b.outputs[0])
    wire(t, bsdf, 'Sheen Weight', .27)
    wire(t, bsdf, 'Sheen Roughness', .62)


def apply(scene):
    # Feature shots, optics and film can also start from a hero file
    # that already has the full surface treatment. Never stack it twice.
    if scene.get('Atelier • microfinish')==1:
        return
    if scene.get('Atelier series')!='track':
        vector_print(scene)
    found = set()
    for m in bpy.data.materials:
        if not m.node_tree or not m.users:
            continue
        bsdf = m.node_tree.nodes.get('Principled BSDF')
        if bsdf is None:
            continue
        t = m.node_tree
        if m.name.startswith('Livery.'):
            lacquer(t, bsdf, node(t, 'TexCoord').outputs['Object'])
            found.add('paint')
        elif m.name.startswith('Slick.'):
            slick(t, bsdf, node(t, 'TexCoord').outputs['Object'])
            found.add('tread')
        elif m.name=='Twill carbon':
            n = node(t, 'NewGeometry').outputs['Normal']
            tangent = vec(t, 'NORMALIZE', vec(t, 'CROSS_PRODUCT', n, (.57, .77, .28)))
            wire(t, bsdf, 'Tangent', tangent)
            wire(t, bsdf, 'Anisotropic', .48)
            wire(t, bsdf, 'Anisotropic Rotation', ramp(t, linked(bsdf, 'Base Color'), .012, .023, 0., .25))
            wire(t, bsdf, 'Coat Normal', n)
            found.add('weave')
        elif m.name=='Harness':
            cloth(t, bsdf, node(t, 'TexCoord').outputs['Object'])
            found.add('harness')
    if found != {'paint', 'tread', 'weave', 'harness'}:
        raise ValueError(f'Expected car materials missing, resolved {sorted(found)}')
    scene['Atelier • microfinish'] = 1


def lens_response(scene, front=False):
    # Keep a fraction of Cycles' unfiltered integration so the denoiser
    # cannot wipe out all subpixel tyre and paint detail. Both inputs are
    # from this exposure. A weak, thresholded PSF softens clipped lamp cores.
    scene.view_layers[0].cycles.denoising_store_passes = True
    group = bpy.data.node_groups.new('Atelier • lens response', 'CompositorNodeTree')
    scene.compositing_node_group = group
    group.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    layers = group.nodes.new('CompositorNodeRLayers')
    layers.location = (-1300, 0)
    mix = group.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.location = (-316, 0)
    mix.label = 'Retain surface texture'
    bpy.context.view_layer.update()
    retention = (.274 if front else .127) * min(1., math.sqrt(scene.cycles.samples/64.))
    # Bright, narrow emitters occasionally produce a very high-variance
    # sample through the haze. Bound only the amount of raw detail we
    # reintroduce. The denoised light transport and the white point are
    # untouched. Use one weight for all three channels to preserve hue.
    def scalar(code, pos, sources):
        n = group.nodes.new('ShaderNodeMath')
        n.location = pos
        n.operation = code
        for i, value in enumerate(sources):
            if isinstance(value, float):
                n.inputs[i].default_value = value
            else:
                group.links.new(value, n.inputs[i])
        return n.outputs[0]
    limit = scalar('MULTIPLY_ADD', (-1010, 520), (layers.outputs['Image'], 3.1 * retention, .034 * retention))
    raw = scalar('MAXIMUM', (-1010, 255), (layers.outputs['Noisy Image'], .0001))
    weight = scalar('DIVIDE', (-786, 411), (limit, raw))
    cap = scalar('MINIMUM', (-570, 411), (weight, retention))
    group.links.new(cap, mix.inputs[0])
    group.links.new(layers.outputs['Image'], mix.inputs[6])
    group.links.new(layers.outputs['Noisy Image'], mix.inputs[7])
    glare = group.nodes.new('CompositorNodeGlare')
    glare.location = (0, 0)
    glare.inputs['Type'].default_value = 'Fog Glow'
    glare.inputs['Quality'].default_value = 'High'
    glare.inputs['Threshold'].default_value = 6.8
    glare.inputs['Strength'].default_value = .146 if front else .052
    glare.inputs['Size'].default_value = .213
    group.links.new(mix.outputs[2], glare.inputs['Image'])
    output = group.nodes.new('NodeGroupOutput')
    output.location = (312, 0)
    group.links.new(glare.outputs['Image'], output.inputs['Image'])
    scene.render.use_compositing = True
