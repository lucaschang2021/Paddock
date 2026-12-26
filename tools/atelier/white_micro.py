"""Read-only close inspection of the standalone Blender assembly.

All coordinates are in the white model's datum (mm, X aft, Y left, Z up).
Meter engraved die heights against each wheel's evaluated rubber, with
no edits to the saved mesh, surface stack, controller or lighting rig.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
from white_build import set_device

# Horizontal span and camera direction are kept in physical units.
# Last vector aims a narrow soft source across the existing relief.
OPTICS={
    'W17':('空速管双探头','Pitot bore rim',(-107,0,743),(-1.,1.08,.19),141,(.15,-.18,.63),10),
    'SF-26':('前制动钳与排气嘴','Bleed screw nut',(103,877,384),(.23,1.,.17),301,(.43,.283,.5),19),
    'MCL40':('前翼铰销与止推垫圈','Front wing hinge pin',(-797,598,208),(-.76,1.,.65),85,(-.46,.34,.21),10),
    'RB22':('胎壁模压字','Tyre size stamp',(96,920,601),(.13,1.,.21),152,(-.536,.18,.07),122),
    'AMR26':('肩部散热百叶','Extractor shutter',(2220,411,694),(-1.,.62,.87),463,(-.65,-.09,.23),11),
    'A526':('尾翼摇臂销与衬套','Rocker knee keeper',(3880,0,865),(.58,1.,.74),187,(.55,.11,.74),13),
    'FW48':('后视镜与承力支架','Mirror stalk',(1110,549,703),(-1.,-.32,.148),367,(-.27,.39,.54),12),
    'VCARB-03':('鼻翼支脚收口','Pylon shoe return',(-1117,110,155),(-.78,1.,.18),288,(-.59,.11,.32),8),
    'VF-26':('侧箱快拆锁扣','Sidebox latch retaining ring',(1632,709,542),(-.49,1.,.31),112,(-.58,.066,.11),13),
    'R26':('车载相机镜圈','Camera lens surround',(1783,-96,1083),(-1.,-.69,.31),135,(-.3,-.6,.29),12),
    'MAC-26':('后轮中央锁止螺母','Centre lock',(3390,944,360),(-.46,1.,.27),181,(-.28,.13,.54),14)
}
AXLE={8:'280/705 R18',9:'280/705 R18',10:'375/710 R18',11:'375/710 R18'}
MARK='Tyre size stamp '
DISC='Brake caliper','Brake shroud','Caliper','Piston','Bleed','Rotor','Brake rotor','Titanium cross','Brake hose'
CUTS={'SF-26':'隐藏左前轮外侧组件，以便检查卡钳。',
      'MCL40':'隐藏左前翼端板及第一襟翼外段，以便检查铰销和垫圈。'}
DISPLAY='Two virtual cutaways. SF-26 left front wheel, MCL40 left endplate and first flap tip. No objects removed from the files.'


def digest(file):
    with file.open('rb') as handle:
        h=sha256()
        for block in iter(lambda:handle.read(1<<20),b''):h.update(block)
    return h.hexdigest()


def meter(scene):
    # Independent sampling of every glyph after all modifiers. Signed height
    # in vehicle Y, not a tyre supplier's sidewall dimension.
    scene.frame_set(1)
    dg=bpy.context.evaluated_depsgraph_get()
    result=[]
    for g,legend in AXLE.items():
        corner=[o for o in scene.objects if o.get('Group')==g]
        tyre,=[o for o in corner if o.get('Part')=='Slick']
        stamps=[o for o in corner if o.get('Part','').startswith(MARK)]
        assert len(stamps)==10
        out=Vector((0.,1. if g%2==0 else -1.,0.))
        src=tyre.evaluated_get(dg)
        inv=src.matrix_world.inverted()
        axis=(inv.to_3x3()@out).normalized()
        assert abs((src.matrix_world.to_3x3()@axis).length-1.)<1.e-5
        surface=BVHTree.FromObject(tyre,dg)
        lower=[];peaks=[];samples=0
        letters=[]
        for obj in stamps:
            view=obj.evaluated_get(dg)
            matrix=inv@view.matrix_world
            levels=[]
            for vertex in view.data.vertices:
                pos=matrix@vertex.co
                hit=surface.ray_cast(pos+axis*.008,-axis,.025)
                if hit[0] is None or hit[1].dot(axis)<.55:
                    raise ValueError((scene.name,g,obj.name,'missing support'))
                levels.append(hit[3]*1000.-8.)
            samples+=len(levels)
            peaks.append(max(levels));lower.append(min(levels))
            mid=sum([obj.matrix_world@Vector(v) for v in obj.bound_box],Vector())/8
            letters.append((-mid.x*out.y,obj['Part'][len(MARK):]))
        actual=''.join(letter for x,letter in sorted(letters))
        if actual!=legend.replace(' ',''):raise ValueError((scene.name,g,actual,legend))
        if not (max(lower)<0.<min(peaks) and max(peaks)<1.):
            raise ValueError((g,lower,peaks))
        result.append(dict(group=g,legend=legend,glyphCount=len(stamps),samples=samples,
                           crestMM=[round(v,5) for v in (min(peaks),max(peaks))],
                           rootMM=[round(v,5) for v in (min(lower),max(lower))]))
    return result


def reframe(scene,code,width):
    title,part,center,axis,span,location,energy=OPTICS[code]
    focus=Vector(center)*.001
    direction=Vector(axis).normalized()
    camera=scene.camera
    camera.data.type='ORTHO'
    camera.data.sensor_fit='HORIZONTAL'
    camera.data.ortho_scale=span*.001
    camera.location=focus+direction*5.
    camera.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler()
    scene.render.resolution_x=width
    scene.render.resolution_y=width*3//5
    scene.render.resolution_percentage=100
    scene.frame_set(1)
    hidden=0
    for o in scene.objects:
        if code=='SF-26' and o.get('Group')==8 and not o.get('Part','').startswith(DISC):
            o.hide_render=True
            hidden+=1
        if code=='MCL40' and o.get('Part') in ('Front endplate','First flap'):
            if min((o.matrix_world@Vector(v)).y for v in o.bound_box)>.584:
                o.hide_render=True
                hidden+=1
    if code=='MCL40' and hidden!=2:raise ValueError(('cutaway',hidden))
    data=bpy.data.lights.new('Gauge • edge strip','AREA')
    data.shape='RECTANGLE'
    data.size=.041 if code!='RB22' else .024
    data.size_y=.454
    data.energy=energy
    data.color=(.98,.981,1.)
    light=bpy.data.objects.new('Gauge • edge strip',data)
    scene.collection.objects.link(light)
    light.location=focus+Vector(location)
    light.rotation_euler=(-Vector(location)).to_track_quat('-Z','Y').to_euler()
    bpy.context.view_layer.update()
    cam=camera.matrix_world.inverted()
    nearby=[]
    for ob in scene.objects:
        if not ob.get('Part','').startswith(part) or ob.hide_render:continue
        mid=sum([ob.matrix_world@Vector(v) for v in ob.bound_box],Vector())/8
        p=cam@mid*1000.
        if abs(p.x)<span/2 and abs(p.y)<.3*span and abs(p.z+5000)<span:
            nearby.append(ob.name)
    if not nearby:raise ValueError((code,part,'target outside camera'))
    return dict(caption=title,subject=part,targets=nearby,frame=1,hidden=hidden,
                widthMM=span,focusMM=center,axis=axis,rakeMM=[round(v*1000) for v in location],
                watts=energy,pixels=[width,width*3//5])


def inspect(scene,shot,scan=False):
    """Probe evaluated faces, since a target centre can be behind a fairing."""
    from collections import Counter
    from itertools import product
    # The ray API uses viewport visibility. Match the virtual cutaway of
    # the render and leave the on-disk configuration untouched.
    for ob in scene.objects:
        if ob.type=='MESH' and ob.hide_render:ob.hide_set(True)
    bpy.context.view_layer.update()
    deps=bpy.context.evaluated_depsgraph_get()
    focus=Vector(shot['focusMM'])*.001
    width=shot['widthMM']*.001
    samples=[]
    for name in shot['targets']:
        ob=scene.objects[name].evaluated_get(deps)
        faces=ob.data.polygons
        if not faces:raise ValueError('Empty target '+name)
        for j in range(0,len(faces),max(1,len(faces)//64)):
            samples.append((name,ob.matrix_world@faces[j].center))
    def cast(vec):
        ray=Vector(vec).normalized()
        rot=(-ray).to_track_quat('-Z','Y').inverted()
        visible=0
        hits=Counter()
        for name,p in samples:
            point=rot@(p-focus)
            if abs(point.x)>.498*width or abs(point.y)>.298*width:continue
            hit=scene.ray_cast(deps,p+ray*5.,-ray,distance=5.002)
            if not hit[0]:continue
            obj=hit[4]
            if obj.get('Part','').startswith(shot['subject']):visible+=1
            hits[obj.get('Part',obj.name)]+=1
        return visible,hits
    count,hits=cast(shot['axis'])
    print(scene['Chassis'],shot['subject'],count,'/',len(samples),hits.most_common(4),flush=True)
    if scan and (count<.34*len(samples) or scene['Chassis']=='SF-26'):
        axes=product((-1.,-.35,.16,1.),(-1.,-.32,.45,1.),(-.48,.09,.52,1.,2.35))
        best=sorted(((cast(a)[0],a) for a in axes),reverse=True)
        print('Opening',best[:6],flush=True)
    return dict(visible=count,probes=len(samples),firstHits=dict(hits.most_common(4)))


def run(args):
    root=args.root.resolve(strict=True)
    result={}
    prev={}
    if args.resume and args.report and args.report.exists():
        prev=json.loads(args.report.read_bytes()).get("cars",{})
    for code in args.cars:
        path=root/(code+'.blend')
        if path.is_symlink():raise ValueError(path)
        signature=digest(path)
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
        sc=bpy.context.scene
        if sc['Chassis']!=code:raise ValueError((code,sc.name))
        wheels=meter(sc)
        shot=reframe(sc,code,args.width)
        if code in CUTS:shot['cutaway']=CUTS[code]
        key=code+'-micro.png'
        row=dict(source=signature,tyres=wheels,shot=shot)
        row['sight']=inspect(sc,shot,args.scan)
        if args.render and row['sight']['visible']<.12*row['sight']['probes']:raise ValueError('Obscured target '+code)
        if args.render:
            target=root/key
            if target.is_symlink():raise ValueError(target)
            prior=prev.get(code,{})
            reuse=(prior.get('source')==signature and prior.get('image')==key and
                   prior.get('shot')==json.loads(json.dumps(shot)) and prior.get('samples')==args.samples and
                   target.is_file() and digest(target)==prior.get('sha256'))
            if not reuse:
                set_device(sc,args.device)
                sc.cycles.samples=args.samples
                sc.cycles.adaptive_threshold=.009
                sc.render.filepath=str(target)
                bpy.ops.render.render(write_still=True)
            row.update(image=key,sha256=digest(target),samples=args.samples)
        if digest(path)!=signature:raise ValueError('Original changed '+str(path))
        result[code]=row
        print(code,shot['subject'],len(shot['targets']),'centres',wheels[0]['crestMM'],wheels[2]['crestMM'],flush=True)
    if args.report:
        if args.report.suffix!='.json' or args.report.is_symlink():raise ValueError(args.report)
        if args.report.resolve()==root/'Details.json' and (not args.render or set(result)!=set(OPTICS)):
            raise ValueError('Incomplete publication')
        report=dict(series='track',units='mm',renderer=bpy.app.version_string,
                    measurement='Evaluated mould die against the evaluated slick along vehicle Y. Static ride height.',
                    cutaway=DISPLAY,cars=result)
        args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('root',type=Path)
    ap.add_argument('--report',type=Path)
    ap.add_argument('--cars',nargs='+',choices=list(OPTICS),default=list(OPTICS))
    ap.add_argument('--width',type=int,default=1920)
    ap.add_argument('--samples',type=int,default=112)
    ap.add_argument('--device',default='CPU')
    ap.add_argument('--render',action='store_true')
    ap.add_argument('--resume',action='store_true')
    ap.add_argument('--scan',action='store_true')
    run(ap.parse_args(sys.argv[sys.argv.index('--')+1:]))
