"""Independent blade inserts and a single, shared pair of VF-26 cap meshes."""
from pathlib import Path
import hashlib
import numpy as np
import bpy

from forebody_front_field import read, digest, coordinates
import forebody_cowl_bind as cowl
from forebody_flick import STATIONS
from forebody_enamel import srgb

SCRIPT = Path(__file__).with_name('forebody_flick_packet.py')
MARK = 'Vane fairing'
STAMP = 'Vane cover issue'


def prepared(root, code, meta):
    assert code in STATIONS and meta['code'] == code and not meta['test']
    proof = root/'Checks'/(code+'-Flick.json')
    assert meta['checks'] == digest(proof) and meta['reader'] == digest(SCRIPT)
    log = read(proof)
    assert log['sha256'] == meta['source'] == digest(root/(code+'-Flick.step'))
    assert log['sources'][code+'-Wall.step'] == digest(root/(code+'-Wall.step'))
    return [r for r in log['items'] if r['replace']]


def merge(rules, branch):
    # UV-bound display vertices use stable indices. Only merge disjoint
    # edits. Keep the island seeds separate for the two resin systems.
    for key, rec in branch.items():
        if key not in rules:
            rules[key] = rec
            continue
        a = rules[key]
        assert a['dims'] == rec['dims'] and key == '1-paint'
        assert not len(np.intersect1d(a['ids'], rec['ids']))
        a['upright'] = a['ids']
        a['blade'] = rec['ids']
        for tags in (('ids', 'old', 'new', 'prior', 'normal'),
                     ('corners', 'oldCorner', 'newCorner')):
            k = tags[0]
            if k not in rec:
                continue
            if k not in a:
                a.update({t: rec[t] for t in tags})
                continue
            assert not len(np.intersect1d(a[k], rec[k]))
            order = np.argsort(np.r_[a[k], rec[k]])
            for t in tags:
                a[t] = np.concatenate([a[t], rec[t]])[order]
        a['digest'] = hashlib.sha256((a['digest']+rec['digest']).encode('ascii')).hexdigest()
    return rules


def label(code, i):
    return '%s / vane instrument / %04d' % (code, i)


def create(root):
    return cowl.receive(root, 'VF-26', SCRIPT, STAMP, 'Flick', label, 2)


def linked(root, deck):
    plan = deck['wall']['packet']['covers']
    assert plan['code'] == deck['code'] == 'VF-26'
    fields = dict(tip=dict(covers=plan), code=deck['code'], file=deck['file'])
    return cowl.shared_meshes(root, fields, 'covers', STAMP, label, 2)


def graphite():
    name = 'VF-26 / instrument shell'
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = srgb('111218')
    p, = [n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED']
    for slot, value in (('Base Color', mat.diffuse_color), ('Roughness', .239),
                        ('Metallic', .123), ('Coat Weight', .278), ('Coat Roughness', .112)):
        p.inputs[slot].default_value = value
    return mat


def covers(sc, plan, assets=None, blank=False):
    anchor = next(o for o in sc.objects if cowl.MARK in o)
    shade = anchor.active_material if blank else graphite()
    if assets is not None:
        assert not any(MARK in o for o in sc.objects)
        for q in plan['jobs']:
            ob = bpy.data.objects.new(q['title'], assets[q['id']])
            sc.collection.objects.link(ob)
            ob.parent = anchor.parent
            ob.matrix_parent_inverse = anchor.matrix_parent_inverse
            ob.matrix_basis = anchor.matrix_basis
            ob.material_slots[0].link = 'OBJECT'
            ob.material_slots[0].material = shade
            ob['Part'], ob['Group'] = q['part'], q['group']
            ob[MARK], ob['Net digest'] = q['id'], q['net']
        bpy.context.view_layer.update()
    pool = [o for o in sc.objects if MARK in o]
    assert len(pool) == len(plan['jobs']) == 2
    proof = {}
    for q in plan['jobs']:
        ob, = [o for o in pool if o[MARK] == q['id']]
        assert ob.data[STAMP] == plan['source'] and ob['Net digest'] == q['net']
        assert ob.active_material == shade and ob.data.has_custom_normals
        assert not ob.hide_render and ob.visible_get() and ob.matrix_world == anchor.matrix_world
        assert len(ob.data.polygons) == q['triangles']
        xyz = coordinates(ob.data)*1000.
        assert np.max(abs(np.array([xyz.min(0), xyz.max(0)])-q['extent'])) < .002
        proof[str(q['id'])] = q['triangles']
    return proof
