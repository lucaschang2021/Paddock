"""Verified handoff from editable Surface assemblies to independent lenses.

The base vehicle has its own identity. An exposure additionally depends
on the registered cockpit, the selected shell, the lacquer, and the binding
operation. Never mistake an earlier Display or Front print for this one.
"""
from pathlib import Path
from hashlib import sha256
import os
from forebody_index import signals,lens_file,read,digest

SOURCE=Path(__file__).resolve().parent


def surface_deck(root,code):
    prior=lens_file(root,code)
    deck=read(root/'Checks'/(code+'-Surface.json'))
    assert deck['code']==code and deck['file']==code+'-Surface.blend'
    assert digest(root/deck['file'])==deck['sha256'] and set(deck['scenes'])==set('12345')
    source=deck['sources']
    assert source['files'][prior['file']]==prior['sha256']
    if code=='R26':
        assert digest(root.parent/'Track/Studio/R26-angle.blend')==source['bahrain']
    assert digest(root/'Source/front_edition.py')==source['studio']
    for name,h in source['files'].items():
        assert digest(root/name)==h,name
    for name,h in source['scripts'].items():
        assert digest(SOURCE/name)==h,name
    if 'registerFilm' in deck:
        rec=deck['registerFilm']
        signed=(SOURCE/'forebody_stencil.py').read_bytes()+(SOURCE/'forebody_stencil.json').read_bytes()
        assert sha256(signed).hexdigest()==rec['recipe']
        assert rec['script']==digest(SOURCE/'forebody_transfer_pass.py')
    if 'rail' in deck:
        assert code=='RB22'
        rec=deck['rail']
        for name,h in rec['authors'].items():assert digest(SOURCE/name)==h,name
        assert digest(root/'Checks/RB22-Wake.json')==rec['checks']
        assert digest(root/'RB22-Wake.step')==rec['plan']['source']
    if 'trim' in deck:
        rec=deck['trim']
        for name,h in rec['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        for tag,plan in (('Inlay',rec['plan']),('Sill',rec['sill'])):
            if not plan:
                assert code=='AMR26'and tag=='Sill'
                continue
            assert digest(root/(code+'-'+tag+'.step'))==plan['source']
            assert digest(root/'Checks'/(code+'-'+tag+'.json'))==plan['checks']
    if 'scriptLine'in deck:
        data=deck['scriptLine']
        assert code=='MAC-26' and set(data['groups'])==set('1234')
        for name,h in data['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
    if 'tip'in deck:
        rec=deck['tip']
        assert set(rec['groups'])==set('12345')
        assert ('R26'==code)==bool(rec['screen'])
        if rec['screen']:
            screen=rec['screen']
            assert screen['code']==code and screen['script']==digest(SOURCE/'forebody_screen_packet.py')
            assert screen['source']==digest(root/'R26-Screen.step') and len(screen['jobs'])==5
            assert screen['checks']==digest(root/'Checks/R26-Screen.json')
        under=rec['under']
        assert code==under['code'] and under['script']==digest(SOURCE/'forebody_under_packet.py')
        assert under['source']==digest(root/(code+'-Under.step')) and len(under['jobs'])==1
        assert under['checks']==digest(root/'Checks'/(code+'-Under.json'))
        junction=rec['brow']
        assert junction['code']==code and junction['script']==digest(SOURCE/'forebody_brow_packet.py')
        assert junction['source']==digest(root/(code+'-Brow.step'))
        assert junction['checks']==digest(root/'Checks'/(code+'-Brow.json'))
        assert [j['part']for j in junction['jobs']]==['Halo post','Halo fairing']
        collar=rec['cowl']
        assert code==collar['code'] and collar['script']==digest(SOURCE/'forebody_cowl_packet.py')
        assert digest(root/(code+'-Cowl.step'))==collar['source']
        assert digest(root/'Checks'/(code+'-Cowl.json'))==collar['checks']
        for name,h in rec['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        if code=='SF-26':
            plan=rec['plan']
            assert digest(root/'SF-26-Pylons.step')==plan['asset']
            assert digest(root/'Checks/SF-26-Pylons.json')==plan['checks']
        else:
            assert rec['plan']is None
        assert digest(root/(code+'-NosePrint.png'))==rec['transfer']
    if 'wall' in deck:
        layer=deck['wall']
        assert 'tip' in deck and set(layer['groups'])==set('12345')
        for name,h in layer['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        packet=layer['packet']
        assert packet['code']==code and not packet['test']
        assert packet['reader']==layer['authors']['forebody_wall_packet.py']
        assert digest(root/(code+'-Wall.step'))==packet['source']
        assert digest(root/'Checks'/(code+'-Wall.json'))==packet['checks']
        assert digest(root/(code+'-WallPatch.npz'))==packet['patch']
        if 'winglets' in packet:
            wing=packet['winglets']
            assert not wing['test'] and wing['code']==code
            assert digest(root/(code+'-FlickPatch.npz'))==wing['patch']
            assert digest(root/(code+'-Flick.step'))==wing['source']
            assert digest(root/'Checks'/(code+'-Flick.json'))==wing['checks']
            if code=='VF-26':assert wing['source']==packet['covers']['source']
        wing=layer['groups']['1']['enamel']['wing']
        assert wing['file']==code+'-WingPrint.png' and digest(root/wing['file'])==wing['image']
    if 'fairing' in deck:
        layer=deck['fairing']
        assert 'wall' in deck and set(layer['groups'])==set('12345')
        for name,h in layer['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        packet=layer['packet']
        assert packet['code']==code and packet['script']==layer['authors']['forebody_fairing_packet.py']
        assert digest(root/(code+'-Fairing.step'))==packet['source']
        note=root/'Checks'/(code+'-Fairing.json')
        assert digest(note)==packet['checks']
        step=read(note)
        assert step['sha256']==packet['source']
        assert all(layer['authors'][k]==v for k,v in step['authors'].items())
        row,=packet['jobs']
        parent=deck['tip']['brow']['jobs'][1]
        assert row['id']==parent['id']==step['items'][0]['id'] and row['part']=='Halo fairing'
        assert row['datum']==parent['datum'] and row['previous']==parent['triangles']
        assert all(row[k]==v for k,v in step['mesh'].items())
        assert all(g['id']==row['id'] and g['triangles']==row['triangles'] for g in layer['groups'].values())
    if 'datum' in deck:
        layer=deck['datum']
        assert code=='A526' and 'fairing' in deck and set(layer['groups'])==set('12345')
        for name,h in layer['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        packet=layer['packet']
        assert packet['code']==code and packet['script']==layer['authors']['forebody_datum_packet.py']
        assert digest(root/'A526-Datum.step')==packet['source']
        assert digest(root/'A526-DatumPatch.npz')==packet['patch']
        note=root/'Checks/A526-Datum.json'
        assert digest(note)==packet['checks']
        step=read(note)
        assert step['sha256']==packet['source']
        assert all(layer['authors'][k]==v for k,v in step['authors'].items())
        parts={r['id']:r for r in step['items']}
        items=packet['jobs']+packet['white']
        assert len(parts)==len(items)==27 and set(parts)=={j['id'] for j in items}
        for item in items:
            assert all(parts[item['id']][k]==item[k] for k in ('local','net','part','group'))
        for tag in '1234':
            assert deck['scenes'][tag]['skin']==layer['groups'][tag]['charts']
    if 'bridge' in deck:
        layer=deck['bridge']
        assert code=='MCL40' and 'fairing' in deck and set(layer['groups'])==set('12345')
        for name,h in layer['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        packet=layer['packet']
        assert packet['code']==code and packet['script']==layer['authors']['forebody_bridge_packet.py']
        assert digest(root/'MCL40-Bridge.step')==packet['source']
        assert digest(root/'MCL40-BridgePatch.npz')==packet['patch']
        note=root/'Checks/MCL40-Bridge.json'
        assert digest(note)==packet['checks']
        step=read(note)
        assert step['sha256']==packet['source'] and step['items']==packet['jobs']
        assert all(layer['authors'][k]==v for k,v in step['authors'].items())
        assert packet['travel']['poses']==25 and packet['travel']['newContacts']==0
        assert len(packet['dense'])==len(step['items'])==5
        assert all(layer['groups']['5'][str(t['id'])]['net']==t['net'] for t in step['items'])
        assert set(layer['groups']['1'])=={'1-paint','1-0'}
        assert all(layer['groups'][str(i)]==layer['groups']['1'] for i in (2,3,4))
    if 'board' in deck:
        layer=deck['board']
        assert code!='W17' and 'fairing' in deck and set(layer['groups'])==set('12345')
        for name,h in layer['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        packet=layer['packet']
        note=root/'Checks'/(code+'-Board.json')
        assert packet['code']==code and packet['script']==layer['authors']['forebody_board_packet.py']
        assert packet['checks']==digest(note)
        step=read(note)
        assert packet['source']==step['sha256']==digest(root/(code+'-Board.step'))
        assert [r['id']for r in packet['jobs']]==[r['id']for r in step['items']]
        assert set(layer['groups']['5'])=={str(r['id'])for r in step['items']}
        assert all(layer['authors'][k]==v for k,v in step['authors'].items())
        assert all(layer['groups'][str(i)]==layer['groups']['1']for i in (2,3,4))
    if 'silver' in deck:
        from forebody_silver import FOIL
        layer=deck['silver']
        assert code=='W17' and 'fairing' in deck and set(layer['groups'])==set('1234')
        for name,h in layer['authors'].items():
            assert Path(name).name==name and digest(SOURCE/name)==h,name
        script=(SOURCE/'forebody_silver_paint.py').read_bytes()
        source=sha256(script+layer['authors']['forebody_silver.py'].encode()).hexdigest()
        assert layer['packet']==dict(code=code,count=len(FOIL),source=source)
        shell=layer['mantle']
        entry=root/'Checks/W17-Mantle.json'
        assert shell['checks']==digest(entry)
        sheet=read(entry)
        assert shell['source']==digest(root/'W17-Mantle.step')==sheet['sha256']
        assert shell['script']==layer['authors']['forebody_mantle_packet.py']
        assert [q['id'] for q in shell['jobs']]==[779,840,854]
        for job,new in zip(shell['jobs'],sheet['items'],strict=True):
            assert new['id']==job['id'] and job['net']==new['net']
            assert job['triangles']==sum(job['roles'].values()) and job['fallbackCount']==0
            if job['id']!=854:
                assert deck['scenes']['5']['clay']['source'][str(job['id'])]==job['triangles']
        assert all(g=={'Cover':1,'Shoulder':2} for g in layer['groups'].values())
    if 'apron' in deck:
        layer=deck['apron']
        assert code=='VF-26' and 'board' in deck and set(layer['groups'])==set('12345')
        for name,h in layer['authors'].items():
            assert digest(SOURCE/name)==h
        panel=layer['packet']
        assert panel['code']==code and panel['script']==digest(SOURCE/'forebody_vf_packet.py')
        assert panel['source']==digest(root/(code+'-Apron.step'))
        assert panel['checks']==digest(root/'Checks'/(code+'-Apron.json'))
        assert [j['id']for j in panel['jobs']]==[j['id']for j in deck['tip']['cowl']['jobs']]==[1773,1774]
        assert all(g=={str(j['id']):j['triangles']for j in panel['jobs']}for g in layer['groups'].values())
    if 'keyline' in deck:
        assert code in ('VF-26', 'RB22')
        assert ('apron' if code=='VF-26' else 'board') in deck
        layer=deck['keyline']
        assert set(layer['groups'])==set('1234')
        assert all(layer['groups'][str(i)]==layer['groups']['1'] for i in (2,3,4))
        for name,h in layer['authors'].items():
            assert digest(SOURCE/name)==h,name
        paint='forebody_vf_paint.py' if code=='VF-26' else 'forebody_rb_paint.py'
        assert layer['film']==digest(SOURCE/paint)==layer['authors'][paint]
    if 'inlet' in deck:
        assert code in ('VF-26','RB22') and 'keyline' in deck
        from forebody_inlet_bind import verify
        verify(root,deck)
    if 'register' in deck:
        assert code=='RB22' and 'inlet' in deck
        from forebody_rb_register import validate
        validate(deck)
    if 'fixture' in deck:
        assert code in ('A526','VCARB-03') and 'board' in deck
        assert code!='A526' or 'datum' in deck
        from forebody_fixture_bind import validate as fixture_validate
        fixture_validate(root,deck)
    if 'cameraFinish' in deck:
        from forebody_tcam_band import validate as band_validate
        band_validate(deck)
    if 'service' in deck:
        from forebody_service_bind import validate as service_validate
        service_validate(root,deck)
    if 'noseFilm' in deck:
        from forebody_nose_film import validate as film_validate
        film_validate(root,deck)
    if 'duct' in deck:
        from forebody_throat_bind import verify as duct_verify
        duct_verify(root,deck)
    if 'chin' in deck:
        assert code=='A526' and 'datum' in deck
        from forebody_chin_bind import validate as validate_tip
        validate_tip(root,deck)
    if 'web' in deck:
        assert code=='A526' and 'chin' in deck
        from forebody_web_bind import validate as validate_mount
        validate_mount(root,deck)
    if 'spoon' in deck:
        assert code=='A526' and 'web' in deck
        from forebody_spoon_bind import validate as validate_plane
        validate_plane(root,deck)
    if 'entryLip' in deck:
        from forebody_lip_band import validate as lip_validate
        lip_validate(deck)
    if 'induction' in deck:
        if code=='SF-26':
            assert 'entryLip' in deck
            from forebody_sf_bind import validate as validate_induction
        else:
            assert code in ('FW48','MCL40','MAC-26','VCARB-03')
            from forebody_opening_bind import validate as validate_induction
        validate_induction(root,deck)
    if 'vanes' in deck:
        assert code in ('SF-26','FW48') and 'induction' in deck
        from forebody_sf_vane_bind import validate as validate_vanes
        validate_vanes(root,deck)
    if 'copper' in deck:
        assert code=='FW48' and 'induction' in deck
        from forebody_copper import validate as validate_copper
        validate_copper(deck)
    if 'studs' in deck:
        from forebody_stud_bind import validate as stud_validate
        stud_validate(root,deck)
    if 'span' in deck or 'radius' in deck:
        assert 'induction' in deck and ('span' in deck)==(code=='SF-26')
        assert ('radius' in deck)==(code=='VCARB-03')
        from forebody_variant_bind import validate as validate_roll
        validate_roll(root,deck)
    if 'collar' in deck:
        from forebody_collar import validate as validate_foot
        validate_foot(deck)
    if 'flags' in deck:
        assert code=='AMR26' and 'collar' in deck
        from forebody_amr_flag_bind import validate as validate_flags
        validate_flags(root,deck)
    if 'satin' in deck:
        assert code in ('SF-26','FW48') and 'vanes' in deck
        from forebody_satin import validate as valid_ply
        valid_ply(deck)
    if 'radio' in deck:
        assert code=='R26' and 'service' in deck
        from forebody_radio_bind import validate as radio_validate
        radio_validate(root,deck)
    if 'pickup' in deck:
        assert code=='R26' and 'radio' in deck
        from forebody_pickup_bind import validate as pickup_validate
        pickup_validate(root,deck)
    if 'cheek' in deck:
        assert code=='MAC-26' and 'noseFilm' in deck
        from forebody_mac_return import validate as cheek_validate
        cheek_validate(root,deck)
    return deck


def installed(root,code,deck=None):
    data=signals(root,code)
    if deck is None:deck=surface_deck(root,code)
    assert code==deck['code']
    data['base']=data['installed']
    fingerprints=[data['base'],deck['sha256'],digest(Path(__file__)),
                  digest(SOURCE/'forebody_outfit.py'),digest(SOURCE/'track_studio.py'),
                  digest(SOURCE/'forebody_vent_seats.py'),digest(SOURCE/'track_amr_kit.py')]
    # The race assembly remains the default. The Bahrain structure print
    # uses the removable intake kit when present in the local library.
    if code in ('RB22','VF-26'):
        station=root/'Checks'/(code+'-Sakhir.json')
        if station.exists():
            kit=read(station)
            assert kit['code']==code and digest(root/kit['file'])==kit['sha256']
            fingerprints.extend([digest(station),digest(SOURCE/'forebody_sakhir_bind.py')])
            data['sakhir']=kit['sha256']
    data['installed']=sha256(''.join(fingerprints).encode('ascii')).hexdigest()
    return data


def replace(collection,assignments,label):
    """These are temporary mobile cameras. The linked masters stay intact."""
    import bpy
    for old,new in assignments.items():
        assert old.library is None and not old.children and old!=new
        groups=list(old.users_collection)
        assert groups
        oldname=old.name
        old.name='Detached / '+label
        for g in groups:
            g.objects.link(new)
            g.objects.unlink(old)
        new.name=oldname
        assert new.name==oldname and not old.users_collection


def reference(root,code,deck,reg):
    import bpy
    import forebody_cockpit_bind as s
    names=[s.marker(code,row['id'])for row in reg['jobs']]
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False)as (src,dst):
        assert all(name in src.objects for name in names)
        dst.objects=names
    pool={ob[s.TAG]:ob for ob in dst.objects}
    assert len(pool)==len(names)
    lids={}
    if 'silver' in deck:
        for item in deck['silver']['mantle']['jobs'][:2]:
            i=item['id']
            assert pool[i]['Engine cover registration']==item['net']
            assert pool[i]['Facets']==item['triangles']
            lids[i]=item['exact']
    if code=='MCL40' and 'trim' in deck:
        lids={p['id']:p['exact']for p in deck['trim']['sill']['jobs']
              if p['part']=='Cockpit shoulder rail'}
        assert len(lids)==2
    if 'tip'in deck:
        for item in deck['tip']['brow']['jobs']:
            i=item['id']
            assert i not in lids and pool[i].data['Arch junction']==deck['tip']['brow']['source']
            if item['part']=='Halo fairing' and 'fairing' in deck:
                packet=deck['fairing']['packet']
                item,=packet['jobs']
                assert pool[i].data['Fairing entry']==packet['source']
                assert item['id']==i and item['triangles']==pool[i]['Facets']
            lids[i]=item['exact']
    for row in reg['jobs']:
        obj=pool[row['id']]
        assert obj.library and not obj.users_collection and obj.hide_render
        assert obj['Facets']==len(obj.data.polygons) and row['part']==obj['Part']
        assert abs(obj['Enclosed (mm3)']/lids.get(row['id'],row['volume'])-1.)<.0000021
    assert all(not lib.is_missing for lib in bpy.data.libraries)
    return pool


def shoulders(scene,root,code,view,reg,pool):
    """Present the same datum and Boolean clearances to the mobile camera.

    The compact glTF has post-Boolean parts. The close-up needs both sides
    of the new machined pocket, so reinstate the uncut master and its exact
    cutter stack before binding. Use the lens-specific and test liveries.
    """
    import bpy
    import forebody_cockpit_bind as s
    cuts={p['spans'][0]['id']:p for p in reg['panels']if p['spans'][0].get('detached')}
    if not cuts:return set()
    assert code in ('AMR26','MCL40')and len(cuts)==2
    before=lens_file(root,code)
    source=before['scenes']['1']['name']
    with bpy.data.libraries.load(str(root/before['file']),link=True,relative=False)as (src,dst):
        assert source in src.scenes
        dst.scenes=[source]
    parent=dst.scenes[0]
    assert parent.library and not any(x.is_missing for x in bpy.data.libraries)
    for i,panel in cuts.items():
        start='%04d '%i
        old,=[o for o in parent.objects if o.name.startswith(start)and o.data.uv_layers]
        found=[o for o in scene.objects if o.get('Fitted part','').startswith(start)]
        assert len(found)==2
        lining,=[o for o in found if not o.data.uv_layers]
        paint,=[o for o in found if o.data.uv_layers]
        assert 'Inner lining'in lining.active_material.name
        assert set(paint.users_collection)==set(lining.users_collection)
        assert len(old.material_slots)==2 and 'Inner lining'in old.material_slots[0].material.name
        assert any(m.type=='BOOLEAN'for m in old.modifiers)
        obj=old.copy()
        obj['Fitted part']=paint['Fitted part']
        for k,source in enumerate((lining,paint)):
            obj.material_slots[k].link='OBJECT'
            obj.material_slots[k].material=source.active_material
        obj.active_material_index=1
        replace(scene.collection,{paint:obj},'Shoulder')
        for group in list(lining.users_collection):group.objects.unlink(lining)
        assert not lining.users_collection
    bpy.data.scenes.remove(parent)
    bpy.context.view_layer.update()
    if code!='AMR26'or view!='survey':return set()
    grey=next(q.data.materials[0]for q in pool.values()if q['Part']=='Halo')
    vent={ob[s.TAG]:ob for ob in s.tessellation(root,code,grey,alternate=True)}
    assert set(vent)==set(cuts)
    for k,ob in vent.items():
        assert ob['Part']==pool[k]['Part'] and ob['Facets']!=pool[k]['Facets']
        pool[k]=ob
    scene['Survey fairings']='Bahrain / socketed'
    return {str(row['group'])+'-paint'for row in cuts.values()}


def composed_return(scene,root,code,rule,actual,target):
    """Hash the visible front wing including the separately mounted tunnels.

    The studio uses a single continuous mesh. The camera version trims the
    old tunnel faces with a modifier and carries both new returns in a second
    object. Re-create the studio vertex stream for comparison, without
    touching either object. Check every corner, including split seams.
    """
    import bpy
    import numpy as np
    import forebody_wall_bind as wall
    assert code in ('AMR26','FW48','MCL40','VCARB-03') and rule['name']=='1-0'
    key='mesh' if code=='MCL40' else 'fingerprint'
    assert {k for k in actual if actual[k]!=target[k]}=={key}
    field=wall.field
    stock=wall.endpoint(scene,rule,True)
    sleeve,=[o for o in scene.objects if o.get('Fitted part')=='Front wing • outboard returns']
    assert not sleeve.hide_render and not sleeve.modifiers and stock.modifiers
    assert np.max(abs(np.array(sleeve.matrix_world)-np.array(stock.matrix_world)))<.000002
    cut,=[item for item in signals(root,code)['cuts'] if item['group']==1 and item['type']==0]
    assert len(cut['omit'])==2 and len(stock.data.polygons)==cut['faces']
    bits=np.zeros(cut['faces'],bool)
    for start,stop,ids in cut['omit']:
        assert not bits[start:stop].any() and len(ids)==1
        bits[start:stop]=True
    assert bits.sum()==len(sleeve.data.polygons)
    evaluated=stock.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    assert len(evaluated.polygons)==int((~bits).sum())
    xyz=field.coordinates(stock.data)
    tri=field.indices(stock.data).reshape(-1,3)
    masked=tri[bits].ravel()
    assert not np.intersect1d(masked,rule['ids']).size
    assert not np.intersect1d(masked,tri[~bits]).size
    fitted=field.coordinates(sleeve.data)[field.indices(sleeve.data)]
    xyz[masked]=fitted
    assert np.array_equal(xyz[masked],fitted)
    fingerprint=field.hasharr(xyz)
    print('Combined wing',code,len(masked)//3,fingerprint,flush=True)
    assert fingerprint==target[key]
    return {**actual,key:fingerprint}

def prepare_roundel(scene):
    """Carry the race relief into each photographic scene, once per lens.

    Some launch cameras already have a thin print. Others start from a
    clean chassis. Pigment and lobe weights come from the installed nose
    group. Here we feed only its embossed normal and the clearcoat normal.
    """
    import forebody_badge
    mat,={ob.active_material for ob in scene.objects if 'Original finish'in ob
          and ob.active_material.get('Finish')=='Nose'}
    graph=mat.node_tree
    p,=[n for n in graph.nodes if n.type=='BSDF_PRINCIPLED']
    label='Embossed foil • shoulder and three ridges'
    if not any(n.label==label for n in graph.nodes):
        forebody_badge.silver_badge(graph,p,ink=True)
    die,=[n for n in graph.nodes if n.label==label]
    assert die.type=='BUMP' and die.inputs['Height'].is_linked
    for k in ('Normal','Coat Normal'):
        assert p.inputs[k].links[0].from_node==die
    d=die.inputs['Distance']
    assert not d.is_linked and min(abs(d.default_value-v)for v in (.00013,.00078))<1.e-7
    d.default_value=.00078
    scene['Hand pressed badge']='race foil'

def camera_suffix(scene,root,code,mark,fields,layer):
    """Account for the individually mounted FIA camera parts in the studio.

    The camera lens GLB includes the two housings, shoes, plug and bezel
    at the tail of four chassis primitives. The studio installs them as
    separate objects. The optical glass has its own material in both.
    Prove all seven edited strips, including the carrier index prefixes,
    before allowing the different host face count on the nose insert.
    """
    import numpy as np
    import forebody_datum_bind as fit
    field=fit.field
    assert code=='A526'
    optics=read(root/'Optics.json')[code]
    spec=optics['spec']
    kinds={'mounting shoe':spec['collar'],'streamline housing':spec['housing'],
           'optical bezel':6,'blanking plug':8,'optical glass':23}
    extra={}
    for part in optics['parts']:
        key='0-'+str(kinds[part['name'].removeprefix('Camera 2 ')])
        extra[key]=extra.get(key,0)+part['faces']
    assert extra.pop('0-23')==44 and extra=={'0-0':280,'0-7':136,'0-6':44,'0-8':44}
    cuts={'0-'+str(q['type']):q for q in mark['cuts'] if q['group']==0}
    assert set(cuts)==set(extra) and set(cuts)<=set(fields)
    targets=layer['groups']['1']['charts']
    saved={}
    for key,n in extra.items():
        q,rule=cuts[key],fields[key]
        mesh=fit.carrier(scene,rule,False).data
        v,f=rule['dims']
        assert [q['verts'],q['faces']]==[v,f]==[len(mesh.vertices),len(mesh.polygons)]
        assert max(b for a,b,ids in q['omit'])<=f-n
        old=field.indices(mesh)
        assert field.hasharr(old)==q['indices']
        assert np.array_equal(old[rule['corners']],rule['oldCorner'])
        revised=old.copy()
        revised[rule['corners']]=rule['newCorner']
        prefix,suffix=revised[:-3*n],revised[-3*n:]
        assert max(rule['corners'])<len(prefix)
        assert field.hasharr(prefix)==targets[key]['wiring']
        assert np.array_equal(suffix,old[-3*n:])
        ids=np.unique(suffix)
        assert prefix.max()<ids.min() and not np.intersect1d(ids,rule['ids']).size
        assert np.array_equal(ids,np.arange(ids.min(),v))
        points=field.coordinates(mesh)[ids]
        assert np.isfinite(points).all()
        # Protect the separate trailing camera assembly in chassis space.
        assert abs(points[:,0]+1.869).max()<.052 and abs(points[:,2]-.469).max()<.022
        assert abs(points[:,1]).min()>.134 and abs(points[:,1]).max()<.263
        saved[key]=(revised,ids,points,n)
    return saved


def verify_camera_suffix(scene,fields,layer,saved,seated,report):
    import numpy as np
    import forebody_datum_bind as fit
    expected=layer['groups']['1']
    assert set(seated)==set(expected)=={'charts','joints'}
    assert set(seated['charts'])==set(expected['charts'])==set(fields)
    for key,item in seated['charts'].items():
        proof=expected['charts'][key]
        if key not in saved:
            assert item==proof
            continue
        faces,ids,points,n=saved[key]
        obj=fit.carrier(scene,fields[key],True)
        assert np.array_equal(fit.field.indices(obj.data),faces)
        assert np.array_equal(fit.field.coordinates(obj.data)[ids],points)
        assert item==dict(proof,wiring=fit.field.hasharr(faces))
    # Only the 0-0 twill panel is also a carrier of a new joint. Its
    # node stack retains precisely the two complete outboard housings.
    camera,=[str(t['id']) for t in layer['packet']['jobs'] if t['part']=='Nose camera']
    prefix=expected['joints'][camera]
    assert report['0-0']['facets']==prefix+saved['0-0'][3]
    assert seated['joints']=={**expected['joints'],camera:report['0-0']['facets']}
    print('A526 camera suffix verified', {k:v[3] for k,v in saved.items()},flush=True)


def refine(scene,root,code,view,mark,deck):
    import bpy
    import forebody_cockpit_bind as s
    import forebody_cap_field as cap
    import forebody_front_field as field
    import forebody_enamel as enamel
    assert scene['Display model']==mark['base']
    work=Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    history=work/'checks'/(code+'-Register.json')
    assert digest(history)==deck['sources']['register']
    reg=read(history)
    assert code==reg['code']
    pool=reference(root,code,deck,reg)
    drift=cap.increment(root,code)
    assert deck['selection']==drift['digest']
    for q in cap.on_car(scene,drift).values():
        ob=field.find(scene,q)
        prev=ob.data
        field.attach(ob,field.shape(prev,q))
        field.check(ob,q)
        if not prev.library and not prev.users:bpy.data.meshes.remove(prev)
    bpy.context.view_layer.update()
    variant=shoulders(scene,root,code,view,reg,pool)
    s.match(scene,reg,pool,replace)
    if not view.startswith('mix'):
        enamel.apply(scene,code,replace)
        assert scene['Panel lacquer']==deck['sources']['scripts']['forebody_enamel.py']
        if 'registerFilm' in deck:
            import forebody_stencil as detail
            assert detail.identity()==deck['registerFilm']['recipe']
            applied=detail.apply(scene,code)
            assert applied==deck['registerFilm']['groups']['1'],(code,view,applied)
    if 'rail' in deck:
        import forebody_wake_bind as vanes
        anchors=vanes.reference(root,deck)
        vanes.mount(scene,deck['rail']['plan'],anchors,replace)
        if not view.startswith('mix'):vanes.printing(scene,[])
    if 'trim' in deck:
        import forebody_liner_bind as lining
        import forebody_sill_bind as saddle
        import forebody_bridge as arch
        trim=deck['trim']
        dress=not view.startswith('mix')
        seats=lining.reference(root,deck)
        body=lining.mount(scene,trim['plan'],seats,replace)
        rims=saddle.reference(root,deck)
        lip=saddle.install(scene,trim['sill'],rims,film=dress,local=False)
        assert set(body)==set(trim['groups']['1']['inlay'])
        assert lip==trim['groups']['1']['saddle']
        if dress:
            assert trim['recipe']==arch.signature()
            assert arch.mount(scene,code,{})==trim['groups']['1']['marks']
    report=s.evaluate(scene)
    approved=(deck['datum']['packet']['previousSeats'] if 'datum' in deck else deck['scenes']['1']['seats'])
    service_rails={}
    if code=='VCARB-03' and 'service' in deck:
        # The removable shoulder shells are still the pre-cut parts at this
        # stage. Pin both states to the STEP receipt and recheck after linking.
        service_rails={str(q['group'])+'-paint':q
                       for q in deck['service']['packet']['jobs'] if q['replace']}
        assert set(service_rails)=={'3-paint','4-paint'}
        approved=approved.copy()
        for key,job in service_rails.items():
            assert approved[key]['inserted']==job['triangles']
            assert report[key]['inserted']==job['previous']
            approved[key]=dict(approved[key],inserted=job['previous'])
    assert set(report)==set(approved)
    for key,item in report.items():
        assert item['custom'] and (key in variant or item['inserted']==approved[key]['inserted'])
    for q in cap.on_car(scene,drift,True).values():field.check(field.find(scene,q,True),q)
    if 'tip'in deck:
        rec=deck['tip']
        import forebody_reflector_bind as optics
        check=optics.apply(scene,replace)
        proof=rec['groups']['1']['glass']
        assert all(check[k]==proof[k]for k in ('shader','base','metal','roughness'))
        import forebody_cowl_bind as cowl
        if 'apron' in deck:
            layer=deck['apron']
            plan=layer['packet']
            source=dict(tip={'cowl':plan},code=code,file=deck['file'])
            frame=cowl.shared_meshes(root,source,'cowl',cowl.STAMP,lambda c,i:f'{c} / low return / {i}',2)
            assert cowl.mount(scene,plan,frame,paint=not view.startswith('mix'))==layer['groups']['1']
        else:
            frame=cowl.library(root,deck)
            assert cowl.mount(scene,rec['cowl'],frame,paint=not view.startswith('mix'))==rec['groups']['1']['cowl']
        import forebody_under_bind as underside
        cover=underside.library(root,deck)
        assert underside.mount(scene,rec['under'],cover)==rec['groups']['1']['under']
        if rec['screen']:
            import forebody_screen_bind as grille
            bars=grille.library(root,deck)
            assert grille.mount(scene,rec['screen'],bars,replace)==rec['groups']['1']['screen']
        if rec['plan']:
            import forebody_stays_bind as stays
            record,x=stays.packet(root)
            assert record==rec['plan']
            surface=stays.mount(scene,record,x,replace)
            assert set(surface)=={'683','1617'}
        if not view.startswith('mix'):
            import forebody_nose_finish as film
            import forebody_brow_paint as wrap
            assert wrap.apply(scene,code)==rec['groups']['1']['imprint']
            result=film.apply(scene,code,root)
            assert result==rec['groups']['1']['dye']
            if 'scriptLine'in deck:
                import forebody_script_bind as line
                assert line.install(scene)==deck['scriptLine']['groups']['1']
    if 'wall' in deck:
        import forebody_wall_bind as wall
        layer=deck['wall']
        assert layer['authors']==wall.authors()
        plan=layer['packet']
        fields,_=wall.installed(root,code,plan,[])
        checked=wall.install(scene,fields,replace)
        target=layer['groups']['1']
        if '1-0'in checked:
            checked['1-0']=composed_return(scene,root,code,fields['1-0'],checked['1-0'],target['surfaces']['1-0'])
        assert checked==target['surfaces'],(code,view,checked)
        if code=='VF-26':
            caps=wall.fin.linked(root,deck)
            assert wall.fin.covers(scene,plan['covers'],caps)==target['caps']
        if not view.startswith('mix'):
            import forebody_wall_coat as coat
            if code=='W17':prepare_roundel(scene)
            measured=coat.apply(scene,code,True,root=root)
            assert measured==target['enamel']==coat.apply(scene,code,root=root)
        scene[wall.TAG]=plan['source']
    if 'datum' in deck:
        import forebody_datum_bind as fit
        layer=deck['datum']
        plan=layer['packet']
        masters=fit.anchors(root,deck)
        fields=fit.terms(root/'A526-DatumPatch.npz',plan)
        suffix=camera_suffix(scene,root,code,mark,fields,layer)
        seated=fit.mount(scene,plan,masters,fields,replace)
        fitted=s.evaluate(scene)
        verify_camera_suffix(scene,fields,layer,suffix,seated,fitted)
        assert set(fitted)==set(report)
        for key,item in fitted.items():
            assert item['custom'] and (key in variant or item['inserted']==deck['scenes']['1']['seats'][key]['inserted'])
    if 'bridge' in deck:
        import forebody_bridge_bind as saddle
        layer=deck['bridge']
        rules=saddle.terms(root,layer['packet'])
        attached=saddle.painted(scene,rules,replace)
        target=layer['groups']['1']
        attached['1-0']=composed_return(scene,root,code,rules['1-0'],attached['1-0'],target['1-0'])
        assert attached==target,(code,view,attached)
        scene[saddle.TAG]=layer['packet']['source']
    if 'board' in deck:
        import forebody_board_bind as ends
        layer=deck['board']
        section=layer['packet']
        vanes=ends.reference(root,deck)
        ends.apply(scene,section,vanes,replace)
        assert ends.examine(scene,section)==layer['groups']['1'],(code,view)
    if 'silver' in deck:
        import forebody_mantle_bind as mantle
        dress=not view.startswith('mix')
        mantle.linked(scene,root,deck,replace,dress)
        if dress:
            import forebody_silver_paint as silver
            assert silver.apply(scene,code)==deck['silver']['groups']['1'],(code,view)
    if 'keyline' in deck and not view.startswith('mix'):
        if code=='VF-26':
            import forebody_vf_paint as detail
        else:
            assert code=='RB22'
            import forebody_rb_paint as detail
        assert detail.apply(scene,code)==deck['keyline']['groups']['1'],(code,view)
    if 'inlet' in deck:
        import forebody_inlet_bind as duct
        duct.install(scene,root,deck,replace)
    if 'register' in deck and not view.startswith('mix'):
        from forebody_rb_register import apply as register_film
        assert register_film(scene)==deck['register']['groups']['1']
    if 'fixture' in deck:
        import forebody_fixture_bind as fixture
        if code=='VCARB-03':
            # The two outboard returns are independent objects in the
            # gallery. Check their corners as well as the two pylons.
            layer=deck['fixture']
            rules=fixture.fields(root,layer['packet'])
            fixture.apply(scene,rules,replace,{})
            actual=fixture.inspect(scene,rules)
            expected=layer['groups']['1']
            actual['1-0']=composed_return(scene,root,code,rules['1-0'],actual['1-0'],expected['1-0'])
            assert actual==expected,(code,view,actual)
        else:
            fixture.install(scene,root,deck,replace)
    if 'cameraFinish' in deck:
        from forebody_tcam_band import linked as fit_band
        fit_band(scene,root,deck)
    if 'service' in deck:
        from forebody_service_bind import linked as service_kit
        service_kit(scene,root,deck)
        if service_rails:
            finished=s.evaluate(scene)
            assert set(finished)==set(report)
            for key,job in service_rails.items():
                assert finished[key]['custom'] and finished[key]['inserted']==job['triangles']
    if 'noseFilm' in deck and not view.startswith('mix'):
        from forebody_nose_film import linked as nose_film
        nose_film(scene,root,deck)
    if 'cheek' in deck and not view.startswith('mix'):
        from forebody_mac_return import linked as asymmetric
        asymmetric(scene,root,deck)
    if 'duct' in deck:
        from forebody_throat_bind import linked as throat
        throat(scene,root,deck,replace)
    if 'chin' in deck:
        from forebody_chin_bind import install as fit_tip
        fit_tip(scene,root,deck,replace)
    if 'web' in deck:
        from forebody_web_bind import install as fit_mount
        fit_mount(scene,root,deck,replace)
    if 'spoon' in deck:
        from forebody_spoon_bind import install as fit_plane
        fit_plane(scene,root,deck,replace)
    if 'entryLip' in deck and not view.startswith('mix'):
        from forebody_lip_band import linked as outer_lip
        outer_lip(scene,deck,replace)
    if 'induction' in deck:
        if code=='SF-26':
            from forebody_sf_bind import install as shape_arch
        else:
            from forebody_opening_bind import install as shape_arch
        shape_arch(scene,root,deck,replace)
    if 'vanes' in deck:
        from forebody_sf_vane_bind import install as fit_vanes
        fit_vanes(scene,root,deck,replace)
    if 'copper' in deck and not view.startswith('mix'):
        from forebody_copper import linked as fit_copper
        fit_copper(scene,deck,replace)
    if 'studs' in deck:
        from forebody_stud_bind import linked as stud_link
        stud_link(scene,root,deck,replace,not view.startswith('mix'))
    if 'satin' in deck and not view.startswith('mix'):
        from forebody_satin import linked as surface_ply
        surface_ply(scene,deck,replace)
    if 'collar' in deck and not view.startswith('mix'):
        from forebody_collar import linked as fit_foot
        fit_foot(scene,deck,replace)
    if 'flags' in deck:
        from forebody_amr_flag_bind import linked as fit_flags
        fit_flags(scene,root,deck,replace,not view.startswith('mix'))
    if 'span' in deck or 'radius' in deck:
        from forebody_variant_bind import install as install_roll
        install_roll(scene,root,deck,replace)
    if 'radio' in deck:
        from forebody_radio_bind import install as add_deck
        add_deck(scene,root,deck,replace)
    if 'pickup' in deck:
        from forebody_pickup_bind import install as add_arm
        add_arm(scene,root,deck,replace)
    if view=='survey' and 'sakhir' in mark:
        from forebody_sakhir_bind import install
        install(scene,root,code,mark['sakhir'])
    scene['Display model']=mark['installed']
    scene['Body library']=deck['sha256']
    scene['Replaced joints']=len(pool)
    scene['Nose selection']=drift['digest']
    print('Registered',code,view,len(pool),len(report),scene.get('Finish groups','alternate'),flush=True)
    return scene
