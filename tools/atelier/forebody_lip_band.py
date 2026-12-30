"""Thin carbon and pigmented returns on measured roll-hoop entry rings.

Ring numbers follow the original 72-point periodic roll-hoop section. The
livery atlas stays in place. The removable test profile retains the same UVs,
topology and material transitions when the shell is exchanged in the studio.
"""
from pathlib import Path
from hashlib import sha256
import numpy as np
from forebody_front_field import digest,hasharr,coordinates,indices,normal_stamp

HERE=Path(__file__).resolve().parent
TAG='Intake return'
# Upper ring included at each material boundary. Start inside the lip at 10.
# Narrow carbon margin around the red and yellow bodies, dark blue on FW and
# Alpine. The yellow cap on the VCARB continues down the throat to the lining.
SCHEDULE={
    'SF-26':    (20,'15171b',.36),
    'MCL40':    (21,'13151a',.315),
    'RB22':     (20,'100f16',.347),
    'A526':     (21,'121723',.328),
    'FW48':     (21,'0e1320',.352),
    'VCARB-03': (17,'ffbc06',.311),
    'VF-26':    (22,'12151b',.365),
}
PROFILES={'SF-26':130.,'MCL40':165.,'RB22':49.,'A526':122.,
          'FW48':65.,'VCARB-03':96.,'VF-26':101.}


def signature(code):
    return sha256((code+digest(Path(__file__))+digest(HERE/'forebody_lip_pass.py')).encode()).hexdigest()


def identify(sc,code):
    matches=[]
    for ob in sc.objects:
        if (ob.type!='MESH' or ob.hide_render or not ob.active_material or
            ob.active_material.get('Finish')!='Cover'):
            continue
        p=coordinates(ob.data)
        # Each painted strip repeats its periodic seam and the ring shared
        # by lining material 4 and cowling material 3. It is the only such
        # pair in this component at the roll hoop.
        n=73
        seeds=np.flatnonzero(np.max(abs(p[:-n]-p[n:]),axis=1)<.0000003)
        for i in seeds:
            first=int(i)-5*n
            if first<0 or first+37*n>len(p):
                continue
            rings=p[first:first+37*n].reshape(37,n,3)
            if not np.array_equal(rings[5],rings[6]):
                continue
            if np.max(abs(rings[:,0]-rings[:,-1]))>.00000035:
                continue
            mid=rings[8,:-1].mean(axis=0)
            if abs(mid[0]*1000-PROFILES[code])>13. or abs(mid[1])>.007 or not .84<mid[2]<.965:
                continue
            matches.append((ob,first))
    if len(matches)!=1:
        detail=[(o.name,len(o.data.vertices))for o in sc.objects if o.type=='MESH'
                and o.active_material and o.active_material.get('Finish')=='Cover']
        raise ValueError((sc.name,code,detail,len(matches)))
    return matches[0]


def shade(code):
    import bpy
    from forebody_enamel import srgb
    _,tone,rough=SCHEDULE[code]
    mat=bpy.data.materials.new(code+' / Intake return')
    mat[TAG]=signature(code)
    mat.use_nodes=True
    mat.diffuse_color=srgb(tone)
    mat.roughness=rough
    tree=mat.node_tree
    bs=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
    for key,value in [('Base Color',tuple(mat.diffuse_color)),('Roughness',rough),
                      ('Metallic',.0 if code=='VCARB-03' else .067),
                      ('Specular IOR Level',.246),('Coat Weight',.167),('Coat Roughness',.181)]:
        bs.inputs[key].default_value=value
    return mat


def zone(ob,first,code):
    m=ob.data
    f=indices(m).reshape(-1,3)
    stop=SCHEDULE[code][0]
    k=first+(stop-10+2)*73
    active=(f.min(1)>=first)&(f.max(1)<k)
    assert int(active.sum())==(stop-10)*144,(code,first,stop,active.sum())
    return active


def fit(sc,code,cache,exchange):
    import bpy
    assert TAG not in sc and code in SCHEDULE
    ob,start=identify(sc,code)
    mask=zone(ob,start,code)
    if 'coat' not in cache:
        cache['coat']=shade(code)
    mat=cache['coat']
    m=ob.data
    if m not in cache:
        if TAG in m:
            raise ValueError('Intake already fitted')
        new=m.copy()
        slot=len(new.materials)
        assert slot>0
        index=np.empty(len(m.polygons),'i')
        m.polygons.foreach_get('material_index',index)
        assert len(np.unique(index[mask]))==1
        new.materials.append(mat)
        new[TAG]=slot
        index[mask]=slot
        new.polygons.foreach_set('material_index',index)
        new.update()
        assert normal_stamp(m)==normal_stamp(new)
        assert np.array_equal(indices(new),indices(m)) and np.array_equal(coordinates(new),coordinates(m))
        cache[m]=new
    new=cache[m]
    updated=ob.copy()
    prior=[(p.link,p.material) for p in ob.material_slots]
    updated.data=new
    for k,(role,coating) in enumerate(prior):
        if role=='OBJECT':
            updated.material_slots[k].link=role
            updated.material_slots[k].material=coating
        assert updated.material_slots[k].material==coating
    assert updated.active_material==ob.active_material
    exchange(sc.collection,{ob:updated},'Entry lip')
    sc[TAG]=signature(code)
    bpy.context.view_layer.update()


def inspect(sc,code):
    ob,start=identify(sc,code)
    m=ob.data
    mask=zone(ob,start,code)
    index=np.empty(len(m.polygons),'i')
    m.polygons.foreach_get('material_index',index)
    assert np.array_equal(index==m[TAG],mask)
    selected=ob.material_slots[m[TAG]].material
    assert sc[TAG]==signature(code)==selected[TAG]
    assert ob.visible_get() and selected!=ob.active_material
    face=indices(m).reshape(-1,3)[mask]
    return dict(first=start,painted=len(face),faces=hasharr(face),
                material=selected[TAG],uv=normal_stamp(m))


def validate(deck):
    row=deck['entryLip']
    code=deck['code']
    assert code in SCHEDULE and row['recipe']==signature(code)
    assert len(row['groups'])==4 and deck['sha256']!=row['parent']
    assert all(i['painted']==(SCHEDULE[code][0]-10)*144 for i in row['groups'].values())


def linked(scene,deck,replace):
    code=deck['code']
    fit(scene,code,{},replace)
    assert inspect(scene,code)==deck['entryLip']['groups']['1']
