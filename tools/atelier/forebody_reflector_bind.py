"""Replace only the two optical surfaces with the track glass recipe.

The engine cover and dark mirror backs share names/materials with the
glass in the old library. Do not modify the source material or the mesh.
"""
from pathlib import Path
import re
from hashlib import sha256

MARK='Paddock • mirror glass'
GLASS=(.43,.51,.62)
METAL=.99
SPREAD=.034
PATTERN=re.compile(r'^Sidepod (left|right) • Mirror(?:\.\d+)?$')


def panes(sc):
    result={}
    for obj in sc.objects:
        m=PATTERN.fullmatch(obj.name)
        if obj.type=='MESH' and m:
            side=m[1]
            assert side not in result and len(obj.material_slots)==1
            result[side]=obj
    assert set(result)=={'left','right'},(sc.name,list(result))
    return result


def surface(mat):
    node,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
    return [node.inputs[name]for name in ('Base Color','Metallic','Roughness')]


def glass(mat):
    before=surface(mat)
    assert not any(q.is_linked for q in before)
    assert before[1].default_value>.9 and before[2].default_value<.15
    sheet=mat.copy()
    sheet.name='Optical return / blue glass'
    sheet.diffuse_color=(*GLASS,1.)
    sheet.metallic=METAL
    sheet.roughness=SPREAD
    a,b,c=surface(sheet)
    a.default_value=(*GLASS,1.)
    b.default_value=METAL
    c.default_value=SPREAD
    sheet[MARK]=sha256(Path(__file__).read_bytes()).hexdigest()
    return sheet


def apply(sc,replace,cache=None):
    if cache is None:cache={}
    mapping={}
    for obj in panes(sc).values():
        if MARK in obj:continue
        if obj not in cache:
            origin=obj.material_slots[0].material
            if origin not in cache:cache[origin]=glass(origin)
            copy=obj.copy()
            copy.material_slots[0].link='OBJECT'
            copy.material_slots[0].material=cache[origin]
            copy[MARK]=True
            assert obj.material_slots[0].material==origin and copy.data==obj.data
            cache[obj]=copy
        mapping[obj]=cache[obj]
    if mapping:replace(sc.collection,mapping,'Optics')
    return inspect(sc)


def inspect(sc):
    digest=sha256(Path(__file__).read_bytes()).hexdigest()
    dims={}
    for side,obj in sorted(panes(sc).items()):
        assert obj.get(MARK)and obj.library is None and not obj.hide_render
        slot=obj.material_slots[0]
        assert slot.link=='OBJECT' and slot.material.get(MARK)==digest
        a,b,c=surface(slot.material)
        assert not any(q.is_linked for q in (a,b,c))
        assert max(abs(value-target) for value,target in
                   zip((*a.default_value[:3],b.default_value,c.default_value),(*GLASS,METAL,SPREAD)))<1.e-6
        dims[side]=len(obj.data.polygons)
    assert not any(MARK in obj for obj in sc.objects if not PATTERN.fullmatch(obj.name))
    return dict(shader=digest,base=list(GLASS),metal=METAL,roughness=SPREAD,faces=dims)
