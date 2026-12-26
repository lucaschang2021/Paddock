"""Direct instrument readback of existing .blend masters, no scene editing.
Python/Blender bridges exchange a single transient typed array, removed
after every master. No texture or photograph is used for the assessment.
"""
from pathlib import Path
from hashlib import sha256
import json
import sys
import numpy as np


def extract(file,product):
    import bpy
    bpy.ops.wm.open_mainfile(filepath=str(file),load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    root=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    bpy.context.view_layer.update()
    xyz,norm,tri,paint,hide=[],[],[],[],[]
    first=0
    for ob in root.all_objects:
        if ob.type!='MESH' or ob.hide_render:continue
        # Read world-space loop normals, including custom smoothing.
        mesh=ob.data
        mesh.calc_loop_triangles()
        nv=len(mesh.vertices);nl=len(mesh.loops);nf=len(mesh.loop_triangles)
        if not nf:continue
        co=np.empty(nv*3,'f');mesh.vertices.foreach_get('co',co)
        idx=np.empty(nl,'i');mesh.loops.foreach_get('vertex_index',idx)
        corners=np.empty(nl*3,'f');mesh.corner_normals.foreach_get('vector',corners)
        faces=np.empty(3*nf,'i');mesh.loop_triangles.foreach_get('loops',faces)
        mat=np.asarray(ob.matrix_world,'f')
        pos=(co.reshape(-1,3)[idx]@mat[:3,:3].T+mat[:3,3])[:,[0,2,1]]
        pos*=np.array([1000.,1000.,-1000.],'f')
        normal=(corners.reshape(-1,3)@np.linalg.inv(mat[:3,:3]))[:,[0,2,1]]
        normal[:,2]*=-1.
        normal/=np.maximum(1.e-8,np.linalg.norm(normal,axis=1,keepdims=True))
        xyz.append(pos);norm.append(normal)
        tri.append(faces.reshape(-1,3)+first);first+=nl
        material=ob.data.materials[0].name.lower() if ob.data.materials else ''
        finish=1
        if 'livery' in material and not ob.name.lower().startswith(('halo','floor')):finish=0
        if 'rubber' in material:finish=2
        if any(key in material for key in ('machined','wheel lock','mirror')):finish=3
        paint.append(np.full(nf,finish,'B'))
        near=bool(pos[:,2].min()<-550 and pos[:,0].max()<-1200 and pos[:,0].min()>-2040)
        hide.append(np.full(nf,near and ('rubber' in material or 'wheel' in ob.name.lower()),'B'))
    with product.open('wb') as fp:
        for rows in [xyz,norm,tri,paint,hide]:
            np.save(fp,np.concatenate(rows),allow_pickle=False)


def readback(blender,track,audit,temp,codes):
    from white_audit import PLATES,OVERVIEWS,draw,deliver,EmbreeScene,TriangleMesh
    import subprocess
    dest=audit/'original'
    dest.mkdir(exist_ok=True)
    buffer=temp/'inspect-blend.bin'
    for code in codes:
        file=track/'Studio'/(code+'-hero.blend')
        report=dest/(code+'.json')
        check=sha256(file.read_bytes()).hexdigest()
        if report.exists() and json.loads(report.read_bytes())['sha256']==check:continue
        try:
            subprocess.run([str(blender),'-b','--factory-startup','--disable-autoexec',
                            '--python-exit-code','1','-t','3','--python',__file__,'--',
                            str(file),str(buffer)],check=True)
            with buffer.open('rb') as fp:
                v,n,f,paint,hide=(np.load(fp,allow_pickle=False) for _ in range(5))
        finally:
            buffer.unlink(missing_ok=True)
        scene=EmbreeScene();holder=TriangleMesh(scene,v,f)
        for view in PLATES:
            s,t,col=scene,f,paint
            if view=='link':
                ids=hide==0
                s,t,col=EmbreeScene(),f[ids],paint[ids]
                cut=TriangleMesh(s,v,t)
            w=1736 if view in ('side','top') else 1400
            full=view not in OVERVIEWS or view=='fore45'
            deliver(dest,code,view,draw((s,holder,v,n,t,col),view,w,8,full),None)
            print(code,view,flush=True)
        data=dict(code=code,sha256=check,triangles=len(f),minMM=v.min(0).tolist(),maxMM=v.max(0).tolist(),
                  views=list(PLATES),source=file.name)
        assert sha256(file.read_bytes()).hexdigest()==check
        report.write_text(json.dumps(data,indent=2)+'\n')


if __name__=='__main__':
    if '--' in sys.argv:
        extract(*map(Path,sys.argv[sys.argv.index('--')+1:]))
    else:
        readback(*map(Path,sys.argv[1:5]),sys.argv[5:])
