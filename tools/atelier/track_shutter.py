"""Roll the real groups independently of the steering pivot, in a tracking frame.

Only applies to track photographs. Vertex ownership comes from the labelled
CAD parts before packing. Fixed carriers and turning components in one metal
mesh stay linked to the same library. Indexed, rigid hooks spin only the latter.
No external drivers or per-frame callbacks are needed when reopening the scene.
"""
from collections import defaultdict
from functools import lru_cache
import math

import bpy
from mathutils import Matrix, Vector
import numpy as np


# Inferred from legibility of spokes, lettering and track texture. Neither
# a race speed measurement nor EXIF data. Local straight-line tracking only.
EXPOSURES = {
    'mercedes': (10., 1000), 'ferrari': (49., 1250), 'mclaren': (4., 1600),
    'redbull': (50., 900), 'aston_martin': (47., 1100), 'alpine': (41., 1000),
    'williams': (51., 800), 'rb': (49., 1100), 'haas': (43., 800),
    'audi': (55., 1880), 'cadillac': (50., 630)
}
FIXED = ('Brake shroud','Spindle bearing drum','Brake caliper','Caliper ',
         'Bleed ','Piston retaining ring','Drum vane','Front drum')
POOL = {'Twill carbon':0,'Anodised alloy':6,'Machined alloy':7,'Inner lining':8,'Caliper':25}
REVISION = 'upright/1'


def coords(mesh):
    p = np.empty(3*len(mesh.vertices),dtype='f')
    mesh.vertices.foreach_get('co',p)
    return p.reshape(-1,3).astype(float)


@lru_cache(maxsize=1)
def ownership(car_id, *, expose=False):
    from grid import GRID
    from running_gear import corners
    from track_wheels import wheel_inserts,mount
    from geometry import Assembly
    from sculpt import part_mesh
    from edition import TRACK
    if not TRACK:raise ValueError('Use ATELIER_SERIES=track with the circuit models')
    car = next(c for c in GRID if c.id==car_id)
    assembly = Assembly()
    corners(assembly,circuit=True)
    wheel_inserts(assembly,car)
    xyz = defaultdict(list)
    locks = defaultdict(list)
    for part in mount(assembly.pieces):
        mat = part.material
        if part.name=='Slick':
            # The atlas repeats the first vertex at the UV seam.
            mat='tread'
        elif mat not in POOL.values():
            if part.name.startswith(FIXED):raise ValueError('Unclassified upright '+part.name)
            continue
        key = part.group, mat
        vertices = part_mesh(part)[0][:,[0,2,1]].copy()
        vertices[:,1] *= -1
        if key[0] < 10:vertices[:,0] += car.front+1645
        if mat=='tread':
            strips=vertices.reshape(57,112,3)
            vertices=np.concatenate([strips,strips[:,:1]],axis=1).reshape(-1,3)
        xyz[key].append(vertices.astype('f')/1000)
        keep=part.name.startswith(FIXED)
        if expose:
            keep |= part.name.startswith(('Rotor ','Brake rotor bell','Hub','Spindle ferrule',
                    'Wheel spindle','Axle nut socket','Wheel drive pin','Axle end dome'))
        locks[key].append(np.full(len(vertices),keep,bool))
    return {k:(np.vstack(v),np.concatenate(locks[k])) for k,v in xyz.items()}


def fixed_mask(table,index,piece):
    mat = piece.material_slots[0].material.name.replace('Sakhir • ','').split('.')[0]
    if mat not in POOL:return None
    points,fixed = table[index,POOL[mat]]
    actual = coords(piece.data)
    if actual.shape!=points.shape or np.max(np.abs(actual-points))>1e-6:
        raise ValueError('Changed draw order or tyre datum in '+piece.name)
    faces = np.empty(len(piece.data.loops),dtype='i')
    piece.data.loops.foreach_get('vertex_index',faces)
    if not np.all(fixed[faces].reshape(-1,3)==fixed[faces[::3],None]):
        raise ValueError('Triangle bridges spindle and upright at '+piece.name)
    return fixed


def empty(group,name):
    ob=bpy.data.objects.new(name,None)
    ob.empty_display_size=.074
    group.objects.link(ob)
    return ob


def carcass(ob,rate):
    # A rotating frame linearly interpolates even the stationary footprint
    # below the track between keys. Instead advect the tread in its fixed
    # axle frame. Limit height at the contact patch. Every phase shares
    # at least one vertex of a flat patch with the next phase.
    verts=ob.data.vertices
    samples=112
    if len(verts)!=57*(samples+1):
        raise ValueError('Unexpected slick topology')
    points=np.empty(3*len(verts),dtype='f')
    verts.foreach_get('co',points)
    rows=points.reshape(57,samples+1,3).astype(float)
    if not np.allclose(rows[:,0],rows[:,-1],atol=.00001):
        raise ValueError('Open tread seam')
    count=2*max(1,math.ceil(rate*samples/math.tau))
    for j in range(count+1):
        theta=(2*j/count-1)*rate
        shift=theta*samples/math.tau
        idx=int(math.floor(shift))
        f=shift-idx
        a,b,c,d=[np.roll(rows[:,:samples],-i,axis=1) for i in range(idx-1,idx+3)]
        ring=b+.5*f*(c-a+f*(2*a-5*b+4*c-d+f*(3*(b-c)+d-a)))
        data=ring
        data[...,2]=np.maximum(data[...,2],0.)
        if data[...,2].min()>1e-8:raise ValueError('Unseated rolling tyre')
        shape=ob.shape_key_add(name=f'Rolling • {j-count//2:+03d}',from_mix=False)
        if j==0:ob.data.shape_keys.use_relative=False
        shape.interpolation='KEY_LINEAR'
        shape.data.foreach_set('co',np.concatenate((data,data[:,0:1]),axis=1).astype('f').ravel())
    keys=ob.data.shape_keys
    for frame in (1,2,3):
        keys.eval_time=(frame-1)*count*5.
        keys.keyframe_insert(data_path='eval_time',frame=frame)
    ob.cycles.use_deform_motion=True
    ob.cycles.motion_steps=4


def pan(scene,car,set_,speed,reciprocal):
    fps=200
    scene.frame_start=1
    scene.frame_end=3
    scene.render.fps=fps
    scene.render.fps_base=1.
    scene.render.use_motion_blur=True
    scene.render.motion_blur_position='CENTER'
    scene.render.motion_blur_shutter=fps/reciprocal
    scene['Tracking speed m/s']=speed
    scene['Exposure seconds']=1./reciprocal
    scene['Corner rig']=REVISION
    scene.frame_set(2)
    bpy.context.preferences.edit.keyframe_new_interpolation_type='LINEAR'
    body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
    table=ownership(car.id)
    for i in range(4):
        group=body.children[8+i]
        parts=[p for p in group.objects if p.type=='MESH']
        steering=next((p for p in group.objects if p.name.startswith('Steering •')),None)
        side=1 if i%2==0 else -1
        front=i<2
        hub=Vector((car.front*.001 if front else 1.745,side*(.784 if front else .744),
                    .353 if front else .355))
        angle=math.radians(2.85 if front else 1.35)*side
        # Use the longitudinal velocity resolved in the turned wheel plane.
        rate=speed*math.cos(steering.rotation_euler.z if steering else 0.)/(fps*hub.z)
        base=empty(group,'Upright • '+group.name)
        if steering:
            base.parent=steering
            base.location=hub-steering.location
        else:
            base.location=hub
        base.rotation_euler.x=angle
        roll=empty(group,'Spindle • '+group.name)
        roll.parent=base
        roll['Angular speed rad/s']=-fps*rate
        roll['Radius m']=hub.z
        bpy.context.view_layer.update()
        inverse=roll.matrix_world.inverted()
        for piece in parts:
            mat=piece.material_slots[0].material.name.replace('Sakhir • ','').split('.')[0]
            mask=fixed_mask(table,8+i,piece)
            if mask is not None and mask.all():
                piece['Bearing']='upright'
                continue
            if mask is not None and np.any(mask):
                # A single rigid Hook selects the turning islands in an
                # otherwise fixed mesh. The vertex indices survive linking.
                hook=piece.modifiers.new('Rotating hardware','HOOK')
                hook.object=roll
                hook.falloff_type='NONE'
                hook.matrix_inverse=inverse@piece.matrix_world
                hook.vertex_indices_set(np.flatnonzero(~mask).tolist())
                piece['Bearing']='shared'
                piece.cycles.use_deform_motion=True
            elif mat=='Slick':
                carcass(piece,rate)
                piece['Bearing']='tread'
            else:
                piece['Bearing']='rotor'
                pose=piece.matrix_world.copy()
                piece.parent=roll
                piece.matrix_parent_inverse=inverse
                piece.matrix_basis=pose
            piece.cycles.motion_steps=4
        for frame in (1,2,3):
            roll.rotation_euler.y=-rate*(frame-2)
            roll.keyframe_insert(data_path='rotation_euler',index=1,frame=frame)
    pieces=list(set_.objects)
    ground=empty(set_,'Panning • stationary road')
    for piece in pieces:
        if piece.type!='MESH' or piece.name.startswith(('Spray •','Pit exit •','Wet •')):continue
        if piece.parent is None:piece.parent=ground
        piece.cycles.motion_steps=2
    for frame in (1,2,3):
        ground.location.x=speed*(frame-2)/fps
        ground.keyframe_insert(data_path='location',index=0,frame=frame)
    # Force linear spacing in each action channel, including absolute
    # shape keys. User preferences alone can leave a cubic ease at t=0.
    for obj in [ground]+[o for c in list(body.children)[8:12] for o in c.objects
                         if o.name.startswith('Spindle •') or o.get('Bearing')=='tread']:
        target=obj.data.shape_keys if obj.get('Bearing')=='tread' else obj
        for layer in target.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for p in curve.keyframe_points:p.interpolation='LINEAR'
                        curve.update()
    scene.frame_set(2)
    bpy.context.view_layer.update()


def track(scene,car):
    road=next(c for c in scene.collection.children if c.name=='Road • '+car.id)
    pan(scene,car,road,*EXPOSURES[car.id])


def world(points,matrix):
    q=np.asarray(matrix)
    return points @ q[:3,:3].T + q[:3,3]


def check(scene,car):
    """Exercise both sides of the shutter and check evaluated, linked meshes."""
    if not (scene.get('Corner rig')==REVISION and scene.render.use_motion_blur
            and scene.render.motion_blur_position=='CENTER' and scene.frame_current==2):
        raise ValueError('Wrong acquisition mode')
    fps=scene.render.fps/scene.render.fps_base
    speed=scene['Tracking speed m/s']
    duration=scene['Exposure seconds']
    if abs(scene.render.motion_blur_shutter-fps*duration)>1e-6:raise ValueError('Shutter')
    body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
    ground=next(o for o in scene.objects if o.name.startswith('Panning • stationary road'))
    held=spun=0
    tests=[]
    table=ownership(car.id)
    for index in range(8,12):
        collection=body.children[index]
        roll=next(o for o in collection.objects if o.name.startswith('Spindle •'))
        steer=roll.parent.parent
        if (steer is not None)!=(scene['Atelier view']=='angle' and index<10):
            raise ValueError('Steering attachment')
        pivot=roll.matrix_world.copy()
        rate=roll['Angular speed rad/s']
        speed_along=speed*math.cos(steer.rotation_euler.z if steer else 0.)
        if abs(rate*roll['Radius m']+speed_along)>.0001:raise ValueError('Speed')
        rest=Matrix.Identity(4) if not steer else steer.matrix_world @ Matrix.Translation(-steer.location)
        for piece in collection.objects:
            if piece.type!='MESH':continue
            fixed=fixed_mask(table,index,piece)
            if fixed is None:fixed=np.zeros(len(piece.data.vertices),bool)
            held+=int(fixed.sum())
            spun+=int((~fixed).sum())
            mat=piece.material_slots[0].material.name.replace('Sakhir • ','').split('.')[0]
            if piece['Bearing']=='tread':
                source=world(table[index,'tread'][0],rest)
            elif mat in POOL:
                source=world(table[index,POOL[mat]][0],rest)
            else:source=world(coords(piece.data),piece.matrix_world)
            tests.append((piece,pivot,rate,source,fixed))
    fixed_err=rotor_err=ground_err=patch_err=0.
    lowest=10.
    tread=hooks=0
    for piece,_,_,_,fixed in tests:
        if piece['Bearing']=='tread':tread+=1
        if fixed.any() and not fixed.all():hooks+=1
    if hooks!=12 or tread!=4:raise ValueError((hooks,tread))
    for portion in (-.5,-.25,0.,.25,.5):
        t=duration*portion
        tick=2.+fps*t
        scene.frame_set(math.floor(tick),subframe=tick-math.floor(tick))
        graph=bpy.context.evaluated_depsgraph_get()
        ground_err=max(ground_err,abs(ground.matrix_world.translation.x-speed*t))
        for piece,pivot,rate,unspun,fixed in tests:
            result=piece.evaluated_get(graph)
            live=world(coords(result.data),result.matrix_world)
            if piece['Bearing']=='tread':
                patch_err=max(patch_err,abs(float(live[:,2].min())))
                lowest=min(lowest,float(live[:,2].min()))
                if portion!=0:continue
            if fixed.any():
                fixed_err=max(fixed_err,float(np.max(np.abs(live[fixed]-unspun[fixed]))))
            if (~fixed).any():
                m=pivot @ Matrix.Rotation(rate*t,4,'Y') @ pivot.inverted()
                target=world(unspun[~fixed],m)
                rotor_err=max(rotor_err,float(np.max(np.abs(live[~fixed]-target))))
    scene.frame_set(2)
    row=dict(revision=REVISION,speedMPS=speed,seconds=duration,steps=5,
             turning=spun,fixed=held,mixed=hooks,tyres=tread,stationaryMM=round(fixed_err*1000,6),
             rotationMM=round(rotor_err*1000,6),roadMM=round(ground_err*1000,6),
             patchMM=round(patch_err*1000,6),belowMM=round(max(0.,-lowest)*1000,6))
    if held!=28204 or max(fixed_err,rotor_err,ground_err)>.000005 or patch_err>.000001:
        raise ValueError(row)
    return row


def verified(scene,car,receipt):
    values=check(scene,car)
    for key,value in values.items():
        if key.endswith('MM'):
            if abs(receipt[key]-value)>.001:raise ValueError((key,receipt,value))
        elif receipt[key]!=value:raise ValueError((key,receipt,value))
    if scene['Atelier view']=='angle':
        speed,reciprocal=EXPOSURES[car.id]
        if values['speedMPS']!=speed or abs(values['seconds']*reciprocal-1.)>1e-6:
            raise ValueError('Unexpected track shutter')
