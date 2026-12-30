"""A526 optical case sleeves. Keep the active driver's cap and the central strip.

Both markings share the existing mesh. The transverse seams terminate
on complete rings. The crown, leads and the optical glass are independent
draws. They must never take the finish of the lateral cases.
"""
from pathlib import Path
import numpy as np
from forebody_index import digest

TAG = 'A526 sleeve slot'
HERE = Path(__file__).resolve().parent


def authors():
    return {p.name:digest(p) for p in (Path(__file__), HERE/'forebody_tcam_finish.py')}


def measures(scene, rules, apply=False):
    import forebody_front_field as field
    from forebody_fixture_bind import endpoint
    prop=rules['5-paint']
    cover=endpoint(scene,prop,True)
    body=endpoint(scene,rules['5-0'],True)
    shell=body.active_material
    m=cover.data
    assert shell and shell!=cover.active_material and not m.library and m.has_custom_normals
    ids=prop['ids']
    tri=field.indices(m).reshape(-1,3)
    p=field.coordinates(m)
    valid=np.zeros(len(p),bool)
    valid[ids]=True
    cell=valid[tri]
    assert np.array_equal(cell.all(1),cell.any(1))
    on=cell.all(1)
    assert on.sum()==6796
    # Blender is Z up. The final faces lie on Y = +/-135 mm.
    lateral=p[tri,1]
    distance=abs(lateral)
    caps=on & (distance.min(1)>.13499)
    trim=on & (distance.min(1)>.0924) & ~caps
    end=(lateral.mean(1)>0.)
    pair=[int((trim&sign).sum()) for sign in (end,~end)]
    assert pair[0]==pair[1] and pair[0]>=800 and caps.sum()==76,(pair,caps.sum())
    index=np.empty(len(tri),'i')
    m.polygons.foreach_get('material_index',index)
    if apply and TAG not in m:
        # The same mesh may serve more than one exposure. Allocate the
        # slot once, then let each object use its own carbon material.
        slot=len(m.materials)
        assert slot>=1 and np.all(index<slot)
        assert np.unique(index[on]).size==1
        old=index.copy()
        m.materials.append(shell)
        index[trim]=slot
        m.polygons.foreach_set('material_index',index)
        m[TAG]=slot
        m.update()
        m.polygons.foreach_get('material_index',index)
        assert np.array_equal(index[~trim],old[~trim])
    slot=m[TAG]
    if apply:
        ref=cover.material_slots[slot]
        ref.link='OBJECT'
        ref.material=shell
    assert cover.material_slots[slot].material==shell and cover.active_material!=shell
    assert np.array_equal(index==slot,trim)
    assert np.unique(index[on&~trim]).size==1
    assert not (trim&caps).any()
    # Only compare faces of the optical unit. Unrelated parts can carry
    # different paint in the alternate galleries.
    return dict(indices=field.hasharr(tri[trim]), printed=field.hasharr(tri[caps]),
                uv=field.normal_stamp(m), pair=pair, ends=int(caps.sum()),
                limits=[float(np.abs(lateral[trim]).min()),float(np.abs(lateral[caps]).max())])


def validate(deck):
    assert deck['code']=='A526' and 'fixture' in deck
    layer=deck['cameraFinish']
    assert layer['authors']==authors() and layer['surface']==deck['fixture']['packet']['source']
    assert layer['recipe']['pair'][0]==layer['recipe']['pair'][1]
    assert layer['recipe']['ends']==76


def linked(scene,root,deck):
    import forebody_fixture_bind as fit
    rules=fit.fields(root,deck['fixture']['packet'])
    result=measures(scene,rules,True)
    assert result==deck['cameraFinish']['recipe'],(scene.name,result,deck['cameraFinish']['recipe'])
    assert fit.inspect(scene,rules)==deck['fixture']['groups']['1']
