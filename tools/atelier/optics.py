"""Full-resolution W17 paint studies from the portable Cycles files.

Input photos are never read. Use --crop for a small full-density render
of an area, so the size of surface detail can be checked before printing.
"""
from argparse import ArgumentParser
from pathlib import Path
import time

import bpy

from microfinish import apply, lens_response, linked, ramp
from photography import align, arithmetic, arrange, configure, fixture, node, noise, wire
from lights import detail_panels, blender


def extra_lights(rig):
    for panel in detail_panels():
        if panel.power[rig]:
            fixture(panel.name,blender(panel.source),blender(panel.aim),panel.size,
                    panel.power[rig],panel.colour,blender(panel.axis))


def wet_lights(scene):
    # Only modify the lighting. The desktop and live sets each need
    # their own exact camera projection.
    t = bpy.data.materials['Haze • scattering medium'].node_tree
    fog = next(n for n in t.nodes if n.type=='VOLUME_SCATTER')
    p = node(t, 'NewGeometry').outputs['Position']
    vapour = ramp(t, noise(t, p, 10.4, 5., .64), .24, .71, .18, 1.94)
    wire(t, fog, 'Density', arithmetic(t, 'MULTIPLY', linked(fog, 'Density'), vapour))
    # Barn doors keep the red haze near the centreline and leave the
    # shoulders of the tyres in warm, almost neutral backlight.
    for light in scene.objects:
        if light.name.startswith('Lamp capsule'):
            light.location.z += .069
            light.location.y *= 1.28
        if light.type!='LIGHT':
            continue
        if light.name.startswith('Haze backlight'):
            sign = 1 if light.location.y>0 else -1
            align(light, (3., 1.38*sign, .84), (0,1,0))
            light.data.energy = 64.
            light.data.spread = .96
            light.data.color = (1., .91, .69)
        elif light.name.startswith('Warning light spill'):
            light.data.energy = 12.
            light.location.z += .045
            light.data.shadow_soft_size = .052
        elif light.name.startswith('Red warning light'):
            light.data.spread = .67
            light.data.energy = 16.5
    # Long narrow return in the multi-element front wing, extending
    # beyond the tyres. Keep the virtual strip out of the camera's frustum.
    extra_lights(1)


def overhead(scene):
    # Rake the harness and the edge of the seat, with a weak transverse
    # softbox that is reflected along the cockpit's carbon lip.
    extra_lights(2)


def render(view, args):
    start = time.monotonic()
    key = 'W17-'+view
    bpy.ops.wm.open_mainfile(filepath=str(args.studio/(key+'.blend')), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    configure(args)
    apply(scene)
    if view=='front':
        # Keep the nose, tread, wing and silver shoulders in focus.
        scene.camera.data.dof.aperture_fstop = 43
        scene.camera.data.lens *= 1.028
        scene.camera.data.shift_y = -.0095
        wet_lights(scene)
    else:
        overhead(scene)
    lens_response(scene, view=='front')
    for m in bpy.data.materials:
        if m.node_tree:
            arrange(m.node_tree)
    if args.save:
        bpy.context.preferences.filepaths.save_version = 0
        scene.render.filepath = '//'+key+'.png'
        bpy.ops.wm.save_as_mainfile(filepath=str(args.out/(key+'.blend')), compress=True)
    if args.crop:
        r = scene.render
        r.use_border = r.use_crop_to_border = True
        r.border_min_x,r.border_min_y,r.border_max_x,r.border_max_y = args.crop
    scene.render.filepath = str(args.out/(key+'.png'))
    bpy.ops.render.render(write_still=True)
    if args.stills:
        scene.render.image_settings.file_format = 'JPEG'
        scene.render.image_settings.quality = 94
        bpy.data.images['Render Result'].save_render(str(args.stills/(key+'.jpg')),scene=scene)
    print('Saved', key, round(time.monotonic()-start, 1), 'seconds', flush=True)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('studio', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--view', nargs='+', choices=('front','cockpit'), default=('front','cockpit'))
    parser.add_argument('--samples', type=int, default=128)
    parser.add_argument('--width', type=int, default=3840)
    parser.add_argument('--device', choices=('AUTO','CPU','CUDA','OPTIX','HIP','METAL'), default='AUTO')
    parser.add_argument('--threads', type=int, default=7)
    parser.add_argument('--save', action='store_true')
    parser.add_argument('--stills', type=Path, help='Use the two finished photographs for the in-app W17 album')
    parser.add_argument('--crop', type=float, nargs=4, metavar=('LEFT','BOTTOM','RIGHT','TOP'))
    parser.set_defaults(exposure=-1.7, format='PNG')
    options = parser.parse_args()
    options.studio = options.studio.resolve()
    options.out = options.out.resolve()
    if options.studio==options.out:
        parser.error('Use a new directory to preserve the source frames and scenes')
    if options.stills:
        if options.crop or options.width!=3840 or options.samples<128:
            parser.error('Album prints require a complete 3840 px frame at 128 or more samples')
        options.stills=options.stills.resolve()
        options.stills.mkdir(parents=True,exist_ok=True)
    if options.crop and (options.save or any(not 0<=a<b<=1 for a,b in zip(options.crop[:2], options.crop[2:]))):
        parser.error('Crops require a normalized rectangle and cannot be used with --save')
    options.out.mkdir(exist_ok=True, parents=True)
    for item in options.view:
        render(item, options)
