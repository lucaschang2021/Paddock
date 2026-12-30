"""Original-pixel front cameras and a uniform-scale profile camera.

The photograph is a camera background. It is never composited or used as
a texture. The centre of projection is fitted from non-nose landmarks.
"""
import os
import sys
import math
from pathlib import Path
from hashlib import sha256
import json

REGIONS={1:(30,421,724,966),2:(136,152,1112,666),
         5:(260,644,786,1024),6:(34,484,1016,986)}
FRONT={'R26':(1,),'MAC-26':(2,),'A526':(6,5)}
WORDS={'1':'正面 · 展厅','2':'正面 · 低机位','5':'正面 · 俯角','6':'正面 · 低机位',
       'Side':'侧面 · 等比例','Shoulder':'鼻肩 · 四分之三','Clay':'白模 · 支座'}


def guide(root,folder,i):
    from PIL import Image
    from io import BytesIO
    r=json.loads((root/'Checks/NoseStudies.json').read_bytes())['refs'][str(i)]
    f=folder/r['name']
    assert f.parent==folder and sha256(f.read_bytes()).hexdigest()==r['sha256']
    raw=Image.open(f).convert('RGB')
    if i==2:raw=raw.transpose(Image.Transpose.ROTATE_90)
    assert list(raw.size)==r['size']
    x=BytesIO()
    raw.crop(REGIONS[i]).save(x,'PNG')
    sys.stdout.buffer.write(x.getvalue())


def lens(sc,root,work,c,k,folder):
    import base64,subprocess,bpy
    import numpy as np
    from mathutils import Vector,Matrix
    from forebody_surface import read
    import forebody_matched as registered
    for prop in ('Guide','Image coordinates','Photo crop','说明'):
        if prop in sc:del sc[prop]
    image=k.isdigit()
    name=c+' / '+WORDS[k]
    eye=bpy.data.cameras.new(name)
    cam=bpy.data.objects.new(name,eye)
    sc.collection.objects.link(cam)
    w,h=1536,820
    eye.sensor_fit='HORIZONTAL'
    eye.sensor_width=36.
    eye.clip_start=.025
    eye.clip_end=95.
    eye.dof.use_dof=False
    eye.show_passepartout=True
    eye.passepartout_alpha=1.
    if image:
        i=int(k)
        study=read(root/'Checks/NoseStudies.json')
        data=study['cars'][c]['front'][k]
        x,y,r,b=REGIONS[i]
        w,h=r-x,b-y
        m,d,angle,cy=data['camera']
        cx=float(np.interp(cy,*np.asarray(data['axis']).T))
        angle=math.radians(angle)
        target=Vector((-1.645,0.,.350))
        cam.location=target+Vector((-math.cos(angle),0.,math.sin(angle)))*d*.001
        eye.type='PERSP'
        eye.lens=36*m*d/w
        eye.shift_x=((x+r)*.5-cx)/w
        eye.shift_y=(cy-(y+b)*.5)/w
        f=Path(__file__).resolve()
        raw=subprocess.check_output([os.environ['ATELIER_FIT_PY'],'-B',str(f),str(root),str(folder),str(i)])
        packet=dict(size=[w,h],png=sha256(raw).hexdigest(),photo=study['refs'][k]['name'],
                    bytes=base64.b64encode(raw).decode('ascii'))
        bg=eye.background_images.new()
        eye.show_background_images=True
        bg.source='IMAGE'
        bg.image=registered.make_image(packet,c+'-Nose-'+k)
        bg.image['Use']='Local registration only. Do not distribute.'
        bg.display_depth='FRONT'
        bg.alpha=.30
        bg.frame_method='FIT'
        bg.show_background_image=False
        sc['Guide']=packet['png']
        sc['Image coordinates']=[m,d,math.degrees(angle),cy,cx]
        sc['Photo crop']=list(REGIONS[i])
        sc['说明']='相机背景图可切换实拍叠图。导出只包含模型。配准基于轮胎、前翼、Halo 和相机。'
    else:
        if k=='Side':
            target=Vector((-2.414,0.,.334))
            cam.location=target+Vector((0.,-6.,0.))
            eye.type='ORTHO'
            eye.ortho_scale=1.592
            w,h=1664,872
        elif k=='Shoulder':
            target=Vector((-2.402,0.,.261))
            cam.location=target+Vector((-2.15,-1.45,1.28))
            eye.type='PERSP'
            eye.lens=53.
            w,h=1600,1000
        else:
            assert k=='Clay'
            target=Vector((-1.022,0.,.197))
            cam.location=target+Vector((-1.44,-1.26,.660))
            eye.type='PERSP'
            eye.lens=60.
            w,h=1600,1000
    cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
    sc.timeline_markers.clear()
    sc.camera=cam
    r=sc.render
    r.engine='CYCLES'
    r.resolution_x,r.resolution_y,r.resolution_percentage=w,h,max(100,round(1536/w*100))
    r.pixel_aspect_x=r.pixel_aspect_y=1.
    r.image_settings.file_format='PNG'
    r.filepath=bpy.path.relpath(str(work/'profile/Nose.png'),start=str(root))
    r.use_motion_blur=r.use_compositing=r.use_sequencer=r.use_border=False
    r.use_simplify=False
    r.film_transparent=False
    sc.cycles.max_bounces=7
    sc.cycles.seed=83
    sc.cycles.samples=112
    sc.cycles.use_denoising=sc.cycles.use_adaptive_sampling=True
    sc.cycles.adaptive_threshold=.028
    return cam


def check(sc):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    import numpy as np
    cam=sc.camera
    eye=cam.data
    assert not cam.library and not sc.timeline_markers and not sc.render.use_compositing
    assert not cam.parent and not cam.constraints and not cam.animation_data
    assert ('Guide' in sc)==sc['Pair'].isdigit()
    if 'Guide' in sc:
        m,d,a,cy,cx=sc['Image coordinates']
        a=math.radians(a)
        x,y,r,b=sc['Photo crop']
        assert len(eye.background_images)==1
        img=eye.background_images[0].image
        assert img.packed_file and sha256(img.packed_file.data).hexdigest()==sc['Guide']
        assert list(img.size)==[r-x,b-y]
        errors=[]
        for xyz in ((-2900.,220.,0.),(-1780.,606.,130.),(-1645.,670.,-815.),
                    (-2540.,375.,110.),(280.,1060.,130.),(-600.,855.,299.)):
            X,Y,Z=xyz
            u,v=X+1645.,Y-350.
            k=m/(1.+(u*math.cos(a)-v*math.sin(a))/d)
            wanted=np.array([cx+k*Z,cy-k*(u*math.sin(a)+v*math.cos(a))])
            q=world_to_camera_view(sc,cam,Vector((X,-Z,Y))*.001)
            errors.append(np.linalg.norm(wanted-[x+(r-x)*q.x,b-(b-y)*q.y]))
        assert max(errors)<.05,(sc.name,errors)
    return dict(camera=np.array(cam.matrix_world).round(6).tolist(),sensor=float(eye.sensor_width),
                lens=float(eye.lens),projection=eye.type,span=float(eye.ortho_scale),
                offset=[float(eye.shift_x),float(eye.shift_y)],sky=sc.world.name,
                size=[sc.render.resolution_x,sc.render.resolution_y,sc.render.resolution_percentage],
                ev=round(sc.view_settings.exposure,4),seed=sc.cycles.seed,guide=sc.get('Guide'))


if __name__=='__main__':
    guide(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
