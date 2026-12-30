"""One small, independent CAD housing across the showroom and clay views."""
from pathlib import Path
import bpy
import numpy as np
from forebody_front_field import digest,coordinates
from forebody_enamel import srgb
import forebody_cowl_bind as cowl

SCRIPT=Path(__file__).with_name('forebody_under_packet.py')
STAMP='Under-rail issue'
MARK='Under-rail cover'


def name(code,i):return '%s / arch saddle / %04d'%(code,i)


def verify(root,code,plan):
    assert plan['code']==code and plan['script']==digest(SCRIPT)
    assert plan['source']==digest(root/(code+'-Under.step'))
    assert plan['checks']==digest(root/'Checks'/(code+'-Under.json'))
    q,=plan['jobs']
    assert q['group']==6 and q['part']=='Halo underside housing'and q['error']<.002


def create(root,code):
    result=cowl.receive(root,code,SCRIPT,STAMP,'Under',name,1)
    verify(root,code,result[0])
    return result


def library(root,deck):
    verify(root,deck['code'],deck['tip']['under'])
    return cowl.shared_meshes(root,deck,'under',STAMP,name,1)


def graphite():
    key='Arch / graphite lower housing'
    if key in bpy.data.materials:return bpy.data.materials[key]
    finish=bpy.data.materials.new(key)
    finish.use_nodes=True
    finish.diffuse_color=srgb('1b1b1e')
    p,=[n for n in finish.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
    p.inputs['Base Color'].default_value=finish.diffuse_color
    p.inputs['Metallic'].default_value=.166
    p.inputs['Roughness'].default_value=.347
    p.inputs['Coat Weight'].default_value=.15
    p.inputs['Coat Roughness'].default_value=.26
    return finish


def mount(sc,plan,meshes,blank=False):
    assert STAMP not in sc
    job,=plan['jobs']
    anchor=next(o for o in sc.objects if cowl.MARK in o)
    material=anchor.active_material if blank else graphite()
    ob=bpy.data.objects.new(job['title'],meshes[job['id']])
    sc.collection.objects.link(ob)
    ob.parent=anchor.parent
    ob.matrix_parent_inverse=anchor.matrix_parent_inverse
    ob.matrix_basis=anchor.matrix_basis
    ob.material_slots[0].link='OBJECT'
    ob.material_slots[0].material=material
    ob['Part']=job['part']
    ob['Group']=job['group']
    ob[MARK]=job['id']
    ob['Net digest']=job['net']
    sc[STAMP]=plan['source']
    bpy.context.view_layer.update()
    return inspect(sc,plan,blank)


def inspect(sc,plan,blank=False):
    assert sc[STAMP]==plan['source']
    rec,=plan['jobs']
    ob,=[o for o in sc.objects if MARK in o]
    anchor=next(o for o in sc.objects if cowl.MARK in o)
    assert ob[MARK]==rec['id']and ob['Net digest']==rec['net']
    assert ob.data.has_custom_normals and ob.data[STAMP]==plan['source']
    assert ob.active_material and not ob.hide_render and ob.visible_get()
    assert len(ob.data.polygons)==rec['triangles']
    assert ob.parent==anchor.parent and ob.matrix_world==anchor.matrix_world
    assert ob.active_material==(anchor.active_material if blank else graphite())
    xyz=coordinates(ob.data)*1000.
    assert np.max(np.abs(np.array([xyz.min(0),xyz.max(0)])-rec['extent']))<.002
    return {str(rec['id']):rec['triangles']}
