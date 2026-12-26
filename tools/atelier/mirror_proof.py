"""Two print-proof views of the installed mirror. Run in Blender via track_studio arguments."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector
sys.path.insert(0, str(Path(__file__).resolve().parent))
from track_studio import CARS, arguments, setup
from track_mirrors import datums


def proof(options, code):
    scene = setup(options, code, 'hero')
    cam = scene.camera
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = .292
    cam.data.dof.use_dof = False
    cam.data.clip_start = .01
    cam.data.clip_end = 55.
    cam.data.shift_x = cam.data.shift_y = 0.
    scene.render.resolution_y = round(options.width/1.925)
    scene.render.resolution_x = options.width
    scene.render.use_persistent_data = True
    x, y, z = datums(CARS[code])
    scene.view_settings.exposure = -1.30
    for key, vector in [('a', (-1., .292, .228)), ('b', (-.151, .042, 1.))]:
        # The white right-hand housing on the Cadillac carries reversed
        # inks. Give it the second view instead of showing a blank crown.
        opposite = code == 'MAC-26' and key == 'b'
        if opposite:
            vector = (-1., -.292, .521)
        aim = Vector(((x+4.)*.001, (-z if opposite else z)*.001, (y-6.)*.001))
        cam.location = aim+Vector(vector)*.424
        cam.rotation_euler = (aim-cam.location).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = str(options.out/(code+'-mirror-'+key+'.png'))
        print('Mirror', key, code, scene['Source model SHA-256'], flush=True)
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    args = arguments()
    for model in args.cars:
        proof(args, model)
