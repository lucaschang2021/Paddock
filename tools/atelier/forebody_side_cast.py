"""One additional exposure of the installed side camera, changing finish only.

Use the authenticated gallery print as the colour half. In an unsaved copy
in memory give the main bodywork one uniform neutral finish. Hold the
camera, lighting, mechanical parts, tyres, decals on the tyres and the
actual geometry still. The fairing and Halo become legible in shadow.
"""
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import sys

import bpy
import numpy as np

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_catalogue import studio, outfit, read, hashfile, checked, ASSETS, python

CHART=HERE/'forebody_side_pair.py'
PARTS={'Nose','Cover','Arch','Shoulder','Foreplane','Aft'}


def state(sc):
    eye=sc.camera
    # track_lens.tune replaces the initial perspective camera for the side plate.
    assert eye.data.type=='ORTHO' and not eye.data.dof.use_dof
    assert abs(eye.data.ortho_scale-5.91)<1.e-6 and eye.data.clip_end==350.
    objects=sorted((o for o in sc.objects if not o.hide_render),key=lambda o:o.name)
    witness=sha256()
    for o in objects:
        witness.update(o.name.encode('utf8'))
        witness.update(np.asarray(o.matrix_world,dtype='<f4').tobytes())
        if o.type=='MESH':
            xyz=np.empty(len(o.data.vertices)*3,'f')
            faces=np.empty(len(o.data.loops),'i')
            o.data.vertices.foreach_get('co',xyz)
            o.data.loops.foreach_get('vertex_index',faces)
            witness.update(xyz.tobytes())
            witness.update(faces.tobytes())
    return dict(frame=sc.frame_current,world=sc.world.name,projection=eye.data.type,
                orthoMetres=eye.data.ortho_scale,clip=[eye.data.clip_start,eye.data.clip_end],
                camera=np.asarray(eye.matrix_world).ravel().tolist(),
                lens=eye.data.lens,sensor=eye.data.sensor_width,shift=[eye.data.shift_x,eye.data.shift_y],
                seed=sc.cycles.seed,samples=sc.cycles.samples,worldGain=sc.view_settings.exposure,
                transform=sc.view_settings.view_transform,look=sc.view_settings.look,
                size=[sc.render.resolution_x,sc.render.resolution_y],geometry=witness.hexdigest(),
                lights=[[o.name,o.data.type,o.data.energy,list(o.data.color)]
                        for o in objects if o.type=='LIGHT'])


def undercoat(sc):
    mat=bpy.data.materials.new('Inspection / White primer')
    mat.use_nodes=True
    bs,=(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    for k,v in [('Base Color',(.531,.542,.550,1)),('Roughness',.471),
                ('Specular IOR Level',.348),('Coat Weight',.041),
                ('Coat Roughness',.392),('Metallic',0.)]:
        bs.inputs[k].default_value=v
    slots=[]
    for ob in sc.objects:
        if ob.type!='MESH' or ob.hide_render:
            continue
        for i,slot in enumerate(ob.material_slots):
            old=slot.material
            kind=old.get('Finish') if old else None
            if kind not in PARTS:
                continue
            assert not ob.library and ob.name not in ('Ground','Stage')
            slots.append([ob.name,i,old.name,kind])
            slot.link='OBJECT'
            slot.material=mat
            assert slot.material==mat
    assert {'Nose','Arch','Cover','Shoulder'}<={s[-1] for s in slots},slots
    bpy.context.view_layer.update()
    return sorted(slots)


def shoot(options,code):
    directory=options.out.parent
    checks=directory/'checks'
    options.display=outfit.installed(options.models,code)['installed']
    glb=hashfile(options.models/(code+'.glb'))
    assert checked(options,code,'side',glb)
    name=code+'-side.jpg'
    pic=ASSETS/'Stills'/name
    entry=read(checks/(code+'-portable.json'))[name]
    src=entry['exposure']
    receipt=checks/(code+'-SideCast.json')
    target=directory/'audit'/(code+'-SideCast.webp')
    inputs=dict(author=hashfile(Path(__file__)),chart=hashfile(CHART),source=src,
                mobile=hashfile(pic),body=options.display)
    assert receipt.exists()==target.exists()
    if receipt.exists():
        previous=read(receipt)
        assert previous['sources']==inputs and previous['sha256']==hashfile(target)
        print('Current',code,flush=True)
        return
    assert src['version']==bpy.app.version_string and src['scene']=='side'
    sc=outfit.frame(options,code,'side')
    for field,key in [('assembly','Body library'),('joints','Replaced joints'),
                      ('triangles','Display triangles'),('nose','Nose selection'),
                      ('gallery','Forebody light'),('display','Display model')]:
        assert sc.get(key)==src[field],(code,key,sc.get(key),src[field])
    rig=state(sc)
    assert rig['size']==src['resolution']==[2400,1500]
    assert rig['lens']==src['lens'] and rig['worldGain']==src['exposure']
    assert rig['samples']==src['samples']==108
    change=undercoat(sc)
    assert state(sc)==rig
    print('Primer',code,len(change),'bindings',rig['geometry'][:16],flush=True)
    if options.no_render:
        return
    report=dict(code=code,sources=inputs,rig=rig,changed=change)
    path=options.out/'SideCast.png'
    note=path.with_suffix('.json')
    assert all(p.resolve()==p and not p.is_symlink() for p in [path,note])
    if path.exists():
        assert read(note)['sha256']==hashfile(path) and read(note)['report']==report
    else:
        sc.render.filepath=str(path)
        bpy.ops.render.render(write_still=True,scene=sc.name)
        assert state(sc)==rig
        note.write_text(json.dumps(dict(report=report,sha256=hashfile(path)),
                                   allow_nan=False),encoding='utf8')
    subprocess.run([str(python),'-B',str(CHART),str(directory),code],
                   cwd=HERE.parents[1],check=True)
    assert read(receipt)['sha256']==hashfile(target) and not path.exists()


if __name__=='__main__':
    options=studio.arguments()
    assert __debug__ and options.views==['side'] and not options.save
    assert options.out.name=='profile' and options.out.parent.name=='latest'
    assert not options.out.is_symlink() and options.models.name=='Forebody'
    for car in options.cars:
        shoot(options,car)
