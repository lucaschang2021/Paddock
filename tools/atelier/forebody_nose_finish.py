"""Local sponsor registration and material transitions on the eleven nose tips.

Use the same developed projection as the live model. The number ring and
the three-colour crest are part of the top print, not separate meshes.
World lighting and previously approved components remain untouched.
"""
from pathlib import Path
import os
import hashlib
import json
import subprocess
import bpy
from forebody_enamel import Coat,TARGET,wire
from forebody_front_field import digest

SOURCE=Path(__file__).resolve().parent
TAG='End finish'
def label(code):return code+' / developed front print'
TRANSFER={
    "W17": "52f956e0b3a01cd851b1148687a86d551ca9d81edea7240bdc8d44e41081a5d5",
    "SF-26": "12ea145764858ee6bcc453e291bc0f2b98bae2399004edab05dc6320de7b08b2",
    "MCL40": "855645272915b6511cb9eae8bf54e4403b8a793312b85a40366f130865636377",
    "RB22": "454a08004ad7b38d08aca426cff2624ffd38ed95bbfffeb604c21c5ba3896f5f",
    "AMR26": "385cd7cfa404670b5ea96ecda6d4f52f16dcc9af5240066717ea59719daf2899",
    "A526": "93f0e8a8dbd861895c09d8cd300d2647948045c74f102eb7ed1910561b15260b",
    "FW48": "198d95091745fd2a2ac0b5b7bec8223ce31a89d84a5010d567ac30d9f2dbb021",
    "VCARB-03": "f338b19b438dfee4044193079238ff30256f53b101efaf5ada1b6fad9f9a0aef",
    "VF-26": "33dc07c03e1f37c819e7ce70c1e926e83c840f92b73c6a1ca32ea44b00caa672",
    "R26": "627618da2026b57d2a12b4f39b946c0378baa2189761856c910e23ba973e1315",
    "MAC-26": "23cdc5c5812b49175ddda71f5d5e6ff9abbd43d63d8c3c2598299b84374df557"
}
SUPPORT=tuple(TRANSFER)

# Print windows are in vehicle metres and follow the positive transverse
# crown. Datum is the engraved sheet origin, not the reshaped front edge.
# Start, end and half-span guide the overlap with the older flank prints.
REGISTER={
    'W17':     (2.886,.276,1.861,.079,'aeb3ba',(.221,.235,.320,.105,.746)),
    'MCL40':   (2.792,.012,1.709,.071,'ff8d09',(.342,.166,.076,.223,.047)),
    'AMR26':   (2.889,.106,2.010,.080,'005c54',(.255,.242,.232,.137,.650)),
    'A526':    (2.886,.089,2.015,.074,'f486b5',(.296,.222,.288,.158,.199)),
    'FW48':    (2.854,.009,2.010,.098,'0959d3',(.309,.182,.238,.208,.582)),
    'VCARB-03':(2.843,.084,1.825,.058,'f7f6f0',(.331,.155,.237,.19,.040)),
    'VF-26':   (2.890,.012,2.108,.067,'f2f3f2',(.284,.219,.144,.174,.174)),
    'R26':     (2.891,.016,1.748,.077,'a8a8ab',(.206,.207,.315,.121,.740)),
    'MAC-26':  (2.889,.024,1.871,.075,'ecece8',(.301,.216,.193,.144,.228))}


def image(root,code):
    if label(code) in bpy.data.images:
        im=bpy.data.images[label(code)]
        assert not im.is_missing
        return im
    # Retain one compact, editable front transfer alongside the linked
    # studio files. A mobile lens reuses this relative asset as well.
    current=Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    path=root/(code+'-NosePrint.png')
    assert path.parent.resolve()==path.parent and not path.is_symlink()
    spec=json.loads((current/'checks'/'DrivePigments.json').read_bytes())
    assert digest(SOURCE/'nose_print.py')==spec['sources']['nose_print.py']
    if not path.exists():
        stock=current/'pack'/(code+'.png')
        assert digest(stock)==spec['cars'][code]['file']
        crop="""import sys
from PIL import Image
with Image.open(sys.argv[1])as f:
 assert f.size==(4096,3072)
 f.crop((120,1664,2264,2272)).convert('RGB').save(sys.stdout.buffer,format='PNG')
"""
        data=subprocess.check_output([os.environ['ATELIER_FIT_PY'],'-B','-c',crop,str(stock)],timeout=90)
        assert data.startswith(b'\x89PNG') and len(data)<1200000
        assert hashlib.sha256(data).hexdigest()==TRANSFER[code]
        with path.open('xb')as fp:fp.write(data)
    assert digest(path)==TRANSFER[code]
    im=bpy.data.images.load(str(path),check_existing=False)
    im.name=label(code)
    assert tuple(im.size)==(2144,608) and not im.is_missing
    im['Substrate']=spec['cars'][code]['file']
    im['Print SHA']=TRANSFER[code]
    return im


class Details(Coat):
    def __init__(self,code,root):
        g=self.g=bpy.data.node_groups.new('Race details / '+code,'ShaderNodeTree')
        for direction in ('INPUT','OUTPUT'):
            for i,key in enumerate(TARGET):
                sock=g.interface.new_socket(name=key,in_out=direction,
                                            socket_type='NodeSocketFloat'if i else 'NodeSocketColor')
                if i:sock.min_value=0.;sock.max_value=1.
        if code=='SF-26':g.interface.new_socket(name='Lay-up',in_out='OUTPUT',socket_type='NodeSocketFloat')
        start=g.nodes.new('NodeGroupInput')
        stop=g.nodes.new('NodeGroupOutput')
        self.col,*self.resin=list(start.outputs)[:len(TARGET)]
        x,y,h=self.xyz(self.node('TexCoord','Local metres').outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        if code=='SF-26':self.ferrari(x,y,h,z,root)
        elif code=='RB22':self.redbull(x,y,h,z,root)
        else:self.deck(code,x,y,h,z,root)
        for key,v in zip(TARGET,[self.col]+self.resin,strict=True):wire(g,v,stop.inputs[key])
        if code=='SF-26':wire(g,self.relief,stop.inputs['Lay-up'])
        self.layout(stop)

    def lay(self,t,col,spec,name):
        if col is not None:self.col=self.mix(t,self.col,col,label=name)
        for i,d in enumerate(spec):
            self.resin[i]=self.plus(t,self.sub(d,self.resin[i]),self.resin[i])

    def deck(self,code,x,y,h,z,root):
        datum,edge,end,span,tint,coating=REGISTER[code]
        mul,add,sub,step=self.mul,self.add,self.sub,self.ramp
        station=add(x,datum)
        roll=self.node('CombineXYZ',code+' / longitudinal registration')
        wire(self.g,self.plus(x,1./2.144,2.860/2.144),roll.inputs[0])
        wire(self.g,self.plus(y,1./.608,.5),roll.inputs[1])
        plate=self.node('TexImage',code+' / registered upper print',image=image(root,code),
                        extension='EXTEND',interpolation='Linear')
        wire(self.g,roll.outputs[0],plate.inputs['Vector'])
        ink=plate.outputs['Color']
        r,g,b=self.xyz(ink)
        maximum=lambda a,b:self.calc('MAXIMUM',a,b)
        minimum=lambda a,b:self.calc('MINIMUM',a,b)
        light=minimum(minimum(r,g),b)
        high=maximum(maximum(r,g),b)
        normal=self.xyz(self.node('NewGeometry','Upper skin / surface normal').outputs['Normal'])[2]
        upper=step(.20,.38,normal)
        shoulder=self.plus(station,.022,span)
        width=self.plus(step(.941,1.679,station),.033,shoulder)
        # Keep the lower wing, instrument pods and lateral vinyl clear.
        # Adhesive follows the roll on the centre pad only.
        if code=='VCARB-03':
            width=self.plus(step(.635,.91,station),.052,width)
        if code=='MCL40':
            width=self.plus(step(.253,.551,station),.009,width)
        if code=='MAC-26':
            width=self.plus(step(.766,1.454,station),.030,width)
        if code=='FW48':
            width=self.plus(step(.53,.19,station),.019,width)
        if code=='VF-26':
            width=self.plus(step(1.539,1.998,station),.084,width)
        layout=mul(step(edge-.009,edge+.005,station),step(end+.055,end-.006,station),
                   step(.012,-.002,sub(z,width)),upper,step(.163,.217,h))
        if code=='VCARB-03':
            # Preserve the two red shoulders and the unbroken top of the sun.
            patch=mul(step(.216,.194,station),step(.059,.047,z))
            layout=mul(layout,maximum(patch,step(.637,.652,station)))
        # A dry transfer and the unprinted substrate reflect differently.
        # The texture holds pigment only. No light is baked into the file.
        if code=='W17':
            ground=mul(step(.142,.458,light),step(.836,.675,high))
        elif code=='MCL40':
            ground=mul(step(.719,.969,r),step(.053,.130,g),step(.033,.009,b))
            tint=self.mix(step(.274,.409,station),'f56909',tint,label='Speedmark / papaya')
        elif code=='AMR26':
            ground=mul(step(.027,.089,g),step(.034,.008,r),step(.191,.084,b))
        elif code=='A526':
            ground=mul(step(.391,.749,r),step(.457,.26,g),step(.138,.339,b))
        elif code=='FW48':
            ground=mul(step(.28,.647,b),step(.042,.008,r),step(.131,.055,g))
        elif code in ('VF-26','VCARB-03','MAC-26'):
            ground=step(.542,.838,light)
        else:
            assert code=='R26'
            ground=mul(step(.19,.413,light),step(.581,.484,high))
        pigment=self.mix(ground,ink,tint,label=code+' / substrate')
        self.lay(layout,pigment,coating,'Upper laminate')
        print_film=(.413,.143,.056,.249,.013)if code in ('VF-26','MCL40','VCARB-03') else (.345,.196,.102,.204,.025)
        self.lay(mul(layout,sub(1.,ground)),None,print_film,'Fine lettering / satin polymer')
        if code=='W17':
            # A narrow continuous tape turns over both shoulders. Its datum
            # is the measured crown, independent of the texture seam and
            # the grained clearcoat normal on either side of the upper shell.
            t=mul(add(x,2.36),1./.49)
            crown=self.poly(t,.415083,.14029,-.037135,.01691,.021888,-.005318,-.008551)
            depth=sub(crown,h)
            run=mul(step(-2.766,-2.692,x),step(-1.876,-1.996,x),step(.061,.072,z))
            lift=step(-2.696,-2.229,x)
            start=self.plus(lift,-.005,.024)
            finish=self.plus(lift,.006,.041)
            outward=step(-.0012,.0012,sub(depth,start))
            tape=mul(run,outward,step(.001,-.001,sub(depth,finish)))
            lip=mul(run,step(-.001,.001,sub(depth,finish)),step(.059,.051,depth))
            self.lay(lip,'12151c',(.351,.197,.108,.173,.102),'Carbon below turquoise')
            self.lay(tape,'02bcb2',(.271,.222,.162,.151,.291),'Continuous turquoise shoulder')
        elif code=='FW48':
            # Two paint passes run all the way to the front: narrow red
            # vinyl and its much finer, warmer white keyline. Preserve the
            # satin finish of the fine lettering in the blue reflection.
            red=mul(layout,step(.28,.54,r),step(.119,.036,g),step(.171,.075,b))
            self.lay(red,'cb2532',(.328,.147,.113,.203,.059),'Scarlet 4 mm return')
        elif code=='VF-26':
            vinyl=mul(layout,step(.224,.059,high))
            self.lay(vinyl,None,(.534,.079,.026,.274,.006),'Low-sheen number and type')
            arming=mul(layout,step(1.62,1.678,station),step(.043,.022,high))
            cloth=self.mix(self.fabric(x,y,h),'151821','20232b',label='Charcoal upper return')
            self.lay(arming,cloth,(.491,.115,.048,.288,.042),'Satin twill above 31')
        elif code=='MCL40':
            carbon=mul(layout,step(.408,.288,station),step(.037,.009,high))
            cloth=self.mix(self.fabric(x,y,h),'0d0e12','222329',label='Black resin over twill')
            self.lay(carbon,cloth,(.393,.196,.066,.234,.082),'Black nose collar')
        elif code=='VCARB-03':
            yellow=mul(layout,step(.45,.235,station),step(.42,.794,r),step(.34,.471,g))
            self.lay(yellow,'ffbe14',(.334,.174,.191,.193,.083),'Yellow at the Ford oval')
        elif code=='A526':
            blue=mul(layout,step(.421,.321,station),step(.029,.114,sub(b,r)))
            self.lay(blue,None,(.298,.208,.265,.137,.601),'Sapphire collar')
        elif code=='MAC-26':
            # Follow the seven-degree fit of the measured crest rather
            # than the normal map. Stop short of the script on the cheek.
            t=mul(add(x,2.3669),1./.52)
            crown=self.poly(t,.44257905,.17149731,-.03126411,-.01321567,-.00867838,.01203439,.00847291,-.00810458)
            depth=sub(crown,h)
            run=mul(step(-2.854,-2.808,x),step(-1.904,-2.163,x),step(.069,.079,z))
            ridge=self.plus(step(-2.748,-2.482,x),.013,.012)
            key=mul(run,self.window(sub(depth,ridge),.0,.010,.0012))
            self.lay(key,'171921',(.321,.19,.168,.194,.279),'Continuous dark rail')
            patch=mul(layout,self.window(station,.979,1.105,.005))
            self.lay(patch,None,(.432,.118,.067,.239,.026),'Tricolour transfer')
            graphite=mul(layout,step(.790,1.221,station),step(.746,.226,high),
                         sub(1.,self.window(station,.978,1.109,.006)))
            self.lay(graphite,None,(.367,.182,.117,.229,.305),'Graphite beneath the number')
        elif code=='R26':
            red=mul(layout,step(.425,.761,r),step(.128,.014,g))
            self.lay(red,'ed0a14',(.338,.158,.099,.204,.035),'Signal red transfer')
            # The return above and below the five blades has a broader
            # specular lobe than the deck. The dark duct liner is a
            # separate material and is never part of this pass.
            tip=add(x,2.9064)
            land=mul(step(.039,.008,tip),step(.094,.062,z),step(.255,.241,h))
            tint=self.mix(step(.213,.233,h),'48494f','a5a5a9',label='Rolled titanium land')
            self.lay(land,tint,(.357,.177,.137,.237,.583),'Duct edge / satin')
            inspection=mul(layout,self.window(station,.123,.58,.024),step(.106,.063,z),
                           step(.36,.107,high))
            self.lay(inspection,'0e1015',(.429,.126,.056,.235,.020),'Ink inside the hairline')

    def ferrari(self,x,y,h,z,root):
        # The black apron runs under the badge, then turns up at the two
        # shoulders. Fold back by height, not by a view-dependent normal.
        mul,add,sub,ramp=self.mul,self.add,self.sub,self.ramp
        station=add(x,2.85835)
        rise=self.plus(ramp(.047,.085,z),.0046,.2216)
        fall=ramp(.218,.189,h)
        travel=sub(station,mul(fall,.079))
        region=mul(ramp(.07,.034,travel),ramp(.001,-.001,sub(h,rise)))
        # Replace the old small shield with the rectangular factory plate.
        # The developed axes are measured aft of the tip and to port.
        deck=mul(ramp(.272,.163,station),ramp(.199,.219,h),ramp(.109,.088,z))
        self.lay(deck,'d60a16',(.292,.215,.155,.164,.046),'Rosso / undercoat')
        # Use the registered track stencil for the full crown. A separate
        # high-resolution plate below keeps the fine prancing horse sharp.
        roll=self.node('CombineXYZ','SF-26 / upper development')
        wire(self.g,self.plus(x,1./2.144,2.860/2.144),roll.inputs[0])
        wire(self.g,self.plus(y,1./.608,.5),roll.inputs[1])
        plate=self.node('TexImage','SF-26 / No. 44',image=image(root,'SF-26'),extension='EXTEND',interpolation='Linear')
        wire(self.g,roll.outputs[0],plate.inputs['Vector'])
        upper=self.xyz(self.node('NewGeometry','Shoulder roll').outputs['Normal'])[2]
        flat=ramp(.14,.32,upper)
        throat=ramp(.63,.803,upper)
        weight=self.plus(ramp(-1.396,-1.168,x),sub(throat,flat),flat)
        centre=mul(ramp(.129,.182,station),ramp(-.720,-.809,x),weight,ramp(.237,.264,h))
        ink=plate.outputs[0]
        cr,cg,cb=self.xyz(ink)
        scarlet=mul(ramp(.29,.58,cr),ramp(.124,.012,cg),ramp(.15,.013,cb))
        ink=self.mix(scarlet,ink,'d60a16',label='Opaque lacquer / car 44')
        self.lay(centre,ink,(.298,.224,.158,.176,.044),'Axial print')
        transfer=mul(centre,sub(1.,scarlet))
        self.lay(transfer,None,(.353,.185,.116,.211,.015),'Dielectric transfers')
        uv=self.node('CombineXYZ','Ferrari / crown datum')
        wire(self.g,self.plus(y,-1./.033,.5),uv.inputs[0])
        wire(self.g,self.plus(sub(station,.04835),1./.055,.5),uv.inputs[1])
        mark=bpy.data.images.load(str(SOURCE/'CrestPrint.png'),check_existing=False)
        assert tuple(mark.size)==(152,244)
        mark.pack()
        mark.name='SF-26 / Factory plate'
        crest=self.node('TexImage','Ferrari / factory emblem',image=mark,
                        extension='CLIP',interpolation='Linear')
        wire(self.g,uv.outputs[0],crest.inputs[0])
        self.lay(mul(crest.outputs['Alpha'],ramp(.219,.226,h)),crest.outputs['Color'],
                 (.301,.188,.127,.189,.049),'Factory insignia')
        # The twill must not print through the thick red top layer at
        # the fold. Retain the visible weave of the exposed black return.
        self.relief=sub(1.,mul(ramp(.261,.142,station),self.plus(ramp(-.001,.0009,sub(h,rise)),.39,.609)))
        weave=self.fabric(x,y,h)
        twill=self.mix(weave,'090a0b','1d2024',label='Carbon / rolled perimeter')
        self.lay(region,twill,(.339,.201,.101,.174,.062),'Carbon apron')
        tube=mul(ramp(.0177,.017,z),ramp(.0058,.005,self.calc('ABSOLUTE',sub(h,.1960625))),
                 ramp(.00032,.0035,station),ramp(.018,.0155,station))
        self.lay(tube,'07070a',(.582,.103,.011,.311,.012),'Aperture / interior')

    def poly(self,x,*coefficients):
        q=coefficients[-1]
        for a in reversed(coefficients[:-1]):q=self.plus(q,x,a)
        return q

    def arc(self,x,z,h):
        # Arc length of the actual upper RB22 sections in track.glsl.
        bound=lambda a,lo,hi:self.calc('MINIMUM',hi,self.calc('MAXIMUM',lo,a))
        poly=self.poly
        t=bound(self.mul(self.add(x,2.225),1./.325),-1.,1.)
        crest=poly(t,.475742,.083968,.003510,.008171,-.016580,-.003116,.005565)
        fall=self.sub(crest,h)
        a=bound(self.mul(10.,fall),0.,1.675)
        dz=self.plus(z,10.,-1.)
        def section(base,lateral):
            return self.plus(dz,poly(t,*lateral),poly(t,*base))
        e0=section((-28.89638,22.27936,4.69875,-6.25773,-1.45349),(-42.12109,21.19454,-.90388))
        e1=section((196.54007,10.95037,5.15235,3.55524,.08098),(-109.82087,-36.32275,5.72586))
        e2=section((-109.42146,-16.68684,-6.26592,-1.20289),(66.42438,30.59660))
        e3=poly(t,19.38057,1.44173,-.28104)
        return self.plus(self.mul(.001,a),poly(a,e0,e1,e2,e3),z),fall

    def redbull(self,x,y,h,z,root):
        mul,add,sub,step,band=self.mul,self.add,self.sub,self.ramp,self.window
        arc,fall=self.arc(x,z,h)
        # One sheet per car, and one continuous sheet around both cheeks.
        roll=mul(step(-2.550,-2.493,x),step(-1.9,-1.992,x))
        s=self.plus(roll,sub(arc,z),z)
        uv=self.node('CombineXYZ','Roll under the endplate')
        wire(self.g,self.plus(x,1./2.144,2.860/2.144),uv.inputs[0])
        wire(self.g,self.plus(mul(self.calc('SIGN',y),s),1./.608,.5),uv.inputs[1])
        print_=self.node('TexImage','RB22 / No. 3',image=image(root,'RB22'),extension='EXTEND',interpolation='Linear')
        wire(self.g,uv.outputs[0],print_.inputs['Vector'])
        color=print_.outputs[0]
        r,g,b=self.xyz(color)
        upper=self.xyz(self.node('NewGeometry','Unwrapped crown').outputs['Normal'])[2]
        # A separate dark rim below the sun, and a fuller, warmer fold.
        lip=self.plus(mul(z,z),.777,.221)
        lower=add(.2424,mul(.396,add(x,2.55)))
        edge=self.calc('MAXIMUM',lip,lower)
        tip=mul(step(-2.452,-2.522,x),step(-.0015,.0015,sub(h,edge)),step(.127,.114,z))
        shoulder=mul(roll,step(.185,.173,fall),step(.278,.264,arc),step(.145,.120,z))
        deck=mul(step(-2.016,-1.94,x),step(-.77,-.90,x),step(.169,.142,z),step(.16,.35,upper))
        zone=self.calc('MAXIMUM',tip,self.calc('MAXIMUM',shoulder,deck))
        zone=self.calc('MAXIMUM',zone,mul(step(-.756,-.856,x),step(.122,.095,z),step(.35,.69,upper),
                                          step(-.002,.005,sub(h,lip))))
        self.lay(zone,color,(.367,.19,.086,.221,.056),'Developed centre and cheek')
        # Preserve multicolour marks. Limit the gloss of the red and
        # yellow transfers, and keep a faint twill under the blue binder.
        wild=step(-1.96,-2.08,x)
        sun=mul(zone,wild,step(.604,.875,r),step(.16,.41,g),step(.09,.031,b))
        face=self.mix(step(.027,.101,z),'ffd015','ff9a07',label='Sun wrap')
        self.lay(sun,face,(.393,.148,.074,.237,.021),'Satin yellow')
        red=mul(zone,wild,step(.19,.52,r),step(.153,.034,g),step(.147,.031,b))
        self.lay(red,'d60913',(.371,.169,.096,.229,.026),'Vermilion transfer')
        dark=mul(zone,step(.022,.008,r),step(.043,.014,g),step(.091,.033,b),
                 step(.006,.018,b),step(-2.49,-2.31,x))
        tow=self.fabric(x,y,h)
        twill=self.mix(tow,'090d20','1b2141',label='Navy / twill')
        self.lay(dark,twill,(.354,.207,.163,.210,.102),'Tinted resin')
        # The service lid and socket are separate, physical parts.
        # Keep the red subline of the Ford mark clear of the socket.
        small=mul(zone,band(x,-2.634,-2.573,.002),step(.056,.049,z),
                  step(.17,.36,r),step(.09,.015,g),step(.09,.044,b))
        self.lay(small,'b7122d',(.393,.181,.091,.243,.014),'Racing / red line')


def apply(sc,code,root,cache=None):
    if cache is None:cache={}
    assert TAG not in sc and code in SUPPORT
    result=0
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        if mat.get('Finish')!='Nose':continue
        assert not mat.library
        result+=1
        if TAG in mat:
            assert mat[TAG]==code
            continue
        b=mat.node_tree
        p,=[n for n in b.nodes if n.type=='BSDF_PRINCIPLED']
        if code not in cache:cache[code]=Details(code,root).g
        q=b.nodes.new('ShaderNodeGroup')
        q.node_tree=cache[code]
        q.label=TAG
        q.location=p.location
        q.width=287.
        q.use_custom_color=True
        q.color=(.26,.2,.11)
        p.location.x+=365.
        for n in b.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=365.
        for k in TARGET:
            dst=p.inputs[k]
            assert dst.is_linked
            wire(b,dst.links[0].from_socket,q.inputs[k])
            wire(b,q.outputs[k],dst)
        if code=='SF-26':
            bump=p.inputs['Normal'].links[0].from_node
            assert bump.type=='BUMP'and bump.label=='2 × 2 twill beneath resin'
            power=bump.inputs['Strength']
            limit=b.nodes.new('ShaderNodeMath')
            limit.operation='MULTIPLY'
            limit.location=(q.location.x,q.location.y-525.)
            limit.label='Insulated paint / raw return'
            wire(b,power.links[0].from_socket if power.is_linked else power.default_value,limit.inputs[0])
            wire(b,q.outputs['Lay-up'],limit.inputs[1])
            wire(b,limit.outputs[0],power)
            grain=b.nodes.new('ShaderNodeMath')
            grain.operation='MULTIPLY'
            grain.label='Axial highlight / polished paint'
            grain.location=(q.location.x+188.,q.location.y-525.)
            tilt=p.inputs['Anisotropic']
            wire(b,tilt.links[0].from_socket,grain.inputs[0])
            wire(b,q.outputs['Lay-up'],grain.inputs[1])
            wire(b,grain.outputs[0],tilt)
            # The older composite also carries a baked directional normal
            # upstream of the procedural bump. Suppress both at the paint
            # fold and retain the glossy flow layer on the clearcoat.
            raw=b.nodes.new('ShaderNodeNewGeometry')
            raw.location=(q.location.x-212.,q.location.y-794.)
            smooth=b.nodes.new('ShaderNodeMix')
            smooth.data_type='VECTOR'
            smooth.label='Primer / deck only'
            smooth.location=(q.location.x,q.location.y-794.)
            port=bump.inputs['Normal']
            wire(b,q.outputs['Lay-up'],smooth.inputs[0])
            wire(b,raw.outputs['Normal'],smooth.inputs[4])
            wire(b,port.links[0].from_socket,smooth.inputs[5])
            wire(b,smooth.outputs[1],port)
        mat[TAG]=code
    assert result
    sc[TAG]=code
    return inspect(sc,code)


def inspect(sc,code):
    assert sc[TAG]==code
    changes=[]
    for obj in sc.objects:
        if 'Original finish' not in obj or obj.active_material.get('Finish')!='Nose':continue
        mat=obj.active_material
        assert not mat.library and mat[TAG]==code
        p,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
        end,=[n for n in mat.node_tree.nodes if n.label==TAG]
        for key in TARGET:
            assert p.inputs[key].links[0].from_node==end and end.inputs[key].is_linked
        item=dict(nodes=len(end.node_tree.nodes))
        print_,=[q.image for q in end.node_tree.nodes if q.type=='TEX_IMAGE'and q.image.name==label(code)]
        h=digest(Path(bpy.path.abspath(print_.filepath)))
        if print_.packed_file:assert hashlib.sha256(print_.packed_file.data).hexdigest()==h
        assert not print_.is_missing and h==print_['Print SHA']==TRANSFER[code]
        item.update(plate=print_['Substrate'],transfer=h)
        if code=='SF-26':
            mark,=[q.image for q in end.node_tree.nodes if q.type=='TEX_IMAGE'and q.label=='Ferrari / factory emblem']
            h=digest(SOURCE/'CrestPrint.png')
            assert mark.packed_file and hashlib.sha256(mark.packed_file.data).hexdigest()==h
            limit=p.inputs['Normal'].links[0].from_node.inputs['Strength'].links[0].from_node
            assert limit.operation=='MULTIPLY'and limit.inputs[1].links[0].from_node==end
            assert p.inputs['Anisotropic'].links[0].from_node.inputs[1].links[0].from_node==end
            item.update(crest=h)
        changes.append(item)
    assert changes
    return sorted(changes,key=lambda item:item['nodes'])
