"""Read-only matched photographic pairs, from original and fitted linked scenes.

Camera, sun, world, compositor, source plates, lens, shutter, tone mapping,
samples and film dimensions are locked between the two halves. Never use
the art direction of one Grand Prix to relight the model for another one.
"""
import os,sys,json,subprocess
from pathlib import Path
import bpy
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parent))
import forebody_surface as ed
from forebody_surface import root,work,read,digest,exposure,proxy,show
from forebody_surface_exposure import render
import numpy as np
def lamp_state(scene):
    def pose(ob):
        return np.round(np.asarray(ob.matrix_world).ravel(),7).tolist()
    def fixture(ob):
        light=ob.data
        attrs=['shape','energy','size','size_y','shadow_soft_size','angle','spread',
               'spot_size','spot_blend','normalize','use_shadow','use_nodes']
        return [light.name,light.type,pose(ob),list(light.color),ob.hide_render,
                {prop:getattr(light,prop,None)for prop in attrs}]
    lights=[fixture(o) for o in scene.objects if o.type=='LIGHT']
    lights.sort(key=lambda item:(item[0],item[2]))
    cam=scene.camera
    return dict(camera=pose(cam),span=cam.data.ortho_scale,seed=scene.cycles.seed,
                samples=scene.cycles.samples,exposure=scene.view_settings.exposure,
                view=scene.view_settings.view_transform,look=scene.view_settings.look,
                lights=lights,width=scene.render.resolution_x,height=scene.render.resolution_y)

PRECISION={"W17":[1164,284,2096,1154],"AMR26":[985,618,1820,1581],"MCL40":[543,777,1554,1501],"R26":[1404,362,2466,1225],"SF-26":[927,548,1910,1593],"RB22":[929,472,1688,1462],"VCARB-03":[612,858,1362,1672],"FW48":[1358,776,2163,1785],"VF-26":[1372,676,2263,1660],"MAC-26":[1574,742,2399,1542],"A526":[991,714,2079,1600]}
BASE=Path(__file__).resolve().parent

def rig(sc):
    p=sc.camera.data
    w=sc.world
    state=lamp_state(sc)
    state.update(lens=p.lens,type=p.type,sensor=p.sensor_width,offset=[p.shift_x,p.shift_y],
                 world=w.name if w else None,frame=sc.frame_current,
                 transform=sc.view_settings.gamma,sensorFit=p.sensor_fit,
                 shutter=sc.render.motion_blur_shutter,animatedSeed=sc.cycles.use_animated_seed)
    return state


def issue(code,test,calibrate=False):
    original,reg,guide,nose,sources=ed.inventory(code)
    deck=read(ed.receipt(code))
    assert sources==deck['sources']and digest(ed.path(code))==deck['sha256']
    board=BASE/'forebody_finish_board.py'
    key=dict(parent=original['sha256'],library=deck['sha256'],camera=PRECISION[code],
             edition=digest(Path(__file__)),board=digest(board),test=test,
             printer=digest(BASE/'forebody_surface_exposure.py'),reader=digest(BASE/'forebody_paint_review.py'))
    review=work/'checks'/(code+'-Surface.json')
    if not test and review.is_file():
        prior=read(review)
        if key==prior['sources'] and prior['sha256']==digest(work/'audit'/prior['file']):
            print('Current paint',code,flush=True)
            return
    bpy.ops.wm.open_mainfile(filepath=str(ed.path(code)),load_ui=False,use_scripts=False)
    captures={}
    for i in (1,2):
        active=bpy.data.scenes[ed.title(code,i)]
        old=exposure(code,original,i)
        show(old)
        before=proxy(old,code)
        before.name='Control / '+code+' / '+str(i)
        show(before)
        assert before.library is None and old.library
        assert before.camera==old.camera
        assert not any(lib.is_missing for lib in bpy.data.libraries)
        settings=None
        pair=[]
        border=None if i==1 else PRECISION[code]
        size=(1920,2400) if test else (3600,4096)
        w=size[i-1]
        samples=32 if test else (144,146)[i-1]
        for j,sc in enumerate((before,active)):
            show(sc)
            assert all(n.scene==sc for n in sc.compositing_node_group.nodes if n.type=='R_LAYERS')
            state=rig(sc)
            for k in ('width','height','samples'):state.pop(k)
            if settings is None:settings=state
            else:
                assert state==settings,[(k,state[k],settings[k])for k in state if state[k]!=settings[k]][:2]
                assert before.world==active.world
            if calibrate:
                if j:print('Matched rig',code,i,sc.camera.data.lens,len(state['lights']),flush=True)
                continue
            label=f'Coat-{i}-{j}'
            f=work/'profile'/(label+'.png')
            rec=f.with_suffix('.json')
            assert not f.is_symlink() and not rec.is_symlink()
            identity=dict(code=code,sources=key,view=i,side=j,width=w,samples=samples,rig=settings)
            if f.exists():
                assert rec.is_file()and read(rec)['identity']==identity and read(rec)['sha256']==digest(f)
            else:
                assert not rec.exists()
                render(sc,w,samples,f,border)
                rec.write_text(json.dumps(dict(identity=identity,sha256=digest(f))),encoding='utf8')
            pair.append(dict(file=f.name,sha256=digest(f)))
        show(active)
        bpy.data.scenes.remove(before)
        if calibrate:continue
        captures[i]=dict(views=pair,rig=settings,samples=samples,width=w)
    if calibrate:return
    pending=work/'checks'/'Coat.pending.json'
    assert not pending.is_symlink()
    pending.write_text(json.dumps(dict(code=code,sources=key,views=captures)),encoding='utf8')
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(board),str(work),code],check=True)


if __name__=='__main__':
    mode,*codes=ed.args[2:]
    assert __debug__ and mode in ('test','print','rig')
    for code in codes:issue(code,mode!='print',mode=='rig')
