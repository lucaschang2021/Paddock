"""Lightweight pre-tool side check of the sill fairing (never saved)."""
from pathlib import Path
import bpy
import numpy as np
from geometry import sample
from forebody_cheek import saddle,ROWS,SHELL
import forebody_bridge as bridge


def preview(sc,code):
    if code not in ROWS:return
    if code=='MCL40':
        # Only for testing patch height. The final surface uses the
        # re-cut STEP pair, with its own trimmed B-spline normal and UVs.
        carriers=[o for o in bpy.data.objects if not o.library and 'CAD face source' in o
                  and o.get('Part')==SHELL]
        assert len(carriers)==2
        for obj in carriers:
            m=obj.data.copy();obj.data=m
            co=np.empty(3*len(m.vertices),'f')
            m.vertices.foreach_get('co',co)
            v=co.reshape(-1,3)*1000.+np.array(obj['Centre (mm)'])
            x,_,z=v.T
            distance=np.interp(x,[-302,-284,-255,-137,-28,103,214,321,415],[0,4,11,31,25,20,19,5,0])
            wave=np.clip((z-595.)/150.,0.,1.)
            co[2::3]-=distance*.001*wave*wave*(3.-2.*wave)
            m.vertices.foreach_set('co',co)
            m.update()
    for sign in (-1,1):
        q,normal,closed=sample(saddle(code,sign))
        assert closed
        a,b=q.shape[:2]
        xyz=(q.reshape(-1,3)[:,[0,2,1]]*[1.,-1.,1.])*.001
        cells=np.arange(a*b).reshape(a,b)
        link=np.roll(cells,-1,axis=1)
        faces=np.stack([cells[:-1],link[:-1],link[1:],cells[1:]],-1).reshape(-1,4)
        v=xyz[faces[0]]
        if np.dot(np.cross(v[1]-v[0],v[2]-v[0]),v[0]-xyz[:b].mean(0))<0:
            faces=faces[:,::-1]
        m=bpy.data.meshes.new('Sill study')
        m.from_pydata(xyz.tolist(),[],faces.tolist())
        m.materials.append(bridge.arch(sc))
        attr=m.attributes.new('Heel','FLOAT','POINT')
        attr.data.foreach_set('value',np.ones(len(xyz),dtype='f'))
        m.polygons.foreach_set('use_smooth',np.ones(len(faces),bool))
        m.update()
        obj=bpy.data.objects.new(m.name,m)
        sc.collection.objects.link(obj)
    bpy.context.view_layer.update()
