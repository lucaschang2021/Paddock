"""Local material overrides for the exhibition post-fit book.

The three approved linked libraries are inputs, never destinations. Store one
material per car and link the exact same meshes and print textures. The
production cameras, lights, normal maps and assembly remain unmodified.
"""
from pathlib import Path
import os,json,sys,subprocess,time
import bpy
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import forebody_planform_studio as st
import forebody_planform_lacquer as art
from forebody_surface import root,work,read,link,show,proxy,replace,digest,args,set_screen
from forebody_enamel import TARGET,wire
import forebody_nose_finish as base
from forebody_planform_study import settings
from forebody_planform_camera import check,FRONT,WORDS
from forebody_fairing_camera import record

BOOK=root/'NoseFilm.blend'
LEDGER=root/'Checks/NoseFilm.json'
SOURCE=HERE/'forebody_planform_coat.py'
SHEET=HERE/'forebody_planform_leaf.py'
ID='Display transfer'


def views(c):
    return [str(j)for j in FRONT[c]]+['Side','Shoulder']


def title(c,k):
    return f'{c} / {views(c).index(k)+1:02d} · {WORDS[k]} · 展车漆线'


def spec(c):
    state=st.access(c)
    return dict(code=c,file=state['file'],stamp=state['sha256'],net=state['sources']['net'],
                scripts={f.name:digest(f)for f in (SOURCE,Path(art.__file__),SHEET)},
                print=base.TRANSFER[c])


class Transfer(base.Details):
    def __init__(self,c):
        self.code=c
        super().__init__(c,root)

    def deck(self,c,x,y,h,z,root):
        # This is the source subimage already resident in the studio, not
        # another copy of the atlas. Image V runs up in the Cycles sampler.
        im,=[p for p in bpy.data.images if p.name==base.label(c)]
        assert im.library and not im.is_missing and im['Print SHA']==base.TRANSFER[c]
        assert tuple(im.size)==(2144,608) and digest(root/(c+'-NosePrint.png'))==base.TRANSFER[c]
        self.g.name=c+' / Section registration'
        n=self.xyz(self.node('NewGeometry','Front skin').outputs['Normal'])[2]
        refs={'advance':self.add(x,2.860),'height':h,'span':z,'across':y,'up':n}
        clip={'*':'MULTIPLY','+':'ADD','-':'SUBTRACT','max':'MAXIMUM','min':'MINIMUM'}
        nodes,layers=art.finish(c)
        def lookup(a):return refs[a.key] if isinstance(a,art.Term)else a
        for name,op,items in nodes:
            a,*v=map(lookup,items)
            if op in clip:t=self.calc(clip[op],a,v[0])
            elif op in ('rise','fall'):
                lo,hi=v
                assert lo<hi
                t=self.ramp(lo,hi,a) if op=='rise' else self.ramp(hi,lo,a)
            elif op=='tile':
                p=self.node('CombineXYZ',c+' / Section at print')
                wire(self.g,self.mul(a,1./2.144),p.inputs[0])
                wire(self.g,self.plus(v[0],1./.608,.5),p.inputs[1])
                q=self.node('TexImage',c+' / Original plate',image=im,
                            extension='EXTEND',interpolation='Linear')
                wire(self.g,p.outputs[0],q.inputs[0])
                t=q.outputs['Color']
            elif op in ('r','g','b'):
                # Convert the sampled channel back to a display-referred
                # value only when testing ink membership.
                linear=self.xyz(a)['rgb'.index(op)]
                t=self.calc('POWER',linear,1/2.2)
            elif op=='blend':t=self.mix(a,v[0],v[1],label=c+' / Film')
            else:raise ValueError(op)
            refs[name]=t
        for mask,ink,finish,label in layers:
            self.lay(lookup(mask),lookup(ink),finish,label)


def panel(sc):
    ob,=[ob for ob in sc.objects if ob.get('Profile film') and not ob.hide_render]
    assert ob.data.library and len(ob.material_slots)==1 and ob.active_material.get('Finish')=='Nose'
    return ob


def prepare(sc,c,existing=None):
    old=panel(sc)
    assert old.library and old.active_material.library and ID not in old
    if existing is None:
        ob=old.copy()
        m=old.active_material.copy()
        ob.name=c+' / Registered spine'
        m.name=c+' / Exhibition film'
        b=m.node_tree
        p,=[v for v in b.nodes if v.type=='BSDF_PRINCIPLED']
        group=b.nodes.new('ShaderNodeGroup')
        group.node_tree=Transfer(c).g
        group.label=ID
        group.width=264
        group.location=p.location
        group.use_custom_color=True
        group.color=(.14,.28,.30)
        p.location.x+=380.
        for v in b.nodes:
            if v.type=='OUTPUT_MATERIAL':v.location.x+=380.
        for socket in TARGET:
            dest=p.inputs[socket]
            assert dest.is_linked
            wire(b,dest.links[0].from_socket,group.inputs[socket])
            wire(b,group.outputs[socket],dest)
        ob.material_slots[0].link='OBJECT'
        ob.material_slots[0].material=m
        ob[ID]=digest(Path(art.__file__))
        m[ID]=base.TRANSFER[c]
    else:ob=existing
    assert ob.data==old.data and ob.matrix_world==old.matrix_world
    assert ob.active_material!=old.active_material and ob.data.materials[0]==old.data.materials[0]
    replace(sc.collection,{old:ob},c+' · 展车漆线')
    sc[ID]=ob[ID]
    assert panel(sc)==ob
    return ob


def make(c,k,existing=None):
    parent=link(st.paths(c)[0],st.title(c,k,1))
    sc=proxy(parent,c)
    sc.name=title(c,k)
    assert sc.name==title(c,k)
    cam=parent.camera.copy()
    cam.data=parent.camera.data.copy()
    sc.collection.objects.unlink(parent.camera)
    sc.collection.objects.link(cam)
    sc.camera=cam
    show(sc)
    ob=prepare(sc,c,existing)
    show(sc)
    assert check(sc)==read(st.paths(c)[1])['views'][k]['camera']
    assert sc.world==parent.world and len(sc.objects)==len(parent.objects)
    assert {o for o in sc.objects if o.type=='LIGHT'}=={o for o in parent.objects if o.type=='LIGHT'}
    assert not any(o.type=='MESH' and not o.data.library for o in sc.objects)
    assert len(set(sc.objects)-set(parent.objects))==2
    bpy.data.scenes.remove(parent)
    return sc,ob


def inspect():
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    assert not any(not x.library for x in bpy.data.meshes)
    assert len([s for s in bpy.data.scenes if not s.library])==sum(len(views(c))for c in FRONT)
    result={}
    for c in FRONT:
        parent=st.access(c)
        seen=set()
        for k in views(c):
            sc=bpy.data.scenes[title(c,k)]
            show(sc)
            assert not sc.library and not sc.camera.library and sc['Variant']==1 and sc['Pair']==k
            ob=panel(sc)
            seen.add(ob)
            assert all(not o.is_missing and not (o.data and o.data.is_missing)for o in sc.objects)
            assert ob[ID]==sc[ID]==digest(Path(art.__file__))
            assert ob['Profile film']==parent['registry']['source']
            assert ob.active_material[ID]==base.TRANSFER[c] and ob.material_slots[0].link=='OBJECT'
            mat=ob.active_material
            principled,=[i for i in mat.node_tree.nodes if i.type=='BSDF_PRINCIPLED']
            assert all(principled.inputs[j].links[0].from_node.label==ID for j in TARGET)
            assert check(sc)==parent['views'][k]['camera']
            assert len(sc.objects)==parent['views'][k]['objects'][1]
            result[sc.name]=dict(camera=check(sc),objects=len(sc.objects),mesh=ob.data.name)
        assert len(seen)==1
    return result


def book(mode):
    assert mode in ('verify','publish','test')
    prior={c:spec(c)for c in FRONT}
    if mode=='verify' or LEDGER.exists():
        stamp=read(LEDGER)
        assert digest(BOOK)==stamp['sha256'] and stamp['parents']==prior
        bpy.ops.wm.open_mainfile(filepath=str(BOOK),load_ui=False,use_scripts=False)
        assert inspect()==stamp['views']
        print('Reopened film',len(stamp['views']),BOOK.stat().st_size,flush=True)
        return
    tmp=root/'.NoseFilm.pending.blend'
    note=LEDGER.with_suffix('.pending')
    assert all(p.resolve()==p and not p.exists() and not p.is_symlink() for p in (tmp,BOOK,note,LEDGER))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    initial=bpy.context.scene
    for c in FRONT:
        single=None
        for k in views(c):
            sc,single=make(c,k,single)
    bpy.data.scenes.remove(initial)
    expected=inspect()
    first=bpy.data.scenes[title('MAC-26','2')]
    set_screen(first)
    show(first)
    for w in bpy.context.window_manager.windows:
        for area in w.screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_perspective='CAMERA'
                area.spaces.active.overlay.show_overlays=False
    try:
        bpy.context.preferences.filepaths.save_version=0
        for lib in bpy.data.libraries:
            if lib.parent:continue
            path=Path(bpy.path.abspath(lib.filepath)).resolve()
            assert path.is_file() and root.parent in path.parents
            lib.filepath=bpy.path.relpath(str(path),start=str(root))
        assert 'FINISHED'in bpy.ops.wm.save_as_mainfile(filepath=str(tmp),compress=True,relative_remap=False,copy=True)
        assert 30000<tmp.stat().st_size<8*1024**2
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.wm.open_mainfile(filepath=str(tmp),load_ui=False,use_scripts=False)
        assert inspect()==expected
        assert prior=={c:spec(c)for c in FRONT}
        assert all(q.parent or q.filepath.startswith('//')for q in bpy.data.libraries)
        print('Verified film',len(expected),tmp.stat().st_size,flush=True)
        if mode!='publish':return
        data=dict(sha256=digest(tmp),parents=prior,views=expected)
        with note.open('x',encoding='utf8')as stream:
            json.dump(data,stream,indent=1,allow_nan=False,ensure_ascii=False)
        assert read(note)==data
        tmp.rename(BOOK)
        try:note.rename(LEDGER)
        except BaseException:
            if not LEDGER.exists() and digest(BOOK)==data['sha256']:BOOK.rename(tmp)
            raise
    finally:
        for p in (note,tmp):
            if p.is_file() and p.resolve()==p and not p.is_symlink():p.unlink()


def expose(c,k,mode,device):
    stamp=spec(c)
    assert k in views(c)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if mode in ('probe','draft'):
        sc,ob=make(c,k)
        assert ob.data.library and not ob.active_material.library
        print('Prepared',c,k,ob.data.name,len(ob.data.vertices),flush=True)
        if mode=='probe':return
    else:
        ledger=read(LEDGER)
        assert ledger['sha256']==digest(BOOK) and ledger['parents'][c]==stamp
        scene=title(c,k)
        parent=link(BOOK,scene)
        assert panel(parent)[ID]==digest(Path(art.__file__))
        sc=proxy(parent,c)
        cam=parent.camera.copy()
        cam.data=parent.camera.data.copy()
        sc.collection.objects.unlink(parent.camera)
        sc.collection.objects.link(cam)
        sc.camera=cam
        show(sc)
        assert check(sc)==ledger['views'][scene]['camera']
        stamp['book']=ledger['sha256']
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    pose=settings(sc,k,mode,device)
    name=c+'-Film-'+k
    old=work/'checks'/(name+'.json')
    target=work/'audit'/(name+'.webp')
    assert old.exists()==target.exists()
    if old.is_file():
        state=read(old)
        assert digest(target)==state['sha256'] and state['code']==c and state['key']==k
        if state['source']==stamp and state['pose']==pose and state['mode']==mode:
            print('Verified film',c,k,flush=True)
            return
        assert state['mode']=='draft'
    if mode=='print':
        pair=read(work/'checks'/(c+'-Nose-'+k+'.json'))
        assert pose==pair['pose'] and pair['quality']=='print',[(a,pose[a],pair['pose'][a])for a in pose if pose[a]!=pair['pose'][a]]
        assert pair['source']['library']==stamp['stamp']
    path=work/'profile/Nose-Film.png'
    assert path.resolve()==path and not path.exists() and not path.is_symlink()
    print('Film',c,k,pose['width'],pose['samples'],device,flush=True)
    sc.render.filepath=str(path)
    t0=time.monotonic()
    bpy.ops.render.render(write_still=True,scene=sc.name)
    assert dict(record(sc,device),diffusers=pose['diffusers'])==pose
    for lamp,sz,sy,e in pose['diffusers']:
        light=sc.objects[lamp].data
        assert abs(light.size-sz)+abs(light.size_y-sy)<1.e-5 and light.energy==e
    data=dict(code=c,key=k,source=stamp,mode=mode,device=device,pose=pose,frame=digest(path))
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(SHEET),str(work)],
                   input=json.dumps(data,allow_nan=False).encode(),check=True)
    assert old.exists() and not path.exists() and digest(target)==read(old)['sha256']
    print('Cleared film frame',name,round(time.monotonic()-t0,2),flush=True)


if __name__=='__main__':
    assert __debug__
    mode=args[2]
    if mode in ('verify','publish','test'):book(mode)
    else:
        assert mode in ('probe','draft','print')
        for c in args[5:]:
            assert c in FRONT
            keys={'front':list(map(str,FRONT[c])),'first':[views(c)[0]],'body':['Side','Shoulder'],
                  'all':views(c)}.get(args[4],[args[4]])
            for k in keys:expose(c,k,mode,args[3])
