"""Render the empty floor, fog and lamps at the two locked studio angles.

Keep the car, contact shadow and moving reflection out of these JPEGs. Only
the perspective and exposure are shared with the interactive renderer.
"""
import argparse
from pathlib import Path

import bpy
from mathutils import Vector
from optics import wet_lights
from photography import camera, configure, studio


def plate(options, angle):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    configure(options)
    front = angle == 'front'
    cam = camera(angle)
    span = 3.0 if front else 7.84
    if front:
        distance = (cam.location-Vector((-1.62,0,.468))).length
    else:
        # Match the orbit camera's default .733 / .318 azimuth and elevation.
        from math import sin, cos
        azimuth, elevation, distance = -.733, .318, 9
        target = Vector((-.268,0,.408))
        cam.location = target+distance*Vector((sin(azimuth)*cos(elevation),
                                               -cos(azimuth)*cos(elevation),sin(elevation)))
        cam.rotation_euler = (target-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.data.lens = cam.data.sensor_width*distance/span
    cam.data.sensor_fit = 'HORIZONTAL'
    studio(angle,options.hdri,front)
    scene = bpy.context.scene
    # Cover a full portrait phone with actual fog and floor. Extend only
    # the top of the volume, preserving its world-space turbulence and lamps.
    if front:
        wet_lights(scene)
        fog=scene.objects['Haze • backlit'].data
        for vertex in fog.vertices:
            if vertex.co.z>0:
                vertex.co.z=4.
        fog.update()
    scene.render.resolution_y = round(options.width*(2.1875 if front else .625))
    scene.render.filepath = str(options.out/(angle+'-stage.jpg'))
    bpy.ops.render.render(write_still=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--hdri',type=Path,required=True)
    parser.add_argument('--width',type=int)
    parser.add_argument('--samples',type=int,default=56)
    parser.add_argument('--threads',type=int,default=4)
    parser.add_argument('--device',default='AUTO')
    parser.add_argument('--exposure',type=float,default=-1.7)
    parser.add_argument('--view',nargs='+',choices=['hero','front'],default=['hero','front'])
    opts = parser.parse_args()
    opts.format = 'JPEG'
    opts.out = opts.out.resolve()
    opts.out.mkdir(parents=True,exist_ok=True)
    width=opts.width
    for angle in opts.view:
        opts.width=width or (1792 if angle=='front' else 2240)
        plate(opts,angle)
