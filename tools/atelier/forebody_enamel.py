"""Panel-local clear lacquer, ink and exposed weave for the eleven cars.

The controller sits after the existing UV transfers and before the BSDF.
It reads chassis metres and scene-linear reflectance, never camera UV or
rendered pixels. Images and the mesh's custom normals remain linked. One
group per finish, shared by the matched and the independent cameras.
"""
from pathlib import Path
import json
from hashlib import sha256
import bpy

# Base level, roughness, dielectric strength, lacquer weight, lacquer
# spread, metal. The clear skin is tuned independently from the pigment.
PROFILES={
    'W17':      (.948,.98,.94,.96,.99,1.04),
    'SF-26':    (1.06,1.04,.95,.87,1.15,.89),
    'MCL40':    (1.02,1.06,.92,.83,1.16,.86),
    'RB22':     (.88,1.18,.78,.57,1.36,.58),
    'AMR26':    (1.018,.94,.96,1.035,.97,1.03),
    'A526':     (.89,1.04,.93,.88,1.09,.95),
    'FW48':     (1.05,1.,.97,.94,1.,1.01),
    'VCARB-03': (1.02,1.04,.95,.83,1.14,.86),
    'VF-26':    (1.01,1.02,.93,.86,1.12,.81),
    'R26':      (.96,1.01,.98,.91,1.04,1.03),
    'MAC-26':   (.96,1.04,.95,.84,1.19,.91)}
# Stem and probe are separate from the machined cap and the nose skin.
# Each measurement is the vertical plane through the instrument on this car.
PROBES={"W17":-1.6559000000000001,
        "SF-26":-1.7675,
        "MCL40":-1.6562999999999999,
        "RB22":-1.7498,
        "AMR26":-1.5615999999999999,
        "A526":-1.7717,
        "FW48":-1.8085,
        "VCARB-03":-1.7327000000000001,
        "VF-26":-1.7843,
        "R26":-1.7302,
        "MAC-26":-1.5648}
ARCH={
    'W17':      (.78,1.14,.82,.61,1.31,.93),
    'SF-26':    (.78,1.12,.78,.64,1.31,.69),
    'MCL40':    (.68,1.18,.66,.42,1.45,.54),
    'RB22':     (.55,1.375,.39,.13,1.74,.36),
    'AMR26':    (.825,.93,.95,1.02,.94,.895),
    'A526':     (.87,1.09,.86,.80,1.14,.79),
    'FW48':     (.79,1.06,.82,.78,1.18,.71),
    'VCARB-03': (.80,1.08,.86,.75,1.21,.69),
    'VF-26':    (1.06,1.04,.97,.86,1.16,.80),
    'R26':      (.86,.96,1.01,1.03,.94,.96),
    'MAC-26':   (.978,1.09,.75,.52,1.25,.68)}
# Dark laminate. Values apply only to the horizontal mainplane and flaps.
FOIL={'W17':(.322,.223,.124),'MCL40':(.378,.186,.081),'AMR26':(.294,.271,.156),
      'R26':(.328,.171,.113),'RB22':(.428,.132,.047),'VCARB-03':(.377,.141,.062),
      'SF-26':(.327,.214,.093),'FW48':(.328,.231,.124),'A526':(.369,.162,.069),
      'MAC-26':(.329,.214,.114),'VF-26':(.351,.161,.072)}
TARGET=('Base Color','Roughness','Specular IOR Level','Coat Weight','Coat Roughness','Metallic')
PARTS={'Chassis':'Nose','Halo':'Arch','Front wing':'Foreplane','Engine cover':'Cover',
       'Sidepod left':'Shoulder','Sidepod right':'Shoulder','Rear wing':'Aft','Floor':'Floor'}

def identity():
    return sha256(Path(__file__).read_bytes()).hexdigest()

def srgb(value):
    return tuple((x/255./12.92 if x<=10 else ((x/255.+.055)/1.055)**2.4) for x in bytes.fromhex(value))+(1.,)

def wire(g,value,port):
    if isinstance(value,bpy.types.NodeSocket):g.links.new(value,port)
    elif isinstance(value,str):port.default_value=srgb(value)
    else:port.default_value=value

class Coat:
    def node(self,kind,name='',**props):
        n=self.g.nodes.new('ShaderNode'+kind)
        for k,v in props.items():setattr(n,k,v)
        n.label=name
        return n
    def calc(self,op,*args):
        n=self.node('Math',operation=op)
        for p,x in zip(n.inputs,args):wire(self.g,x,p)
        return n.outputs[0]
    def ramp(self,a,b,q):
        n=self.node('MapRange',interpolation_type='SMOOTHSTEP',clamp=True)
        for k,x in enumerate((q,min(a,b),max(a,b),float(a>b),float(a<b))):wire(self.g,x,n.inputs[k])
        return n.outputs[0]
    def add(self,a,b):return self.calc('ADD',a,b)
    def sub(self,a,b):return self.calc('SUBTRACT',a,b)
    def mul(self,a,b,*extra):
        v=self.calc('MULTIPLY',a,b)
        for x in extra:v=self.calc('MULTIPLY',v,x)
        return v
    def plus(self,a,b,c):return self.calc('MULTIPLY_ADD',a,b,c)
    def window(self,q,a,b,w=.004):
        return self.mul(self.ramp(a-w,a+w,q),self.ramp(b+w,b-w,q))
    def mix(self,f,q,b,mode='MIX',label=''):
        n=self.node('MixRGB',label,blend_type=mode)
        for k,x in enumerate((f,q,b)):wire(self.g,x,n.inputs[k])
        return n.outputs[0]
    def scale(self,c,a,label=''):
        n=self.node('VectorMath',label,operation='SCALE')
        wire(self.g,c,n.inputs[0])
        wire(self.g,a,n.inputs[3])
        return n.outputs[0]
    def xyz(self,source):
        s=self.node('SeparateXYZ')
        wire(self.g,source,s.inputs[0])
        return list(s.outputs)
    def layout(self,out):
        # Level the DAG for inspection without relying on a node editor.
        from collections import defaultdict
        layer={}
        queue=[(out,0)]
        while queue:
            node,level=queue.pop()
            if node in layer and layer[node]>=level:continue
            layer[node]=level
            for s in node.inputs:
                if s.is_linked:queue.append((s.links[0].from_node,level+1))
        rows=defaultdict(float)
        for n in list(self.g.nodes):
            if n not in layer:
                self.g.nodes.remove(n)
                continue
            level=layer[n]
            n.location=(650.-level*214.,-rows[level])
            n.width=186
            rows[level]+=320. if n.type in ('MAP_RANGE','GROUP_INPUT','TEX_COORD')else 212.
    def __init__(self,code,section):
        g=self.g=bpy.data.node_groups.new('Finish / '+code+' / '+section,'ShaderNodeTree')
        for direction in ['INPUT','OUTPUT']:
            for i,k in enumerate(TARGET):
                s=g.interface.new_socket(name=k,in_out=direction,socket_type='NodeSocketColor' if i==0 else 'NodeSocketFloat')
                if i:s.min_value=0.;s.max_value=1.
        start=g.nodes.new('NodeGroupInput')
        end=g.nodes.new('NodeGroupOutput')
        base,*film=list(start.outputs)[:6]
        shade=ARCH[code]if section=='Arch' else PROFILES[code]
        if section in ('Weave','Foil'):
            shade={'RB22':(.79,1.17,.76,.54,1.34,.53),'AMR26':(.88,1.12,.88,.78,1.16,.82),
                   'W17':(.85,1.04,.88,.81,1.12,.9),'R26':(.86,1.05,.92,.80,1.13,.86)
                  }.get(code,(.88,1.09,.92,.72,1.16,.78))
        if section=='Cover'and code=='SF-26':shade=(.92,1.15,.77,.66,1.23,.85)
        if section=='Nose'and code=='R26':shade=(.97,1.08,.93,.77,1.14,.98)
        if section=='Nose'and code=='SF-26':shade=(.87,.87,1.07,1.08,.89,.86)
        if section=='Nose'and code in ('MAC-26','FW48','W17','VF-26'):shade=(1.,1.,1.,1.,1.,1.)
        if section=='Probe':shade=(1.,1.,1.,1.,1.,1.)
        col=self.scale(base,shade[0],'Pigment under clear skin')
        vals=[self.calc('MINIMUM',self.mul(k,r),1.)for k,r in zip(film,shade[1:])]
        if section=='Foil':section='Foreplane'
        if section in ('Arch','Nose','Shoulder','Cover','Probe','Foreplane'):
            tex=self.node('TexCoord','Local frame • metres')
            x,y,h=self.xyz(tex.outputs['Object'])
            span=self.calc('ABSOLUTE',y)
            col=self.decorate(code,section,base,col,x,y,span,h,vals)
        for s,v in zip(end.inputs,[col]+vals):wire(g,v,s)
        self.layout(end)
        g['Recipe']=json.dumps(shade)
        g['Process']=identity()

    def label(self,key,x,y,h,u0,h0,width,height,rake=0.,turn=False):
        """Digital transfer from the approved transparent master. Flank
        coordinates use car metres. Reverse the UV on the opposite side,
        never the typeface. Reject coordinates outside this one impression."""
        here=Path(__file__).resolve().parent
        stamps={'orbit':([6,34,1098,286],
                    'https://dpw-p-001.sitecorecontenthub.cloud/api/public/content/original-17153a413725497997401c9ce5849cb4?v=f8cab1e7',
                    'ccf3ad658e861c00976755fbc89b361145325e9142adfeb45a6c84acc537fdb9'),
                'omr':([1110,20,1720,300],'side-ferrari.webp / vector trace',
                       'e35c6934b04e08e16ceff672ece7a8e1d82112815934894b2389bce48d22d025')}
        for tag,roi in (('sphere',[4,34,381,286]),('letters',[446,118,1100,202])):
            stamps[tag]=(roi,*stamps['orbit'][1:])
        stamps['gainbridge']=([8,8,1208,168],'https://gainbridge.com/',
                              '48c23690a641d4c0694339651e01d05ffc52403eceeac31ada86f23c66f8be1f')
        if key in stamps:
            sheet=here/('NosePrint.png'if key=='gainbridge'else 'ForebodyPrint.png')
            box,source,proof=stamps[key]
            src=dict(box=box,url=source,sha256=proof)
        else:
            sheet=here/'CircuitPrint.png'
            src=json.loads((here/'impressions.json').read_bytes())['vast'if key in ('vastSymbol','vastName')else key]
            if key=='vastSymbol':src['box']=[2429,410,2575,534]
            if key=='vastName':src['box']=[2342,562,2662,628]
        w0,h1,w2,h2=src['box']
        im=bpy.data.images.load(str(sheet),check_existing=True)
        cols,rows=im.size
        assert w2<=cols and h2<=rows and im.channels==4
        facing=self.calc('SIGN',y)
        run=self.add(x,u0)
        u=self.plus(self.mul(facing,run),(-1 if not turn else 1)/width,.5)
        v=self.plus(self.plus(run,-rake,self.sub(h,h0)),1./height,.5)
        xy=self.node('CombineXYZ','Transfer • '+key)
        wire(self.g,self.plus(u,(w2-w0)/cols,w0/cols),xy.inputs[0])
        wire(self.g,self.plus(v,(h2-h1)/rows,1.-h2/rows),xy.inputs[1])
        t=self.node('TexImage',key,image=im,extension='CLIP',interpolation='Linear')
        wire(self.g,xy.outputs[0],t.inputs['Vector'])
        t['Origin']=src['url']
        t['Reference']=src['sha256']
        mask=self.mul(t.outputs['Alpha'],self.window(u,0.,1.,.0005),self.window(v,0.,1.,.001))
        return mask,t.outputs['Color']

    def fabric(self,x,y,h):
        """Use the packed, mip-filtered 2/2 tow tile of the Halo library.
        The return around the nose needs height as well as axial distance.
        """
        name='Carbon / 2 over 2 • 1.45 mm'
        source=next((p for p in bpy.data.images if p.name==name and p.library),None)
        if not source:
            library=next((lib for lib in bpy.data.libraries if Path(lib.filepath).name=='Halo.blend'),None)
            assert library, 'Missing machined cockpit library'
            with bpy.data.libraries.load(bpy.path.abspath(library.filepath),link=True,relative=False)as (a,b):
                assert name in a.images
                b.images=[name]
            source=b.images[0]
        length=self.plus(x,.88,self.mul(h,.65))
        repeat=(.5**.5)/.0058
        st=self.node('CombineXYZ','Tangential wrap')
        wire(self.g,self.mul(self.add(length,y),repeat),st.inputs[0])
        wire(self.g,self.mul(self.sub(length,y),repeat),st.inputs[1])
        tex=self.node('TexImage','2/2 twill / 1.45 mm',image=source,extension='REPEAT',interpolation='Linear')
        wire(self.g,st.outputs[0],tex.inputs['Vector'])
        warp,tow,glint=self.xyz(tex.outputs['Color'])
        return self.plus(tow,.38,self.mul(warp,.56))

    def crest(self,code,x,y,z,h,col,vals):
        # Locations remeasured from the side photographs in the wheel rig.
        # Installation differs from the colour of the surrounding lacquer.
        step,mul,band,add,sub=self.ramp,self.mul,self.window,self.add,self.sub
        u=mul(-1.,x)
        wall=step(.095,.15,z)
        def cover(mask,dye,name):
            nonlocal col
            col=self.mix(mask,col,dye,label=name)
        def film(mask,rough,spec,weight,coat,metal):
            for i,target in enumerate((rough,spec,weight,coat,metal)):
                vals[i]=self.plus(mask,sub(target,vals[i]),vals[i])
        def stamp(key,cx,cy,w,t,paint=None,rake=0.,only=None):
            alpha,colour=self.label(key,x,y,h,cx,cy,w,t,rake)
            if only is not None:alpha=mul(alpha,only)
            if key in ('cadscript','brillio','stephens','orion','amg','richardmille'):
                alpha=step(.064,.608,alpha)
            mask=mul(wall,alpha)
            cover(mask,paint if paint is not None else colour,'Transfer / '+key)
            film(mask,.39,.26,.084,.22,.023)
        def field(a,b,low,high,feather=.004):
            return mul(wall,band(u,a,b,feather),band(h,low,high,feather))
        if code=='W17':
            panel=field(.67,1.539,.443,.637,.019)
            nose=self.plus(sub(h,.47),.98,.717)
            # The silver tongue leans forward as it rises. A fine carbon
            # break separates it from the turquoise belt on the return.
            split=step(-.0015,.0015,sub(u,nose))
            shelf=self.plus(sub(u,1.1),.013,h)
            plate=mul(panel,split,band(shelf,.469,.572,.0017))
            cover(panel,'0d0d0e','Exposed black rail')
            film(panel,.296,.25,.172,.121,.18)
            cover(plate,'c1c0be','AMG silver panel')
            film(plate,.297,.31,.298,.154,.595)
            rim=mul(panel,step(.827,.871,u),band(shelf,.589,.628,.002))
            cover(rim,'008a85','Turquoise pinstripe return')
            film(rim,.29,.34,.213,.147,.38)
            stamp('amg',1.01,.525,.342,.034,'090a0c',.012)
        elif code=='MAC-26':
            # On the left, white ink climbs over the black rail. On the
            # right both the paint and the transfer are reversed.
            zone=field(.689,1.528,.483,.651,.01)
            positive=step(-.03,.03,y)
            level=self.plus(sub(u,1.0),.014,h)
            tail=step(.697,.718,add(u,mul(.47,sub(h,.512))))
            rail=mul(band(level,.511,.585,.0019),tail)
            bright=self.mix(positive,'d5dce7','050507')
            ground=self.mix(positive,'06060a','f3f5f7')
            cover(zone,bright,'Upper rail')
            film(zone,.264,.32,.194,.133,.324)
            cover(mul(rail,zone),ground,'Script background / inverse flanks')
            film(mul(zone,rail),.327,.34,.18,.165,.42)
            stamp('cadscript',1.005,.591,.48,.105,self.mix(rail,ground,bright),.0175)
        elif code=='FW48':
            zone=field(.712,1.53,.428,.645,.012)
            level=self.plus(sub(u,1.),.021,h)
            lip=step(.555,.56,level)
            rich=step(.55,.632,level)
            blue=self.mix(rich,'001242','094899')
            cover(zone,self.mix(lip,'09090c',blue),'Grove • two-stage blue')
            film(zone,.316,.262,.105,.164,.313)
            line=mul(zone,band(level,.552,.558,.001))
            cover(line,'bcc1cb','Fine silver division')
            stamp('brillio',.891,.599,.154,.061,'dfdfdf',.016)
            stamp('stephens',.999,.487,.379,.099,'eeeef4')
        elif code=='VCARB-03':
            zone=field(.705,1.51,.463,.658,.012)
            edge=self.plus(sub(h,.479),1.136,1.026)
            tip=step(-.002,.002,sub(u,edge))
            dark=self.calc('MAXIMUM',tip,step(.482,.477,h))
            cover(zone,self.mix(dark,'ececf2','091341'),'Hugo / navy slash')
            film(zone,.334,.34,.147,.154,.216)
            stamp('hugo',.921,.561,.335,.078,'eb0012')
        elif code=='VF-26':
            panel=field(.711,1.508,.406,.635,.012)
            slope=self.plus(sub(h,.54),-.584,1.139)
            black=mul(panel,step(-.001,.002,sub(u,slope)))
            cover(panel,'e2e1dd','Orion undercoat')
            film(panel,.329,.285,.149,.147,.081)
            cover(black,'0f0a0d','Carbon on the forward rake')
            film(black,.374,.28,.088,.235,.124)
            level=self.plus(sub(u,1.),.026,h)
            angle=self.plus(sub(h,.56),.576,u)
            start=step(.823,.827,angle)
            end=step(1.246,1.241,angle)
            wide=self.calc('MAXIMUM',end,step(.577,.582,level))
            red=mul(panel,band(level,.553,.621,.0018),start,wide)
            cover(red,'b80007','Haas • hooked shoulder')
            film(red,.339,.135,.052,.209,.032)
            edge=mul(panel,band(level,.619,.63,.0014),start)
            cover(edge,'131216','Haas • upper keyline')
            stamp('orion',.942,.519,.326,.124,rake=.008,only=step(.545,.543,level))
        elif code=='MCL40':
            patch=field(.782,1.35,.417,.548,.009)
            cover(patch,'101226','Black satin below the papaya')
            film(patch,.426,.199,.104,.235,.096)
            # Compact sphere and wider lettering on the monocoque.
            # Both are taken from the one registered colour separation.
            facing=self.calc('SIGN',y)
            stamp('sphere',self.plus(facing,-.171,1.047),.497,.106,.077)
            stamp('letters',self.plus(facing,.057,1.047),.494,.319,.041,'e7e6ee')
            edge=mul(wall,band(u,.706,1.402,.005),band(h,.545,.568,.001))
            cover(edge,'eb5804','Papaya belt')
            film(edge,.311,.235,.139,.168,.117)
        elif code=='SF-26':
            # Keep the black inlet lip below both the shield and the name.
            color=field(.700,1.470,.421,.622,.015)
            limit=self.plus(sub(u,1.),-.012,.493)
            wedge=self.plus(sub(h,.53),-.77,.728)
            painted=mul(step(-.003,.002,sub(h,limit)),step(-.004,.002,sub(u,wedge)))
            cover(color,self.mix(painted,'08080b','b5060d'),'Rosso • split above inlet')
            film(color,.336,.253,.153,.135,.227)
            stamp('shield',.798,.564,.100,.123)
            stamp('richardmille',1.109,.555,.391,.034,'f5f4ef',.012)
            stamp('omr',1.049,.453,.188,.081,'efeee9')
        elif code=='AMR26':
            # The small solid under-print sits within the spread wings.
            q=field(.77,1.224,.427,.548,.011)
            # Only replace the pale original strokes, not the green around
            # them. This retains the full reflection down both flanks.
            cr,cg,cb=self.xyz(col)
            erase=mul(q,step(.051,.15,cr))
            cover(erase,'00443e','Wing register')
            span=self.calc('ABSOLUTE',sub(u,.991))
            apex=self.plus(span,.37,.439)
            edge=self.calc('MAXIMUM',apex,self.plus(span,1.07,.325))
            pad=mul(q,step(-.001,.002,sub(h,edge)),step(.525,.521,h),step(.186,.179,span))
            cover(pad,'9a9ea1','Satin silver wing ground')
            cut=mul(q,band(u,.916,1.066,.001),band(h,.482,.511,.001))
            film(pad,.367,.3,.132,.139,.432)
            cover(cut,'092b28','Green centre block')
            stamp('wings',.991,.482,.376,.09,'c2c5c5')
            edge=mul(field(.714,1.64,.577,.652,.024),step(.618,.601,h))
            col=self.mix(mul(.37,edge),col,(.65,.72,.683,1.),'MULTIPLY','Green return under brow')
            red,green,_=self.xyz(col)
            paint=mul(field(1.778,2.799,.220,.611,.087),step(.009,.033,sub(green,red)))
            film(paint,.192,.338,.304,.095,.546)
        elif code=='A526':
            level=self.plus(sub(u,1.05),.025,h)
            rail=mul(field(.75,1.55,.509,.637,.016),band(level,.572,.594,.002))
            line=mul(field(.75,1.55,.509,.637,.016),band(level,.587,.595,.0012))
            cover(rail,'092054','Narrow blue under the pink')
            cover(line,'0d1220','Rose deck keyline')
            film(rail,.25,.294,.193,.131,.395)
        elif code=='RB22':
            velvet=field(.688,1.505,.448,.612,.018)
            cover(velvet,'121029','Navy cheek')
            film(velvet,.393,.203,.108,.233,.057)
            stamp('carlyle',.936,.52,.338,.046,'f3f3ef')
        elif code=='R26':
            silver=field(.687,1.536,.416,.634,.027)
            # Keep the metal visible between the black NEXO strokes.
            cover(silver,'959193','Titanium shoulder')
            film(silver,.302,.347,.181,.137,.619)
            stamp('nexo',1.008,.551,.398,.076,'080809')
        return col

    def decorate(self,code,section,base,col,x,y,z,h,film):
        r,g,b=self.xyz(base)
        add,sub,mul,step,band=self.add,self.sub,self.mul,self.ramp,self.window
        high=self.calc('MAXIMUM',r,self.calc('MAXIMUM',g,b))
        lo=self.calc('MINIMUM',r,self.calc('MINIMUM',g,b))
        black=step(.056,.010,high)
        white=step(.12,.41,lo)
        side=step(.054,.088,z)
        def over(a,colour,name):
            return self.mix(a,col,colour,label=name)
        def ink(m,f,name):
            return self.mix(m,col,(*f,1.),'MULTIPLY',name)
        def set_film(idx,a,target):
            film[idx]=self.plus(a,sub(target,film[idx]),film[idx])
        def fall(x0,height,slope,bend=0.):
            u=sub(x,x0)
            crown=self.plus(u,self.plus(u,bend,slope),height)
            return sub(crown,h)
        if section=='Probe':
            run=sub(x,PROBES[code])
            stem=mul(band(run,-.159,.021,.001),step(.523,.555,h),step(.068,.065,z))
            if code in ('W17','R26','RB22','FW48','MCL40','A526','AMR26','VCARB-03','MAC-26'):
                col=over(stem,'27292d','Graphite stalk / uncovered probes')
                set_film(0,stem,.324)
                set_film(4,stem,.528)
            else:
                col=over(stem,'3f4348','Satin stalk')
                set_film(0,stem,.318)
                set_film(4,stem,.682)
            return col
        if section=='Arch':
            if code=='RB22':
                # Suppress the broad ceramic-looking highlight on the dark
                # painted wrap. Keep the original DAMAC transfer legible.
                col=ink(black,(.66,.73,.93),'Blue-black binder')
                set_film(0,black,.45)
                set_film(1,black,.146)
                set_film(3,black,.304)
                # The bridge lettering on the test car is graphite, not
                # mirror-bright. Lower only the transfer's albedo.
                col=ink(white,(.059,.067,.091),'Dull silver type')
            if code=='W17':
                col=ink(black,(.7,.78,.8),'Obsidian over silver')
            if code=='AMR26':
                col=ink(step(.002,.036,sub(g,r)),(.91,1.12,.99),'Racing green')
                set_film(3,1.,.128)
                set_film(2,1.,.241)
                lettering=mul(white,band(x,-.754,-.125,.056))
                col=ink(lettering,(.69,.72,.73),'Low-gloss lettering on the rail')
                shoe=mul(step(.690,.642,h),step(-.72,-.86,x))
                col=over(mul(shoe,.9),'0b1818','Foot • lacquer return')
            if code in ('MAC-26','VF-26'):
                # White returns stop at the exposed black footing.
                cuff=mul(step(.741,.729,h),step(-.63,-.82,x))
                if code=='MAC-26':
                    lower=self.plus(sub(x,-.62),.276,.797)
                    rib=mul(step(.008,-.002,sub(h,lower)),step(-.49,-.67,x))
                    cuff=self.calc('MAXIMUM',rib,cuff)
                col=over(cuff,'101015','Carbon front shoe')
                set_film(0,cuff,.34)
                set_film(2,cuff,.11)
            if code=='A526':
                col=ink(step(.04,.3,sub(r,g)),(1.045,.86,1.012),'Pink on the leading bridge')
            if code=='VCARB-03':
                col=ink(black,(.73,.83,.99),'Satin bridge')
            if code=='R26':
                set_film(0,black,.272)
                set_film(3,black,.113)
                set_film(2,black,.354)
            return col

        if section=='Nose':
            def dorsal(key,station,span,chord,colour='faf9f7',offset=0.):
                # Head-on transfer, letter tops towards the cockpit. Follow
                # the actual shell, excluding the underside and the cheek.
                alpha,rgb=self.label(key,add(y,offset),1.,x,0.,station,span,chord)
                if colour is None:colour=rgb
                show=mul(upper,alpha)
                for i,v in enumerate((.341,.265,.118,.17,.018)):
                    set_film(i,show,v)
                return over(show,colour,'Dorsal / '+key)
            if code in ('FW48','MAC-26','AMR26','W17'):
                normal=self.xyz(self.node('NewGeometry','Facing / top skin').outputs['Normal'])[2]
                upper=mul(step(.15,.36,normal),step(.082,.066,sub(self.plus(add(x,2.44),.316,.39),h)))
            if code=='MAC-26':
                col=dorsal('gainbridge',-2.370,.168,.027,'16151b')
            if code=='SF-26':
                # In these race views the red cap continues over the edge.
                # Follow the four nominal printing stations of nose_print,
                # not a view-space line across the sponsor marks.
                u=add(x,2.8584)
                span=self.plus(sub(u,.094),.041/.578,.074)
                span=self.plus(self.calc('MAXIMUM',0.,sub(u,.672)),.019/.546-.041/.578,span)
                span=self.plus(self.calc('MAXIMUM',0.,sub(u,1.218)),.066/.455-.019/.546,span)
                crown=fall(-2.40,.385,.319,-.067)
                # Stop at the shoulder. On the flank the adjacent UniCredit
                # print starts 23 mm or more below this reference arc.
                return_depth=sub(crown,mul(.030,step(-1.96,-1.47,x)))
                seam=mul(band(u,.086,1.665,.006),band(sub(z,span),-.0062,.0062,.0015),
                         step(.021,.016,return_depth))
                col=over(seam,'d00914','Unbroken red on the nose shoulders')
                rosso=mul(band(x,-2.85,-1.625,.01),step(.144,.43,sub(r,g)),step(.21,.042,b))
                col=ink(rosso,(1.137,.8,.86),'Opaque scarlet base')
                coat=self.calc('MAXIMUM',seam,rosso)
                set_film(0,coat,.299)
                set_film(1,coat,.302)
                set_film(2,coat,.218)
                set_film(3,coat,.123)
                set_film(4,coat,.135)
                # The black roll starts below the shield and tucks
                # under the red panel before reaching the main plane.
                roll=mul(band(x,-2.868,-2.851,.0014),step(.208,.201,h))
                col=over(roll,'0c0c0f','Carbon under lip')
                set_film(0,roll,.327)
                set_film(2,roll,.175)
                decal,colour=self.label('fia',x,y,h,2.075,.358,.077,.051,.267)
                small=mul(decal,side,step(.14,.072,high))
                col=over(small,'b3b1b5','FIA / lower cheek')
                set_film(0,small,.382)
                set_film(2,small,.062)
                set_film(4,small,.013)
            if code in ('RB22','VCARB-03'):
                sat=code=='VCARB-03'
                reach=band(x,-2.835,-1.947,.018)
                red=mul(reach,step(.097,.37,sub(r,g)),step(.145,.058,b),step(.25,.058,g))
                yellow=mul(reach,step(.12,.44,g),step(.18,.072,b))
                blue=mul(reach,step(.10,.025,r))
                col=ink(red,(1.61,.55,.51),'Vermilion over the blue')
                col=ink(yellow,(1.48,1.05,.45),'Golden yellow nose')
                if not sat:
                    # Yellow reads deepest on the vertical cheek. Preserve
                    # the bull, white keyline and all markings above the fold.
                    face=mul(reach,step(.082,.164,g),step(.167,.068,b),
                             step(.029,.058,z),step(.23,.4,r))
                    col=over(face,'ffad05','Golden flank')
                    ridge=mul(reach,step(.053,.028,z),step(.093,.193,g),step(.158,.052,b))
                    col=over(ridge,'ffd329','Golden top return')
                    set_film(0,face,.369)
                    set_film(1,face,.163)
                    set_film(4,face,.018)
                col=ink(blue,(.61,.68,.79),'Carbon shoulder')
                set_film(0,red,.33)
                set_film(1,red,.264)
                set_film(4,red,.06)
                set_film(0,yellow,.306)
                set_film(4,yellow,.045)
                if sat:
                    # Dense red transfer, under the same satin film as
                    # the white edge. Leave clean yellow between the bulls.
                    graphic=mul(red,step(.22,.53,r),step(.023,.052,z))
                    col=over(graphic,'de0910','Red bull / opaque print')
                    set_film(1,graphic,.139)
                    set_film(2,graphic,.086)
                    set_film(3,graphic,.215)
                    set_film(4,graphic,.016)
                    drop=fall(-2.45,.398,.386,-.147)
                    line=mul(yellow,side,step(.084,.089,drop))
                    col=over(line,'0c1031','Dark return under the transfer')
                    amber=mul(yellow,side,step(.055,.031,drop),band(x,-2.746,-2.313,.013))
                    col=over(amber,'ffb509','Racing yellow / nose side')
                    set_film(0,amber,.361)
                    set_film(2,amber,.147)
                    set_film(4,amber,.013)
                    # The two cameras see the aperture centre at the
                    # same station. Re-register the marks on its upper
                    # return, in local metres. This also clears the former
                    # duplicate word below the displaced blue oval.
                    aft=add(x,2.847)
                    crest=sub(h,self.plus(aft,.316,.203))
                    # Carry the dye continuously over both radii. A short
                    # rectangular clean-up behind the decal showed up as
                    # a new, unrelated yellow on long grazing highlights.
                    wrap=mul(band(aft,-.012,.251,.025),step(-.008,.011,crest))
                    cap=mul(wrap,step(.128,.108,z))
                    top=mul(step(.083,.029,z),step(.008,.036,crest))
                    run=mul(yellow,band(aft,.115,.609,.054),step(-.008,.016,crest))
                    centre=self.calc('MAXIMUM',cap,run)
                    gold=self.mix(top,'ffb706','ffcc04',label='Warm cheek / lemon ridge')
                    col=over(centre,gold,'One yellow field under the roundel')
                    set_film(0,centre,.38)
                    set_film(1,centre,.158)
                    set_film(2,centre,.067)
                    set_film(3,centre,.224)
                    set_film(4,centre,.016)
                    # A soft double arch, widest on the centreline.
                    crown=self.calc('MAXIMUM',0.,sub(1.,mul(z,z,110.8)))
                    turn=mul(sub(1.,crown),crown,4.)
                    bow=self.plus(turn,.026,.080)
                    cut=step(-.001,.001,sub(bow,aft))
                    hood=mul(cut,band(aft,-.025,.144,.009),step(.154,.18,h),step(.127,.111,z))
                    weave=self.fabric(x,y,h)
                    face=self.mix(weave,'090a0c','424344',label='Twill under the inlet')
                    col=over(hood,face,'Carbon cap • scalloped line')
                    set_film(0,hood,self.plus(weave,-.139,.352))
                    set_film(1,hood,.488)
                    set_film(2,hood,.227)
                    set_film(3,hood,.137)
                    set_film(4,hood,.098)
                    # Screen right is local -Y viewed from the nose.
                    badge,stamp=self.label('fordblue',y,1.,aft,0.,.138,.113,.073)
                    badge=mul(centre,badge)
                    red_,green_,blue_=self.xyz(stamp)
                    dye=self.mix(step(.13,.69,green_),'082f87','fffaf6',label='Ford Racing')
                    col=over(badge,dye,'Blue oval / registration')
                    small,_=self.label('rb',y,1.,aft,0.,.041,.039,.057)
                    small=mul(small,hood)
                    col=over(small,'ebeae8','VCARB on carbon')
                    printed=add(small,badge)
                    set_film(0,printed,.376)
                    set_film(1,printed,.117)
                    set_film(2,printed,.046)
                    set_film(4,printed,.021)
                else:
                    # The yellow centre stops above the carbon rim.
                    # Keep the tip rounded in elevation and follow its
                    # lower return rather than truncating the livery on X.
                    front=mul(step(-2.673,-2.745,x),step(.118,.091,z))
                    seam=self.plus(mul(z,z),.777,.221)
                    lip=mul(front,step(.0015,-.0015,sub(h,seam)))
                    col=over(lip,'0b0b13','Dark binder / lower rim')
                    set_film(0,lip,.379)
                    set_film(2,lip,.081)
                    set_film(4,lip,.045)
                    glare=mul(band(x,-1.7,-.75,.048),step(.087,.032,high))
                    set_film(0,glare,.371)
                    set_film(2,glare,.086)
            if code=='MCL40':
                d=fall(-2.40,.43,.329,-.165)
                # Compass points measured on the calibrated pit-lane camera
                # give a curved dart, its corner at 109 mm off centre. Bring
                # both sides to the cheek without the detached orange tab.
                end=sub(add(x,2.416),mul(z,self.plus(z,3.49,.104)))
                lower=self.plus(add(x,2.366),.0105,.0536)
                knee=self.calc('MAXIMUM',0.,add(x,2.116))
                lower=self.plus(knee,.158,lower)
                # Follow the shallow shelf directly above the event strip.
                # Protect the black Pirelli and DeWalt letterforms and hold
                # the original FIA decal where the shoulder bends inwards.
                select=mul(step(-.0015,.0015,end),step(-1.838,-1.926,x))
                leading=step(-2.335,-2.365,x)
                outside=step(.075,.09,z)
                clear=self.calc('MAXIMUM',leading,outside)
                rail=mul(select,step(.0016,-.0016,sub(d,lower)),clear)
                # Mask the very last corner of the earlier top transfer,
                # just outside the new dart. Leave the iridescent star.
                old=mul(band(x,-2.418,-2.329,.003),band(z,.055,.121,.004),
                        step(.002,-.001,end),step(.057,.211,sub(r,b)))
                col=over(old,'101115','Carbon return below the dart')
                for idx,val in enumerate((.366,.163,.093,.223,.101)):
                    set_film(idx,old,val)
                papaya=mul(rail,step(.265,.098,lo),step(.259,.08,b))
                col=over(papaya,'ff940b','Papaya cheek up to the inflection')
                set_film(0,papaya,.342)
                set_film(1,papaya,.166)
                set_film(2,papaya,.076)
                set_film(4,papaya,.047)
                col=ink(step(.1,.48,sub(r,g)),(1.09,.997,.78),'Warm orange')
                crown=mul(step(.083,.073,z),band(x,-2.459,-1.833,.004),step(.086,.032,d))
                overprint=mul(crown,step(.138,.048,high))
                set_film(0,overprint,.383)
                set_film(1,overprint,.148)
                set_film(2,overprint,.065)
                set_film(4,overprint,.015)
            if code=='A526':
                ribbon=mul(band(x,-2.515,-.798,.014),step(.043,.029,z),step(.37,.55,h))
                pink=mul(ribbon,step(.148,.36,r))
                col=ink(pink,(1.168,.508,1.05),'Rose centre line')
                # Keep the native crisp dark U-line around the pink leaf.
                cap=mul(band(x,-2.821,-2.457,.012),step(.026,.102,sub(b,r)))
                set_film(0,cap,.298)
                set_film(2,cap,.265)
                set_film(3,cap,.137)
                col=ink(step(.041,.13,sub(b,r)),(.91,.99,1.048),'Sapphire suspension fairing')
            if code=='AMR26':
                gmask=step(.002,.056,sub(g,r))
                col=ink(gmask,(.83,1.126,.914),'Emerald over aluminium')
                set_film(0,gmask,.221)
                set_film(3,gmask,.104)
                d=fall(-2.4,.45,.298,-.121)
                mask=mul(band(x,-2.872,-1.867,.013),step(.031,.064,z))
                # Fine mica over a turquoise undercoat on the upper arc.
                top=mul(gmask,band(x,-2.779,-1.829,.032),step(.054,.014,d))
                col=ink(top,(.81,1.21,1.815),'Turquoise return on green')
                set_film(0,top,.26)
                set_film(1,top,.245)
                set_film(2,top,.218)
                set_film(4,top,.63)
                t=self.plus(sub(x,-2.405),.069,.068)
                foot=mul(mask,step(-.002,.003,sub(d,t)),step(.07,.019,r))
                col=over(foot,'090a11','Black return under the lime shoulder')
                set_film(0,foot,.32)
                set_film(2,foot,.117)
                stroke=self.plus(sub(x,-2.40),.029,.0069)
                line=mul(mask,step(-2.614,-2.402,x),
                         step(.002,-.002,sub(d,t)),
                         step(-.002,.002,sub(d,sub(t,stroke))))
                col=over(line,'c3d026','Lime blade')
                set_film(4,line,.146)
                set_film(0,line,.298)
                # The sponsor stack is tightly set towards the tip. Keep
                # a clean breathing space between the Honda and the swirl.
                col=dorsal('wings',-2.683,.153,.053)
                col=dorsal('valvoline',-2.589,.159,.029)
                col=dorsal('valvolineicon',-2.514,.131,.076,None)
                col=dorsal('pirelli',-2.425,.159,.038)
                col=dorsal('netapp',-2.345,.166,.043)
                col=dorsal('xerox',-2.245,.168,.059)
                col=dorsal('nexgenword',-2.147,.171,.046)
                col=dorsal('nexgenlogo',-2.079,.042,.057)
            if code=='FW48':
                d=fall(-2.40,.407,.336,-.158)
                cheek=mul(band(x,-2.817,-1.931,.015),step(.018,.051,z))
                key=mul(cheek,step(.041,.051,d),step(.06,.19,lo),step(-2.26,-2.30,x))
                col=over(key,'0b0d14','Carbon shoulder below the blue')
                set_film(0,key,.357)
                set_film(2,key,.097)
                rim=mul(cheek,band(d,.044,.051,.001))
                col=over(rim,'e8e2dd','Fine white line')
                blue=mul(cheek,step(.047,.037,d),step(.035,.132,sub(b,r)))
                col=ink(blue,(.53,1.191,1.41),'Blue-metal nose cap')
                set_film(4,blue,.424)
                # Satin dark edge instead of a second bright strip below the line.
                rail=mul(cheek,step(.053,.063,d),step(.215,.04,lo),step(-2.22,-2.30,x))
                set_film(0,rail,.36)
                set_film(2,rail,.078)
                set_film(1,rail,.148)
                # Bahrain nose sheet. Retain the red/white pinline and the
                # original uninterrupted blue outside the four inscriptions.
                # Continue the red pinstripe around the radiused leading
                # corner. The egress has a slight taper and a narrow
                # white hairline outside the red, separate from the CF.
                sl=add(x,2.790)
                dx=sub(-2.787,x)
                dy=sub(z,self.plus(sl,.060,.039))
                xq=self.calc('MAXIMUM',0.,dx)
                yq=self.calc('MAXIMUM',0.,dy)
                radius=self.calc('SQRT',add(mul(xq,xq),mul(yq,yq)))
                local=self.calc('MINIMUM',0.,self.calc('MAXIMUM',dx,dy))
                dist=sub(add(local,radius),.044)
                fade=mul(step(-2.419,-2.521,x),upper)
                refresh=mul(fade,band(dist,-.018,.0058,.003))
                col=over(refresh,'0e4bef','Flow around the leading corner')
                line=mul(fade,band(dist,-.0031,.0031,.00077))
                line2=mul(fade,band(dist,.0031,.0059,.00067))
                col=over(line,'d32836','Carmine pinline')
                col=over(line2,'f7f5ee','Fine white edge')
                line=add(line,line2)
                set_film(0,line,.319)
                set_film(4,line,.099)
                set_film(2,line,.168)
                col=dorsal('betway',-2.034,.099,.031)
                col=dorsal('scores',-2.068,.099,.024)
                col=dorsal('vastSymbol',-2.396,.035,.031,offset=-.055)
                col=dorsal('vastName',-2.396,.093,.022,offset=.021)
                col=dorsal('pirelli',-2.596,.134,.034)
                col=dorsal('w',-2.765,.061,.031)
            if code=='VF-26':
                d=fall(-2.4,.419,.302,-.052)
                flank=mul(band(x,-2.94,-1.975,.013),step(.022,.049,z))
                edge=mul(flank,band(d,.038,.059,.0022))
                col=over(edge,'a6040e','Red beneath the white crown')
                set_film(0,edge,.353)
                set_film(2,edge,.112)
                # The wet light bar crosses the white spine at grazing
                # incidence. Black overprint is satin, not white pearl.
                core=mul(band(x,-2.823,-1.068,.009),step(.116,.085,z),step(.154,.091,d))
                sign=mul(core,step(.419,.126,lo))
                col=ink(sign,(.915,.724,.739),'Ink underneath the canopy')
                for idx,val in enumerate((.453,.111,.042,.262,.016)):
                    set_film(idx,sign,val)
                field=mul(core,step(.226,.554,lo))
                col=ink(field,(.965,1.035,1.074),'Neutral pearl on centreline')
                set_film(0,field,.284)
                set_film(1,field,.219)
                set_film(2,field,.144)
                set_film(4,field,.174)
                # Continuous rolled white nose cap below the last H. Taper
                # the return into the longitudinal red rail on both sides.
                u=add(x,2.877)
                a=sub(-2.877,x)
                bside=sub(z,self.plus(u,.0164,.038))
                ax1=self.calc('MAXIMUM',0.,a)
                ax2=self.calc('MAXIMUM',0.,bside)
                distance=self.calc('SQRT',self.plus(ax1,ax1,mul(ax2,ax2)))
                distance=add(distance,self.calc('MINIMUM',0.,self.calc('MAXIMUM',a,bside)))
                cap=mul(step(-2.824,-2.849,x),step(.036,.021,d))
                inner=mul(cap,step(.042,.039,distance))
                col=over(inner,'eef0ef','Rolled white tip / Haas')
                for idx,val in enumerate((.319,.224,.13,.154,.124)):
                    set_film(idx,inner,val)
                stripe=mul(band(x,-2.951,-2.026,.04),step(.069,.045,d),band(distance,.040,.058,.0012))
                col=over(stripe,'be0615','Haas / red perimeter')
                for idx,val in enumerate((.391,.145,.074,.193,.048)):
                    set_film(idx,stripe,val)
            if code=='SF-26':
                red=step(.13,.41,sub(r,g))
                col=ink(red,(.922,.80,.69),'Scarlet field')
                set_film(4,red,.247)
                # The black bumper continues underneath a radiused red cap.
                d=fall(-2.4,.411,.346,-.169)
                end=self.plus(sub(x,-2.826),.42,.063)
                small=mul(band(x,-2.847,-2.696,.005),step(.002,-.004,sub(d,end)),black)
                col=over(small,'ae0214','Short red return over black tip')
                set_film(4,small,.21)
                set_film(2,small,.222)
            if code=='W17':
                silver=mul(step(-.66,-.78,x),step(.225,.374,lo))
                col=ink(mul(step(-.76,-.9,x),black),(.72,.73,.74),'Carbon undercut')
                satin=mul(silver,step(.134,.088,z),step(.078,.026,sub(self.plus(add(x,2.40),.282,.412),h)))
                col=ink(satin,(.696,.752,.813),'Brushed silver centre')
                set_film(0,silver,.221)
                set_film(4,silver,.746)
                set_film(3,silver,.105)
                # Align the turquoise drop ahead of the instrument feet.
                # The body-colour side rails and the 63 stay on their islands.
                upper=mul(step(.15,.36,normal),step(.501,.559,h))
                col=dorsal('petronas',-1.799,.175,.229,None)
                rose=mul(upper,band(x,-1.918,-1.684,.002),step(.088,.085,z))
                rr,gg,_=self.xyz(col)
                col=ink(mul(rose,step(.06,.189,sub(gg,rr))),(.54,1.265,1.281),'Petrol green enamel')
                # Small square and fluorescent annulus visible just below
                # AKKODIS in gp-mercedes-4. Do not fill the hole or bridge
                # either of the neighbouring black transfers.
                foot=mul(step(.22,.47,normal),band(x,-2.501,-2.465,.0007),step(.0158,.0150,z))
                col=over(foot,'151721','Dark backing / inspection ring')
                u=mul(add(x,2.483),.94)
                radius=self.calc('SQRT',add(mul(u,u),mul(y,y)))
                ring=mul(foot,band(radius,.0043,.0115,.0007))
                col=over(ring,'c8fa3c','Chartreuse ring / W17')
                set_film(4,foot,.036)
                set_film(0,foot,.375)
                set_film(2,foot,.104)
                cyan=mul(band(x,-2.69,-1.378,.026),step(.061,.092,z),
                         step(.041,.144,sub(g,r)),step(.06,.13,b))
                col=over(cyan,'02baaf','Turquoise shoulder reflection')
                set_film(4,cyan,.291)
                set_film(2,cyan,.162)
                set_film(0,cyan,.271)
                # Bright nickel edge against the darker inset of the badge.
                star=mul(step(.081,.070,z),band(x,-2.825,-2.617,.005),step(.202,.239,h))
                alpha,_=self.label('benz',y,1.,x,0.,-2.727,.130,.184)
                mark=mul(star,alpha)
                col=over(mark,'e2e6eb','Satin nickel • star and rim')
                set_film(4,mark,.680)
                set_film(0,mark,.207)
                set_film(2,mark,.156)
            if code=='R26':
                metal=mul(band(x,-1.80,-.67,.075),step(.137,.29,lo))
                set_film(0,metal,.311)
                set_film(3,metal,.152)
                col=ink(black,(.81,.82,.86),'Graphite shadow')
                flake=mul(band(x,-2.888,-1.472,.04),step(.082,.188,lo))
                col=ink(flake,(.77,.754,.795),'Titanium flake under smoke')
                set_film(4,flake,.781)
                set_film(0,flake,.179)
                set_film(3,flake,.115)
                set_film(2,flake,.327)
                rings=mul(band(x,-2.876,-2.681,.009),step(.123,.402,sub(r,g)))
                col=over(rings,'eb1020','Four rings in red ink')
                set_film(4,rings,.023)
                set_film(2,rings,.083)
                set_film(0,rings,.352)
            col=self.crest(code,x,y,z,h,col,film)
        if section=='Foreplane':
            # Specular width of dark horizontal laminates is set by the
            # binder. The end fence and its lettering have a different film.
            rough,level,coat=FOIL[code]
            sheet=mul(step(.665,.611,z),step(.254,.190,h),step(-2.09,-2.29,x))
            tow=mul(sheet,step(.106,.011,high))
            col=ink(tow,(.77,.79,.84),'Clear laminate / main plane')
            set_film(0,tow,rough)
            set_film(1,tow,level)
            set_film(2,tow,coat)
            set_film(3,tow,.217)
            set_film(4,tow,.127)
            if code=='VCARB-03':
                panel=mul(step(.627,.662,z),step(-2.12,-2.293,x),step(.195,.399,lo))
                col=ink(panel,(.90,1.077,1.126),'Cool white endplate')
                set_film(0,panel,.346)
                set_film(2,panel,.082)
            if code=='RB22':
                # The blue plate above the outboard tunnel is a
                # pigmented panel, separate from the carbon floor lip.
                fence=mul(step(.642,.665,z),step(-2.21,-2.336,x),step(.119,.059,high),
                          step(.106,.145,h))
                col=over(mul(fence,.84),'0a1952','Deep violet-blue fence')
                set_film(2,fence,.075)
                set_film(0,fence,.397)
        if section=='Foreplane' and code in ('RB22','MCL40','AMR26','FW48','A526','VF-26'):
            # The upper vane is pigmented carbon. Its chord ends well
            # before the leading edge and is only 15–34 mm high. The
            # wet endplate has a stronger glint than this satin piece.
            plate=mul(step(.82,.854,z),step(.136,.166,h),step(-1.98,-2.069,x))
            # Preserve transfers while isolating the horizontal splitter
            # and its underside from the painted vertical end fence.
            dark=mul(plate,black)
            set_film(0,dark,.314 if code in ('FW48','RB22')else .277)
            set_film(2,dark,.177)
            set_film(3,dark,.138)
            if code=='RB22':
                col=ink(dark,(.87,1.075,2.45),'Indigo below the Mobil sign')
            if code=='MCL40':
                brow=mul(plate,black,step(.34,.39,h))
                set_film(0,brow,.321)
                set_film(2,brow,.266)
            if code=='AMR26':
                col=ink(mul(plate,step(.002,.029,sub(g,r))),(.81,.79,.737),'Darker green fence')
            if code in ('VF-26','A526'):
                slip=mul(plate,step(.36,.341,h),step(.25,.22,lo),step(.48,.378,high))
                set_film(0,slip,.285)
                set_film(4,slip,.195)
            if code in ('MCL40','AMR26','VF-26','A526'):
                loX,hiX,baseH,highH={'MCL40':(-2.326,-2.098,.276,.306),
                                      'AMR26':(-2.536,-2.272,.291,.313),
                                      'VF-26':(-2.564,-2.291,.28,.318),
                                      'A526':(-2.601,-2.232,.24,.328)}[code]
                # Rays on the black blade resolve all the way down to
                # the root above the endplate at |Y| = 0.650 m.
                vane=mul(band(h,baseH,highH,.001),step(.655,.662,z),band(x,loX,hiX,.004))
                face=self.node('NewGeometry','Separate upright from return')
                normal=self.xyz(face.outputs['Normal'])[2]
                on_return=step(.164,.48,self.calc('ABSOLUTE',normal))
                if code=='MCL40':
                    # The dark, pointed paint return at the vane root is
                    # narrower than the projecting blade in side elevation.
                    u=mul(add(x,2.207),7.99)
                    centre=self.plus(add(x,2.10),-.076,.282)
                    v=mul(sub(h,centre),63.)
                    root=step(1.09,.94,add(mul(u,u),mul(v,v)))
                    root=mul(root,step(.643,.664,z))
                    on_return=self.calc('MAXIMUM',on_return,root)
                vane=mul(vane,on_return)
                col=over(vane,'090a0e','Graphite / secondary vane')
                set_film(0,vane,.569)
                set_film(1,vane,.056)
                set_film(2,vane,.012)
                set_film(3,vane,.31)
                set_film(4,vane,.013)
                set_film(4,vane,.021)
        if section in ('Cover','Shoulder'):
            if code=='R26':
                red=step(.06,.27,sub(r,g))
                col=ink(red,(1.12,.71,.77),'Signal red')
                set_film(4,red,.27)
                set_film(0,red,.293)
            if code in ('RB22','FW48','A526','VCARB-03'):
                dyes={'FW48':(.82,1.07,1.16),'A526':(.83,.927,1.15),
                      'RB22':(.87,.92,1.065),'VCARB-03':(.78,.93,1.15)}
                col=ink(step(.017,.114,sub(b,r)),dyes[code],'Distinguish the four blues')
            if code=='AMR26':
                col=ink(step(.013,.071,sub(g,r)),(.93,1.102,.931),'Green fairing')
            if code=='W17':
                col=ink(black,(.81,.89,.88),'Clear over graphite')
        return col

class Recoat(Coat):
    """Route the pigment, binder and thin-film maps to the same clean
    patch of factory lacquer before the embedded ink is ever evaluated.
    Unlike tinting an old mark, this also removes its specular silhouette.
    The original atlases and the other four editions remain linked."""
    def __init__(self,code):
        g=self.g=bpy.data.node_groups.new('Unprinted stock / '+code,'ShaderNodeTree')
        g.interface.new_socket(name='Footprint',in_out='OUTPUT',socket_type='NodeSocketFloat')
        stop=g.nodes.new('NodeGroupOutput')
        x,y,h=self.xyz(self.node('TexCoord','Local frame • metres').outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        band,step,mul,add=self.window,self.ramp,self.mul,self.add
        normal=self.xyz(self.node('NewGeometry','Facing / top skin').outputs['Normal'])[2]
        top=step(.19,.37,normal)
        if code=='AMR26':
            # Restrict the donor patch to the print area. Keep the rail,
            # intake lip, camera sponsor, Honda and race number intact.
            region=mul(band(x,-2.744,-1.730,.006),step(.094,.085,z))
        elif code=='W17':
            region=mul(band(x,-1.584,-1.275,.007),step(.104,.094,z),step(.565,.599,h))
        elif code=='FW48':
            region=add(add(mul(band(x,-2.117,-1.998,.006),step(.078,.068,z)),
                           mul(band(x,-2.444,-2.322,.005),step(.082,.076,z))),
                       add(mul(band(x,-2.631,-2.55,.004),step(.075,.068,z)),
                           mul(band(x,-2.806,-2.706,.003),step(.051,.035,z))))
        else:
            assert code=='MAC-26'
            region=mul(band(x,-2.397,-2.340,.004),step(.084,.079,z))
        wire(g,mul(top,region),stop.inputs[0])
        self.layout(stop)

    def apply(self,mat,code):
        t=mat.node_tree
        # Clean samples from each individual panel. Blender V runs
        # up while the exchange UV runs down.
        u,v={'FW48':(.07316002,.12408897),'MAC-26':(.0746408,.13645126),'AMR26':(.0688092,.10994028),'W17':(.06906348,.33864895)}[code]
        n=t.nodes.new('ShaderNodeGroup')
        n.node_tree=self.g
        n.width=206
        n.label='Unprinted stock • '+code
        # Correction patches, the camera-session decal and cut-out
        # wraps are in independent UV domains. Only the substrate and
        # clearcoat maps share this measurement.
        sheets=[a for a in t.nodes if a.type=='TEX_IMAGE' and a.image and 'circuit' in a.image.name.lower()]
        assert any('circuit.png' in a.image.name.lower() for a in sheets)
        assert any('circuit-rm.png' in a.image.name.lower() for a in sheets)
        n.location=(min(a.location.x for a in sheets)-254.,max(a.location.y for a in sheets)+410.)
        for a in sheets:
            links=[l.to_socket for l in a.outputs[0].links]
            if not links:continue
            clean=t.nodes.new('ShaderNodeTexImage')
            clean.label='Reference • clean paint'
            clean.image=a.image
            clean.inputs[0].default_value=(u,1.-v,0.)
            # Override the implicit UV attribute explicitly.
            control=t.nodes.new('ShaderNodeCombineXYZ')
            control.location=(a.location.x-498.,a.location.y-306.)
            control.inputs[0].default_value=u
            control.inputs[1].default_value=1.-v
            wire(t,control.outputs[0],clean.inputs[0])
            clean.location=(a.location.x-264.,a.location.y-306.)
            mix=t.nodes.new('ShaderNodeMixRGB')
            mix.label='Original finish / unprinted'
            mix.location=(a.location.x+266.,a.location.y-165.)
            for i,socket in enumerate((n.outputs[0],a.outputs[0],clean.outputs[0])):
                wire(t,socket,mix.inputs[i])
            for slot in links:wire(t,mix.outputs[0],slot)


def section(obj):
    if obj.type!='MESH' or obj.hide_render or len(obj.material_slots)!=1:return
    group=PARTS.get(obj.name.split(' • ')[0])
    if not group:return
    material=obj.active_material
    if not material or not material.node_tree:return
    if group=='Nose'and 'Machined alloy' in obj.name:return 'Probe'
    if 'Twill carbon' in obj.name:return 'Foil' if group=='Foreplane' else 'Weave'
    if 'Livery.circuit' in obj.name:return group


def enamel(code,key,material,cache):
    m=material.copy()
    m.name=code+' / '+key+' • satin and film'
    if key=='Nose'and code in ('FW48','MAC-26','AMR26','W17'):
        if 'primer' not in cache:cache['primer']=Recoat(code)
        cache['primer'].apply(m,code)
    t=m.node_tree
    p,=[n for n in t.nodes if n.type=='BSDF_PRINCIPLED']
    active=t.nodes.new('ShaderNodeGroup')
    active.label='Paddock • '+key+' / '+code
    if key not in cache:cache[key]=Coat(code,key).g
    active.node_tree=cache[key]
    active.width=285.
    active.use_custom_color=True
    active.color=(.115,.264,.258)
    active.location=p.location
    p.location.x+=422.
    for n in t.nodes:
        if n.type=='OUTPUT_MATERIAL':n.location.x+=440.
    for name in TARGET:
        s=p.inputs[name]
        wire(t,s.links[0].from_socket if s.is_linked else s.default_value,active.inputs[name])
        wire(t,active.outputs[name],s)
    m['Finish']=key
    m['Substrate']=material.name
    return m


def apply(scene,code,replace,groups=None):
    assert 'Panel lacquer' not in scene
    if groups is None:groups={}
    mapping={}
    cache={}
    count={}
    for o in list(scene.objects):
        tag=section(o)
        if not tag:continue
        q=o.copy()
        key=(tag,o.active_material)
        if key not in cache:cache[key]=enamel(code,*key,groups)
        q.material_slots[0].link='OBJECT'
        q.material_slots[0].material=cache[key]
        q['Original finish']=o.active_material.name
        mapping[o]=q
        count[tag]=count.get(tag,0)+1
    assert {'Nose','Arch','Weave','Shoulder'}<=set(count), (code,count)
    n=len(scene.objects)
    replace(scene.collection,mapping,'Film')
    bpy.context.view_layer.update()
    assert len(scene.objects)==n
    assert not set(mapping)&set(scene.objects) and set(mapping.values())<=set(scene.objects)
    for o,q in mapping.items():
        assert o.data==q.data and o.matrix_world==q.matrix_world
        assert o.active_material!=q.active_material
    scene['Panel lacquer']=identity()
    scene['Finish groups']=json.dumps(count,sort_keys=True)
    return count
