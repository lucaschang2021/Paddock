"""Inspect actual evaluated UV areas and material slots of the fairings."""
from pathlib import Path
import sys,os,bpy,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_surface import s,read,show,replace,index,work,root,exposure,register,proxy,args
from forebody_front_field import coordinates,indices

def stats(o,m,label):
    mats=[(q.link,q.material.name if q.material else '-') for q in o.material_slots]
    print('Panel',label,o.name,'slots',mats,'mesh',[k.name if k else '-'for k in m.materials],flush=True)
    starts=np.empty(len(m.polygons),'i')
    m.polygons.foreach_get('loop_start',starts)
    ix=starts[:,None]+np.arange(3)
    f=indices(m)[ix]
    loc=coordinates(m)[f].mean(1)
    uv=np.empty((len(m.loops),2),np.float32)
    m.attributes['Paint'].data.foreach_get('vector',uv.ravel())
    u=uv[ix]
    a,b,c=u.transpose(1,0,2)
    v=b-a;w=c-a
    area=abs(v[:,0]*w[:,1]-v[:,1]*w[:,0])
    ids=np.empty(len(f),'i')
    m.polygons.foreach_get('material_index',ids)
    print('Mapping',m.uv_layers.active_index,[l.active_render for l in m.uv_layers],np.round(loc.min(0),3).tolist(),
             np.round(loc.max(0),3).tolist(),flush=True)
    for i in np.unique(ids):
        q=ids==i
        bounds=np.stack([u[q].min((0,1)),u[q].max((0,1))])
        print('Slot',i,q.sum(),int((area[q]>1.e-13).sum()),round(float(area[q].sum()),6),np.round(bounds,3).tolist(),flush=True)
    print('Other',m.attributes.keys(),flush=True)

for code in args[3:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    old=exposure(code,index.lens_file(root,code),1)
    show(old)
    sc=proxy(old,code)
    show(sc)
    rec=read(register(code))
    if args[2]=='fitted':
        pool=s.create(root,rec)
        lookup=s.match(sc,rec,pool,replace,True)
        s.evaluate(sc)
    else:
        lookup={o:None for o,key,frames,cut,kind in s.locate(sc,rec)if key=='3-paint'}
    graph=bpy.context.evaluated_depsgraph_get()
    for ob,q in lookup.items():
        if q and q[s.KEY]!='3-paint':continue
        stats(ob,ob.data,'parent')
        if q:
            f=q.evaluated_get(graph)
            stats(f,f.data,'assembled')
