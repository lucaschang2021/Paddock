"""Registered Bahrain side graphics for the W17, including both end plates."""
from pathlib import Path
from hashlib import sha256
import bpy

from forebody_enamel import Coat, wire, TARGET
from forebody_silver import FOIL, stamp

TAG = 'Paddock • W17 silver foils'


def identity():
    return sha256(Path(__file__).read_bytes()+stamp().encode()).hexdigest()


def sections(code):
    assert code == 'W17'
    return ('Cover', 'Shoulder')


class Spoke(Coat):
    """One three-armed print, with two silver densities on each arm."""
    def __init__(self):
        g = self.g = bpy.data.node_groups.new('Metal transfer · three blades', 'ShaderNodeTree')
        for name in ('Across', 'Drop', 'Radius'):
            g.interface.new_socket(name=name, in_out='INPUT', socket_type='NodeSocketFloat')
        g.interface.new_socket(name='Silver', in_out='OUTPUT', socket_type='NodeSocketFloat')
        first = g.nodes.new('NodeGroupInput')
        end = g.nodes.new('NodeGroupOutput')
        x, y, r = list(first.outputs)[:3]
        a = self.calc('ABSOLUTE', x)
        b = self.plus(.5, y, self.mul(.8660254, a))
        c = self.mul(-1., y)
        t = self.calc('MAXIMUM', b, c)
        side = self.plus(.5, a, self.mul(-.8660254, y))
        direction = self.plus(-2., self.calc('LESS_THAN', x, 0.), 1.)
        side = self.mul(direction, side)
        cross = self.plus(self.calc('GREATER_THAN', c, b), self.sub(x, side), side)
        edge = self.plus(4.94, self.calc('ABSOLUTE', cross), t)
        shade = self.plus(.214, self.ramp(-.84, .84, cross), .418)
        value = self.mul(shade, self.ramp(1.55, -1.55, self.sub(edge, r)))
        wire(g, value, end.inputs['Silver'])
        self.layout(end)


def airbox_field(c,x,z,h):
    w=c.window
    return c.mul(w(x,.138,.819,.009),w(h,.752,.993,.01),w(z,.027,.257,.008))


# Developed W17 side bands. x, width at the lower edge, width on top,
# developed length on the skin and additional chordwise sweep (metres).
FOIL_RUNS = (
    (.817, .080, .089, .225, -.014),
    (.672, .111, .118, .254, -.028),
    (.478, .163, .161, .287, -.043),
    (.253, .158, .179, .309, -.040),
    (.010, .212, .256, .325, -.020),
)

class SideInk(Coat):
    """Develop the signed W17 transfers in vehicle metres before fitting the foils."""
    def __init__(self, key):
        g=self.g=bpy.data.node_groups.new('W17 / Side lettering / '+key,'ShaderNodeTree')
        g['Application']=identity()
        for direct in ('INPUT','OUTPUT'):
            for j,k in enumerate(TARGET):
                g.interface.new_socket(name=k,in_out=direct,
                    socket_type='NodeSocketFloat' if j else 'NodeSocketColor')
        start,end=g.nodes.new('NodeGroupInput'),g.nodes.new('NodeGroupOutput')
        base,*film=list(start.outputs)[:6]
        add,sub,mul,step,w,plus=self.add,self.sub,self.mul,self.ramp,self.window,self.plus
        def maximum(a,b):return self.calc('MAXIMUM',a,b)
        x,y,h=self.xyz(self.node('TexCoord','Vehicle metres').outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        def apply(mask,colour,params,title):
            nonlocal base,film
            base=self.mix(mask,base,colour,label=title)
            film=[plus(mask,sub(v,f),f) for f,v in zip(film,params,strict=True)]
        black=(.238,.365,.426,.153,.098)
        white=(.337,.244,.209,.183,.018)
        def print_mark(name,centre,height,width,depth,climb,support,vertical=h):
            a,_=self.label(name,x,y,vertical,-centre,height,width,depth,rake=-climb)
            apply(mul(a,support),'faf9f7',white,name+' / positive')

        if key=='Shoulder':
            # The Bahrain side profile is registered to the two wheel hubs.
            # Reconstruct five individual silver islands, with a narrow
            # black inset and a strip of turquoise converging at the rear.
            pod=mul(w(x,-.464,1.127,.009),step(.328,.349,z),step(.199,.254,h))
            fall=step(.49,1.078,x)
            turn=step(-.104,-.321,x)
            high=plus(-.080,x,add(.460,mul(.132,turn)))
            high=sub(high,mul(.019,fall))
            high=add(high,mul(.036,step(.094,.714,x),step(1.06,.719,x)))
            belt=mul(add(.028,mul(.035,step(.234,-.121,x))),step(1.079,.783,x))
            t=sub(h,high)
            # Develop the silver across the shoulder rather than terminating
            # a transfer on a triangle whose tangent happens to face up.
            # Blend height and lateral depth in a single projection. Using
            # a second ramp at the tangent produces a kink seen from above.
            tangent=plus(plus(-.180,x,-.130),x,.677)
            runout=sub(h,plus(-.065,x,.460))
            d=plus(.702,runout,mul(.790,sub(tangent,z)))
            # Blend into the factory intake single stripe on the top face.
            # The hand-off runs through the broad silver field, never at
            # constant X across the metallic stripe and the bare substrate.
            lane=plus(.91,d,x)
            turn_in=mul(step(.613,.666,z),step(-.307,-.243,x))
            handoff=maximum(turn_in,step(-.094,-.047,lane))
            t=add(t,mul(.164,step(.642,.516,z),step(-.126,-.318,x)))
            outside=mul(pod,handoff,step(.668,.638,h))
            heel=mul(w(x,.456,.958,.012),w(z,.213,.364,.019),step(.613,.587,h))
            outside=maximum(outside,heel)
            apply(outside,'0d1016',(.344,.213,.185,.169,.141),'Black side ground')
            water=mul(outside,step(.0010,-.0010,t),step(-.001,.001,add(t,belt)))
            apply(water,'008881',(.326,.224,.159,.182,.269),'Turquoise / tapered ribbon')

            # aft-most to forward-most. Each station describes the lower
            # centre, width and shear along the developed surface.
            inner=plus(-.041,step(.13,.596,x),.404)
            bright=0.
            for centre,foot,run,head,lean in FOIL_RUNS:
                height=mul(1./(head-.008),sub(d,.008))
                width=plus(height,run-foot,foot)
                loc=plus(lean,height,centre)
                flow=plus(-.91,d,sub(loc,x))
                edge=sub(self.calc('ABSOLUTE',flow),mul(.5,width))
                if centre==FOIL_RUNS[-1][0]:
                    edge=sub(mul(-1.,flow),mul(.5,width))
                inset=maximum(maximum(sub(.007,t),sub(d,head)),sub(inner,z))
                radius=.019
                a,b=maximum(0.,add(radius,edge)),maximum(0.,add(radius,inset))
                outside_dist=self.calc('SQRT',plus(a,a,mul(b,b)))
                corner=add(sub(outside_dist,radius),
                           self.calc('MINIMUM',maximum(add(radius,edge),add(radius,inset)),0.))
                bright=maximum(bright,step(.001,-.001,corner))
            apply(mul(outside,bright),'747d8c',(.325,.226,.142,.173,.599),'Five brushed foils')
            print_mark('petronastext',.361,.365,.722,.094,.021,pod)

            # The line of type sits immediately below the top tangent.
            # Compensate the small change in lateral depth along the rail.
            rail=mul(w(z,.279,.412,.009),w(h,.565,.731,.012),w(x,-.045,.665,.012))
            apply(rail,'0e1015',(.328,.207,.153,.171,.098),'Cowl return')
            centre=plus(-.038,step(.18,.623,x),.375)
            vertical=add(plus(.35,sub(centre,z),.656),mul(.84,sub(h,.656)))
            print_mark('teamviewer',.370,.656,.475,.049,.028,rail,vertical)
        else:
            cap=airbox_field(self,x,z,h)
            apply(cap,'0e1015',(.307,.235,.189,.139,.132),'Engine lacquer')
            # The panes and word must remain on the vertical inlet wall.
            # The front airbox and the removable cowl share this station.
            v=plus(.136,sub(.116,z),mul(.90,sub(h,.924)))
            side=self.calc('SIGN',y)
            dx=sub(x,plus(-.044,side,.355))
            ms,_=self.label('ms',dx,y,v,0.,0.,.307,.055)
            cap=mul(cap,step(.054,.076,z))
            apply(mul(ms,cap),'faf9f7',white,'Microsoft / positive')
            u=mul(side,dx)
            corona=mul(cap,w(u,.165,.240,.0008),w(v,-.035,.035,.0008))
            a=step(.202,.203,u)
            b=step(-.0005,.0005,v)
            squares=self.mix(b,self.mix(a,'ffb900','00a4ef'),self.mix(a,'7fba00','f25022'))
            bars=maximum(w(u,.200,.205,.0005),w(v,-.0023,.0023,.0005))
            apply(mul(corona,sub(1.,bars)),squares,white,'Microsoft / panes')
            print_mark('solera',.569,.796,.291,.036,.012,cap)
            dx=mul(side,sub(x,.569))
            ymark=plus(.012,sub(x,.569),h)
            twin,_=self.label('solera',dx,1.,ymark,.296,.796,.291,.036)
            apply(mul(cap,twin,w(dx,-.205,-.146,.001)),'faf9f7',white,'SOLERA / tail')
        for p,q in zip(end.inputs,[base,*film]):
            wire(g,q,p)
        self.layout(end)


class Substrate(Coat):
    """Select obsolete ink on the old print, not the reshaped body.

    The engine chart on the 8192 atlas is symmetric about U=4352.
    The rear wordmark ends at row 3194. The next row of obsolete
    transfers begins at 3203. Protect the ends of SOLERA at row 3848.
    Clean the carrier in all channels before applying the new foil.
    """
    def __init__(self, key):
        g = self.g = bpy.data.node_groups.new('W17 / Clean stock / '+key, 'ShaderNodeTree')
        g.interface.new_socket(name='Colour', in_out='INPUT', socket_type='NodeSocketColor')
        g.interface.new_socket(name='Release', in_out='OUTPUT', socket_type='NodeSocketFloat')
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        band, mul, sub, ramp = self.window, self.mul, self.sub, self.ramp
        if key == 'Cover':
            u,v,_ = self.xyz(self.node('TexCoord', 'Registered print').outputs['UV'])
            d = self.calc('ABSOLUTE', sub(mul(8192.,u),4352.))
            row = mul(8192.,sub(1.,v))
            field = mul(ramp(598.,594.,d),band(row,3198.,3908.,1.5))
            protect = mul(band(d,181.,263.,1.),ramp(3840.,3844.,row))
            erase = mul(field,sub(1.,protect))
            # The original lettering has a faint navy rectangle behind it.
            # Only neutralise the carrier. Preserve the ink and its fringe.
            r,_,_ = self.xyz(start.outputs[0])
            backing = mul(band(row,2853.,3198.,1.5),band(d,71.,244.,1.),ramp(.013,.0063,r))
            # Two residual underlines from the original transfer, on the
            # inner edge of the lettering. They follow different tapers.
            def sliver(lo,hi,offset,slope):
                centre = self.plus(slope,sub(row,3000.),offset)
                return mul(band(row,lo,hi,.75),band(sub(d,centre),-5.,5.,1.))
            right = mul(ramp(.532,.535,u),sliver(2949.,3000.,107.,.1606))
            left = mul(ramp(.532,.529,u),sliver(3074.,3126.,104.65,.2568))
            mask = self.calc('MAXIMUM', self.calc('MAXIMUM',erase,backing), self.add(left,right))
        else:
            # The two rails occupy different charts. Match the original
            # print in the exposed section, clear of the sidepod graphics.
            x,y,h = self.xyz(self.node('TexCoord', 'Body metres').outputs['Object'])
            z = self.calc('ABSOLUTE', y)
            mask = mul(band(x,.676,1.571,.006),band(h,.47,.894,.007),
                       ramp(.721,.758,self.plus(.167,z,x)),band(z,.155,.320,.011))
        if key=='Cover':
            # A separate diffuse branch detects the cyan mirror enamel.
            # Retire the old panes before it sees the cover colour.
            x,y,h=self.xyz(self.node('TexCoord','Airbox blank / m').outputs['Object'])
            mask=self.calc('MAXIMUM',mask,airbox_field(self,x,self.calc('ABSOLUTE',y),h))
        wire(g, mask, end.inputs['Release'])
        self.layout(end)

    def clean(self, tree):
        plates = [n for n in tree.nodes if n.type == 'TEX_IMAGE' and n.image and
                  'circuit' in n.image.name.lower() and n.outputs[0].is_linked]
        assert len(plates) >= 2, [n.image.name for n in plates]
        ink = next(n for n in plates if 'circuit.png' in n.image.name.lower())
        assert any('circuit-rm.png' in n.image.name.lower() for n in plates)
        release = tree.nodes.new('ShaderNodeGroup')
        release.node_tree = self.g
        release.label = 'Registered unprinted stock'
        release.location = ink.location.x+265., ink.location.y+238.
        coord = tree.nodes.new('ShaderNodeCombineXYZ')
        coord.location = ink.location.x-440., ink.location.y-280.
        # A uniform 50 px square in both atlases (12/12/15 and 232/60/13).
        coord.inputs[0].default_value = 4135.5/8192.
        coord.inputs[1].default_value = 1.-3275.5/8192.
        for n in plates:
            assert list(n.image.size)==[8192,8192], n.image.name
            plugs = [l.to_socket for l in n.outputs[0].links]
            clean = tree.nodes.new('ShaderNodeTexImage')
            clean.image = n.image
            clean.label = 'Graphite sample'
            clean.location = n.location.x-227., n.location.y-192.
            clean.hide = True
            wire(tree,coord.outputs[0],clean.inputs[0])
            mix = tree.nodes.new('ShaderNodeMixRGB')
            mix.location = n.location.x+263., n.location.y-34.
            mix.label = 'Bare graphite / '+n.image.name
            for i, source in enumerate((release.outputs[0], n.outputs[0], clean.outputs[0])):
                wire(tree,source,mix.inputs[i])
            for plug in plugs:
                wire(tree,mix.outputs[0],plug)
        wire(tree,ink.outputs[0],release.inputs[0])


class Transfer(Coat):
    def __init__(self, code, key):
        g = self.g = bpy.data.node_groups.new('W17 / Foil / '+key, 'ShaderNodeTree')
        g['Application'] = identity()
        for kind in ('INPUT', 'OUTPUT'):
            for j, field in enumerate(TARGET):
                g.interface.new_socket(name=field, in_out=kind,
                                       socket_type='NodeSocketColor' if not j else 'NodeSocketFloat')
        control = g.interface.new_socket(name='Transfer', in_out='INPUT', socket_type='NodeSocketFloat')
        control.min_value, control.max_value, control.default_value = 0., 1., 1.
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        plate=self.node('Group','Single flank impression',node_tree=SideInk(key).g)
        for name in TARGET:
            wire(g,start.outputs[name],plate.inputs[name])
        colour,*film=[plate.outputs[k] for k in TARGET]
        add, sub, mul, ramp, band = self.add, self.sub, self.mul, self.ramp, self.window
        xyz = self.node('TexCoord', 'Body metres').outputs['Object']
        x, y, h = self.xyz(xyz)
        z = self.calc('ABSOLUTE', y)
        # Mask out the ridge and the neighbouring wordmarks. Both body
        # panels share one continuous developed-height field. Keep the
        # original ink and material outputs beyond the transfer.
        run = self.plus(.167, z, x)
        # On the new surface the wordmark is displaced relative to
        # the old projection. Reserve its actual UV silhouette.
        rear = 0.
        if key == 'Cover':
            u,v,_ = self.xyz(self.node('TexCoord', 'Rear print').outputs['UV'])
            d = self.calc('ABSOLUTE', sub(mul(8192.,u),4352.))
            row = mul(8192., sub(1.,v))
            r,_,_ = self.xyz(colour)
            rear = mul(band(d,71.,244.,1.), band(row,2853.,3198.,1.5),
                       ramp(.011,.125,r))
        upper = mul(band(x, .399, .816), band(h, .748, 1.15))
        if key == 'Shoulder':
            edge = ramp(.137, .169, z)
        else:
            edge = ramp(.024, .038, z)
        region = mul(band(x, .676, 1.507, .006), band(h, .492, .894, .007),
                     ramp(.721, .758, run), ramp(.32, .304, z),
                     edge, sub(1., rear), sub(1., upper), start.outputs['Transfer'])
        X = mul(1000., x)
        T = self.plus(-800., h, mul(600., z))
        unit = Spoke().g
        value = 0.
        for i, (centre, drop, radius) in enumerate(FOIL):
            s = self.node('Group', 'Silver foil / '+str(i+1), node_tree=unit)
            wire(g, sub(X, float(centre)), s.inputs[0])
            wire(g, sub(T, float(drop)), s.inputs[1])
            wire(g, float(radius), s.inputs[2])
            value = self.calc('MAXIMUM', value, s.outputs['Silver'])
        silver = ramp(.02, .39, value)
        pigment = self.mix(value, colour, 'f9faff', label='Split silver print')
        result = self.mix(region, colour, pigment, label='Clear at the edges')
        wire(g, result, end.inputs[0])
        # Only the silver arms receive a new binder. Between them the
        # original lacquer and its reflections continue uninterrupted.
        foil = (.307, .381, .291, .164, .556)
        mask = mul(region, silver)
        for j, (old, flash) in enumerate(zip(film, foil, strict=True)):
            wire(g, self.plus(mask, sub(flash, old), old), end.inputs[j+1])
        self.layout(end)


# The bridge, vanes and both sets of end plates have independent
# material slots. Register on the visible wall, leaving the reverse,
# horizontal wing elements, carbon weave and hardware unchanged.
GRID_TAG = 'W17 / Bahrain side registration'
FACES = {'Nose': ('amg', 'einhell'), 'Arch': ('amd', 'nu'),
         'Floor': ('signify',), 'Foreplane': ('iwc', 'ms'),
         'Aft': ('snapdragon', 'crowdstrike', 'petronastext', 'primax')}


class FacePrint(Coat):
    def __init__(self, key):
        g=self.g=bpy.data.node_groups.new(GRID_TAG+' / '+key,'ShaderNodeTree')
        g['Application']=identity()
        for direct in ('INPUT','OUTPUT'):
            for j,k in enumerate(TARGET):
                g.interface.new_socket(name=k,in_out=direct,
                    socket_type='NodeSocketFloat' if j else 'NodeSocketColor')
        start,end=g.nodes.new('NodeGroupInput'),g.nodes.new('NodeGroupOutput')
        base,*film=list(start.outputs)[:6]
        add,sub,mul,step,w,plus=self.add,self.sub,self.mul,self.ramp,self.window,self.plus
        x,y,h=self.xyz(self.node('TexCoord','Vehicle metres').outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        side=self.calc('SIGN',y)
        nx,ny,nh=self.xyz(self.node('NewGeometry','Side normal').outputs['Normal'])
        across=self.calc('ABSOLUTE',ny)

        def lay(mask,colour,params,title):
            nonlocal base,film
            base=self.mix(mask,base,colour,label=title)
            film=[plus(mask,sub(v,f),f) for f,v in zip(film,params,strict=True)]

        def rect(a,b,lo,hi,limit):
            return mul(w(x,a,b,.004),w(h,lo,hi,.002),limit)

        def word(name,X,H,W,D,climb,limit,dye='f7f7f4'):
            a,_=self.label(name,x,y,h,-X,H,W,D,rake=-climb)
            lay(mul(a,limit),dye,white,name+' / one positive')

        black=(.321,.261,.227,.167,.118)
        white=(.323,.224,.165,.185,.023)
        if key=='Nose':
            # Register the slanted rear edge to the cockpit. The narrow
            # turquoise line above the aluminium panel stays uninterrupted.
            u=mul(-1.,x)
            flank=step(.124,.168,z)
            panel=rect(-1.479,-.672,.444,.642,flank)
            shelf=plus(.012,sub(u,1.14),h)
            split=step(-.0013,.0013,sub(u,plus(1.02,sub(h,.506),.822)))
            stock=mul(panel,split,w(shelf,.507,.604,.0015))
            lay(panel,'0e1014',black,'Black tub')
            lay(stock,'b0b4bb',(.301,.287,.274,.156,.617),'Silver / AMG tongue')
            pin=mul(panel,step(.877,.939,u),w(shelf,.614,.648,.0015))
            lay(pin,'038e88',(.298,.277,.205,.144,.343),'AMG / cyan return')
            word('amg',-1.130,.558,.339,.034,-.005,flank,'07090a')
            # Preserve the silver nose spine above the curved black chin.
            flank=mul(step(.069,.078,z),step(.25,.48,across))
            ledge=plus(-.345,sub(u,2.60),.274)
            lip=mul(rect(-2.804,-2.488,.169,.335,flank),w(sub(h,ledge),-.046,.047,.002))
            lay(lip,'111318',black,'Chin / clear backing')
            word('einhell',-2.670,.266,.207,.036,-.344,flank)
        elif key=='Floor':
            outside=step(.709,.743,z)
            body=rect(-.891,-.43,.212,.316,outside)
            lay(body,'101116',(.343,.242,.152,.203,.095),'Bargeboard')
            word('signify',-.671,.279,.309,.073,-.003,outside)
        elif key=='Foreplane':
            outside=mul(w(z,.592,.697,.015),step(.617,.842,across))
            panel=rect(-2.759,-2.194,.116,.325,outside)
            lay(panel,'101116',black,'Endplate outer face')
            word('iwc',-2.412,.269,.232,.078,0.,outside)
            # A separate horizontal transfer on each bank, with the
            # coloured pane always to the left of the Latin word.
            dx=sub(x,plus(-.040,side,-2.506))
            ms,_=self.label('ms',dx,y,h,0.,.166,.236,.043)
            lay(mul(ms,outside),'faf9f7',white,'Endplate / Microsoft')
            u=mul(side,dx)
            pane=mul(outside,w(u,.128,.194,.0008),w(h,.134,.198,.0008))
            a,b=step(.1605,.1615,u),step(.1655,.1665,h)
            squares=self.mix(b,self.mix(a,'ffb900','00a4ef'),self.mix(a,'7fba00','f25022'))
            bars=self.calc('MAXIMUM',w(u,.159,.163,.0004),w(h,.164,.168,.0004))
            lay(mul(pane,sub(1.,bars)),squares,white,'Endplate / panes')
        elif key=='Aft':
            outside=mul(step(.405,.463,z),step(.52,.75,across))
            lay(rect(1.889,2.449,.648,.895,outside),'101115',black,'Rear endplate')
            word('snapdragon',2.173,.849,.424,.077,.005,outside)
            word('crowdstrike',2.178,.739,.393,.055,.005,outside)
            tab=mul(w(z,.338,.438,.009),step(.62,.83,across))
            lay(rect(2.129,2.400,.342,.456,tab),'101115',black,'Lower endplate')
            word('petronastext',2.269,.416,.130,.022,.01,tab)
            word('primax',2.271,.382,.119,.023,.01,tab)
        else:
            assert key=='Arch'
            wall=step(.263,.286,z)
            lay(rect(-.314,-.041,.691,.807,wall),'101116',black,'Halo saddle')
            word('amd',-.211,.766,.138,.035,.158,wall)
            foot=step(.050,.025,z)
            lay(rect(-.893,-.705,.654,.742,foot),'101116',black,'Centre post')
            word('nu',-.816,.695,.081,.041,0.,foot)

        for p,q in zip(end.inputs,[base,*film]):
            wire(g,q,p)
        self.layout(end)


def panels(sc):
    carriers={}
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat.get('Finish')
        if key not in FACES:continue
        assert not mat.library
        carriers[mat]=key
    assert set(carriers.values())==set(FACES)
    return carriers


def registration(sc,groups=None):
    if groups is None:groups={}
    for mat,key in panels(sc).items():
        if GRID_TAG in mat:
            assert mat[GRID_TAG]==identity()
            continue
        t=mat.node_tree
        p,=[n for n in t.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:groups[key]=FacePrint(key).g
        q=t.nodes.new('ShaderNodeGroup')
        q.node_tree=groups[key]
        q.label=GRID_TAG
        q.width=276.
        q.location=p.location
        p.location.x+=340.
        for n in t.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=340.
        for name in TARGET:
            socket=p.inputs[name]
            assert socket.is_linked,(key,name)
            wire(t,socket.links[0].from_socket,q.inputs[name])
            wire(t,q.outputs[name],socket)
        mat[GRID_TAG]=identity()
    sc[GRID_TAG]=identity()
    check_panels(sc)


def check_panels(sc):
    assert sc[GRID_TAG]==identity()
    for mat,key in panels(sc).items():
        assert mat[GRID_TAG]==identity()
        t=mat.node_tree
        p,=[n for n in t.nodes if n.type=='BSDF_PRINCIPLED']
        q,=[n for n in t.nodes if n.label==GRID_TAG]
        assert q.node_tree['Application']==identity()
        dies=[n for n in q.node_tree.nodes if n.type=='TEX_IMAGE']
        assert sorted(n.label for n in dies)==sorted(FACES[key])
        assert all(n.image and not n.image.is_missing for n in dies)
        for k in TARGET:
            assert q.inputs[k].is_linked and p.inputs[k].links[0].from_node==q


def apply(sc,code,groups=None):
    if groups is None:groups={}
    assert TAG not in sc
    total={}
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat.get('Finish')
        if key not in sections(code):continue
        total[key]=total.get(key,0)+1
        assert not mat.library
        if TAG in mat:
            assert mat[TAG]==identity()
            continue
        block=mat.node_tree
        p,=[n for n in block.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:
            groups[key]=Transfer(code,key).g
            groups[key+' stock']=Substrate(key)
        groups[key+' stock'].clean(block)
        q=block.nodes.new('ShaderNodeGroup')
        q.node_tree=groups[key]
        q.label=TAG
        q.width=274
        q.use_custom_color=True
        q.color=(.258,.198,.107)
        q.location=p.location
        p.location.x+=362.
        for n in block.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=362.
        for k in TARGET:
            s=p.inputs[k]
            assert s.is_linked and s.links[0].from_node.label=='Paddock • '+key+' / '+code
            wire(block,s.links[0].from_socket,q.inputs[k])
            wire(block,q.outputs[k],s)
        mat[TAG]=identity()
    assert set(total)==set(sections(code)),(code,sc.name,total)
    sc[TAG]=identity()
    registration(sc, groups)
    assert total==check(sc,code)
    return total


def check(sc,code):
    total={}
    assert sc[TAG]==identity()
    check_panels(sc)
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat['Finish']
        if key not in sections(code):
            assert TAG not in mat
            continue
        assert not mat.library and mat[TAG]==identity()
        total[key]=total.get(key,0)+1
        p,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
        q,=[n for n in mat.node_tree.nodes if n.label==TAG]
        release,=[n for n in mat.node_tree.nodes if n.label=='Registered unprinted stock']
        assert len(release.outputs[0].links)>=2 and release.inputs[0].is_linked
        assert q.node_tree['Application']==identity() and q.inputs['Transfer'].default_value==1.
        plate,=[n for n in q.node_tree.nodes if n.label=='Single flank impression']
        assert plate.node_tree['Application']==identity()
        assert all(plate.inputs[k].is_linked and plate.outputs[k].is_linked for k in TARGET)
        impressions=[n for n in plate.node_tree.nodes if n.type=='TEX_IMAGE']
        expected=['ms','solera','solera'] if key=='Cover' else ['petronastext','teamviewer']
        assert sorted(n.label for n in impressions)==expected
        assert all(n.image and not n.image.is_missing for n in impressions)
        if key=='Cover':
            assert any(n.label=='Airbox blank / m' for n in release.node_tree.nodes)
        for k in TARGET:
            assert p.inputs[k].links[0].from_node==q
            assert q.inputs[k].links[0].from_node.label=='Paddock • '+key+' / '+code
    assert set(total)==set(sections(code))
    return total
