"""Removable, station-based printing on the formed safety rail.

Model axes in this material are X rearward, Y starboard and Z up. The
metrology file records each rail's sampled centre height as H(-X) in
metres. Mark dimensions and offsets are in mm. Locations and gloss are
visual estimates from the two views, never manufacturer measurements.
"""
from pathlib import Path
from hashlib import sha256
import json
import bpy
from forebody_enamel import Coat,TARGET,wire
from forebody_bridge_art import BOXES,RECORDS,FILES

SOURCE=Path(__file__).resolve()
BOOK=SOURCE.with_suffix('.json')
CARS=json.loads(BOOK.read_bytes())
TAG='Paddock • arch lettering'
PLATE=SOURCE.with_name('BridgePrint.png')
INK=(.368,.246,.091,.192,.021)
SATIN=(.384,.224,.093,.232,.047)
WEAVE={
    'W17':('090c10','25272a',(.268,.262,.211,.118,.125)),
    'SF-26':('090a0c','26262b',(.328,.251,.157,.164,.115)),
    'MCL40':('0b0c0f','262629',(.369,.229,.138,.197,.082)),
    'RB22':('080a10','1a1b24',(.457,.143,.069,.308,.037)),
    'FW48':('07090e','22242b',(.291,.269,.211,.147,.108)),
    'VCARB-03':('080b11','26272f',(.391,.207,.102,.244,.054)),
    'MAC-26':('08090c','1f2025',(.342,.212,.102,.194,.052))}
PAINT={
    'A526':('e786b3',(.329,.272,.181,.183,.059)),
    'VF-26':('e5e4e3',(.337,.234,.137,.192,.067)),
    'R26':('85868a',(.256,.273,.233,.145,.791)),
    'MAC-26':('e4e3e1',(.321,.262,.161,.176,.072))}


def signature():
    return sha256(b''.join(q.read_bytes()for q in (SOURCE,BOOK,PLATE,SOURCE.with_name('forebody_bridge_art.py')))).hexdigest()


def predecessor(code):
    if code=='AMR26':
        from forebody_stencil import TAG as previous
        return previous
    return 'Paddock • Arch / '+code


class Bridge(Coat):
    def patch(self,key,x,y,h,centre,v,w,t):
        if key not in BOXES:
            return self.label(key,x,y,h,centre,v,w,t)
        # Local plate crop with an explicit outside mask. No photographed
        # lighting, shadows, grime or baked reflections are on this plate.
        im=bpy.data.images.load(str(PLATE),check_existing=True)
        u0,v0,u1,v1=BOXES[key]
        px,py=im.size
        col=self.plus(self.mul(self.calc('SIGN',y),self.add(x,centre)),-1./w,.5)
        row=self.plus(self.sub(h,v),1./t,.5)
        st=self.node('CombineXYZ','Die • '+key)
        wire(self.g,self.plus(col,(u1-u0)/px,u0/px),st.inputs[0])
        wire(self.g,self.plus(row,(v1-v0)/py,1.-v1/py),st.inputs[1])
        tex=self.node('TexImage',key,image=im,interpolation='Linear',extension='CLIP')
        wire(self.g,st.outputs[0],tex.inputs[0])
        index=RECORDS[key]
        if index=='sainz':
            url,proof='bahrain-03-williams.webp / number 55',sha256(PLATE.read_bytes()).hexdigest()
        elif index in FILES:url,proof=FILES[index]
        else:
            info=json.loads(SOURCE.with_name('impressions.json').read_bytes())[index]
            url,proof=info['url'],info['sha256']
        tex['Origin']=url;tex['Reference']=proof
        return self.mul(tex.outputs['Alpha'],self.window(col,0.,1.,.001),self.window(row,0.,1.,.001)),tex.outputs['Color']

    def __init__(self,code):
        recipe=CARS[code]
        g=self.g=bpy.data.node_groups.new('Arch / '+code+' / die cut','ShaderNodeTree')
        g['Plate']=signature()
        g['References']=', '.join(recipe['refs'])
        g['Centre line fit (mm)']=recipe['fit']
        for io in ('INPUT','OUTPUT'):
            for j,name in enumerate(TARGET):
                q=g.interface.new_socket(name=name,in_out=io,socket_type='NodeSocketFloat'if j else 'NodeSocketColor')
                if j:q.min_value=0.;q.max_value=1.
        for name in ('Wrap','Lettering'):
            dial=g.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketFloat')
            dial.min_value=0.;dial.max_value=1.;dial.default_value=1.
        start=g.nodes.new('NodeGroupInput')
        out=g.nodes.new('NodeGroupOutput')
        col,*film=list(start.outputs)[:6]
        coat=start.outputs['Wrap']
        ink=start.outputs['Lettering']
        add,mul,sub,step,band=self.add,self.mul,self.sub,self.ramp,self.window
        coords=self.node('TexCoord','Car axes')
        x,y,h=self.xyz(coords.outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        u=mul(x,-1.)
        a,b,c,d,e=recipe['arc']
        height=self.plus(u,self.plus(u,self.plus(u,self.plus(u,e,d),c),b),a)
        rise=sub(h,height)
        face=self.node('NewGeometry','Exterior and return')
        tr=self.node('VectorTransform','Face in vehicle frame',vector_type='NORMAL',
                     convert_from='WORLD',convert_to='OBJECT')
        wire(g,face.outputs['True Normal'],tr.inputs[0])
        _,normal,nup=self.xyz(tr.outputs[0])
        dot=mul(normal,self.calc('SIGN',y))
        outer=step(.04,.27,dot)
        inner=step(-.04,-.25,dot)
        tabs=self.node('Attribute','Mounted cheek',attribute_name='Heel')
        web=tabs.outputs['Fac']
        if code=='AMR26':
            on=mul(step(.044,.084,z),step(.615,.679,h),band(u,-.133,recipe['tip']+.020,.009))
        elif code=='VF-26':
            on=self.calc('MAXIMUM',mul(step(.068,.115,z),step(.615,.679,h),
                                       band(u,-.299,recipe['tip']+.036,.013)),step(.786,.796,h))
        else:
            on=mul(step(.068,.115,z),step(.615,.679,h),band(u,-.133,recipe['tip']-.012,.013))

        on=self.calc('MAXIMUM',on,web)
        def lay(factor,ground,title,finish):
            nonlocal col
            col=self.mix(factor,col,ground,label=title)
            for j,value in enumerate(finish):film[j]=self.plus(factor,sub(value,film[j]),film[j])
        if code in WEAVE:
            base,highlight,cfrp=WEAVE[code]
            tow=self.fabric(x,y,h)
            clear=self.mix(tow,base,highlight,label='Carbon • diagonal 2/2')
            spread=self.plus(sub(tow,.44),-.078,cfrp[0])
            laminate=(spread,*cfrp[1:])
        if code in PAINT:
            enamel,finish=PAINT[code]
        if code=='AMR26':
            # Cover the old two-line run all the way round the bend,
            # while retaining the forward crest on the central bridge.
            ground=self.mix(step(.394,.495,u),'051718','006352',label='Upper green return')
            lay(mul(on,coat),ground,'Green heel and leading fillet',(.288,.223,.225,.137,.269))
        elif code=='MAC-26':
            # Only the ivory outer leg returns onto the heel. At the
            # break, a slanted tip of black climbs onto the upper surface.
            knee=self.plus(rise,-.72,.166)
            light=mul(step(-.003,.003,sub(u,knee)),step(-.001,.001,y))
            under=step(-.012,-.018,rise)
            lay(mul(on,coat),clear,'Lower carbon rail',laminate)
            lay(mul(on,light,sub(1.,under),coat),enamel,'Porcelain • asymmetric return',finish)
            plate=mul(step(.068,.036,z),band(u,.587,.895,.009))
            edge=step(.717,.720,h)
            lay(mul(coat,plate),self.mix(edge,'0c0d11','e2e3e1'),'Carbon shoe / front',finish)
            label,_=self.label('cadillac',x,y,h,.736,.746,.056,.022)
            lay(mul(label,plate,outer,ink),'131418','Crest above return',INK)
        elif code=='W17':
            # Keep the separate Bonvoy marks on top, the front saddle and
            # the CrowdStrike band across the bend.
            lay(mul(self.calc('MAXIMUM',web,mul(on,band(u,-.054,.237,.027),step(.84,.50,nup))),coat),
                clear,'Dark weave below upper foil',laminate)
        elif code=='R26':
            # The inner face is bare laminate with reversed white lettering.
            lay(mul(coat,on),enamel,'Titanium paint',finish)
            lay(mul(coat,on,inner),'15161a','Inboard graphite',SATIN)
        elif code in WEAVE:
            lay(mul(on,coat),clear,'Lacquer over weave',laminate)
        else:
            lay(mul(on,coat),enamel,'Local enamel',finish)
        if code=='SF-26':
            # Fine white return on the saddle above the cockpit script.
            lay(mul(web,coat,step(.731,.727,h)),'e7e6e4','Heel return',PAINT['VF-26'][1])
        if code=='VCARB-03':
            lay(mul(web,coat,step(.754,.728,h)),'0b1332','Indigo return',(.342,.216,.14,.195,.115))
        if code=='VF-26':
            # The real upper is ivory. Exposed laminate continues up the
            # underside of the blade in front of the crown, not across it.
            boundary=self.plus(sub(u,.708),-.544,.784)
            shoe=mul(step(.064,.025,z),step(.659,.717,u),step(.003,-.003,sub(h,boundary)))
            lay(mul(coat,shoe),'101014','Lower blade',SATIN)
        if code=='FW48':
            a,rgb=self.patch('sainz',x,y,h,-.068,.734,.083,.0134)
            lay(mul(a,web,outer,ink),rgb,'Sainz • Spanish flag',INK)
        if code=='A526':
            lay(mul(coat,web),'10387d','Blue headrest tab',(.279,.244,.205,.151,.324))
            boundary=self.plus(rise,-1.08,.123)
            base=mul(step(-.004,.004,sub(boundary,u)),on)
            lay(mul(coat,base),'0b2c6d','Blue paint / diagonal cut',(.304,.239,.182,.163,.335))
        if code=='MCL40':
            # Papaya on both rounded shoulders of the front crown.
            tip=mul(step(.493,.558,u),band(z,.030,.102,.012),band(h,.845,.873,.006),step(-.14,.45,nup))
            lay(mul(coat,tip),'fd5021','Papaya crown tick',(.296,.244,.18,.138,.066))
        for key,cx,v,w,t,colour,*mode in recipe['labels']:
            inside=mode==['in']
            a,rgb=self.patch(key,x,mul(-1.,y)if inside else y,rise,cx*.001,v*.001,w*.001,t*.001)
            f=mul(on,inner if inside else outer,a,ink)
            gloss=SATIN if code=='RB22'else INK
            lay(f,rgb if colour is None else colour,('Inside / 'if inside else 'Side / ')+key,gloss)
        for plug,value in zip(out.inputs,[col]+film):wire(g,value,plug)
        self.layout(out)


HEM='Paddock • cockpit return'


class ReturnLine(Coat):
    """Continue the two-colour break on the part below the sleeve."""
    def __init__(self):
        g=self.g=bpy.data.node_groups.new('VCARB-03 / indigo shoulder','ShaderNodeTree')
        g['Plate']=signature()
        for io in ('INPUT','OUTPUT'):
            for j,k in enumerate(TARGET):
                q=g.interface.new_socket(name=k,in_out=io,socket_type='NodeSocketFloat'if j else 'NodeSocketColor')
                if j:q.min_value=0.;q.max_value=1.
        dial=g.interface.new_socket(name='Wrap',in_out='INPUT',socket_type='NodeSocketFloat')
        dial.min_value=0.;dial.max_value=1.;dial.default_value=1.
        start=g.nodes.new('NodeGroupInput')
        out=g.nodes.new('NodeGroupOutput')
        col,*film=list(start.outputs)[:6]
        coord=self.node('TexCoord','Shoulder • local')
        x,y,h=self.xyz(coord.outputs['Object'])
        width=self.calc('ABSOLUTE',y)
        # Keep the die above Cash App. Run it upwards into the engine
        # cover at the back and return it behind the headrest at the front.
        edge=self.plus(self.mul(x,x),.124,.6965)
        front=self.plus(self.sub(h,.700),.34,-.176)
        on=self.mul(self.ramp(-.001,.001,self.sub(h,edge)),
                    self.ramp(-.0015,.0015,self.sub(x,front)),
                    self.ramp(.227,.181,x),self.ramp(.269,.307,width),
                    self.ramp(.788,.755,h),start.outputs['Wrap'])
        shade=self.mix(self.ramp(.711,.738,h),'111843','0b1332',label='Indigo shoulder')
        wire(g,self.mix(on,col,shade),out.inputs[0])
        for j,(cur,value)in enumerate(zip(film,(.342,.216,.14,.195,.115))):
            wire(g,self.plus(on,self.sub(value,cur),cur),out.inputs[j+1])
        self.layout(out)


def returns(sc,code,cache=None):
    if code!='VCARB-03':return
    panels={o.active_material for o in sc.objects if 'Original finish'in o and o.active_material['Finish']=='Shoulder'}
    assert panels
    for mat in panels:
        g=mat.node_tree
        bsdf,=[p for p in g.nodes if p.type=='BSDF_PRINCIPLED']
        if cache is not None and HEM not in mat:
            if HEM not in cache:cache[HEM]=ReturnLine().g
            insert=g.nodes.new('ShaderNodeGroup')
            insert.node_tree=cache[HEM]
            insert.label=HEM
            insert.location=bsdf.location;insert.width=244.
            bsdf.location.x+=306.
            for p in g.nodes:
                if p.type=='OUTPUT_MATERIAL':p.location.x+=306.
            for k in TARGET:
                pin=bsdf.inputs[k]
                wire(g,pin.links[0].from_socket,insert.inputs[k])
                wire(g,insert.outputs[k],pin)
            mat[HEM]=signature()
        n,=[p for p in g.nodes if p.label==HEM]
        assert n.node_tree['Plate']==mat[HEM]==signature()
        assert n.inputs['Wrap'].default_value==1.
        for k in TARGET:
            assert bsdf.inputs[k].links[0].from_node==n
            assert n.inputs[k].links[0].from_node.label=='Paddock • Shoulder / '+code


def arch(sc):
    mat,={o.active_material for o in sc.objects if 'Original finish'in o and o.active_material['Finish']=='Arch'}
    assert not mat.library
    return mat


def mount(sc,code,cache):
    returns(sc,code,cache)
    mat=arch(sc)
    if TAG not in mat:
        if code not in cache:cache[code]=Bridge(code).g
        g=mat.node_tree
        shader,=[p for p in g.nodes if p.type=='BSDF_PRINCIPLED']
        press=g.nodes.new('ShaderNodeGroup')
        press.label=TAG
        press.node_tree=cache[code]
        press.location=shader.location;press.width=272.
        shader.location.x+=370.
        for p in g.nodes:
            if p.type=='OUTPUT_MATERIAL':p.location.x+=370.
        for key in TARGET:
            pin=shader.inputs[key]
            assert pin.links[0].from_node.label==predecessor(code)
            wire(g,pin.links[0].from_socket,press.inputs[key])
            wire(g,press.outputs[key],pin)
        mat[TAG]=signature()
    sc[TAG]=mat[TAG]
    return proof(sc,code)


def proof(sc,code):
    returns(sc,code)
    mat=arch(sc)
    assert sc[TAG]==mat[TAG]==signature()
    g=mat.node_tree
    press,=[p for p in g.nodes if p.label==TAG]
    assert press.node_tree['Plate']==mat[TAG]
    labels=[x[0]for x in CARS[code]['labels']]
    if code=='FW48':labels.append('sainz')
    if code=='MAC-26':labels.append('cadillac')
    names={p.label for p in press.node_tree.nodes if p.type=='TEX_IMAGE'}
    assert set(labels)==names-{'2/2 twill / 1.45 mm'},(code,names)
    shader,=[p for p in g.nodes if p.type=='BSDF_PRINCIPLED']
    for i in ('Wrap','Lettering'):
        assert not press.inputs[i].is_linked and press.inputs[i].default_value==1.
    for k in TARGET:
        assert shader.inputs[k].links[0].from_node==press
        assert press.inputs[k].links[0].from_node.label==predecessor(code)
    return labels
