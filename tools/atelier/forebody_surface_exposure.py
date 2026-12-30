"""Use the calibrated cameras and linked studio to proof the actual surface edit."""
from pathlib import Path
import sys,os,time,bpy,json
tree=Path(__file__).resolve().parent
sys.path.insert(0,str(tree))
import forebody_surface as ed
from forebody_surface import root,work,s,show,proxy,inventory,read,digest,replace,clay,enamel,title
from white_build import set_device


# Windows in the 3200 x 1800 camera reference. These are *only* used
# for fast provisional exposures, never for an installed image.
DETAIL={"W17":[1300,441,1920,1090],"MCL40":[601,917,1428,1500],"RB22":[990,610,1610,1320],"AMR26":[1080,781,1790,1511],"VF-26":[1499,768,2167,1575],"R26":[1550,380,2353,1134],"SF-26":[1040,633,1807,1509],"VCARB-03":[657,1210,1190,1640],"A526":[1163,882,1864,1422],"MAC-26":[1689,958,2286,1463],"FW48":[1450,910,2025,1704]}

def render(sc,w,samples,out,border=None):
    assert out.parent==work/'profile'and not out.is_symlink()
    show(sc)
    r=sc.render
    r.use_border=border is not None
    r.use_crop_to_border=False
    if border is not None:
        left,upper,right,lower=border
        r.border_min_x=max(0.,(left-116)/3200.)
        r.border_min_y=max(0.,1-(lower+116)/1800.)
        r.border_max_x=min(1.,(right+116)/3200.)
        r.border_max_y=min(1.,1-(upper-116)/1800.)
    r.resolution_percentage=100
    r.resolution_y=round(w*r.resolution_y/r.resolution_x)
    r.resolution_x=w
    set_device(sc,'OPTIX')
    r.image_settings.file_format='PNG'
    r.image_settings.color_mode='RGB'
    r.image_settings.color_depth='8'
    r.use_persistent_data=False
    sc.cycles.samples=samples
    r.filepath=str(out)
    print('Expose',sc.name,w,r.resolution_y,samples,flush=True)
    bpy.ops.render.render(write_still=True,scene=sc.name)
    assert out.is_file()and out.stat().st_size>10000


def expose(code,mode,numbers,w,samples):
    deck,reg,guide,nose,sources=inventory(code)
    final=mode=='installed'
    active=ed.path(code)
    verified=digest(active)if final else None
    if final:
        receipt=read(ed.receipt(code))
        assert receipt['sources']==sources and receipt['sha256']==verified
    who=dict(source=sources,renderer=digest(Path(__file__)),studio=verified,width=w,samples=samples)
    if mode=='detail':
        assert numbers==[2]
        who['roi']=DETAIL[code]
    pending=[]
    for i in numbers:
        # Keep only one working photo in each slot. Save the original
        # registered baselines in the audit library, outside this process.
        tag=code+'-'+('study'if not final else 'installed')+str(i)
        out=work/'profile'/(tag+'.png')
        note=work/'checks'/(tag+'.json')
        assert not out.is_symlink()and not note.is_symlink()
        if out.is_file() and note.is_file():
            r=read(note)
            assert r['sha256']==digest(out)
            if r.get('recipe')==who and r.get('view')==i:
                print('Current',out.name,flush=True)
                continue
        pending.append((i,out,note))
    if not pending:return
    if final:
        bpy.ops.wm.open_mainfile(filepath=str(active),load_ui=False,use_scripts=False)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        pool=s.create(root,reg)
    cache={};coats={}
    for j,(i,out,note)in enumerate(pending):
        if final:
            sc=bpy.data.scenes[title(code,i)]
            show(sc)
        else:
            old=ed.exposure(code,deck,i)
            show(old)
            sc=proxy(old,code)
            sc.name=title(code,i)
            show(sc)
            if code=='R26'and i==2:ed.bahrain.prepare(sc,root,replace)
            ed.apply_shell(sc,code,guide,nose,cache,False)
            s.match(sc,reg,pool,replace,j==0)
            enamel.apply(sc,code,replace,coats)
            show(sc)
            assert sc.camera==old.camera and len(sc.objects)==len(old.objects)
            bpy.data.scenes.remove(old)
        assert not any(l.is_missing for l in bpy.data.libraries)
        assert all(n.scene==sc for n in sc.compositing_node_group.nodes if n.type=='R_LAYERS')
        assert sc['Panel lacquer']==sources['scripts']['forebody_enamel.py']
        assert all(d['custom'] for d in s.evaluate(sc).values())
        if guide:
            for panel in ed.cap.on_car(sc,guide,True).values():
                ed.field.check(ed.field.find(sc,panel,True),panel)
        if code=='R26'and i==2:ed.bahrain.verify(sc,root)
        render(sc,w,samples,out,who.get('roi'))
        log=dict(code=code,view=i,sha256=digest(out),recipe=who,source=sc['Source exposure']if final else title(code,i))
        temp=note.with_suffix('.pending')
        with temp.open('x',encoding='utf8')as fp:json.dump(log,fp,indent=1)
        temp.replace(note)
        print('Exposed',out.name,log['sha256'],flush=True)


if __name__=='__main__':
    command,views,width,samples,*codes=ed.args[2:]
    assert __debug__ and command in ('fit','installed','detail') and all(x in '1234' for x in views)
    for code in codes:expose(code,command,[int(t)for t in views],int(width),int(samples))
