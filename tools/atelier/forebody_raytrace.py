"""Find the visible material for tiny returns in the assembled camera."""
from pathlib import Path
from collections import Counter
import bpy,sys,numpy as np
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_surface import args,root,show,index,exposure
for code in args[2:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=exposure(code,index.lens_file(root,code),1)
    show(sc)
    g=bpy.context.evaluated_depsgraph_get()
    cam=sc.camera
    look=cam.matrix_world.to_3x3()@Vector((0.,0.,-1.))
    print('Camera',code,cam.data.type,tuple(round(v,3)for v in look),flush=True)
    from bpy_extras.object_utils import world_to_camera_view
    hits=Counter()
    picture=bpy.data.images.load(str(Path(__import__('os').environ['ATELIER_WORK_ROOT'])/'latest'/'profile'/(code+'-study1.png')))
    w,h=picture.size
    frame=np.empty(w*h*4,np.float32);picture.pixels.foreach_get(frame)
    frame=frame.reshape(h,w,4)[:,:,:3]
    store={}
    printed=set()
    for X in np.arange(-2.361,-2.06,.004):
        for H in np.arange(.263,.31,.003):
            xyz=Vector((X,.881,H))
            ray=look if cam.data.type=='ORTHO' else (xyz-cam.matrix_world.translation).normalized()
            ok,pos,normal,face,obj,m=sc.ray_cast(g,xyz-3.*ray,ray,distance=4.)
            if not ok or pos.y<.45:continue
            ev=obj.evaluated_get(g)
            if not 0<=face<len(ev.data.polygons):continue
            idx=ev.data.polygons[face].material_index
            mat=ev.material_slots[idx].material
            name=mat.name if mat else 'none'
            key=f'{obj.name} / {name}'
            hits[key]+=1
            rows=store.setdefault(key,[])
            u,v,dep=world_to_camera_view(sc,cam,pos)
            color=frame[int(v*h),int(u*w)]
            if min(color)>.155 and np.ptp(color)<.175:
                rows.append([*pos,*normal,*color])
            if key not in printed:
                printed.add(key)
                p=next((n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
                print('Lens',key,[n.type for n in mat.node_tree.nodes if n.type in ('MIX_SHADER','GLOSSY_BSDF','BSDF_PRINCIPLED','ADD_SHADER','EMISSION')],p.inputs['Base Color'].links[0].from_node.name if p and p.inputs['Base Color'].is_linked else '-',flush=True)
    for k,v in store.items():
        if not v:continue
        a=np.asarray(v)
        print('Surface',k,len(v),np.round(a[::max(1,len(v)//5)]*1000).astype(int)[:5].tolist(),flush=True)
        print('Extent',k,np.rint(np.array([a.min(0),a.max(0)])*1000).astype(int).tolist(),flush=True)
    print('Hits',code,hits.most_common(7),flush=True)
