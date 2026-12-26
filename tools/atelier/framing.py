"""Transfer a live Atelier camera and grouping to Blender without baking pixels.

The viewer uses +Y up, -X forward. Blender uses +Z up, -X forward. Both
perspective and orthographic windows are defined by the horizontal span in
metres through the orbit centre, even in a portrait viewport.
"""
import math

import bpy
from mathutils import Matrix, Vector

from closeups import orbit_distance

# assemble() in surface.glsl in Blender coordinates. The final four groups
# are the left and right wheel assemblies, with left at positive Blender Y.
SEPARATION = ((0,0,0),(-.69,0,.11),(.57,0,.375),(0,.87,.2),(0,-.87,.2),
              (.17,0,.87),(-.10,0,.55),(0,0,-.38),(0,.93,0),(0,-.93,0),
              (0,.93,0),(0,-.93,0))


def pose(job):
    view = job['view']
    a,b = job['yaw'],job['pitch']
    x,y,z = job['centre']
    if not (isinstance(view,int) and 0<=view<=12 and .12<=job['aspect']<=12 and
            .1<=job['span']<=160 and all(math.isfinite(t) for t in (a,b,x,y,z))):
        raise ValueError('Invalid camera')
    centre = Vector((x,-z,y))
    distance = orbit_distance(view)
    if view==5 and job.get('series')=='track':
        from w17_pose import head_on
        distance=head_on()[2]
    back = Vector((math.sin(a)*math.cos(b),-math.cos(a)*math.cos(b),math.sin(b)))
    right = Vector((math.cos(a),math.sin(a),0.))
    # Keep the user's roll through both poles, including underside views.
    rotation = Matrix((right, back.cross(right), back)).transposed()
    return centre + distance*back, rotation, distance


def lighting(job):
    pos,rotation,_ = pose(job)
    look = -rotation.col[2]
    if job['view']==5 and look.x>.9 and pos.z>.03:
        return 'front'
    return 'cockpit' if job['view'] in (2,4) else 'hero'


def inspection_arch(position):
    """Add three physical area lights at the specified longitudinal station."""
    from lights import blender, inspection_panels
    from photography import fixture
    if type(position) not in (int,float) or not -3.5<=position<=3.5:
        raise ValueError('Inspection arch position must be within the rail')
    arch=[]
    for panel in inspection_panels():
        light = fixture(panel.name,blender(panel.source),blender(panel.aim),panel.size,
                        panel.power[0],panel.colour,blender(panel.axis))
        light.location.x+=position
        arch.append(light)
    return arch


def reframe(job,cam,long_edge):
    scene = bpy.context.scene
    pos,rotation,distance = pose(job)
    cam.name = 'Atelier • custom'
    cam.location = pos
    cam.rotation_euler = rotation.to_euler()
    lens = cam.data
    lens.sensor_fit = 'HORIZONTAL'
    lens.dof.use_dof = False
    if job['view'] in (1,2,4,7):
        lens.type = 'ORTHO'
        lens.ortho_scale = job['span']
    else:
        lens.type = 'PERSP'
        lens.lens = lens.sensor_width * distance / job['span']
    aspect = job['aspect']
    scene.render.resolution_x = round(long_edge*min(1.,aspect))
    scene.render.resolution_y = round(long_edge*min(1.,1./aspect))
    return pos


def transfer(job,cam,vehicle):
    scene = bpy.context.scene
    pos=reframe(job,cam,scene.render.resolution_x)
    if job['view']==10:
        for group,offset in zip(vehicle.children,SEPARATION,strict=True):
            for part in group.objects:
                part.location += Vector(offset)
    if pos.z<=.005 or job['view']==10:
        # The stock set is opaque. It must not hide the underside or cut
        # through an assembly which has been pulled out below ground.
        scene.objects['Stage • textured concrete'].hide_render = True
        from photography import fixture
        fixture('Below • silk',(-.67,-1.52,-3.2),(0,0,.2),(5.7,1.81),695)
        fixture('Below • strip',(.15,2.04,-1.93),(0,0,.2),(5.4,.29),240,(.77,.87,1.))
    arch=inspection_arch(job['lamp']) if 'lamp' in job else []
    bpy.context.view_layer.update()
    return arch
