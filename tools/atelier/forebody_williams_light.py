"""A two-view FW48 study of the corrugated finish behind the intake.

Measure band pitch in the broadside crop. Use a second race shot, at
independent focal length, to judge the highlight. Neither camera, light
bank nor the linked engine-cover mesh changes between material samples.
"""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_surface import args
from assemble import replace
from forebody_enamel import srgb
from forebody_front_field import digest
import forebody_copper as collar

TAG = 'Pressed sleeve'
CODE = 'FW48'
PITCH = .017
# Linear shader controls. The pressed ridges are optical microrelief,
# independent of the suspension, intake and camera support surfaces.
COLOURS = ('b95f2d','813416')
FRONT = (.074, .079)
BACK = (.270, .267)
LOWER = (.836, .841)
ROUGH = .425
METAL = .742
COAT = .037
PLINTH = (.841,.835)
SHOULDER = (.931,.956)
BUFF = (.512,.867)
GRAIN = .805
SOFTEN = (.864,.927,.17)


def node(mat, label):
    item, = [n for n in mat.node_tree.nodes if n.label == label]
    return item


def painted(sc):
    ob, k, mat = next((o,i,slot.material)
        for o in sc.objects if o.type == 'MESH' and not o.hide_render
        for i,slot in enumerate(o.material_slots)
        if slot.material and collar.TAG in slot.material)
    assert ob.data.library and ob.data[collar.TAG] == k
    assert mat[collar.TAG] == collar.signature(CODE)
    return ob,k,mat


def formula(mat):
    bs, = (n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    groove = node(mat,'Drawn groove')
    metal = bs.inputs['Metallic'].links[0].from_node.inputs[0].links[0].from_node
    rough = bs.inputs['Roughness'].links[0].from_node
    assert metal.operation == 'MULTIPLY' and rough.operation == 'ADD'
    return bs,groove,metal,rough


def return_line(obj, fit):
    from forebody_collar import TAG as FOOT, signature
    seat, = [slot for slot in obj.material_slots if slot.material and FOOT in slot.material]
    material = seat.material
    assert material[FOOT] == signature(CODE)
    if fit:
        assert material.library
        material = material.copy()
        material.name = CODE+' / Black lip return'
        seam, = [n for n in material.node_tree.nodes if n.label=='Boundary'
                 and np.allclose([n.inputs[i].default_value for i in (1,2)],(.822,.802))]
        seam.label = 'End of plinth lacquer'
        for i,height in enumerate(PLINTH,1):
            seam.inputs[i].default_value=height
        seat.link='OBJECT'
        seat.material=material
    seam=node(material,'End of plinth lacquer')
    assert not material.library and seat.link=='OBJECT'
    assert np.allclose([seam.inputs[i].default_value for i in (1,2)],PLINTH)
    return material


def grain(bs):
    return bs.inputs.get('Anisotropic') or bs.inputs['Anisotropic IOR Level']


def polish(mat,bs,rough):
    # The buffed shoulder reflects a clearer image than the folded
    # underside. Only finish parameters change, with no view input.
    t=mat.node_tree
    z=node(mat,'Lower edge').inputs[0].links[0].from_socket
    for i,(title,destination,start,finish) in enumerate([
         ('Edge polish',rough.inputs[0],ROUGH,BUFF[0]),
         ('Rim coating',bs.inputs['Coat Weight'],COAT,BUFF[1])]):
        curve=t.nodes.new('ShaderNodeMapRange')
        curve.label=title
        curve.location=(-1220+i*310,-813)
        curve.interpolation_type='SMOOTHERSTEP'
        curve.clamp=True
        for j,value in enumerate((*SHOULDER,start,finish),1):
            curve.inputs[j].default_value=value
        t.links.new(z,curve.inputs[0])
        t.links.new(curve.outputs[0],destination)
    roll=t.nodes.new('ShaderNodeMapRange')
    roll.label='Folded underside'
    roll.location=(-1580,-926)
    roll.interpolation_type='SMOOTHERSTEP'
    roll.clamp=True
    for j,value in enumerate((*SOFTEN,GRAIN),1):
        roll.inputs[j].default_value=value
    t.links.new(z,roll.inputs[0])
    t.links.new(roll.outputs[0],grain(bs))


def fit(sc):
    src,k,old = painted(sc)
    assert TAG not in old and old.library and TAG not in sc
    obj = src.copy()
    mat = old.copy()
    mat.name = CODE+' / Pressed copper'
    mat[TAG] = digest(Path(__file__))
    bs,groove,metal,rough = formula(mat)
    p = node(mat,'14.5 mm')
    p.inputs[1].default_value = 2*np.pi/PITCH
    p.label = 'Rib pitch'
    groove.inputs[1].default_value = 2.1
    for label,pair in (('Carbon return',FRONT),('Sleeve end',BACK),('Lower edge',LOWER)):
        item = node(mat,label)
        for j,value in enumerate(pair,1):
            item.inputs[j].default_value = value
    # The rear edge tracks the chassis. Only the front corner rolls.
    node(mat,'Rolled shoulder').inputs[1].default_value = .054
    for j,hexcode in enumerate(COLOURS,1):
        node(mat,'Copper oxide').inputs[j].default_value = srgb(hexcode)
    bump = node(mat,'Optical relief')
    bump.inputs['Strength'].default_value = .56
    bump.inputs['Distance'].default_value = .000135
    metal.inputs[1].default_value = METAL
    rough.inputs[0].default_value = ROUGH
    bs.inputs['Coat Weight'].default_value = COAT
    bs.inputs['Coat Roughness'].default_value = .391
    bs.inputs['Coat IOR'].default_value = 1.68
    # The draw direction follows the curve around the intake.
    t=mat.node_tree
    normal=t.nodes.new('ShaderNodeNewGeometry')
    normal.location=(-562,-952)
    tangent=t.nodes.new('ShaderNodeVectorMath')
    tangent.operation='CROSS_PRODUCT'
    tangent.label='Sleeve direction'
    tangent.location=(-248,-851)
    t.links.new(normal.outputs['Normal'],tangent.inputs[0])
    tangent.inputs[1].default_value=(1.,0.,0.)
    t.links.new(tangent.outputs[0],bs.inputs['Tangent'])
    grain(bs).default_value=GRAIN
    polish(mat,bs,rough)
    return_line(obj,True)
    mat.diffuse_color = srgb(COLOURS[0])
    mat.metallic,mat.roughness = METAL+.072,ROUGH
    obj.material_slots[k].link = 'OBJECT'
    obj.material_slots[k].material = mat
    assert obj.data == src.data and obj.data.library and src.material_slots[k].material == old
    assert all(a.material == b.material for j,(a,b) in
               enumerate(zip(obj.material_slots,src.material_slots,strict=True)) if j not in (0,k))
    replace(sc.collection,{src:obj},CODE+' · Collar')
    sc[TAG] = mat.name
    return obj


def inspect(sc):
    ob,k,mat = painted(sc)
    assert ob.material_slots[k].link == 'OBJECT'
    assert not mat.library and mat.name == sc[TAG] and mat[TAG] == digest(Path(__file__))
    assert ob.data.materials[k].library and TAG not in ob.data.materials[k]
    bs,groove,metal,rough = formula(mat)
    assert abs(node(mat,'Rib pitch').inputs[1].default_value*PITCH-2*np.pi) < 1.e-6
    for label,pair in (('Carbon return',FRONT),('Sleeve end',BACK),('Lower edge',LOWER)):
        assert np.allclose([node(mat,label).inputs[j].default_value for j in (1,2)],pair,atol=1.e-7)
    for j,hexcode in enumerate(COLOURS,1):
        assert np.allclose(node(mat,'Copper oxide').inputs[j].default_value[:],srgb(hexcode))
    assert np.allclose([metal.inputs[1].default_value, rough.inputs[0].default_value,
                        bs.inputs['Coat Weight'].default_value], [METAL,ROUGH,COAT])
    return_line(ob,False)
    assert bs.inputs['Tangent'].links[0].from_node==node(mat,'Sleeve direction')
    roll=node(mat,'Folded underside')
    assert abs(grain(bs).default_value-GRAIN)<1.e-6 and grain(bs).links[0].from_node==roll
    assert np.allclose([roll.inputs[i].default_value for i in range(1,5)],(*SOFTEN,GRAIN))
    for title,destination,start,finish in [
         ('Edge polish',rough.inputs[0],ROUGH,BUFF[0]),
         ('Rim coating',bs.inputs['Coat Weight'],COAT,BUFF[1])]:
        curve=node(mat,title)
        assert curve==destination.links[0].from_node
        assert np.allclose([curve.inputs[i].default_value for i in range(1,5)],(*SHOULDER,start,finish))
    return dict(slot=k, material=mat.name, pitch=PITCH, colours=list(COLOURS),
                plinth=list(PLINTH), shoulder=list(SHOULDER), roll=list(BUFF), grain=GRAIN,
                lowerGrain=list(SOFTEN), hardcoat=[bs.inputs['Coat IOR'].default_value,bs.inputs['Coat Roughness'].default_value],
                front=list(FRONT), end=list(BACK), lower=list(LOWER),
                rough=ROUGH,metal=METAL+.072,coat=COAT)


FACTORS = {'K': (3,7), 'L': (2,4)}
REFERENCE = dict(pitch=collar.PITCH)
PREFIX = 'Williams'


def sample(mode,device,keys):
    from forebody_material_pair import sample as render_pair
    render_pair(sys.modules[__name__], mode, device, keys)


if __name__ == '__main__':
    assert __debug__ and len(args)>=4
    sample(args[2],args[3],args[4:] or ['K','L'])
