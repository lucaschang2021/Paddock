"""Compare the last handoff from exactly the same eye. Use the reference
camera, not the pixels of the reference, to expose the new material."""
from pathlib import Path
import sys,os,subprocess,json
import bpy
import numpy as np
from mathutils import Matrix,Vector
from bpy_extras.object_utils import world_to_camera_view
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed,stay,film,original,authors,cowl,link,grille
from forebody_front_field import digest
import forebody_brow_bind as brow
import forebody_under_bind as underside
import forebody_brow_paint as wrap
from white_build import set_device

SF=[-.819765219,1.18184956,-.796174981,190.,.436667979,464.9494466,403.5013994]
TOP=[96.6768671,64.4958340,5.4752194,22.,.189797263,528.0835548,306.940623]
OPTICS=ed.read(Path(__file__).with_name('oblique.json'))
SUPPORT=ed.read(Path(__file__).with_name('support_views.json'))
ROSTER=dict(zip(('W17','SF-26','MCL40','RB22','AMR26','A526','FW48','VCARB-03','VF-26','R26','MAC-26'),
                ('mercedes','ferrari','mclaren','redbull','aston_martin','alpine','williams','rb','haas','audi','cadillac'),
                strict=True))
WINDOWS={
    'W17':('gp-mercedes-4.webp',[1190,169,2212,1080],[428,931,1100,1546]),
    'MCL40':('gp-mclaren-4.webp',[177,537,1933,1638],[1167,548,1917,1289]),
    'AMR26':('gp-aston_martin-4.webp',[1035,601,2000,1563],[1456,529,2699,995]),
    'A526':('gp-alpine-4.webp',[775,369,2405,1512],[1248,100,2382,568]),
    'FW48':('gp-williams-7.webp',[1108,597,2172,1649],[1128,0,2590,635]),
    'VCARB-03':('gp-rb-9.webp',[610,769,1436,1642],[794,791,1438,1399]),
    'VF-26':('gp-haas-6.webp',[1339,711,2277,1587],[729,769,1390,1376]),
    'R26':('gp-audi-4.webp',[1430,406,2632,1166],[1019,820,1560,1570]),
    'MAC-26':('gp-cadillac-6.webp',[1384,610,2414,1567],[511,626,1278,1330]),
}
ASSET=ed.work.parent/'shared'/'reference'


# Third view of the junction with the cockpit. Full-resolution sensor
# windows. These retain the independently registered oblique camera.
HOOPS={
    'W17':('gp-mercedes-4.webp',(1036,82,1920,600)),
    'SF-26':('bahrain-00-ferrari.webp',(1380,411,2166,872)),
    'MCL40':('gp-mclaren-4.webp',(1502,566,2196,972)),
    'RB22':('gp-redbull-4.webp',(1093,333,2002,866)),
    'AMR26':('gp-aston_martin-4.webp',(1136,373,2128,955)),
    'A526':('gp-alpine-4.webp',(1457,59,2766,827)),
    'FW48':('gp-williams-7.webp',(1056,328,2067,921)),
    'VCARB-03':('gp-rb-9.webp',(737,681,1525,1143)),
    'VF-26':('gp-haas-6.webp',(1258,644,2095,1135)),
    'R26':('gp-audi-4.webp',(1158,196,2072,732)),
    'MAC-26':('gp-cadillac-6.webp',(1096,371,2076,946)),
}


def underside_view(code):
    from grid import GRID
    from track_projection import side_lens
    c=next(c for c in GRID if c.id==ROSTER[code])
    rows=ed.read(Path(__file__).with_name('bahrain.json'))['studies']
    info=next(r for r in rows if r['id']==c.id)
    photo='test-%d.jpg'%info['plate']
    receipt=ed.read(ed.root/'Checks'/(code+'-Under.json'))['evidence']
    assert receipt['file']==photo and receipt['sha256']==digest(ASSET/photo)
    x,y=info['points'][7]
    w,h=info['frame']
    box=(x-54,y-13,x+86,y+57)
    assert 0<=box[0]<box[2]<=w and 0<=box[1]<box[3]<=h
    return ('under',side_lens(c,info),box,photo,(0,h*(info['row']-1)))


def layout(code):
    front=next(t for t in OPTICS if t['id']==ROSTER[code])['lens']
    focal=list(front)
    focal[4:]=[v/.24 for v in focal[4:]]
    ref,frame=HOOPS[code]
    picture=ed.read(Path(__file__).parents[2]/'assets_ref/index.json')['teams'][ROSTER[code]]
    original_,= [q for q in picture['photographs']if q['usage']=='oblique']
    assert ref==original_['file'] and digest(ASSET/ref)==original_['sha256']
    junction=('halo',focal,frame,ref,(0,0))
    saddle=underside_view(code)
    if code=='SF-26':
        return [('chin',SF, (300,446,588,578), 'MoreViews/australia-4.webp',(196,698)),
                ('shield',focal,(880,700,1778,1626),'bahrain-00-ferrari.webp',(0,0)),junction,saddle]
    if code=='RB22':
        return [('back',TOP,(624,202,1098,384),'gp-redbull-7.webp',(0,0)),
                ('sun',focal,(1046,662,1716,1362),'gp-redbull-4.webp',(0,0)),junction,saddle]
    primary,arr,alt=WINDOWS[code]
    item=next(t for t in SUPPORT if t['id']==ROSTER[code])
    # Both lenses are fitted independently to the real wheels and suspension.
    # Keep the original aspect ratio. A 2701-wide plate is not a 3200-wide frame.
    reference=ed.read(Path(__file__).parents[2]/'assets_ref/index.json')['teams'][ROSTER[code]]
    paths={p['usage']:p for p in reference['photographs']}
    assert reference['model']==code and primary==paths['oblique']['file'] and item['file']==paths['support']['file']
    for rec in paths.values():assert digest(ASSET/rec['file'])==rec['sha256']
    size={'W17':2700,'MCL40':3200,'AMR26':2700,'A526':2700,'FW48':3200,'VCARB-03':2701,
          'VF-26':2700,'R26':2700,'MAC-26':2699}[code]
    aux=list(item['lens'])
    aux[4:]=[v*size/item['frame'][0] for v in aux[4:]]
    jobs=[('crest',focal,arr,primary,(0,0)),('pad',aux,alt,item['file'],(0,0))]
    if code=='AMR26':
        # Both views are Stroll's 11 February car. Retain the wheel pose
        # of each complete photograph, even in the very small crops.
        opposite=ed.read(ed.root.parent/'Track'/'Checks'/'AMR26-Vents.json')['opposite']
        assert opposite['photo']=='bahrain-01-aston_martin.webp'
        assert digest(ASSET/opposite['photo'])==opposite['sha256'] and opposite['frame']==[3200,1800]
        assert item['file']=='bahrain-16-aston_martin.webp'
        jobs.extend([('port',opposite['lens'],(1320,674,1728,984),opposite['photo'],(0,0)),
                     ('starboard',aux,(1351,606,1821,892),item['file'],(0,0))])
    if code=='MAC-26':
        assert (primary,item['file'])==('gp-cadillac-6.webp','bahrain-04-cadillac.webp')
        jobs.extend([('inkblack',focal,(1230,677,1698,984),primary,(0,0)),
                     ('inkwhite',aux,(1080,720,1490,1007),item['file'],(0,0))])
    if code=='R26':jobs.append(('throat',focal,(2180,922,2394,1068),primary,(0,0)))
    return jobs+[junction,saddle]


def vectors(t):
    a,b,r=np.radians(t[:3]);d=t[3];scale=t[4]*1000.
    right=np.array([-np.sin(a),0.,np.cos(a)])
    back=np.array([-np.cos(a)*np.cos(b),np.sin(b),-np.sin(a)*np.cos(b)])
    down=np.cross(right,back)
    frame=np.stack([right*np.cos(r)-down*np.sin(r),right*np.sin(r)+down*np.cos(r)])
    return frame,back,d,scale,np.array(t[5:])


def rotate(p):return Vector((p[0],-p[2],p[1]))


def camera(sc,job,width):
    key,t,crop,photo,offset=job
    side=key=='under'
    if side:
        screen,offset_px,back,k=t
        # Same orthographic camera as the hub-registered side survey.
        frame=screen/k
        d,scale=10.,1000.*k
        uv=offset_px+screen@np.array([0.,400.,0.])
    else:frame,back,d,scale,uv=vectors(t)
    left,top,right,bottom=crop
    span=right-left
    centre=np.array([0.,.4,0.])
    def project(p):
        if side:return screen@(p*1000.)+offset_px
        return (frame@(p-centre))*scale/(1.-np.dot(p-centre,back)/d)+uv
    if key=='chin':uv+=np.array([444.5,510.5])-project(np.array([-2.85835,.1960625,0.]))
    # Register the intake centre for the tight detail only. Retain the
    # parent lens focal length, inclination and projected millimetre scale.
    if key=='throat':uv+=np.array([2292.,1026.])-project(np.array([-2.9064,.22043,0.]))
    eye=bpy.data.cameras.new('Measurement / '+key)
    eye.lens_unit='MILLIMETERS'
    eye.sensor_fit='HORIZONTAL'
    eye.sensor_width=6.
    if side:
        eye.type='ORTHO'
        eye.ortho_scale=span/scale
    else:eye.lens=eye.sensor_width*scale*d/span
    eye.clip_start=.09
    eye.clip_end=d+70.
    eye.dof.use_dof=False
    cam=bpy.data.objects.new(eye.name,eye)
    sc.collection.objects.link(cam)
    cam.matrix_world=Matrix([rotate(frame[0]),rotate(-frame[1]),rotate(back)]).transposed().to_4x4()
    cam.location=rotate(centre+d*back)
    eye.shift_x=((left+right)*.5-uv[0])/span
    eye.shift_y=(uv[1]-(top+bottom)*.5)/span
    sc.camera=cam
    r=sc.render
    r.resolution_x=width
    r.resolution_y=round(width*(bottom-top)/span)
    r.resolution_percentage=100
    r.pixel_aspect_x=r.pixel_aspect_y=1.
    r.use_border=False
    r.use_crop_to_border=False
    r.use_motion_blur=False
    r.use_compositing=False
    r.use_sequencer=False
    r.use_persistent_data=False
    r.film_transparent=False
    r.image_settings.file_format='PNG'
    r.image_settings.color_mode='RGB'
    r.image_settings.color_depth='8'
    bpy.context.view_layer.update()
    for p in [np.array([-2.858,.196,0.]),np.array([-2.718,.111,.135]),np.array([-1.21,.61,-.07])]:
        actual=world_to_camera_view(sc,cam,rotate(p))
        xy=project(p)
        image=np.array([left+actual.x*span,.5*(top+bottom)+(.5-actual.y)*r.resolution_y*span/width])
        assert np.max(abs(xy-image))<.065,(key,xy,image)
    return cam


def apparatus(sc,code,key):
    # Only the isolated Halo photograph is compared without test equipment.
    # Never change the mesh, object visibility flags, or the saved scene.
    if (code,key)!=('SF-26','under'):return []
    def walk(layer):
        yield layer
        for child in layer.children:yield from walk(child)
    rack,=[q for v in sc.view_layers for q in walk(v.layer_collection)
           if q.name=='SF-26 • Bahrain pressure rakes']
    assert not rack.exclude and len(rack.collection.all_objects)==10
    return [rack]


def examine(code,mode):
    import forebody_reflector_bind as optics
    sc_meta=ed.read(ed.receipt(code))
    working=ed.path(code)
    assert ed.digest(working)==sc_meta['sha256']
    ready='tip'in sc_meta
    if ready:
        assert sc_meta['tip']['authors']==authors(code)
        assert original(working).is_file()and digest(original(working))==sc_meta['tip']['parent']
        assert mode!='trial'
    else:
        assert mode in ('trial','pose')
        assert digest(link(working))==sc_meta['sha256']
        link(ed.receipt(code))
    frames=ed.work/'profile'
    ledger=ed.work/'checks'/(code+'-Front.json')
    board=Path(__file__).with_name('forebody_tip_board.py')
    sources={n:digest(Path(__file__).with_name(n))for n in ('support_views.json','oblique.json','bahrain.json','track_projection.py')}
    if code=='AMR26':sources['port']=digest(ed.root.parent/'Track'/'Checks'/'AMR26-Vents.json')
    issue=dict(code=code,current=sc_meta['sha256'],authors=authors(code),optics=sources,
               script=digest(Path(__file__)),board=digest(board))
    if mode=='print'and ledger.exists():
        old=ed.read(ledger)
        assert old['code']==code and old['file']==code+'-NoseHalo.webp'
        if all(old.get(k)==val for k,val in issue.items()):
            assert old['incoming']==sc_meta['tip']['parent']
            assert old['sha256']==digest(ed.work/'audit'/old['file'])
            assert all(digest(ASSET/p['photo'])==p['hash']for p in old['panels'].values())
            print('Current front',code,flush=True)
            return
    scenes=layout(code)
    if mode=='trial'and os.environ.get('ATELIER_FRONT_TRIAL'):
        views=os.environ['ATELIER_FRONT_TRIAL'].split(',')
        scenes=[j for j in scenes if j[0]in views]
        assert scenes
    prev=ed.root/('.'+code+'-Control.link.blend')
    assert not prev.exists()and not prev.is_symlink()
    data={}
    def one(j):
        path=prev if ready and not j else working
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
        assert not any(ob.is_missing for ob in bpy.data.libraries)
        sc=bpy.data.scenes[ed.title(code,2)]
        ed.show(sc)
        if j and not ready:
            if code=='SF-26':
                rec,x=stay.packet(ed.root)
                stay.mount(sc,rec,x,ed.replace)
            crown=brow.create(ed.root,code,trial=True)
            brow.place(sc,crown,change=True)
            wrap.apply(sc,code)
            optics.apply(sc,ed.replace)
            film.apply(sc,code,ed.root)
            collar,frame=cowl.create(ed.root,code)
            cowl.mount(sc,collar,frame)
            under,cover=underside.create(ed.root,code)
            underside.mount(sc,under,cover)
            if code=='R26':
                grid,bars=grille.create(ed.root)
                grille.mount(sc,grid,bars,ed.replace)
        if j:
            validated=film.inspect(sc,code)
            if ready:
                assert optics.inspect(sc)==sc_meta['tip']['groups']['2']['glass']
                assert validated==sc_meta['tip']['groups']['2']['dye']
                assert wrap.verify(sc,code)==sc_meta['tip']['groups']['2']['imprint']
                assert brow.place(sc,sc_meta['tip']['brow'])==sc_meta['tip']['groups']['2']['brow']
                if code=='R26':
                    grid=sc_meta['tip']['screen']
                    grille.verify(ed.root,grid)
                    assert grille.inspect(sc,grid)==sc_meta['tip']['groups']['2']['screen']
                underside.verify(ed.root,code,sc_meta['tip']['under'])
                assert underside.inspect(sc,sc_meta['tip']['under'])==sc_meta['tip']['groups']['2']['under']
                assert cowl.inspect(sc,sc_meta['tip']['cowl'])==sc_meta['tip']['groups']['2']['cowl']
        for job in scenes:
            name,t,box,photo,origin=job
            high=mode=='print'
            width=1800 if high else 972
            cam=camera(sc,job,width)
            if high or mode=='trial'and os.environ.get('ATELIER_FOREBODY_TRIAL')=='OPTIX':
                set_device(sc,'OPTIX')
            else:sc.cycles.device='CPU'
            sc.cycles.samples=96 if high else 12
            sc.cycles.seed=315
            sc.cycles.use_denoising=True
            sc.cycles.use_adaptive_sampling=high
            sc.cycles.use_animated_seed=False
            sc.cycles.max_bounces=5
            assert sc.render.engine=='CYCLES'
            settings=dict(eye=np.asarray(cam.matrix_world).round(7).tolist(),
                          lens=[cam.data.lens,cam.data.shift_x,cam.data.shift_y],
                          projection=cam.data.type,span=cam.data.ortho_scale if name=='under'else None,
                          world=sc.world.name,seed=sc.cycles.seed,samples=sc.cycles.samples,
                          exposure=sc.view_settings.exposure,look=sc.view_settings.look,
                          mapping=sc.view_settings.view_transform,
                          dims=[sc.render.resolution_x,sc.render.resolution_y],
                          light=sorted([[l.data.type,round(l.data.energy,4),
                                        np.asarray(l.matrix_world).round(7).tolist()]
                                        for l in sc.objects if l.type=='LIGHT'and not l.hide_render]))
            omitted=apparatus(sc,code,name)
            settings['excluded']=[q.name for q in omitted]
            if name not in data:
                data[name]=dict(view=settings,photo=photo,hash=digest(ASSET/photo),
                                crop=[a+b for a,b in zip(box,origin*2)],plates=[])
            else:assert data[name]['view']==settings
            print('Front inspection',code,name,j,width,flush=True)
            if mode=='pose':continue
            prefix='Front-'+code+'-'if mode=='trial' else 'Front-'
            out=frames/(prefix+name+'-'+str(j)+'.png')
            receipt=out.with_suffix('.json')
            proof=dict(camera=settings,code=code,after=j,edition=sc_meta['sha256'],quality=mode,
                       script=digest(Path(__file__)),authors=authors(code))
            if out.exists():
                last=ed.read(receipt)
                assert last['sources']==proof and last['sha256']==digest(out)
            else:
                assert not receipt.exists()and not out.is_symlink()
                sc.render.filepath=str(out)
                try:
                    for layer in omitted:layer.exclude=True
                    bpy.ops.render.render(write_still=True,scene=sc.name)
                finally:
                    for layer in omitted:layer.exclude=False
                assert out.stat().st_size>10000
                with receipt.open('x',encoding='utf8')as fp:json.dump(dict(sources=proof,sha256=digest(out)),fp)
            data[name]['plates'].append(dict(file=out.name,sha256=digest(out)))
    try:
        if ready:os.link(original(working),prev)
        for stage in ((1,)if mode=='trial'else(0,)if mode=='pose'else(0,1)):one(stage)
    finally:
        if ready and prev.exists()and not prev.is_symlink()and prev.samefile(original(working)):prev.unlink()
    if mode=='print':
        note=ed.work/'checks'/'Front.pending.json'
        assert not note.is_symlink()
        with note.open('w',encoding='utf8')as fp:
            json.dump(dict(issue,incoming=sc_meta['tip']['parent'],panels=data),fp)
        subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(board),str(ed.work),code],check=True)


if __name__=='__main__':
    mode,*codes=ed.args[2:]
    assert mode in ('pose','trial','print')and __debug__
    for code in codes:examine(code,mode)
