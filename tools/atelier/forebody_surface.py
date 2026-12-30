"""Linked 2026 surface edition, one editable file per car.

Link the signed track libraries and preserve all lenses, lights, animation
and atlas UVs. Select one nose skin per car. Reuse the machined Halo
meshes for all exposures and the clay model. Never overwrite a parent.
"""
import os,sys,json
from pathlib import Path
from hashlib import sha256
import bpy,numpy as np
sys.dont_write_bytecode=True
tree=Path(__file__).resolve().parent
args=sys.argv[sys.argv.index('--')+1:]
root,work=map(lambda p:Path(p).resolve(),args[:2])
assert root.name=='Forebody'and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
sys.path[:0]=[str(tree),str(root/'Source')]
import forebody_cockpit_bind as s
import forebody_clay_bind as clay
import forebody_cap_field as cap
import forebody_front_field as field
import forebody_enamel as enamel
import forebody_bahrain as bahrain
import forebody_index as index
import front_edition as edition
from forebody_front_field import read,digest,hasharr,coordinates,indices
from studio import link,proxy,show,save_staged,set_screen
from assemble import replace
from track_library import vehicle

CHECKS=root/'Checks'
SCRIPTS=('forebody_surface.py','forebody_cap_field.py','forebody_clay_bind.py','forebody_enamel.py',
         'forebody_join_seats.py','forebody_cockpit_bind.py','forebody_registration.py','forebody_front_field.py',
         'forebody_cad_print.py','forebody_bahrain.py','track_r26_kit.py','forebody_clay_sections.py','forebody_cap_profiles.json','ForebodyPrint.png','NosePrint.png','CircuitPrint.png','impressions.json')
CAPS=read(tree/'forebody_cap_profiles.json')
def path(code):return root/(code+'-Surface.blend')
def receipt(code):return CHECKS/(code+'-Surface.json')
def packet(code):return work/'profile'/(code+'-cap-white.npz')
def register(code):return work/'checks'/(code+'-Register.json')
def title(code,n):return edition.title(code,n)


def inventory(code):
    info=index.lens_file(root,code)
    reg=read(register(code))
    assert reg['code']==code and reg['process']==digest(tree/'forebody_registration.py')
    parts=read(CHECKS/'Halo.json')
    assert parts['file']=='Halo.blend'
    refs=[root/doc['file']for doc in (info,parts,edition.workbench())]
    for q in reg['source']:
        manifest=CHECKS/q
        box=read(manifest)
        assert digest(manifest)==reg['source'][q]
        assert digest(root/box['file'])==box['sha256']
        refs.extend([manifest,root/box['file']])
    guide=None;nose=None
    if code in CAPS:
        note=CHECKS/(code+'-Cap.json')
        nose=read(note)
        assert nose['plan']==CAPS[code] and nose['step']['items'][0]['baseline']==CAPS[code]['parent']
        refs.extend([note,root/nose['step']['file'],root/nose['display']['file']])
        guide=cap.increment(root,code)
    else:assert code in ('SF-26','VCARB-03')
    files={p.relative_to(root).as_posix():digest(p)for p in refs}
    for doc in (info,parts,edition.workbench()):assert files[doc['file']]==doc['sha256']
    sources=dict(files=files,register=digest(register(code)),scripts={k:digest(tree/k)for k in SCRIPTS},
                 studio=digest(root/'Source/front_edition.py'))
    if code=='R26':sources['bahrain']=digest(bahrain.donor(root))
    return info,reg,guide,nose,sources


def exposure(code,deck,i):
    cards=deck.get('scenes',deck.get('cars'))
    if i==5 and '5'not in cards:
        return link(root/edition.workbench()['file'],code+' • Atelier')
    return link(root/deck['file'],cards[str(i)]['name'])


def apply_shell(sc,code,guide,nose,reuse,blank):
    if not guide:return {}
    if blank:
        job,=nose['step']['items']
        prev=clay.component(sc,job)
        sample=read(work/'checks'/(code+'-Clay-sample.json'))
        assert sample['script']==digest(tree/'forebody_clay_sections.py') and sample['code']==code
        assert sample['travel']==25 and job['net']==sample['net'] and sample['packet']==digest(packet(code))
        with np.load(packet(code),allow_pickle=False)as z:
            revised=edition.rebuild(prev,job,z)
        swaps={prev:revised}
    else:
        swaps=edition.painted(sc,cap.on_car(sc,guide),reuse)
    replace(sc.collection,swaps,'Section')
    bpy.context.view_layer.update()
    assert not set(swaps)&set(sc.objects)and set(swaps.values())<=set(sc.objects)
    sc['Nose selection']=guide['digest']
    return swaps


def build(code,deck,reg,guide,nose):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    original=bpy.context.scene
    cache={};coats={}
    pool=s.create(root,reg)
    for i in range(1,6):
        blank=i==5
        prior=exposure(code,deck,i)
        show(prior)
        sc=proxy(prior,code)
        sc.name=title(code,i)
        assert sc.name==title(code,i)
        sc.render.filepath=bpy.path.relpath(str(work/'profile'/'Inspect.png'),start=str(root))
        show(sc)
        print('Fit',code,i,prior.name,flush=True)
        if code=='R26'and i==2:bahrain.prepare(sc,root,replace)
        if blank:sc.frame_set(31)
        apply_shell(sc,code,guide,nose,cache,blank)
        if blank:
            fitted=clay.fit(sc,reg,pool)
            replace(sc.collection,fitted,'Joint')
            show(sc)
            clay.check(sc,reg)
        else:
            fitted=s.match(sc,reg,pool,replace,i==1)
            enamel.apply(sc,code,replace,coats)
            panels={o for o in sc.objects if s.KEY in o or 'Original finish' in o}
            roots=[g for g in sc.collection.children if panels.intersection(g.all_objects)]
            assert panels and roots and all(not g.library for g in roots)
            # On the AMR26 both upper fairings are registered in the
            # running-gear collection. Keep that link and its clearance
            # stack intact, nesting both branches under the vehicle.
            name='Body %s %02d • Vehicle'%(code,i)
            if len(roots)==1:
                driver=roots[0]
                driver.name=name
            else:
                driver=bpy.data.collections.new(name)
                sc.collection.children.link(driver)
                for g in roots:
                    driver.children.link(g)
                    sc.collection.children.unlink(g)
            assert panels.issubset(driver.all_objects)
            assert driver.name.endswith(' • Vehicle')
            show(sc)
            s.evaluate(sc,True)
        # Workshop opens on the carbon return at 29. The other four clay
        # parents open on the nose bearing at 31. The marker, not the
        # frame left selected in the parent, defines the active lens.
        if blank:
            def cameras(scene):
                return {m.frame:m.camera for m in scene.timeline_markers if m.camera}
            expected=cameras(prior)
            assert cameras(sc)==expected and sc.frame_current==31 and sc.camera==expected[31]
        else:assert sc.camera==prior.camera
        assert len(sc.objects)==len(prior.objects)
        sc['Source file']=deck['file'] if not blank or 'scenes'in deck else edition.workbench()['file']
        sc['Source exposure']=prior.name
        sc['Joint reference']=digest(register(code))
        sc['工序']='01 赛道侧照，02 斜前，03 侧光，04 车尾，05 装配白模。白模 1–25 主动翼，26–28 后桥，29–32 车头与整车。'
        bpy.data.scenes.remove(prior)
        print('Mounted',sc.name,len(sc.objects),len(fitted),flush=True)
    show(bpy.data.scenes[title(code,1)])
    bpy.data.scenes.remove(original)
    set_screen(bpy.context.scene)


def inspect(code,reg,guide,nose):
    assert all(not lib.is_missing for lib in bpy.data.libraries)
    assert len([sc for sc in bpy.data.scenes if not sc.library])==5
    pool={o[s.TAG]:o for o in bpy.data.objects if not o.library and s.TAG in o}
    assert set(pool)=={r['id']for r in reg['jobs']}
    assert all(not ob.users_collection and ob.users and ob.hide_render for ob in pool.values())
    checks={}
    for i in range(1,6):
        sc=bpy.data.scenes[title(code,i)]
        show(sc)
        assert not sc.library and sc['Joint reference']==digest(register(code))
        assert sc.camera and not sc.camera.is_missing
        assert not any(o.is_missing or (o.data and o.data.is_missing)for o in sc.objects)
        if guide:assert sc['Nose selection']==guide['digest']
        rows=dict(name=sc.name,source=sc['Source exposure'],objects=len(sc.objects))
        if i==5:
            assert sc.frame_end==32 and len(sc.timeline_markers)>=7
            assert sc.camera==next(m.camera for m in sc.timeline_markers if m.frame==31 and m.camera)
            rows['clay']=clay.check(sc,reg)
            if guide:
                job,=nose['step']['items']
                ob=clay.component(sc,job)
                assert ob.visible_get() and not ob.library and not ob.data.library
                assert ob['Net digest']==job['net'] and ob['Measurement']==hasharr(coordinates(ob.data))
                assert ob['Loops']==hasharr(indices(ob.data))
                rows['shell']=edition.normals(ob.data)
            for n in (1,13,25,26,28,29,30,31,32):
                sc.frame_set(n)
                assert sc.camera and not sc.camera.is_missing
            sc.frame_set(31)
        else:
            assert all(m.scene==sc for m in sc.compositing_node_group.nodes if m.type=='R_LAYERS')
            assert sc['Panel lacquer']==enamel.identity()
            rows['seats']=s.evaluate(sc)
            assert all(row['custom']for row in rows['seats'].values())
            fleet=set(vehicle(sc))
            assert all(o in fleet for o in sc.objects if s.KEY in o)
            graph=bpy.context.evaluated_depsgraph_get()
            found={}
            for ob in sc.objects:
                if 'Original finish' not in ob:continue
                assert ob in fleet and ob.visible_get() and not ob.library
                ev=ob.evaluated_get(graph)
                m=ob.active_material
                assert ev.active_material and ev.active_material.original==m.original,(
                    ob.name,ev.active_material,ev.active_material.original if ev.active_material else None,m)
                assert m['Substrate']==ob['Original finish'],(ob.name,m['Substrate'],ob['Original finish'])
                key=m['Finish']
                found[key]=found.get(key,0)+1
                assert any(n.type=='GROUP'and n.label=='Paddock • '+key+' / '+code for n in m.node_tree.nodes)
            assert found==json.loads(sc['Finish groups'])
            rows['paint']=found
            if code=='R26' and i==2:rows['clamshells']=bahrain.verify(sc,root)
            if guide:
                rows['skin']={}
                for key,panel in cap.on_car(sc,guide,True).items():
                    ob=field.find(sc,panel,True)
                    assert not ob.library and ob in fleet and ob.visible_get()
                    rows['skin'][key]=field.check(ob,panel)
        checks[str(i)]=rows
        print('Inspected',sc.name,len(sc.objects),flush=True)
    show(bpy.data.scenes[title(code,1)])
    return checks


def relative():
    for lib in bpy.data.libraries:
        if lib.parent:continue
        p=Path(bpy.path.abspath(lib.filepath)).resolve()
        assert p.is_file() and root.parent in p.parents,(lib.name,p)
        lib.filepath=bpy.path.relpath(str(p),start=str(root))
    for im in bpy.data.images:
        if im.library or im.source!='FILE' or not im.filepath:continue
        p=Path(bpy.path.abspath(im.filepath)).resolve()
        assert p.is_file(),(im.name,p)
        im.filepath=bpy.path.relpath(str(p),start=str(root))


def run(mode,code):
    info,reg,guide,nose,sign=inventory(code)
    stamp=receipt(code)
    dest=path(code)
    if mode=='clay':
        bpy.ops.wm.read_factory_settings(use_empty=True)
        pool=s.create(root,reg)
        prior=exposure(code,info,5)
        show(prior)
        sc=proxy(prior,code)
        show(sc)
        sc.frame_set(31)
        apply_shell(sc,code,guide,nose,{},True)
        fitted=clay.fit(sc,reg,pool)
        replace(sc.collection,fitted,'Joint')
        show(sc)
        print('Clay mounted',clay.check(sc,reg),flush=True)
        return
    if mode=='verify':
        record=read(stamp)
        assert digest(dest)==record['sha256'] and record['sources']==sign
        bpy.ops.wm.open_mainfile(filepath=str(dest),load_ui=False,use_scripts=False)
        assert inspect(code,reg,guide,nose)==record['scenes']
        print('Reconfirmed',dest.name,flush=True)
        return
    stage=root/('.'+code+'-Surface.pending.blend')
    note=stamp.with_suffix('.pending')
    assert not any(p.exists()or p.is_symlink()for p in (stage,note,stamp,dest))
    try:
        build(code,info,reg,guide,nose)
        records=inspect(code,reg,guide,nose)
        if mode=='fit':return
        for _ in range(3):
            relative()
            save_staged(stage)
            bpy.ops.wm.open_mainfile(filepath=str(stage),load_ui=False,use_scripts=False)
            if all(l.filepath.startswith('//')for l in bpy.data.libraries if not l.parent):break
        else:raise ValueError('Library path changed')
        restored=inspect(code,reg,guide,nose)
        assert restored==records,(code,restored.keys(),records.keys())
        assert sign==inventory(code)[-1]
        print('Reopened',code,stage.stat().st_size,flush=True)
        if mode=='publish':
            record=dict(code=code,file=dest.name,sha256=digest(stage),sources=sign,scenes=restored,
                        packet=digest(packet(code))if guide else None,selection=guide['digest']if guide else None,
                        profile=enamel.PROFILES[code],arch=enamel.ARCH[code])
            with note.open('x',encoding='utf8')as fp:json.dump(record,fp,ensure_ascii=False,allow_nan=False,indent=1)
            stage.rename(dest)
            note.rename(stamp)
            if guide:
                tmp=packet(code)
                assert tmp.parent==work/'profile'and tmp.is_file()and not tmp.is_symlink()and digest(tmp)==record['packet']
                tmp.unlink()
    finally:
        for p,parent in ((stage,root),(note,CHECKS)):
            if p.parent==parent and p.is_file()and not p.is_symlink():p.unlink()


if __name__=='__main__':
    mode=args[2]
    assert __debug__ and mode in ('fit','test','publish','verify','clay')
    for code in args[3:]:
        assert code in enamel.PROFILES
        run(mode,code)
