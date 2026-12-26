"""Session-specific tyre stencils, annular transfers and removable test gear.

No reference image is projected. Colours refer to visible ink on the two
camera plates. They do not identify or certify a Pirelli compound.
The neutral studio master, the kerbside elevation and the CAD assembly
remain independent. Positive Y is left in Blender coordinates.
"""
from hashlib import sha256
import json
from pathlib import Path
import math

HERE=Path(__file__).resolve().parent
SHEET='5230820f85f59a24cee49768663f3dac58b18021b54510fb6388188c94fece3c'
INK=dict(white=(.792,.794,.785),yellow=(.902,.664,.021),red=(.614,.008,.015),
         black=(.006,.006,.008))
# Ink, worn density, powder on the tread, extra grazing response.
SURVEY={
    'mercedes':('black',.98,.0042,.283),
    'ferrari':('yellow',.88,.0082,.271),
    'mclaren':('yellow',.61,.005,.122),
    'redbull':('yellow',.763,.0102,.151),
    'aston_martin':('white',.609,.0049,.175),
    'alpine':('black',1.,.012,.159),
    'williams':('red',.423,.0074,.148),
    'rb':('yellow',.96,.0068,.153),
    'haas':('yellow',.97,.0041,.174),
    'audi':('black',.961,.0067,.228),
    'cadillac':('black',.97,.0038,.182),
}
# On the registered obliques the dust on the contact surface and the
# specular grazing response are independent of the sidewall stencil.
# Keep the shoulder calibration close to the oblique road photograph.
ANGLE={
    'alpine':('white',.21,.0261,.361),
    'williams':('white',.71,.0203,.356),
    'rb':('red',.91,.00755,.249),
    'audi':('white',.192,.00115,.113),
    'cadillac':('black',.94,.0201,.482),
}
HUB={
    'williams':'betway scores',
    'aston_martin':'CELSIUS',
    'alpine':'Magenta wheel lip',
    'cadillac':'Graphite wheel annulus',
}
FRAMES={'audi','mercedes','haas'}


def outfit(team,view):
    if view=='survey':return SURVEY[team]
    if view=='angle':return ANGLE.get(team)
    return None


def spec(team,view):
    entry=outfit(team,view)
    if entry is None:return None
    dye,strength,dust,fresnel=entry
    hub=HUB.get(team)
    if team=='alpine' and view=='survey':hub=None
    plate=hub and team in ('aston_martin','williams')
    rig=view=='survey' and team in FRAMES
    files=['track_compounds.py','track_weather.py']
    if rig:files.append('test_frames.py')
    if view=='survey':files.append('track_daylight.py')
    return dict(ink=dye,density=strength,dust=dust,reflection=fresnel,hub=hub,
                transfer=SHEET if plate else None,rack=rig,
                source={k:sha256((HERE/k).read_bytes()).hexdigest() for k in files})


def sidewall(t,dye,kit):
    """Remove the old chroma before printing. Preserve gaps and wear."""
    from photography import arithmetic as op,node,noise,remap,split,tinted
    from microfinish import ramp
    from track_finish import blend
    ink,strength,_,_=kit
    r,g,b=split(t,dye)
    # The old wordmark can be red, white or yellow. Luma alone would
    # attenuate the red stencil and multiplying pigments leaves a cast.
    p=op(t,'MAXIMUM',r,op(t,'MAXIMUM',g,b))
    transfer=ramp(t,p,.027,.548)
    rubber=(.0083,.0087,.0106,1.)
    position=node(t,'TexCoord').outputs['Object']
    bloom=noise(t,position,92.,3.1,.61)
    pigment=tinted(t,(*INK[ink],1.),remap(t,bloom,.36,1.19))
    if ink!='black':pigment=blend(t,strength,rubber,pigment)
    return blend(t,transfer,dye,pigment)


def decorate(t,b,car,axle,side,stock):
    from photography import arithmetic as op,node,wire,split,remap
    from microfinish import ramp,linked
    from track_finish import blend
    from track_test_tyres import annulus
    xyz=node(t,'TexCoord',label='Wheel-local registration').outputs['Object']
    x,y,z=split(t,xyz)
    origin=car.front*.001 if not axle else 1.745
    angle=math.radians(2.85 if not axle else 1.35)
    dx=op(t,'MULTIPLY',op(t,'SUBTRACT',x,origin),-side)
    dy=op(t,'SUBTRACT',op(t,'MULTIPLY',y,side),.784 if not axle else .744)
    dz=op(t,'SUBTRACT',z,.353 if not axle else .355)
    h=op(t,'SUBTRACT',op(t,'MULTIPLY',dz,math.cos(angle)),op(t,'MULTIPLY',dy,math.sin(angle)))
    r=op(t,'MULTIPLY',op(t,'SQRT',op(t,'ADD',op(t,'MULTIPLY',h,h),op(t,'MULTIPLY',dx,dx))),1.e3)
    face=ramp(t,dy,.114 if not axle else .16,.121 if not axle else .167)
    area=op(t,'MULTIPLY',face,annulus(t,r,183.5,34.,1.4))
    black=(.0041,.0045,.0067,1.)
    base=linked(b,'Base Color')
    if stock is not None:
        # Measure circumference about the actual inclined spindle.
        turn=op(t,'ARCTAN2',dx,h)
        u=remap(t,turn,.5,.5+1./math.tau)
        strip=(0 if car.id=='aston_martin' else 2)+axle
        v=remap(t,op(t,'SUBTRACT',r,184.),.875-.25*strip,.875-.25*strip+.25/68.)
        coord=node(t,'CombineXYZ')
        wire(t,coord,'X',u)
        wire(t,coord,'Y',v)
        art=node(t,'TexImage',image=stock,label=HUB[car.id]+' • rim film',extension='REPEAT')
        wire(t,art,'Vector',coord.outputs[0])
        mask=op(t,'MULTIPLY',area,art.outputs['Alpha'])
        base=blend(t,area,base,black)
        wire(t,b,'Base Color',blend(t,mask,base,art.outputs['Color']))
        for key,value in [('Metallic',.038),('Roughness',.355)]:
            field=linked(b,key)
            delta=op(t,'SUBTRACT',value,field)
            wire(t,b,key,op(t,'ADD',field,op(t,'MULTIPLY',mask,delta)))
    elif car.id=='alpine':
        band=op(t,'MULTIPLY',face,annulus(t,r,201.,8.44,2.49))
        wire(t,b,'Base Color',blend(t,band,base,(.786,.063,.327,1.)))
    elif car.id=='cadillac':
        wire(t,b,'Base Color',blend(t,area,base,black))



def flow_paint(body):
    """Local fluorescent traces in the MAC-26 test photograph only.

    Follow the two stationary fences and floor shoulders in object space.
    The streak directions are visual estimates. They do not represent CFD.
    """
    from photography import arithmetic as op,node,noise,remap,split,tinted,wire
    from microfinish import linked,ramp
    from track_finish import blend
    applied=[]
    for group in (3,4,7):
        for obj in body.children[group].objects:
            if obj.type!='MESH':continue
            stock=obj.material_slots[0]
            family=stock.material.name.split('.')[0]
            if family not in ('Twill carbon','Livery'):continue
            if group!=7 and family!='Livery':continue
            mat=stock.material.copy()
            mat.name='Tracer • '+mat.name
            stock.link='OBJECT'
            stock.material=mat
            t=mat.node_tree
            b=t.nodes.get('Principled BSDF')
            coord=node(t,'TexCoord',label='Coating runout').outputs['Object']
            x,sy,z=split(t,coord)
            y=op(t,'ABSOLUTE',sy)
            def add(a,b):return op(t,'ADD',a,b)
            def mul(a,b):return op(t,'MULTIPLY',a,b)
            # Break up the trailing edge as the coating runs onto the lip.
            lateral=add(y,mul(op(t,'SINE',mul(add(x,.69),2.93)),.041))
            run=node(t,'CombineXYZ')
            wire(t,run,'X',mul(x,.351))
            wire(t,run,'Y',mul(lateral,11.3))
            wire(t,run,'Z',mul(z,29.8))
            threads=noise(t,run.outputs[0],8.6,4.09,.531)
            fine=noise(t,run.outputs[0],32.7,2.63,.596)
            fuel=add(remap(t,threads,-.436,.695),remap(t,fine,-.184,.263))
            starts=ramp(t,y,.539,.794)
            if group==7:
                tail=add(add(x,.243 if family=='Livery' else .116),remap(t,y,.363,-.299))
                cover=mul(starts,ramp(t,add(tail,mul(-.86,fuel)),-.562,.174,1.,0.))
                depth=ramp(t,z,.086,.168,.978,.002)
                # Most of the upright stays black. On its outboard face only
                # the leading return and very top catch the wet tracer.
                if family=='Livery':
                    front=ramp(t,x,-1.005,-.977,.737,.009)
                    # The top edge has a rising leading corner, then tapers
                    # away over the rear third of the fin. Follow the bevel.
                    u=op(t,'MAXIMUM',0.,add(x,.842))
                    height=add(.359,mul(-.412,mul(u,u)))
                    lip=ramp(t,add(z,mul(-1.,height)),-.015,.003,0.,.774)
                    depth=op(t,'MAXIMUM',depth,op(t,'MAXIMUM',front,lip))
                else:
                    # Restrict the strong green film to the upper floor skin.
                    nz=split(t,node(t,'NewGeometry').outputs['Normal'])[2]
                    horizontal=ramp(t,nz,.051,.773,.275,1.)
                    streaks=ramp(t,fuel,.074,.422,.521,1.14)
                    depth=mul(mul(depth,horizontal),streaks)
                edge=remap(t,threads,.416,1.117)
                coverage=op(t,'MINIMUM',1.,mul(cover,mul(depth,edge)))
            else:
                # Just a few fine filaments climb onto the lower sidewall.
                contour=add(add(z,mul(x,.097)),remap(t,threads,-.022,.022))
                shade=ramp(t,contour,.084,.179,1.,0.)
                streaks=ramp(t,fuel,.339,.509,0.,.111)
                coverage=mul(mul(starts,shade),streaks)
            fluid=tinted(t,(.012,.781,.024,1.),remap(t,threads,.453,1.33))
            wire(t,b,'Base Color',blend(t,coverage,linked(b,'Base Color'),fluid))
            for key,number in [('Roughness',.227),('Metallic',.019)]:
                socket=b.inputs[key]
                old=linked(b,key) if socket.is_linked else socket.default_value
                wire(t,b,key,add(old,mul(coverage,op(t,'SUBTRACT',number,old))))
            applied.append(obj.name)
    if len(applied)!=4:raise ValueError(('Missing paint surfaces',applied))
    return applied


def install(scene,car,view):
    import bpy
    plan=spec(car.id,view)
    if plan is None:return
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    print('Running gear',car.code,view,plan['ink'],plan['hub'],flush=True)
    row=dict(plan=plan,rims=0,probes=None)
    if plan['hub']:
        overlay=None
        if plan['transfer']:
            file=HERE/'EventRims.png'
            if sha256(file.read_bytes()).hexdigest()!=SHEET:raise ValueError('Wrong wheel decals')
            overlay=bpy.data.images.load(str(file),check_existing=False)
            overlay.pack()
        for i,group in enumerate(list(body.children)[8:12]):
            # The removable annulus carries the stencil, never the tyre or
            # the upright. This material travels with the animated rotor.
            parts=[o for o in group.objects if o.type=='MESH' and
                   o.material_slots[0].material.name.startswith('Livery.')]
            if len(parts)!=1:raise ValueError(('Wheel annulus',group.name,len(parts)))
            obj=parts[0]
            slot=obj.material_slots[0]
            copy=slot.material.copy()
            slot.link='OBJECT'
            slot.material=copy
            tree=copy.node_tree
            decorate(tree,tree.nodes.get('Principled BSDF'),car,i//2,1 if i%2==0 else -1,overlay)
            row['rims']+=1
    if car.id=='cadillac' and view=='survey':
        row['tracer']=flow_paint(body)
    if plan['rack']:
        from track_road import Set
        from test_frames import survey_rake
        stage=Set(scene,car.code+' • Removable pressure rakes')
        row['probes']=survey_rake(stage,body,car.id)
    scene['Test configuration']=json.dumps(row,ensure_ascii=False,separators=(',',':'))
