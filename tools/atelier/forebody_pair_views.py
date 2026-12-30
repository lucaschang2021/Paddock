"""Render paired clay exposures from the registered, editable libraries.

A single physical rig is reused in both halves of each shot. The deck and
its parent stay untouched. Expose the whole joint before isolating one
part for reflected lines and an actual tessellation view.
"""
from pathlib import Path
import os,sys,json,subprocess
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
import forebody_surface as ed
from forebody_surface import root,work,read,digest,index,show,exposure,register
from forebody_installation import surface_deck
from forebody_front_field import coordinates
from white_build import set_device
from gauges import VIEWS,inspection,stripe,wire

def rig(blank,code,shift):
    # Survey the unchanged parent. Use its centre for BOTH exposures.
    show(blank)
    blank.frame_set(1)
    def shape(label):
        ob,=[o for o in blank.objects if o.get('Part')==label]
        p=coordinates(ob.data)
        m=np.asarray(ob.matrix_world)
        q=(p@m[:3,:3].T)+m[:3,3]-[shift,0.,0.]
        return q
    tip=shape('Survival cell and nose')
    leg=shape('Halo post')
    x=tip[:,0].min()
    assert -3.1<x<-2.55
    ring=tip[tip[:,0]<x+.058]
    nose=(x+.119,0.,float((ring[:,2].min()+ring[:,2].max())*.5+.024))
    lower=leg[leg[:,2]<leg[:,2].min()+.044]
    foot=(float(np.mean(lower[:,0])),0.,float(leg[:,2].min()+.068))
    shoulder=(float(np.median(leg[:,0]))-.026,0.,float(.5*(leg[:,2].min()+leg[:,2].max())))
    bridge=(float(foot[0]-.225),0.,float(foot[2]-.071))
    return {
        'Keel':(nose,(-.47,1.,.26),.545,'Bridge','assembly'),
        'Seat':(foot,(-.63,1.,.47),.481,'Foot','assembly'),
        'Mouth':(nose,(-.79,1.,.46),.447,'Zebra','Survival cell and nose'),
        'Arc':(shoulder,(-.64,1.,.27),.485,'Zebra','Halo post'),
        'Grid':(nose,(-.79,1.,.46),.447,'Wire','Survival cell and nose'),
        'Pillar':(shoulder,(-.64,1.,.27),.485,'Wire','Halo post'),
        'Deck':(bridge,(-.4,1.,.38),1.220,'Bridge','section'),
        'Heel':((-.089,.296,.719),(-.19,1.,.154),.702,'Foot','saddle'),
        'Flow':((-.089,.296,.719),(-.19,1.,.154),.702,'Zebra','saddle')
    }

def lamp_state(scene):
    def pose(o):return np.round(np.asarray(o.matrix_world).ravel(),7).tolist()
    lights=sorted([(pose(o),list(o.data.color),o.data.shape,o.data.energy,o.data.size,o.data.size_y)
                   for o in scene.objects if o.type=='LIGHT'])
    cam=scene.camera
    return dict(camera=pose(cam),span=cam.data.ortho_scale,seed=scene.cycles.seed,
                samples=scene.cycles.samples,exposure=scene.view_settings.exposure,
                view=scene.view_settings.view_transform,look=scene.view_settings.look,
                lights=[list(item) for item in lights],width=scene.render.resolution_x,height=scene.render.resolution_y)

def render(code,quality):
    board=Path(__file__).with_name('forebody_pair_board.py')
    new=surface_deck(root,code)
    old=index.lens_file(root,code)
    paths={d['file']:d['sha256'] for d in (new,old,ed.edition.workbench())}
    profile=work/'profile'
    ledger=work/'checks'/(code+'-Continuity.json')
    assert not ledger.is_symlink()
    detail=quality=='print'
    sources=dict(files=paths,program=digest(Path(__file__)),
                 board=digest(board),bank=digest(root/'Source/gauges.py'),
                 registry=digest(register(code)),quality=quality)
    if detail and ledger.is_file():
        info=read(ledger)
        if info['sources']==sources and digest(work/'audit'/info['file'])==info['sha256']:
            print('Current',info['file'],flush=True)
            return
    bpy.ops.wm.open_mainfile(filepath=str(ed.path(code)),load_ui=False,use_scripts=False)
    base=bpy.data.scenes[ed.title(code,1)]
    after=bpy.data.scenes[ed.title(code,5)]
    before=exposure(code,old,5)
    assert before.library and not after.library
    shift=read(register(code))['shift']
    views=rig(before,code,shift)
    if quality=='test':views={k:v for k,v in views.items()if k in ('Keel','Seat','Mouth','Arc','Pillar','Deck','Heel','Flow')}
    captures={}
    for index_,(key,(target,axis,span,style,selection))in enumerate(views.items(),1):
        VIEWS[style]=(target,axis,span,.5)
        w=1536 if detail else 672
        samples=48 if detail else 6
        if selection=='section':w=2048 if detail else 812
        sc=inspection(base,code,style,index_,width=w,spp=samples)
        def clear():
            for obj in list(sc.objects):
                if obj.type=='MESH':
                    assert not obj.library
                    bpy.data.objects.remove(obj,do_unlink=True)
        clear()
        if style in ('Wire','Zebra'):
            # Override at render time. Some nodes explicitly retain
            # the gypsum liner from the original part as slot 2.
            mat=wire() if style=='Wire' else stripe()
            for n in mat.node_tree.nodes:
                if n.type=='WIREFRAME':n.inputs[0].default_value=.68
            sc.view_layers[0].material_override=mat
        set_device(sc,'OPTIX')
        count=[]
        rec=dict(views=[])
        previous=None
        for j,blank in enumerate((before,after)):
            show(blank)
            blank.frame_set(1)
            show(blank)
            if selection=='assembly':
                groups=(0,1) if style=='Bridge'else(0,6)
                parts=[o for o in blank.objects if o.type=='MESH'and not o.hide_render
                       and o.get('Group')in groups]
            elif selection=='section':
                parts=[o for o in blank.objects if o.type=='MESH'and not o.hide_render and
                       o.get('Group') in (0,6)]
            elif selection=='saddle':
                parts=[o for o in blank.objects if o.type=='MESH'and not o.hide_render and
                       (o.get('Group')in (0,6)or o.get('Part')in ('Cockpit shoulder rail','AMR26 raised shoulder'))]
                assert len([o for o in parts if o.get('Part')in ('Cockpit shoulder rail','AMR26 raised shoulder')])==2
            else:
                parts=[o for o in blank.objects if o.get('Part')==selection]
            assert len(parts)>2 if selection in ('section','assembly','saddle')else len(parts)==1
            # Count only the specific additions visible to this inspection.
            # Bridge/assembly uses groups 0 and 1. The other composites
            # mix the chassis (0) with the complete arch (6).
            assembly=selection in ('assembly','section','saddle')
            arch=assembly and not (selection=='assembly'and style=='Bridge')
            issued=j and arch
            nose=j and assembly and code=='R26'
            required={'Halo sill fairing':2 if issued and code!='AMR26'else 0,
                      'Halo front return':2 if issued and 'tip'in new else 0,
                      'Halo underside housing':1 if issued and 'tip'in new else 0,
                      'Nose grille blade':(5 if nose and 'tip'in new else 4)if assembly and code=='R26'else 0}
            # Only the front-wing inspection includes the two additional
            # side-vane covers. Match their STEP identities, seat, bounds,
            # shading and triangle counts before changing the part delta.
            covers=j and key=='Keel' and code=='VF-26' and 'wall' in new
            required['Vane crown fairing']=2 if covers else 0
            if covers:
                import forebody_flick_bind as fin
                plan=new['wall']['packet']['covers']
                assert fin.covers(blank,plan,blank=True)==new['wall']['groups']['5']['caps']
                assert {o[fin.MARK] for o in parts if fin.MARK in o}=={q['id']for q in plan['jobs']}
            for name,expected in required.items():
                found=sum(o.get('Part')==name for o in parts)
                assert found==expected,(code,key,j,name,found,expected)
            extra=sum(required.values())-(4 if assembly and code=='R26'else 0)
            # Mirror the blank scene's physical frame and rolled edges.
            for ob in parts:
                q=ob.copy()
                q.animation_data_clear()
                m=ob.matrix_world.copy()
                q.parent=None
                m.translation.x-=shift
                q.matrix_world=m
                sc.collection.objects.link(q)
            show(sc)
            shot=lamp_state(sc)
            if j:
                assert shot==previous,(code,key,'camera or lighting changed')
                assert count[0]+extra==len(parts),(code,key,count[0],extra,len(parts))
            else:previous=shot
            count.append(len(parts))
            print('Study',code,key,j,len(parts),shot['samples'],flush=True)
            out=profile/('Mould-'+str(j)+'-'+key+'.png')
            note=out.with_suffix('.json')
            assert not out.is_symlink()and not note.is_symlink()
            signature=dict(model=code,stage=j,name=key,sources=sources,shot=shot)
            if out.is_file():
                assert note.is_file()and digest(out)==read(note)['image']
            oldtag=read(note)if out.is_file()else None
            if oldtag is None or oldtag['identity']!=signature:
                sc.render.filepath=str(out)
                sc.render.use_persistent_data=False
                bpy.ops.render.render(write_still=True,scene=sc.name)
                assert out.stat().st_size>5000
                note.write_text(json.dumps(dict(identity=signature,image=digest(out))),encoding='utf8')
            rec['views'].append(dict(file=out.name,sha256=digest(out)))
            clear()
        show(base)
        rec.update(studio=previous,parts=count[0],installed=count[1])
        captures[key]=rec
        bpy.data.scenes.remove(sc)
    tmp=(work/'checks'/'Mould.pending.json')
    assert not tmp.is_symlink()
    tmp.write_text(json.dumps(dict(sources=sources,code=code,views=captures)),encoding='utf8')
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(board),str(work),code],check=True)

if __name__=='__main__':
    quality,*codes=ed.args[2:]
    assert __debug__ and quality in ('test','print')
    for c in codes:render(c,quality)
