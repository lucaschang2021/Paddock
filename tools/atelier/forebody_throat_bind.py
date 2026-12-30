"""Install the machined VF-26 inlet without disturbing any of the cockpit meshes."""
from pathlib import Path
import json
import numpy as np
import forebody_front_field as field
from forebody_front_field import read,digest,coordinates,indices,hasharr
from forebody_fixture_bind import endpoint

PIN='Inlet divider'
STAMP='Inlet profile'
CODE='VF-26'
HERE=Path(__file__).resolve().parent


def authors():
    return {n:digest(HERE/n)for n in ('forebody_throat_packet.py','forebody_throat_bind.py',
                                    'forebody_throat_pass.py')}


def chart(root,tag):
    assert tag in ('Duct','Scoop')
    spec=root/'Checks'/(CODE+'-'+tag+'.json')
    data=read(spec)
    assert data['code']==CODE and data['tag']==tag
    assert data['sha256']==digest(root/data['file'])
    assert [r['id']for r in data['items']]==[893,1778,1779]
    for name,h in data['authors'].items():
        assert name==Path(name).name and digest(HERE/name)==h,name
    path=root/(CODE+'-'+tag+'Patch.npz')
    assert not path.is_symlink() and path.resolve()==path
    return dict(source=data['sha256'],checks=digest(spec),patch=digest(path),file=path.name,tag=tag)


def load(root,tag):
    plan=chart(root,tag)
    doc=read(root/'Checks'/(CODE+'-'+tag+'.json'))
    rules={}
    with np.load(root/plan['file'],allow_pickle=False) as data:
        meta=json.loads(data['stamp'].tobytes())
        assert meta['creator']==digest(HERE/'forebody_throat_packet.py')
        assert meta['tag']==tag and meta['code']==CODE
        assert meta['source']==plan['source'] and meta['checks']==plan['checks']
        assert meta['net']==doc['items'][0]['net']
        if tag=='Duct':
            assert meta['parent']==doc['items'][0]['parent']
        else:
            assert meta['parent']==read(root/'Checks'/'VF-26-Duct.json')['items'][0]['net']
        for key in ('5-paint','5-8'):
            r=rules[key]=dict(digest=plan['patch'],key=key,name=key)
            for attr in ('ids','new','old','normal','prior','dims'):
                r[attr]=data[key+'_'+attr]
            r['dims']=r['dims'].tolist()
    return dict(plan=plan,items=doc['items'],rules=rules,root=root)


def verify(root,deck):
    record=deck['duct']
    assert deck['code']==CODE and record['authors']==authors()
    assert record['packet']==chart(root,'Duct')
    assert all(r['tag']=='Duct' and len(r['blades'])==2 for r in record['groups'].values())


def carbon(name='VF-26 / splitters',foil=False):
    import bpy
    # A shallow diagonal weave under a satin resin film. The repeat is in metres.
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (.013,.015,.019,1.) if foil else (.047,.052,.066,1.)
    mat.roughness = .332 if foil else .386
    nt = mat.node_tree
    def node(kind,x,y):
        n = nt.nodes.new('ShaderNode'+kind)
        n.location = (x,y)
        return n
    connect=nt.links.new
    bs=next(n for n in nt.nodes if n.type=='BSDF_PRINCIPLED')
    for pin,value in [('Base Color',tuple(mat.diffuse_color)),('Roughness',mat.roughness),
                      ('Metallic',.085),('Coat Weight',.21),('Coat Roughness',.23),
                      ('Anisotropic',.25)]:
        bs.inputs[pin].default_value=value
    coords=node('TexCoord',-1250,210)
    mapping=node('Mapping',-1050,210)
    mapping.inputs['Rotation'].default_value=(.31,.14,.785398)
    connect(coords.outputs['Object'],mapping.inputs['Vector'])
    mix=node('Math',-559,20)
    mix.operation='MULTIPLY'
    for i,axis in enumerate('XY'):
        wave=node('TexWave',-800,310-i*430)
        wave.bands_direction=axis
        wave.inputs['Scale'].default_value=166.7
        connect(mapping.outputs['Vector'],wave.inputs['Vector'])
        connect(wave.outputs['Fac'],mix.inputs[i])
    edge=node('Bevel',-554,-295)
    edge.inputs['Radius'].default_value=.000105
    edge.samples=4
    bump=node('Bump',-289,-155)
    bump.inputs['Strength'].default_value=.20
    bump.inputs['Distance'].default_value=.000022
    connect(edge.outputs[0],bump.inputs['Normal'])
    connect(mix.outputs[0],bump.inputs['Height'])
    connect(bump.outputs[0],bs.inputs['Normal'])
    return mat


def pool(bundle):
    import bpy
    cache={}
    plan=bundle['plan']
    mat=carbon('VF-26 / '+plan['tag']+' twill')
    with np.load(bundle['root']/plan['file'],allow_pickle=False) as data:
        for r in bundle['items'][1:]:
            n=r['id']
            v,f,normal=(data[str(n)+k] for k in 'vfn')
            name=r['title']+' / '+plan['tag']
            mesh=bpy.data.meshes.new(name)
            mesh.from_pydata((v*.001).tolist(),[],f.tolist(),shade_flat=False)
            mesh.materials.append(mat)
            mesh.update()
            assert not mesh.validate(clean_customdata=False)
            assert len(mesh.polygons)==r['body']['triangles'] and len(mesh.vertices)==r['body']['vertices']
            assert len(mesh.edges)*2==len(mesh.loops)
            mesh.normals_split_custom_set((normal.reshape(-1,3).astype('f')/32767).tolist())
            mesh[STAMP]=plan['source']
            mesh.update()
            ob=bpy.data.objects.new(name,mesh)
            ob[PIN]=n
            ob['Part']=r['part']
            ob['Group']=r['group']
            ob['Centre (mm)']=r['body']['origin']
            ob['Enclosed (mm3)']=r['volume']
            ob['Facets']=r['body']['triangles']
            ob['Net digest']=r['net']
            ob.location=np.array(r['body']['origin'])*.001
            ob['Measurement']=hasharr(coordinates(mesh))
            ob['Loops']=hasharr(indices(mesh))
            cache[n]=ob
    return cache


def apply(scene,bank,replace,cache,shift=None,ed=None):
    import bpy
    plan=bank['plan']
    wide=plan['tag']=='Scoop'
    assert scene.get(STAMP)==('Duct' if wide else None)
    if 'parts' not in cache:
        cache['parts']=pool(bank)
    blades=cache['parts']
    if shift is not None:
        assert ed is not None and 1.52<shift<1.67
        from forebody_wall_bind import clay
        clay(scene,bank['items'][:1],[bank['root']/plan['file']],ed,install_now=True)
        mat=next(o.active_material for o in scene.objects if o.type=='MESH' and o.active_material
                 and 'MAT_Carbon_AeroStructural' in o.active_material.name)
        blades={n:ob.copy()for n,ob in blades.items()}
        for ob in blades.values():
            ob.location.x+=shift
            ob.material_slots[0].link='OBJECT'
            ob.material_slots[0].material=mat
    else:
        assignments={}
        for name,r in bank['rules'].items():
            old=endpoint(scene,r,False)
            key=(old.data,name)
            if key not in cache:
                cache[key]=field.shape(old.data,r)
            new=old.copy()
            field.attach(new,cache[key])
            assert new.active_material==old.active_material and old not in assignments
            assignments[old]=new
        replace(scene.collection,assignments,'Roll hoop')
        assert not set(assignments).intersection(scene.objects)
    if wide:
        old={ob[PIN]:ob for ob in scene.objects if PIN in ob}
        assert old.keys()==blades.keys()
        replace(scene.collection,{ob:blades[i]for i,ob in old.items()},'Wide throat')
    else:
        groups=[g for g in scene.collection.children if g.name.endswith(' • Vehicle')]
        group=groups[0] if len(groups)==1 and shift is None else scene.collection
        assert not group.library
        for ob in blades.values():
            group.objects.link(ob)
    scene[STAMP]=plan['tag']
    bpy.context.view_layer.update()


def inspect(scene,bank,shift=None,ed=None):
    import bpy
    plan=bank['plan']
    assert scene[STAMP]==plan['tag']
    body={}
    if shift is None:
        for key,rule in bank['rules'].items():
            ob=endpoint(scene,rule,True)
            body[key]=field.check(ob,rule)
            assert ob.visible_get()
    else:
        from forebody_wall_bind import clay
        body=clay(scene,bank['items'][:1],[],ed)
    parts={o[PIN]:o for o in scene.objects if PIN in o}
    assert sorted(parts)==[1778,1779] and sum(PIN in o for o in scene.objects)==2
    rows={}
    deps=bpy.context.evaluated_depsgraph_get()
    for row in bank['items'][1:]:
        ob=parts[row['id']]
        mesh=ob.data
        assert ob.visible_get() and not ob.hide_render and mesh.has_custom_normals
        assert mesh[STAMP]==plan['source'] and ob['Net digest']==row['net']
        assert hasharr(coordinates(mesh))==ob['Measurement'] and hasharr(indices(mesh))==ob['Loops']
        assert np.max(abs(np.array(ob.matrix_world.translation)-np.array(row['body']['origin'])*.001
                          -[shift or 0.,0.,0.]))<.00000028
        assert len(ob.evaluated_get(deps).data.polygons)==ob['Facets']==row['body']['triangles']
        rows[str(row['id'])]=dict(points=ob['Measurement'],wiring=ob['Loops'],faces=ob['Facets'])
    return dict(tag=plan['tag'],body=body,blades=rows)


def linked(scene,root,deck,replace):
    pack=load(root,'Duct')
    apply(scene,pack,replace,{})
    live=inspect(scene,pack)
    assert live==deck['duct']['groups']['1']
