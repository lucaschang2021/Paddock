"""Return the black casing to the rim of each illuminated ID cap.

Only change material indices on the optical crossbar. Keep the original
UVs, the planar prints, mirror optics, fibre supports and antennae intact.
"""
from pathlib import Path
import numpy as np
from forebody_index import digest
from forebody_optic_survey import CODES,recipe

TITLE='Optics'
TAG='Optical barrel slot'
HERE=Path(__file__).resolve().parent


def authors():
    return {p.name:digest(p) for p in (Path(__file__),HERE/'forebody_optic_pass.py')}


def validate(root,deck):
    record=deck['service']
    plan=record['packet']
    assert deck['code'] in CODES and plan['code']==deck['code']
    assert record['authors']==authors() and plan['authors']==recipe()
    assert plan['ends']==76 and min(plan['sides'])>=800
    assert set(record['groups'])==set('1234')
    for group in record['groups'].values():
        assert group['sides']==plan['sides'] and group['ends']==76
        assert group['width']==plan['widthMM']
        assert group['print']==record['groups']['1']['print']
        assert group['carbon']==record['groups']['1']['carbon']


def locate(scene,rule):
    from forebody_fixture_bind import endpoint
    return endpoint(scene,dict(name=rule['key'],dims=rule['dims'],ids=np.array(rule['ids']),
                               new=np.asarray(rule['xyz'])),True)


def identify(mesh,plan):
    from forebody_front_field import coordinates, indices, hasharr
    tri=indices(mesh).reshape(-1,3)
    pts=coordinates(mesh)
    area=(tri>=plan['start']) & (tri<plan['end'])
    assert np.array_equal(area.any(1),area.all(1))
    bar=area.all(1)
    assert bar.sum()==plan['count']
    z=pts[tri,1]
    span=abs(z).min(1)
    outer=plan['widthMM']
    cap=bar & (span>(outer-.01)*.001)
    black=bar & ~cap & (span>plan['inner']-.0000001)
    assert abs(1000.*float(abs(z[bar]).max())-outer)<.0001
    assert not np.any(black & cap) and int(cap.sum())==plan['ends']
    counts=[int((black & (z.mean(1)*s>0.)).sum()) for s in (1,-1)]
    assert counts==plan['sides'],counts
    return black,dict(print=hasharr(tri[cap]),carbon=hasharr(tri[black]),sides=counts,
                      width=outer,ends=int(cap.sum()),panel=hasharr(pts[plan['start']:plan['end']]))


def state(m):
    from forebody_front_field import coordinates,indices,normal_stamp,hasharr
    assert m.has_custom_normals
    return dict(position=hasharr(coordinates(m)),wiring=hasharr(indices(m)),uv=normal_stamp(m))


def indices(m):
    a=np.empty(len(m.polygons),'i')
    m.polygons.foreach_get('material_index',a)
    return a


COAT = 'Lens housing / graphite'
RECIPE = (.009, .0105, .013, .25, .359, .16)


def casing_material():
    # A thin satin coating. Do not borrow a wing's woven-carbon repeat:
    # only a few centimetres of circumference are visible around the lens.
    import bpy
    code = COAT + ' • TV'
    mat = next((m for m in bpy.data.materials if not m.library and m.name == code), None)
    if not mat:
        mat = bpy.data.materials.new(code)
        assert mat.name == code
        mat.use_nodes = True
        mat.diffuse_color = (*RECIPE[:3], 1.)
        mat.metallic, mat.roughness = RECIPE[3:5]
        mat[COAT] = RECIPE
        tree = mat.node_tree
        bs, = [n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED']
        bs.inputs['Base Color'].default_value = mat.diffuse_color
        bs.inputs['Metallic'].default_value = mat.metallic
        bs.inputs['Roughness'].default_value = mat.roughness
        bs.inputs['Anisotropic'].default_value = RECIPE[-1]
        bs.inputs['Coat Weight'].default_value = .085
        bs.inputs['Coat Roughness'].default_value = .32
        uv = tree.nodes.new('ShaderNodeTexCoord')
        grain = tree.nodes.new('ShaderNodeTexNoise')
        grain.inputs['Scale'].default_value = 4050.
        grain.inputs['Detail'].default_value = 1.
        grade = tree.nodes.new('ShaderNodeMapRange')
        grade.inputs['To Min'].default_value = .327
        grade.inputs['To Max'].default_value = .391
        tree.links.new(uv.outputs['Object'], grain.inputs['Vector'])
        tree.links.new(grain.outputs['Fac'], grade.inputs['Value'])
        tree.links.new(grade.outputs[0], bs.inputs['Roughness'])
        uv.location = (-865, 320)
        grain.location = (-662, 320)
        grade.location = (-432, 320)
    assert not mat.library and tuple(mat[COAT]) == RECIPE
    return mat


def attach(scene,plan,replace,cache):
    import bpy
    old=locate(scene,plan['regions']['5-paint'])
    base=old.data
    assert locate(scene,plan['regions']['5-0']).active_material
    casing=casing_material()
    assert casing and old.active_material and old.active_material!=casing and TAG not in base
    if base not in cache:
        mask,stamp=identify(base,plan)
        m=base.copy()
        slot=len(m.materials)
        a=indices(m)
        assert slot>=1 and a.max()<slot
        m.materials.append(casing)
        a[mask]=slot
        m.polygons.foreach_set('material_index',a)
        m[TAG]=slot
        m.update()
        assert state(base)==state(m) and np.array_equal(a,indices(m))
        cache[base]=m
    m=cache[base]
    obj=old.copy()
    links=[(s.link,s.material) for s in obj.material_slots]
    obj.data=m
    for s,(link,mat) in zip(obj.material_slots,links):
        if link=='OBJECT':
            s.link=link
            s.material=mat
        assert s.material==mat
    barrel=obj.material_slots[m[TAG]]
    barrel.link='OBJECT'
    barrel.material=casing
    assert obj.active_material==old.active_material
    replace(scene.collection,{old:obj},'Camera sleeve')
    bpy.context.view_layer.update()
    assert obj in set(scene.objects) and old not in set(scene.objects)
    assert state(obj.data)==state(base)


def inspect(scene,plan):
    import bpy
    obj=locate(scene,plan['regions']['5-paint'])
    assert locate(scene,plan['regions']['5-0']).active_material
    mat=obj.material_slots[-1].material
    assert not mat.library and tuple(mat[COAT])==RECIPE and mat.use_nodes
    bs,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
    assert bs.inputs['Roughness'].is_linked
    assert np.allclose(bs.inputs['Base Color'].default_value,(*RECIPE[:3],1.))
    m=obj.data
    assert TAG in m and not m.library and obj.visible_get()
    mask,stamp=identify(m,plan)
    slot=m[TAG]
    assert slot==len(obj.material_slots)-1 and obj.material_slots[slot].material==mat
    assert mat!=obj.active_material and np.array_equal(mask,indices(m)==slot)
    ev=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert ev.material_slots[slot].material.original==mat.original
    assert np.count_nonzero(indices(ev.data)==slot)==sum(stamp['sides'])
    return dict(stamp,**state(m))


def linked(scene,root,deck):
    from forebody_installation import replace
    record=deck['service']
    plan=record['packet']
    attach(scene,plan,replace,{})
    actual=inspect(scene,plan)
    expected=record['groups']['1']
    # Alternative liveries can use different UVs and alternate grille panels.
    assert all(actual[k]==expected[k] for k in ('print','carbon','panel','sides','width','ends'))
    print('Registered optical caps',plan['code'],actual['sides'],flush=True)
