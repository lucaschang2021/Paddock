"""Compare the Blender lens to the viewer projection equation in pixel space."""
import argparse
import json
import math
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from framing import transfer
from closeups import closeup, paint_camera, PAINT_LENS
from grid import GRID
from photography import camera
from scene_check import inspect


def verify_capture(path):
    data = json.loads((path/'camera.json').read_text(encoding='utf-8'))
    report = inspect(next(path.glob('*-custom.blend')))
    scene = bpy.context.scene
    assert report['cyclesSamples']=={1280:24,2560:80,3840:128}[data['edge']]
    assert max(scene.render.resolution_x,scene.render.resolution_y)==data['edge']
    assert ('Livery.circuit' if data['mode'] else 'Livery.season') in bpy.data.materials
    error = check(scene,data)
    assert path.parent.name=='Renders' and path.name==path.resolve().name
    stem=report['file'].removesuffix('-custom.blend')
    with (path/(stem+'-custom.png')).open('rb') as png:
        header=png.read(24)
    w,h=scene.render.resolution_x,scene.render.resolution_y
    assert int.from_bytes(header[16:20],'big')==w and int.from_bytes(header[20:24],'big')==h
    assert (path/(stem+'.glb')).is_file()
    print('PASS',path.name,'maximum error',round(error,5),'px')
    return dict(folder=path.name,stem=stem,width=w,height=h,projectionErrorPixels=error,
                scene=report,settings=data)


def check(scene,data):
    a,b = data['yaw'],data['pitch']
    cx,cy,cz = data['centre']
    ca,sa = math.cos(a),math.sin(a)
    cb,sb = math.cos(b),math.sin(b)
    d = math.dist(*PAINT_LENS[:2]) if data['view']==12 else 9.5 if data['view']==5 else 9.
    w,h = scene.render.resolution_x,scene.render.resolution_y
    errors = []
    for x in (-2.57,-.38,.7,2.42):
        for y in (.07,.5,1.09):
            for z in (-.94,0,.94):
                # Forward projection of the WebGL/Metal geometry at native
                # viewer aspect. Blender must round each image axis to pixels.
                dx,dy,dz = x-cx,y-cy,z-cz
                right = ca*dx-sa*dz
                up = cb*dy-sb*(sa*dx+ca*dz)
                depth = d-cb*(sa*dx+ca*dz)-sb*dy
                scale = (1 if data['view'] in (1,2,4,7) else d/depth)/data['span']
                px = .5 + right*scale
                py = .5 + up*scale*(w/h)
                point = world_to_camera_view(scene,scene.camera,Vector((x,-z,y)))
                errors.append(max(abs(px-point.x)*w,abs(py-point.y)*h))
    error = max(errors)
    assert error < .05, (data,error)
    return error


def suite():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    floor=bpy.data.objects.new('Stage • textured concrete',None)
    scene.collection.objects.link(floor)
    body=bpy.data.collections.new('Vehicle')
    scene.collection.children.link(body)
    for i in range(12):
        group=bpy.data.collections.new(str(i))
        group.objects.link(bpy.data.objects.new('Part '+str(i),None))
        body.children.link(group)
    poses=[(-.733,.318),(0,0),(0,math.pi/2),(-math.pi/2,1.034),(0,math.pi/2),
           (-math.pi/2,-.00285),(math.pi/2,.136),(0,-math.pi/2),(-1.03,.448),
           (-.27,.116),(-.68,.45)]
    lenses=[dict(view=i,yaw=a,pitch=b,centre=[-1.03,.47,.15],
                 span=1.07 if i in (3,4,9) else 5.96) for i,(a,b) in enumerate(poses)]
    lenses.extend(dict(view=11,**closeup(car.id)) for car in GRID)
    lenses.append(dict(view=12,**paint_camera()))
    rows=[]
    for aspect in (1.6,.52,2.147):
        for lens in lenses:
            for da,db in [(0,0),(-.27,.38)]:
                job=dict(lens,yaw=lens['yaw']+da,pitch=lens['pitch']+db,aspect=aspect)
                if job['view'] in (11,12):
                    job['span']*=max(1.,aspect/1.6)
                scene.render.resolution_x=2560
                for group in body.children:
                    group.objects[0].location=(0.,0.,0.)
                transfer(job,camera('hero'),body)
                if job['view']==12 and da==db==0 and aspect==1.6:
                    # Compare the live transfer with the original six study cameras.
                    cam=scene.camera
                    reference=camera('paint')
                    assert (cam.location-reference.location).length < 1.e-5
                    assert abs(cam.data.lens-reference.data.lens) < .0001
                    assert abs(cam.rotation_euler.to_quaternion().dot(reference.rotation_euler.to_quaternion())) > .999999
                    scene.camera=cam
                if job['view']==10:
                    assert body.children[7].objects[0].location.z<-.37
                    assert body.children[8].objects[0].location.y>.92
                    assert body.children[9].objects[0].location.y<-.92
                rows.append(check(scene,job))
    print('PASS',len(rows),'lenses,',36*len(rows),'projections. Maximum error at rounded output aspect',
          round(max(rows),5),'px')
    return dict(lenses=len(rows),points=36*len(rows),maxErrorPixels=max(rows))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures',type=Path,nargs='*')
    parser.add_argument('--report',type=Path,help='Record only the selected example captures')
    args=parser.parse_args()
    report=suite()
    report['captures']=[verify_capture(file.resolve()) for file in args.captures]
    if args.report:
        assert all(p.resolve().parents[1]==args.report.resolve().parents[1] for p in args.captures)
        args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
