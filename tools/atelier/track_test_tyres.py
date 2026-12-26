"""Sakhir wheel finishes, separate from the Grand Prix assemblies.

The finish schedule follows the two side-view contact sheets. It describes
paint and bare metal in wheel-local millimetres. No image textures from the
surveys enter the scene. The coloured lettering, forged webs and witness
marks receive actual shutter integration about the inclined spindle.
"""
import math
import numpy as np

from photography import node,wire,arithmetic as op,noise,remap,tinted,split
from track_finish import blend
from microfinish import linked,vec,ramp

# Linear pigment estimates. Sidewall transfer density and rubber dust.
INK={
    'mercedes':((.975,.993,1.),.425,.011),
    'ferrari':((.912,.923,1.),.074,.0044),
    'mclaren':((.969,.967,1.),.147,.0102),
    'redbull':((.986,.98,.997),.281,.0061),
    'aston_martin':((.85,.033,.065),.21,.0044),
    'alpine':((.811,.873,1.),.286,.0287),
    'williams':((1.,.384,.008),.239,.004),
    'rb':((1.,.611,.029),.341,.0032),
    'haas':((.072,.568,.102),.537,.0051),
    'audi':((.898,.942,1.),.278,.0136),
    'cadillac':((.823,.843,1.),.069,.0038)
}

# Spindle witness, position and half width of the lock indicator.
GREEN=(.108,.762,.053,1.)
GOLD=(.976,.756,.024,1.)
LIME=(.694,.948,.007,1.)
TITANIUM=(.284,.294,.333,1.)
BLACK=(.0012,.0013,.0016,1.)
LOCK={
    'mercedes':(GREEN,54.,1.8,(.051,.034,.033,1.)),
    'ferrari':(GREEN,66.,4.7,GOLD),
    'mclaren':((.694,.627,.488,1.),65.,8.6,LIME),
    'redbull':((.821,1.,.127,1.),54.,4.,LIME),
    'aston_martin':(LIME,54.,2.1,(.112,.092,.027,1.)),
    'alpine':((.021,.168,.054,1.),42.,2.4,(.075,.092,.042,1.)),
    'williams':(GREEN,47.,2.3,(.185,.148,.054,1.)),
    'rb':(TITANIUM,65.,5.4,(.471,.019,.058,1.)),
    'haas':(GREEN,44.,2.8,(.116,.142,.045,1.)),
    'audi':(LIME,42.,4.1,(.694,.791,.167,1.)),
    'cadillac':(GREEN,39.,1.6,(.009,.097,.054,1.))
}

# Nominal outboard annulus pigments, with the carrier still visible on
# its inner edge. The McLaren sector wheel uses the original angular dye.
FACE={
    'mercedes':((.021,.022,.027,1.),168.,7.),
    'ferrari':((.006,.007,.011,1.),169.,4.),
    'mclaren':(None,180.,22.),
    'redbull':((.007,.014,.122,1.),218.,4.),
    'aston_martin':((.116,.103,.169,1.),173.,12.),
    'alpine':((.012,.012,.013,1.),187.,6.),
    'williams':((.188,.109,.167,1.),176.,16.),
    'rb':((.007,.009,.043,1.),169.,2.),
    'haas':((.009,.01,.018,1.),176.,6.),
    'audi':((.077,.082,.091,1.),168.,8.),
    'cadillac':((.014,.016,.024,1.),164.,3.)
}


# Anodised magnesium in the wells and the low-sheen paint between
# the transfer and bead. Separate pigments for the 2026 test assemblies.
# Values are estimates of linear base colour, not image brightness.
FINISH={
    'mercedes':(.007,.009,.0062),'ferrari':(.015,.011,.008),
    'mclaren':(.023,.009,.0089),'redbull':(.015,.011,.009),
    'aston_martin':(.015,.008,.0056),'alpine':(.033,.028,.0217),
    'williams':(.009,.005,.0051),'rb':(.017,.012,.0052),
    'haas':(.003,.009,.0083),'audi':(.023,.035,.0147),
    'cadillac':(.024,.009,.0056)
}


def smoke(x):
    return (.929*x,.969*x,1.123*x,1.)


def radius(t):
    n=node(t,'Attribute',attribute_name='Wheel radius mm',label='Radius in spindle plane')
    return n.outputs['Fac']


def annulus(t,r,centre,half,feather=1.2):
    d=op(t,'ABSOLUTE',op(t,'SUBTRACT',r,centre))
    return ramp(t,d,half-feather,half+feather,1.,0.)


def coat(t,b,key,value):
    for link in list(b.inputs[key].links):t.links.remove(link)
    wire(t,b,key,value)


def test_tyre(m,car):
    from track_weather import scuffed_rubber
    t=m.node_tree
    b=t.nodes.get('Principled BSDF')
    dye=linked(b,'Base Color')
    red,green,blue=split(t,dye)
    peak=op(t,'MAXIMUM',op(t,'MAXIMUM',red,green),blue)
    ink=ramp(t,peak,.037,.763)
    scuffed_rubber(m,'ferrari')
    r=radius(t)
    pos=node(t,'TexCoord').outputs['Object']
    pigment,density,depth=INK[car.id]
    dust=noise(t,vec(t,'MULTIPLY',pos,(.791,7.19,.823)),14.71,4.97,.61)
    # Clear the GP colour without throwing away its original stencil.
    black=FINISH[car.id][2]
    wall=tinted(t,smoke(black),remap(t,dust,.52,1.59))
    edge=ramp(t,r,318.,350.)
    wall=tinted(t,wall,remap(t,edge,1.,.52))
    powder=op(t,'MULTIPLY',annulus(t,r,290.,30.,17.),
              ramp(t,dust,.22,.78,.21*depth,2.44*depth))
    chalk=tinted(t,(.837,.863,1.,1.),powder)
    transfer=op(t,'MULTIPLY',ink,remap(t,dust,density*.23,density*1.75))
    transfer=op(t,'MULTIPLY',transfer,annulus(t,r,288.,21.,13.))
    rubber=blend(t,transfer,vec(t,'ADD',wall,chalk),(*pigment,1.))
    # Narrow rubbed bead and the seam at the edge of the mould, followed
    # by the darker band where the lettering wears off at the shoulder.
    seam=op(t,'ADD',annulus(t,r,260.,1.6),annulus(t,r,314.,1.43))
    rubber=tinted(t,rubber,remap(t,seam,1.,1.68))
    face=op(t,'ABSOLUTE',split(t,node(t,'NewGeometry').outputs['Normal'])[1])
    side=ramp(t,face,.234,.76)
    wire(t,b,'Base Color',blend(t,side,linked(b,'Base Color'),rubber))
    spec=op(t,'ADD',remap(t,seam,.125,.296),op(t,'MULTIPLY',edge,.134))
    rough=op(t,'ADD',remap(t,dust,.272,.493),remap(t,seam,.002,-.073))
    for name,new in [('Specular IOR Level',spec),('Roughness',rough)]:
        old=linked(b,name)
        wire(t,b,name,op(t,'ADD',op(t,'MULTIPLY',old,remap(t,side,1.,0.)),op(t,'MULTIPLY',new,side)))


def composite(t,b,team):
    r=radius(t)
    pin,position,half,paint=LOCK[team]
    stripe=annulus(t,r,position,half,.88)
    print_,centre,span=FACE[team]
    mask=annulus(t,r,centre,span,2.4)
    if print_ is None:
        print_=node(t,'Attribute',attribute_name='Chromatic wheel').outputs['Color']
    forged,disc,_=FINISH[team]
    base=blend(t,ramp(t,r,74.,153.),smoke(.59*forged),smoke(disc))
    dye=blend(t,mask,base,print_)
    bias=annulus(t,r,209.,1.8)
    if team=='rb':
        dye=blend(t,ramp(t,r,151.,162.,1.,0.),dye,(.52,.55,.813,1.))
    if team=='redbull':
        bias=annulus(t,r,216.,3.)
        lip=(.014,.026,.241,1.)
    elif team=='rb':lip=(.453,.539,.844,1.)
    else:lip=(.062,.071,.084,1.)
    dye=blend(t,bias,dye,lip)
    if team=='rb':
        dye=blend(t,annulus(t,r,235.,6.),dye,(.816,.831,1.,1.))
    # The drive dogs are darker than the cap. The witness mark occupies
    # only the centre button rather than the whole axle nut.
    nut=(.028,.034,.012,1.) if team in ('audi','cadillac') else (.021,.006,.003,1.)
    if team=='aston_martin':nut=(.008,.011,.006,1.)
    if team=='audi':nut=(.132,.153,.041,1.)
    if team=='mclaren':nut=(.086,.059,.056,1.)
    if team=='redbull':nut=(.127,.109,.017,1.)
    if team=='rb':nut=(.013,.016,.028,1.)
    dye=blend(t,ramp(t,r,31.,39.,1.,0.),dye,nut)
    dye=blend(t,stripe,dye,paint)
    dye=blend(t,ramp(t,r,8.7,13.,1.,0.),dye,pin)
    ink=op(t,'MAXIMUM',op(t,'MAXIMUM',mask,stripe),ramp(t,r,9.,11.,1.,0.))
    coat(t,b,'Base Color',dye)
    coat(t,b,'Metallic',remap(t,ink,.718,.217))
    coat(t,b,'Roughness',remap(t,ink,.386,.289))
    coat(t,b,'Specular IOR Level',remap(t,ink,.095,.183))
    coat(t,b,'Coat Weight',remap(t,ink,.121,.153))
    coat(t,b,'Coat Roughness',.226)


def magnesium(t,b,team):
    r=radius(t)
    # Black anodised wheel centre and differently coloured rim edges.
    web=smoke(FINISH[team][0])
    if team=='rb':web=(.522,.574,.868,1.)
    shoulder=ramp(t,r,135.,160.)
    base=blend(t,shoulder,web,smoke(FINISH[team][1]))
    rim=annulus(t,r,234.,8.6 if team=='rb' else 4.3)
    colour=(.055,.058,.071,1.)
    if team=='mercedes':colour=(.098,.104,.128,1.)
    if team=='rb':colour=(.723,.799,.938,1.)
    if team=='redbull':colour=(.026,.044,.373,1.)
    base=blend(t,rim,base,colour)
    pin,position,half,paint=LOCK[team]
    ring=annulus(t,r,position,half)
    dye=blend(t,ring,base,paint)
    coat(t,b,'Base Color',dye)
    coat(t,b,'Metallic',.177 if team=='rb' else remap(t,op(t,'MAXIMUM',ring,rim),.803,.221))
    coat(t,b,'Specular IOR Level',.126)
    coat(t,b,'Roughness',remap(t,shoulder,.311,.21))


def sectors(mesh,azimuth):
    # Lime on the trailing edge, aqua under the hub, blue on the leading
    # edge, magenta above. Use the angular paint reference *before* the
    # motion integration. The transfer turns with the insert.
    keys=np.array([(0.,.041,.139,.642),(.67,.097,.122,.59),
                   (1.61,.144,.126,.39),(2.38,.311,.139,.166),
                   (3.13,.644,.461,.095),(3.94,.116,.495,.273),
                   (4.82,.036,.347,.541),(5.71,.032,.142,.553),
                   (math.tau,.041,.139,.642)])
    colours=np.ones((len(azimuth),4),dtype=np.float32)
    for j in range(3):
        colours[:,j]=np.interp(azimuth%math.tau,keys[:,0],keys[:,j+1])
    attr=mesh.color_attributes.new('Chromatic wheel','FLOAT_COLOR','POINT')
    attr.data.foreach_set('color',colours.ravel())


def survey_wheels(scene,car,*,attributes_only=False):
    body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
    copies={}
    for i in range(4):
        side=1 if i%2==0 else -1
        front=i<2
        x,y,z=(car.front*.001,side*.784,.353) if front else (1.745,side*.744,.355)
        a=math.radians(2.85 if front else 1.35)*side
        count=0
        for part in body.children[8+i].objects:
            mesh=part.data
            material=mesh.materials[0]
            key=material.name.split('.')[0]
            if key not in ('Livery','Slick','Anodised alloy'):continue
            pts=np.empty((len(mesh.vertices),3),dtype=np.float32)
            mesh.vertices.foreach_get('co',pts.ravel())
            local=(pts[:,2]-z)*math.cos(a)-(pts[:,1]-y)*math.sin(a)
            values=np.hypot(pts[:,0]-x,local)*1000.
            attr=mesh.attributes.new('Wheel radius mm','FLOAT','POINT')
            attr.data.foreach_set('value',values)
            # The loaded contact patch sits up to four mm below
            # the free rolling radius on the outside of the camber.
            peak=values.max()
            expected={'Slick':352.5 if front else 355.,'Livery':236.73,'Anodised alloy':248.}
            tolerance=5.2 if key=='Slick' else .46
            if abs(peak-expected[key])>tolerance:
                raise ValueError('Uncentred spindle in %s (%.3f mm)'%(part.name,peak))
            if car.id=='mclaren' and key=='Livery':
                sectors(mesh,np.arctan2(local,-side*(pts[:,0]-x)))
            # The master supplies the same wheel coordinates to every
            # linked camera. Only the panning camera uses the test finish.
            if attributes_only:
                count+=1
                continue
            if key not in copies:
                copy=material.copy()
                copy.name='Slick.Sakhir' if key=='Slick' else 'Sakhir • '+key
                copies[key]=copy
                tree=copy.node_tree
                bsdf=tree.nodes.get('Principled BSDF')
                if key=='Slick':test_tyre(copy,car)
                elif key=='Livery':composite(tree,bsdf,car.id)
                else:magnesium(tree,bsdf,car.id)
            mesh.materials[0]=copies[key]
            count+=1
        if count!=3:raise ValueError('Missing wheel face, alloy or rubber')
    if not attributes_only:scene['Wheel arrangement']='Sakhir • '+car.code
    check_wheel_fields(scene,car)


def check_wheel_fields(scene,car):
    """A missing float input silently paints the entire rim as the pin."""
    body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
    for i in range(4):
        seen=set()
        for ob in body.children[8+i].objects:
            if ob.type!='MESH':continue
            mesh=ob.data
            key=ob.material_slots[0].material.name.replace('Sakhir • ','').split('.')[0]
            if key not in ('Livery','Anodised alloy','Slick'):continue
            radius=mesh.attributes.get('Wheel radius mm')
            if not radius or radius.domain!='POINT' or radius.data_type!='FLOAT':
                raise ValueError('Missing wheel radii on '+ob.name)
            values=np.empty(len(mesh.vertices),dtype=np.float32)
            radius.data.foreach_get('value',values)
            peak={'Livery':236.73,'Anodised alloy':248.,'Slick':352.5 if i<2 else 355.}[key]
            if not (np.isfinite(values).all() and np.ptp(values) > 5. and
                    abs(values.max()-peak)<(5.2 if key=='Slick' else .46)):
                raise ValueError('Invalid wheel radii on '+ob.name)
            if car.id=='mclaren' and key=='Livery':
                sectors=mesh.color_attributes.get('Chromatic wheel')
                if not sectors or sectors.domain!='POINT':raise ValueError('Missing split colour')
                rgba=np.empty((len(mesh.vertices),4),dtype=np.float32)
                sectors.data.foreach_get('color',rgba.ravel())
                if not np.all(np.ptp(rgba[:,:3],axis=0)>.2):raise ValueError('Lost angular dye')
            seen.add(key)
        if len(seen)!=3:raise ValueError('Incomplete wheel records')
